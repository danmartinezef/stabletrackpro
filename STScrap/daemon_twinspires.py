# -*- coding: utf-8 -*-
"""
Daemon TwinSpires — FUENTE DE CIERRE EXACTO de apuestas.

TVG marca "Race Off" con ~21s de atraso fijo (latencia de su pipeline). TwinSpires
(casa de apuestas real de Churchill Downs) expone en /adw/todays-tracks el campo
`status` por carrera que pasa a "Off" en el segundo EXACTO en que el tote cierra
las apuestas. Ese es el cierre real.

TwinSpires tiene anti-bot Kasada que bloquea peticiones HTTP planas, pero NO bloquea
un navegador real ya validado. Por eso usamos undetected-chromedriver (ventana fuera
de pantalla) para cargar el sitio una vez, y luego hacemos fetch() del JSON cada ~2s
desde el contexto de la página.

Escribe los estados a `twinspires_off.json` en la carpeta de la app, que StableTrackPro
lee para decidir el cierre. Formato:
    {"ts": <epoch>, "pistas": {"<nombre_normalizado>": {"<num>": "Off"|"Closed"|"Open", ...}}}
"""
import os, sys, time, json, re, subprocess, tempfile, traceback, logging
from logging.handlers import RotatingFileHandler

# ── Logging permanente ────────────────────────────────────────────────────────
# Antes todo salía por print() y, como el daemon corre en una ventana oculta
# (pythonw), los errores se perdían. Ahora TODO va a twinspires_daemon.log (en la
# misma carpeta del script) con rotación, para ver exactamente dónde se congela
# sin necesidad de correrlo en primer plano.
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "twinspires_daemon.log")


def _setup_log() -> logging.Logger:
    _log = logging.getLogger("twinspires_daemon")
    _log.setLevel(logging.DEBUG)
    _fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s",
                             datefmt="%Y-%m-%d %H:%M:%S")
    fh = RotatingFileHandler(LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3,
                             encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(_fmt)
    _log.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setLevel(logging.INFO)
    sh.setFormatter(_fmt)
    _log.addHandler(sh)
    return _log


log = _setup_log()

# La app (StableTrackPro) vive aquí y lee el archivo desde su propia carpeta.
# La carpeta del programa es la de ARRIBA: desde el 5 sep 2026 STScrap/ vive
# DENTRO de stabletrack/, no al lado. Ya no depende de como se llame esa
# carpeta -- subir un nivel da siempre con el programa, se llame como se llame
# en el VPS.
APP_DIR   = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".."))
OUT_PATH  = os.path.join(APP_DIR, "twinspires_off.json")
LOCK_PATH = os.path.join(APP_DIR, "twinspires_daemon.lock")  # PID para guard sin wmic
URL       = "https://www.twinspires.com/bet/todays-races"
# Página de descanso: mismo dominio (para que valgan las cookies de Kasada y el
# fetch relativo resuelva) pero sin nada corriendo. Ver el comentario en main().
URL_LIVIANA = "https://www.twinspires.com/robots.txt"
API       = "/adw/todays-tracks?affid=2800&sortOrder=nextUp"
INTERVALO = 1.0   # segundos entre sondeos (cierre casi instantáneo; 1s = mínimo seguro sin gatillar el WAF de TwinSpires)

# Perfil de Chrome DEDICADO y aislado (nunca toca el Chrome personal del usuario).
# El marcador único permite matar SOLO nuestro Chrome si quedó huérfano de una
# corrida anterior, sin afectar otras ventanas de Chrome.
PERFIL_DIR = os.path.join(tempfile.gettempdir(), "stabletrack_ts_chrome")
_MARCADOR  = "stabletrack_ts_chrome"


def _podar_cache(perfil):
    """Tira la CACHE del perfil de Chrome, no la sesion.

    Danny (19 sep 2026): "teniamos 10GB y ahora tenemos 4... necesitaria miles de
    gigas para mantener esto con unos pocos clientes. ¿Que ocupa tanto espacio?".

    Medido ese dia: el perfil de este Chrome pesaba 500 MB, y 334 de ellos eran
    `Code Cache` (200) y `Cache` (134) — paginas guardadas para abrir mas rapido,
    que Chrome acumula sin tope porque no sabe que esto es un lector que abre
    SIEMPRE la misma pagina. La sesion de Stake, que es lo unico que no se puede
    perder, son unos kilobytes de cookies y no se toca aqui.

    Se limpia al arrancar, con Chrome cerrado, que es cuando se puede.
    """
    if not perfil or not os.path.isdir(perfil):
        return 0
    import shutil as _sh
    fuera = 0
    for rel in ("Default/Cache", "Default/Code Cache", "Default/GPUCache",
                "Default/Service Worker/CacheStorage", "GrShaderCache",
                "ShaderCache", "component_crx_cache", "optimization_guide_model_store"):
        ruta = os.path.join(perfil, *rel.split("/"))
        if not os.path.isdir(ruta):
            continue
        try:
            for raiz, _d, archivos in os.walk(ruta):
                for a in archivos:
                    try:
                        fuera += os.path.getsize(os.path.join(raiz, a))
                    except OSError:
                        pass
            _sh.rmtree(ruta, ignore_errors=True)
        except Exception:
            pass
    if fuera:
        print("[LIMPIEZA] %d MB de cache de Chrome liberados" % (fuera // (1024 * 1024)),
              flush=True)
    return fuera




def _adquirir_instancia_unica() -> bool:
    """UN SOLO daemon de TwinSpires a la vez, en Windows y en Linux.

    El comentario viejo explicaba muy bien por que un mutex es mejor que un
    archivo de PID —"al morir el dueño, Windows libera el mutex solo, asi que no
    hay locks huerfanos"— y todo eso sigue valiendo. Lo que no decia es que ese
    mutex no existe fuera de Windows, y que el `except` del final dejaba
    arrancar sin candado en vez de avisar.

    `flock` en Linux tiene la misma virtud que se alababa del mutex: el nucleo
    suelta el candado cuando el proceso muere, aunque muera de golpe.
    """
    import candado_unico
    return candado_unico.adquirir("twinspires")

def _nuestros_chrome_pids():
    """PIDs de los chrome.exe de NUESTRO perfil (marcador), vía PowerShell (wmic
    ya no existe en Windows 11 reciente). Nunca incluye el Chrome personal."""
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
              "Where-Object { $_.CommandLine -like '*" + _MARCADOR + "*' } | "
              "ForEach-Object { $_.ProcessId }")
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stderr=subprocess.DEVNULL, timeout=10, encoding="utf-8", errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return [x.strip() for x in out.splitlines() if x.strip().isdigit()]
    except Exception:
        return []


