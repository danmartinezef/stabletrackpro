# -*- coding: utf-8 -*-
"""Compara el veredicto de CADA ticket con el resultado oficial, y lo corrige.

Danny (16 sep 2026): "ESTE PROGRAMA NO ESTA FUNCIONANDO TODAVIA, TODO SON
PRUEBAS... CORRE EL REPARADOR Y ASEGURATE COMO SEA DE QUE ESTAS COSAS NO VUELVAN
A PASAR".

El agujero
----------
`_resolver_tickets` solo mira los tickets en "pendiente" o "reembolso". En
cuanto uno queda en ganador o perdedor, NADIE VUELVE A MIRARLO NUNCA. Si se
decidio mal —y se decidia mal: `_carrera_viva` caia al id volatil y juzgaba el
ticket contra otra carrera— ahi se quedaba para siempre, en silencio.

Seis tickets ganadores estaban marcados perdedor por eso. $2.859.420.

La causa ya esta arreglada (ver `_carrera_viva`, 16 sep 2026). Esto es la otra
mitad: alguien que VUELVA A MIRAR lo ya decidido y lo contraste con el resultado
oficial de pagos_carrera.

Como decide
-----------
Con `_leer_premio_real`, la funcion del propio programa, sobre la carrera
ENLAZADA del ticket (`db_carrera_id`). Nunca por el id volatil. Si el ticket no
tiene enlace o su carrera no tiene resultado oficial, no se toca: no hay con que
comparar, y sin prueba no se cambia nada.

Que NO toca
-----------
  · tickets anulados
  · tickets ya cobrados (ahi ya salio o entro plata; eso se arregla a mano)
  · tickets en "vencido" que debian ganar: vencido SOLO se pone sobre un ganador
    (`_chequear_tickets_vencidos` filtra por resultado='ganador'), asi que ya se
    detectaron bien y lo que paso es que nadie los cobro a tiempo.
  · picks: los resuelve `_resultado_pick` con sus patas, y se revisan con
    `revisar_picks.py`.

    python corregir_veredictos.py             # mira y cuenta, no toca nada
    python corregir_veredictos.py --aplicar   # corrige
"""
import json
import os
import sqlite3
import sys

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


def revisar(con):
    """Devuelve la lista de (ticket, veredicto_correcto, premio) que no cuadran."""
    mal = []
    q = """SELECT * FROM tickets
           WHERE COALESCE(anulado,0) = 0
             AND db_carrera_id IS NOT NULL AND db_carrera_id <> ''
             AND resultado IN ('ganador','perdedor')"""
    for t in con.execute(q):
        if not con.execute("SELECT 1 FROM pagos_carrera WHERE id_carrera=?",
                           (t["db_carrera_id"],)).fetchone():
            continue                       # sin resultado oficial no hay con que comparar
        tk = dict(t)
        for c, vacio in (("caballos", "[]"), ("caballos_por_puesto", "{}"), ("pick_legs", "[]")):
            try:
                tk[c] = json.loads(t[c] or vacio)
            except Exception:
                tk[c] = json.loads(vacio)
        if tk.get("pick_legs") or (tk.get("tipo") or "") in getattr(core, "TIPOS_PICK", ()):
            continue                       # los picks van por revisar_picks.py
        try:
            premio = core._leer_premio_real(tk)
        except Exception as e:
            print("   (no se pudo calcular %s: %s)" % (t["codigo"], e))
            continue
        # None = la base no tiene el pago de ESA apuesta (el place o el show de
        # un caballo que no gano, una exotica que llego tarde). Contarlo como 0
        # pasaba a PERDEDOR tickets que ganaron (19 nov 2026: siete, todos =
        # TVG). Sin prueba no se cambia nada.
        if premio is None:
            continue
        debia = "ganador" if premio > 0 else "perdedor"
        if debia != (t["resultado"] or ""):
            mal.append((t, debia, premio))
    return mal


def main():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    mal = revisar(con)

    print("=" * 78)
    print("  VEREDICTOS QUE NO CUADRAN CON EL RESULTADO OFICIAL: %d" % len(mal))
    print("  base: %s" % DB)
    print("  modo: %s" % ("APLICAR (corrige)" if APLICAR else "solo mirar"))
    print("=" * 78)
    if not mal:
        print("  Todos los veredictos cuadran.")
        con.close()
        return 0

    tocados = saltados = 0
    for t, debia, premio in mal:
        marca = ""
        if t["cobrado"]:
            marca = "  <- YA COBRADO, no se toca"
            saltados += 1
        print("   %-13s %s %-22s %-11s $%-9s  %-9s -> %-9s premio %s%s"
              % (t["codigo"], (t["fecha"] or "")[:10], (t["hipodromo"] or "")[:22],
                 t["tipo"], t["monto"], t["resultado"], debia, premio, marca))
        if not APLICAR or t["cobrado"]:
            continue
        prueba = core._prueba_de_carrera(t["db_carrera_id"], None)
        con.execute("UPDATE tickets SET resultado=?, premio=? WHERE id=?",
                    (debia, premio if debia == "ganador" else 0, t["id"]))
        if prueba:
            con.execute("UPDATE tickets SET prueba_resultado=? WHERE id=?",
                        (json.dumps({"cuando": "corregido 16 sep 2026",
                                     "antes": t["resultado"], "premio": premio,
                                     "carrera": prueba}, ensure_ascii=False), t["id"]))
        tocados += 1
    if APLICAR:
        con.commit()
        print()
        print("  corregidos: %d   |   saltados por estar cobrados: %d" % (tocados, saltados))
        print()
        print("  OJO: los que pasan a ganador y tienen mas de `horas_cobro` de")
        print("  antiguedad pasaran solos a 'no reclamado' en el proximo tick.")
        print("  Es correcto: ganaron, pero el plazo de cobro ya vencio.")
    con.close()
    return 0 if APLICAR else 1


if __name__ == "__main__":
    sys.exit(main())
