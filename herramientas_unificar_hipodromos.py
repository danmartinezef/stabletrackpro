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

# LA RUTA SALE DE DONDE ESTA ESTE ARCHIVO. Estaba clavada a
# C:\Users\ASUS\Desktop\stabletrack — la computadora VIEJA, de antes de migrar el
# 22 de agosto de 2026. En esta maquina no existe: la herramienta apuntaba a la
# nada.
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)
os.chdir(_AQUI)

import StableTrackPro as core

SOLO_MIRAR = "--aplicar" not in sys.argv

# (que se queda, que se va)
#
# ABQ <- ALB: "Downs at Albuquerque" y "Albuquerque Downs" son LA MISMA pista,
# renombrada el 14 ago 2026. No se decidio por el parecido del nombre sino por
# los CABALLOS: 20 carreras del mismo dia y numero con los mismos caballos, y
# ninguna con caballos distintos. Se queda ABQ, que es el codigo que el scraper
# escribe ahora.
#
# OJO con decidir estas parejas por el nombre. "Emerald Downs" (EE.UU.) y
# "Emerald" (Australia) se parecen igual de bien y son pistas DISTINTAS: 14
# carreras del mismo dia y numero, ni un caballo en comun. Juntarlas habria
# mezclado dos pistas reales y su plata. Comprobar con auditoria_datos.py antes
# de agregar una pareja aqui.
# AU2 <- S36 (Mildura) NO tiene la prueba de los caballos: las dos filas no
# comparten ni un dia, asi que no hay nada que comparar. Lo que hay: Mildura solo
# existe en Australia —no hay otra en el mundo—, y el unico dia de S36 (4 sep) es
# justo un HUECO en el calendario de AU2. Es la misma pista vista por dos
# fuentes. El "pais USA" de S36 es un error: el pais se deduce del nombre.
# Se deja dicho para que nadie la cite despues como si estuviera comprobada.
PARES = [("BTV", "BAT"), ("CNM", "CML"), ("FRT", "FE"),
         ("MED", "MEA"), ("AU2", "S36"), ("O1N", "ORU"),
         ("ABQ", "ALB")]

if not SOLO_MIRAR:
    copia = core.DB_PATH + ".antes_de_unificar_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(core.DB_PATH, copia)
    print("copia de seguridad: %s" % os.path.basename(copia))
    print()

con = sqlite3.connect(core.DB_PATH, timeout=30)
con.row_factory = sqlite3.Row

# NINGUN TICKET PUEDE QUEDARSE SIN SU CARRERA. Se vuelve a comprobar aca contra
# la base, no se confia en lo que se miro antes.
#
# La guarda mira lo que DE VERDAD hace dano. Antes rechazaba si la pista que se
# va tenia cualquier ticket enlazado, y eso era demasiado grueso: las carreras
# que se MUEVEN conservan su id, asi que el `db_carrera_id` del ticket sigue
# valiendo y el ticket no se entera de nada. Con esa guarda, ABQ<-ALB no se podia
# hacer por UN ticket —el Pick de $72.000— que la fusion no tocaba siquiera.
#
# Lo que si rompe un ticket es que su carrera se BORRE, y solo se borran las que
# CHOCAN: misma fecha y mismo numero en las dos pistas, o sea la misma carrera
# cargada dos veces. Eso es lo que se revisa.
for queda, se_va in PARES:
    a = con.execute("SELECT id FROM hipodromos WHERE codigo=?", (queda,)).fetchone()
    b = con.execute("SELECT id FROM hipodromos WHERE codigo=?", (se_va,)).fetchone()
    if not a or not b:
        continue
    n = con.execute(
        """SELECT COUNT(*) FROM tickets t
            WHERE t.db_carrera_id IN (
                  SELECT c2.id FROM carreras c2
                   WHERE c2.id_hipodromo = ?
                     AND EXISTS (SELECT 1 FROM carreras c1
                                  WHERE c1.id_hipodromo = ?
                                    AND c1.fecha = c2.fecha
                                    AND c1.numero = c2.numero))""",
        (b["id"], a["id"])).fetchone()[0]
    if n:
        print("*** %s: %d ticket(s) cuelgan de carreras que se borrarian. "
              "NO SE TOCA NADA. ***" % (se_va, n))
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