def _matar_chrome_previo():
    """Mata SOLO los chrome huérfanos de NUESTRO perfil (por el marcador). No toca
    el Chrome personal del usuario."""
    pids = _nuestros_chrome_pids()
    for pid in pids:
        try:
            subprocess.run(["taskkill", "/F", "/PID", pid],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    if pids:
        log.info("Limpiados %d chrome huérfanos del daemon.", len(pids))


def _ocultar_chrome():
    """Oculta por completo (SW_HIDE) las ventanas de NUESTRO Chrome, para que el
    usuario NUNCA vea una ventana abrirse. Solo afecta nuestro perfil (marcador),
    jamás el Chrome personal. Kasada valida igual: el JS corre sin ventana visible."""
    try:
        import ctypes
        from ctypes import wintypes
        pids = {int(p) for p in _nuestros_chrome_pids()}
        if not pids:
            return 0
        user32 = ctypes.windll.user32
        contador = [0]
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, lparam):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                user32.ShowWindow(hwnd, 0)   # SW_HIDE
                contador[0] += 1
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return contador[0]
    except Exception:
        return 0


def _norm(nombre: str) -> str:
    """Normaliza un nombre de pista para casar TwinSpires <-> nuestra DB/TVG:
    minúsculas y solo letras/números (quita espacios, guiones, acentos simples)."""
    if not nombre:
        return ""
    s = nombre.lower()
    s = (s.replace("á", "a").replace("é", "e").replace("í", "i")
           .replace("ó", "o").replace("ú", "u").replace("ñ", "n"))
    return re.sub(r"[^a-z0-9]", "", s)


def _chrome_major():
    """Versión MAYOR de Chrome instalada (ej. 150). undetected-chromedriver a veces
    baja el ChromeDriver de la versión más nueva (151) mientras el Chrome real va una
    atrás (150), y no conecta ('only supports Chrome version 151'). Detectando la
    versión real y pasándola a uc, el driver siempre coincide y se auto-corrige cuando
    Chrome se actualiza."""
    import subprocess, re
    rutas = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in rutas:
        if exe and os.path.isfile(exe):
            try:
                out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-Command",
                     f"(Get-Item '{exe}').VersionInfo.ProductVersion"],
                    stderr=subprocess.DEVNULL, timeout=10,
                    encoding="utf-8", errors="ignore",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                m = re.match(r"\s*(\d+)", out or "")
                if m:
                    return int(m.group(1))
            except Exception:
                pass
    return None


PROXY_FILE = os.path.join(APP_DIR, "twinspires_proxy.txt")


def _leer_proxy():
    """Proxy SOLO para el Chrome de este daemon, desde twinspires_proxy.txt.

    TwinSpires bloquea a quien no sale por Estados Unidos (403). La salida obvia
    es un VPN de sistema, pero eso mete a TODA la máquina por el túnel y en la de
    Danny tumbaba el internet. Con esto, el daemon sale por donde haga falta y el
    resto del equipo queda intacto — el mismo patrón que ya usa el de Stake.

    Formato: una línea, por ejemplo
        http://usuario:clave@ip:puerto
        socks5://ip:puerto
    Vacío o sin archivo = sin proxy (usa la conexión del sistema).
    """
    # Línea por línea, saltando comentarios: el archivo arranca con las
    # instrucciones comentadas y hay que llegar a la línea buena de más abajo.
    try:
        if os.path.exists(PROXY_FILE):
            for ln in open(PROXY_FILE, encoding="utf-8"):
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    return ln
    except Exception:
        pass
    return ""


def _crear_driver():
    """Crea el Chrome dedicado (undetected-chromedriver) para pasar Kasada/Akamai.

    Envuelto en try/except para que un TimeoutException, un WebDriverException o
    un error inesperado QUEDE REGISTRADO en twinspires_daemon.log sin matar el
    proceso: el bucle principal captura la excepción, duerme y reintenta con un
    Chrome nuevo (comportamiento de siempre, pero ahora con visibilidad).
    """
    import undetected_chromedriver as uc
    try:
        from selenium.common.exceptions import TimeoutException, WebDriverException
    except Exception:
        TimeoutException = Exception    # pragma: no cover (si selenium fallara)
        WebDriverException = Exception
    try:
        return _crear_driver_impl(uc)
    except TimeoutException as e:
        log.error("[_crear_driver] TimeoutException creando Chrome: %s", e)
        _matar_chrome_previo()
        raise
    except WebDriverException as e:
        log.error("[_crear_driver] WebDriverException creando Chrome: %s", e)
        _matar_chrome_previo()
        raise
    except Exception:
        log.exception("[_crear_driver] Error general creando Chrome:")
        _matar_chrome_previo()
        raise


def _crear_driver_impl(uc):
    opts = uc.ChromeOptions()
    _proxy = _leer_proxy()
    if _proxy:
        opts.add_argument(f"--proxy-server={_proxy}")
        log.info("Usando proxy dedicado: %s", _proxy.split('@')[-1])
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--mute-audio")
    opts.add_argument("--window-size=1000,760")
    opts.add_argument("--window-position=-3200,-3200")  # fuera de pantalla
    # NOTA: se quitó "--renderer-process-limit=2" y el "--disable-features=
    # site-per-process,IsolateOrigins": en Chrome 150 desactivar el aislamiento de
    # sitios hace que el navegador cierre la conexión al instante
    # (InvalidSessionIdException) y tumbaba el daemon. Sin esos flags arranca estable.
    # CRÍTICO para ventana OCULTA: sin estos, Chrome cree que la ventana está en
    # segundo plano/ocluida y throttlea el JS → Kasada y el fetch se estancan.
    opts.add_argument("--disable-renderer-backgrounding")
    opts.add_argument("--disable-backgrounding-occluded-windows")
    opts.add_argument("--disable-features=Translate,CalculateNativeWinOcclusion")
    opts.add_argument("--blink-settings=imagesEnabled=false")  # sin imágenes
    opts.add_argument("--disable-extensions")
    opts.add_argument("--disable-background-networking")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--mute-audio")
    opts.add_argument("--autoplay-policy=no-user-gesture-required")
    opts.add_argument("--disable-background-timer-throttling")
    opts.add_argument(f"--user-data-dir={PERFIL_DIR}")
    # Tope a la cache: este Chrome abre siempre la misma pagina, no
    # necesita guardar medio internet. Sin esto crecia sin limite.
    opts.add_argument("--disk-cache-size=33554432")      # 32 MB
    opts.add_argument("--media-cache-size=8388608")      # 8 MB   # perfil dedicado (marcador)
    # version_main = versión real de Chrome, para que uc use el ChromeDriver correcto
    # (evita el desfase driver 151 vs Chrome 150 que tumbaba el daemon).
    _kw = {"options": opts, "headless": False, "user_data_dir": PERFIL_DIR}
    _major = _chrome_major()
    if _major:
        _kw["version_main"] = _major
    drv = uc.Chrome(**_kw)
    try:
        drv.set_window_position(-3200, -3200)
    except Exception:
        pass
    # 120s y no 30s: Kasada/Akamai a veces tardan en validar y el fetch del feed
    # (async script) se queda esperando; con 30s timeouteaba y el daemon entraba
    # en el loop de "fetch falló" que lo dejaba pareciendo muerto.
    drv.set_script_timeout(120)
    # Ocultar la ventana en cuanto existe (SW_HIDE) para que el usuario no la vea.
    for _ in range(5):
        time.sleep(0.6)
        if _ocultar_chrome():
            break
    return drv


