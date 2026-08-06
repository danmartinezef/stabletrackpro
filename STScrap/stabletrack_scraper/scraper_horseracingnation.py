import requests
from bs4 import BeautifulSoup
from datetime import datetime, date


_HRN_BASE = "https://www.horseracingnation.com"
_HRN_SESSION = requests.Session()
_HRN_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
})


def _normalize_track_name(codigo_track: str) -> str:
    """Convierte códigos de pista comunes a formato URL de HRN."""
    mapping = {
        "meadows": "the-meadows",
        "mea": "the-meadows",
        "evangeline": "evangeline-downs",
        "evd": "evangeline-downs",
        "fair_grounds": "fair-grounds",
        "fg": "fair-grounds",
        "oaklawn": "oaklawn-park",
        "oak": "oaklawn-park",
        "santa_anita": "santa-anita",
        "sa": "santa-anita",
        "churchill": "churchill-downs",
        "cd": "churchill-downs",
        "gulfstream": "gulfstream-park",
        "gp": "gulfstream-park",
        "tampa": "tampa-bay-downs",
        "tb": "tampa-bay-downs",
        "laurel": "laurel-park",
        "lp": "laurel-park",
        "pimlico": "pimlico",
        "pm": "pimlico",
        "toledo": "toledo-maumee-downs",
        "tm": "toledo-maumee-downs",
        "walnut": "walnut-grove",
        "wg": "walnut-grove",
        "casino": "casino-beaumont",
        "cb": "casino-beaumont",
        "delta_downs": "delta-downs",
        "dd": "delta-downs",
        "lone_star": "lone-star-park",
        "ls": "lone-star-park",
        "remington": "remington-park",
        "rp": "remington-park",
        "sunland": "sunland-park",
        "sp": "sunland-park",
        "zia": "zia-park",
        "zp": "zia-park",
        "century": "century-mile",
        "cm": "century-mile",
        "colonial": "colonial-downs",
        "cn": "colonial-downs",
        "presque_island": "presque-isle-downs",
        "pi": "presque-isle-downs",
        "tioga": "tioga-downs",
        "td": "tioga-downs",
        "rosecroft": "rosecroft-raceway",
        "rc": "rosecroft-raceway",
        "penn": "penn-national",
        "pn": "penn-national",
        "york": "york-raceway",
        "yr": "york-raceway",
        "plainridge": "plainridge-racecourse",
        "pr": "plainridge-racecourse",
        "flamboro": "flamboro-downs",
        "fd": "flamboro-downs",
        "kentucky": "kentucky-downs",
        "kd": "kentucky-downs",
        "bally": "ballys-douglas",
        "bd": "ballys-douglas",
        "fan": "fair-association-nevada",
        "fann": "fair-association-nevada",
        "nevada": "fair-association-nevada",
    }
    key = codigo_track.lower().replace(" ", "_").replace("-", "_")
    return mapping.get(key, codigo_track.lower().replace(" ", "-"))


def get_race_status(codigo_track: str, numero_carrera: int, fecha) -> bool | None:
    """
    Consulta Horse Racing Nation para determinar si la carrera ya tiene resultado.
    
    Args:
        codigo_track: Código de la pista (ej: "MEADOWS")
        numero_carrera: Número de la carrera
        fecha: datetime.date, datetime, o string YYYY-MM-DD
    
    Returns:
        True  = carrera cerrada/tiene resultado
        False = carrera abierta/sin resultado
        None  = no se pudo determinar (error de red, pista no encontrada, etc.)
    """
    if isinstance(fecha, datetime):
        fecha_str = fecha.strftime("%Y-%m-%d")
    elif hasattr(fecha, "strftime"):
        fecha_str = fecha.strftime("%Y-%m-%d")
    else:
        fecha_str = str(fecha)

    track_slug = _normalize_track_name(codigo_track)
    url = f"{_HRN_BASE}/results/{fecha_str}/{track_slug}"
    
    try:
        resp = _HRN_SESSION.get(url, timeout=20)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "html.parser")
    
    race_num_str = str(numero_carrera)
    
    # Estrategia 1: Buscar por encabezado de carrera que contenga el número
    # HRN típicamente tiene estructura como:
    # <div class="race-card"> o <table class="race-results">
    
    # Buscar todos los bloques de carrera
    race_blocks = soup.select(".race-card, .race-result, .results-race, table.race-results, div[id^='race']")
    
    for block in race_blocks:
        header = block.select_one(".race-header, th.race-number, .race-name, .race-title")
        if header and race_num_str in header.get_text():
            # Verificar si hay resultados (jinetes con posición)
            finish_indicators = block.select(".finish, .position, .horse-number, td.finish, .result-row")
            if finish_indicators:
                return True
            # Si no hay indicadores de posición pero hay texto "Results" o "Finished"
            text = block.get_text()
            if "result" in text.lower() or "finished" in text.lower() or "official" in text.lower():
                return True
            return False
    
    # Estrategia 2: Buscar tablas de resultados directamente
    tables = soup.select("table")
    for table in tables:
        caption = table.select_one("caption") or table.find_previous("h2") or table.find_previous("h3")
        if caption and race_num_str in caption.get_text():
            rows = table.select("tr.finish-row, tr.finished, tr.winner, tr[class*='result']")
            if rows:
                return True
            rows = table.select("tr")
            for row in rows:
                cells = row.select("td")
                if len(cells) >= 2:
                    pos_text = cells[0].get_text(strip=True)
                    if pos_text in ["1", "1st", "1ST"]:
                        return True
    
    # Estrategia 3: Buscar en la página por texto de número de carrera y "result"
    page_text = soup.get_text()
    if race_num_str in page_text:
        # Si aparece el número de carrera en la página, buscar indicadores de que ya corrió
        indicators = [
            "finished", "result", "official", "winner", "placed", "resultados",
            "1st", "2nd", "3rd", "place", "show"
        ]
        lower_text = page_text.lower()
        for ind in indicators:
            if ind in lower_text:
                # Pero necesitamos confirmar que es ESTA carrera específica
                # Buscar cerca del número de carrera
                idx = lower_text.find(race_num_str)
                if idx != -1:
                    context = lower_text[max(0, idx-200):idx+200]
                    if any(i in context for i in indicators):
                        return True
        # Si el número de carrera aparece pero no hay indicadores de resultado
        # asumimos que está abierta
        return False
    
    # Estrategia 4: Si no encontramos nada, asumir None
    return None
