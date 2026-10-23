# -*- coding: utf-8 -*-
"""Que una jornada caida AVISE, aunque nadie tenga una pantalla abierta.

Danny (22 oct 2026): "hay unos hipodromos del dia de hoy que se quedaron con
todas las carreras cerradas... en caso de que fuera que los cancelaron, nunca
dio el aviso".

Eran Gosford e Ipswich, 32 carreras, suspendidas las dos a las 15:18. No salio
un solo mensaje, y el archivo de avisos lo delata: no se escribia desde el 7 de
septiembre. El motivo es que el aviso vivia DENTRO del repintado de la pantalla
—`_avisar_suspendida` solo se llama desde `_estado_carrera_calculo`—, asi que
sin nadie mirando no existia.

Es la tercera vez que muerde la misma forma de fallo: antes fue el vigilante de
fuentes caidas y antes el sondeo de TVG, los dos atados a una ventana abierta.

Y de paso se vigila lo que hizo que esas pistas salieran cerradas de entrada:
una hora de largada inventada a partir del instante en que las cerramos.

No toca la red, ni Telegram, ni los archivos de verdad: todo en una carpeta
aparte y una copia de la base.

    python auditoria_suspensiones.py
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)

# La base buena es la de mas afuera (en un worktree suele quedar una de pruebas).
RAIZ, _busca = None, _AQUI
for _ in range(6):
    if os.path.exists(os.path.join(_busca, "stabletrack.db")):
        RAIZ = _busca
    _padre = os.path.dirname(_busca)
    if _padre == _busca:
        break
    _busca = _padre

_corral = tempfile.mkdtemp(prefix="susp_")

import StableTrackPro as core

# ── el corral ───────────────────────────────────────────────────────────────
core._AVISADOS_PATH = os.path.join(_corral, "avisados_de_mentira.json")
core._SUSP_ARCHIVO = os.path.join(_corral, "suspendidas_de_mentira.json")
_mensajes = []
core.notificar_evento_async = lambda ev, txt="", cli=None, det="": _mensajes.append((ev, txt))
core._tg_enviar = lambda *a, **k: None
core._cliente_avisable = lambda *a, **k: None

fallos = []


def prueba(nombre, cond, detalle=""):
    print("  %-5s %s%s" % ("OK" if cond else "FALLA", nombre,
                           ("\n        " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(nombre)


def _jornada(codigo, nombre, n_carreras):
    """Una pista de mentira con sus carreras, como la que arma la cartelera."""
    base = datetime.now() + timedelta(hours=2)
    return {"codigo": codigo, "nombre": nombre,
            "carreras": [{"numero": i + 1,
                          "track_codigo": codigo,
                          "hora": "",
                          "cierre": base + timedelta(minutes=30 * i),
                          "_cierre_original": base + timedelta(minutes=30 * i),
                          "caballos": []}
                         for i in range(n_carreras)]}


def _suspender(nombre_pista, numeros):
    """Escribe el archivo de suspensiones como lo escribe el daemon de Stake."""
    d = {"%s|%d" % (core._norm_pista(nombre_pista), n): time.time() for n in numeros}
    with open(core._SUSP_ARCHIVO, "w", encoding="utf-8") as f:
        json.dump(d, f)
    # `_leer_suspendidas` guarda lo leido durante 1 segundo. Sin invalidar eso,
    # esta prueba se vuelve una moneda al aire: si las comprobaciones caen dentro
    # del mismo segundo, la segunda lee el archivo de la primera y falla sin que
    # nada este mal. Ya paso una vez.
    core._susp_cache_ts = 0.0
    core._susp_cache = {}


print("=" * 70)
print("  UNA JORNADA CAIDA TIENE QUE AVISAR SOLA")
print("=" * 70)
print()

print("1. SIN NADIE MIRANDO, LA SUSPENSION SE DETECTA")
jor = _jornada("A58", "Gosford", 8)
_suspender("Gosford", range(1, 9))
core.HIPODROMOS = []                      # como esta en el servidor central
del _mensajes[:]
cerradas = core._vigilar_suspensiones([jor])
prueba("el vigilante ve las 8 carreras cerradas", cerradas == 8,
       "vio %d" % cerradas)
prueba("y manda un aviso", bool(_mensajes), "no mando nada")

print()
print("2. UN SOLO MENSAJE POR JORNADA, NO OCHO")
# Danny (4 sep 2026): "me parece absurdo que te mande una por una si las
# suspendes todas a la vez".
prueba("manda UN mensaje, no uno por carrera", len(_mensajes) == 1,
       "mando %d mensajes: %s" % (len(_mensajes), [m[1] for m in _mensajes[:4]]))
if _mensajes:
    prueba("y dice que se cayo la jornada entera",
           _mensajes[0][0] == "hipodromo_suspendido",
           "el evento fue %r" % (_mensajes[0][0],))

print()
print("3. NO LO REPITE EN LA VUELTA SIGUIENTE")
del _mensajes[:]
core._vigilar_suspensiones([jor])
prueba("la segunda pasada no vuelve a avisar", not _mensajes,
       "repitio: %s" % [m[1] for m in _mensajes])

print()
print("4. UNA CARRERA SUELTA SIGUE AVISANDO POR SU CUENTA")
core._AVISADOS_PATH = os.path.join(_corral, "avisados2.json")
jor2 = _jornada("A71", "Ipswich", 6)
_suspender("Ipswich", [3])                # solo una
core.HIPODROMOS = []
del _mensajes[:]
core._vigilar_suspensiones([jor2])
prueba("avisa de la carrera suelta", len(_mensajes) == 1,
       "mando %d" % len(_mensajes))
if _mensajes:
    prueba("y NO la trata como jornada caida",
           _mensajes[0][0] == "carrera_suspendida",
           "el evento fue %r" % (_mensajes[0][0],))

print()
print("5. LA HORA DE LARGADA NO SE INVENTA DEL CIERRE")
# Lo que hizo que Gosford e Ipswich salieran cerradas de entrada: al crear la
# fila, `hora_utc` se sacaba de `cierre` — y `cierre` vale la hora pautada ANTES
# de cerrar y el instante del cierre DESPUES. Una carrera sin hora conocida
# quedaba diciendo que corrio justo cuando la cerramos.
import inspect
_fuente = inspect.getsource(core._carrera_db_id_de_api) if hasattr(
    core, "_carrera_db_id_de_api") else ""
if not _fuente:
    # El nombre puede cambiar: se busca el INSERT por su texto.
    _todo = inspect.getsource(core)
    _i = _todo.find("INSERT INTO carreras (id_hipodromo, fecha, numero, hora, hora_utc, estado)")
    _fuente = _todo[max(0, _i - 1800):_i + 400] if _i > 0 else ""
prueba("ningun INSERT de carreras saca hora_utc de `cierre`",
       bool(_fuente) and 'carrera.get("_cierre_original") or carrera.get("cierre")' not in _fuente,
       "sigue el `or carrera.get(\"cierre\")` delante del INSERT")

print()
print("6. EN LA BASE DE VERDAD: JORNADAS CON LAS HORAS APRETADAS")
# La firma del fallo: todas las carreras de una pista a pocos minutos unas de
# otras. Eso no es una jornada, es el tiempo que tardo el programa en
# recorrerlas.
if RAIZ:
    _copia = os.path.join(_corral, "base.db")
    shutil.copy(os.path.join(RAIZ, "stabletrack.db"), _copia)
    con = sqlite3.connect(_copia)
    con.row_factory = sqlite3.Row
    from datetime import timezone as _tz
    _hoy = (datetime.now(_tz.utc) - timedelta(hours=5)).strftime("%Y-%m-%d")
    malas = []
    for h in con.execute("""SELECT c.fecha, h.codigo, h.nombre, COUNT(*) n
                              FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
                             WHERE c.fecha >= date('now', '-7 day')
                               AND c.hora_utc IS NOT NULL AND c.hora_utc <> ''
                             GROUP BY c.fecha, h.id HAVING n >= 4"""):
        hs = [r[0] for r in con.execute(
            """SELECT c.hora_utc FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
                WHERE c.fecha = ? AND h.codigo = ? AND c.hora_utc <> ''""",
            (h["fecha"], h["codigo"]))]
        try:
            ds = sorted(datetime.fromisoformat(x.replace("Z", "+00:00")) for x in hs)
        except Exception:
            continue
        if len(ds) >= 4 and (ds[-1] - ds[0]).total_seconds() / 60 < 15:
            malas.append((h["fecha"], h["codigo"], h["nombre"], len(ds),
                          (ds[-1] - ds[0]).total_seconds() / 60))
    for f in sorted(malas):
        print("     %s %-6s %-22s %2d carreras en %.0f min"
              % (f[0], f[1], (f[2] or "")[:22], f[3], f[4]))
    _de_hoy = [m for m in malas if m[0] == _hoy]
    prueba("ninguna jornada de HOY tiene las horas inventadas", not _de_hoy,
           "%d jornadas: %s" % (len(_de_hoy), ", ".join(m[1] for m in _de_hoy)))
    if malas and not _de_hoy:
        print("     (las de dias pasados son de antes del arreglo; no se corrigen"
              " solas porque el orquestador solo rellena las horas VACIAS)")
    con.close()
else:
    print("     (no encuentro la base: no se pudo mirar)")

shutil.rmtree(_corral, ignore_errors=True)
print()
print("=" * 70)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
sys.stdout.flush()
os._exit(1 if fallos else 0)
