# -*- coding: utf-8 -*-
"""Endereza el orden de llegada que quedo en otra numeracion que la carta.

Danny (16 sep 2026): "esas 47 que no cuadran sabes de que son y puedes arreglar
lo que sea que haya causado eso?".

LA CAUSA, y no tiene nada que ver con OTB
TVG devuelve el orden de llegada con `biNumber`, y cuando hay caballos retirados
ese numero NO coincide con el de la carta que ve el cajero. Caso comprobado —Del
Mar, 6 sep, carrera 3, con el #8 retirado:

    orden guardado    9-3-2-12
    superfecta        10-3-2-13
    nuestra carta     #10 = "Ah Jeez"

Tres testigos decian 10 —la carta, la combinacion de la superfecta y OTB— y solo
el orden de llegada decia 9. Con ESE numero se decide quien cobra un Ganador:
quien jugo al 10, que de verdad gano, salia PERDEDOR.

OTB solo sirvio de testigo. La contradiccion ya estaba DENTRO de nuestra base:
dos campos de la misma fila diciendo cosas distintas.

LA CAUSA YA ESTA ARREGLADA en `_guardar_pago_carrera`, que ahora alinea los
numeros con la carta antes de guardar. Esto es la otra mitad: las filas que ya
quedaron mal. Son 16 de 12.416, ninguna con tickets encima.

COMO CORRIGE, sin adivinar
  1. Busca al ganador POR NOMBRE en la carta de esa carrera.
  2. Si su numero no es el guardado, reconstruye las cuatro posiciones desde la
     combinacion exotica mas larga que empiece por ese numero.
  3. Si no hay exotica, corrige solo el ganador.
Si el nombre no esta en la carta, no toca nada.

    python reparar_numeros_resultado.py             # mira, no escribe
    python reparar_numeros_resultado.py --aplicar   # corrige
"""
import os
import shutil
import sqlite3
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(RAIZ, "STScrap", "stabletrack_scraper"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

APLICAR = "--aplicar" in sys.argv


def _db():
    padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                         "stabletrack.db")
    return padre if os.path.exists(padre) else os.path.join(RAIZ, "stabletrack.db")


def main():
    from micro_pulso import _alinear_con_la_carta, _nombre_plano

    db = _db()
    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    filas = list(con.execute(
        """SELECT pc.*, ca.fecha, ca.numero, h.nombre pista
             FROM pagos_carrera pc JOIN carreras ca ON ca.id = pc.id_carrera
             JOIN hipodromos h ON h.id = ca.id_hipodromo
            WHERE pc.ganador_num <> '' AND pc.ganador_nombre <> ''"""))

    print("=" * 78)
    print("  ORDEN DE LLEGADA EN OTRA NUMERACION QUE LA CARTA")
    print("  base: %s" % db)
    print("  modo: %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar"))
    print("=" * 78)
    print("  carreras con resultado guardado: %d" % len(filas))

    cambios = []
    for f in filas:
        res = {k: f[k] for k in f.keys()}
        nuevo = _alinear_con_la_carta(con, f["id_carrera"], res)
        # YA NO SE TOCAN LAS EXOTICAS. Aqui iba `_ordenar_exoticas`, que
        # "enderezaba" la combinacion contra el orden de llegada. Estaba mal: las
        # 12 filas que corrigio eran EMPATES —dos caballos en el mismo puesto y
        # la pista pagando las dos llegadas—, y al cambiar la combinacion le
        # dejaba el dividendo de la otra. Ver empates.py y reparar_empates.py.
        difs = [k for k in ("ganador_num", "segundo_num", "tercero_num", "cuarto_num")
                if str(nuevo.get(k, "")) != str(res.get(k, ""))]
        if difs:
            cambios.append((f, nuevo, difs))

    print("  con los numeros en otra numeracion: %d" % len(cambios))
    if not cambios:
        print("\n  Nada que corregir.")
        con.close()
        return 0

    ids = [c[0]["id_carrera"] for c in cambios]
    q = "SELECT COUNT(*) FROM tickets WHERE db_carrera_id IN (%s)" % ",".join("?" * len(ids))
    n_tk = con.execute(q, ids).fetchone()[0]
    print("  tickets colgando de esas carreras : %d" % n_tk)
    print()
    print("  %-11s %-22s %-4s %-16s %-16s %s"
          % ("fecha", "pista", "car", "antes", "despues", "ganador"))
    for f, nuevo, _d in cambios[:25]:
        campos = ("ganador_num", "segundo_num", "tercero_num", "cuarto_num")
        if any(str(nuevo.get(k, "")) != str(f[k] or "") for k in
               ("exacta_nums", "trifecta_nums", "superfecta_nums")):
            campos = ("exacta_nums", "trifecta_nums", "superfecta_nums")
        antes = " ".join(str(f[k] or "-") for k in campos)
        desp = " ".join(str(nuevo.get(k) or "-") for k in campos)
        print("  %-11s %-22s c%-3s %-16s %-16s %s"
              % (f["fecha"], (f["pista"] or "")[:22], f["numero"], antes, desp,
                 (f["ganador_nombre"] or "")[:20]))

    if not APLICAR:
        print()
        print("  SOLO MIRANDO. Para corregirlo: --aplicar")
        con.close()
        return 1

    copia = db + ".antes_de_numeros_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(db, copia)
    print()
    print("  copia de seguridad: %s" % os.path.basename(copia))
    for f, nuevo, _d in cambios:
        con.execute("""UPDATE pagos_carrera SET ganador_num=?, segundo_num=?,
                       tercero_num=?, cuarto_num=?, exacta_nums=?, trifecta_nums=?,
                       superfecta_nums=? WHERE id_carrera=?""",
                    (nuevo.get("ganador_num", ""), nuevo.get("segundo_num", ""),
                     nuevo.get("tercero_num", ""), nuevo.get("cuarto_num", ""),
                     nuevo.get("exacta_nums", ""), nuevo.get("trifecta_nums", ""),
                     nuevo.get("superfecta_nums", ""), f["id_carrera"]))
    con.commit()

    # Repaso: ¿queda alguna?
    quedan = 0
    for f in con.execute(
            """SELECT pc.* FROM pagos_carrera pc
                WHERE pc.ganador_num <> '' AND pc.ganador_nombre <> ''"""):
        res = {k: f[k] for k in f.keys()}
        if _alinear_con_la_carta(con, f["id_carrera"], res).get("ganador_num") != res["ganador_num"]:
            quedan += 1
    con.close()
    print("  corregidas: %d" % len(cambios))
    print("  quedan mal: %d  (debe ser 0)" % quedan)
    print("  " + ("LISTO" if not quedan else "REVISAR"))
    return 0 if not quedan else 1


if __name__ == "__main__":
    sys.exit(main())
