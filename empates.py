# -*- coding: utf-8 -*-
"""EL EMPATE: dos caballos en el mismo puesto, y la pista paga LAS DOS COSAS.

Danny (16 sep 2026): "arregla lo de Belterra".

QUE ERA LO DE BELTERRA
La auditoria de dividendos decia que en Belterra Park, 16 sep, carrera 2, la
trifecta nuestra pagaba 62,30 y la de OTB 37,40. No era un dividendo mal leido:
esa carrera la ganaron DOS caballos a la vez —el #1 "Blurt" y el #5 "Du Monde",
un empate en la meta— y la pista pago las dos llegadas posibles, cada una con su
propio dividendo:

    1-5-2   ->  62,30        5-1-2  ->  37,40

Las dos son ganadoras. Nosotros guardabamos UNA sola combinacion y UN solo
dividendo, asi que la mitad de los que acertaron habrian salido perdedores.

Y ENCIMA LO EMPEORE YO
El 16 sep escribi `_ordenar_exoticas` creyendo que la exotica venia "al reves" y
que habia que enderezarla contra el orden de llegada. Lo que hacia era cambiarle
la combinacion a la fila DEJANDOLE EL DIVIDENDO DE LA OTRA: la fila quedaba
diciendo "5-1-2 paga 62,30", que es el numero del 1-5-2. Antes al menos se
contradecia sola y se notaba; despues quedaba prolija y mentirosa.

Las 12 filas que "arregle" eran TODAS empates. Ni una era un error de orden.
Comprobado contra OTB: Prairie Meadows 14 ago c6 (empate en el 3er puesto) y
Belterra 21 jun c8 (empate en el 2do), con sus dos dividendos publicados.

LO QUE HACE ESTE ARCHIVO
Guarda lo que la fuente publica, entero, en vez de elegir una parte:

    puestos    {"1": 1, "5": 1, "2": 3}      quien llego donde (el 2do puesto
                                             NO existe: lo ocupan dos primeros)
    caballos   {"1": {"win":3.7,"place":4.3,"show":4.4}, ...}
                                             a quien le pago la pista y cuanto
    exacta     [["1-5", 27.4], ["5-1", 29.8]]
    trifecta   [["1-5-2", 62.3], ["5-1-2", 37.4]]
    superfecta [["1-5-2-4", 131.6], ["5-1-2-4", 145.0]]

Todos los dividendos POR $1, igual que las columnas de `pagos_carrera`.

LA REGLA, QUE ES UNA SOLA
No se deduce quien cobra: se usa a quien PAGO LA PISTA. Un caballo gana un Place
si tiene dividendo de place, no si esta en los dos primeros puestos — en un
empate en la meta los dos primeros ocupan el 1 y el 3, y cualquier cuenta con
numeros de puesto se equivoca.

Se guarda SOLO cuando hay empate. Sin empate no hace falta: las columnas de
siempre ya dicen todo.

    python empates.py        # se prueba a si mismo con carreras de verdad
"""
import json

# Los codigos con que cada fuente nombra lo mismo.
_TVG_WPS = {"WN": "win", "PL": "place", "SH": "show"}
_TVG_EXOTICAS = {"EX": "exacta", "EXA": "exacta",
                 "TR": "trifecta", "TRI": "trifecta",
                 "SU": "superfecta", "SF": "superfecta", "SFC": "superfecta"}
_OTB_EXOTICAS = dict(_TVG_EXOTICAS)

TIPOS = ("exacta", "trifecta", "superfecta")


def _numero(v):
    """OTB manda los numeros envueltos: {"$numberDouble": "1"}."""
    if isinstance(v, dict):
        v = v.get("$numberDouble", v.get("$numberInt", 0))
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _combinacion(sel):
    """La combinacion tal cual, o None si no es una (CarryOver, Refund, vacia)."""
    t = str(sel or "").strip()
    if not t or not any(ch.isdigit() for ch in t):
        return None
    return t


# ── Lo que se guarda ─────────────────────────────────────────────────────────

def texto(d) -> str:
    """El diccionario a JSON para la columna. Sin empate, cadena vacia."""
    return json.dumps(d, separators=(",", ":"), sort_keys=True) if d else ""


def leer(txt) -> dict:
    """La columna a diccionario. Nunca revienta: si no se entiende, no hay empate."""
    if isinstance(txt, dict):
        return txt
    if not txt:
        return {}
    try:
        d = json.loads(txt)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def hay(d) -> bool:
    return bool(leer(d))