# EL RESUMEN SE HACE DENTRO DE LA PÁGINA, a propósito.
#
# Antes esto era `r.json()` y `cb(JSON.stringify(j))`: bajaba el cartel COMPLETO
# del día, lo parseaba, lo volvía a serializar entero y lo empujaba por el cable
# de WebDriver. Medido el 15 ago 2026: 488 KB por sondeo, de los que se usan 12 KB
# (44 veces menos). Y sondea CADA SEGUNDO — o sea medio mega por segundo, unos
# 43 GB al día, para quedarse con el 2%.
#
# Eso es lo que reventaba la pestaña con "tab crashed": un renderer sin memoria.
# El daemon se recuperaba —el bucle recrea Chrome— pero volvía a reventar en el
# siguiente fetch, así que nunca alcanzaba a escribir y parecía muerto.
#
# Devolviendo solo [nombre, [[numero, estado], ...]] el renderer no tiene nada
# grande que serializar y el feed entero muere dentro de la página, que es donde
# el recolector de basura de Chrome sabe deshacerse de él.
_FETCH_JS = """
const cb = arguments[arguments.length-1];
const quiereMuestra = arguments[1];
fetch(arguments[0], {headers:{accept:'application/json'}})
  .then(r=>r.json())
  .then(j=>{
    const pistas = [];
    for (const t of (j||[])) {
      const carreras = [];
      for (const x of (t.races||[])) {
        if (x.raceNumber != null && x.status) carreras.push([x.raceNumber, x.status]);
      }
      if (carreras.length) pistas.push([t.name||'', carreras]);
    }
    const res = {pistas: pistas};
    if (quiereMuestra) {
      // Solo la PRIMERA vez: qué campos trae la API, para saber si sirve para
      // algo más que el estado. Es una muestra de una carrera, no el feed.
      const t0 = (j||[])[0] || {};
      const r0 = ((t0.races)||[])[0] || {};
      const corto = {};
      for (const k of Object.keys(r0)) corto[k] = String(r0[k]).slice(0,80);
      res.muestra = {claves_pista: Object.keys(t0).sort(),
                     claves_carrera: Object.keys(r0).sort(),
                     muestra_carrera: corto};
    }
    cb(JSON.stringify(res));
  })
  .catch(e=>cb('ERR:'+String(e)));
"""


# ── Camino SIN navegador ─────────────────────────────────────────────────────
# Chrome está acá solo para pasar Kasada. Una vez pasado, el feed es un JSON
# normal: si se puede bajar con una petición corriente, el daemon pasa de ~838 MB
# y 10 procesos a unos 5 MB y uno, y desaparecen de golpe TODOS sus modos de
# falla (pestaña muerta, chromedriver trabado, Chrome huérfano).
#
# Se INTENTA primero y, si falla por lo que sea, se sigue por Chrome como
# siempre. Así el ahorro se cobra cuando funciona y nunca se rompe nada cuando
# no: mientras no esté probado con el sitio accesible, Chrome es la red de
# seguridad.
_SESION_HTTP = None       # sesión de curl_cffi, ya validada contra Akamai
_SESION_IP = ""           # la IP con la que se validó: si cambia, no sirve


def _sesion_http():
    """Sesión que TwinSpires acepta sin navegador.

    Dos cosas hacían falta y las dos estaban mal entendidas:

    1. NO es Kasada, es Akamai Bot Manager (cookie `ak_bmsc`, token `bm-verify`).
    2. Lo que bloqueaba no era el user-agent sino la HUELLA TLS. Una petición de
       `urllib` no se rechaza con un 403: se descarta en silencio y el programa
       se queda esperando hasta el timeout. Por eso parecía que el sitio estaba
       caído cuando en el navegador abría perfecto. `curl_cffi` imita el saludo
       TLS de Chrome y pasa.

    La validación se hace UNA vez: la primera respuesta es una página con un
    `bm-verify`; se sigue esa URL y de ahí en adelante el feed llega como JSON.
    """
    global _SESION_HTTP, _SESION_IP
    # LA SESION VALE PARA LA IP CON LA QUE SE VALIDO, Y PARA NINGUNA OTRA.
    #
    # Akamai ata la cookie `ak_bmsc` a la IP que la pidió. Si el VPN nos cambia
    # la salida y seguimos mandando la MISMA cookie desde otra IP, lo que ve el
    # sitio es una credencial viajando entre direcciones: la huella exacta de un
    # pool de proxies. Responde 403 — y no al azar, sino a las dos.
    #
    # Medido el 20 sep 2026: nueve IPs de salida en 80 minutos, la sesión creada
    # a las 12:32 reusada desde todas. Esto es lo que quemaba las IPs.
    _ip = _ip_salida()
    if _SESION_HTTP is not None and (not _ip or _ip == _SESION_IP):
        return _SESION_HTTP
    if _SESION_HTTP is not None:
        log.info("La IP de salida cambió (%s -> %s): se rehace la sesión en vez "
                 "de reusar la cookie de Akamai desde otra dirección.",
                 _SESION_IP or "?", _ip)
        try: _SESION_HTTP.close()
        except Exception: pass
        _SESION_HTTP = None
    try:
        from curl_cffi import requests as creq
    except ImportError:
        return None
    import re as _re, html as _html
    ses = creq.Session(impersonate="chrome124")
    cab = {"accept": "application/json",
           "referer": "https://www.twinspires.com/bet/todays-races"}
    try:
        r = ses.get("https://www.twinspires.com" + API, headers=cab, timeout=20)
        if "bm-verify" in (r.text or ""):
            m = _re.search(r"URL='([^']+)'", r.text)
            if m:
                ses.get("https://www.twinspires.com" + _html.unescape(m.group(1)),
                        headers=cab, timeout=20)
    except Exception:
        return None
    _SESION_HTTP = ses
    _SESION_IP = _ip
    return ses


def _leer_estados_http():
    """Baja el feed sin navegador y lo resume. None si no se pudo."""
    ses = _sesion_http()
    if ses is None:
        return None
    try:
        r = ses.get("https://www.twinspires.com" + API, timeout=20,
                    headers={"accept": "application/json",
                             "referer": "https://www.twinspires.com/bet/todays-races"})
        if r.status_code in (401, 403, 429):
            # Denegado o "vas muy rápido". Igual que arriba: apartarse, no insistir.
            _BLOQUEO["visto"] = True
            log.error("HTTP %d: TwinSpires está rechazando las peticiones.",
                      r.status_code)
            return None
        if r.status_code != 200:
            return None
        crudo = r.json()
    except Exception:
        # La validación caduca: se tira la sesión para rehacerla en el próximo ciclo.
        globals()["_SESION_HTTP"] = None
        return None
    if not isinstance(crudo, list):
        return None
    # LISTA VACIA NO ES UNA CAIDA. Danny (28 oct 2026): "TwinSpires tiene mas de
    # 5 minutos caido". No lo estaba: a las 2 am de Colombia el sitio contesta 200
    # con [] porque no tiene ninguna carrera publicada. Se tomaba como falla, se
    # caia al respaldo por Chrome (que en el servidor no abre) y la salud lo daba
    # por caido toda la madrugada. Vacio es "hoy no hay nada que mirar todavia".
    if not crudo:
        return {}
    # El mismo resumen que hacía el JS dentro de la página: pista, número y
    # estado, y se tira el resto (646 KB -> unos 12 KB).
    pistas = {}
    for t in crudo:
        key = _norm((t or {}).get("name") or "")
        if not key:
            continue
        d = {}
        for x in (t.get("races") or []):
            if x.get("raceNumber") is not None and x.get("status"):
                d[str(x["raceNumber"])] = x["status"]
        if d:
            pistas[key] = d
    return pistas or None


