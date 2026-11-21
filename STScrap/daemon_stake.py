# -*- coding: utf-8 -*-
"""
Daemon STAKE — CIERRE de apuestas por la señal "Closed"/"Abandoned" de Stake.

Reemplaza al userscript de Tampermonkey: en vez de que el usuario tenga la pestaña
de Stake abierta TODO el tiempo (que Stake podría ver raro), este daemon abre Stake
en su PROPIO Chrome oculto y aislado (undetected-chromedriver, que está hecho para
pasar el Cloudflare de Stake), lee la lista de carreras y detecta cuando una pasa a
"Closed" (arrancó → cerrar apuestas) o "Abandoned" (suspendida → reembolsar).

Escribe a los MISMOS archivos que ya lee StableTrackPro:
  - stake_cerradas.json        → {"<slug_norm>|<num>": epoch}   (Closed)
  - carreras_suspendidas.json  → {"<slug_norm>|<num>": epoch}   (Abandoned)

Primer arranque: la ventana sale VISIBLE hasta que pase el Cloudflare (y el login si
hace falta) y se vea la lista de carreras; ahí se OCULTA sola y corre en segundo plano.
El perfil es dedicado y persistente, así que la validación de Cloudflare / la sesión se
guardan y en los siguientes arranques ya entra directo (oculto).
"""
import os, sys, time, json, re, subprocess, tempfile, traceback

# La app (StableTrackPro) vive aquí y lee los archivos desde su propia carpeta.
# La carpeta del programa es la de ARRIBA: desde el 5 sep 2026 STScrap/ vive
# DENTRO de stabletrack/, no al lado. Ya no depende de como se llame esa
# carpeta -- subir un nivel da siempre con el programa, se llame como se llame
# en el VPS.
APP_DIR    = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".."))
OFF_PATH   = os.path.join(APP_DIR, "stake_cerradas.json")        # Closed  → cerrar
SUSP_PATH  = os.path.join(APP_DIR, "carreras_suspendidas.json")  # Abandoned → reembolsar
# "interim" de Stake: la llegada esta pero todavia NO es oficial (llegada
# provisional, o un reclamo en curso). Se borra al llegar "final".
PROV_PATH  = os.path.join(APP_DIR, "stake_provisional.json")
LOCK_PATH  = os.path.join(APP_DIR, "stake_daemon.lock")          # PID para el watchdog
HB_PATH    = os.path.join(APP_DIR, "stake_daemon.hb")            # heartbeat (salud del daemon)
URL_FILE   = os.path.join(APP_DIR, "stake_url.txt")              # URL configurable sin tocar código
PROXY_FILE = os.path.join(APP_DIR, "stake_proxy.txt")            # proxy SOLO para el Chrome del daemon

# URLs de las listas de carreras de Stake (muestran Open/Closed/Abandoned). Se pueden
# sobreescribir poniendo una URL por línea en stake_url.txt. Por defecto: galope + harness.
URLS_DEFECTO = [
    "https://stake.com/sports/racing/horse-racing/all/calendar/today",
    "https://stake.com/sports/racing/harness/all/calendar/today",
]

INTERVALO = 1.0    # segundos entre lecturas del DOM (cierre casi instantáneo)
TTL_SUSP  = 4 * 3600

