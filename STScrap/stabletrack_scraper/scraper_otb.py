"""
Scraper para OffTrackBetting.com (OTB).
API JSON: https://json.offtrackbetting.com/tracks/v2/{ID}/{YYYYMMDD}.json

Provee:
  - get_results_otb(codigo, fecha) → misma estructura que get_results de equibase
  - get_bet_types_otb(codigo, fecha) → {numero_carrera: [tipo1, tipo2, ...]}
"""
import logging
import os
import sys

import requests

# EL EMPATE, DE UN SOLO SITIO (ver empates.py, en la raiz del proyecto).
_APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    if _APP_DIR not in sys.path:
        sys.path.insert(0, _APP_DIR)
    import empates as _empates
except Exception:
    _empates = None
from datetime import date as _date

log = logging.getLogger("scraper_otb")

# Mapeo código scraper → ID numérico OTB
OTB_IDS: dict[str, int] = {
    "AQU":  1,
    "ARP":  2,
    "BEL": 10,
    "CBY": 15,
    "CT":  16,    # Charles Town
    "DMR": 19,
    "DEL": 20,
    "EVD": 24,    # Ellis Park
    "FG":  27,    # Fair Grounds
    "FL":  30,    # Finger Lakes
    "FON": 293,   # Fonner Park
    "FE":  31,    # Fort Erie
    "GG":  34,    # Golden Gate Fields
    "GP":  36,
    "GPW": 13,    # Gulfstream Park West
    "HAW": 38,    # Hawthorne
    "HOO": 42,    # Hoosier Park
    "IND": 996,   # Horseshoe Indianapolis
    "KEE": 47,
    "KD":  48,    # Kentucky Downs
    "LRL": 49,
    "LS":  52,    # Lone Star Park
    "LAD": 53,    # Louisiana Downs
    "MED": 136,   # Meadowlands TB
    "MTH": 55,
    "MNR": 57,    # Mountaineer Park
    "PEN": 62,    # Penn National
    "PRX": 63,    # Parx Racing
    "PIM": 64,
    "PRM": 137,   # Prairie Meadows TB
    "RET": 74,    # Retama Park
    "RP":  73,    # Remington Park
    "RUI": 156,   # Ruidoso Downs
    "SA":  80,
    "SAC": 167,   # Sacramento
    "SH":  79,    # Sam Houston
    "SAR": 82,
    "STP": 91,    # Sunland Park
    "TAM": 92,    # Tampa Bay Downs
    "TDN": 97,    # Thistledown
    "TIM": 98,    # Timonium
    "TUP": 100,   # Turf Paradise
    "TRI": 101,   # Turfway Park
    "WO":  123,   # Woodbine TB
    "ZIA": 109,
    "BTP": 207,   # Belterra Park
    "LAA": 210,   # Los Alamitos TB
    "NFL": 58,    # Northfield Park (harness, Ohio)
}

# Mapeo betType OTB → nombre interno
_BET_MAP: dict[str, str] = {
    "EX":  "Exacta",
    "TR":  "Trifecta",
    "SU":  "Superfecta",
    "DB":  "Daily Double",
    "P3":  "Pick 3",
    "P4":  "Pick 4",
    "P5":  "Pick 5",
    "P6":  "Pick 6",
    "WN":  "Ganador",
    "PL":  "Place",
    "SH":  "Show",
    "QU":  "Quinella",
}

_SESSION = None

def _get_session() -> requests.Session:
    global _SESSION
    if _SESSION is None:
        _SESSION = requests.Session()
        _SESSION.headers.update({"User-Agent": "Mozilla/5.0"})
    return _SESSION


def _fetch_otb(otb_id: int, fecha: str) -> list[dict] | None:
    """
    Descarga el JSON de OTB para un track e fecha.
    fecha: 'YYYY-MM-DD'
    Devuelve la lista de events o None si falla.
    """
    fecha_fmt = fecha.replace("-", "")    # YYYYMMDD
    url = f"https://json.offtrackbetting.com/tracks/v2/{otb_id}/{fecha_fmt}.json"
    try:
        r = _get_session().get(url, timeout=15)
        if r.status_code != 200:
            return None
        data = r.json()
        events = data.get("events") or []
        return events if events else None
    except Exception as exc:
        log.debug("[OTB] %s %s — %s", otb_id, fecha, exc)
        return None


def _num(v) -> float:
    """Convierte valor MongoDB Extended JSON o string a float."""
    if isinstance(v, dict):
        return float(v.get("$numberDouble") or v.get("$numberInt") or 0)
    try:
        return float(v)
    except Exception:
        return 0.0