# BLOQUEADOS SI / NO. Recibir HTML donde tiene que venir JSON no es un fallo de
# red que se arregle reintentando: es el sitio diciendo que no. Se marca aparte
# para que el bucle sepa que tiene que APARTARSE, no insistir.
_BLOQUEO = {"visto": False}


def _parece_bloqueo(texto: str) -> bool:
    """True si la respuesta es una pagina de bloqueo en vez del feed.

    El sintoma real del 4 sep 2026, tal cual salia en el log:
        Unexpected token '<', "<HTML><HEA"... is not valid JSON
    O sea que en lugar del JSON llego HTML — el aviso de "acceso denegado".
    """
    t = (texto or "").lower()
    return ("<html" in t or "unexpected token '<'" in t
            or "access denied" in t or "forbidden" in t
            or "blocked" in t or "rate limit" in t)


def _leer_estados(drv):
    """Lee los estados POR CHROME. Es el respaldo: el camino normal es
    `_leer_estados_http()`, que el bucle prueba antes de tocar el navegador."""
    quiere_muestra = not globals().get("_ya_volcado")
    try:
        raw = drv.execute_async_script(_FETCH_JS, API, quiere_muestra)
    except Exception as e:
        # Pestaña muerta / chromedriver trabado / sesión inválida. Se registra
        # para no repetir el ciclo a ciegas.
        log.error("[fetch] execute_async_script lanzó: %r", e)
        return None
    if not raw:
        log.error("[fetch] devolvió vacío/None (script timeout o pestaña muerta)")
        return None
    if raw.startswith("ERR:"):
        # El error REAL del fetch dentro de la página (antes se perdía y solo
        # decía "fetch falló").
        log.error("[fetch] error dentro de la página: %s", raw[4:200])
        if _parece_bloqueo(raw):
            # No es un fallo: es una puerta cerrada. El bucle tiene que apartarse.
            _BLOQUEO["visto"] = True
            log.error("[fetch] esto NO es un fallo de red: TwinSpires está "
                      "devolviendo su página de bloqueo. Hay que dejar de "
                      "insistir — seguir pidiendo es lo que lo vuelve permanente.")
        return None
    data = json.loads(raw)

    # UNA SOLA VEZ: deja anotado QUÉ TRAE la API, no solo lo que usamos hoy.
    global _ya_volcado
    if quiere_muestra and data.get("muestra"):
        _ya_volcado = True
        try:
            with open(os.path.join(APP_DIR, "twinspires_campos.json"), "w",
                      encoding="utf-8") as f:
                json.dump(data["muestra"], f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    pistas = {}
    for nombre, carreras in data.get("pistas", []):
        key = _norm(nombre)
        if not key:
            continue
        d = {str(n): st for n, st in carreras if n is not None and st}
        if d:
            pistas[key] = d
    return pistas


# Instante EXACTO en que cada carrera pasó a "Off" por primera vez, para medir el
# retraso REAL de la fuente (TwinSpires) contra el post time y separarlo del retraso
# que agrega el programa. Clave "pista|numero" -> epoch.
_off_desde = {}
_ESTADOS_OFF = {"Off", "Closed", "off", "closed", "Race Off", "RaceOff"}

# Estados que significan que la carrera NO se corre: se canceló, se suspendió o se
# pasó a otro día. Se reconocen por PALABRA y no con una lista cerrada, porque la
# lista exacta de TwinSpires no está documentada y con que le cambien una letra
# dejaríamos de verlas. Todo estado que no encaje en ningún lado queda anotado en
# estados_desconocidos.log, para poder tratarlo con certeza la próxima vez.
# EL MISMO VOCABULARIO QUE LAS OTRAS DOS FUENTES (ver vocabulario_fuentes.py).
# Esta lista no conocia "no contest" ni "NC", asi que una carrera que TVG daba
# por nula seguia viva si quien la miraba era TwinSpires.
#
# PERO OJO: TWINSPIRES NO ES FIABLE PARA ANULACIONES.
#
# Danny (16 sep 2026): "de TwinSpires no se puede sacar lo de carreras
# canceladas, ya yo comprobe una vez que ahi ponen unos resultados random en vez
# de marcar la carrera como suspendida".
#
# O sea que una carrera que NO se corrio puede aparecer aqui con resultados
# inventados. Por eso las suspensiones las mandan TVG y Stake; lo que TwinSpires
# detecte se toma como un extra —si acierta, mejor— pero nunca es la unica razon
# para suspender, ni se confia en su silencio para dar una carrera por buena.
#
# Para lo que TwinSpires SI es la mejor —el instante exacto del cierre del
# tote— no cambia nada.
try:
    sys.path.insert(0, APP_DIR)
    from vocabulario_fuentes import RAICES_VOID as _PALABRAS_SUSPENDIDA, contiene_void
except Exception:
    _PALABRAS_SUSPENDIDA = ("cancel", "abandon", "postpon", "suspend", "called off")
    contiene_void = None
_ESTADOS_CONOCIDOS = {"open", "off", "closed", "race off", "raceoff", "up next",
                      "official", "race official", "resulted", "final", "delayed"}

SUSP_PATH = os.path.join(APP_DIR, "carreras_suspendidas.json")   # el MISMO que usa Stake
DESC_PATH = os.path.join(APP_DIR, "estados_desconocidos.log")
_desconocidos_vistos = set()


def _es_suspendida(estado) -> bool:
    if contiene_void is not None:
        return contiene_void(estado)
    return any(p in str(estado or "").lower() for p in _PALABRAS_SUSPENDIDA)


def _anotar_desconocido(pista, num, estado):
    e = str(estado or "")
    if (not e) or e.lower() in _ESTADOS_CONOCIDOS or _es_suspendida(e) or e in _desconocidos_vistos:
        return
    _desconocidos_vistos.add(e)
    try:
        with open(DESC_PATH, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\ttwinspires\t{pista}\t"
                    f"carrera {num}\testado={e!r}\n")
    except Exception:
        pass
    log.info("[ESTADO NUEVO] twinspires %s c%s: %r", pista, num, e)


# Cuántas lecturas SEGUIDAS tiene que dar "cancelada" antes de creerle. A un
# sondeo por segundo son ~5 s: nada para el cierre, y suficiente para que un
# hipo de la API no mande a reembolsar la jornada entera.
#
# Pasó de verdad (13 ago 2026): TwinSpires devolvió un estado de cancelada para
# TODAS las carreras de Hoosier Park, Horseshoe Indianapolis y Wellington en un
# mismo instante — 31 carreras. Segundos después volvían a estar "Open", pero la
# marca ya estaba escrita y NO se borraba nunca. En Stake esas carreras estaban
# abiertas y nadie las habia suspendido.
CONFIRMACIONES_SUSP = 5
TTL_SUSP = 4 * 3600          # igual que el daemon de Stake: no arrastrar días viejos
_susp_seguidas = {}          # "pista|num" -> cuántas lecturas seguidas lleva


# UNA SUSPENSION VALE TODO EL DIA EN QUE SE MARCO (hora de Colombia), y como
# minimo 4 h por las carreras de madrugada. Danny (20 nov 2026): Woodbine 3
# (todas las apuestas devueltas) volvio a mostrar el cuadro de TVG a las 4 h,
# cuando su marca se vencio. El dia en la regla evita cruzarla con la carrera
# del mismo numero de manana.
def _susp_vigente(ts, ahora=None):
    import time as _t
    ahora = _t.time() if ahora is None else ahora
    try:
        ts = float(ts)
    except Exception:
        return False
    return (ahora - ts) < 4 * 3600 or _t.gmtime(ts - 5 * 3600)[:3] == _t.gmtime(ahora - 5 * 3600)[:3]


def _guardar_suspendidas(nuevas, abiertas=()):
    """Anota las suspensiones en el archivo COMPARTIDO con Stake, pero solo después
    de verlas varias veces seguidas; y borra la marca si la carrera vuelve a estar
    abierta.

    Antes bastaba UNA lectura y la marca quedaba para siempre: una lectura mala
    reembolsaba una jornada entera sin que nadie pudiera desandarlo.
    """
    nuevas = set(nuevas or ())
    ahora = time.time()

    # Contador de lecturas seguidas: si una carrera deja de reportarse cancelada,
    # el contador vuelve a cero y hay que empezar de nuevo.
    for idk in list(_susp_seguidas):
        if idk not in nuevas:
            _susp_seguidas.pop(idk, None)
    confirmadas = []
    for idk in nuevas:
        _susp_seguidas[idk] = _susp_seguidas.get(idk, 0) + 1
        if _susp_seguidas[idk] == CONFIRMACIONES_SUSP:
            confirmadas.append(idk)
        elif _susp_seguidas[idk] < CONFIRMACIONES_SUSP:
            log.info("[susp?] %s (%d/%d)", idk, _susp_seguidas[idk], CONFIRMACIONES_SUSP)

    try:
        d = {}
        if os.path.exists(SUSP_PATH):
            with open(SUSP_PATH, encoding="utf-8") as f:
                d = json.load(f) or {}
        antes = dict(d)

        # Podar lo viejo (el de Stake ya lo hacía; este no, y por eso una marca
        # equivocada seguía viva al día siguiente).
        d = {k: v for k, v in d.items() if _susp_vigente(v, ahora)}

        for idk in confirmadas:
            if idk not in d:
                d[idk] = ahora
                log.info("[SUSPENDIDA] %s", idk)

        # Si la fuente la volvió a poner ABIERTA, la marca se retira: una carrera
        # cancelada de verdad no vuelve a abrir. Solo se retiran las que puso ESTE
        # daemon (las de Stake y TVG tienen su propio formato de clave).
        for idk in abiertas:
            if idk in d:
                d.pop(idk, None)
                log.info("[SE RETIRA la suspension] %s — la fuente la ve abierta otra vez", idk)

        if d != antes:
            tmp = SUSP_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, SUSP_PATH)
    except Exception:
        pass