# Perfil de Chrome DEDICADO y aislado (nunca toca el Chrome personal del usuario).
#
# Y FUERA DE TEMP. Estaba en la carpeta temporal de Windows, que es justo la que
# se borra sola: la limpieza de disco, "liberar espacio", algunas
# actualizaciones. Ahi viven las cookies de Cloudflare y la sesion de Stake, o
# sea que cada limpieza costaba volver a pasar el reto a mano.
#
# Danny (17 sep 2026): "stake no pide cloudfare cada tanto, eso es mentira
# porque yo lo dejaba dias y hasta semanas completas con otro bot y nunca me lo
# volvia a pedir". Exacto: la sesion dura semanas. Lo que no duraba era la
# carpeta donde la guardabamos.
#
# Se conserva el nombre de la carpeta (`_MARCADOR`) porque es lo que distingue
# NUESTRO Chrome del personal al buscar procesos.
PERFIL_DIR = os.path.join(APP_DIR, "stabletrack_stake_chrome")
_MARCADOR  = "stabletrack_stake_chrome"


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
            if os.path.isdir(ruta):
                # Quedo algo: alguien la tiene tomada. Se dice, no se calla.
                _q = sum(os.path.getsize(os.path.join(r, a))
                         for r, _d, _as in os.walk(ruta) for a in _as
                         if os.path.exists(os.path.join(r, a)))
                if _q > 1024 * 1024:
                    print("[LIMPIEZA] %s no se pudo borrar del todo: quedan %d MB"
                          % (rel, _q // (1024 * 1024)), flush=True)
                    fuera -= _q
        except Exception:
            pass
    if fuera:
        print("[LIMPIEZA] %d MB de cache de Chrome liberados" % (fuera // (1024 * 1024)),
              flush=True)
    return fuera




def _leer_proxy():
    """Proxy (ej. 'http://user:pass@ip:puerto' o 'socks5://ip:puerto') SOLO para el
    Chrome del daemon, desde stake_proxy.txt. Así el daemon sale por un país que abre
    Stake (Japón/Rumania/…) mientras el sistema/VPS sigue en USA para TVG/TwinSpires.
    Vacío = sin proxy (usa la conexión del sistema)."""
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


def _leer_urls():
    """Lista de URLs a vigilar (una por línea en stake_url.txt, o las de defecto)."""
    try:
        if os.path.exists(URL_FILE):
            us = [ln.strip() for ln in open(URL_FILE, encoding="utf-8").read().splitlines()
                  if ln.strip().startswith("http")]
            if us:
                return us
    except Exception:
        pass
    return list(URLS_DEFECTO)


def _adquirir_instancia_unica() -> bool:
    """UN SOLO daemon de Stake a la vez, en Windows y en Linux.

    Esto era un mutex de Windows con `except Exception: return True` al final.
    En Windows funciona; en Linux la primera linea revienta —no existe
    `ctypes.WinDLL`— y esa captura dejaba arrancar SIN candado, callada. O sea
    que al mudarnos al servidor podrian correr dos lectores a la vez, que es la
    forma exacta del problema que costo una IP.

    Ahora el candado vive en `candado_unico`, que usa el mutex en Windows y
    `flock` en Linux, y DICE por la salida cuando no puede ponerlo.
    """
    import candado_unico
    return candado_unico.adquirir("stake")


def _nuestros_chrome_pids():
    """PIDs de los chrome.exe de NUESTRO perfil (marcador). Nunca el Chrome personal."""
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


def _chromedrivers_huerfanos():
    """Los `undetected_chromedriver.exe` que quedaron sin dueño.

    EL QUE ABRE CHROME NO ES CHROME. Entre el daemon y el navegador hay un
    proceso intermedio —el chromedriver— y la limpieza de aqui abajo solo miraba
    `chrome.exe`: cada vez que el daemon relanzaba el navegador, su chromedriver
    viejo se quedaba vivo para siempre. Medido el 17 sep 2026: 63 colgados desde
    el dia anterior, 628 MB, mas 70 ventanas de consola detras de ellos (otros
    443 MB). Mas de un giga de basura en una maquina de 8.

    Se matan SOLO los huerfanos: los que tienen padre vivo estan trabajando. Y
    solo los de esa ruta, que es la que usa undetected_chromedriver y en este
    proyecto no la usa nadie mas.
    """
    try:
        ps = ("$vivos = Get-Process | ForEach-Object { $_.Id }; "
              "Get-CimInstance Win32_Process -Filter \"Name='undetected_chromedriver.exe'\" | "
              "Where-Object { $vivos -notcontains $_.ParentProcessId } | "
              "ForEach-Object { $_.ProcessId }")
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stderr=subprocess.DEVNULL, timeout=20, encoding="utf-8", errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return [x.strip() for x in out.splitlines() if x.strip().isdigit()]
    except Exception:
        return []


def _matar_chrome_previo():
    """Mata los restos del daemon: chrome huérfano de NUESTRO perfil y los
    chromedriver que se quedaron sin dueño. No toca el Chrome personal."""
    pids = _nuestros_chrome_pids()
    drivers = _chromedrivers_huerfanos()
    for pid in pids + drivers:
        try:
            subprocess.run(["taskkill", "/F", "/PID", pid],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    if pids:
        print(f"Limpiados {len(pids)} chrome huérfanos del daemon Stake.")
    if drivers:
        print(f"Limpiados {len(drivers)} chromedriver sin dueño.")


def _ocultar_chrome(drv=None):
    """Oculta (SW_HIDE) las ventanas de NUESTRO Chrome. Solo nuestro perfil.

    EN EL SERVIDOR (Linux) NO SE ESCONDE. Se probo el 6 nov 2026 sacarla de la
    pantalla y Danny la quiere VER: "Lo que yo queria era poder verlo". Alli la
    pantalla es virtual y no estorba a nadie, asi que queda a la vista.
    """
    if os.name != "nt":
        return 0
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


def _mostrar_chrome(drv=None):
    """Vuelve a SACAR la ventana de nuestro Chrome, y la trae al frente.

    FALTABA, Y DEJABA UNA PETICION IMPOSIBLE. El daemon esconde su Chrome en
    cuanto ve carreras, y no habia forma de volver a mostrarlo: si mas tarde la
    sesion caducaba o Cloudflare volvia a preguntar, el daemon se ponia a pedir
    "inicia sesion en la ventana de Stake" con la ventana ESCONDIDA. La pantalla
    de salud decia lo mismo, y no habia ninguna ventana que abrir.

    Danny (17 sep 2026): "stake despues de presionar el cloudfare para pasar, se
    cierra la ventana y actualmente sale como que no esta leyendo nada de ahi".
    No se cerraba: se escondia, y ya no volvia.

    Y SEGUIA SIN VOLVER. Danny (20 sep 2026): "el Chrome de stake no se ha
    abierto, no ha pasado nada". Tenia razon otra vez, y el motivo es que esto
    solo hacia SW_RESTORE: des-minimiza, pero NO MUEVE la ventana.

    Cuando el daemon arranca sin necesidad de login, su Chrome nace en
    `--window-position=-3200,-3200` —fuera de la pantalla, a proposito—. Si mas
    tarde caduca la sesion, esta funcion lo "mostraba"... en -3200,-3200. O sea
    que no se veia nada, exactamente igual que antes, mientras la pantalla de
    salud pedia iniciar sesion en una ventana que no existe en ningun sitio
    alcanzable. La propia `_crear_driver` ya lo tenia escrito para otro caso
    ("la ventana del login abria fuera de la pantalla, donde no se puede ni
    agarrar ni maximizar"); aqui faltaba.

    Asi que ahora se la trae a mano a una posicion visible antes de levantarla.

    EN EL SERVIDOR (Linux) NO HAY ventanas de Windows que mover: lo de abajo
    fallaba callado y la ventana se quedaba en -3200,-3200. Danny (6 nov 2026):
    "al entrar por el arreglo de fuentes y el servidor, sale es una pantalla
    negra y no las pestañas de chrome para recuperar". Pasaba despues de cada
    reciclaje de Chrome. Alli se mueve con el propio Chrome (`drv`).
    """
    if os.name != "nt":
        try:
            if drv is not None:
                drv.set_window_rect(x=0, y=0, width=1200, height=860)
                return 1
        except Exception:
            pass
        return 0
    try:
        import ctypes
        from ctypes import wintypes
        pids = {int(x) for x in _nuestros_chrome_pids()}
        if not pids:
            return 0
        user32 = ctypes.windll.user32
        contador = [0]
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, lparam):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids and user32.GetWindow(hwnd, 4) == 0:   # GW_OWNER
                user32.ShowWindow(hwnd, 9)      # SW_RESTORE
                # A LA PANTALLA, A MANO. Sin esto la ventana se "restaura" en el
                # sitio donde nacio, que cuando arranca oculta es -3200,-3200.
                user32.MoveWindow(hwnd, 80, 60, 1200, 860, True)
                user32.SetForegroundWindow(hwnd)
                contador[0] += 1
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        return contador[0]
    except Exception:
        return 0


def _norm(nombre: str) -> str:
    """Normaliza el slug de pista igual que _norm_pista en la app (minúsculas y solo
    letras/números) para que casen slug de Stake <-> nombre de la DB/TVG."""
    if not nombre:
        return ""
    s = nombre.lower()
    s = (s.replace("á", "a").replace("é", "e").replace("í", "i")
           .replace("ó", "o").replace("ú", "u").replace("ñ", "n"))
    return re.sub(r"[^a-z0-9]", "", s)


def _chrome_major():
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
    # EN EL SERVIDOR (Linux) TAMBIEN. Solo se buscaba en las rutas de Windows:
    # en el VPS no se encontraba, uc no sabia que version pedir y se bajaba el
    # controlador mas nuevo. El 3 nov 2026 ese fue el 157 con Chrome 156
    # instalado: "This version of ChromeDriver only supports Chrome version 157",
    # Chrome no abria y Stake se cayo (la pantalla del servidor quedo en negro).
    import shutil
    for exe in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        ruta = shutil.which(exe)
        if not ruta:
            continue
        try:
            out = subprocess.check_output([ruta, "--version"], stderr=subprocess.DEVNULL,
                                          timeout=10, encoding="utf-8", errors="ignore")
            m = re.search(r"(\d+)\.\d+", out or "")
            if m:
                return int(m.group(1))
        except Exception:
            pass
    return None


def _crear_driver(visible: bool):
    """Crea el Chrome del daemon. Si visible=False sale fuera de pantalla (para
    ocultarlo); si visible=True sale en pantalla (primer arranque: pasar Cloudflare/login)."""
    import undetected_chromedriver as uc
    opts = uc.ChromeOptions()
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--mute-audio")
    opts.add_argument("--window-size=1200,860")
    # En el servidor (Linux) la pantalla es virtual: siempre a la vista. Tras el
    # reciclaje de mantenimiento nacia en -3200,-3200 y la pantalla del servidor
    # salia NEGRA (Danny, 6 nov 2026).
    if os.name != "nt":
        visible = True
    if not visible:
        opts.add_argument("--window-position=-3200,-3200")  # fuera de pantalla
    else:
        # EN PANTALLA, y dicho explícitamente. Sin esta línea Chrome reusaba la
        # posición que quedó guardada en el perfil de las corridas ocultas
        # (-3200,-3200): la ventana del login abría fuera de la pantalla, donde no
        # se puede ni agarrar ni maximizar, y era imposible iniciar sesión.
        opts.add_argument("--window-position=80,60")
    # CRÍTICO para ventana oculta: sin esto Chrome throttlea el JS al creerse en 2º plano.
    opts.add_argument("--disable-renderer-backgrounding")
    opts.add_argument("--disable-backgrounding-occluded-windows")
    # Sin los modelos que Chrome se baja solo (segmentation_platform y los de
    # "optimization guide"): en el servidor llegaron a 470 MB y este Chrome
    # abre siempre la misma pagina (Danny, 3 nov 2026: el disco bajo 2,5 GB).
    opts.add_argument("--disable-features=Translate,CalculateNativeWinOcclusion,"
                      "SegmentationPlatform,OptimizationGuideModelDownloading,"
                      "OptimizationHints,OptimizationHintsFetching,"
                      "OptimizationTargetPrediction")
    opts.add_argument("--disable-background-networking")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-background-timer-throttling")
    opts.add_argument(f"--user-data-dir={PERFIL_DIR}")
    # Tope a la cache: este Chrome abre siempre la misma pagina, no
    # necesita guardar medio internet. Sin esto crecia sin limite.
    opts.add_argument("--disk-cache-size=33554432")      # 32 MB
    opts.add_argument("--media-cache-size=8388608")      # 8 MB
    # Proxy dedicado (si hay): SOLO este Chrome sale por el país que abre Stake; el
    # resto del sistema/VPS (TVG/TwinSpires) sigue por su conexión USA. Es lo que
    # permite el modo sin-pestañas en el VPS sin VPN de navegador.
    _proxy = _leer_proxy()
    if _proxy:
        opts.add_argument(f"--proxy-server={_proxy}")
        print(f"Usando proxy dedicado: {_proxy.split('@')[-1]}")
    _kw = {"options": opts, "headless": False, "user_data_dir": PERFIL_DIR}
    _major = _chrome_major()
    if _major:
        _kw["version_main"] = _major
    drv = uc.Chrome(**_kw)
    drv.set_script_timeout(30)
    if visible:
        # Cinturón y tirantes: además del argumento de arranque, se la trae a
        # pantalla y se maximiza ya creada. Chrome a veces restaura la geometría
        # del perfil por encima del argumento, y esta ventana existe para que una
        # persona la use — tiene que quedar a la vista y agarrable.
        try:
            drv.set_window_position(80, 60)
            drv.maximize_window()
        except Exception:
            pass
    return drv


# JS que porta EXACTAMENTE la lógica del userscript: recorre los enlaces /meeting/ de
# la lista, saca slug+numero del href y detecta "closed"/"abandoned" en el texto.
#
# OJO: Stake, al detectar la IP de EEUU (la que usamos para TVG/TwinSpires), redirige
# la página SOLO a la versión en ESPAÑOL (stake.com/es/...) — no depende del idioma
# del navegador ni de un header Accept-Language, es geolocalización de IP. Confirmado
# en vivo: una carrera cerrada mostraba literalmente el texto "cerrado", nunca
# "closed". Por eso hay que matchear también las palabras en español, o el daemon
# corriendo desde EEUU no detecta NINGÚN cierre. Si en el futuro se agrega un proxy
# de otro país (ej. Japón) puede aparecer en OTRO idioma más — si eso pasa, hay que
# sumar esas palabras acá también.
# EL MISMO VOCABULARIO QUE LAS OTRAS DOS FUENTES.
#
# La lista de Stake vivia escrita a mano DENTRO de la cadena de JavaScript, y se
# quedo atras: no conocia "postponed" ni "no contest". Una carrera que TVG daba
# por nula seguia abierta en Stake por no compartir el diccionario. Ahora el
# patron se genera desde vocabulario_fuentes.py.
try:
    sys.path.insert(0, APP_DIR)
    from vocabulario_fuentes import patron_javascript as _patron_void
    _VOID_JS = "/%s/i" % _patron_void()
except Exception:
    _VOID_JS = ("/\\b(abandon|cancel|postpon|suspend|called\\s+off|no\\s+contest"
                "|nocontest|anulad|pospuest|void)/i")

# LA PAGINA ENTERA CABE EN LA VENTANA. Danny (5 nov 2026): "en Stake la 2 de
# Mahoning ya aparece como Closed y en StableTrack aparecio abierta por varios
# segundos mas". Stake solo carga las pistas que estan a la vista: en el
# servidor la ventana es de 1200x860 y la pagina mide ~1500, asi que la lectura
# de cada segundo no veia las de abajo, y su cierre esperaba al barrido de cada
# 20 s (Mahoning c2 se vio justo en uno: 17:48:38). Achicada, caben todas y se
# leen cada segundo. Solo cuando ya se ve la lista: la verificacion de
# Cloudflare sale en la misma direccion y esa se deja a su tamaño.
_ZOOM_JS = r"""
if (document.querySelector('a[href*="/meeting/"]')) {
  if (document.documentElement.style.zoom !== '0.35') document.documentElement.style.zoom = '0.35';
}
"""


_SCAN_JS = r"""
const out = [];
document.querySelectorAll('a[href*="/meeting/"]').forEach((a) => {
  if (a.closest('nav, [class*="sidebar"]')) return;
  const m = (a.href || '').match(/\/meeting\/\d+-[^/]+\/\d+-([a-z0-9-]+?)-r(\d+)-/i);
  if (!m) return;
  const txt = (a.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
  let st = null;
  if (__VOID__.test(txt)) st = 'suspendida';
  else if (/\b(closed|cerrado|cerrada)\b/.test(txt)) st = 'off';
  // SE GUARDA LA CARRERA AUNQUE ESTE ABIERTA (status null).
  //
  // Antes era `if (st) out.push(...)`: solo entraban las cerradas o
  // suspendidas. Y como la lista de "pistas que cubre Stake" se arma a partir
  // de esto, una pista solo aparecia cuando YA tenia una carrera cerrada en
  // pantalla. Stake mostraba ocho pistas y el programa creia que cubria una.
  //
  // Danny (16 sep 2026): "lo de stake no se por que esta asi si en stake hay
  // muchas mas pistas tanto de trote como de harness". Tenia razon: no era que
  // Stake tuviera pocas, era que solo se contaban las que ya habian cerrado.
  //
  // Quien decide que carrera esta cerrada sigue siendo `status`, que no cambia.
  out.push({track: m[1], num: parseInt(m[2], 10), status: st});
});
return JSON.stringify(out);
""".replace("__VOID__", _VOID_JS)


_BARRIDO_JS = r"""
// BAJA LA PAGINA HASTA EL FONDO DE VERDAD, Y VA RECOGIENDO.
//
// El calendario de Stake carga las pistas a medida que uno baja: lo que esta
// debajo del borde de la pantalla NO EXISTE en el documento hasta que se llega
// ahi. Leyendo solo lo visible se veia un tercio.
//
// Danny (17 sep 2026): "hacia abajo estan todas las demas".
//
// LA PRIMERA VERSION SE QUEDABA CORTA: bajaba de pantalla en pantalla y se
// cortaba tras unos pasos sin novedad, asi que en una pagina larga terminaba
// antes de tiempo (286 carreras de las que hay). Esta va al FONDO de una vez y
// espera a que la pagina CREZCA — que es la senal de que cargo mas—, y solo se
// da por terminada cuando ni crece ni aparece nada nuevo tres veces seguidas.
//
// Se recoge en cada vuelta, no solo al final, por si la lista suelta lo que
// queda arriba. Y al terminar se vuelve al principio.
const cb = arguments[arguments.length - 1];
const encontrados = new Map();
const recoger = () => {
  document.querySelectorAll('a[href*="/meeting/"]').forEach((a) => {
    if (a.closest('nav, [class*="sidebar"]')) return;
    const m = (a.href || '').match(/\/meeting\/\d+-[^/]+\/\d+-([a-z0-9-]+?)-r(\d+)-/i);
    if (!m) return;
    const txt = (a.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
    let st = null;
    if (__VOID__.test(txt)) st = 'suspendida';
    else if (/\b(closed|cerrado|cerrada)\b/.test(txt)) st = 'off';
    encontrados.set(m[1] + '|' + m[2], {track: m[1], num: parseInt(m[2], 10), status: st});
  });
};
// QUIEN SCROLLEA NO ES LA VENTANA. La lista de Stake vive dentro de un div con
// su propia barra: `window.scrollTo` no la mueve ni un pixel, y
// `document.body.scrollHeight` se queda en el alto de la pantalla (773 px,
// medido). Por eso el barrido se daba por terminado en tres vueltas.
//
// Se busca el contenedor DE VERDAD: subiendo desde el primer enlace de carrera,
// el primer antepasado que tenga mas contenido del que muestra. Si no hay
// ninguno —la pagina scrollea normal— se usa la ventana, como antes.
const buscarCaja = () => {
  const a = document.querySelector('a[href*="/meeting/"]');
  for (let e = a; e; e = e.parentElement) {
    if (e.scrollHeight > e.clientHeight + 50) {
      const ov = getComputedStyle(e).overflowY;
      if (ov === 'auto' || ov === 'scroll' || e === document.scrollingElement) return e;
    }
  }
  return document.scrollingElement || document.documentElement;
};
let caja = buscarCaja();
const bajar = () => {
  if (caja === document.scrollingElement || caja === document.documentElement) {
    window.scrollTo(0, document.body.scrollHeight);
  } else {
    caja.scrollTop = caja.scrollHeight;
  }
};
const altoDe = () => (caja && caja.scrollHeight) || document.body.scrollHeight;
const alPrincipio = () => {
  if (caja && caja.scrollTop !== undefined) caja.scrollTop = 0;
  window.scrollTo(0, 0);
};
let vueltas = 0, quietas = 0, altoAntes = 0, cuantosAntes = 0;
const paso = () => {
  recoger();
  // La caja puede aparecer despues (la pagina termina de armarse): se rebusca
  // mientras no se haya encontrado una de verdad.
  if (caja === document.scrollingElement || caja === document.documentElement) caja = buscarCaja();
  const alto = altoDe();
  const crecio = alto > altoAntes + 20;
  const hayNuevo = encontrados.size > cuantosAntes;
  quietas = (crecio || hayNuevo) ? 0 : quietas + 1;
  altoAntes = alto; cuantosAntes = encontrados.size;
  // Tres vueltas sin crecer NI traer nada nuevo = se acabo la pagina. El tope de
  // 60 vueltas (unos 30 s) es para que una pagina rota no cuelgue al lector.
  if (quietas >= 3 || ++vueltas > 60) {
    const alFinal = encontrados.size;
    alPrincipio();
    setTimeout(() => {
      recoger();
      cb(JSON.stringify({items: [...encontrados.values()], al_final: alFinal,
                         al_volver: encontrados.size, vueltas: vueltas, alto: alto}));
    }, 200);
    return;
  }
  bajar();
  setTimeout(paso, 450);          // darle tiempo a que cargue el siguiente trozo
};
paso();
""".replace("__VOID__", _VOID_JS)

INTERVALO_BARRIDO = 20.0     # s entre barridos completos con scroll
_ultimo_barrido = [0.0]

# LO QUE LEE CADA PESTAÑA, PARA QUE SE PUEDA VER.
#
# Danny (30 oct 2026): "ahora stake sale como bien conectado porque no distingue
# que se debe pasar en las dos, eso es un error".
#
# El fallo que describia -dar la cosa por buena con UNA pestaña- ya se arreglo,
# pero le quedaba un problema de fondo: no tenia NINGUNA forma de comprobarlo.
# El semaforo decia "leyendo" y habia que creerselo. Esto guarda, por pestaña, su
# direccion y cuantas carreras vio, y la pagina de Fuentes lo muestra: asi se ve
# "galope 380 · trote 170" en vez de una palabra.
#
# Y tapa el hueco que quedaba: una pestaña sin reto y con CERO carreras se veia
# igual que "hoy no corre nada de eso". Siguen siendo indistinguibles para el
# programa -no puede saber si Stake tiene trote hoy-, pero ahora el cero esta a
# la vista de quien si lo sabe.
_POR_PESTANA = []

# UNA PESTAÑA QUE CAE DE GOLPE SE RECARGA SOLA.
#
# Revisando la salud el 12 nov 2026: despues del reciclaje de mantenimiento de
# las 11:24, la pestaña de galope quedo en otra pagina de Stake ("Next to Jump")
# y leia 6 carreras en vez de 402. Asi estuvo media hora, hasta el reciclaje
# siguiente, y nadie se entero: la salud solo miraba si una pestaña estaba en 0.
#
# Se recuerda cuantas carreras dio cada pestaña en las ultimas 2 horas. Si de
# pronto da menos de la cuarta parte de eso, se recarga.
#
# Y SE SIGUE RECARGANDO MIENTRAS SIGA BAJA, cada 3 minutos, tambien si cae a 0.
# Danny (17 nov 2026): "Stake esta caido, da un error 404 y luego vuelve solo".
# Antes, si despues de UNA recarga seguia baja, se tomaba como "el nivel nuevo"
# y no se insistia hasta la renovacion de cada media hora: ese dia una de las
# dos pestañas leyo 0 a 6 carreras 16 veces, varias de 19 a 30 minutos, porque
# la pagina de Stake seguia en su error cuando se recargo. Si de verdad hay
# menos carreras (fin del dia), el maximo de las ultimas 2 horas va bajando solo.
_HIST_PESTANA = {}      # url sin "?..." -> [(instante, carreras), ...]
_RECARGA_PESTANA = {}   # url sin "?..." -> instante de la ultima recarga
_VENTANA_HIST = 2 * 3600
_CAIDA = 0.25
_MIN_PARA_VIGILAR = 40
_ENTRE_RECARGAS = 180


def _vigilar_caida(drv, h, url, n):
    """Anota lo que leyo la pestaña y la recarga si cayo de golpe. Devuelve el
    maximo reciente de esa pestaña (para que lo vea la salud)."""
    clave = (url or "").split("?")[0]
    nombre = ("galope" if "horse-racing" in clave else
              "trote" if "harness" in clave else clave)
    ahora = time.time()
    hist = [x for x in _HIST_PESTANA.get(clave, []) if ahora - x[0] < _VENTANA_HIST]
    maximo = max([c for _, c in hist] + [0])
    ultima = _RECARGA_PESTANA.get(clave, 0)
    if 0 <= n < maximo * _CAIDA and maximo >= _MIN_PARA_VIGILAR:
        if ultima and ahora - ultima < _ENTRE_RECARGAS:
            return maximo                    # recargada hace poco: se espera
        else:
            print("[RECARGA] la pestaña de %s cayo a %d carreras (tenia %d): se recarga"
                  % (nombre, n, maximo), flush=True)
            _RECARGA_PESTANA[clave] = ahora
            # PRIMERO SE REENGANCHA EL ESCUCHA EN VIVO, DESPUES SE RECARGA. El 12
            # nov 2026, tras una recarga, los cierres al instante de galope
            # dejaron de llegar y Parx 4 cerro por la lectura lenta, unos minutos
            # tarde. Chrome solo le cuenta al escucha lo que pasa por las
            # conexiones que la pagina abre DESPUES de engancharse, asi que el
            # orden importa: se suelta y se vuelve a enganchar, se espera a que
            # este listo, y recien ahi la pagina se abre de nuevo.
            _escucha["reconectar"] = True
            time.sleep(7)
            try:
                drv.switch_to.window(h)
                # A LA DIRECCION LIMPIA, no "refresh": la pestaña se va sola a otra
                # pagina de Stake y su direccion trae la redireccion de region
                # ("...&dir=redirect&modal=..."); recargar eso es volver a caer.
                drv.get(clave)
            except Exception:
                pass
            _HIST_PESTANA[clave] = hist      # lo bajo NO entra al historial
            return maximo
    elif n >= maximo * _CAIDA:
        _RECARGA_PESTANA.pop(clave, None)    # lee bien: la recarga, si hubo, sirvio
    hist.append((ahora, n))
    _HIST_PESTANA[clave] = hist
    return max(maximo, n)


def _barrer_con_scroll(drv):
    """Recorre el calendario ENTERO de cada pestaña, bajando. Devuelve la lista
    combinada, o None si no se pudo en ninguna."""
    combinado, algo, cuantas = [], False, 0
    _detalle = []
    _pestanas = []
    for h in _handles_activos(drv):
        _url = ""
        try:
            drv.switch_to.window(h)
            # La direccion ANTES de leer: si la lectura falla, igual se sabe que
            # pestaña es la que no esta dando nada.
            try:
                _url = drv.current_url or ""
            except Exception:
                _url = ""
            crudo = drv.execute_async_script(_BARRIDO_JS)
            if not crudo:
                _pestanas.append({"url": _url, "carreras": 0})
                continue
            d = json.loads(crudo)
            combinado.extend(d.get("items") or [])
            cuantas += len(d.get("items") or [])
            _n = len(d.get("items") or [])
            try:
                _max = _vigilar_caida(drv, h, _url, _n)
            except Exception:
                _max = _n
            _pestanas.append({"url": _url, "carreras": _n, "max_reciente": _max})
            algo = True
            _detalle.append("%d en %d vueltas (alto %d)"
                            % (len(d.get("items") or []), d.get("vueltas", 0), d.get("alto", 0)))
            # ¿La pagina SE OLVIDA de lo que queda arriba? Si al volver al
            # principio quedan muchas menos, es una lista virtual y el barrido
            # tiene que ser la lectura normal, no un extra cada 20 segundos.
            if d.get("al_volver", 0) < d.get("al_final", 0) * 0.6:
                _lista_virtual[0] = True
        except Exception:
            _pestanas.append({"url": _url, "carreras": 0})
            continue
    _POR_PESTANA[:] = _pestanas
    if algo:
        # Las tres pistas con mas carreras, para poder comprobar de un vistazo que
        # la cartelera llega ENTERA: si una pista que hoy corre 14 sale con 3, el
        # barrido se quedo corto y se ve aqui sin tener que ir a buscarlo.
        _cuenta = {}
        for e in combinado:
            if e.get("track"):
                _cuenta[e["track"]] = _cuenta.get(e["track"], 0) + 1
        _top = sorted(_cuenta.items(), key=lambda x: -x[1])[:3]
        print("[BARRIDO] %d carreras en %d pistas · %s%s · las mas largas: %s"
              % (cuantas, len(_cuenta), " · ".join(_detalle),
                 " (lista virtual)" if _lista_virtual[0] else "",
                 ", ".join("%s %d" % (t, n) for t, n in _top)),
              flush=True)
    return combinado if algo else None


_lista_virtual = [False]


def _leer_estados(drv):
    """Escanea TODAS las pestañas (una por calendario: galope, harness, …) y combina
    los resultados. Devuelve None solo si TODAS fallan (Cloudflare/login sin pasar)."""
    # EL BARRIDO COMPLETO manda: es el unico que ve las pistas de mas abajo.
    # Se hace cada 20 segundos —bajar la pagina entera cada segundo seria
    # maltratarla— y, si la lista resulta ser virtual, en cada lectura.
    ahora = time.time()
    if _lista_virtual[0] or (ahora - _ultimo_barrido[0]) >= INTERVALO_BARRIDO:
        _ultimo_barrido[0] = ahora
        barrido = _barrer_con_scroll(drv)
        if barrido is not None:
            return barrido

    combinado = []
    algo = False
    for h in _handles_activos(drv):
        try:
            drv.switch_to.window(h)
            # TODA LA PAGINA A LA VISTA, CADA SEGUNDO (ver _ZOOM_JS).
            drv.execute_script(_ZOOM_JS)
            raw = drv.execute_script(_SCAN_JS)
            if raw is not None:
                combinado.extend(json.loads(raw))
                algo = True
        except Exception:
            continue
    return combinado if algo else None


# COMO SE SABE QUE UNA PESTAÑA PIDE UNA PERSONA.
#
# Danny (30 oct 2026): "en stake se abren dos ventanas, una de carreras normales
# y una de trote, me dejo pasar el cloudfare en una pero en la otra cuando le voy
# a dar se pasa de ventana y no me deja".
#
# No vale con contar carreras. Una pestaña puede tener CERO porque hoy no corre
# nada de eso -el trote no corre todos los dias-, y eso no es un reto que
# alguien tenga que pasar. Lo que sí es un reto se reconoce: el titulo que pone
# Cloudflare, su marco de verificacion, o un campo de contraseña a la vista.
_RETO_JS = r"""
const t = (document.title || '').toLowerCase();
const porTitulo = /just a moment|un momento|verifying|verificando|attention required/.test(t);
const porMarco  = !!document.querySelector('iframe[src*="challenges.cloudflare.com"]');
const porReto   = !!document.querySelector('#challenge-form, #cf-challenge-stage, '
                 + '[name="cf-turnstile-response"], .cf-turnstile');
let porClave = false;
for (const i of document.querySelectorAll('input[type="password"]')) {
  const r = i.getBoundingClientRect();
  if (r.width > 0 && r.height > 0) { porClave = true; break; }
}
const carreras = document.querySelectorAll('a[href*="/meeting/"]').length;
return JSON.stringify({reto: (porTitulo || porMarco || porReto || porClave),
                       carreras: carreras});
"""


def _pestana_con_reto(drv):
    """La pestaña que necesita una persona, o None si ninguna.

    Deja el navegador EN ESA PESTAÑA a proposito: asi lo que ve quien esta
    mirando es justo lo que tiene que resolver, en vez de tener que buscarlo
    entre pestañas que no puede cambiar -en el servidor no hay nada con que
    cambiarlas-.
    """
    primera_con_reto = None
    for h in _handles_activos(drv):
        try:
            drv.switch_to.window(h)
            d = json.loads(drv.execute_script(_RETO_JS) or "{}")
        except Exception:
            continue
        if d.get("reto") and primera_con_reto is None:
            primera_con_reto = h
    if primera_con_reto is not None:
        try:
            drv.switch_to.window(primera_con_reto)
        except Exception:
            pass
    return primera_con_reto


def _hay_carreras(drv):
    """True si YA NO queda ninguna pestaña pidiendo una persona.

    ANTES decia True con que UNA pestaña mostrara carreras, y eso dejaba media
    sesion a medias: Danny paso el reto de la primera, el lector dio la cosa por
    buena y ESCONDIO la ventana con la segunda todavia bloqueada. Para el lector
    todo iba bien; para esa mitad de las pistas, no se leia nada.

    Ahora se mira al contrario: hay carreras cuando NINGUNA pestaña tiene un
    reto y alguna trae enlaces. Si una pestaña simplemente no tiene carreras hoy
    -el trote no corre todos los dias- no cuenta como problema.
    """
    if _pestana_con_reto(drv) is not None:
        return False
    for h in _handles_activos(drv):
        try:
            drv.switch_to.window(h)
            n = drv.execute_script(
                "return document.querySelectorAll('a[href*=\"/meeting/\"]').length;")
            if n and int(n) > 0:
                return True
        except Exception:
            continue
    return False


def _quitar_suspensiones(vistas):
    """Borra de SUSP_PATH la marca de cada carrera (slug, num) que Stake ya no
    muestra suspendida."""
    if not vistas:
        return
    with _lock_archivos:
        try:
            if not os.path.exists(SUSP_PATH):
                return
            with open(SUSP_PATH, encoding="utf-8") as f:
                d = json.load(f) or {}
        except Exception:
            return
        quitar = [k for k in {f"{_norm(s)}|{int(n)}" for s, n in vistas} if k in d]
        if not quitar:
            return
        for k in quitar:
            d.pop(k, None)
            print("[SUSPENSION QUITADA] %s: Stake ya no la muestra suspendida" % k, flush=True)
        tmp = SUSP_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, SUSP_PATH)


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


def _merge_escribir(path, nuevos, ttl):
    """Lee el archivo, poda por TTL, agrega/actualiza los nuevos con epoch=now,
    y reescribe atómico. Formato {"slug|num": epoch}. Con candado: lo escriben la
    lectura de la pagina y la escucha en vivo (ver _escuchar_en_vivo)."""
    with _lock_archivos:
        _merge_escribir_sin_candado(path, nuevos, ttl)


def _merge_escribir_sin_candado(path, nuevos, ttl):
    ahora = time.time()
    d = {}
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                d = json.load(f) or {}
    except Exception:
        d = {}
    if path == SUSP_PATH:
        d = {k: v for k, v in d.items() if _susp_vigente(v, ahora)}
    else:
        d = {k: v for k, v in d.items() if (ahora - float(v)) < ttl}
    for slug, num in nuevos:
        d[f"{_norm(slug)}|{int(num)}"] = ahora
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, path)


PISTAS_PATH = os.path.join(APP_DIR, "stake_pistas.json")   # qué pistas cubre Stake
ESPERA_PATH = os.path.join(APP_DIR, "stake_esperando_login.json")
# Para no repetir el mismo aviso en el log cada 3 segundos mientras se espera.
_aviso_login_mostrado = [False]
# Cuando se saco la ventana al frente por ultima vez (ver el bucle del login).
_ultimo_saque = [0.0]


def _latir():
    """Escribe el latido de salud. Se llama tras cada lectura buena Y mientras se
    espera el login: si no, el vigilante de la app mata el daemon justo cuando hay
    que iniciar sesión, y no se sale nunca de ahí."""
    try:
        with open(HB_PATH, "w", encoding="utf-8") as f:
            f.write(str(time.time()))
    except Exception:
        pass


def _esperando_login(si_o_no):
    """Avisa a la app que hay una ventana de Stake esperando que alguien pase
    Cloudflare o inicie sesión. Sin esto el daemon lo decía por consola, y corre
    con pythonw (sin consola): el mensaje no lo leía nadie y la ventana podía
    quedarse ahí días, como pasó desde el 8 de agosto."""
    try:
        if si_o_no:
            with open(ESPERA_PATH, "w", encoding="utf-8") as f:
                json.dump({"ts": time.time()}, f)
        elif os.path.exists(ESPERA_PATH):
            os.remove(ESPERA_PATH)
    except Exception:
        pass


TTL_PISTAS = 6 * 3600      # una pista vista hace 6 h sigue siendo de Stake hoy


def _escribir_pistas(estados):
    """Deja constancia de QUÉ pistas está mostrando Stake, tengan carreras cerradas
    o no.

    La app lo usa para saber en qué hipódromos NO puede contar con Stake, y aplicar
    ahí el tope de cierre. Antes solo se guardaban las carreras ya cerradas: de una
    pista sin cierres todavía no había forma de distinguir si Stake no la tenía o
    si simplemente aún no había arrancado ninguna.

    SE ACUMULA, NO SE PISA. Esta lista era una foto: cada lectura reemplazaba la
    anterior entera. Bastaba una lectura floja —una pestaña que no cargó, un
    scroll a medias, Cloudflare tardando— para que la lista pasara de ocho pistas
    a una, y el programa mandara las otras siete al tope de cierre de 2 minutos
    como si Stake no las tuviera.

    Ahora cada pista se anota con la hora en que se vio y se conserva
    `TTL_PISTAS` (6 horas). Es el mismo trato que ya recibían los cierres en
    `_merge_escribir`: lo que se vio, se vio, y no lo borra la siguiente lectura
    por venir incompleta. Seis horas cubren una jornada sin arrastrar la de ayer.
    """
    vistas = {str(e.get("track") or "") for e in (estados or []) if e.get("track")}
    if not vistas:
        return
    ahora = time.time()
    d = {}
    try:
        if os.path.exists(PISTAS_PATH):
            with open(PISTAS_PATH, encoding="utf-8") as f:
                viejo = json.load(f) or {}
            # Formato nuevo: {"vistas": {pista: epoch}}. Formato viejo:
            # {"pistas": [...]} — se acepta y se convierte, para no perder lo que
            # ya hubiera al actualizar el programa.
            if isinstance(viejo.get("vistas"), dict):
                d = {k: float(v) for k, v in viejo["vistas"].items()}
            else:
                d = {str(p): ahora for p in (viejo.get("pistas") or []) if p}
    except Exception:
        d = {}
    d = {k: v for k, v in d.items() if (ahora - v) < TTL_PISTAS}
    for p in vistas:
        d[p] = ahora
    try:
        tmp = PISTAS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            # `pistas` se sigue escribiendo con la lista plana: es lo que lee la
            # app (`_pistas_que_ve_stake`) y no hay por que obligarla a cambiar.
            # `pestanas` viaja aqui porque este archivo ya lo lee el
            # programa y ya llega a las cajas con las senales: no hace falta
            # otro camino para un dato que solo sirve para mirar.
            json.dump({"ts": ahora, "pistas": sorted(d), "vistas": d,
                       "pestanas": list(_POR_PESTANA)}, f)
        os.replace(tmp, PISTAS_PATH)
    except Exception:
        pass


# ── LO QUE STAKE MANDA EN VIVO ────────────────────────────────────────────────
#
# Danny (5 nov 2026): "Stake no necesita que lo tengas a la vista... la
# informacion alli sale por algo tipo websocket, no de leer la pagina". Asi es:
# la pagina recibe por su conexion en vivo un mensaje "racingEvents" con el
# estado de cada carrera -tambien de las que no caben en la ventana-, y solo
# dibuja las que se ven. Leer la pagina dejaba las de abajo (Mahoning) para el
# barrido de 20 s.
#
# Esto ESCUCHA esa conexion por el puerto de control del mismo Chrome y marca el
# cierre en el MISMO archivo, con la MISMA clave, en cuanto la carrera deja de
# estar "open". No reemplaza nada: la lectura de la pagina y el barrido siguen
# igual, y si esto falla, todo funciona como antes.
import threading as _threading
_lock_archivos = _threading.Lock()
_escucha = {"direccion": "", "hilo": None, "vistos": set()}
_SLUG_EVENTO = re.compile(r"^\d+-([a-z0-9-]+?)-r(\d+)-", re.I)


# Lo que Stake manda (visto el 5 nov 2026): "open" mientras corre el contador,
# "closed" cuando la carrera ARRANCA, despues "interim" y "final" con la
# llegada. Danny: "Closed es el que indica que una carrera arranco". Al recargar
# la pagina llegan tambien carreras de OTROS dias (las de anoche, en "final"):
# sin mirar la hora se habrian cerrado 258, entre ellas las de esta noche.
_ESTADOS_CERRADA = {"closed", "interim", "final"}
_ESTADOS_SUSPENDIDA = {"abandoned", "cancelled", "canceled", "postponed", "void"}


def _hora_del_evento(ev):
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(str(ev.get("startTime") or "")).timestamp()
    except Exception:
        return None


def _marcar_en_vivo(eventos):
    """Lo que llega en un mensaje racingEvents -> cierres y suspensiones. Solo
    carreras de HOY alrededor de su hora (ver arriba)."""
    offs, susps, provs, finales = [], [], [], []
    ahora = time.time()
    for ev in eventos or []:
        if not isinstance(ev, dict):
            continue
        m = _SLUG_EVENTO.match(str(ev.get("slug") or ""))
        st = str(ev.get("status") or "").strip().lower()
        hora = _hora_del_evento(ev)
        if not m or hora is None:
            continue
        clave = (m.group(1), int(m.group(2)))
        if st == "interim":
            provs.append(clave)
        elif st == "final":
            finales.append(clave)
        if st in _ESTADOS_CERRADA and ahora - 4 * 3600 <= hora <= ahora + 30 * 60:
            offs.append(clave)
        elif st in _ESTADOS_SUSPENDIDA and abs(hora - ahora) <= 12 * 3600:
            susps.append(clave)
        else:
            continue
        if (clave, st) not in _escucha["vistos"]:
            _escucha["vistos"].add((clave, st))
            print("[EN VIVO] %s c%s -> %s" % (clave[0], clave[1], st), flush=True)
    if offs:
        _merge_escribir(OFF_PATH, offs, TTL_SUSP)
    if susps:
        _merge_escribir(SUSP_PATH, susps, TTL_SUSP)
    if provs or finales:
        _provisional_escribir(provs, finales)


def _provisional_escribir(provs, finales):
    """Anota las carreras en "interim" y borra las que ya llegaron a "final"."""
    with _lock_archivos:
        ahora = time.time()
        try:
            with open(PROV_PATH, encoding="utf-8") as f:
                d = json.load(f) or {}
        except Exception:
            d = {}
        d = {k: v for k, v in d.items() if ahora - float(v) < 2 * 3600}
        for s, n in provs:
            d.setdefault(f"{_norm(s)}|{int(n)}", ahora)
        for s, n in finales:
            d.pop(f"{_norm(s)}|{int(n)}", None)
        tmp = PROV_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, PROV_PATH)


