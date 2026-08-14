"""VIGILANTE DE FUENTES — las revive solas y avisa cuando una se calla.

Por qué existe: el 14 ago 2026 los daemons de TwinSpires y Stake llevaban CASI 6
HORAS muertos y nadie se entero. La causa fue un chromedriver a medio
desempaquetar que hacia fallar el arranque, y ahi habrian seguido. Ponerlos en el
VPS no arregla eso: se caerian igual, solo que en otra maquina.

Hace las tres cosas que convierten "funciona si lo vigilo" en "funciona solo":

  1. REVIVE  — si una fuente lleva rato sin escribir, mata su daemon y lo vuelve
               a levantar. Esas 6 horas habrian sido 2 minutos.
  2. AVISA   — pero SOLO cuando actua: "estaba caida y se levanto sola", y
               "volvio a reportar". Que una fuente este caida ya lo avisa el
               programa y se ve en "Salud de conexion"; repetirlo serian dos
               mensajes de lo mismo.
  3. LIMPIA  — borra el chromedriver trabado antes de reintentar, que fue el
               fallo concreto de ese dia.

Corre sin ventana. Para que arranque con Windows, un acceso directo en:
    shell:startup
"""
import os
import subprocess
import sys
import time

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

SCRAP = r"C:\Users\ASUS\Desktop\STScrap"
PY = os.path.join(_DIR, ".venv", "Scripts", "pythonw.exe")
LOG = os.path.join(_DIR, "vigilante_fuentes.log")

# Cada fuente: el archivo que escribe, cada cuánto debería escribir, y con qué
# se levanta. El margen es generoso a propósito: reiniciar de más es peor que
# esperar un minuto.
FUENTES = [
    {"nombre": "TwinSpires",
     "archivo": os.path.join(_DIR, "twinspires_off.json"),
     "silencio": 300,
     "script": os.path.join(SCRAP, "daemon_twinspires.py"),
     "usa_chrome": True},
    # Este no escribe un archivo con cada vuelta —sus resultados van a la base—,
    # asi que se vigila que el PROCESO siga vivo. Mirar un archivo suyo daba un
    # falso positivo: decia "9 dias callado" con el daemon corriendo perfecto.
    {"nombre": "TVG (resultados)",
     "archivo": None,
     "silencio": 0,
     "script": os.path.join(SCRAP, "stabletrack_scraper", "daemon_resultados.py"),
     "usa_chrome": False},
]

INTERVALO = 60          # cada cuánto se revisa
_estado = {}            # nombre -> {"avisado": bool, "ultimo_intento": epoch}


def _anotar(txt):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {txt}\n")
    except Exception:
        pass


def _avisar(txt):
    """Al grupo del equipo: una fuente caída es problema de TODOS los clientes,
    no de uno — por eso va al general y no al chat de un cliente."""
    _anotar(txt)
    try:
        import StableTrackPro as core
        core.notificar_evento_async("fuente_caida", txt, None,
                                    "El vigilante intentó levantarla solo.")
    except Exception:
        pass


def _limpiar_chromedriver():
    """Borra el chromedriver a medio desempaquetar.

    undetected-chromedriver falla con FileExistsError cuando queda un .exe suelto
    de un intento anterior, y NO se recupera solo: el daemon muere al arrancar,
    una y otra vez. Es exactamente lo que tuvo caidos a los dos daemons 6 horas.
    """
    d = os.path.join(os.environ.get("APPDATA", ""), "undetected_chromedriver")
    if not os.path.isdir(d):
        return
    try:
        subprocess.run(["taskkill", "/F", "/IM", "undetected_chromedriver.exe"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass
    import shutil
    for x in ("undetected", "undetected_chromedriver.exe"):
        p = os.path.join(d, x)
        try:
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            elif os.path.isfile(p):
                os.remove(p)
        except Exception:
            pass
    _anotar("chromedriver trabado limpiado")


def _corriendo(script):
    """Si hay un proceso de ese script vivo. Se compara la LINEA DE COMANDO, no
    solo el PID: Windows recicla los PID y matar por número puede llevarse por
    delante un proceso que no era."""
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR "
              "Name='pythonw.exe'\" | Where-Object { $_.CommandLine -like "
              f"'*{os.path.basename(script)}*'" + " } | ForEach-Object { $_.ProcessId }")
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stderr=subprocess.DEVNULL, timeout=20, encoding="utf-8", errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return [x.strip() for x in out.splitlines() if x.strip().isdigit()]
    except Exception:
        return []


def _revivir(f):
    """Mata lo que quede y lo vuelve a levantar."""
    for pid in _corriendo(f["script"]):
        try:
            subprocess.run(["taskkill", "/F", "/PID", pid],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    if f.get("usa_chrome"):
        _limpiar_chromedriver()
    time.sleep(2)
    try:
        subprocess.Popen([PY, f["script"]], cwd=os.path.dirname(f["script"]),
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _anotar(f"{f['nombre']}: levantado de nuevo")
        return True
    except Exception as e:
        _anotar(f"{f['nombre']}: NO se pudo levantar — {e}")
        return False


def _silencio(f):
    """Segundos desde que esa fuente escribió por última vez. None si nunca.

    Las que no escriben archivo (`archivo` en None) se vigilan por proceso: si
    esta vivo se devuelve 0, y si no, None."""
    if not f.get("archivo"):
        return 0 if _corriendo(f["script"]) else None
    try:
        return time.time() - os.path.getmtime(f["archivo"])
    except Exception:
        return None


def revisar():
    """Una pasada. Devuelve cuántas revivió."""
    revividas = 0
    for f in FUENTES:
        est = _estado.setdefault(f["nombre"], {"avisado": False, "ultimo_intento": 0})
        seg = _silencio(f)
        callada = (seg is None) or (seg > f["silencio"])

        if not callada:
            if est["avisado"]:
                est["avisado"] = False
                _avisar(f"✅ {f['nombre']} volvió a reportar.")
            continue

        # No reintentar en bucle: si se acaba de levantar, se le da tiempo.
        if time.time() - est["ultimo_intento"] < max(180, f["silencio"] // 2):
            continue
        est["ultimo_intento"] = time.time()

        # AVISA SOLO CUANDO ACTÚA, no cuando detecta.
        #
        # Que una fuente esté caída ya lo avisa el programa por su cuenta
        # (`_chequear_fuentes_caidas`) y se ve en "Salud de conexión". Si el
        # vigilante avisara tambien, llegarian dos mensajes de lo mismo. Lo que
        # NADIE hacia —y es lo unico que aporta— es levantarla: eso si se cuenta,
        # porque significa que algo se arreglo solo.
        cuanto = "nunca escribió" if seg is None else f"{int(seg // 60)} min callada"
        if _revivir(f):
            revividas += 1
            if not est["avisado"]:
                est["avisado"] = True
                _avisar(f"🔧 {f['nombre']} estaba caída ({cuanto}) y se levantó sola.")
    return revividas


def main():
    _anotar("vigilante iniciado")
    while True:
        try:
            revisar()
        except Exception as e:
            _anotar(f"error en la revisión: {type(e).__name__}: {e}")
        time.sleep(INTERVALO)


if __name__ == "__main__":
    if "--una-vez" in sys.argv:
        print("revividas:", revisar())
    else:
        main()
