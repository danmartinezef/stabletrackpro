# -*- coding: utf-8 -*-
"""Deshace el cruce que dejo `_ordenar_exoticas` y guarda los empates de verdad.

Danny (16 sep 2026): "arregla lo de Belterra".

QUE PASO
El 16 sep escribi `_ordenar_exoticas` creyendo que algunas exoticas venian "al
reves" y las enderece contra el orden de llegada. Eran EMPATES: dos caballos en
el mismo puesto y la pista pagando las dos llegadas, cada una con su dividendo.

Al cambiar la combinacion y dejarle el dividendo de la otra, cada fila quedo
diciendo una mentira prolija:

    Belterra 16 sep c2   guardado: 5-1-2 paga 62,30
                         verdad:   5-1-2 paga 37,40  ·  1-5-2 paga 62,30

Son 12 filas, todas empates (comprobado contra OTB). NINGUNA tiene tickets
encima, asi que no se le pago de menos a nadie: lo que se arregla es el dato,
antes de que alguien apueste sobre el.

QUE HACE
  1. Devuelve la combinacion original, que es la que le corresponde a ese
     dividendo. Sale de la copia de seguridad que dejo el reparador aquel dia.
  2. Le pide a OTB el empate de esa carrera y lo guarda en la columna `empate`,
     para que la OTRA llegada tambien pague (ver empates.py).

    python reparar_empates.py             # mira, no escribe
    python reparar_empates.py --aplicar   # corrige
"""
import glob
import os
import shutil
import sqlite3
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "STScrap", "stabletrack_scraper"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import empates as _empates

APLICAR = "--aplicar" in sys.argv
COLS = ("exacta_nums", "trifecta_nums", "superfecta_nums")

# ── Lo que ya no se puede volver a preguntar ────────────────────────────────
#
# OTB solo publica los dias recientes: la carrera de Belterra que destapo todo
# esto (16 sep) ya no esta ahi, y TVG tampoco la da (sale del feed al terminar el
# dia). Estos numeros los lei del feed EN VIVO de TVG el 17 sep 2026 a las 11:00,
# con la carrera todavia dentro, y son los mismos que estan de ejemplo en las
# pruebas de empates.py. Se dejan escritos porque no hay forma de volver a
# pedirlos; cualquier empate de aqui en adelante se guarda solo.
_P = lambda code, base, sel, monto: {
    "wagerType": {"code": code}, "wagerAmount": base,
    "selections": [{"selection": sel, "payoutAmount": monto}]}
DEL_FEED_DE_TVG = {
    ("BTP", "2026-09-16", 2): (
        [{"biNumber": 1, "finishPosition": 1}, {"biNumber": 5, "finishPosition": 1},
         {"biNumber": 2, "finishPosition": 3}, {"biNumber": 4, "finishPosition": 4},
         {"biNumber": 3, "finishPosition": 5}],
        [_P("WN", 1.0, "5", 2.9), _P("WN", 1.0, "1", 3.7),
         _P("PL", 1.0, "5", 2.5), _P("PL", 1.0, "1", 4.3),
         _P("SH", 1.0, "2", 2.0), _P("SH", 1.0, "5", 2.7), _P("SH", 1.0, "1", 4.4),
         _P("EX", 1.0, "1-5", 27.4), _P("EX", 1.0, "5-1", 29.8),
         _P("TR", 0.5, "5-1-2", 18.7), _P("TR", 0.5, "1-5-2", 31.15),
         _P("SU", 0.1, "1-5-2-4", 13.16), _P("SU", 0.1, "5-1-2-4", 14.5)]),
}


def _proyecto():
    return os.path.dirname(os.path.dirname(os.path.dirname(RAIZ)))


def _db():
    padre = os.path.join(_proyecto(), "stabletrack.db")
    return padre if os.path.exists(padre) else os.path.join(RAIZ, "stabletrack.db")


def _copia_antes_del_cruce():
    """La copia que dejo `reparar_numeros_resultado.py` ANTES de cruzar nada.

    Se toma la MAS VIEJA de las que dejo ese reparador: la primera es la unica
    que tiene las combinaciones como las mando la fuente.
    """
    cands = sorted(glob.glob(os.path.join(_proyecto(), "stabletrack.db.antes_de_numeros_*")))
    return cands[0] if cands else None


