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
    _APP_ST = r"C:\Users\ASUS\Desktop\stabletrack"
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
    """Verifica que la DB tenga carreras para hoy."""
    from datetime import date
    import sqlite3
    try:
        from config import DB_NAME
        conn = sqlite3.connect(DB_NAME)
        n = conn.execute(
            "SELECT COUNT(*) FROM carreras WHERE fecha=?",
            (date.today().isoformat(),)
        ).fetchone()[0]
        conn.close()
        return n > 0
    except Exception:
        return False

def _correr_orquestador():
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
        log.warning("Orquestador terminó pero NO hay datos en DB para hoy.")

log.info("=== Daemon micro-pulso iniciado (con orquestador diario) ===")

# Correr orquestador inmediatamente si no lo hizo hoy
if not _orquestador_ya_corrio_hoy():
    _correr_orquestador()

while True:
    try:
        # Correr orquestador si cambia el día
        if not _orquestador_ya_corrio_hoy():
            _correr_orquestador()

        micro_pulso.ejecutar_pulso()
        micro_pulso.ejecutar_resultados()
    except Exception as exc:
        log.error("Error en ciclo: %s", exc)
    time.sleep(60)
