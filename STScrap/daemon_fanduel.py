# -*- coding: utf-8 -*-
"""
Daemon FANDUEL — cuarta fuente de cierre de apuestas.

Cuarta fuente, junto a Stake, TwinSpires y TVG. Escribe en el MISMO formato que
TwinSpires, asi que entra por el mismo camino de cierre: cierra la PRIMERA fuente
que diga que la carrera arranco. Si llega despues, la carrera ya estaba cerrada y
no cambia nada.

FanDuel Racing esta detras de PerimeterX, que bloquea las peticiones HTTP planas
(devuelve 403 con un captcha). Por eso se usa undetected-chromedriver con la
ventana fuera de pantalla: se carga el sitio una vez y despues se hace el fetch
del GraphQL DESDE EL CONTEXTO DE LA PAGINA, donde si existen la cookie y el token.
Mismo patron que TwinSpires con Kasada y Stake con Cloudflare.

OJO: FanDuel solo responde desde Estados Unidos. Sin el VPN puesto devuelve 404.

Escribe los estados a `fanduel_off.json` en la carpeta de la app, que StableTrackPro
lee para decidir el cierre. Formato:
    {"ts": <epoch>, "pistas": {"<nombre_normalizado>": {"<num>": "Off"|"Closed"|"Open", ...}}}
"""
import os, sys, time, json, re, subprocess, tempfile, traceback

# La app (StableTrackPro) vive aquí y lee el archivo desde su propia carpeta.
# La carpeta del programa es la de ARRIBA: desde el 5 sep 2026 STScrap/ vive
# DENTRO de stabletrack/, no al lado. Ya no depende de como se llame esa
# carpeta -- subir un nivel da siempre con el programa, se llame como se llame
# en el VPS.
APP_DIR   = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".."))
OUT_PATH  = os.path.join(APP_DIR, "fanduel_off.json")
LOCK_PATH = os.path.join(APP_DIR, "fanduel_daemon.lock")  # PID para guard sin wmic
URL       = "https://racing.fanduel.com/tracks"
API       = "https://api.fanduel.com/racing/graphql"
INTERVALO = 1.0   # segundos entre sondeos (cierre casi instantáneo; 1s = minimo seguro sin gatillar el anti-bot)

# Perfil de Chrome DEDICADO y aislado (nunca toca el Chrome personal del usuario).
# El marcador único permite matar SOLO nuestro Chrome si quedó huérfano de una
# corrida anterior, sin afectar otras ventanas de Chrome.
PERFIL_DIR = os.path.join(tempfile.gettempdir(), "stabletrack_fd_chrome")
_MARCADOR  = "stabletrack_fd_chrome"


_MUTEX_HANDLE = None   # se conserva viva toda la vida del proceso (no cerrar)