SALUD_PATH = os.path.join(os.path.dirname(OUT_PATH), "twinspires_salud.json")


_IP_SALIDA = {"valor": "", "ts": 0.0, "fresco": False}

# LAS IPS POR LAS QUE HEMOS SALIDO, CON LA HORA. Sirve para una sola pregunta,
# que resulto ser la importante: ¿la IP la estamos cambiando NOSOTROS, o nos la
# esta cambiando el VPN solo? Danny (20 sep 2026): "la ip que dice en la
# notificacion no es la del vpn". No lo era: en 80 minutos salimos por NUEVE
# IPs distintas sin que nadie tocara nada.
_IPS_VISTAS = []                   # [(ts, ip)] de la ultima media hora
_IPS_QUEMADAS = {}                 # ip -> ts del ultimo 403 con esa IP


def _ip_salida(cache=20):
    """Con qué IP estamos saliendo a internet. NO se le pregunta a TwinSpires.

    Es un dato de dos líneas que cambia todo: cuando nos bloquean, nos bloquean
    la IP, así que lo único que puede desbloquearnos es otra IP.

    Si la consulta falla se devuelve la última conocida, PERO queda marcado como
    no fresco (`_IP_SALIDA["fresco"]`). Antes no se distinguía, y un aviso podía
    acusar a una IP por la que ya no estábamos saliendo.
    """
    ahora = time.time()
    if ahora - _IP_SALIDA["ts"] < cache and _IP_SALIDA["valor"]:
        return _IP_SALIDA["valor"]
    try:
        import urllib.request
        with urllib.request.urlopen("https://api.ipify.org", timeout=8) as r:
            _nueva = r.read().decode("ascii", "ignore").strip()
        if _nueva:
            _IP_SALIDA["valor"] = _nueva
            _IP_SALIDA["fresco"] = True
            if not _IPS_VISTAS or _IPS_VISTAS[-1][1] != _nueva:
                _IPS_VISTAS.append((ahora, _nueva))
                del _IPS_VISTAS[:-40]
    except Exception:
        _IP_SALIDA["fresco"] = False   # sin red: se conserva la ultima conocida
    _IP_SALIDA["ts"] = ahora
    return _IP_SALIDA["valor"]


def _ips_recientes(ventana=1800):
    """Cuántas IPs DISTINTAS hemos usado en la última media hora."""
    corte = time.time() - ventana
    return len({ip for ts, ip in _IPS_VISTAS if ts >= corte})


# LO QUE ESPERAMOS A PROPOSITO, APARTE. Sin esto, el detector de suspensión de
# más abajo veía el castigo de 2 minutos y anunciaba "el equipo estuvo dormido y
# NO se estaba mirando nada" — ocho veces en una hora el 20 sep 2026, todas
# falsas. Un aviso que grita cuando no pasa nada deja de servir para avisar.
_ESPERA_QUERIDA = {"seg": 0.0}


def _dormir(seg):
    """time.sleep, pero dejando constancia de que la pausa fue A PROPOSITO."""
    if seg > 0:
        time.sleep(seg)
        _ESPERA_QUERIDA["seg"] += seg


