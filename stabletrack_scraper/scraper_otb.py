"""
Scraper para OffTrackBetting.com (OTB).
API JSON: https://json.offtrackbetting.com/tracks/v2/{ID}/{YYYYMMDD}.json

Provee:
  - get_results_otb(codigo, fecha) → misma estructura que get_results de equibase
  - get_bet_types_otb(codigo, fecha) → {numero_carrera: [tipo1, tipo2, ...]}
"""
import logging
import requests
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

        resultados.append({
            "numero_carrera":   num_carrera,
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