def _adquirir_instancia_unica() -> bool:
    """Instancia única vía MUTEX de Windows (objeto del kernel): atómico e
    instantáneo, sin depender de tasklist/PID-files (que en esta máquina son
    lentos y erráticos y dejaban correr duplicados). Solo UN proceso posee el
    mutex; los demás salen al instante. Al morir el dueño, Windows libera el
    mutex solo, así que no hay locks huérfanos. Devuelve True si somos el único."""
    global _MUTEX_HANDLE
    ERROR_ALREADY_EXISTS = 183
    try:
        import ctypes
        from ctypes import wintypes
        # WinDLL con use_last_error para leer GetLastError de forma fiable.
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPCVOID, wintypes.BOOL, wintypes.LPCWSTR]
        # "Local\\" = espacio de nombres de la SESIÓN (no requiere privilegios de
        # admin, a diferencia de "Global\\"). Todos los daemons los lanza la app en
        # la misma sesión del usuario, así que Local\ basta y sí garantiza unicidad.
        _MUTEX_HANDLE = k32.CreateMutexW(None, False, "Local\\stabletrack_fd_daemon_v1")
        err = ctypes.get_last_error()
        if not _MUTEX_HANDLE:
            return True   # si el SO no pudo crear el mutex, mejor correr que no correr
        if err == ERROR_ALREADY_EXISTS:
            return False  # ya hay un daemon dueño del mutex → salir
        return True
    except Exception:
        return True       # sin ctypes (no-Windows) → no bloquear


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
        print(f"Limpiados {len(pids)} chrome huérfanos del daemon.")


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
    """Normaliza un nombre de pista para casar FanDuel <-> nuestra DB/TVG:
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


def _crear_driver():
    import undetected_chromedriver as uc
    opts = uc.ChromeOptions()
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
    opts.add_argument(f"--user-data-dir={PERFIL_DIR}")   # perfil dedicado (marcador)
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
    drv.set_script_timeout(30)
    # Ocultar la ventana en cuanto existe (SW_HIDE) para que el usuario no la vea.
    for _ in range(5):
        time.sleep(0.6)
        if _ocultar_chrome():
            break
    return drv


# FanDuel Racing corre sobre la MISMA plataforma que TVG (las dos son de Flutter),
# así que la consulta es la de TVG: `races(profile:"PORT-Generic")` con el estado
# de cada carrera. `status` trae code y name — el name es el que sirve para
# reconocer una cancelación por palabra, sin depender del código.
_QUERY = ('{ races(profile: "PORT-Generic", filter: {allRaceClasses: true}) '
          '{ number status { code name } track { code name } } }')

# El POST va desde el CONTEXTO DE LA PÁGINA, no desde Python: FanDuel está detrás
# de PerimeterX, que exige la cookie y el token que solo existen dentro de un
# navegador real que ya cargó el sitio. Desde `requests` la misma llamada devuelve
# 403 con el captcha. Es el mismo motivo por el que TwinSpires necesita esto.
_FETCH_JS = """
const cb = arguments[arguments.length-1];
fetch(arguments[0], {
    method: 'POST',
    credentials: 'include',
    headers: {'content-type':'application/json', 'accept':'application/json'},
    body: JSON.stringify({query: arguments[1]})
  }).then(r=>r.text()).then(t=>cb(t))
   .catch(e=>cb('ERR:'+String(e)));