# ── Lo que se pregunta al cobrar ─────────────────────────────────────────────

def combinaciones(d, tipo, sel_columna="", div_columna=0.0):
    """TODAS las combinaciones que ganaron ese tipo, cada una con SU dividendo.

    Siempre incluye la de las columnas de siempre, que es la que se usa cuando no
    hay empate (que es casi siempre). Sin repetir.
    """
    salida, vistas = [], set()
    sel = _combinacion(sel_columna)
    if sel:
        salida.append((sel, float(div_columna or 0)))
        vistas.add(sel)
    for s, dv in (leer(d).get(tipo) or []):
        s = _combinacion(s)
        if s and s not in vistas:
            salida.append((s, float(dv or 0)))
            vistas.add(s)
    return salida


def dividendo(d, num, cual):
    """Lo que la pista le pago a ESE caballo en win/place/show, o None si no le
    pago nada. En un empate cada uno cobra lo suyo: en Belterra el #1 pagaba 3,70
    y el #5 2,90, y pagarles a los dos lo del #5 es robarle a uno de los dos."""
    c = (leer(d).get("caballos") or {}).get(str(num))
    if not isinstance(c, dict):
        return None
    v = c.get(cual)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def gana_wps(d, num, tipo):
    """(gana, dividendo) de un Ganador/Place/Show cuando hay empate.

    Devuelve (False, None) si ese caballo no cobra, y (None, None) si aqui no hay
    nada que decir —sin empate— para que el que pregunta siga con lo de siempre.
    """
    cual = {"GANADOR": "win", "WIN": "win", "PLACE": "place", "SHOW": "show"}.get(
        str(tipo or "").upper())
    if not cual or not hay(d):
        return None, None
    v = dividendo(d, num, cual)
    return (True, v) if v is not None else (False, None)


def puesto(d, num):
    p = (leer(d).get("puestos") or {}).get(str(num))
    try:
        return int(p)
    except (TypeError, ValueError):
        return None


# ── Lo que manda cada fuente ─────────────────────────────────────────────────

def de_tvg(runners, payoffs) -> dict:
    """Arma el empate desde el bloque `results` de TVG.

    TVG marca el empate REPITIENDO el puesto y saltandose el siguiente: en
    Belterra los dos primeros son puesto 1 y el tercero es puesto 3, no 2. Y
    manda un `payoff` por cada cosa que pago: dos WN, dos PL, dos EX...
    """
    runners = runners or []
    payoffs = payoffs or []
    puestos = {}
    for r in runners:
        p = _numero(r.get("finishPosition"))
        n = str(r.get("biNumber") or r.get("runnerNumber") or "").strip()
        if n and p:
            puestos[n] = int(p)

    caballos, exoticas = {}, {}
    for pay in payoffs:
        code = str(((pay.get("wagerType") or {}).get("code") or "")).upper()
        base = _numero(pay.get("wagerAmount")) or 1.0
        for s in (pay.get("selections") or []):
            sel = str(s.get("selection") or "").strip()
            div = _numero(s.get("payoutAmount")) / base
            if code in _TVG_WPS:
                if sel.isdigit() and div > 0:
                    caballos.setdefault(sel, {})[_TVG_WPS[code]] = round(div, 4)
            elif code in _TVG_EXOTICAS and _combinacion(sel):
                exoticas.setdefault(_TVG_EXOTICAS[code], []).append((sel, round(div, 4)))

    return _armar(puestos, caballos, exoticas)


def de_otb(finisher, dividends) -> dict:
    """Lo mismo desde OTB, que SI dice `deadHeat` con todas las letras y publica
    las dos llegadas. De win/place/show da el pago por $2 (`winAmount`), asi que
    se divide, igual que en todo el resto del sistema."""
    finisher = finisher or []
    dividends = dividends or []
    puestos, caballos = {}, {}
    for f in finisher:
        n = str(f.get("programNumber") or "").strip()
        p = _numero(f.get("finishPosition"))
        if not n or not p:
            continue
        puestos[n] = int(p)
        for clave, campo in (("win", "winAmount"), ("place", "placeAmount"),
                             ("show", "showAmount")):
            v = _numero(f.get(campo)) / 2.0
            if v > 0:
                caballos.setdefault(n, {})[clave] = round(v, 4)

    exoticas = {}
    for d in dividends:
        tipo = _OTB_EXOTICAS.get(str(d.get("betType") or "").upper())
        sel = _combinacion(d.get("finishers"))
        if not tipo or not sel:
            continue
        base = (_numero(d.get("baseAmount")) / 100.0) or 1.0
        exoticas.setdefault(tipo, []).append((sel, round(_numero(d.get("amount")) / base, 4)))
    return _armar(puestos, caballos, exoticas)