def _escuchar_en_vivo():
    """Hilo: se engancha a cada pestaña de Stake y escucha. Se reengancha solo
    si Chrome se reinicia o una pestaña se cae."""
    import urllib.request
    try:
        import websocket   # websocket-client, ya instalado con selenium
    except Exception:
        print("[EN VIVO] falta websocket-client: solo se lee la pagina", flush=True)
        return
    conexiones = {}
    while True:
        try:
            if _escucha.get("reconectar"):
                # Una pestaña se recargo: se suelta todo y se vuelve a enganchar.
                _escucha["reconectar"] = False
                for _ws in conexiones.values():
                    try: _ws.close()
                    except Exception: pass
                conexiones.clear()
            dire = _escucha["direccion"]
            if not dire:
                time.sleep(2); continue
            # Las pestañas de Stake de ESTE Chrome; las nuevas se enganchan.
            try:
                pags = json.load(urllib.request.urlopen("http://%s/json" % dire, timeout=5))
            except Exception:
                pags = []
            vivas = {p["id"]: p for p in pags if p.get("type") == "page"
                     and "stake.com" in (p.get("url") or "")}
            for pid in list(conexiones):
                if pid not in vivas:
                    try: conexiones.pop(pid).close()
                    except Exception: pass
            for pid, p in vivas.items():
                if pid in conexiones or not p.get("webSocketDebuggerUrl"):
                    continue
                try:
                    ws = websocket.create_connection(p["webSocketDebuggerUrl"], timeout=1,
                                                     suppress_origin=True)
                    ws.send(json.dumps({"id": 1, "method": "Network.enable"}))
                    conexiones[pid] = ws
                except Exception:
                    pass
            # Escuchar unos segundos y volver a mirar las pestañas.
            # SE LEE TODO LO QUE TRAE CADA PESTAÑA, sin esperar en ninguna. Danny
            # (13 nov 2026): "Es imposible que TVG o TwinSpires reporten un cierre
            # antes que Stake". Tenia razon: el aviso de Stake nos llegaba tarde
            # (Evangeline 5: TVG 8:22:07, nuestro aviso de Stake 8:22:59). Se leia
            # UN mensaje por pestaña y por vuelta, esperando hasta 1 s en cada
            # una, y por cada pestaña llega todo el trafico de la pagina: los
            # mensajes se acumulaban y los cierres salian con retraso.
            hasta = time.time() + 5
            while time.time() < hasta and conexiones:
                _hubo = False
                for pid, ws in list(conexiones.items()):
                  for _ in range(500):
                    try:
                        ws.settimeout(0.02)
                        m = json.loads(ws.recv())
                    except websocket.WebSocketTimeoutException:
                        break
                    except Exception:
                        try: ws.close()
                        except Exception: pass
                        conexiones.pop(pid, None)
                        break
                    _hubo = True
                    if m.get("method") != "Network.webSocketFrameReceived":
                        continue
                    dato = (m.get("params") or {}).get("response", {}).get("payloadData") or ""
                    if '"racingEvents"' not in dato:
                        continue
                    try:
                        ev = ((json.loads(dato).get("payload") or {}).get("data") or {}).get("racingEvents")
                    except Exception:
                        continue
                    _marcar_en_vivo(ev if isinstance(ev, list) else [ev])
                if not _hubo:
                    time.sleep(0.05)
            if not conexiones:
                time.sleep(2)
        except Exception as e:
            print("[EN VIVO] %r" % (e,), flush=True)
            time.sleep(5)