def _esperar_apartado(segundos, motivo):
    """Espera un castigo, PERO mirando si cambia la IP — y sin dejar de latir.

    Danny (17 sep 2026): "prueba ahora que hay otro ip a ver, aunque eso deberia
    el intentarlo SOLO sin yo tener que reiniciar el sistema ni nada".

    Tiene razón dos veces:

      · Si la IP cambia, el bloqueo ya no aplica: quedarse media hora esperando
        es tiempo ciego regalado. Se comprueba cada minuto —a un servicio
        neutral, no a TwinSpires— y en cuanto cambia, se reintenta.
      · Y mientras espera hay que SEGUIR LATIENDO. El latido solo se escribía al
        leer, así que durante el castigo la pantalla pasaba de "sin ver nada
        hace 60 s" a "no responde", como si el daemon se hubiera muerto. No
        estaba muerto: estaba esperando a propósito, que es lo contrario.

    OJO CON UNA TRAMPA QUE COSTO CARO. Esto vale cuando la IP la cambia UNO. Si
    el VPN la esta rotando solo cada dos minutos —como se midio el 20 sep 2026,
    nueve IPs de salida en 80 minutos—, entonces "cambio la IP" se cumple SIEMPRE
    y el castigo dura cero: volvemos a tocar la puerta cada dos minutos, que es
    justo lo que convierte un bloqueo temporal en definitivo. Asi que la espera
    solo se corta si la IP nueva es una con la que NO nos han rechazado hace
    poco; si ya esta quemada, se sigue esperando.

    Devuelve True si se corta la espera porque cambió la IP.
    """
    ip0 = _ip_salida(cache=0)
    fin = time.time() + segundos
    while time.time() < fin:
        _dormir(min(60, max(5, fin - time.time())))
        _latido(False, motivo + " (%d min)" % max(int((fin - time.time()) / 60), 0))
        ip = _ip_salida(cache=0)
        if ip and ip0 and ip != ip0:
            if time.time() - _IPS_QUEMADAS.get(ip, 0) < 3600:
                log.info("La IP de salida cambió (%s -> %s), pero con esa ya nos "
                         "rechazaron hace poco: se sigue esperando.", ip0, ip)
                ip0 = ip
                continue
            log.info("La IP de salida cambió (%s -> %s) y es una IP limpia: el "
                     "bloqueo ya no aplica, se reintenta YA.", ip0, ip)
            return True
    return False


def _latido(ok, motivo=""):
    """Deja constancia de si esta vuelta trajo datos O NO.

    El archivo de datos solo se escribe cuando hay pistas, asi que "esta fresco"
    solo prueba que el proceso vive. Con el VPN caido el daemon sigue corriendo,
    reintentando, y nadie se entera de que hace rato no ve NADA. Este latido se
    escribe SIEMPRE, salga bien o mal, y lleva desde cuando viene fallando: es lo
    unico que distingue "vivo y leyendo" de "vivo y ciego".
    """
    global _ciego_desde
    ahora = time.time()
    if ok:
        _ciego_desde = 0.0
    elif not _ciego_desde:
        _ciego_desde = ahora
    try:
        tmp = SALUD_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": ahora, "ok": bool(ok), "motivo": motivo,
                       "ciego_desde": _ciego_desde}, f)
        os.replace(tmp, SALUD_PATH)
    except Exception:
        pass


def _ciego_desde_guardado():
    """Desde cuando venimos ciegos, RECUPERADO DEL ARCHIVO.

    Danny (20 sep 2026): "reinicie el VPN y todo y el estado de salud nunca se
    actualizo ni para bien ni para mal... hay un error grave ahi".

    Lo habia. La pantalla y el aviso dan por caido a TwinSpires cuando lleva
    cuatro minutos seguidos sin ver nada, y esa cuenta arranca en `_ciego_desde`
    — una variable en memoria. Cada vez que el daemon se reinicia (se cae, lo
    relanza el servidor, se reinicia el equipo) la cuenta volvia a CERO, asi que
    una ceguera larga partida en trozos no llegaba nunca a los cuatro minutos y
    nadie se enteraba: ni de que estaba roto, ni —como el aviso de "ya volvio"
    solo sale si antes se aviso de la caida— de que se habia arreglado. Silencio
    en los dos sentidos, que es justo lo que el describe.

    El archivo de salud ya guarda el dato; lo unico que faltaba era leerlo al
    arrancar en vez de empezar de cero.
    """
    try:
        with open(SALUD_PATH, encoding="utf-8") as f:
            sal = json.load(f)
        if sal.get("ok"):
            return 0.0
        desde = float(sal.get("ciego_desde") or 0)
        # Si es de hace mas de un dia, era otra historia: se empieza limpio.
        if desde and (time.time() - desde) < 86400:
            log.warning("Venimos ciegos desde hace %d min (de antes de este "
                        "arranque): la cuenta sigue, no se reinicia.",
                        int((time.time() - desde) / 60))
            return desde
    except Exception:
        pass
    return 0.0


_ciego_desde = _ciego_desde_guardado()
def _escribir(pistas):
    ahora = time.time()
    vivos = set()
    suspendidas = []
    abiertas = []
    for key, carreras in (pistas or {}).items():
        for num, st in carreras.items():
            if st in _ESTADOS_OFF:
                idk = f"{key}|{num}"
                vivos.add(idk)
                _off_desde.setdefault(idk, ahora)   # solo la PRIMERA vez
            elif _es_suspendida(st):
                suspendidas.append(f"{key}|{num}")
            else:
                if str(st).strip().lower() == "open":
                    # Abierta de nuevo: sirve para retirar una marca equivocada.
                    abiertas.append(f"{key}|{num}")
                _anotar_desconocido(key, num, st)
    _guardar_suspendidas(suspendidas, abiertas)
    # Olvidar las carreras que ya no están en el feed (cambio de día).
    for idk in list(_off_desde.keys()):
        if idk not in vivos:
            _off_desde.pop(idk, None)
    tmp = OUT_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"ts": ahora, "pistas": pistas, "off_desde": dict(_off_desde),
                   "suspendidas": suspendidas}, f)
    os.replace(tmp, OUT_PATH)


