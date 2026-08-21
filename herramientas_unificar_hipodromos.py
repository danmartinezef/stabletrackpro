# -*- coding: utf-8 -*-
"""Funde los hipodromos repetidos: uno solo por pista.

Sobrevive el codigo que esta recibiendo las carreras MAS RECIENTES, porque ese
es el que el scraper sigue escribiendo. El otro entrega sus carreras y se borra.
"""
import os
import shutil
import sqlite3
import sys
import time

sys.path.insert(0, r"C:\Users\ASUS\Desktop\stabletrack")
os.chdir(r"C:\Users\ASUS\Desktop\stabletrack")

import StableTrackPro as core

SOLO_MIRAR = "--aplicar" not in sys.argv

# (que se queda, que se va)
PARES = [("BTV", "BAT"), ("CNM", "CML"), ("FRT", "FE"),
         ("MED", "MEA"), ("AU2", "S36"), ("O1N", "ORU")]

if not SOLO_MIRAR:
    copia = core.DB_PATH + ".antes_de_unificar_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(core.DB_PATH, copia)
    print("copia de seguridad: %s" % os.path.basename(copia))
    print()

con = sqlite3.connect(core.DB_PATH, timeout=30)
con.row_factory = sqlite3.Row

# Nadie puede tener tickets colgando: se vuelve a comprobar aca, no se confia en
# lo que se miro antes. Es la base de verdad.
for queda, se_va in PARES:
    n = con.execute("""SELECT COUNT(*) FROM tickets t
                         JOIN carreras ca ON ca.id = t.db_carrera_id
                         JOIN hipodromos h ON h.id = ca.id_hipodromo
                        WHERE h.codigo = ?""", (se_va,)).fetchone()[0]
    if n:
        print("*** %s tiene %d ticket(s) enlazados. NO SE TOCA NADA. ***" % (se_va, n))
        sys.exit(1)

total_movidas = total_borradas = 0
for queda, se_va in PARES:
    a = con.execute("SELECT id, nombre, pais FROM hipodromos WHERE codigo=?", (queda,)).fetchone()
    b = con.execute("SELECT id, nombre, pais FROM hipodromos WHERE codigo=?", (se_va,)).fetchone()
    if not a or not b:
        print("%-4s + %-4s : uno de los dos ya no esta; se salta" % (queda, se_va))
        continue

    # Las que chocan (misma fecha y numero) son la MISMA carrera cargada dos
    # veces: se queda la del sobreviviente y la otra se borra con todo lo suyo.
    chocan = [r[0] for r in con.execute(
        """SELECT c2.id FROM carreras c2
            WHERE c2.id_hipodromo = ?
              AND EXISTS (SELECT 1 FROM carreras c1
                           WHERE c1.id_hipodromo = ?
                             AND c1.fecha = c2.fecha AND c1.numero = c2.numero)""",
        (b["id"], a["id"]))]
    mueven = con.execute("SELECT COUNT(*) FROM carreras WHERE id_hipodromo=?",
                         (b["id"],)).fetchone()[0] - len(chocan)

    print("%-4s <- %-4s : mueven %-4d carreras, se borran %-3d repetidas  (%s | %s)"
          % (queda, se_va, mueven, len(chocan), a["nombre"], b["nombre"]))

    if SOLO_MIRAR:
        continue

    for cid in chocan:
        con.execute("DELETE FROM participantes  WHERE id_carrera=?", (cid,))
        con.execute("DELETE FROM mercados       WHERE id_carrera=?", (cid,))
        con.execute("DELETE FROM pagos_carrera  WHERE id_carrera=?", (cid,))
        con.execute("DELETE FROM carreras       WHERE id=?", (cid,))
    total_borradas += len(chocan)

    con.execute("UPDATE carreras SET id_hipodromo=? WHERE id_hipodromo=?", (a["id"], b["id"]))
    total_movidas += mueven

    # El pais bueno: si el que se queda no lo tiene y el otro si, se lo lleva.
    if (not a["pais"] or a["pais"] in ("Sin país", "Sin pais")) and b["pais"] \
            and b["pais"] not in ("Sin país", "Sin pais"):
        con.execute("UPDATE hipodromos SET pais=? WHERE id=?", (b["pais"], a["id"]))
        print("      (le paso el pais: %s)" % b["pais"])

    con.execute("DELETE FROM hipodromos WHERE id=?", (b["id"],))

if SOLO_MIRAR:
    print()
    print("SOLO MIRANDO. Para aplicarlo: --aplicar")
    sys.exit(0)

con.commit()

# ── Comprobacion despues ────────────────────────────────────────────────────
print()
print("movidas %d carreras, borradas %d repetidas" % (total_movidas, total_borradas))
huerfanas = con.execute(
    "SELECT COUNT(*) FROM carreras WHERE id_hipodromo NOT IN (SELECT id FROM hipodromos)"
).fetchone()[0]
sueltos = con.execute(
    "SELECT COUNT(*) FROM tickets WHERE db_carrera_id IS NOT NULL "
    "AND db_carrera_id NOT IN (SELECT id FROM carreras)").fetchone()[0]
print("carreras sin hipodromo :", huerfanas, "(debe ser 0)")
print("tickets sin su carrera :", sueltos, "(debe ser 0)")

from collections import defaultdict
por = defaultdict(list)
for h in con.execute("SELECT id,codigo,nombre FROM hipodromos"):
    por[core._norm_pista(core._sin_prefijo_pais(h["nombre"]))].append(h["codigo"])
rep = {k: v for k, v in por.items() if len(v) > 1}
print("pistas repetidas       :", len(rep), rep if rep else "")
con.close()

if huerfanas or sueltos:
    print()
    print("*** ALGO QUEDO MAL ***")
    sys.exit(1)
print()
print("UNIFICADO")
