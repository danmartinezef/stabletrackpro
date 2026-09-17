# -*- coding: utf-8 -*-
"""Volver a enlazar los tickets viejos con su carrera, y COMPROBAR su veredicto.

Danny (16 sep 2026): "arranca por el 3 porque no se de donde salio eso, tampoco
se por que no lo solucionamos antes si hemos hablado de eso 27 veces".

De donde salio
--------------
Un ticket se enlaza con su carrera por `db_carrera_id`, el id ESTABLE que
escribe el orquestador. Sin el, un ticket no se puede volver a emparejar con su
carrera: ni se resuelve, ni se puede comprobar despues.

El 2 de septiembre Danny reporto justo eso —"hay unos tickets que hice de la
carrera 6 de mountaneer, ya la carrera corrio, tiene resultados y los tickets
nunca se resolvieron"— y se arreglo la CAUSA: `_correr_orquestador_bg()` estaba
escrita, probada y no la llamaba nadie.

Por que no se soluciono antes
-----------------------------
Porque se reparo la causa y NO los datos. El commit de ese dia lo dice con sus
numeros: "tickets sin enlace 113, de esos 7 sin resolver", y se enlazaron los 7
—los unicos que en ese momento se veian rotos—. Los otros 106 ya tenian
veredicto puesto, asi que parecian sanos y se dejaron quietos.

Pero un veredicto sin enlace es un veredicto que nadie puede revisar. La
pregunta del 2 de septiembre era "¿se resuelven?"; la de hoy es "¿se puede
demostrar?", y para esos no.

Con el arreglo de las horas si se hizo bien: se corrigio la causa Y se corrieron
las 147 carreras malas con `reparar_hora_utc.py`. Aqui falto esa segunda mitad.
Esto es esa segunda mitad.

Que hace
--------
1. Busca los tickets con veredicto y sin enlace.
2. Les busca su carrera por pista + fecha + numero. Si encajan DOS, no elige:
   lo deja en paz.
3. Para los que ya tienen resultado guardado, vuelve a calcular el veredicto con
   las funciones DEL PROPIO PROGRAMA (`_leer_premio_real`, `_gana_exotica`), no
   con una version mia de las reglas, y avisa si no coincide.
4. Solo con --aplicar escribe: el enlace y la prueba del resultado.

NUNCA cambia el veredicto de un ticket, aunque no coincida. Eso es plata y lo
decides tu.

    python reparar_tickets_huerfanos.py             # mira y cuenta, no toca nada
    python reparar_tickets_huerfanos.py --aplicar   # escribe enlace y prueba
"""
import collections
import json
import os
import re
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

# La base del proyecto, no la copia del worktree (ver auditoria_datos.py).
_padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if os.path.exists(_padre) and os.path.abspath(_padre) != os.path.abspath(core.DB_PATH):
    core.DB_PATH = _padre
DB = core.DB_PATH

_CORTAS = {"at", "de", "del", "the", "of", "la", "el", "los", "las", "y", "and"}


def _palabras(nombre):
    """Las palabras que IDENTIFICAN la pista. Vive en identidad.py.

    Ojo con la variante: esta es la que DECIDE (no quita "downs" ni "park"),
    porque aqui se empareja el hipodromo de un ticket. La que quita las genericas
    sirve solo para sospechar.
    """
    from identidad import palabras_que_deciden
    return palabras_que_deciden(nombre)


