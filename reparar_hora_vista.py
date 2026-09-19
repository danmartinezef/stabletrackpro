# -*- coding: utf-8 -*-
"""La hora QUE SE VE, recalculada desde la que manda.

Danny (19 sep 2026): "Northfield, Scioto, Hoosier y Tioga, todas tienen problemas
de horario"... "eso no puede pasar en NINGUN hipodromo NINGUN dia".

QUE PASABA
`hora` (la caratula que se lee: "6:15 PM") y `hora_utc` (el instante, que es con
el que se decide si una carrera sigue abierta) se guardaban CADA UNA POR SU LADO.

En las pistas que vienen de TVG las dos salen del mismo postTime y coinciden. En
las de trote, la caratula venia de USTA —que publica la hora del RELOJ DE LA
PISTA— y el instante venia de TVG. En septiembre el este de EE.UU. va en EDT
(UTC-4) y Colombia en UTC-5: una hora clavada de diferencia.

    Scioto Downs c1    se veia  5:25 PM     el instante decia  4:25 PM

Medido sobre la base entera: 14.364 carreras con las dos horas, y

    +60 min   6.506 carreras  (45%)
      0 min   5.774 carreras  (40%)
    +120 min    362 · -120 min 118 · -60 min 54

QUE HACE
Recalcula `hora` desde `hora_utc`, que es la unica que manda. No inventa nada: si
una fila no tiene instante, no se toca. Es la MISMA cuenta que hace ahora el
orquestador al guardar, asi que despues de esto las dos no pueden discrepar.

    python reparar_hora_vista.py             # mira, no escribe
    python reparar_hora_vista.py --aplicar   # corrige
"""
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:
    print("Falta zoneinfo/tzdata."); sys.exit(2)

BOGOTA = ZoneInfo("America/Bogota")
APLICAR = "--aplicar" in sys.argv
RAIZ = os.path.dirname(os.path.abspath(__file__))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _db():
    padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                         "stabletrack.db")
    return padre if os.path.exists(padre) else os.path.join(RAIZ, "stabletrack.db")


def caratula(hora_utc):
    """El instante, escrito como lo lee el cajero. None si no se puede."""
    try:
        i = datetime.fromisoformat(str(hora_utc).replace("Z", "+00:00"))
        if i.tzinfo is None:
            i = i.replace(tzinfo=timezone.utc)
        return i.astimezone(BOGOTA).strftime("%I:%M %p").lstrip("0")
    except Exception:
        return None


def main():
    db = _db()
    print("=" * 74)
    print("  LA HORA QUE SE VE, DESDE LA QUE MANDA")
    print("  base: %s" % db)
    print("  modo: %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar"))
    print("=" * 74)
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    filas = con.execute(
        """SELECT c.id, c.fecha, c.hora, c.hora_utc, h.nombre
             FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
            WHERE c.hora_utc IS NOT NULL AND c.hora_utc <> ''""").fetchall()

    cambios, por_pista, sin_instante = [], {}, 0
    for r in filas:
        bien = caratula(r["hora_utc"])
        if bien is None:
            sin_instante += 1
            continue
        if (r["hora"] or "").strip() != bien:
            cambios.append((r["id"], r["hora"], bien))
            por_pista[r["nombre"]] = por_pista.get(r["nombre"], 0) + 1

    print("  carreras con instante : %d" % len(filas))
    print("  hay que corregir      : %d" % len(cambios))
    if sin_instante:
        print("  con el instante ilegible (no se tocan): %d" % sin_instante)
    print()
    print("  las pistas mas afectadas:")
    for n, k in sorted(por_pista.items(), key=lambda x: -x[1])[:8]:
        print("     %-28s %5d carreras" % (n[:28], k))
    print()
    for _id, antes, bien in cambios[:6]:
        print("     ejemplo: se veia %-9s  ->  %s" % (antes, bien))

    if not cambios:
        print("\n  Nada que corregir.")
        con.close()
        return 0
    if not APLICAR:
        print()
        print("  SOLO MIRANDO. Para corregirlo: --aplicar")
        con.close()
        return 1

    resp = db + ".antes_de_hora_vista_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(db, resp)
    print()
    print("  copia de seguridad: %s" % os.path.basename(resp))
    con.executemany("UPDATE carreras SET hora=? WHERE id=?",
                    [(bien, _id) for _id, _antes, bien in cambios])
    con.commit()

    # Y SE VUELVE A MIRAR, que es lo unico que prueba que se hizo.
    quedan = 0
    for r in con.execute(
            """SELECT c.hora, c.hora_utc FROM carreras c
                WHERE c.hora_utc IS NOT NULL AND c.hora_utc <> ''"""):
        bien = caratula(r["hora_utc"])
        if bien is not None and (r["hora"] or "").strip() != bien:
            quedan += 1
    con.close()
    print("  corregidas : %d" % len(cambios))
    print("  quedan mal : %d  (debe ser 0)" % quedan)
    print("  " + ("LISTO" if not quedan else "REVISAR"))
    return 0 if not quedan else 1


if __name__ == "__main__":
    sys.exit(main())
