"""
Scraper de Oddschecker para detectar cierre de carreras.
URL: https://www.oddschecker.com/horse-racing/[track_name]/[HH:MM]/winner
"""

import requests
from bs4 import BeautifulSoup
from datetime import datetime, date


_BASE = "https://www.oddschecker.com"
_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})

# Mapa de códigos de pista a slugs de URL de Oddschecker.
TRACK_TO_ODDSCHECKER = {
    "MEADOWS": "the-meadows",
    "EVD": "evangeline-downs",
    "FG": "fair-grounds",
    "OAK": "oaklawn-park",
    "SA": "santa-anita",
    "CD": "churchill-downs",
    "GP": "gulfstream-park",
    "TB": "tampa-bay-downs",
    "LP": "laurel-park",
    "PM": "pimlico",
    "TM": "toledo-maumee-downs",
    "WG": "walnut-grove",
    "CB": "casino-beaumont",
    "DD": "delta-downs",
    "LS": "lone-star-park",
    "RP": "remington-park",
    "SP": "sunland-park",
    "ZP": "zia-park",
    "CM": "century-mile",
    "CN": "colonial-downs",
    "PI": "presque-isle-downs",
    "TD": "tioga-downs",
    "RC": "rosecroft-raceway",
    "PN": "penn-national",
    "PR": "plainridge-racecourse",
    "FD": "flamboro-downs",
    "KD": "kentucky-downs",
    "BD": "ballys-douglas",
}


def get_race_status(codigo_track: str, numero_carrera: int, fecha, hora: str) -> bool | None:
    """
    Consulta Oddschecker para determinar si la carrera ya tiene resultado.
    
    Args:
        codigo_track: Código de la pista (ej: "MEADOWS")
        numero_carrera: Número de la carrera
        fecha: datetime.date, datetime, o string YYYY-MM-DD
        hora: Hora de la carrera en formato HH:MM
    
    Returns:
        True  = carrera cerrada/tiene resultado
        False = carrera abierta/sin resultado
        None  = no se pudo determinar (pista no en mapeo, error de red, etc.)
    """
    slug = TRACK_TO_ODDSCHECKER.get(codigo_track)
    if not slug:
        return None

    if isinstance(fecha, datetime):
        fecha_str = fecha.strftime("%Y-%m-%d")
    elif hasattr(fecha, "strftime"):
        fecha_str = fecha.strftime("%Y-%m-%d")
    else:
        fecha_str = str(fecha)

    url = f"{_BASE}/horse-racing/{slug}/{hora}/winner"

    try:
        resp = _SESSION.get(url, timeout=20)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "html.parser")
    race_num_str = str(numero_carrera)

    # Estrategia 1: Buscar elementos ".no-arrow.in-play"
    # Si existe, la carrera está EN CURSO (no cerrada)
    in_play = soup.select(".no-arrow.in-play")
    if in_play:
        return False

    # Estrategia 2: Buscar tablas de resultados
    tables = soup.select("table")
    for table in tables:
        # Buscar encabezado que contenga el número de carrera
        caption = table.select_one("caption") or table.find_previous("h2") or table.find_previous("h3")
        caption_text = caption.get_text() if caption else ""
        if race_num_str in caption_text:
            # Verificar filas con posiciones
            rows = table.select("tr.finish-row, tr.finished, tr.winner, tr[class*='result']")
            if rows:
                return True
            # Buscar cualquier fila con primera posición
            for row in table.select("tr"):
                cells = row.select("td")
                if len(cells) >= 2:
                    pos_text = cells[0].get_text(strip=True)
                    if pos_text in ["1", "1st", "1ST"]:
                        return True

    # Estrategia 3: Buscar en el texto de la página cerca del número de carrera
    page_text = soup.get_text()
    if race_num_str in page_text:
        idx = page_text.lower().find(race_num_str)
        context = page_text[max(0, idx-300):idx+300].lower()
        if any(k in context for k in ["result", "finished", "official", "1st", "winner"]):
            return True
        # Si aparece el número pero no hay indicadores de resultado, está abierta
        return False

    # Estrategia 4: Buscar sección de resultados
    results_section = soup.select_one(".results, #results, .race-results, .result-section")
    if results_section:
        # Si hay sección de resultados pero no encontramos esta carrera específica
        # podría ser que no haya carrera o que no haya resultado
        return False

    # No se pudo determinar
    return None