def _empezar_a_escuchar(drv):
    """Apunta a que Chrome escuchar (cambia si Chrome se reinicia) y arranca el
    hilo una sola vez."""
    try:
        dire = (drv.capabilities.get("goog:chromeOptions") or {}).get("debuggerAddress") or ""
    except Exception:
        dire = ""
    if dire:
        _escucha["direccion"] = dire
    if _escucha["hilo"] is None:
        _escucha["hilo"] = _threading.Thread(target=_escuchar_en_vivo, daemon=True)
        _escucha["hilo"].start()


def _escribir(estados):
    offs  = [(e["track"], e["num"]) for e in estados if e.get("status") == "off"]
    susps = [(e["track"], e["num"]) for e in estados if e.get("status") == "suspendida"]
    if offs:
        _merge_escribir(OFF_PATH, offs, TTL_SUSP)
    if susps:
        _merge_escribir(SUSP_PATH, susps, TTL_SUSP)
    # LA SUSPENSION SE QUITA CUANDO STAKE LA QUITA. Danny (18 nov 2026):
    # "Suspended si significa tambien cuando la suspenden ... detectar que lo
    # quiten y esa carrera ya no esta suspendida". Finger Lakes 2 salio
    # "Suspended" de 12:32 a 12:47 y despues se corrio, pero la marca no se
    # borraba nunca. Ahora, cada carrera que Stake muestra abierta o cerrada (no
    # suspendida) pierde su marca.
    _quitar_suspensiones([(e["track"], e["num"]) for e in estados
                          if e.get("status") != "suspendida"])
    _escribir_pistas(estados)
    return len(offs), len(susps)