def main():
    db = _db()
    antes = _copia_antes_del_cruce()
    print("=" * 78)
    print("  EL CRUCE DE LOS EMPATES")
    print("  base:  %s" % db)
    print("  copia: %s" % (os.path.basename(antes) if antes else "NO HAY — no se puede comparar"))
    print("  modo:  %s" % ("APLICAR (escribe)" if APLICAR else "solo mirar"))
    print("=" * 78)
    if not antes:
        print("  Sin la copia previa no se sabe cual era la combinacion original.")
        return 2

    con = sqlite3.connect(db, timeout=30)
    con.row_factory = sqlite3.Row
    vie = sqlite3.connect(antes, timeout=30)
    vie.row_factory = sqlite3.Row
    original = {r["id_carrera"]: dict(r) for r in vie.execute("SELECT * FROM pagos_carrera")}
    vie.close()

    cambios = []
    for r in con.execute("SELECT * FROM pagos_carrera"):
        o = original.get(r["id_carrera"])
        if not o:
            continue
        difs = {c: (o[c], r[c]) for c in COLS if str(o[c] or "") != str(r[c] or "")}
        if difs:
            info = con.execute(
                """SELECT h.nombre pista, h.codigo, c.fecha, c.numero
                     FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
                    WHERE c.id = ?""", (r["id_carrera"],)).fetchone()
            cambios.append((r["id_carrera"], info, difs))

    print("  filas con la combinacion cambiada: %d" % len(cambios))

    # Y LAS QUE YA SE SABE QUE FUERON EMPATE. Aunque su combinacion este bien, si
    # les falta la columna hay que ponersela: es lo que hace que la OTRA llegada
    # tambien cobre. Entran a la lista sin nada que descruzar (difs vacio).
    _ya = {c[0] for c in cambios}
    for (_cod, _fec, _num_car) in DEL_FEED_DE_TVG:
        fila = con.execute(
            """SELECT c.id, h.nombre pista, h.codigo, c.fecha, c.numero
                 FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
                WHERE h.codigo = ? AND c.fecha = ? AND c.numero = ?""",
            (_cod, _fec, _num_car)).fetchone()
        if not fila or fila["id"] in _ya:
            continue
        try:
            _tiene = con.execute("SELECT empate FROM pagos_carrera WHERE id_carrera=?",
                                 (fila["id"],)).fetchone()
        except sqlite3.OperationalError:
            _tiene = None
        if _tiene is None or (_tiene[0] or ""):
            continue
        cambios.append((fila["id"], fila, {}))
        print("  %s %-22s c%-3s  (la combinacion ya esta bien; le falta el empate)"
              % (fila["fecha"], (fila["pista"] or "")[:22], fila["numero"]))
    if not cambios:
        print("\n  Nada que deshacer.")
        con.close()
        return 0

    ids = [c[0] for c in cambios]
    n_tk = con.execute("SELECT COUNT(*) FROM tickets WHERE db_carrera_id IN (%s)"
                       % ",".join("?" * len(ids)), ids).fetchone()[0]
    print("  tickets colgando de esas carreras: %d" % n_tk)
    print()
    for _id, info, difs in cambios:
        print("  %s %-22s c%-3s" % (info["fecha"], (info["pista"] or "")[:22], info["numero"]))
        for c, (bien, mal) in difs.items():
            print("      %-16s ahora dice %-12s y le toca %s" % (c, mal, bien))

    # ── Lo que dice OTB de esas carreras ────────────────────────────────────
    print()
    print("  Preguntandole a OTB por el empate de cada una...")
    try:
        from scraper_otb import OTB_IDS, _fetch_otb
    except Exception as e:
        OTB_IDS, _fetch_otb = {}, None
        print("  (no se pudo cargar el lector de OTB: %s)" % e)

    def _num(v):
        if isinstance(v, dict):
            v = v.get("$numberDouble", v.get("$numberInt", 0))
        try:
            return float(v)
        except Exception:
            return 0.0

    empates_hallados = {}
    for _id, info, _difs in cambios:
        _guardado = DEL_FEED_DE_TVG.get((info["codigo"], info["fecha"], int(info["numero"])))
        if _guardado:
            e = _empates.de_tvg(*_guardado)
            if e:
                empates_hallados[_id] = e
                print("     %-22s c%-3s EMPATE del feed de TVG (anotado a mano): puestos %s"
                      % ((info["pista"] or "")[:22], info["numero"], e.get("puestos")))
                continue
        if not _fetch_otb or info["codigo"] not in OTB_IDS:
            print("     %-22s c%-3s OTB no cubre esa pista" % ((info["pista"] or "")[:22], info["numero"]))
            continue
        try:
            evs = _fetch_otb(OTB_IDS[info["codigo"]], info["fecha"]) or []
        except Exception as e:
            print("     %-22s c%-3s no se pudo consultar (%s)" % ((info["pista"] or "")[:22],
                                                                  info["numero"], str(e)[:40]))
            continue
        for ev in evs:
            if str(int(_num(ev.get("eventNo")))) != str(info["numero"]):
                continue
            res = ev.get("results") or {}
            e = _empates.de_otb(res.get("finisher"), res.get("dividends"))
            if e:
                empates_hallados[_id] = e
                print("     %-22s c%-3s EMPATE confirmado: puestos %s"
                      % ((info["pista"] or "")[:22], info["numero"], e.get("puestos")))
            else:
                print("     %-22s c%-3s OTB no ve empate ahi" % ((info["pista"] or "")[:22],
                                                                 info["numero"]))
    print()
    print("  empates confirmados por OTB: %d de %d" % (len(empates_hallados), len(cambios)))

    if not APLICAR:
        print()
        print("  SOLO MIRANDO. Para corregirlo: --aplicar")
        con.close()
        return 1

    resp = db + ".antes_de_empates_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy(db, resp)
    print()
    print("  copia de seguridad: %s" % os.path.basename(resp))
    try:
        con.execute("ALTER TABLE pagos_carrera ADD COLUMN empate TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    for _id, _info, difs in cambios:
        for c, (bien, _mal) in difs.items():
            con.execute("UPDATE pagos_carrera SET %s=? WHERE id_carrera=?" % c, (bien, _id))
        e = empates_hallados.get(_id)
        if e:
            con.execute("UPDATE pagos_carrera SET empate=? WHERE id_carrera=?",
                        (_empates.texto(e), _id))
    con.commit()

    quedan = 0
    for r in con.execute("SELECT * FROM pagos_carrera WHERE id_carrera IN (%s)"
                         % ",".join("?" * len(ids)), ids):
        o = original[r["id_carrera"]]
        if any(str(o[c] or "") != str(r[c] or "") for c in COLS):
            quedan += 1
    con.close()
    print("  combinaciones devueltas : %d" % len(cambios))
    print("  empates guardados       : %d" % len(empates_hallados))
    print("  quedan cruzadas         : %d  (debe ser 0)" % quedan)
    print("  " + ("LISTO" if not quedan else "REVISAR"))
    return 0 if not quedan else 1


if __name__ == "__main__":
    sys.exit(main())