def main():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row

    por_pal = collections.defaultdict(list)
    for h in con.execute("SELECT id, nombre FROM hipodromos"):
        k = _palabras(h["nombre"])
        if k:
            por_pal[k].append(h["id"])

    tks = list(con.execute("""SELECT * FROM tickets
                              WHERE resultado IN ('ganador','perdedor')
                                AND (db_carrera_id IS NULL OR db_carrera_id = '')"""))
    print("=" * 76)
    print("  TICKETS CON VEREDICTO Y SIN ENLACE: %d" % len(tks))
    print("  base: %s" % DB)
    print("  modo: %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar (no toca nada)"))
    print("=" * 76)

    enlazados = comprobados = coinciden = 0
    discrepan, sin_carrera, ambiguos = [], 0, 0

    for t in tks:
        m = re.search(r"#?(\d+)", t["carrera_nombre"] or "")
        if not m:
            continue
        num = int(m.group(1))
        fecha = (t["fecha"] or "")[:10]
        ids = []
        for hid in por_pal.get(_palabras(t["hipodromo"]), []):
            ids += [r["id"] for r in con.execute(
                "SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=? AND numero=?",
                (hid, fecha, num))]
        if not ids:
            sin_carrera += 1
            continue
        if len(set(ids)) > 1:
            # Dos carreras distintas encajan: aqui se decide sobre plata, asi que
            # ante la duda no se elige. Ver revisar_picks.py.
            ambiguos += 1
            continue
        dbid = ids[0]
        enlazados += 1

        # ¿Coincide el veredicto con el resultado guardado?
        tk = dict(t)
        tk["db_carrera_id"] = dbid
        try:
            tk["caballos"] = json.loads(t["caballos"] or "[]")
        except Exception:
            tk["caballos"] = []
        try:
            tk["caballos_por_puesto"] = json.loads(t["caballos_por_puesto"] or "{}")
        except Exception:
            tk["caballos_por_puesto"] = {}
        prueba = ""
        if con.execute("SELECT 1 FROM pagos_carrera WHERE id_carrera=?", (dbid,)).fetchone():
            comprobados += 1
            try:
                # OJO: _leer_premio_real devuelve None cuando el ticket NO gano,
                # no 0. Como aqui ya sabemos que la carrera TIENE resultado
                # guardado, None significa "perdio", no "no se pudo calcular".
                # Contarlo como lo segundo dejaba 70 de 73 sin comprobar y hacia
                # parecer que la revision no servia.
                premio = core._leer_premio_real(tk) or 0
            except Exception as e:
                premio = None
                print("   (no se pudo recalcular %s: %s)" % (t["codigo"], e))
            if premio is not None:
                debia = "ganador" if premio > 0 else "perdedor"
                if debia == t["resultado"]:
                    coinciden += 1
                else:
                    discrepan.append((t["codigo"], t["fecha"][:10], t["hipodromo"], num,
                                      t["tipo"], t["monto"], t["resultado"], debia, premio))
            try:
                prueba = core._prueba_de_carrera(dbid, None)
            except Exception:
                prueba = ""

        if APLICAR:
            con.execute("UPDATE tickets SET db_carrera_id=? WHERE id=?", (dbid, t["id"]))
            if prueba:
                con.execute("UPDATE tickets SET prueba_resultado=? "
                            "WHERE id=? AND COALESCE(prueba_resultado,'')=''",
                            (json.dumps({"cuando": "reconstruido 16 sep 2026",
                                         "premio": t["premio"],
                                         "carrera": prueba}, ensure_ascii=False), t["id"]))

    if APLICAR:
        con.commit()

    print()
    print("  se pueden enlazar sin duda          : %d" % enlazados)
    print("  de esos, con resultado comprobable  : %d" % comprobados)
    print("     el veredicto COINCIDE            : %d" % coinciden)
    print("     el veredicto NO coincide         : %d" % len(discrepan))
    print("  dos carreras encajan (no se elige)  : %d" % ambiguos)
    print("  su carrera no esta en la base       : %d" % sin_carrera)
    if discrepan:
        print()
        print("  " + "!" * 72)
        print("  TICKETS CUYO VEREDICTO NO COINCIDE CON EL RESULTADO GUARDADO")
        print("  No se cambia ninguno: eso es plata y lo decides tu.")
        print("  " + "!" * 72)
        for d in discrepan:
            print("   %-13s %s  %-20s c%-3s %-12s $%-9s dice %-9s deberia %-9s (premio %s)"
                  % d)
    con.close()
    return 1 if discrepan else 0


if __name__ == "__main__":
    sys.exit(main())