# ── LAS PESTAÑAS SE RENUEVAN UNA POR UNA, SIN CERRAR CHROME ────────────────
#
# Danny (13 nov 2026): "y si se reinicia justo cuando una carrera arranca? Daña
# lo mas importante que es que las carreras cierren en el momento exacto". El
# reciclaje de mantenimiento cerraba Chrome entero cada 30 minutos: 48 veces al
# dia el lector quedaba sordo unos 30-40 s. Y al volver, Stake ya no le avisaba
# de las carreras que habian pasado su hora sin salir: Delta Downs 4 (7:04 en
# Stake, salio 7:13) no cerro nunca despues del reinicio de las 7:05.
#
# Ahora, cada 30 minutos, UNA pestaña se cambia por otra nueva con la misma
# pagina. La nueva nace en blanco para que el escucha en vivo se enganche ANTES
# de que la pagina abra su conexion (Chrome solo le cuenta lo que se abre
# despues); recien ahi carga Stake. La vieja sigue escuchando hasta que la nueva
# ya lee, y ademas mientras tenga una carrera que paso su hora y todavia no
# cerro. Despues se cierra, y con ella se va su memoria. Chrome entero solo se
# reinicia si de verdad se llena (MEMORIA_MAX_MB), y en un momento sin carreras
# por salir. Danny: "si hazlo de esa manera".
RENOVAR_SEG = 1800
MAX_SALIENTE = 20 * 60       # la vieja, como mucho 20 min de mas
MEMORIA_MAX_MB = 3500
MEMORIA_TOPE_MB = 5000       # por encima, se reinicia aunque no sea un buen momento
_PESTANAS = {}               # handle -> {"url": direccion limpia, "nacida": instante}
_SALIENTES = {}              # handle -> {"desde": instante, "url": ..., "avisado": bool}
_NUEVA = {}                  # la que se esta preparando: h, url, vieja, desde, fase
_PROX_INTENTO = [0.0]


