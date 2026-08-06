import requests
from bs4 import BeautifulSoup
from datetime import datetime, date
import json
import os
import time
import threading


_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_MULTI_FUENTE_PATH = os.path.join(_BASE_DIR, "multi_fuente_off.json")

_RP_SESSION = requests.Session()
_RP_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})

_OC_SESSION = requests.Session()
_OC_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})

_RP_TRACK_MAP = {
    "meadows": "the-meadows",
    "evangeline": "evangeline-downs",
    "fair_grounds": "fair-grounds",
    "oaklawn": "oaklawn-park",
    "santa_anita": "santa-anita",
    "churchill": "churchill-downs",
    "gulfstream": "gulfstream-park",
    "tampa": "tampa-bay-downs",
    "laurel": "laurel-park",
    "pimlico": "pimlico",
    "toledo": "toledo-maumee-downs",
    "walnut": "walnut-grove",
    "casino": "casino-beaumont",
    "delta_downs": "delta-downs",
    "lone_star": "lone-star-park",
    "remington": "remington-park",
    "sunland": "sunland-park",
    "zia": "zia-park",
    "century": "century-mile",
    "colonial": "colonial-downs",
    "presque_island": "presque-isle-downs",
    "tioga": "tioga-downs",
    "rosecroft": "rosecroft-raceway",
    "penn": "penn-national",
    "plainridge": "plainridge-racecourse",
    "flamboro": "flamboro-downs",
    "kentucky": "kentucky-downs",
    "bally": "ballys-douglas",
}


def _rp_track_slug(codigo_track: str) -> str:
    key = codigo_track.lower().replace(" ", "_").replace("-", "_")
    return _RP_TRACK_MAP.get(key, codigo_track.lower().replace(" ", "-"))


def _rp_url(codigo_track: str, fecha) -> str:
    if isinstance(fecha, datetime):
        fecha_str = fecha.strftime("%Y-%m-%d")
    elif hasattr(fecha, "strftime"):
        fecha_str = fecha.strftime("%Y-%m-%d")
    else:
        fecha_str = str(fecha)
    slug = _rp_track_slug(codigo_track)
    return f"https://www.racingpost.com/results/{slug}/{fecha_str}"


def racingpost_closed(codigo_track: str, numero_carrera: int, fecha) -> bool | None:
    url = _rp_url(codigo_track, fecha)
    try:
        resp = _RP_SESSION.get(url, timeout=20)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "html.parser")
    race_num_str = str(numero_carrera)
    blocks = soup.select(".race-card, .race-result, .results-race, table.race-results, div[id^='race']")
    for block in blocks:
        header = block.select_one(".race-header, th.race-number, .race-name, .race-title")
        if header and race_num_str in header.get_text():
            finish = block.select(".finish, .position, .horse-number, td.finish, .result-row")
            if finish:
                return True
            text = block.get_text().lower()
            if any(k in text for k in ["result", "finished", "official", "winner"]):
                return True
            return False

    tables = soup.select("table")
    for table in tables:
        caption = table.select_one("caption") or table.find_previous("h2") or table.find_previous("h3")
        if caption and race_num_str in caption.get_text():
            rows = table.select("tr.finish-row, tr.finished, tr.winner, tr[class*='result']")
            if rows:
                return True

    page_text = soup.get_text()
    if race_num_str in page_text:
        idx = page_text.lower().find(race_num_str)
        context = page_text[max(0, idx-200):idx+200].lower()
        if any(k in context for k in ["finished", "result", "official", "1st", "winner"]):
            return True
        return False
    return None


def _oc_track_slug(codigo_track: str) -> str:
    key = codigo_track.lower().replace(" ", "_").replace("-", "_")
    _OC_TRACK_MAP = {
        "meadows": "the-meadows",
        "evangeline": "evangeline-downs",
        "fair_grounds": "fair-grounds",
        "oaklawn": "oaklawn-park",
        "santa_anita": "santa-anita",
        "churchill": "churchill-downs",
        "gulfstream": "gulfstream-park",
        "tampa": "tampa-bay-downs",
        "laurel": "laurel-park",
        "pimlico": "pimlico",
    }
    return _OC_TRACK_MAP.get(key, codigo_track.lower().replace(" ", "-"))


