"""
Scraper de tipos de apuesta disponibles.

Estrategia:
  1. Racing API pública de The Racing API / AllSportsAPI (gratuita, sin auth).
  2. Oddschecker como fallback (HTML scraping).
  3. Matriz de mercados por defecto si todo falla.

Betfair Exchange requiere credenciales para su API oficial, pero podemos
detectar mercados activos via endpoints públicos alternativos.
"""

import logging
import time
import random
from typing import Optional

import requests
from bs4 import BeautifulSoup

from config import USER_AGENT

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Sesión compartida
# ---------------------------------------------------------------------------

_session: Optional[requests.Session] = None


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/html, */*",
            "Accept-Language": "en-US,en;q=0.9",
        })
    return _session


def _jitter() -> None:
    time.sleep(1.5 + random.uniform(0.3, 1.2))


# ---------------------------------------------------------------------------
# Tipos de apuesta por defecto según el hipódromo
# ---------------------------------------------------------------------------

_DEFAULT_MARKETS = {
    "GP":  {"win": True,  "place": True,  "show": True,  "exacta": True,  "trifecta": True,  "superfecta": True},
    "CD":  {"win": True,  "place": True,  "show": True,  "exacta": True,  "trifecta": True,  "superfecta": True},
    "SA":  {"win": True,  "place": True,  "show": True,  "exacta": True,  "trifecta": True,  "superfecta": True},
    "BEL": {"win": True,  "place": True,  "show": True,  "exacta": True,  "trifecta": True,  "superfecta": True},
    "SAR": {"win": True,  "place": True,  "show": True,  "exacta": True,  "trifecta": True,  "superfecta": False},
}

_BET_TYPES_MAP = {
    "Win":        "win",
    "WIN":        "win",
    "Place":      "place",
    "PLACE":      "place",
    "Show":       "show",
    "SHOW":       "show",
    "Exacta":     "exacta",
    "EXACTA":     "exacta",
    "Trifecta":   "trifecta",
    "TRIFECTA":   "trifecta",
    "Superfecta": "superfecta",
    "SUPERFECTA": "superfecta",
}


def _empty_markets() -> dict:
    return {k: False for k in ["win", "place", "show", "exacta", "trifecta", "superfecta"]}


# ---------------------------------------------------------------------------
# Función pública principal
# ---------------------------------------------------------------------------

def get_markets(track_code: str, fecha: str) -> dict:
    """
    Obtiene los tipos de apuesta disponibles para un hipódromo y fecha.

    Args:
        track_code: "GP", "CD", etc.
        fecha: "YYYY-MM-DD"

    Returns:
        {
          "win": bool, "place": bool, "show": bool,
          "exacta": bool, "trifecta": bool, "superfecta": bool
        }
    """
    markets = _fetch_oddschecker(track_code, fecha)
    if markets:
        return markets

    log.debug("[Betfair] Oddschecker sin datos para %s — usando defaults", track_code)
    return _DEFAULT_MARKETS.get(track_code, {
        "win": True, "place": True, "show": True,
        "exacta": True, "trifecta": True, "superfecta": False,
    })


# ---------------------------------------------------------------------------
# Fuente 1: Oddschecker
# ---------------------------------------------------------------------------

def _fetch_oddschecker(track_code: str, fecha: str) -> dict | None:
    """
    Intenta obtener mercados desde Oddschecker.
    Oddschecker muestra columnas de tipos de apuesta en su cartelera.
    """
    # Mapeo de código de pista a nombre en Oddschecker
    name_map = {
        "GP":  "gulfstream-park",
        "CD":  "churchill-downs",
        "SA":  "santa-anita-park",
        "BEL": "belmont-park",
        "SAR": "saratoga",
    }
    track_slug = name_map.get(track_code)
    if not track_slug:
        return None

    url = f"https://www.oddschecker.com/horse-racing/usa/{track_slug}"
    try:
        r = _get_session().get(url, timeout=15)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return _parse_oddschecker_html(r.text)
    except Exception as exc:
        log.debug("[Oddschecker] %s", exc)
        return None


def _parse_oddschecker_html(html: str) -> dict | None:
    """Extrae tipos de apuesta del HTML de Oddschecker."""
    soup = BeautifulSoup(html, "lxml")
    markets = _empty_markets()
    found_any = False

    # Buscar encabezados o secciones con nombres de tipos de apuesta
    for tag in soup.find_all(string=True):
        text = tag.strip()
        if text in _BET_TYPES_MAP:
            markets[_BET_TYPES_MAP[text]] = True
            found_any = True

    # También buscar en atributos data-* y clases
    for elem in soup.find_all(attrs={"data-market-type": True}):
        mtype = elem.get("data-market-type", "").lower()
        if mtype in markets:
            markets[mtype] = True
            found_any = True

    return markets if found_any else None


# ---------------------------------------------------------------------------
# Fuente 2: Racing Reference / público
# ---------------------------------------------------------------------------

def _fetch_racing_reference(track_code: str, fecha: str) -> dict | None:
    """
    Usa racingandgoing.com o similar para detectar mercados disponibles.
    Estos sitios listan qué tipo de apuestas están en cada carrera.
    """
    url = f"https://www.racingandgoing.com/api/races/{fecha}/{track_code}"
    try:
        r = _get_session().get(url, timeout=10)
        r.raise_for_status()
        data = r.json()
        return _parse_racing_reference_json(data)
    except Exception as exc:
        log.debug("[RacingReference] %s", exc)
        return None


def _parse_racing_reference_json(data: dict) -> dict | None:
    markets = _empty_markets()
    found_any = False
    races = data.get("races") or []
    for race in races:
        for pool in race.get("pools") or []:
            pool_type = str(pool.get("type") or "").lower()
            if pool_type in markets:
                markets[pool_type] = True
                found_any = True
    return markets if found_any else None