def _handles_activos(drv):
    """Las pestañas que se LEEN: no la vieja que se esta despidiendo ni la nueva
    que todavia carga (el escucha en vivo si oye a las tres)."""
    fuera = set(_SALIENTES)
    if _NUEVA.get("h"):
        fuera.add(_NUEVA["h"])
    return [h for h in list(drv.window_handles) if h not in fuera]


_CARRERAS_CON_HORA_JS = r"""
const desde = Date.now() - arguments[0] * 1000, hasta = Date.now() + arguments[1] * 1000;
const out = [];
document.querySelectorAll('a[href*="/meeting/"]').forEach((a) => {
  const m = (a.href || '').match(/\/meeting\/\d+-[^/]+\/(\d+)-([a-z0-9-]+?)-r(\d+)-/i);
  if (!m) return;
  const t = parseInt(m[1], 10);
  if (t >= desde && t <= hasta) out.push([m[2], parseInt(m[3], 10)]);
});
return JSON.stringify(out);
"""


def _sin_cerrar(drv, handles, antes_seg, despues_seg):
    """Carreras de esas pestañas con hora de Stake entre hace `antes_seg` y dentro
    de `despues_seg` que todavia no tienen su cierre."""
    try:
        with open(OFF_PATH, encoding="utf-8") as f:
            cerradas = json.load(f) or {}
    except Exception:
        cerradas = {}
    faltan = set()
    for h in handles:
        try:
            drv.switch_to.window(h)
            crudo = drv.execute_script(_CARRERAS_CON_HORA_JS, antes_seg, despues_seg)
            for slug, num in json.loads(crudo or "[]"):
                if "%s|%d" % (_norm(slug), int(num)) not in cerradas:
                    faltan.add((slug, int(num)))
        except Exception:
            continue
    return sorted(faltan)


