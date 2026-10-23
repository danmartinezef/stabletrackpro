# -*- coding: utf-8 -*-
"""Quita las carreras guardadas DOS VECES, una bajo cada fecha.

Danny (22 oct 2026): "si tu dejas abierto el programa de un dia para otro, el no
detecta que la fecha cambio con la hora"... "los hipodromos con errores de estar
cerrados que te dije eran dos de USA".

QUE PASABA, Y NO DEPENDE DE DEJARLO ABIERTO
A TVG se le pide la jornada SIN decirle de que dia: la consulta no lleva fecha y
devuelve la que TVG este sirviendo en ese momento. La carga diaria corre pasada
la medianoche de Colombia —00:21—, y a esa hora en Estados Unidos todavia es
AYER. TVG sigue dando la jornada de ayer y se guardaba con la fecha de HOY.

El resultado es una jornada que nace con todas sus carreras ya pasadas: cerradas
de entrada, imposibles de vender y de pagar. Downs at Albuquerque del 22 de
octubre era, carrera por carrera y segundo por segundo, la del 21.

    ABQ 21 oct  c1 7:11 PM  utc 2026-10-22T00:11:26
    ABQ 22 oct  c1 7:11 PM  utc 2026-10-22T00:11:26      <- la misma

COMO SE RECONOCE
Dos carreras de la misma pista, con el mismo numero y el MISMO INSTANTE, no son
dos carreras: son una guardada dos veces. El instante es el hecho.

QUE HACE
Se queda con la PRIMERA (la de la fecha mas antigua, que es la buena: la que
coincide con el dia en que de verdad corrio) y borra las copias. Nunca borra una
copia que tenga tickets o dividendos colgando — si la hubiera, la deja y lo
dice, porque mover plata de sitio es otra conversacion.

La causa ya esta arreglada en el orquestador. Esto es lo que quedo.

    python reparar_jornadas_repetidas.py             # mira, no escribe
    python reparar_jornadas_repetidas.py --aplicar   # borra las copias
"""
import os
import shutil
import sqlite3
import sys
import time

APLICAR = "--aplicar" in sys.argv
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


def copias(con):
    """[(id_a_borrar, codigo, nombre, numero, fecha_copia, fecha_buena)]."""
    filas = con.execute("""
        SELECT c.id, c.fecha, c.numero, c.hora_utc, h.codigo, h.nombre, c.id_hipodromo
          FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
         WHERE c.hora_utc IS NOT NULL AND c.hora_utc <> ''
         ORDER BY c.id_hipodromo, c.numero, c.hora_utc, c.fecha, c.id""").fetchall()
    salida, visto = [], {}
    for r in filas:
        clave = (r["id_hipodromo"], r["numero"], r["hora_utc"])
        if clave in visto:
            salida.append((r["id"], r["codigo"], r["nombre"] or "", r["numero"],
                           r["fecha"], visto[clave]))
        else:
            visto[clave] = r["fecha"]
    return salida


def main():
    print("=" * 76)
    print("  LA MISMA CARRERA, GUARDADA BAJO DOS FECHAS")
    print("  base: %s" % DB)
    print("  modo: %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar"))
    print("=" * 76)
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    cop = copias(con)
    if not cop:
        print("\n  Nada que corregir.")
        con.close()
        return 0

    # NUNCA SE BORRA ALGO CON PLATA ENCIMA.
    con_plata, limpias = [], []
    for fila in cop:
        _id = fila[0]
        n = con.execute("SELECT COUNT(*) FROM tickets WHERE db_carrera_id=?",
                        (_id,)).fetchone()[0]
        n += con.execute("SELECT COUNT(*) FROM pagos_carrera WHERE id_carrera=?",
                         (_id,)).fetchone()[0]
        (con_plata if n else limpias).append(fila)

    print("  copias encontradas : %d" % len(cop))
    print("  se pueden borrar   : %d" % len(limpias))
    if con_plata:
        print("  NO se tocan (tienen tickets o dividendos): %d" % len(con_plata))
        for f in con_plata[:8]:
            print("     %-6s c%-3s %s (la buena es la del %s)"
                  % (f[1], f[3], f[4], f[5]))
    print()
    print("  las pistas mas repetidas:")
    por = {}
    for f in limpias:
        por[(f[1], f[2])] = por.get((f[1], f[2]), 0) + 1
    for (cod, nom), n in sorted(por.items(), key=lambda x: -x[1])[:12]:
        print("     %-6s %-28s %4d copias" % (cod, nom[:28], n))

    if not APLICAR:
        print()
        print("  SOLO MIRANDO. Para borrar las copias: --aplicar")
        con.close()
        return 1

    resp = DB + ".antes_de_jornadas_repetidas_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(DB, resp)
    print()
    print("  copia de seguridad: %s" % os.path.basename(resp))
    ids = [(f[0],) for f in limpias]
    # Lo que cuelga de la carrera se va con ella; nada de esto tiene plata.
    con.executemany("DELETE FROM participantes WHERE id_carrera=?", ids)
    con.executemany("DELETE FROM mercados WHERE id_carrera=?", ids)
    con.executemany("DELETE FROM carreras WHERE id=?", ids)
    con.commit()

    # Y SE VUELVE A MIRAR. Lo que queda tiene que ser, como mucho, lo que no se
    # podia tocar; si queda algo mas, es que el borrado no hizo lo que decia.
    quedan = copias(con)
    _pagos = con.execute("SELECT COUNT(*) FROM pagos_carrera").fetchone()[0]
    _huerf = con.execute(
        """SELECT COUNT(*) FROM pagos_carrera p
            WHERE NOT EXISTS (SELECT 1 FROM carreras c WHERE c.id = p.id_carrera)"""
    ).fetchone()[0]
    _tk = con.execute(
        """SELECT COUNT(*) FROM tickets t WHERE t.db_carrera_id IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM carreras c WHERE c.id = t.db_carrera_id)"""
    ).fetchone()[0]
    con.close()
    print("  copias borradas    : %d" % len(ids))
    print("  copias que quedan  : %d  (0 es lo bueno)" % len(quedan))
    print("  dividendos intactos: %d · huerfanos: %d" % (_pagos, _huerf))
    print("  tickets huerfanos  : %d  (tiene que ser 0)" % _tk)
    bien = (len(quedan) <= len(con_plata) and _huerf == 0 and _tk == 0)
    print("  " + ("LISTO" if bien else "REVISAR"))
    return 0 if bien else 1


if __name__ == "__main__":
    sys.exit(main())