def main():
    log.info("== Daemon TwinSpires (cierre exacto) ==")
    if not _adquirir_instancia_unica():
        log.warning("Ya hay un daemon TwinSpires corriendo (mutex). Saliendo.")
        return
    # Primero matar lo que quede del Chrome anterior, despues podar: si todavia
    # se esta cerrando, tiene los archivos de la cache tomados y el borrado falla
    # a medias sin decir nada (visto en Stake el 19 sep 2026).
    try:
        _matar_chrome_previo()
    except Exception:
        pass
    try:
        _podar_cache(PERFIL_DIR)
    except Exception:
        pass
    # Registrar PID en el lockfile: solo una pista para el watchdog de la app; el
    # mutex de Windows es la garantía real de instancia única.
    try:
        with open(LOCK_PATH, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    _matar_chrome_previo()   # limpiar huérfanos de una corrida anterior
    drv = None
    fallos = 0
    fallos_http = 0
    # CICLOS SEGUIDOS SIN CONSEGUIR NADA. De esto sale cuanto hay que esperar
    # antes de volver a intentarlo. Se pone a cero en cuanto una lectura sale
    # bien. Antes no existia: la rama de "demasiados fallos" reiniciaba Chrome y
    # seguia de largo, sin dormir ni un segundo.
    ciclos_secos = 0
    RECICLAR_SEG = 1800      # refrescar Chrome cada 30 min (evita fugas/creep)
    nacido = 0.0
    _ultima_iter = time.time()
    while True:
        # ── Despertar de suspensión ────────────────────────────────────────────
        # Si el equipo se suspendió, el reloj salta hacia adelante de golpe y el
        # Chrome queda con sesión muerta (el siguiente fetch tira timeout).
        # Detectamos el salto y recreamos el driver antes de usarlo.
        _ahora = time.time()
        # El salto REAL: lo que paso de reloj MENOS lo que esperamos queriendo.
        _salto = (_ahora - _ultima_iter) - _ESPERA_QUERIDA["seg"]
        _ESPERA_QUERIDA["seg"] = 0.0
        _dormido = _salto > 120
        if _dormido:
            log.warning("Detección de wake (el reloj saltó %ds): el equipo estuvo "
                        "dormido y NO se estaba mirando nada.", int(_salto))
            # La sesión HTTP también se muere mientras el equipo duerme: las
            # cookies de Akamai son de hace horas. Si no se tira acá, la primera
            # lectura falla, luego la segunda y la tercera, y el daemon se cae al
            # respaldo por Chrome — 53 segundos de arranque para nada, porque el
            # HTTP vuelve solo en cuanto se rehace la sesión. Pasó hoy a las
            # 12:57: Chrome arrancó y tres segundos después ya sobraba.
            globals()["_SESION_HTTP"] = None
            fallos_http = 0
            if drv is not None:
                try: drv.quit()
                except Exception: pass
                _matar_chrome_previo()
                drv = None; nacido = 0.0
        _ultima_iter = _ahora
        try:
            # ── Camino NORMAL: sin navegador ──────────────────────────────────
            # Chrome estaba acá solo para pasar el guardián del sitio. Con la
            # huella TLS de `curl_cffi` y la validación de Akamai hecha una vez,
            # el feed llega como JSON y el navegador sobra: se pasa de ~838 MB y
            # 10 procesos a uno solo de unos 5 MB. Chrome queda de RESPALDO, para
            # que un cambio del sitio no deje al daemon sin datos.
            pistas = _leer_estados_http()
            if pistas is not None:
                if drv is not None:
                    log.info("HTTP volvió a funcionar: se cierra Chrome.")
                    try: drv.quit()
                    except Exception: pass
                    _matar_chrome_previo()
                    drv = None; nacido = 0.0
                fallos_http = 0
                ciclos_secos = 0        # volvio a leer: se olvida el castigo
                _BLOQUEO["visto"] = False
                _escribir(pistas)
                _latido(True)
                _n_off = sum(1 for x in pistas.values() for st in x.values() if st == "Off")
                log.info("[%s] %d pistas · %d en Off · sin Chrome",
                         time.strftime("%H:%M:%S"), len(pistas), _n_off)
                _dormir(INTERVALO)
                continue

            fallos_http += 1
            _latido(False, "HTTP no trajo pistas (%d fallos)" % fallos_http)
            # LA SESION MUERTA SE TIRA. Danny (28 oct 2026): "TwinSpires tiene mas
            # de 5 minutos caido ¿Por que el vigilante no lo ha recuperado?". A las
            # 07:14 el sitio corto la conexion tres veces; el daemon paso al
            # respaldo por Chrome -que en el servidor no abre- y siguio probando
            # el HTTP con la MISMA sesion, que ya no servia. Cada tres fallos se
            # rehace desde cero, que es lo que arreglaba reiniciarlo a mano.
            if fallos_http % 3 == 0:
                globals()["_SESION_HTTP"] = None
                log.warning("HTTP sin datos %d veces: se rehace la sesion.", fallos_http)
            if fallos_http < 3 and drv is None:
                # Espera CRECIENTE, no el intervalo normal. Si el sitio empezó a
                # rechazarnos, insistir cada segundo es la forma más rápida de que
                # nos bloqueen la salida — ya pasó una vez.
                _espera = min(5 * (2 ** (fallos_http - 1)), 60)
                log.warning("HTTP falló (%d/3); se reintenta en %ds.",
                            fallos_http, _espera)
                _dormir(_espera)
                continue
            # SI NOS ESTAN BLOQUEANDO, CHROME NO ES EL RESPALDO: ES MAS DE LO
            # MISMO. Un 403 no es "el sitio cambió y hay que abrirlo con un
            # navegador", es "a esta IP no le contesto" — y Chrome sale por la
            # MISMA IP. Lo unico que se consigue es tocar la puerta otra vez, que
            # es justo lo que este archivo lleva escrito desde el 4 sep: insistir
            # es lo que convierte un bloqueo temporal en definitivo.
            #
            # Danny (17 sep 2026): "eso no deberia pasar o al menos tardar tanto
            # en recuperarse porque eso daña el negocio". Medido ese mismo dia:
            # TwinSpires empezo a devolver 403 a las 16:20 y el daemon paso a
            # levantar Chrome cada minuto —ademas de que Chrome se caia al
            # arrancar por falta de memoria—, o sea horas ciego tocando la puerta.
            #
            # La espera ya existia, pero solo se llegaba a ella DESPUES de armar
            # Chrome y fallar tres veces dentro. Ahora se aparta en cuanto el
            # propio HTTP dice que nos estan rechazando.
            if _BLOQUEO["visto"] and drv is None:
                ciclos_secos += 1
                _ESCALERA = (120, 300, 900, 1800, 3600)
                _espera = _ESCALERA[min(ciclos_secos - 1, len(_ESCALERA) - 1)]
                _ip = _ip_salida(cache=0) or "?"
                if _ip != "?":
                    _IPS_QUEMADAS[_ip] = time.time()
                log.error("BLOQUEADOS por TwinSpires (HTTP) con la IP %s. Sin "
                          "Chrome y sin pedir nada durante %d min.", _ip, _espera // 60)
                # EL AVISO LLEVA LA SOLUCION. "TwinSpires se cayo" no le dice a
                # nadie que hacer; esto si, y es lo que de verdad lo arregla en un
                # minuto. El texto viaja al latido, de ahi a la pantalla de salud
                # y de ahi al mensaje de Telegram.
                # EL AVISO TIENE QUE DECIR LA VERDAD, NO UNA VERDAD DE AYER.
                #
                # Danny (20 sep 2026): "la ip que dice en la notificacion no es la
                # del vpn... que paso ahi". Pasaba esto: el aviso SIEMPRE decia
                # "cambia de servidor en el VPN", y nombraba una IP que el no
                # reconocia porque el VPN las estaba rotando solo. Mandarlo a
                # cambiar de servidor cuando el servidor ya cambia solo es
                # mandarlo justo para el lado contrario.
                _n_ips = _ips_recientes()
                if not _IP_SALIDA["fresco"]:
                    _texto = ("TwinSpires nos rechaza. No se pudo confirmar por qué "
                              "IP estamos saliendo (la última conocida era %s) · "
                              "reintento en %d min" % (_ip, _espera // 60))
                elif _n_ips >= 3:
                    _texto = ("TwinSpires nos rechaza. El VPN está cambiando de IP "
                              "solo: %d direcciones distintas en media hora (ahora "
                              "%s). Déjalo en una IP fija — rotando parecemos un "
                              "robot y nos rechazan todas · reintento en %d min"
                              % (_n_ips, _ip, _espera // 60))
                else:
                    _texto = ("TwinSpires bloqueó esta IP (%s): cambia de servidor "
                              "en el VPN y vuelve solo · reintento en %d min"
                              % (_ip, _espera // 60))
                _latido(False, _texto)
                _BLOQUEO["visto"] = False      # se vuelve a mirar al reintentar
                if _esperar_apartado(_espera, "TwinSpires nos bloqueó; esperando"):
                    ciclos_secos = 0           # otra IP: se empieza de cero
                continue

            if fallos_http == 3 and drv is None:
                log.warning("HTTP falló 3 veces: se cae al respaldo por Chrome.")

            # ── RESPALDO: el camino de siempre, con navegador ─────────────────
            if drv is None:
                _matar_chrome_previo()
                log.info("Lanzando Chrome (undetected)...")
                drv = _crear_driver()
                drv.get(URL)
                _ocultar_chrome()               # ocultar tras navegar
                time.sleep(12)  # dejar que Kasada valide
                _ocultar_chrome()               # por si reapareció durante la carga
                # Una vez validados, SOLTAR la aplicación de TwinSpires.
                #
                # Lo que hace falta de esa página son las cookies de Kasada, no la
                # página en sí: es una aplicación viva que sigue sondeando y
                # redibujando el cartel entero, y su memoria crece sola ~100 MB por
                # minuto aunque nosotros no le pidamos nada. Eso terminaba en
                # `script timeout` a los pocos minutos.
                #
                # Se pasa a un archivo mínimo del MISMO dominio: las cookies siguen
                # valiendo, el `fetch` relativo resuelve igual, y no queda ninguna
                # aplicación corriendo. Si esa navegación fallara, se sigue con la
                # página completa —peor, pero funciona— en vez de quedarse sin nada.
                try:
                    drv.get(URL_LIVIANA)
                    _ocultar_chrome()
                except Exception:
                    log.warning("No se pudo soltar la app; se sigue con la pagina completa.")
                nacido = time.time()
                log.info("Chrome listo, validado por Kasada.")

            # Reciclaje periódico: cierra y reabre Chrome cada 30 min para que los
            # procesos/memoria no crezcan en corridas largas de días.
            if nacido and time.time() - nacido > RECICLAR_SEG:
                log.info("Reciclando Chrome (mantenimiento).")
                try: drv.quit()
                except Exception: pass
                _matar_chrome_previo()
                drv = None
                continue

            pistas = _leer_estados(drv)
            if pistas is None:
                fallos += 1
                _latido(False, "Chrome tampoco trajo pistas (%d fallos)" % (fallos + 1))
                log.warning("fetch falló (%d). Recargando página...", fallos)
                try:
                    # Kasada a veces deja la página "validada" pero con el fetch
                    # trabado; un refresh() re-dispara la validación sin recrear
                    # todo el Chrome (más rápido y menos procesos).
                    drv.refresh()
                    time.sleep(10)
                    _ocultar_chrome()
                except Exception:
                    try:
                        drv.get(URL); time.sleep(10); _ocultar_chrome()
                    except Exception:
                        pass
                if fallos >= 3:
                    try: drv.quit()
                    except Exception: pass
                    _matar_chrome_previo()
                    drv = None
                    fallos = 0
                    ciclos_secos += 1
                    # ESPERAR ANTES DE VOLVER. Aca no habia ninguna espera: se
                    # mataba Chrome y en la vuelta siguiente se levantaba otro,
                    # o sea un Chrome nuevo cada dos minutos, para siempre. Eso
                    # es lo que costo dos IPs.
                    if _BLOQUEO["visto"]:
                        # APARTARSE, PERO NO MEDIA HORA DE ENTRADA.
                        #
                        # Danny (17 sep 2026): "las caidas se deben detectar en el
                        # momento y buscar la solucion, no puede ser que tenga que
                        # esperar 30 minutos, en 30 minutos pueden pasar muchas
                        # cosas que dañan el negocio". Tiene razon: media hora
                        # ciego es media hora de carreras cerrando por el tope.
                        #
                        # Lo que costo dos IPs no fue "reintentar": fue levantar
                        # un CHROME NUEVO cada dos minutos y machacar el sitio sin
                        # parar. Una sola peticion cada un par de minutos no es
                        # eso. Asi que la escalera empieza corta y sube: 2, 5, 15,
                        # 30 minutos, tope una hora — y en cualquier punto, si
                        # cambia la IP, se reintenta al instante.
                        _ESCALERA = (120, 300, 900, 1800, 3600)
                        _espera = _ESCALERA[min(ciclos_secos - 1, len(_ESCALERA) - 1)]
                        log.error("BLOQUEADOS por TwinSpires. Sin Chrome y sin "
                                  "pedir nada durante %d min. Insistir es lo que "
                                  "convierte un bloqueo temporal en definitivo.",
                                  _espera // 60)
                        _latido(False, "TwinSpires nos bloqueó; esperando %d min"
                                       % (_espera // 60))
                        _BLOQUEO["visto"] = False   # se vuelve a mirar al reintentar
                        _motivo_espera = "TwinSpires nos bloqueó; esperando"
                    else:
                        # Fallo normal: 1, 2, 4, 8... minutos, tope 2 horas.
                        _espera = min(60 * (2 ** (ciclos_secos - 1)), 7200)
                        log.warning("Demasiados fallos (%d ciclos seguidos): "
                                    "se reintenta en %d min.",
                                    ciclos_secos, max(_espera // 60, 1))
                        _motivo_espera = "sin leer nada; esperando"
                    # La espera LATIENDO y mirando la IP: ver `_esperar_apartado`.
                    if _esperar_apartado(_espera, _motivo_espera):
                        ciclos_secos = 0
                continue

            fallos = 0
            ciclos_secos = 0        # volvio a leer: se olvida el castigo
            _BLOQUEO["visto"] = False
            _escribir(pistas)
            _latido(True)
            n_off = sum(1 for p in pistas.values() for s in p.values() if s == "Off")
            log.info("[%s] %d pistas · %d en Off",
                     time.strftime("%H:%M:%S"), len(pistas), n_off)
            _dormir(INTERVALO)

        except KeyboardInterrupt:
            break
        except Exception:
            log.exception("Error en el bucle principal del daemon:")
            try:
                if drv: drv.quit()
            except Exception:
                pass
            drv = None
            time.sleep(5)

    try:
        if drv: drv.quit()
    except Exception:
        pass
    try:
        os.remove(LOCK_PATH)
    except Exception:
        pass


if __name__ == "__main__":
    main()