def _registrar_pestana(drv, h, url):
    _PESTANAS[h] = {"url": (url or "").split("?")[0], "nacida": time.time()}


def _olvidar_pestanas():
    _PESTANAS.clear()
    _SALIENTES.clear()
    _NUEVA.clear()


def _tipo(url):
    return "trote" if "harness" in (url or "") else "galope"


_RENOVAR_YA_PATH = os.path.join(APP_DIR, "stake_renovar_ya.json")
_RENOVADO_PATH = os.path.join(APP_DIR, "stake_renovado.json")
_FORZADA = {"desde": 0.0}


def _renovar_pestanas(drv):
    """Un paso de la renovacion. Se llama en cada vuelta; nunca se queda esperando."""
    ahora = time.time()
    # LA SALUD PIDE RENOVAR YA: Stake dejo de avisar cierres (ver
    # _cierres_sin_aviso_de_stake en la app). Se renuevan TODAS, de a una y con
    # la vieja escuchando, igual que la renovacion de cada 30 minutos.
    try:
        if os.path.exists(_RENOVAR_YA_PATH):
            os.remove(_RENOVAR_YA_PATH)
            for _i in _PESTANAS.values():
                _i["nacida"] = 0.0
            _PROX_INTENTO[0] = 0.0
            _FORZADA["desde"] = ahora
            print("[RENOVAR] la salud vio cierres sin aviso: se renuevan todas las pestañas",
                  flush=True)
    except Exception:
        pass
    vivas = set(drv.window_handles)
    for h in list(_PESTANAS):
        if h not in vivas:
            _PESTANAS.pop(h, None)
    for h in vivas:
        if h not in _PESTANAS and h not in _SALIENTES and h != _NUEVA.get("h"):
            try:
                drv.switch_to.window(h)
                _registrar_pestana(drv, h, drv.current_url)
            except Exception:
                pass

    # 1) Despedir a las viejas cuando ya no hacen falta.
    for h, info in list(_SALIENTES.items()):
        if h not in vivas:
            _SALIENTES.pop(h, None)
            continue
        edad = ahora - info["desde"]
        if edad < 60:
            continue
        if edad < MAX_SALIENTE:
            pend = _sin_cerrar(drv, [h], 30 * 60, 0)
            if pend:
                if not info.get("avisado"):
                    info["avisado"] = True
                    print("[RENOVAR] la pestaña vieja de %s sigue escuchando por: %s"
                          % (_tipo(info["url"]), ", ".join("%s c%d" % x for x in pend[:6])),
                          flush=True)
                continue
        try:
            drv.switch_to.window(h)
            drv.close()
        except Exception:
            pass
        _SALIENTES.pop(h, None)
        print("[RENOVAR] pestaña vieja de %s cerrada" % _tipo(info["url"]), flush=True)

    # 2) La nueva que se esta preparando.
    if _NUEVA:
        h = _NUEVA["h"]
        if h not in vivas:
            _NUEVA.clear()
            return
        if _NUEVA["fase"] == "blanco":
            if ahora - _NUEVA["desde"] >= 7:      # el escucha ya se engancho
                try:
                    drv.switch_to.window(h)
                    drv.get(_NUEVA["url"])
                except Exception:
                    pass
                _NUEVA["fase"] = "cargando"
                _NUEVA["desde"] = ahora
            return
        lista = False
        try:
            drv.switch_to.window(h)
            d = json.loads(drv.execute_script(_RETO_JS) or "{}")
            lista = (not d.get("reto")) and int(d.get("carreras") or 0) > 0
        except Exception:
            lista = False
        if lista and ahora - _NUEVA["desde"] >= 10:
            vieja = _NUEVA["vieja"]
            _registrar_pestana(drv, h, _NUEVA["url"])
            if vieja in vivas:
                _SALIENTES[vieja] = {"desde": ahora, "url": _NUEVA["url"]}
            _PESTANAS.pop(vieja, None)
            print("[RENOVAR] pestaña nueva de %s lista" % _tipo(_NUEVA["url"]), flush=True)
            _NUEVA.clear()
        elif ahora - _NUEVA["desde"] > 90:
            # No cargo (o pide Cloudflare): se cierra y sigue la vieja, que lee bien.
            try:
                drv.switch_to.window(h)
                drv.close()
            except Exception:
                pass
            print("[RENOVAR] la pestaña nueva de %s no cargo: sigue la de antes; "
                  "se intenta otra vez en 10 min" % _tipo(_NUEVA["url"]), flush=True)
            _NUEVA.clear()
            _PROX_INTENTO[0] = ahora + 600
        return

    # 3) Empezar a renovar la mas vieja, de a una.
    if _SALIENTES or ahora < _PROX_INTENTO[0]:
        return
    vencidas = [(i["nacida"], h) for h, i in _PESTANAS.items()
                if ahora - i["nacida"] > RENOVAR_SEG and i["url"].startswith("http")]
    if not vencidas:
        # Termino una renovacion pedida por la salud: se avisa, para que lo de
        # antes deje de contar y la salud vuelva a verde.
        if _FORZADA["desde"] and all(i["nacida"] >= _FORZADA["desde"] for i in _PESTANAS.values()):
            try:
                with open(_RENOVADO_PATH, "w", encoding="utf-8") as f:
                    json.dump({"ts": ahora}, f)
            except Exception:
                pass
            print("[RENOVAR] renovacion pedida por la salud: terminada", flush=True)
            _FORZADA["desde"] = 0.0
        return
    _, vieja = min(vencidas)
    url = _PESTANAS[vieja]["url"]
    try:
        drv.switch_to.new_window("tab")
        nueva = drv.current_window_handle
        drv.get("about:blank")
    except Exception:
        return
    _NUEVA.update({"h": nueva, "url": url, "vieja": vieja, "desde": ahora, "fase": "blanco"})
    print("[RENOVAR] se abre una pestaña nueva de %s (la vieja sigue escuchando)"
          % _tipo(url), flush=True)