def _armar(puestos, caballos, exoticas) -> dict:
    """El diccionario final, SOLO si de verdad hubo empate.

    Empate es: un puesto ocupado por dos caballos, o un tipo de exotica con dos
    combinaciones ganadoras distintas. Cualquiera de las dos senales alcanza: hay
    fuentes que repiten el puesto y otras que solo publican los dos dividendos.
    """
    repetido = len(set(puestos.values())) != len(puestos)
    dobles = any(len({s for s, _d in v}) > 1 for v in exoticas.values())
    if not (repetido or dobles):
        return {}
    d = {"puestos": {k: v for k, v in sorted(puestos.items())},
         "caballos": caballos}
    for tipo in TIPOS:
        combos, vistas = [], set()
        for sel, div in exoticas.get(tipo, []):
            if sel not in vistas:
                combos.append([sel, div])
                vistas.add(sel)
        if combos:
            d[tipo] = combos
    return d


# ── Se prueba a si mismo, con carreras de verdad ─────────────────────────────

def _pruebas():
    # Belterra Park (TVG: "RD"), 16 sep 2026, carrera 2. Copiado del feed.
    runners = [
        {"biNumber": 1, "runnerName": "Blurt", "finishPosition": 1,
         "winPayoff": 7.4, "placePayoff": 8.6, "showPayoff": 8.8},
        {"biNumber": 5, "runnerName": "Du Monde", "finishPosition": 1,
         "winPayoff": 5.8, "placePayoff": 5.0, "showPayoff": 5.4},
        {"biNumber": 2, "runnerName": "Skipper's Pride", "finishPosition": 3,
         "winPayoff": 0, "placePayoff": 0, "showPayoff": 4.0},
        {"biNumber": 4, "runnerName": "First Shot Fired", "finishPosition": 4},
        {"biNumber": 3, "runnerName": "Prove Worthy", "finishPosition": 5},
    ]
    def _p(code, base, sel, monto):
        return {"wagerType": {"code": code}, "wagerAmount": base,
                "selections": [{"selection": sel, "payoutAmount": monto}]}
    payoffs = [_p("WN", 1.0, "5", 2.9), _p("WN", 1.0, "1", 3.7),
               _p("PL", 1.0, "5", 2.5), _p("PL", 1.0, "1", 4.3),
               _p("SH", 1.0, "2", 2.0), _p("SH", 1.0, "5", 2.7), _p("SH", 1.0, "1", 4.4),
               _p("EX", 1.0, "1-5", 27.4), _p("EX", 1.0, "5-1", 29.8),
               _p("TR", 0.5, "5-1-2", 18.7), _p("TR", 0.5, "1-5-2", 31.15),
               _p("SU", 0.1, "1-5-2-4", 13.16), _p("SU", 0.1, "5-1-2-4", 14.5),
               _p("DB", 1.0, "2-5", 15.2)]
    e = de_tvg(runners, payoffs)
    fallos = []

    def ok(cond, que):
        if not cond:
            fallos.append(que)
        print(("  OK    " if cond else "  FALLA ") + que)

    ok(hay(e), "Belterra c2: se reconoce el empate")
    ok(puesto(e, 1) == 1 and puesto(e, 5) == 1, "los dos ganadores estan en el puesto 1")
    ok(puesto(e, 2) == 3, "al tercero TVG le da el puesto 3, no el 2")
    ok(dividendo(e, 1, "win") == 3.7 and dividendo(e, 5, "win") == 2.9,
       "cada ganador con SU dividendo de win")
    ok(dividendo(e, 1, "place") == 4.3 and dividendo(e, 5, "place") == 2.5,
       "cada ganador con SU dividendo de place")
    ok(dividendo(e, 2, "show") == 2.0 and dividendo(e, 2, "win") is None,
       "el tercero cobra show y nada mas")
    ok(dividendo(e, 4, "show") is None, "el cuarto no cobra nada")

    ex = dict(combinaciones(e, "exacta", "1-5", 27.4))
    ok(ex == {"1-5": 27.4, "5-1": 29.8}, "la exacta paga las DOS llegadas, cada una lo suyo")
    tri = dict(combinaciones(e, "trifecta", "1-5-2", 62.3))
    ok(tri.get("5-1-2") == 37.4, "la trifecta 5-1-2 paga 37,40 (lo de Belterra)")
    ok(tri.get("1-5-2") == 62.3, "la trifecta 1-5-2 paga 62,30")
    sup = dict(combinaciones(e, "superfecta", "5-1-2-4", 145.0))
    ok(sup.get("1-5-2-4") == 131.6, "la superfecta del otro orden, por $1")

    ok(gana_wps(e, 1, "GANADOR") == (True, 3.7), "un Ganador al #1 cobra 3,70")
    ok(gana_wps(e, 5, "GANADOR") == (True, 2.9), "un Ganador al #5 cobra 2,90")
    ok(gana_wps(e, 2, "GANADOR") == (False, None), "un Ganador al #2 no cobra")
    ok(gana_wps(e, 2, "SHOW") == (True, 2.0), "un Show al #2 cobra")
    ok(gana_wps(e, 2, "PLACE") == (False, None),
       "un Place al #2 NO cobra: en un empate en la meta el place es de los dos primeros")

    # Prairie Meadows, 14 ago 2026, carrera 6 — empate en el TERCER puesto (OTB).
    fin = [{"programNumber": "6", "finishPosition": 1, "winAmount": "8.40",
            "placeAmount": "4.20", "showAmount": "3.00", "deadHeat": False},
           {"programNumber": "1", "finishPosition": 2, "placeAmount": "5.00",
            "showAmount": "3.40", "deadHeat": False},
           {"programNumber": "3", "finishPosition": 3, "showAmount": "2.80", "deadHeat": True},
           {"programNumber": "5", "finishPosition": 3, "showAmount": "3.20", "deadHeat": True}]
    divs = [{"betType": "EX", "finishers": "6-1", "baseAmount": 200, "amount": 8.4},
            {"betType": "TR", "finishers": "6-1-3", "baseAmount": 100, "amount": 9.0},
            {"betType": "TR", "finishers": "6-1-5", "baseAmount": 100, "amount": 8.3},
            {"betType": "SU", "finishers": "6-1-3-5", "baseAmount": 100, "amount": 22.9},
            {"betType": "SU", "finishers": "6-1-5-3", "baseAmount": 100, "amount": 18.4}]
    p = de_otb(fin, divs)
    ok(hay(p), "Prairie Meadows c6: se reconoce el empate en el tercero")
    ok(puesto(p, 3) == 3 and puesto(p, 5) == 3, "los dos terceros comparten el puesto")
    ok(gana_wps(p, 3, "SHOW") == (True, 1.4) and gana_wps(p, 5, "SHOW") == (True, 1.6),
       "cada tercero cobra SU show (OTB los da por $2)")
    ok(gana_wps(p, 5, "PLACE") == (False, None), "el tercero no cobra place")
    ok(dict(combinaciones(p, "trifecta", "6-1-5", 8.3)) == {"6-1-5": 8.3, "6-1-3": 9.0},
       "las dos trifectas del empate")

    # Una carrera NORMAL no deja nada guardado: sin empate no hay nada que decir.
    normal_r = [{"biNumber": 3, "finishPosition": 1}, {"biNumber": 7, "finishPosition": 2},
                {"biNumber": 2, "finishPosition": 3}]
    normal_p = [_p("EX", 1.0, "3-7", 12.0), _p("WN", 1.0, "3", 4.0)]
    ok(de_tvg(normal_r, normal_p) == {}, "una carrera sin empate no guarda nada")
    ok(combinaciones({}, "exacta", "3-7", 12.0) == [("3-7", 12.0)],
       "sin empate se usa la combinacion de siempre")
    ok(gana_wps({}, 3, "GANADOR") == (None, None),
       "sin empate no opina: contesta que aqui no hay nada que decidir")
    ok(combinaciones(None, "exacta", "Refund", 0) == [],
       "una devolucion no es una combinacion")
    ok(leer("{no es json") == {} and leer(None) == {},
       "una columna rota no rompe el cobro")

    # El ida y vuelta por la columna.
    ok(leer(texto(e)) == e, "lo guardado se vuelve a leer igual")
    ok(texto({}) == "", "sin empate, la columna queda vacia")
    return fallos


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print("=" * 70)
    print("  EMPATES: dos caballos en el mismo puesto")
    print("=" * 70)
    _f = _pruebas()
    print("=" * 70)
    print("  FALLARON %d" % len(_f) if _f else "  TODO BIEN.")
    print("=" * 70)
    sys.exit(1 if _f else 0)
