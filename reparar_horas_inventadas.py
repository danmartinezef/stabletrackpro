# -*- coding: utf-8 -*-
"""Borra las horas de largada que no son horas, sino sellos de cuando las cerramos.

Danny (22 oct 2026): "hay unos hipodromos del dia de hoy que se quedaron con
todas las carreras cerradas".

QUE PASABA
Al crear la fila de una carrera que el orquestador todavia no habia guardado, el
programa sacaba `hora_utc` de `cierre`. Y `cierre` vale dos cosas distintas
segun el momento: la hora PAUTADA mientras la carrera esta abierta, y el INSTANTE
EN QUE SE CERRO despues —hay seis sitios en `estado_carrera` que hacen
`carrera["cierre"] = ahora`—. Asi que a una carrera sin hora conocida se le
guardaba como hora de largada el momento en que la cerramos.

Se reconoce a simple vista, porque el sello lleva el ritmo del programa y no el
de una jornada:

    Gosford  22 oct   c1 9:24 PM  c2 9:25 PM  c3 9:26 PM ... c8 9:32 PM
    Ipswich  22 oct   c1 4:19 PM  c2 4:19 PM  c3 4:20 PM ... c6 4:21 PM

Ocho carreras en nueve minutos no es un hipodromo: es lo que tardo el programa
en recorrerlas. Y como `hora_utc` es el campo con el que se decide si una
carrera ya corrio, esas carreras nacian cerradas y no se podian pagar nunca.

LA CAUSA YA ESTA ARREGLADA (StableTrackPro.py: solo se usa `_cierre_original`).
Esto es lo otro que hay que hacer: los datos que quedaron. No se corrigen solos
porque el orquestador solo rellena las horas VACIAS — una hora inventada le
parece un dato bueno y no la toca.

QUE HACE
Busca jornadas de 4 o mas carreras cuyas horas quepan todas en 15 minutos
—fisicamente imposible— y les BORRA la hora. No inventa ninguna: deja el hueco,
que es la verdad, y asi el orquestador puede rellenarlo en su siguiente vuelta
si la fuente todavia la tiene.

    python reparar_horas_inventadas.py             # mira, no escribe
    python reparar_horas_inventadas.py --aplicar   # borra las inventadas
"""
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime

APLICAR = "--aplicar" in sys.argv
VENTANA_MIN = 15          # 4+ carreras en menos de esto no es una jornada
MINIMO = 4
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ, _b = None, _AQUI
for _ in range(6):
    if os.path.exists(os.path.join(_b, "stabletrack.db")):
        RAIZ = _b
    _p = os.path.dirname(_b)
    if _p == _b:
        break
    _b = _p
if RAIZ is None:
    print("No encuentro stabletrack.db.")
    sys.exit(2)
DB = os.path.join(RAIZ, "stabletrack.db")


def _instante(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def jornadas_inventadas(con):
    """[(fecha, codigo, nombre, [ids], minutos)] de las que no pueden ser reales."""
    salida = []
    for h in con.execute("""SELECT c.fecha, h.id hid, h.codigo, h.nombre, COUNT(*) n
                              FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
                             WHERE c.hora_utc IS NOT NULL AND c.hora_utc <> ''
                             GROUP BY c.fecha, h.id HAVING n >= ?""", (MINIMO,)):
        filas = con.execute(
            """SELECT id, hora_utc FROM carreras
                WHERE fecha = ? AND id_hipodromo = ? AND hora_utc <> ''""",
            (h["fecha"], h["hid"])).fetchall()
        ds = [(r["id"], _instante(r["hora_utc"])) for r in filas]
        ds = [(i, d) for i, d in ds if d is not None]
        if len(ds) < MINIMO:
            continue
        orden = sorted(d for _, d in ds)
        minutos = (orden[-1] - orden[0]).total_seconds() / 60.0
        if minutos < VENTANA_MIN:
            salida.append((h["fecha"], h["codigo"], h["nombre"] or "",
                           [i for i, _ in ds], minutos))
    return salida


def main():
    print("=" * 74)
    print("  HORAS QUE NO SON HORAS, SINO EL SELLO DE CUANDO LAS CERRAMOS")
    print("  base: %s" % DB)
    print("  modo: %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar"))
    print("=" * 74)
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    malas = jornadas_inventadas(con)
    if not malas:
        print("\n  Nada que corregir.")
        con.close()
        return 0

    total = sum(len(ids) for _, _, _, ids, _ in malas)
    print("  jornadas imposibles : %d" % len(malas))
    print("  carreras afectadas  : %d" % total)
    print()
    for fecha, cod, nom, ids, mins in sorted(malas)[-20:]:
        print("     %s  %-6s %-24s %2d carreras en %4.0f min"
              % (fecha, cod, nom[:24], len(ids), mins))
    if len(malas) > 20:
        print("     ... y %d jornadas mas" % (len(malas) - 20))

    if not APLICAR:
        print()
        print("  SOLO MIRANDO. Para borrar esas horas: --aplicar")
        con.close()
        return 1

    resp = DB + ".antes_de_horas_inventadas_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(DB, resp)
    print()
    print("  copia de seguridad: %s" % os.path.basename(resp))
    ids = [i for _, _, _, lista, _ in malas for i in lista]
    con.executemany("UPDATE carreras SET hora_utc='', hora='' WHERE id=?",
                    [(i,) for i in ids])
    con.commit()

    # Y SE VUELVE A MIRAR, que es lo unico que prueba que se hizo.
    quedan = jornadas_inventadas(con)
    con.close()
    print("  horas borradas : %d" % len(ids))
    print("  quedan mal     : %d jornadas  (debe ser 0)" % len(quedan))
    print("  " + ("LISTO" if not quedan else "REVISAR"))
    return 0 if not quedan else 1


if __name__ == "__main__":
    sys.exit(main())
