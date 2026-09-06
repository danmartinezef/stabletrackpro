# -*- coding: utf-8 -*-
"""BORRA LO QUE SOBRA. Lo unico que no se toca nunca son los datos.

Danny (6 sep 2026): "los archivos que dejan se borren despues de pasado un
tiempo, porque no puede ser que llenen tanta memoria tan rapido de cosas que
realmente son inutiles, lo unico util son los tickets como tal".

El dia que lo pidio habia 1,3 GB de basura, y un solo archivo —
`mobile/_srv_out.txt` — pesaba 1.028 MB EN UN DIA. El 91% de sus lineas eran un
caballo diciendo que no estaba retirado. Eso ya se apago en el origen
(DEBUG_FINO); esto se encarga de lo que quede.

LO QUE NUNCA SE TOCA, pase lo que pase:
    stabletrack.db          los tickets, los clientes, el dinero
    config.json             la configuracion
    los .json de estado     suspensiones, cierres, lo que el sistema esta usando
    Tickets/                los PDF de los tickets emitidos

LO QUE SE BORRA, con su plazo:
    logs rotados (*.log.1, .2...)        enseguida: son copias de copias
    logs vivos que pasen de 20 MB        se recortan, dejando el final
    salidas de consola (_srv_out, ...)   se recortan igual
    data/*.json del scraper              a los 7 dias: se regeneran solos
    respaldos de la base (.gz)           se guardan los 10 mas nuevos
    copias sueltas (.antes_*, .respaldo) a los 30 dias

    python limpiar_archivos.py            dice que borraria, sin borrar
    python limpiar_archivos.py --hacerlo  lo borra
"""
import gzip
import os
import shutil
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HACERLO = "--hacerlo" in sys.argv or "--aplicar" in sys.argv

TOPE_LOG = 20 * 1024 * 1024      # a partir de aqui se recorta un log vivo
COLA_LOG = 2 * 1024 * 1024       # cuanto se conserva del final al recortar
DIAS_DATA = 7                    # las carteleras del scraper se regeneran solas
DIAS_COPIAS = 30                 # copias sueltas .antes_* / .respaldo_*
RESPALDOS_QUE_QUEDAN = 10        # cuantos .db.gz se guardan

# Lo sagrado. Si algo casa con esto, no se toca ni por error.
INTOCABLES = ("stabletrack.db", "config.json", "device_id.txt")

liberado = 0
acciones = []


def _mb(n):
    return n / (1024.0 * 1024.0)


def _apuntar(que, ruta, tam):
    global liberado
    liberado += tam
    acciones.append((que, os.path.relpath(ruta, RAIZ), tam))


def _es_intocable(ruta):
    nom = os.path.basename(ruta)
    if nom in INTOCABLES:
        return True
    # La base viva y sus archivos de trabajo (-wal, -shm) jamas.
    if nom.startswith("stabletrack.db") and not nom.endswith((".gz",)) \
            and ".antes_" not in nom and ".respaldo_" not in nom:
        return True
    return False


def borrar(ruta):
    tam = os.path.getsize(ruta)
    if _es_intocable(ruta):
        return
    _apuntar("borrar", ruta, tam)
    if HACERLO:
        try:
            os.remove(ruta)
        except OSError as e:
            print("   no se pudo borrar %s: %s" % (ruta, e))


def recortar(ruta):
    """Deja solo el final del archivo. Sirve con el archivo ABIERTO por otro
    proceso, que es el caso de los logs vivos: borrarlo daria 'acceso denegado' y
    ademas el que escribe seguiria apuntando al archivo viejo."""
    tam = os.path.getsize(ruta)
    if _es_intocable(ruta) or tam <= TOPE_LOG:
        return
    _apuntar("recortar", ruta, tam - COLA_LOG)
    if not HACERLO:
        return
    try:
        with open(ruta, "rb") as f:
            f.seek(-COLA_LOG, os.SEEK_END)
            cola = f.read()
        # Se corta en el primer salto de linea para no dejar media linea.
        corte = cola.find(b"\n")
        if corte > 0:
            cola = cola[corte + 1:]
        with open(ruta, "r+b") as f:
            f.write(b"--- recortado por limpiar_archivos.py, se conservo el final ---\n")
            f.write(cola)
            f.truncate()
    except Exception as e:
        print("   no se pudo recortar %s: %s" % (ruta, e))


