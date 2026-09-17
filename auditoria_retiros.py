# -*- coding: utf-8 -*-
"""¿TVG se salto o se invento algun caballo retirado? Segunda opinion desde OTB.

Danny (16 sep 2026): "los caballos retirados de parte de TVG nada mas... comienza
con lo de Equibase como respaldo tambien de los retiros y los resultados de las
carreras, informacion de los caballos, etc, todo lo que se pueda sacar de ahi".

POR QUE ESTO IMPORTA MAS DE LO QUE PARECE
Un caballo retirado es plata: el ticket que lo jugaba se reembolsa, o —si era
una combinada— pasa al favorito. Si el retiro no se ve, se paga como perdedor
algo que habia que devolver. Si se inventa, se devuelve algo que no tocaba.

Y hasta hoy los retiros salian de UNA sola fuente. Ni Stake ni TwinSpires leen
la lista de participantes: sus daemons solo miran el estado de la carrera. Con
TVG caido —y TVG necesita VPN— un retiro no lo ve nadie.

QUE HACE
Para cada pista que corrio hoy y que OTB conoce, compara:

    lo que dice la base (participantes.retirado, que lo escribio TVG)
    contra
    lo que dice OTB (results.scratches)

Y reporta las dos formas de estar mal, que no son iguales:

  · EN OTB Y NO EN LA BASE  -> TVG no lo vio. Puede haber tickets sin devolver.
  · EN LA BASE Y NO EN OTB  -> TVG lo marco y OTB no. Puede ser un reembolso de
    mas, o que OTB no lo liste; se mira, no se corrige solo.

NO TOCA NADA. Mira y cuenta. Corregir un retiro es mover plata.

    python auditoria_retiros.py             # hoy
    python auditoria_retiros.py 2026-09-15  # otro dia
"""
import os
import sqlite3
import sys
from datetime import date

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "STScrap", "stabletrack_scraper"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

FECHA = next((a for a in sys.argv[1:] if not a.startswith("--")), date.today().isoformat())


def _db():
    padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                         "stabletrack.db")
    return padre if os.path.exists(padre) else os.path.join(RAIZ, "stabletrack.db")


def _norm(s):
    """El nombre del caballo, para comparar.

    Cada fuente le pega el pais de una forma: OTB con corchetes —'Zoffarelli
    [IRE]'— y la base con parentesis —'Verbal Geyser (FR)'—. Se quitan los dos,
    o la misma yegua aparece como dos caballos distintos y se acusa a TVG de un
    retiro que si vio.
    """
    t = str(s or "").lower().strip()
    for abre in ("[", "("):
        if abre in t:
            t = t.split(abre)[0]
    for ch in ".,'`-":
        t = t.replace(ch, "")
    return " ".join(t.split())


def main():
    try:
        from scraper_otb import OTB_IDS, get_scratches_otb
    except Exception as e:
        print("No se pudo cargar el lector de OTB: %s" % e)
        return 1

    con = sqlite3.connect(_db(), timeout=15)
    con.row_factory = sqlite3.Row
    pistas = list(con.execute(
        """SELECT DISTINCT h.codigo, h.nombre, h.id FROM carreras c
             JOIN hipodromos h ON h.id = c.id_hipodromo
            WHERE c.fecha = ? AND h.codigo <> '' ORDER BY h.codigo""", (FECHA,)))

    print("=" * 78)
    print("  CABALLOS RETIRADOS — la base (TVG) contra OTB")
    print("  fecha: %s" % FECHA)
    print("=" * 78)

    mias = [p for p in pistas if p["codigo"] in OTB_IDS]
    print("  pistas que corrieron : %d" % len(pistas))
    print("  de esas, OTB conoce  : %d" % len(mias))
    if not mias:
        print("\n  OTB no conoce ninguna de las de hoy. Nada que comparar.")
        con.close()
        return 0

    faltan, sobran, iguales, sin_datos = [], [], 0, []
    for p in mias:
        otb = get_scratches_otb(p["codigo"], FECHA)
        if not otb:
            sin_datos.append(p["codigo"])
            continue
        for num, nombres in sorted(otb.items()):
            fila = con.execute(
                "SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=? AND numero=?",
                (p["id"], FECHA, num)).fetchone()
            if not fila:
                continue
            en_db = {_norm(r["nombre_caballo"]): bool(r["retirado"]) for r in con.execute(
                "SELECT nombre_caballo, retirado FROM participantes WHERE id_carrera=?",
                (fila["id"],))}
            if not en_db:
                continue
            for nom in nombres:
                k = _norm(nom)
                if k not in en_db:
                    continue          # OTB lo nombra distinto: no se acusa a nadie
                if en_db[k]:
                    iguales += 1
                else:
                    faltan.append((p["nombre"], num, nom))
            marcados = {k for k, v in en_db.items() if v}
            de_otb = {_norm(n) for n in nombres}
            for k in marcados - de_otb:
                sobran.append((p["nombre"], num, k))

    con.close()
    print()
    print("  retiros en que las dos coinciden : %d" % iguales)
    print("  OTB lo marca y la base NO        : %d" % len(faltan))
    print("  la base lo marca y OTB NO        : %d" % len(sobran))
    if sin_datos:
        print("  pistas sin datos en OTB          : %d (%s)"
              % (len(sin_datos), ", ".join(sin_datos[:8])))

    if faltan:
        print()
        print("  " + "!" * 74)
        print("  RETIROS QUE LA BASE NO TIENE — puede haber tickets sin devolver")
        print("  " + "!" * 74)
        for n, c, cab in faltan[:25]:
            print("     %-26s c%-3s %s" % (n[:26], c, cab))
    if sobran:
        print()
        print("  Marcados en la base y no en OTB (mirar, no corregir solo):")
        for n, c, cab in sobran[:15]:
            print("     %-26s c%-3s %s" % (n[:26], c, cab))

    print()
    print("=" * 78)
    if not faltan and not sobran:
        print("  LAS DOS FUENTES DICEN LO MISMO.")
    print("=" * 78)
    return 1 if faltan else 0


if __name__ == "__main__":
    sys.exit(main())
