# -*- coding: utf-8 -*-
"""Devuelve S36 (Mildura) a su propia fila: la fusion no estaba probada.

Danny (16 sep 2026): "¿y como estas tu tan seguro de que son el mismo hipodromo
o el mismo tipo de carreras? ¿de donde sale cada uno y por que hay dos?".

Tenia razon en preguntar. La prueba buena es la de los CABALLOS, y para AU2/S36
no esta:

    ABQ / ALB : 20 carreras del mismo dia y numero con los MISMOS caballos, y
                540 caballos compartidos en toda su historia -> la misma pista.

    AU2 / S36 : 0 carreras en comun, 403 caballos en una y 90 en la otra,
                CERO compartidos.

El dia de S36 (4 sep) cae justo entre dos jornadas de AU2 (20 ago y 6 sep). Si
fueran la misma pista, algun caballo tendria que repetir, como repiten 540 en
Albuquerque. Ninguno repite. Eso no prueba que sean distintas, pero deja la
fusion sin fundamento — y una fusion sin fundamento no se deja puesta.

Se deshace solo lo de Mildura. Albuquerque se queda: esa si esta probada.

    python deshacer_mildura.py             # mira
    python deshacer_mildura.py --aplicar   # deshace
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

copias = sorted(f for f in os.listdir(os.path.dirname(DB))
                if f.startswith("stabletrack.db.antes_de_unificar_"))
if not copias:
    sys.exit("No encuentro la copia de antes de unificar. Sin ella no se que carreras eran de S36.")
COPIA = os.path.join(os.path.dirname(DB), copias[-1])
print("copia de antes de la fusion: %s" % os.path.basename(COPIA))

vieja = sqlite3.connect(COPIA)
vieja.row_factory = sqlite3.Row
fila = vieja.execute("SELECT codigo, nombre, pais FROM hipodromos WHERE codigo='S36'").fetchone()
if not fila:
    sys.exit("En la copia no hay ningun S36: no hay nada que devolver.")
ids = [r[0] for r in vieja.execute(
    "SELECT id FROM carreras WHERE id_hipodromo=(SELECT id FROM hipodromos WHERE codigo='S36')")]
vieja.close()
print("S36 = %s (%s) con %d carreras" % (fila["nombre"], fila["pais"], len(ids)))

con = sqlite3.connect(DB, timeout=30)
con.row_factory = sqlite3.Row
if con.execute("SELECT 1 FROM hipodromos WHERE codigo='S36'").fetchone():
    print("S36 ya existe en la base: no hay nada que deshacer.")
    sys.exit(0)

# Ningun ticket puede colgar de esas carreras (no cambian de id, pero se revisa).
q = "SELECT COUNT(*) FROM tickets WHERE db_carrera_id IN (%s)" % ",".join("?" * len(ids))
n = con.execute(q, ids).fetchone()[0] if ids else 0
print("tickets enlazados a esas carreras: %d  (siguen valiendo: el id no cambia)" % n)

if not APLICAR:
    print()
    print("SOLO MIRANDO. Para deshacerlo: --aplicar")
    sys.exit(0)

resp = DB + ".antes_de_deshacer_mildura_%s" % time.strftime("%Y%m%d_%H%M%S")
shutil.copy(DB, resp)
print("copia de seguridad: %s" % os.path.basename(resp))

con.execute("INSERT INTO hipodromos (codigo, nombre, pais) VALUES (?,?,?)",
            (fila["codigo"], fila["nombre"], fila["pais"]))
nuevo = con.execute("SELECT id FROM hipodromos WHERE codigo='S36'").fetchone()["id"]
con.executemany("UPDATE carreras SET id_hipodromo=? WHERE id=?", [(nuevo, i) for i in ids])
con.commit()

quedan = con.execute("SELECT COUNT(*) FROM carreras WHERE id_hipodromo=?", (nuevo,)).fetchone()[0]
huerf = con.execute("SELECT COUNT(*) FROM carreras "
                    "WHERE id_hipodromo NOT IN (SELECT id FROM hipodromos)").fetchone()[0]
rotos = con.execute("""SELECT COUNT(*) FROM tickets WHERE db_carrera_id IS NOT NULL
                       AND db_carrera_id <> '' AND NOT EXISTS
                       (SELECT 1 FROM carreras c WHERE c.id = db_carrera_id)""").fetchone()[0]
con.close()
print()
print("S36 vuelve a existir con %d carreras" % quedan)
print("carreras sin hipodromo : %d (debe ser 0)" % huerf)
print("tickets sin su carrera : %d (debe ser 0)" % rotos)
print("DESHECHO" if quedan == len(ids) and not huerf and not rotos else "REVISAR")
