# -*- coding: utf-8 -*-
"""Endereza la `hora_utc` de las carreras que quedaron con la hora corrida.

QUE ESTABA MAL
  De cada carrera la base guarda la hora dos veces: `hora`, el texto que se ve en
  pantalla (ya en hora de COLOMBIA), y `hora_utc`, el instante. `hora_utc` es la
  que MANDA: con ella se decide si una carrera sigue abierta (hora_utc + 25 min)
  y en que orden salen las pistas.

  El orquestador calculaba `hora_utc` leyendo el TEXTO de `hora` y volviendolo a
  convertir como si fuera la hora local del hipodromo —o New York por defecto—
  cuando en realidad ya venia en hora de Colombia. Asi quedaba corrida:

      Eastern y todo lo que caia en el "por defecto"   60 min ANTES
      Los Angeles / Phoenix                           120 min DESPUES
      Chicago                                          bien, de casualidad

  Consecuencia: casi todas las carreras se daban por corridas 35 minutos antes de
  largar, las de California seguian abiertas dos horas de mas, y la lista de
  pistas salia revuelta porque cada una arrastraba un error distinto.

  Comprobado el 5 sep 2026: Pocono Downs carrera 8 arranco a las 2:19 PM y en la
  base figuraba a la 1:14 PM.

QUE ARREGLA ESTO
  El origen ya esta corregido (scraper_tvg manda el instante hecho y el
  orquestador lo usa tal cual), asi que toda pista que siga en la cartelera se
  reescribe sola en la siguiente pasada. Lo que NO se reescribe solo son las
  pistas que ya terminaron su jornada y salieron del feed: sus filas se quedan
  con el valor viejo. Para esas es este script.

  Se corrige la HORA DEL RELOJ y se respeta el DIA: el desfase se toma como el
  mas corto entre las dos lecturas (siempre es menor de tres horas), asi una
  carrera de la medianoche no se cambia de fecha.

COMO SE USA
  python reparar_hora_utc.py                 -> simulacion de HOY
  python reparar_hora_utc.py --aplicar       -> lo escribe
  python reparar_hora_utc.py 2026-09-04 --aplicar

OJO CON USTA
  La fuente de trote (USTA) SI publica en la hora del hipodromo, y para esas
  pocas pistas la diferencia entre `hora` y `hora_utc` es legitima. Por eso esto
  no corre solo: se mira primero la simulacion, que lista pista por pista.
"""
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stabletrack.db")
ZONA_COLOMBIA = timezone(timedelta(hours=-5))     # Colombia no tiene horario de verano

APLICAR = "--aplicar" in sys.argv
FECHA = next((a for a in sys.argv[1:] if not a.startswith("--")), None) \
    or datetime.now(ZONA_COLOMBIA).strftime("%Y-%m-%d")


def _desfase(hora_txt, hora_utc_txt):
    """Minutos que le sobran a `hora_utc` frente a `hora`, o None si no se puede.

    Se devuelve el camino mas corto (entre -720 y +720) para no confundir "una
    hora antes" con "veintitres horas despues" en las carreras de la medianoche.
    """
    try:
        utc = datetime.fromisoformat(str(hora_utc_txt).replace("Z", "+00:00"))
        if utc.tzinfo is None:
            utc = utc.replace(tzinfo=timezone.utc)
        col = utc.astimezone(ZONA_COLOMBIA)
        txt = datetime.strptime(str(hora_txt).strip().upper(), "%I:%M %p")
    except Exception:
        return None
    d = (txt.hour * 60 + txt.minute) - (col.hour * 60 + col.minute)
    return (d + 720) % 1440 - 720


def main():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    filas = con.execute(
        """SELECT c.id, c.numero, c.hora, c.hora_utc, h.codigo, h.nombre
             FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
            WHERE c.fecha = ? AND c.hora <> '' AND c.hora_utc IS NOT NULL
                  AND c.hora_utc <> ''
            ORDER BY h.nombre, c.numero""", (FECHA,)).fetchall()

    print("Fecha: %s   Carreras con las dos horas: %d" % (FECHA, len(filas)))
    print("Modo : %s" % ("APLICAR (escribe en la base)" if APLICAR else "simulacion"))
    print("")

    arreglos, por_pista = [], {}
    for f in filas:
        d = _desfase(f["hora"], f["hora_utc"])
        if not d:                      # None (ilegible) o 0 (ya esta bien)
            continue
        utc = datetime.fromisoformat(str(f["hora_utc"]).replace("Z", "+00:00"))
        if utc.tzinfo is None:
            utc = utc.replace(tzinfo=timezone.utc)
        arreglos.append((f["id"], (utc + timedelta(minutes=d)).isoformat()))
        p = por_pista.setdefault((f["nombre"], f["codigo"]), {"n": 0, "min": d, "ej": ""})
        p["n"] += 1
        if not p["ej"]:
            p["ej"] = "c%s  %s  %s -> %s" % (
                f["numero"], f["hora"], f["hora_utc"],
                (utc + timedelta(minutes=d)).isoformat())

    if not arreglos:
        print("Nada que corregir: las dos horas dicen lo mismo en todas.")
        con.close()
        return 0

    for (nombre, codigo), p in sorted(por_pista.items(), key=lambda x: -x[1]["n"]):
        print("  %-34s (%-4s) %3d carreras  %+d min" % (nombre[:34], codigo, p["n"], p["min"]))
        print("       %s" % p["ej"])
    print("")
    print("TOTAL a corregir: %d carreras en %d pistas." % (len(arreglos), len(por_pista)))

    if not APLICAR:
        print("")
        print("Esto fue una SIMULACION. Revisa que ninguna de esas pistas sea de")
        print("trote por USTA (ahi la diferencia es legitima) y vuelve a correrlo")
        print("con --aplicar.")
        con.close()
        return 0

    con.executemany("UPDATE carreras SET hora_utc=? WHERE id=?",
                    [(hu, cid) for cid, hu in arreglos])
    con.commit()
    con.close()
    print("")
    print("Escrito: %d carreras corregidas." % len(arreglos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
