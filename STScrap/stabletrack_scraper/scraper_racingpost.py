"""
Scraper de Racing Post para detectar cierre de carreras.
URL: https://www.racingpost.com/results/[track_id]/[track_name]/[YYYY-MM-DD]
"""

import requests
from bs4 import BeautifulSoup
from datetime import datetime, date


_BASE = "https://www.racingpost.com"
_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
})

# Mapeo de códigos de pista a IDs de Racing Post.
TRACK_TO_RACINGPOST_ID = {
    "MEADOWS": 342,
    "EVD": 1089,
    "FG": 906,
    "OAK": 1049,
    "SA": 1020,
    "CD": 907,
    "GP": 908,
    "TB": 911,
    "LP": 912,
    "PM": 913,
    "TM": 914,
    "WG": 915,
    "CB": 916,
    "DD": 917,
    "LS": 918,
    "RP": 919,
    "SP": 920,
    "ZP": 921,
    "CM": 922,
    "CN": 923,
    "PI": 924,
    "TD": 925,
    "RC": 926,
    "PN": 927,
    "PR": 928,
    "FD": 929,
    "KD": 930,
    "BD": 931,
}

# Mapa de nombres a slugs de URL (lowercase, guiones)
_NAME_TO_SLUG = {
    "the meadows": "the-meadows",
    "evangeline downs": "evangeline-downs",
    "fair grounds": "fair-grounds",
    "oaklawn park": "oaklawn-park",
    "santa anita": "santa-anita",
    "churchill downs": "churchill-downs",
    "gulfstream park": "gulfstream-park",
    "tampa bay downs": "tampa-bay-downs",
    "laurel park": "laurel-park",
    "pimlico": "pimlico",
    "toledo maumee downs": "toledo-maumee-downs",
    "walnut grove": "walnut-grove",
    "casino beaumont": "casino-beaumont",
    "delta downs": "delta-downs",
    "lone star park": "lone-star-park",
    "remington park": "remington-park",
    "sunland park": "sunland-park",
    "zia park": "zia-park",
    "century mile": "century-mile",
    "colonial downs": "colonial-downs",
    "presque isle downs": "presque-isle-downs",
    "tioga downs": "tioga-downs",
    "rosecroft raceway": "rosecroft-raceway",
    "penn national": "penn-national",
    "plainridge racecourse": "plainridge-racecourse",
    "flamboro downs": "flamboro-downs",
    "kentucky downs": "kentucky-downs",
    "ballys douglas": "ballys-douglas",
}


def _slug(nombre: str) -> str:
    key = nombre.lower().strip()
    if key in _NAME_TO_SLUG:
        return _NAME_TO_SLUG[key]
    return key.replace(" ", "-")


def get_race_status(codigo_track: str, numero_carrera: int, fecha) -> bool | None:
    """
    Consulta Racing Post para determinar si la carrera ya tiene resultado.
    
    Args:
        codigo_track: Código de la pista (ej: "MEADOWS")
        numero_carrera: Número de la carrera
        fecha: datetime.date, datetime, o string YYYY-MM-DD
    
    Returns:
        True  = carrera cerrada/tiene resultado
        False = carrera abierta/sin resultado
        None  = no se pudo determinar (pista no en mapeo, error de red, etc.)
    """
    track_id = TRACK_TO_RACINGPOST_ID.get(codigo_track)
    if track_id is None:
        return None

    if isinstance(fecha, datetime):
        fecha_str = fecha.strftime("%Y-%m-%d")
    elif hasattr(fecha, "strftime"):
        fecha_str = fecha.strftime("%Y-%m-%d")
    else:
        fecha_str = str(fecha)

    # Usar el nombre del track desde el mapeo para generar el slug
    # Si no está en el mapeo, usar el código normalizado
    nombre_track = codigo_track
    slug = _slug(nombre_track)
    url = f"{_BASE}/results/{track_id}/{slug}/{fecha_str}"

    try:
        resp = _SESSION.get(url, timeout=20)
        if resp.status_code != 200:
            return None
    except Exception:
        return None

    soup = BeautifulSoup(resp.text, "html.parser")
    race_num_str = str(numero_carrera)

    # Estrategia 1: Buscar bloques de carrera por número de carrera
    # Racing Post típicamente usa data-race-number o clases con el número
    race_blocks = soup.select("[data-race-number], .race-card, .results-race, div[id^='race']")
    for block in race_blocks:
        # Buscar el número de carrera en el bloque
        block_text = block.get_text()
        header = block.select_one(".race-header, h2, h3, .race-name")
        header_text = header.get_text() if header else ""
        
        if race_num_str in block_text or race_num_str in header_text:
            # Verificar si hay resultados (jinetes con posición)
            finish_indicators = block.select(".finish, .position, .horse-number, .result-row, .runner-result")
            if finish_indicators:
                return True
            # Si no hay indicadores de posición pero hay texto "Result" o "Finished"
            if any(k in block_text.lower() for k in ["result", "finished", "official", "winner"]):
                return True
            return False

    # Estrategia 2: Buscar en tablas de resultados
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
        if any(k in context for k in ["finished", "result", "official", "1st", "winner", "placed"]):
            return True
        # Si aparece el número pero no hay indicadores de resultado, está abierta
        return False

    # Estrategia 4: Si hay sección de "Results" en la página pero no encontramos esta carrera
    results_section = soup.select_one(".results, #results, .race-results")
    if results_section:
        # Si hay sección de resultados pero no encontramos esta carrera específica
        # podría ser que no haya carrera o que no haya resultado
        return False

    # No se pudo determinar
    return None