def get_scratches_otb(codigo: str, fecha: str) -> dict[int, list[str]]:
    """Los caballos RETIRADOS de cada carrera, segun OTB. {numero: [nombres]}

    Danny (16 sep 2026): "comienza con lo de Equibase como respaldo tambien de
    los retiros y los resultados de las carreras, informacion de los caballos".

    POR QUE HACE FALTA. Hasta hoy los retiros salian UNICAMENTE de TVG: ni Stake
    ni TwinSpires leen la lista de participantes —sus daemons solo miran el
    estado de la carrera— asi que con TVG caido un retiro no lo ve nadie. Y un
    retiro que no se ve es un ticket que no se reembolsa.

    OJO: vienen como NOMBRE, no como numero. Dentro de UNA carrera el nombre es
    unico, asi que emparejar ahi es seguro; entre carreras distintas no se
    empareja nada. Es lo contrario de lo que paso con los nombres de pista, y la
    diferencia es justo esa: el ambito.

    OJO TAMBIEN CON EL MOMENTO. OTB publica los retiros dentro de `results`, o
    sea que la lista completa y segura llega CON el resultado. Para el reembolso
    en vivo sigue mandando TVG; esto sirve para (a) comprobar que TVG no se
    invento ni se salto ninguno, y (b) tener el dato cuando TVG este caido.
    """
    otb_id = OTB_IDS.get(codigo)
    if not otb_id:
        return {}
    events = _fetch_otb(otb_id, fecha)
    if not events:
        return {}
    salida: dict[int, list[str]] = {}
    for ev in events:
        try:
            num = int(_num(ev.get("eventNo")))
        except Exception:
            continue
        res = ev.get("results") or {}
        nombres = [str(x).strip() for x in (res.get("scratches") or []) if str(x).strip()]
        if nombres:
            salida[num] = nombres
    return salida


def get_caballos_otb(codigo: str, fecha: str) -> dict[int, list[dict]]:
    """Lo que OTB sabe de los caballos de cada carrera. {numero: [ {...}, ... ]}

    Antes de que la carrera corra, OTB llena `runners`; despues, la informacion
    vive en `results.finisher` (con puesto, jinete y numero de programa) y en
    `alsoRan` (los que corrieron sin entrar en el marcador). Se juntan las dos,
    para que la funcion sirva igual a las 2 de la tarde que a las 11 de la noche.

    Cada caballo sale con lo que haya: numero, nombre, jinete, puesto y si se
    retiro. No se inventa nada: lo que OTB no diga, no aparece.
    """
    otb_id = OTB_IDS.get(codigo)
    if not otb_id:
        return {}
    events = _fetch_otb(otb_id, fecha)
    if not events:
        return {}
    salida: dict[int, list[dict]] = {}
    for ev in events:
        try:
            num = int(_num(ev.get("eventNo")))
        except Exception:
            continue
        caballos, vistos = [], set()

        def _mete(nombre, numero=None, jinete=None, puesto=None, retirado=False):
            nom = str(nombre or "").strip()
            if not nom or nom.lower() in vistos:
                return
            vistos.add(nom.lower())
            c = {"nombre": nom, "retirado": bool(retirado)}
            if numero:
                c["numero"] = str(numero).strip()
            if jinete:
                c["jinete"] = str(jinete).strip()
            if puesto:
                c["puesto"] = puesto
            caballos.append(c)

        for rn in (ev.get("runners") or []):
            _mete(rn.get("runnerName") or rn.get("name"),
                  rn.get("programNumber") or rn.get("number"),
                  rn.get("jockey"), None,
                  rn.get("scratched") or rn.get("scratch"))
        res = ev.get("results") or {}
        for fi in (res.get("finisher") or []):
            try:
                puesto = int(_num(fi.get("finishPosition")))
            except Exception:
                puesto = None
            _mete(fi.get("runnerName"), fi.get("programNumber"),
                  fi.get("jockey"), puesto, False)
        for nom in (res.get("alsoRan") or []):
            _mete(nom)
        for nom in (res.get("scratches") or []):
            _mete(nom, retirado=True)
        if caballos:
            salida[num] = caballos
    return salida


