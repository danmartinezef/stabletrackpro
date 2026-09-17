# -*- coding: utf-8 -*-
"""¿El dividendo con el que se paga coincide con el de otra fuente?

Danny (16 sep 2026): "los dividendos, pero el prioritario es quien los de ahora
que creo es tvg en vivo y que lo actualiza no se cada cuantos segundos a ver si
cambiaron y luego paga de acuerdo a lo que aparece en los resultados finales".

Es exactamente asi, y NO SE CAMBIA. Quien paga sigue siendo TVG:

    1. el feed EN VIVO de TVG, que se relee cada 12 segundos
    2. si ahi no esta, el resultado oficial guardado en `pagos_carrera`

Esto no toca esa cadena ni la reordena. Solo mira, DESPUES, si el numero con el
que se pago coincide con el que da otra fuente independiente (OTB). Un dividendo
equivocado no se nota: el ticket se paga, el cliente se va contento o se va
robado, y nadie vuelve a mirarlo. Es el unico error de plata que no deja
sintoma.

QUE COMPARA
OTB publica los dividendos de las EXOTICAS —exacta, trifecta, superfecta—, que
son las de premios grandes y donde un error cuesta mas. Win/place/show no los
da, asi que esos quedan sin segunda opinion por ahora.

LAS UNIDADES, QUE ES DONDE SE METE LA PATA
Todo se compara como DIVIDENDO POR $1, que es como lo guarda `pagos_carrera`
(el premio del cajero es monto x dividendo):

    nosotros   pago_exacta ya viene por $1 (el daemon divide por el wagerAmount)
    OTB        amount / (baseAmount/100)   -> base 200 = $2, base 100 = $1

Sin normalizar las dos, media comparacion sale mal y la otra media sale bien por
casualidad.

NO CORRIGE NADA. Un dividendo es plata: si no coinciden, se mira a mano.

    python auditoria_dividendos.py             # hoy
    python auditoria_dividendos.py 2026-09-15  # otro dia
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

import empates as _empates


def _col(fila, nombre, por_defecto=""):
    """Una columna que puede no existir todavia (`empate` es del 17 sep 2026)."""
    try:
        return fila[nombre]
    except Exception:
        return por_defecto


FECHA = next((a for a in sys.argv[1:] if not a.startswith("--")), date.today().isoformat())
TOLERANCIA = 0.02          # 2%: el redondeo de cada casa no es un error

# betType de OTB -> (columna del dividendo, columna de los numeros)
TIPOS = {
    "EX": ("pago_exacta", "exacta_nums"),
    "EXA": ("pago_exacta", "exacta_nums"),
    "TR": ("pago_trifecta", "trifecta_nums"),
    "TRI": ("pago_trifecta", "trifecta_nums"),
    "SU": ("pago_superfecta", "superfecta_nums"),
    "SF": ("pago_superfecta", "superfecta_nums"),
    "SFC": ("pago_superfecta", "superfecta_nums"),
}


def _db():
    padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                         "stabletrack.db")
    return padre if os.path.exists(padre) else os.path.join(RAIZ, "stabletrack.db")


def _num(v):
    if isinstance(v, dict):
        return float(v.get("$numberDouble") or v.get("$numberInt") or 0)
    try:
        return float(v)
    except Exception:
        return 0.0


def main():
    try:
        from scraper_otb import OTB_IDS, _fetch_otb
    except Exception as e:
        print("No se pudo cargar el lector de OTB: %s" % e)
        return 1

    con = sqlite3.connect(_db(), timeout=15)
    con.row_factory = sqlite3.Row
    pistas = [p for p in con.execute(
        """SELECT DISTINCT h.codigo, h.nombre, h.id FROM carreras c
             JOIN hipodromos h ON h.id = c.id_hipodromo
            WHERE c.fecha = ? AND h.codigo <> '' ORDER BY h.codigo""", (FECHA,))
        if p["codigo"] in OTB_IDS]

    print("=" * 78)
    print("  DIVIDENDOS — con lo que se paga, contra OTB")
    print("  fecha: %s   (paga TVG; esto solo comprueba)" % FECHA)
    print("=" * 78)
    print("  pistas que OTB conoce y corrieron: %d" % len(pistas))

    iguales, distintos, sin_par = 0, [], 0
    for p in pistas:
        events = _fetch_otb(OTB_IDS[p["codigo"]], FECHA) or []
        for ev in events:
            try:
                numero = int(_num(ev.get("eventNo")))
            except Exception:
                continue
            divs = (ev.get("results") or {}).get("dividends") or []
            if not divs:
                continue
            fila = con.execute(
                """SELECT pc.* FROM carreras c JOIN pagos_carrera pc ON pc.id_carrera = c.id
                    WHERE c.id_hipodromo=? AND c.fecha=? AND c.numero=?""",
                (p["id"], FECHA, numero)).fetchone()
            if not fila:
                sin_par += 1
                continue
            for d in divs:
                col = TIPOS.get(str(d.get("betType") or "").upper())
                if not col:
                    continue
                col_pago, col_nums = col
                base = _num(d.get("baseAmount")) / 100.0 or 1.0
                otb_div = _num(d.get("amount")) / base
                nuestro = float(fila[col_pago] or 0)
                # LOS EMPATES PAGAN VARIAS COMBINACIONES. Con dos caballos en el
                # mismo puesto la pista publica las dos llegadas con dividendos
                # distintos (Belterra, 16 sep: 62,30 y 37,40). Comparar SIEMPRE
                # contra la columna daba un falso "no coinciden" en la mitad de
                # ellos. Se busca la combinacion que OTB esta pagando entre las
                # que nosotros tenemos. Ver empates.py.
                _sel_otb = str(d.get("finishers") or "").strip()
                for _s, _d in _empates.combinaciones(
                        _col(fila, "empate"), col_pago.replace("pago_", ""),
                        fila[col_nums] or "", nuestro):
                    if _s == _sel_otb:
                        nuestro = _d
                        break
                if not nuestro or not otb_div:
                    continue
                dif = abs(nuestro - otb_div) / max(nuestro, otb_div)
                if dif <= TOLERANCIA:
                    iguales += 1
                else:
                    distintos.append((p["nombre"], numero, d.get("betType"),
                                      nuestro, otb_div,
                                      fila[col_nums] or "", d.get("finishers") or ""))
    con.close()

    print()
    print("  dividendos que coinciden        : %d" % iguales)
    print("  dividendos que NO coinciden     : %d" % len(distintos))
    if sin_par:
        print("  carreras de OTB sin resultado nuestro: %d" % sin_par)

    if distintos:
        print()
        print("  " + "!" * 74)
        print("  NO COINCIDEN — se paga con el nuestro; esto es para mirarlo a mano")
        print("  " + "!" * 74)
        print("     %-22s %-4s %-4s %12s %12s   %s" %
              ("pista", "car", "tipo", "nuestro", "OTB", "combinacion"))
        for n, c, t, a, b, na, nb in distintos[:25]:
            marca = "  <- numeros distintos" if na.replace("-", "") != str(nb).replace("-", "") else ""
            print("     %-22s c%-3s %-4s %12.2f %12.2f   %s / %s%s"
                  % (n[:22], c, t, a, b, na or "?", nb or "?", marca))

    print()
    print("=" * 78)
    if not distintos:
        print("  LAS DOS FUENTES PAGAN LO MISMO.")
    print("=" * 78)
    # DOS MOTIVOS DISTINTOS PARA NO SALIR EN CERO, y no se pueden confundir:
    #
    #   3 = se comparo y NO cuadra   -> es un hallazgo, cuenta como fallo
    #   2 = no se pudo comparar      -> sin red o sin pistas; no cuenta
    #
    # Antes los dos devolvian 1, y como esta comprobacion esta marcada de las que
    # dependen del VPN, `auditar_todo` excusaba un hallazgo REAL como "sin red".
    # Es el mismo error que el perfil mal escrito saliendo en verde: una
    # herramienta que se perdona sola sus propios hallazgos no sirve de nada.
    if distintos:
        return 3
    return 0 if (iguales or sin_par) else 2


if __name__ == "__main__":
    sys.exit(main())
