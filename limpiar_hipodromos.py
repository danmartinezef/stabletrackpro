# -*- coding: utf-8 -*-
"""Saca de la base los hipodromos y las carreras que no sirven para nada.

Danny (16 sep 2026): "¿esos codigos viejos son inutiles o basura? Borra lo que
ya no se use para nada".

QUE BORRA

  A. HIPODROMOS SIN NI UNA CARRERA. Son 100 de 402. Casi todos vienen de
     `LISTA_HIPODROMOS`, la lista de 104 pistas escrita a mano en config.py: se
     creaban en la base aunque la fuente no diera ni una carrera. Santa Anita,
     Aqueduct, Fair Grounds... pistas de verdad, pero filas vacias.

     Borrarlas NO las pierde: si manana TVG las da, `_upsert_hipodromo` las crea
     otra vez sola (INSERT OR IGNORE). La fila no es la pista; es una anotacion.

     Aqui caen tambien las dos que dejaron un codigo viejo huerfano —WRO (Will
     Rogers Downs, 0 carreras, mientras WRD corre hoy) y HAS (Hastings
     Racecourse, 0 carreras)—, que eran el pendiente "2 pistas dejaron una fila
     vacia al cambiarles el codigo".

  B. CARRERAS FANTASMA: sin un solo caballo Y sin hora. Son 3 en toda la base.
     Una fila asi no se puede mostrar, ni resolver, ni comprobar: es el hueco por
     el que se vendieron 21 tickets que despues no habia forma de verificar.

NO SE BORRA NADA QUE TENGA UN TICKET COLGANDO. Se comprueba contra la base, no
contra lo que se miro antes, y si aparece uno la pista o la carrera se deja
quieta y se dice.

Tampoco se tocan las pistas que SI tienen carreras, por viejas que sean: esa es
la historia de la que cuelgan los tickets.

    python limpiar_hipodromos.py             # cuenta, no borra
    python limpiar_hipodromos.py --aplicar   # borra
"""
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

# Carreras sin caballos, sin hora y sin ningun ticket colgando.
FANTASMA = """SELECT c.id, c.fecha, c.numero, h.codigo, h.nombre
                FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
               WHERE (c.hora_utc IS NULL OR c.hora_utc = '')
                 AND NOT EXISTS (SELECT 1 FROM participantes p WHERE p.id_carrera = c.id)
                 AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.db_carrera_id = c.id)"""

# Pistas sin ninguna carrera y sin ningun ticket que las nombre.
VACIAS = """SELECT h.id, h.codigo, h.nombre, h.pais FROM hipodromos h
             WHERE NOT EXISTS (SELECT 1 FROM carreras c WHERE c.id_hipodromo = h.id)
               AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.hipodromo = h.nombre)"""


def main():
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    fantasmas = list(con.execute(FANTASMA))
    vacias = list(con.execute(VACIAS))
    tot_h = con.execute("SELECT COUNT(*) FROM hipodromos").fetchone()[0]
    tot_c = con.execute("SELECT COUNT(*) FROM carreras").fetchone()[0]

    print("=" * 76)
    print("  LO QUE NO SIRVE PARA NADA")
    print("=" * 76)
    print("  carreras fantasma (sin caballos y sin hora) : %d de %d" % (len(fantasmas), tot_c))
    for f in fantasmas:
        print("     %-5s %-26s %s c%s" % (f["codigo"] or "—", (f["nombre"] or "")[:26],
                                          f["fecha"], f["numero"]))
    print()
    print("  hipodromos sin ni una carrera               : %d de %d" % (len(vacias), tot_h))
    for h in vacias[:12]:
        print("     %-5s %-34s %s" % (h["codigo"] or "—", (h["nombre"] or "")[:34], h["pais"] or "?"))
    if len(vacias) > 12:
        print("     ... y %d mas" % (len(vacias) - 12))

    # Las que se salvan por tener un ticket que las nombra: se dicen, no se callan.
    protegidas = list(con.execute(
        """SELECT h.codigo, h.nombre FROM hipodromos h
            WHERE NOT EXISTS (SELECT 1 FROM carreras c WHERE c.id_hipodromo = h.id)
              AND EXISTS (SELECT 1 FROM tickets t WHERE t.hipodromo = h.nombre)"""))
    if protegidas:
        print()
        print("  NO se borran (vacias pero con un ticket que las nombra): %d" % len(protegidas))
        for h in protegidas:
            print("     %-5s %s" % (h["codigo"] or "—", h["nombre"]))

    print()
    print("  Si manana la fuente vuelve a dar cualquiera de estas pistas, se crea")
    print("  sola otra vez: `_upsert_hipodromo` hace INSERT OR IGNORE. La fila no")
    print("  es la pista, es solo una anotacion.")

    if not fantasmas and not vacias:
        print("\n  No hay nada que limpiar.")
        con.close()
        return 0
    if not APLICAR:
        print()
        print("  SOLO CONTANDO. Para borrarlo: --aplicar")
        con.close()
        return 1

    copia = DB + ".antes_de_limpiar_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(DB, copia)
    print()
    print("  copia de seguridad: %s" % os.path.basename(copia))

    for f in fantasmas:
        con.execute("DELETE FROM participantes WHERE id_carrera=?", (f["id"],))
        con.execute("DELETE FROM mercados      WHERE id_carrera=?", (f["id"],))
        con.execute("DELETE FROM pagos_carrera WHERE id_carrera=?", (f["id"],))
        con.execute("DELETE FROM carreras      WHERE id=?", (f["id"],))
    # Las vacias se recalculan DESPUES de borrar las fantasmas: una pista que solo
    # tenia una carrera fantasma acaba de quedarse sin ninguna.
    con.commit()
    vacias2 = list(con.execute(VACIAS))
    con.executemany("DELETE FROM hipodromos WHERE id=?", [(h["id"],) for h in vacias2])
    con.commit()

    q_h = con.execute("SELECT COUNT(*) FROM hipodromos").fetchone()[0]
    q_c = con.execute("SELECT COUNT(*) FROM carreras").fetchone()[0]
    huerf = con.execute("SELECT COUNT(*) FROM carreras "
                        "WHERE id_hipodromo NOT IN (SELECT id FROM hipodromos)").fetchone()[0]
    rotos = con.execute("""SELECT COUNT(*) FROM tickets WHERE db_carrera_id IS NOT NULL
                           AND db_carrera_id <> '' AND NOT EXISTS
                           (SELECT 1 FROM carreras c WHERE c.id = db_carrera_id)""").fetchone()[0]
    con.close()
    print()
    print("  carreras borradas  : %d   (quedan %d de %d)" % (len(fantasmas), q_c, tot_c))
    print("  hipodromos borrados: %d   (quedan %d de %d)" % (len(vacias2), q_h, tot_h))
    print("  carreras sin pista : %d  (debe ser 0)" % huerf)
    print("  tickets sin carrera: %d  (debe ser 0)" % rotos)
    print("  " + ("LIMPIO" if not huerf and not rotos else "REVISAR"))
    return 0 if not huerf and not rotos else 1


if __name__ == "__main__":
    sys.exit(main())
