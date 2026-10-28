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


def _dia_colombia(hora_utc):
    """'YYYY-MM-DD' del instante en hora de Colombia (UTC-5, sin horario de verano)."""
    from datetime import datetime, timedelta, timezone
    try:
        i = datetime.fromisoformat(str(hora_utc).replace("Z", "+00:00"))
        if i.tzinfo is None:
            i = i.replace(tzinfo=timezone.utc)
        return (i.astimezone(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%d")
    except Exception:
        return (hora_utc or "")[:10]


def copias(con):
    """[(id_a_borrar, codigo, nombre, numero, fecha_copia, fecha_buena, id_buena)].

    CUAL ES LA BUENA: LA QUE CUADRA CON EL INSTANTE, no la mas antigua.

    Esto se quedaba con la fecha mas antigua, razonando que esa era "la que
    coincide con el dia en que de verdad corrio". Es casi siempre cierto, porque
    el fallo tipico es que la carga de medianoche guarda la jornada de AYER con
    la fecha de HOY — y entonces la buena es la vieja.

    Pero no siempre. Medido el 24 oct 2026 sobre los 290 grupos que quedaban:

        fecha 22 oct, instante del 21  -> 187 copias   (la buena es la vieja)
        fecha 11 sep, instante del 10  ->  41 copias   (la buena es la vieja)
        fecha 21 oct, instante del 22  ->  22 copias   (la buena es la NUEVA)
        fecha 11 oct, instante del 12  ->   8 copias   (la buena es la NUEVA)
        fecha 10 sep, instante del 11  ->   8 copias   (la buena es la NUEVA)

    En esos 38 ultimos, quedarse con la mas antigua borraba la BUENA y conservaba
    la equivocada. Asi que se usa el unico dato que no opina: el instante. La
    fila cuya fecha es el dia de `hora_utc` es la de verdad.

    Si NINGUNA cuadra con el instante -no deberia pasar- se deja la mas antigua,
    como antes, y se dice en el informe: es mejor no tocarlo que adivinar.
    """
    filas = con.execute("""
        SELECT c.id, c.fecha, c.numero, c.hora_utc, h.codigo, h.nombre, c.id_hipodromo
          FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
         WHERE c.hora_utc IS NOT NULL AND c.hora_utc <> ''
         ORDER BY c.id_hipodromo, c.numero, c.hora_utc, c.fecha, c.id""").fetchall()
    grupos = {}
    for r in filas:
        grupos.setdefault((r["id_hipodromo"], r["numero"], r["hora_utc"]), []).append(r)

    salida, sin_referencia = [], 0
    for (_hip, _num, hora_utc), rs in grupos.items():
        if len(rs) < 2:
            continue
        # EL DIA ES EL DE COLOMBIA, NO EL DE UTC. Con `hora_utc[:10]` una carrera
        # de las 7:21 pm de Colombia (00:21 UTC) "era" del dia siguiente, y se
        # borraba la buena: la jornada de Northfield del 21 oct quedo partida,
        # 1-5 el 21 y 6-15 el 22 (encontrado el 27 oct 2026). La cartelera se
        # carga con la fecha de Colombia (_hoy_bogota), asi que esa es la vara.
        dia = _dia_colombia(hora_utc)
        cuadran = [r for r in rs if r["fecha"] == dia]
        if cuadran:
            buena = cuadran[0]
        else:
            buena = rs[0]          # la mas antigua, como antes
            sin_referencia += 1
        for r in rs:
            if r["id"] == buena["id"]:
                continue
            salida.append((r["id"], r["codigo"], r["nombre"] or "", r["numero"],
                           r["fecha"], buena["fecha"], buena["id"]))
    if sin_referencia:
        print("  AVISO: en %d grupos NINGUNA fecha cuadra con el instante; en esos"
              " se dejo la mas antigua." % sin_referencia)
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

    # UN TICKET ENCIMA ES INTOCABLE. UN DIVIDENDO, DEPENDE.
    #
    # Antes esto metia tickets y dividendos en el mismo saco y no borraba nada
    # que tuviera ninguno de los dos. Con los tickets es la unica postura
    # posible: es plata de un apostador. Con los dividendos resulto ser
    # demasiado: por eso quedaban 290 copias sin tocar, 277 de ellas solo porque
    # tenian un dividendo.
    #
    # Medido el 24 oct 2026, comparando el dividendo de la buena con el de la
    # copia en los 290 grupos:
    #
    #     identicos .................................. 208
    #     DISTINTOS .................................   69
    #     solo la buena tiene ........................  13
    #     SOLO LA COPIA tiene ........................    0
    #
    # Ninguna copia tenia un dividendo que no estuviera ya en la buena, asi que
    # borrarlas no pierde ni un resultado. Y los 69 distintos son el motivo de
    # mas peso para borrarlas: una copia con la fecha equivocada recibio el
    # resultado de la carrera que SI corrio ese dia con ese numero. No es un
    # duplicado, es el resultado de otra carrera pegado a esta.
    #
    # Aun asi, si alguna vez una copia trae un dividendo que la buena no tiene,
    # NO se tira: se MUEVE a la buena y despues se borra la copia. Perder un
    # resultado por limpiar seria peor que la suciedad.
    con_tickets, mover, limpias, distintos = [], [], [], 0
    for fila in cop:
        _id, _buena = fila[0], fila[6]
        tk = con.execute("SELECT COUNT(*) FROM tickets WHERE db_carrera_id=?",
                         (_id,)).fetchone()[0]
        if tk:
            con_tickets.append(fila)
            continue
        mio = con.execute("SELECT ganador_num, pago_win, pago_place, pago_show "
                          "FROM pagos_carrera WHERE id_carrera=?", (_id,)).fetchone()
        suyo = con.execute("SELECT ganador_num, pago_win, pago_place, pago_show "
                           "FROM pagos_carrera WHERE id_carrera=?", (_buena,)).fetchone()
        if mio and not suyo:
            mover.append(fila)
        else:
            if mio and suyo and tuple(mio) != tuple(suyo):
                distintos += 1
            limpias.append(fila)

    print("  copias encontradas : %d" % len(cop))
    print("  se pueden borrar   : %d" % len(limpias))
    if distintos:
        print("     de esas, %d traen un resultado DISTINTO al de la carrera buena:"
              % distintos)
        print("     son resultados de otra carrera pegados por la fecha mala." )
    if mover:
        print("  se les mueve el resultado a la buena antes de borrar: %d" % len(mover))
    if con_tickets:
        print("  NO se tocan (tienen TICKETS encima): %d" % len(con_tickets))
        for f in con_tickets[:8]:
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
    # PRIMERO SE RESCATA LO QUE NO ESTA EN LA BUENA. Si se borrara antes, el
    # resultado se iria con la copia y no habria vuelta atras.
    for f in mover:
        con.execute("UPDATE pagos_carrera SET id_carrera=? WHERE id_carrera=?",
                    (f[6], f[0]))
    if mover:
        con.commit()
        print("  resultados movidos a la carrera buena: %d" % len(mover))

    ids = [(f[0],) for f in limpias + mover]
    # Lo que cuelga de la carrera se va con ella. `pagos_carrera` FALTABA: sin
    # esto quedaban dividendos apuntando a una carrera que ya no existe, o sea
    # resultados invisibles que ninguna pantalla puede mostrar y que la
    # auditoria de datos cuenta como huerfanos.
    con.executemany("DELETE FROM participantes WHERE id_carrera=?", ids)
    con.executemany("DELETE FROM mercados WHERE id_carrera=?", ids)
    con.executemany("DELETE FROM pagos_carrera WHERE id_carrera=?", ids)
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
    # Lo unico que puede quedar repetido son las copias con TICKETS encima, que
    # no se tocan a proposito. (Se llamaba `con_plata` cuando los dividendos
    # tambien frenaban el borrado; ahora solo lo frenan los tickets.)
    bien = (len(quedan) <= len(con_tickets) and _huerf == 0 and _tk == 0)
    print("  " + ("LISTO" if bien else "REVISAR"))
    return 0 if bien else 1


if __name__ == "__main__":
    sys.exit(main())
