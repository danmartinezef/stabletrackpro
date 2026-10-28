# -*- coding: utf-8 -*-
"""Devuelve a su dia las carreras que quedaron con la fecha de UTC.

Danny (27 oct 2026): "Sigue el problema de fechas o algo porque siguen saliendo
carreras como cerradas y no con el resultado por ejemplo en northfield park".

QUE PASO
reparar_jornadas_repetidas.py decidia cual de dos copias era la buena por el dia
de `hora_utc` en UTC. Las carreras de la noche de Colombia (desde las 7 pm, que
ya es medianoche en UTC) "eran" del dia siguiente, y se borro la buena. La
jornada de Northfield del 21 oct quedo partida: 1-5 con fecha 21 y 6-15 con
fecha 22. Ese dia 22 la cartelera ya tenia una carrera 6 "corrida" -la del 21-,
y la de verdad no tenia sitio.

QUE HACE
Para las pistas de Estados Unidos y Canada, toda carrera cuya fecha no es el dia
de Colombia de su instante se pasa a ese dia -un UPDATE de la fecha, el id no
cambia, asi que sus tickets y dividendos siguen colgados de ella-. Si en ese dia
ya hay una carrera con ese numero en esa pista, NO se toca y se dice: ahi hay
que mirar a mano.

    python reparar_jornadas_partidas.py             # mira, no escribe
    python reparar_jornadas_partidas.py --aplicar   # corrige (con respaldo)
"""
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

APLICAR = "--aplicar" in sys.argv
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_AQUI = os.path.dirname(os.path.abspath(__file__))
DB = next((a for a in sys.argv[1:] if a.endswith(".db")), os.path.join(_AQUI, "stabletrack.db"))
PAISES = ("USA", "CA")


def dia_colombia(hora_utc):
    i = datetime.fromisoformat(str(hora_utc).replace("Z", "+00:00"))
    if i.tzinfo is None:
        i = i.replace(tzinfo=timezone.utc)
    return (i.astimezone(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%d")


def main():
    if not os.path.exists(DB):
        print("No encuentro la base: %s" % DB)
        return 2
    print("=" * 76)
    print("  CARRERAS CON LA FECHA DE UTC EN VEZ DE LA DE COLOMBIA")
    print("  base: %s" % DB)
    print("  modo: %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar"))
    print("=" * 76)
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    filas = con.execute(
        "SELECT c.id, c.id_hipodromo, c.fecha, c.numero, c.hora_utc, h.nombre, h.pais "
        "  FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo "
        " WHERE c.hora_utc IS NOT NULL AND c.hora_utc <> '' AND h.pais IN (%s)"
        % ",".join("?" * len(PAISES)), PAISES).fetchall()
    mover, choques = [], []
    for f in filas:
        try:
            dia = dia_colombia(f["hora_utc"])
        except Exception:
            continue
        if dia == f["fecha"]:
            continue
        # SOLO LA HUELLA DEL ERROR: la fecha guardada es el dia UTC del
        # instante y el de Colombia es el anterior (la noche), y ese dia de
        # Colombia la pista ya tiene las carreras de antes de esta. Asi no se
        # mueve una carrera cuya fecha esta bien y lo rancio es su hora.
        if f["fecha"] != str(f["hora_utc"])[:10]:
            continue
        if (datetime.strptime(f["fecha"], "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d") != dia:
            continue
        previas = con.execute("SELECT COUNT(*) FROM carreras WHERE id_hipodromo=? AND fecha=? "
                              "AND numero < ?", (f["id_hipodromo"], dia, f["numero"])).fetchone()[0]
        if not previas:
            continue
        otra = con.execute("SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=? AND numero=?",
                           (f["id_hipodromo"], dia, f["numero"])).fetchone()
        (choques if otra else mover).append((f, dia, otra[0] if otra else None))
    por_dia = {}
    for f, dia, _ in mover:
        por_dia.setdefault((f["nombre"], f["fecha"], dia), []).append(f["numero"])
    for (nom, de, a), nums in sorted(por_dia.items(), key=lambda x: (x[0][1], x[0][0])):
        print("  %-28s %s -> %s  carreras %s" % (nom[:28], de, a, sorted(nums)))
    print("\n  A corregir: %d carreras." % len(mover))
    if choques:
        print("  NO se tocan (ya hay otra con ese numero ese dia): %d" % len(choques))
        for f, dia, otra in choques[:20]:
            print("     %s c%s fecha %s (id %s) choca con id %s del %s"
                  % (f["nombre"], f["numero"], f["fecha"], f["id"], otra, dia))
    if not APLICAR or not mover:
        con.close()
        return 0
    respaldo = DB + ".antes_jornadas_partidas_%s" % time.strftime("%Y%m%d_%H%M%S")
    con.close()
    shutil.copy2(DB, respaldo)
    print("\n  Respaldo: %s" % respaldo)
    con = sqlite3.connect(DB, timeout=30)
    for f, dia, _ in mover:
        con.execute("UPDATE carreras SET fecha=? WHERE id=?", (dia, f["id"]))
    con.commit()
    con.close()
    print("  Corregidas %d carreras." % len(mover))
    return 0


if __name__ == "__main__":
    sys.exit(main())