"""

# Códigos de estado de la plataforma, comprobados en vivo contra el feed:
#   O = Open · IC = Up Next · SK = Race Off (arrancó) · RO = Race Official
# "Race Off" y "Race Official" significan que las apuestas están cerradas.
_FD_CERRADA = {"SK", "RO"}


def _leer_estados(drv):
    raw = drv.execute_async_script(_FETCH_JS, API, _QUERY)
    if not raw or raw.startswith("ERR:"):
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None            # vino HTML (captcha de PerimeterX), no JSON
    carreras_todas = ((data.get("data") or {}).get("races")) or []
    if not carreras_todas:
        return None
    pistas = {}
    for rc in carreras_todas:
        tr = rc.get("track") or {}
        key = _norm(tr.get("name") or tr.get("code") or "")
        num = rc.get("number")
        st = rc.get("status") or {}
        if not key or num is None:
            continue
        # Se guarda el NOMBRE legible, no el código: la app reconoce "Off"/"Closed"
        # y las cancelaciones por palabra, igual que con TwinSpires. Traducir acá
        # el código a esas palabras deja las dos fuentes hablando el mismo idioma.
        code = st.get("code") or ""
        nombre_est = st.get("name") or code
        if code in _FD_CERRADA:
            nombre_est = "Off"
        pistas.setdefault(key, {})[str(num)] = nombre_est
    return pistas


# Instante EXACTO en que cada carrera pasó a "Off" por primera vez, para medir el
# retraso REAL de la fuente (FanDuel) contra el post time y separarlo del retraso
# que agrega el programa. Clave "pista|numero" -> epoch.
_off_desde = {}
_ESTADOS_OFF = {"Off", "Closed", "off", "closed", "Race Off", "RaceOff"}

# Estados que significan que la carrera NO se corre: se canceló, se suspendió o se
# pasó a otro día. Se reconocen por PALABRA y no con una lista cerrada, porque la
# lista exacta de FanDuel no esta documentada y con que le cambien una letra
# dejaríamos de verlas. Todo estado que no encaje en ningún lado queda anotado en
# estados_desconocidos.log, para poder tratarlo con certeza la próxima vez.
_PALABRAS_SUSPENDIDA = ("cancel", "abandon", "postpon", "suspend", "called off")
_ESTADOS_CONOCIDOS = {"open", "off", "closed", "race off", "raceoff", "up next",
                      "official", "race official", "resulted", "final", "delayed"}

SUSP_PATH = os.path.join(APP_DIR, "carreras_suspendidas.json")   # el MISMO que usa Stake
DESC_PATH = os.path.join(APP_DIR, "estados_desconocidos.log")
_desconocidos_vistos = set()


def _es_suspendida(estado) -> bool:
    return any(p in str(estado or "").lower() for p in _PALABRAS_SUSPENDIDA)


def _anotar_desconocido(pista, num, estado):
    e = str(estado or "")
    if (not e) or e.lower() in _ESTADOS_CONOCIDOS or _es_suspendida(e) or e in _desconocidos_vistos:
        return
    _desconocidos_vistos.add(e)
    try:
        with open(DESC_PATH, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\tfanduel\t{pista}\t"
                    f"carrera {num}\testado={e!r}\n")
    except Exception:
        pass
    print(f"[ESTADO NUEVO] fanduel {pista} c{num}: {e!r}", flush=True)


def _guardar_suspendidas(nuevas):
    """Las agrega al archivo COMPARTIDO con Stake, para que la app las trate igual
    venga de donde venga: reembolso."""
    if not nuevas:
        return
    try:
        d = {}
        if os.path.exists(SUSP_PATH):
            with open(SUSP_PATH, encoding="utf-8") as f:
                d = json.load(f) or {}
        cambio = False
        for idk in nuevas:
            if idk not in d:
                d[idk] = time.time()
                cambio = True
                print(f"[SUSPENDIDA] {idk}", flush=True)
        if cambio:
            tmp = SUSP_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, SUSP_PATH)
    except Exception:
        pass


def _escribir(pistas):
    ahora = time.time()
    vivos = set()
    suspendidas = []
    for key, carreras in (pistas or {}).items():
        for num, st in carreras.items():
            if st in _ESTADOS_OFF:
                idk = f"{key}|{num}"
                vivos.add(idk)
                _off_desde.setdefault(idk, ahora)   # solo la PRIMERA vez
            elif _es_suspendida(st):
                suspendidas.append(f"{key}|{num}")
            else:
                _anotar_desconocido(key, num, st)
    _guardar_suspendidas(suspendidas)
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
    print("== Daemon FanDuel (cuarta fuente) ==")
    if not _adquirir_instancia_unica():
        print("Ya hay un daemon FanDuel corriendo (mutex). Saliendo.")
        return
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
    RECICLAR_SEG = 1800      # refrescar Chrome cada 30 min (evita fugas/creep)
    nacido = 0.0
    while True:
        try:
            if drv is None:
                _matar_chrome_previo()
                print("Lanzando Chrome (undetected)...")
                drv = _crear_driver()
                drv.get(URL)
                _ocultar_chrome()               # ocultar tras navegar
                time.sleep(12)  # dejar que Kasada valide
                _ocultar_chrome()               # por si reapareció durante la carga
                nacido = time.time()
                print("Chrome listo, validado por Kasada.")

            # Reciclaje periódico: cierra y reabre Chrome cada 30 min para que los
            # procesos/memoria no crezcan en corridas largas de días.
            if nacido and time.time() - nacido > RECICLAR_SEG:
                print("Reciclando Chrome (mantenimiento).")
                try: drv.quit()
                except Exception: pass
                _matar_chrome_previo()
                drv = None
                continue

            pistas = _leer_estados(drv)
            if pistas is None:
                fallos += 1
                print(f"fetch falló ({fallos}). Recargando página...")
                try:
                    drv.get(URL); time.sleep(10); _ocultar_chrome()
                except Exception:
                    pass
                if fallos >= 3:
                    print("Demasiados fallos: reiniciando Chrome.")
                    try: drv.quit()
                    except Exception: pass
                    drv = None
                    fallos = 0
                continue

            fallos = 0
            _escribir(pistas)
            n_off = sum(1 for p in pistas.values() for s in p.values() if s == "Off")
            print(f"[{time.strftime('%H:%M:%S')}] {len(pistas)} pistas · {n_off} en Off", flush=True)
            time.sleep(INTERVALO)

        except KeyboardInterrupt:
            break
        except Exception:
            traceback.print_exc()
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