def main():
    ahora = time.time()
    print("=" * 74)
    print("  LIMPIEZA — %s" % ("BORRANDO DE VERDAD" if HACERLO else "solo mirando"))
    print("=" * 74)

    # ── 1. Logs rotados: son copias de copias ───────────────────────────────
    for base, _dirs, files in os.walk(RAIZ):
        if any(x in base for x in (os.sep + ".git", os.sep + ".venv", os.sep + "node_modules")):
            continue
        for f in files:
            ruta = os.path.join(base, f)
            # *.log.1, *.log.2, *.log.5 ...
            if ".log." in f and f.rsplit(".", 1)[-1].isdigit():
                borrar(ruta)

    # ── 2. Logs vivos y salidas de consola que se fueron de madre ───────────
    for base, _dirs, files in os.walk(RAIZ):
        if any(x in base for x in (os.sep + ".git", os.sep + ".venv", os.sep + "node_modules")):
            continue
        for f in files:
            if f.endswith(".log") or f.startswith("_srv_") or f.endswith("_err.txt") \
                    or f.endswith("_out.txt"):
                try:
                    recortar(os.path.join(base, f))
                except OSError:
                    pass

    # ── 3. Las carteleras del scraper: se regeneran solas ──────────────────
    data = os.path.join(RAIZ, "STScrap", "stabletrack_scraper", "data")
    if os.path.isdir(data):
        for f in os.listdir(data):
            ruta = os.path.join(data, f)
            try:
                if os.path.isfile(ruta) and (ahora - os.path.getmtime(ruta)) > DIAS_DATA * 86400:
                    borrar(ruta)
            except OSError:
                pass

    # ── 4. Respaldos de la base: se guardan los mas nuevos ─────────────────
    resp = os.path.join(RAIZ, "respaldos")
    if os.path.isdir(resp):
        gz = []
        for f in os.listdir(resp):
            ruta = os.path.join(resp, f)
            if os.path.isfile(ruta) and f.endswith(".gz"):
                gz.append((os.path.getmtime(ruta), ruta))
        gz.sort(reverse=True)
        for _t, ruta in gz[RESPALDOS_QUE_QUEDAN:]:
            borrar(ruta)

    # ── 5. Copias sueltas que alguien dejo por el camino ───────────────────
    for base, _dirs, files in os.walk(RAIZ):
        if any(x in base for x in (os.sep + ".git", os.sep + ".venv", os.sep + "node_modules")):
            continue
        for f in files:
            if ".antes_" in f or ".respaldo_" in f:
                ruta = os.path.join(base, f)
                try:
                    if (ahora - os.path.getmtime(ruta)) > DIAS_COPIAS * 86400:
                        borrar(ruta)
                except OSError:
                    pass

    if not acciones:
        print("  No hay nada que limpiar.")
        print("=" * 74)
        return 0

    acciones.sort(key=lambda a: -a[2])
    for que, ruta, tam in acciones[:25]:
        print("  %-9s %8.1f MB  %s" % (que, _mb(tam), ruta))
    if len(acciones) > 25:
        print("  ... y %d archivo(s) mas" % (len(acciones) - 25))
    print("")
    print("  %d archivo(s) · %.1f MB" % (len(acciones), _mb(liberado)))
    if not HACERLO:
        print("")
        print("  Esto fue solo mirar. Para hacerlo:  python limpiar_archivos.py --hacerlo")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    sys.exit(main())
