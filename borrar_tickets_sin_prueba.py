# -*- coding: utf-8 -*-
"""Borra los tickets viejos que no se pueden comprobar ni reparar.

Danny (16 sep 2026): "borra esos tickets por completo, eliminalos para que en el
futuro no representen otro problema".

QUE BORRA, y por que esos
-------------------------
Dos grupos, los unicos que quedaron sin arreglo posible:

  A. Tickets colgados de una carrera que en la base NO TIENE NI UN CABALLO. El
     scraper nunca llego a guardar la jornada de esa carrera, asi que no hay
     forma de saber quien corrio ni quien gano.

  B. Tickets ya resueltos SIN PRUEBA de por que: ni resultado oficial en
     pagos_carrera, ni el `prueba_resultado` que se empezo a guardar el 16 sep
     2026. Se decidieron con el feed vivo de TVG, que vivia solo en la memoria
     del proceso.

Los dos son de agosto y principios de septiembre, de las pruebas de Danny. Lo
que NO se puede hacer nunca es borrar tickets de un negocio andando: un ticket
es el comprobante de una apuesta. Esto vale porque el programa todavia no esta
en uso y son todos de prueba — Danny: "TODO SON PRUEBAS, NO IMPORTA ESO DE
'MOVER PLATA' PORQUE NO ES PLATA REAL".

Antes de borrar
---------------
1. Copia completa de la base.
2. Volcado de los tickets a un JSON, con todo lo que tenian. Borrar sin dejar
   constancia de QUE se borro es peor que no borrar: si manana aparece una duda
   sobre uno de esos codigos, la respuesta tiene que existir en algun lado.

Lo que NO se toca: las carreras, los caballos ni los resultados. Solo los
tickets.

Los PIN no hay que devolverlos a mano: `_liberar_pin_pool` es un no-op a
proposito y el pool se reinicia entero cada dia (ver init_db), para que un PIN
no se repita dentro de la misma jornada.

    python borrar_tickets_sin_prueba.py             # lista, no borra
    python borrar_tickets_sin_prueba.py --aplicar   # borra
"""
import json
import os
import shutil
import sqlite3
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv

import StableTrackPro as core

_padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if os.path.exists(_padre) and os.path.abspath(_padre) != os.path.abspath(core.DB_PATH):
    core.DB_PATH = _padre
DB = core.DB_PATH

SIN_CABALLOS = """SELECT t.* FROM tickets t JOIN carreras ca ON ca.id = t.db_carrera_id
                  WHERE NOT EXISTS (SELECT 1 FROM participantes p
                                     WHERE p.id_carrera = ca.id)"""
SIN_PRUEBA = """SELECT t.* FROM tickets t
                WHERE t.resultado IN ('ganador','perdedor')
                  AND COALESCE(t.prueba_resultado,'') = ''
                  AND NOT EXISTS (SELECT 1 FROM pagos_carrera p
                                   WHERE p.id_carrera = t.db_carrera_id)"""


def main():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    a = {r["id"]: r for r in con.execute(SIN_CABALLOS)}
    b = {r["id"]: r for r in con.execute(SIN_PRUEBA)}
    todos = dict(a)
    todos.update(b)
    total = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]

    print("=" * 78)
    print("  TICKETS QUE NO SE PUEDEN COMPROBAR NI REPARAR")
    print("=" * 78)
    print("  sobre carreras sin un solo caballo : %d" % len(a))
    print("  resueltos sin prueba de por que    : %d" % len(b))
    print("  en los dos grupos                  : %d" % len(set(a) & set(b)))
    print("  A BORRAR                           : %d  de %d tickets" % (len(todos), total))
    print("  base: %s" % DB)
    print("  modo: %s" % ("APLICAR (borra)" if APLICAR else "solo listar"))
    if not todos:
        print("\n  No hay ninguno. Nada que hacer.")
        con.close()
        return 0

    cobrados = [t for t in todos.values() if t["cobrado"]]
    if cobrados:
        print()
        print("  OJO: %d de estos estan COBRADOS. Ahi salio plata de la caja de" % len(cobrados))
        print("  verdad, y al borrarlos ese movimiento deja de figurar:")
        for t in cobrados:
            print("     %-13s %s  $%-9s premio $%s"
                  % (t["codigo"], (t["fecha"] or "")[:10], t["monto"], t["premio"]))

    print()
    print("  Los cuadres de caja ya cerrados NO cambian: cada uno guarda su propio")
    print("  texto impreso, congelado. Pero si se vuelve a contar un periodo viejo,")
    print("  saldran menos tickets que los que dice el papel de ese dia.")

    if not APLICAR:
        print()
        print("  SOLO LISTANDO. Para borrarlos: --aplicar")
        con.close()
        return 1

    marca = time.strftime("%Y%m%d_%H%M%S")
    copia = DB + ".antes_de_borrar_tickets_%s" % marca
    shutil.copy(DB, copia)
    print()
    print("  copia de la base : %s" % os.path.basename(copia))

    volcado = os.path.join(os.path.dirname(DB), "tickets_borrados_%s.json" % marca)
    with open(volcado, "w", encoding="utf-8") as f:
        json.dump([{k: t[k] for k in t.keys()} for t in todos.values()],
                  f, ensure_ascii=False, indent=1)
    print("  constancia       : %s" % os.path.basename(volcado))

    ids = list(todos)
    con.executemany("DELETE FROM tickets WHERE id = ?", [(i,) for i in ids])
    con.commit()

    quedan = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    sobran_a = con.execute("SELECT COUNT(*) FROM (%s)" % SIN_CABALLOS).fetchone()[0]
    sobran_b = con.execute("SELECT COUNT(*) FROM (%s)" % SIN_PRUEBA).fetchone()[0]
    con.close()
    print()
    print("  borrados : %d" % len(ids))
    print("  quedan   : %d tickets  (antes %d)" % (quedan, total))
    print("  repaso   : sin caballos %d, sin prueba %d  (los dos deben ser 0)"
          % (sobran_a, sobran_b))
    print("  " + ("LISTO" if not sobran_a and not sobran_b else "REVISAR"))
    return 0 if not sobran_a and not sobran_b else 1


if __name__ == "__main__":
    sys.exit(main())