def get_results_otb(codigo: str, fecha: str) -> list[dict]:
    """
    Resultados de carreras desde OTB.
    Retorna lista con mismo formato que get_results de equibase.
    """
    otb_id = OTB_IDS.get(codigo)
    if not otb_id:
        return []

    events = _fetch_otb(otb_id, fecha)
    if not events:
        return []

    resultados = []
    for ev in events:
        num_carrera = int(_num(ev.get("eventNo") or 0))
        if not num_carrera:
            continue

        results = ev.get("results") or {}
        finishers = results.get("finisher") or []
        dividends = results.get("dividends") or []

        if not finishers:
            continue

        finishers_sorted = sorted(finishers, key=lambda x: int(_num(x.get("finishPosition") or 99)))

        def _fin(pos):
            return next((f for f in finishers_sorted if int(_num(f.get("finishPosition") or 99)) == pos), None)

        g1 = _fin(1); g2 = _fin(2); g3 = _fin(3); g4 = _fin(4)
        if not g1:
            continue

        def _pago(f, campo):
            if not f:
                return 0.0
            v = f.get(campo) or "0"
            try:
                return float(str(v).replace("$", "")) / 2
            except Exception:
                return 0.0

        def _div(code):
            for d in dividends:
                if d.get("betType", "").upper() == code.upper():
                    amt  = _num(d.get("amount") or 0)
                    base = _num(d.get("baseAmount") or 200)
                    # amount = pago total en USD por una apuesta de (base/100) dólares
                    # Normalizar a retorno por $1 apostado
                    per_dolar = amt / (base / 100)
                    nums = d.get("finishers") or ""
                    return nums, round(per_dolar, 2)
            return "", 0.0

        ex_nums, ex_pago       = _div("EX")
        tri_nums, tri_pago     = _div("TR")
        sup_nums, sup_pago     = _div("SU")

        # Todos los tipos detectados en dividendos de esta carrera
        bet_types_detectados = []
        seen_bt = set()
        for d in dividends:
            nombre = _BET_MAP.get(d.get("betType", "").upper())
            if nombre and nombre not in seen_bt:
                bet_types_detectados.append(nombre)
                seen_bt.add(nombre)

        # ¿EMPATE? OTB lo dice con todas las letras (`deadHeat`) y publica las
        # DOS llegadas con su dividendo cada una. Arriba solo entra una; el resto
        # va en `empate`, que es lo que evita que la mitad de los que acertaron
        # salga perdedora. Ver empates.py.
        empate = _empates.de_otb(finishers, dividends) if _empates else {}

        resultados.append({
            "numero_carrera":   num_carrera,
            "empate":           empate,
            "ganador_num":      g1.get("programNumber") or "",
            "ganador_nombre":   g1.get("runnerName") or "",
            "segundo_num":      g2.get("programNumber") if g2 else "",
            "tercero_num":      g3.get("programNumber") if g3 else "",
            "cuarto_num":       g4.get("programNumber") if g4 else "",
            "pago_win":         _pago(g1, "winAmount"),
            "pago_place":       _pago(g1, "placeAmount"),
            "pago_show":        _pago(g1, "showAmount"),
            "exacta_nums":      ex_nums,
            "pago_exacta":      ex_pago,
            "trifecta_nums":    tri_nums,
            "pago_trifecta":    tri_pago,
            "superfecta_nums":  sup_nums,
            "pago_superfecta":  sup_pago,
            "bet_types":        bet_types_detectados,   # para actualizar mercados
        })

    log.debug("[OTB] %s %s — %d carreras", codigo, fecha, len(resultados))
    return resultados


def get_bet_types_otb(codigo: str, fecha: str) -> dict[int, list[str]]:
    """
    Devuelve {numero_carrera: [lista de tipos disponibles]} según los dividends de OTB.
    Solo incluye carreras con resultados (dividends presentes).
    """
    otb_id = OTB_IDS.get(codigo)
    if not otb_id:
        return {}

    events = _fetch_otb(otb_id, fecha)
    if not events:
        return {}

    por_carrera: dict[int, list[str]] = {}
    for ev in events:
        num = int(_num(ev.get("eventNo") or 0))
        if not num:
            continue
        dividends = (ev.get("results") or {}).get("dividends") or []
        tipos = []
        seen = set()
        for d in dividends:
            code = d.get("betType", "").upper()
            nombre = _BET_MAP.get(code)
            if nombre and nombre not in seen:
                tipos.append(nombre)
                seen.add(nombre)
        if tipos:
            por_carrera[num] = tipos

    return por_carrera


def get_all_bet_types_for_track(codigo: str, fecha: str) -> list[str]:
    """
    Retorna la unión de todos los tipos de apuesta disponibles en el track ese día.
    Útil para saber qué tabs mostrar en el cajero para ese hipódromo.
    """
    por_carrera = get_bet_types_otb(codigo, fecha)
    seen = set()
    result = []
    for tipos in por_carrera.values():
        for t in tipos:
            if t not in seen:
                result.append(t)
                seen.add(t)
    return result