def _oc_url(codigo_track: str, numero_carrera: int, fecha, hora: str = "") -> str:
    if isinstance(fecha, datetime):
        fecha_str = fecha.strftime("%Y-%m-%d")
    elif hasattr(fecha, "strftime"):
        fecha_str = fecha.strftime("%Y-%m-%d")
    else:
        fecha_str = str(fecha)
    slug = _oc_track_slug(codigo_track)
    if not hora:
        hora = "18:05"
    return f"https://www.oddschecker.com/horse-racing/{slug}/{hora}/winner"


def oddschecker_closed(codigo_track: str, numero_carrera: int, fecha, hora: str = "") -> bool | None:
    url = _oc_url(codigo_track, numero_carrera, fecha, hora)
    try:
        resp = _OC_SESSION.get(url, timeout=20)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "html.parser")
    race_num_str = str(numero_carrera)

    in_play = soup.select(".no-arrow.in-play")
    if in_play:
        return False

    tables = soup.select("table")
    for table in tables:
        caption = table.select_one("caption") or table.find_previous("h2") or table.find_previous("h3")
        if caption and race_num_str in caption.get_text():
            rows = table.select("tr.finish-row, tr.finished, tr.winner, tr[class*='result']")
            if rows:
                return True

    page_text = soup.get_text()
    if race_num_str in page_text:
        idx = page_text.lower().find(race_num_str)
        context = page_text[max(0, idx-200):idx+200].lower()
        if any(k in context for k in ["result", "finished", "official", "1st", "winner"]):
            return True
        return False
    return None


def _load_multi_fuente() -> dict:
    try:
        with open(_MULTI_FUENTE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"ts": 0, "pistas": {}}


def _save_multi_fuente(data: dict):
    data["ts"] = int(time.time())
    with open(_MULTI_FUENTE_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _normalize_track_name(codigo_track: str) -> str:
    mapping = {
        "meadows": "themeadows",
        "evangeline": "evangelinedowns",
        "fair_grounds": "fairgrounds",
        "oaklawn": "oaklawnpark",
        "santa_anita": "santaanita",
        "churchill": "churchilldowns",
        "gulfstream": "gulfstreampark",
        "tampa": "tampabaydowns",
        "laurel": "laurelpark",
        "pimlico": "pimlico",
        "toledo": "toledomaumeedowns",
        "walnut": "walnutgrove",
        "casino": "casinobeaumont",
        "delta_downs": "deltadowns",
        "lone_star": "lonestarpark",
        "remington": "remingtonpark",
        "sunland": "sunlandpark",
        "zia": "ziapark",
        "century": "centurymile",
        "colonial": "colonialdowns",
        "presque_island": "presqueisledowns",
        "tioga": "tiogadowns",
        "rosecroft": "rosecroftraceway",
        "penn": "pennnational",
        "plainridge": "plainridgeracecourse",
        "flamboro": "flamborodowns",
        "kentucky": "kentuckydowns",
        "bally": "ballysdouglas",
    }
    key = codigo_track.lower().replace(" ", "_").replace("-", "_")
    return mapping.get(key, codigo_track.lower().replace(" ", "").replace("-", ""))


def _hilo_multi_fuente(intervalo: int = 5):
    while True:
        try:
            _procesar_multi_fuente()
        except Exception:
            pass
        time.sleep(intervalo)


def _procesar_multi_fuente():
    try:
        from StableTrackPro import HIPODROMOS, estado_carrera, _tvg_hora
    except Exception:
        return

    ahora = datetime.now()
    candidatos = []
    for h in HIPODROMOS:
        for c in h.get("carreras", []):
            cierre = c.get("cierre")
            if not cierre:
                continue
            diff = (cierre - ahora).total_seconds()
            if 0 < diff <= 300:
                candidatos.append(c)

    if not candidatos:
        return

    cambios = {}
    for c in candidatos:
        codigo = c.get("track_codigo", "")
        numero = c.get("numero", 0)
        if not codigo or not numero:
            continue
        norm = _normalize_track_name(codigo)
        cerrada_rp = racingpost_closed(codigo, numero, ahora)
        cerrada_oc = oddschecker_closed(codigo, numero, ahora, c.get("hora", ""))
        if cerrada_rp or cerrada_oc:
            pistas = cambios.setdefault(norm, {})
            pistas[str(numero)] = "Closed"

    if cambios:
        data = _load_multi_fuente()
        for norm, carreras in cambios.items():
            data.setdefault("pistas", {}).setdefault(norm, {}).update(carreras)
        _save_multi_fuente(data)


def iniciar_hilo_multi_fuente() -> threading.Thread:
    t = threading.Thread(target=_hilo_multi_fuente, daemon=True)
    t.start()
    return t
