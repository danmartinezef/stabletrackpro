"""
Daemon: corre micro_pulso cada 60 segundos y el orquestador una vez por dia.
Ejecutar con pythonw.exe para que no abra ventana de consola.
"""
import time
import logging
import sys
import os
import subprocess
import tempfile

os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    filename=os.path.join(os.path.dirname(__file__), "logs", "daemon.log"),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("daemon")

# UNA SOLA COPIA. Hoy este no está duplicado, pero era el único que quedaba sin
# candado: dos copias lanzarían el orquestador dos veces el mismo día, cada una
# escribiendo sobre la otra. Va ANTES de importar micro_pulso, que es lo que pesa.
try:
    # La carpeta del programa son DOS niveles arriba: desde el 5 sep 2026
    # STScrap/ vive DENTRO de stabletrack/, no al lado. Ya no depende de como
    # se llame esa carpeta -- subir dos niveles da siempre con el programa.
    _APP_ST = os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    if _APP_ST not in sys.path:
        sys.path.insert(0, _APP_ST)
    from instancia_unica import solo_una_copia
    if not solo_una_copia("daemon_micropulso"):
        log.warning("Ya hay otro micro-pulso corriendo. Saliendo.")
        raise SystemExit(0)
except SystemExit:
    raise
except Exception:
    pass      # sin candado se sigue igual: un duplicado es mejor que no arrancar

import micro_pulso

_MARCA_ORQ = os.path.join(tempfile.gettempdir(), "stabletrack_orq_last.txt")
_PYTHON    = sys.executable
_ORQ_FILE  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orquestador.py")
_ORQ_DIR   = os.path.dirname(os.path.abspath(__file__))

def _orquestador_ya_corrio_hoy():
    from datetime import date
    try:
        with open(_MARCA_ORQ) as f:
            return f.read().strip() == date.today().isoformat()
    except Exception:
        return False

def _marcar_orquestador_hoy():
    from datetime import date
    try:
        with open(_MARCA_ORQ, "w") as f:
            f.write(date.today().isoformat())
    except Exception:
        pass

def _hay_datos_hoy():
    """Si el día se puede dar por CARGADO.

    ANTES bastaba UNA carrera (`COUNT(*) > 0`), y eso rompía el día entero: a las
    5 de la mañana las únicas carreras publicadas son las de Australia y Corea —su
    jornada de día cae en nuestra madrugada—, así que el orquestador cargaba esas
    diez pistas, marcaba el día como listo y NUNCA volvía a cargar la cartelera de
    Estados Unidos cuando se publicaba horas después.

    La condición ahora es del NEGOCIO, no del reloj ni de un total: que ya haya
    carreras de pistas de Estados Unidos o Canadá, que es lo que se vende acá. Una
    cartelera con solo pistas de madrugada no es la jornada del día.

    Probé antes con "cuando el total deje de crecer" y NO sirve: a las 5:15 las
    mismas 46 carreras australianas están estables y lo daría por completo.
    """
    from datetime import date
    import sqlite3
    try:
        from config import DB_NAME
        conn = sqlite3.connect(DB_NAME)
        n = conn.execute(
            """SELECT COUNT(*) FROM carreras c
                 JOIN hipodromos h ON h.id = c.id_hipodromo
                WHERE c.fecha = ? AND UPPER(COALESCE(h.pais,'')) IN ('USA','CA')""",
            (date.today().isoformat(),)
        ).fetchone()[0]
        conn.close()
        return int(n) > 0
    except Exception:
        return False

# Cuánto esperar entre intentos cuando la cartelera todavía no está publicada.
#
# El daemon arranca de madrugada y TVG no publica la jornada hasta más tarde. Sin
# esta espera pasaba esto: el orquestador corría, no encontraba nada, no marcaba el
# día (correcto), y el bucle lo volvía a lanzar 60 segundos después. Un proceso
# pesado corriendo sin parar toda la madrugada, machacando a TVG, para no traer
# nada — que además es como a uno lo terminan bloqueando.
_ESPERA_REINTENTO = 900        # 15 min
_ultimo_intento = 0.0


def _toca_intentar() -> bool:
    """Si corresponde lanzar el orquestador ahora."""
    if _orquestador_ya_corrio_hoy():
        return False
    return (time.time() - _ultimo_intento) >= _ESPERA_REINTENTO


def _correr_orquestador():
    global _ultimo_intento
    _ultimo_intento = time.time()
    log.info("Corriendo orquestador para %s ...", __import__('datetime').date.today())
    try:
        result = subprocess.run(
            [_PYTHON, _ORQ_FILE],
            cwd=_ORQ_DIR,
            capture_output=True,
            text=True,
            timeout=3600,
        )
        log.info("Orquestador terminó (código %s)", result.returncode)
        if result.stderr:
            # Log últimas 10 líneas del stderr
            lineas = [l for l in result.stderr.strip().splitlines() if l.strip()]
            for l in lineas[-10:]:
                log.info("  orq> %s", l)
    except subprocess.TimeoutExpired:
        log.error("Orquestador superó timeout de 60 min")
    except Exception as exc:
        log.error("Error corriendo orquestador: %s", exc)

    # Marcar solo si realmente hay datos en DB
    if _hay_datos_hoy():
        _marcar_orquestador_hoy()
        log.info("Datos cargados correctamente para hoy — marca escrita.")
    else:
        log.warning("Orquestador terminó pero NO hay datos para hoy — se reintenta "
                    "en %d min (TVG todavía no publicó la jornada).",
                    _ESPERA_REINTENTO // 60)

log.info("=== Daemon micro-pulso iniciado (con orquestador diario) ===")

# Al arrancar se intenta enseguida: _ultimo_intento vale 0.
if _toca_intentar():
    _correr_orquestador()

while True:
    try:
        # Cuando cambia el día, o cuando el intento anterior no encontró jornada
        # y ya pasó la espera. NO en cada vuelta del bucle.
        if _toca_intentar():
            _correr_orquestador()

        micro_pulso.ejecutar_pulso()
        micro_pulso.ejecutar_resultados()
    except Exception as exc:
        log.error("Error en ciclo: %s", exc)
    time.sleep(60)