def _memoria_chrome_mb() -> int:
    """La memoria que de verdad usa NUESTRO Chrome (suma de PSS), en MB. 0 si no
    se puede saber (en Windows, por ejemplo)."""
    if os.name == "nt":
        return 0
    total = 0
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    if _MARCADOR.encode() not in f.read():
                        continue
                with open("/proc/%s/smaps_rollup" % pid, encoding="utf-8") as f:
                    for ln in f:
                        if ln.startswith("Pss:"):
                            total += int(ln.split()[1])
                            break
            except Exception:
                continue
    except Exception:
        return 0
    return total // 1024


def main():
    print("== Daemon STAKE (cierre por 'Closed'/'Abandoned') ==")
    if not _adquirir_instancia_unica():
        print("Ya hay un daemon Stake corriendo (mutex). Saliendo.")
        return
    # PRIMERO MATAR LO QUE QUEDE, DESPUES PODAR.
    #
    # Al primer intento (19 sep 2026) la poda corria antes de eso y fallaba a
    # medias: `Code Cache` se borro entero —200 MB a 1— pero `Cache` no se dejo,
    # porque el Chrome anterior todavia estaba cerrandose y tenia sus archivos
    # tomados. `rmtree(ignore_errors=True)` se lo trago sin decir nada, que es lo
    # que hace que un arreglo parezca hecho cuando no lo esta.
    try:
        _matar_chrome_previo()
    except Exception:
        pass
    try:
        _podar_cache(PERFIL_DIR)
    except Exception:
        pass
    try:
        with open(LOCK_PATH, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    _matar_chrome_previo()
    urls = _leer_urls()
    print("URLs de Stake:")
    for u in urls:
        print("  -", u)

    drv = None
    listo = False          # ¿ya pasó Cloudflare/login y vemos carreras?
    fallos = 0
    nacido = 0.0
    _ultima_medida = [0.0]
    _aviso_memoria = [False]
    while True:
        try:
            if drv is None:
                _matar_chrome_previo()
                # Primer arranque (o perfil nuevo): visible para pasar Cloudflare/login.
                perfil_nuevo = not os.path.isdir(PERFIL_DIR)
                visible = perfil_nuevo or not listo
                print(f"Lanzando Chrome (undetected){' VISIBLE (setup)' if visible else ' oculto'}...")
                drv = _crear_driver(visible=visible)
                _olvidar_pestanas()
                # Primera URL en la pestaña inicial; las demás en pestañas nuevas.
                drv.get(urls[0])
                _registrar_pestana(drv, drv.current_window_handle, urls[0])
                for u in urls[1:]:
                    try:
                        drv.switch_to.new_window("tab")
                        drv.get(u)
                        _registrar_pestana(drv, drv.current_window_handle, u)
                    except Exception:
                        pass
                time.sleep(10)   # dejar que Cloudflare valide
                _empezar_a_escuchar(drv)   # y lo que Stake manda en vivo
                nacido = time.time()
                listo = _hay_carreras(drv)
                if listo:
                    _ocultar_chrome(drv)
                    print("Stake listo (Cloudflare pasado). Chrome OCULTO, corriendo en 2º plano.")
                else:
                    print("Esperando a que pases Cloudflare/login en la ventana visible de Stake...")

            # CHROME ENTERO SOLO SI SE LLENA, y en un momento sin carreras por
            # salir (ver "LAS PESTAÑAS SE RENUEVAN UNA POR UNA").
            _reciclar = False
            if listo and nacido and time.time() - _ultima_medida[0] > 60:
                _ultima_medida[0] = time.time()
                _mb = _memoria_chrome_mb()
                if _mb > MEMORIA_MAX_MB and time.time() - nacido > 600:
                    _pend = _sin_cerrar(drv, _handles_activos(drv), 30 * 60, 5 * 60)
                    if not _pend or _mb > MEMORIA_TOPE_MB:
                        print("[MEMORIA] Chrome usa %d MB: se reinicia ahora" % _mb, flush=True)
                        _reciclar = True
                    elif not _aviso_memoria[0]:
                        _aviso_memoria[0] = True
                        print("[MEMORIA] Chrome usa %d MB: se espera un momento sin "
                              "carreras por salir (%d pendientes)" % (_mb, len(_pend)), flush=True)
            if _reciclar:
                _aviso_memoria[0] = False
                print("Reciclando Chrome (mantenimiento).")
                try: drv.quit()
                except Exception: pass
                _matar_chrome_previo()
                drv = None
                continue

            # Si aún no hemos visto carreras, reintentar (el usuario está pasando el reto).
            if not listo:
                if _hay_carreras(drv):
                    listo = True
                    _ultimo_barrido[0] = 0.0      # el primer barrido, enseguida
                    _aviso_login_mostrado[0] = False
                    _esperando_login(False)
                    _ocultar_chrome(drv)
                    print("¡Carreras visibles! Chrome OCULTO, corriendo en 2º plano.")
                else:
                    # LATIR TAMBIÉN MIENTRAS SE ESPERA EL LOGIN.
                    #
                    # Antes el latido solo se escribía después de una lectura buena.
                    # Mientras el daemon esperaba a que alguien pasara Cloudflare o
                    # iniciara sesión, se quedaba sin latir; el vigilante de la app
                    # lo daba por colgado a los 90 segundos y lo mataba; al relanzar,
                    # Chrome volvía a empezar de cero. Un círculo del que no se salía
                    # nunca: era imposible alcanzar a iniciar sesión.
                    _latir()
                    _esperando_login(True)
                    # QUE SE VEA. Pedir que alguien pase Cloudflare en una
                    # ventana escondida es pedir algo imposible: se saca cada
                    # vuelta, por si una lectura anterior la habia ocultado.
                    if not _aviso_login_mostrado[0]:
                        print("Esperando a que pases Cloudflare/login: se saca la "
                              "ventana de Stake al frente.")
                        _aviso_login_mostrado[0] = True
                    # CADA MEDIO MINUTO, NO CADA TRES SEGUNDOS. Esta vuelta da
                    # una pasada cada 3 s, y traer la ventana al frente tan
                    # seguido le quita el teclado a quien este trabajando —
                    # justo a quien le estamos pidiendo que inicie sesion.
                    if time.time() - _ultimo_saque[0] > 30:
                        _ultimo_saque[0] = time.time()
                        _mostrar_chrome(drv)
                    # CADA 20 SEGUNDOS, NO CADA 3.
                    #
                    # Comprobar si ya paso el reto obliga a recorrer las
                    # pestañas, y recorrerlas CAMBIA de pestaña. A 3 segundos
                    # eso le quitaba el raton de las manos a quien esta
                    # intentando pasar el reto, justo en el clic (Danny, 30 oct
                    # 2026: "cuando le voy a dar se pasa de ventana y no me
                    # deja"). 20 segundos dan tiempo de sobra para un clic, y
                    # tardar 20 segundos de mas en darse cuenta no le cuesta
                    # nada a nadie.
                    time.sleep(20)
                    continue

            estados = _leer_estados(drv)
            if estados is None:
                fallos += 1
                print(f"lectura falló ({fallos}).")
                if fallos >= 3:
                    print("Demasiados fallos: reiniciando Chrome (reabre todas las pestañas).")
                    try: drv.quit()
                    except Exception: pass
                    drv = None; listo = False; fallos = 0
                else:
                    time.sleep(3)
                continue

            fallos = 0
            # RE-OCULTAR EN CADA VUELTA, no solo al arrancar.
            #
            # `_leer_estados` recorre las pestañas con switch_to.window(), y eso
            # las vuelve a MOSTRAR: Windows saca la ventana al frente aunque la
            # hubiéramos escondido con SW_HIDE. Como el ciclo va a 1 segundo, el
            # Chrome del daemon se pasaba el día apareciendo y robando el foco
            # encima de lo que uno estuviera haciendo. Danny, 28 ago 2026: "el
            # chrome de stake se recarga cada segundo y se pone a estorbar".
            #
            # Ocultar cuesta un EnumWindows, despreciable al lado de leer el DOM
            # de todas las pestañas, que ya se hace en esta misma vuelta.
            if listo:
                try:
                    _ocultar_chrome(drv)
                except Exception:
                    pass
            n_off, n_susp = _escribir(estados)
            if listo:
                try:
                    _renovar_pestanas(drv)
                except Exception as _e:
                    print("[RENOVAR] %r" % (_e,), flush=True)
            # Heartbeat SIEMPRE (aunque no haya carreras cerradas ahora): así el
            # watchdog de la app sabe que el daemon está sano y no lo reinicia en vano.
            _latir()
            if n_off or n_susp:
                print(f"[{time.strftime('%H:%M:%S')}] {n_off} Closed · {n_susp} Abandoned", flush=True)
            time.sleep(INTERVALO)

        except KeyboardInterrupt:
            break
        except Exception:
            traceback.print_exc()
            try:
                if drv: drv.quit()
            except Exception:
                pass
            drv = None; listo = False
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
