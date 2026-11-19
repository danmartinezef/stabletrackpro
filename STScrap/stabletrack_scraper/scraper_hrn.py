"""
Scraper de cartelera de hipódromos USA.

Fuente principal: Horse Racing Nation (entries.horseracingnation.com)
  — HTML público sin autenticación, datos de Equibase licenciados.

Scratches:
  1. Página dedicada: https://entries.horseracingnation.com/entries/scratches
  2. Fallback: clase CSS 'scratched' en las páginas de entries individuales.
"""

import re
import time
import random
import logging
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Optional

import requests
from bs4 import BeautifulSoup

from config import USER_AGENT, NOMBRE_HIPODROMOS, LISTA_HIPODROMOS, TIMEZONE_HIPODROMOS

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Mapeo código → slug de HRN  (best-effort; si falta, se omite ese track)
# ---------------------------------------------------------------------------

_HRN_SLUGS: dict[str, str] = {
    # ── Tier 1: confirmados activos en HRN ──────────────────────────────────
    "GP":   "gulfstream-park",
    "CD":   "churchill-downs",
    "SA":   "santa-anita-park",
    "BEL":  "belmont-at-aqueduct",  # verificado: homepage HRN
    "SAR":  "saratoga",
    "AQU":  "aqueduct",
    "BTP":  "belterra-park",        # verificado: homepage HRN 2026-06-18
    "CBY":  "canterbury-park",      # verificado: homepage HRN 2026-06-18
    "CT":   "charles-town",         # verificado: homepage HRN 2026-06-18
    "CMR":  "camarero-race-track",  # verificado: /entries-results/camarero-race-track/
    "DEL":  "delaware-park",        # verificado: homepage HRN 2026-06-18
    "DED":  "delta-downs",          # verificado: homepage HRN 2026-06-18
    "EMD":  "emerald-downs",        # verificado: homepage HRN
    "EVD":  "evangeline-downs",     # verificado: homepage HRN 2026-06-18
    "FG":   "fair-grounds",
    "FL":   "finger-lakes",
    "FON":  "fonner-park",          # verificado: búsqueda web
    "HAW":  "hawthorne-race-course",# verificado: homepage HRN 2026-06-18
    "HOO":  "hoosier-park",          # harness racing — HRN lo lista pero con poca cobertura
    "IND":  "horseshoe-indianapolis",# verificado: Indiana Grand renombrado a Horseshoe Indianapolis 2022
    "KEE":  "keeneland",
    "KD":   "kentucky-downs",
    "LAD":  "louisiana-downs",
    "LRC":  "los-alamitos-day",     # verificado: /entries-results/los-alamitos-day/2026-06-19/
    "LRL":  "laurel-park",          # verificado: homepage HRN 2026-06-18
    "LS":   "lone-star-park",
    "MVR":  "mahoning-valley",
    "MNR":  "mountaineer",
    "MTH":  "monmouth-park",
    "OAK":  "oaklawn-park",         # verificado: búsqueda web 2026
    "PEN":  "penn-national",        # verificado: homepage HRN 2026-06-18
    "PID":  "presque-isle-downs",
    "PIM":  "pimlico",
    "PM":   "prairie-meadows",      # verificado: homepage HRN
    "PPO":  "prairie-meadows",
    "PRM":  "prairie-meadows",
    "PRX":  "parx-racing",
    "PHA":  "parx-racing",
    "RP":   "remington-park",
    "SAC":  "sacramento",           # verificado: búsqueda web
    "SH":   "sam-houston",
    "SUN":  "sunland-park",
    "SUNR": "sunray-park",
    "SDY":  "sunray-park",          # alias de SUNR
    "TAM":  "tampa-bay-downs",
    "TDN":  "thistledown",
    "TRI":  "turfway-park",
    "TUP":  "turf-paradise",
    "ZIA":  "zia-park",

    # ── Tier 2: activos pero verificación parcial ────────────────────────────
    "AJX":  "ajax-downs",            # verificado: /entries-results/ajax-downs/2025-10-01
    # "ARL": cerrado 2021 — eliminado
    "ARP":  "arapahoe-park",
    "ATC":  "atokad-downs",         # verificado: búsqueda web
    "ALB":  "albuquerque-downs",    # verificado: homepage HRN 2026-06-19
    # TVG le cambio el codigo a la pista: hoy es ABQ ("Downs at Albuquerque").
    # Sin esta linea, desde el 13 ago 2026 ninguna de sus carreras tuvo con que
    # pagarse: el servidor preguntaba por ABQ y aqui solo existia ALB. Medido
    # el 26 oct 2026: 340 carreras corridas, 0 con dividendos.
    "ABQ":  "albuquerque-downs",
    "AZD":  "arizona-downs",
    "BAT":  "batavia-downs",
    # "BEU": cerrado 2014 — eliminado
    "BUF":  "buffalo-raceway",
    "CAL":  "cal-expo",
    "DMR":  "del-mar",
    "DOV":  "dover-downs",
    "ELP":  "sunland-park",         # El Paso → alias Sunland Park
    "FAR":  "far-hills",
    "FMT":  "fairmount-park",
    "FRE":  "fresno",               # verificado: /entries-results/fresno/ (no fresno-fair)
    "FNO":  "fresno",
    # "GG": cerrado 2023 — eliminado
    "GPW":  "grand-prairie",
    "HAR":  "harrington-raceway",
    # "HAZ": cerrado — eliminado
    "HIA":  "hialeah-park",
    # "HOL": cerrado 2013 — eliminado
    "MED":  "meadowlands-racetrack",
    "NP":   "northlands-park",      # verificado: datos históricos en HRN
    "PLR":  "pleasanton",
    "RET":  "retama-park",
    "RUI":  "ruidoso-downs",
    "SR":   "santa-rosa",            # verificado: Sonoma County Fair, sin fechas 2025+
    # "STP": cerrado 2020 — eliminado
    "TIM":  "timonium",
    "WHE":  "wheeling-island",
    "WRO":  "will-rogers-downs",
    "YON":  "yonkers-raceway",
    "COL":  "columbus",
    "CNL":  "colonial-downs",       # verificado: Colonial Downs (Virginia) activo 2025-2026
    # Oaklawn Park (código correcto es OP, OAK era alias incorrecto)
    "OP":   "oaklawn-park",
    # Canadá
    "WO":   "woodbine",
    "FE":   "fort-erie",
    "HAS":  "hastings-racecourse",
    "ASD":  "assiniboia-downs",
    "CML":  "century-mile",
    "MOH":  "mohawk-park",
    "GEO":  "georgian-downs",
    # Harness USA activos en OTB (TVG codes: MR, OGM, PRC, RUN, SCD, STG)
    "MNT":  "monticello-raceway",
    "OGR":  "oak-grove-racing",
    "PGR":  "plainridge-park",
    "RNA":  "running-aces",
    "SCI":  "scioto-downs",
    "SGH":  "saratoga-harness",
}

# Nombre de hipódromo tal como HRN lo escribe en la página de scratches
# (para el mapeo inverso nombre → código al parsear /entries/scratches)
_NOMBRE_A_CODIGO: dict[str, str] = {
    v.lower(): k for k, v in NOMBRE_HIPODROMOS.items()
}
# Añadir variantes conocidas de HRN
_NOMBRE_A_CODIGO.update({
    "gulfstream park":        "GP",
    "churchill downs":        "CD",
    "santa anita park":       "SA",
    "santa anita":            "SA",
    "los alamitos day":       "LRC",
    "los alamitos":           "LRC",
    "horseshoe indianapolis": "IND",
    "hoosier park":           "HOO",
    "indiana grand":          "IND",
    "indiana grand racing":   "IND",
    "colonial downs":         "CNL",
    "camarero race track":    "CMR",
    "camarero":               "CMR",
    "oaklawn park":           "OP",
    "oak lawn park":          "OP",
    "woodbine":               "WO",
    "fort erie":              "FE",
    "hastings racecourse":    "HAS",
    "hastings":               "HAS",
    "assiniboia downs":       "ASD",
    "century mile":           "CML",
    "mohawk park":            "MOH",
    "atokad downs":           "ATC",
    "albuquerque downs":      "ALB",
    "sacramento":             "SAC",
    "belmont park":           "BEL",
    "belmont at aqueduct":    "BEL",
    "saratoga":               "SAR",
    "saratoga race course":   "SAR",
    "aqueduct":               "AQU",
    "aqueduct racetrack":     "AQU",
    "arlington park":         "ARL",
    "arapahoe park":          "ARP",
    "arizona downs":          "AZD",
    "belterra park":          "BTP",
    "buffalo raceway":        "BUF",
    "cal expo":               "CAL",
    "canterbury park":        "CBY",
    "charles town races":     "CT",
    "charles town":           "CT",
    "del mar":                "DMR",
    "delaware park":          "DEL",
    "delta downs":            "DED",
    "emerald downs":          "EMD",
    "evangeline downs":       "EVD",
    "fair grounds":           "FG",
    "fair grounds race course": "FG",
    "fairmount park":         "FMT",
    "finger lakes":           "FL",
    "finger lakes gaming":    "FL",
    "fonner park":            "FON",
    "golden gate fields":     "GG",
    "parx racing":            "PRX",
    "philadelphia park":      "PHA",
    "hawthorne race course":  "HAW",
    "hawthorne":              "HAW",
    "hazel park":             "HAZ",
    "hialeah park":           "HIA",
    "hoosier park":           "HOO",
    "indiana grand":          "IND",
    "indiana grand racing":   "IND",
    "keeneland":              "KEE",
    "kentucky downs":         "KD",
    "laurel park":            "LRL",
    "lone star park":         "LS",
    "los alamitos":           "LRC",
    "los alamitos race course": "LRC",
    "louisiana downs":        "LAD",
    "mahoning valley":        "MVR",
    "mahoning valley race course": "MVR",
    "monmouth park":          "MTH",
    "meadowlands":            "MED",
    "meadowlands racetrack":  "MED",
    "mountaineer park":       "MNR",
    "mountaineer casino":     "MNR",
    "penn national":          "PEN",
    "penn national race course": "PEN",
    "pimlico":                "PIM",
    "pimlico race course":    "PIM",
    "pleasanton":             "PLR",
    "prairie meadows":        "PM",
    "presque isle downs":     "PID",
    "remington park":         "RP",
    "retama park":            "RET",
    "ruidoso downs":          "RUI",
    "sam houston":            "SH",
    "sam houston race park":  "SH",
    "sunland park":           "SUN",
    "tampa bay downs":        "TAM",
    "thistledown":            "TDN",
    "timonium":               "TIM",
    "turfway park":           "TRI",
    "turf paradise":          "TUP",
    "will rogers downs":      "WRO",
    "zia park":               "ZIA",
    "yonkers raceway":        "YON",
    "suffolk downs":          "STP",
    "wheeling island":        "WHE",
    "hollywood park":         "HOL",
    "beulah park":            "BEU",
})

# ---------------------------------------------------------------------------
# Conversión de hora de pista → hora local del sistema
# ---------------------------------------------------------------------------

def _convertir_hora_local(hora_str: str, codigo: str, fecha: str) -> str:
    if not hora_str:
        return hora_str

    tz_nombre = TIMEZONE_HIPODROMOS.get(codigo)
    if not tz_nombre:
        return hora_str

    try:
        tz_pista = ZoneInfo(tz_nombre)
    except (ZoneInfoNotFoundError, Exception):
        return hora_str

    hora_limpia = hora_str.strip().upper().replace("ET", "").replace("CT", "").replace("PT", "").replace("MT", "").strip()
    dt_pista = None
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
        try:
            t = datetime.strptime(hora_limpia, fmt)
            dt_pista = datetime(
                *[int(x) for x in fecha.split("-")],
                t.hour, t.minute,
                tzinfo=tz_pista
            )
            break
        except ValueError:
            continue

    if dt_pista is None:
        return hora_str

    dt_utc = dt_pista.astimezone(timezone.utc)
    return dt_utc.strftime("%H:%M")


# ---------------------------------------------------------------------------
# Sesión HTTP compartida
# ---------------------------------------------------------------------------

_session: Optional[requests.Session] = None


def _get_session() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept":          "text/html,application/xhtml+xml,*/*;q=0.9",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer":         "https://entries.horseracingnation.com/",
        })
    return _session


def _jitter(base: float = 2.0) -> None:
    time.sleep(base + random.uniform(0.3, 1.5))


# ---------------------------------------------------------------------------
# Normalización
# ---------------------------------------------------------------------------

def _norm(s: str) -> str:
    if not s:
        return ""
    return " ".join(s.strip().title().split())


def _normalizar_hipodromo(nombre: str) -> str:
    mapeo = {
        "Gulfstream Park":  "Gulfstream Park",
        "Churchill Downs":  "Churchill Downs",
        "Santa Anita Park": "Santa Anita Park",
        "Belmont Park":     "Belmont Park",
        "Saratoga":         "Saratoga",
    }
    return mapeo.get(nombre, nombre)


# ---------------------------------------------------------------------------
# Función pública: lista de hipódromos
# ---------------------------------------------------------------------------

def get_tracks() -> list[dict]:
    return [
        {
            "codigo": code,
            "nombre": NOMBRE_HIPODROMOS.get(code, code),
            "pais":   "USA",
        }
        for code in LISTA_HIPODROMOS
    ]


# ---------------------------------------------------------------------------
# Función pública: entradas del día para un hipódromo
# ---------------------------------------------------------------------------

def get_entries(fecha: str, codigo_hipodromo: str) -> list[dict]:
    """
    Obtiene la cartelera completa de un hipódromo para una fecha dada.

    Returns:
        Lista de carreras con caballos (campo 'retirado': bool en cada caballo).
    """
    carreras = _fetch_hrn(fecha, codigo_hipodromo)
    if not carreras:
        log.debug("[HRN] Sin datos para %s %s", codigo_hipodromo, fecha)
        return carreras

    for carrera in carreras:
        hora_raw = carrera.get("hora_raw", "")
        carrera["hora_utc"] = _convertir_hora_local(hora_raw, codigo_hipodromo, fecha) if hora_raw else ""

    return carreras


def _fetch_hrn(fecha: str, codigo: str) -> list[dict]:
    slug = _HRN_SLUGS.get(codigo)
    if not slug:
        log.debug("Sin slug HRN para %s — omitido", codigo)
        return []

    # HRN usa /entries-results/ para el día actual y días futuros,
    # y también para fechas pasadas. /entries/ solo existe para algunos
    # días previos. Intentar entries-results primero.
    urls = [
        f"https://entries.horseracingnation.com/entries-results/{slug}/{fecha}/",
        f"https://entries.horseracingnation.com/entries/{slug}/{fecha}/",
    ]
    for url in urls:
        try:
            r = _get_session().get(url, timeout=25)
            if r.status_code == 404:
                continue
            r.raise_for_status()
            resultado = _parse_hrn_html(r.text, codigo, fecha)
            if resultado:
                return resultado
        except Exception as exc:
            log.debug("[HRN] %s — %s", url, exc)
    return []


def _parse_wager_types_hrn(header_text: str, block) -> list[str]:
    """
    Extrae los tipos de apuesta disponibles del texto de condiciones de HRN.
    Ejemplo de texto: "$1 Daily Double / $1 Exacta / $.50 Trifecta / $.10 Superfecta
                       / $1.00 Bet 3 (Races 1-2-3) / $.50 Pick 5 (Races 1-2-3-4-5)"
    """
    # Buscar en el texto del bloque completo (no solo header)
    full_text = block.get_text(" ", strip=True) if block else header_text

    # Patrones de tipos de apuesta conocidos
    _WAGER_PATTERNS = [
        (r"\bganador\b|\bwin\b|\bstraight\b",                  "Ganador"),
        (r"\bplace\b",                                          "Place"),
        (r"\bshow\b",                                           "Show"),
        (r"\bexacta\b|\bexact[ao]\b",                           "Exacta"),
        (r"\btrifecta\b|\btrifect[ao]\b",                       "Trifecta"),
        (r"\bsuperfecta\b",                                     "Superfecta"),
        (r"\bdaily\s*double\b|\bdd\b",                          "Daily Double"),
        (r"\bbet\s*3\b|\bpick\s*3\b|\bp3\b|\btreble\b",        "Pick 3"),
        (r"\bpick\s*4\b|\bp4\b",                               "Pick 4"),
        (r"\bpick\s*5\b|\bp5\b",                               "Pick 5"),
        (r"\bpick\s*6\b|\bp6\b",                               "Pick 6"),
    ]

    found = []
    seen = set()
    for pattern, name in _WAGER_PATTERNS:
        if re.search(pattern, full_text, re.I) and name not in seen:
            found.append(name)
            seen.add(name)
    return found


def _parse_hrn_html(html: str, codigo: str = "", fecha: str = "") -> list[dict]:
    """
    Parsea la página de entradas de Horse Racing Nation.

    Estructura relevante:
      div.my-5 (o div con h3 que contenga "Race")
        └ tabla con class que contenga 'entries'
            └ tr: fila de caballo
    """
    bs = BeautifulSoup(html, "lxml")
    carreras = []

    # HRN puede usar div.my-5 o secciones con h3/h4 que digan "Race N"
    # Intentamos varios selectores
    race_blocks = bs.find_all("div", class_=re.compile(r"my-5|race-card|race-block", re.I))
    if not race_blocks:
        # Fallback: buscar h3/h4 con "Race #N" y extraer el bloque siguiente
        race_blocks = _extract_race_blocks_fallback(bs)

    for block in race_blocks:
        header_text = block.get_text(" ", strip=True)
        num_match  = re.search(r"Race\s*#?\s*(\d+)", header_text, re.I)
        hora_match = re.search(r"(\d{1,2}:\d{2}\s*[AP]M)", header_text, re.I)
        dist_match = re.search(
            r"(\d+(?:\s+\d+/\d+)?\s*(?:Mile[s]?|Furlong[s]?|Yard[s]?|[FMY]))\b",
            header_text, re.I
        )

        numero_carrera = int(num_match.group(1)) if num_match else None
        if numero_carrera is None:
            continue

        hora_raw  = hora_match.group(1).strip() if hora_match else ""
        hora      = _convertir_hora_local(hora_raw, codigo, fecha) if hora_raw else ""
        distancia = dist_match.group(1).strip() if dist_match else ""

        superficie = "Dirt"
        ht_lower   = header_text.lower()
        if "turf" in ht_lower or "grass" in ht_lower:
            superficie = "Turf"
        elif any(x in ht_lower for x in ("all weather", "polytrack", "tapeta", "synth")):
            superficie = "All Weather"

        # Parsear tipos de apuesta desde el texto de condiciones
        wager_types = _parse_wager_types_hrn(header_text, block)

        tabla = block.find("table", class_=re.compile(r"entries|horses|program", re.I))
        if not tabla:
            carreras.append({
                "numero_carrera": numero_carrera,
                "hora": hora,
                "hora_raw": hora_raw,
                "distancia": distancia,
                "superficie": superficie,
                "caballos": [],
                "wager_types": wager_types,
            })
            continue

        caballos = _parse_horse_table(tabla)
        carreras.append({
            "numero_carrera": numero_carrera,
            "hora":        hora,
            "hora_raw":   hora_raw,
            "distancia":   distancia,
            "superficie":  superficie,
            "caballos":    caballos,
            "wager_types": wager_types,
        })

    return sorted(carreras, key=lambda c: c["numero_carrera"] or 0)


def _extract_race_blocks_fallback(bs: BeautifulSoup) -> list:
    """Fallback: devuelve secciones del DOM buscando encabezados con 'Race N'."""
    blocks = []
    for tag in bs.find_all(["h2", "h3", "h4", "div"]):
        txt = tag.get_text(" ", strip=True)
        if re.search(r"Race\s*#?\s*\d+", txt, re.I):
            # Tomar el padre como bloque de la carrera
            parent = tag.find_parent("div")
            if parent and parent not in blocks:
                blocks.append(parent)
    return blocks


def _parse_horse_table(tabla) -> list[dict]:
    caballos = []
    for fila in tabla.find_all("tr"):
        cols = fila.find_all("td")
        if len(cols) < 3:
            continue

        # Intentar col 1 = post position, col 2 = nombre
        # Algunos layouts: col 0 = checkbox, col 1 = PP, col 2 = horse
        for pp_idx in (1, 0):
            pp_txt = cols[pp_idx].get_text(strip=True) if pp_idx < len(cols) else ""
            if re.match(r"^\d+[A-Za-z]?$", pp_txt):
                break
        else:
            continue

        numero_post = pp_txt

        # Nombre del caballo
        nombre_idx = pp_idx + 1
        if nombre_idx >= len(cols):
            continue
        horse_cell = cols[nombre_idx]
        horse_link = horse_cell.find(class_=re.compile(r"horse.?link|horse.?name", re.I))
        if not horse_link:
            horse_link = horse_cell.find("a")
        if horse_link:
            # Usar solo el texto directo del link (NavigableString), ignorar hijos
            # para evitar capturar el nombre del sire que HRN pone en sub-elementos
            nombre_caballo = "".join(t for t in horse_link.strings
                                     if t.parent == horse_link).strip()
            if not nombre_caballo:
                nombre_caballo = horse_link.get_text(strip=True)
        else:
            # Sin link: tomar solo el primer NavigableString de la celda
            nombre_caballo = next(
                (t.strip() for t in horse_cell.strings if t.strip()), ""
            )
        nombre_caballo = re.sub(r"\s*\(\d+\)", "", nombre_caballo).strip()

        # Recorrer columnas restantes buscando jinete/entrenador, peso, odds
        jinete = ""
        entrenador = ""
        peso = ""
        odds = ""

        for col_i in range(nombre_idx + 1, len(cols)):
            col_txt = cols[col_i].get_text(" ", strip=True)

            # Odds: patron numérico como "5/2", "9/5", "6-1", "8.00", "ML: 5/2"
            if not odds:
                m_odds = re.search(r"\b(\d+[\-/]\d+|\d+\.\d+)\b", col_txt)
                if m_odds and re.search(r"odds|ml|morning", col_txt, re.I):
                    odds = m_odds.group(1)
                elif m_odds and len(col_txt) < 15:
                    # Columna corta con solo un número fraccionario → probablemente odds
                    odds = m_odds.group(1)

            # Peso: patrón como "118", "120 lbs", "118.0"
            if not peso:
                m_peso = re.search(r"\b(1[01]\d|12[0-5])\b", col_txt)
                if m_peso and (re.search(r"lbs?|lb|wgt|weight", col_txt, re.I)
                               or len(col_txt.strip()) <= 7):
                    peso = m_peso.group(1)

            # Jinete / entrenador: párrafos dentro de la celda
            if not jinete:
                parrafos = [p.get_text(strip=True) for p in cols[col_i].find_all("p")]
                if len(parrafos) >= 2:
                    entrenador = _norm(parrafos[0])
                    jinete     = _norm(parrafos[1])
                elif len(parrafos) == 1 and not entrenador:
                    entrenador = _norm(parrafos[0])
                # También buscar spans con clase jockey/trainer
                for span in cols[col_i].find_all(class_=re.compile(r"jockey|trainer", re.I)):
                    texto_span = _norm(span.get_text(strip=True))
                    if re.search(r"jockey", span.get("class", [""])[0], re.I):
                        jinete = texto_span
                    elif re.search(r"trainer", span.get("class", [""])[0], re.I):
                        entrenador = texto_span

        # Detectar scratch: clase CSS 'scratched' en la fila O texto "SCR"
        fila_clases = " ".join(fila.get("class", [])).lower()
        fila_texto  = fila.get_text()
        retirado = (
            "scratched" in fila_clases
            or "scratch" in fila_clases
            or bool(re.search(r"\bSCR\b", fila_texto, re.I))
            or bool(re.search(r"scratched", fila_texto, re.I))
        )

        if not nombre_caballo:
            continue

        caballos.append({
            "numero":     numero_post,
            "nombre":     _norm(nombre_caballo),
            "jinete":     jinete,
            "entrenador": entrenador,
            "peso":       peso,
            "odds":       odds,
            "retirado":   retirado,
        })

    return caballos


# ---------------------------------------------------------------------------
# Página dedicada de scratches de HRN
# ---------------------------------------------------------------------------

def _fetch_scratch_page(fecha: str) -> list[dict]:
    """
    Consulta la página dedicada de scratches de HRN:
      https://entries.horseracingnation.com/entries/scratches?date=YYYY-MM-DD
    o la URL estática sin fecha (scratches de hoy).

    Returns:
        [{"codigo_hipodromo": str, "nombre_hipodromo": str,
          "numero_carrera": int, "numero_caballo": str, "nombre_caballo": str}]
    """
    urls_a_probar = [
        f"https://entries.horseracingnation.com/entries/scratches?date={fecha}",
        "https://entries.horseracingnation.com/entries/scratches",
    ]

    html = None
    for url in urls_a_probar:
        try:
            r = _get_session().get(url, timeout=25)
            if r.status_code == 200 and len(r.text) > 500:
                html = r.text
                log.debug("[SCRATCH-PAGE] OK desde %s", url)
                break
            log.debug("[SCRATCH-PAGE] %s → %s", url, r.status_code)
        except Exception as exc:
            log.debug("[SCRATCH-PAGE] Error %s: %s", url, exc)

    if not html:
        log.warning("[SCRATCH-PAGE] Página de scratches no disponible")
        return []

    return _parse_scratch_page(html)


def _parse_scratch_page(html: str) -> list[dict]:
    """
    Parsea la página de scratches de HRN.

    La estructura típica es:
      <h3>Gulfstream Park</h3>
      <table> ... <tr> Race 5 | #3 Horse Name | ... </tr> </table>

    Otras variantes:
      <div class="scratch-track"> <h4>Track Name</h4> ... </div>
    """
    bs = BeautifulSoup(html, "lxml")
    scratches = []

    # Estrategia 1: bloques por pista (div o section con nombre de track)
    track_sections = bs.find_all(
        ["div", "section"],
        class_=re.compile(r"scratch.?track|track.?scratch|scratch.?entry", re.I)
    )

    if track_sections:
        for section in track_sections:
            track_name = ""
            hdr = section.find(["h2", "h3", "h4", "h5"])
            if hdr:
                track_name = hdr.get_text(strip=True).lower()
            codigo = _NOMBRE_A_CODIGO.get(track_name, "")

            for fila in section.find_all("tr"):
                s = _parse_scratch_row(fila, codigo, track_name)
                if s:
                    scratches.append(s)
    else:
        # Estrategia 2: headers seguidos de tablas
        for hdr in bs.find_all(["h2", "h3", "h4"]):
            track_name = hdr.get_text(strip=True).lower()
            codigo = _NOMBRE_A_CODIGO.get(track_name, "")

            # Buscar la tabla o lista inmediatamente después del header
            sibling = hdr.find_next_sibling()
            while sibling and sibling.name not in ("h2", "h3", "h4"):
                if sibling.name == "table":
                    for fila in sibling.find_all("tr"):
                        s = _parse_scratch_row(fila, codigo, track_name)
                        if s:
                            scratches.append(s)
                elif sibling.name in ("ul", "ol"):
                    for li in sibling.find_all("li"):
                        s = _parse_scratch_li(li, codigo, track_name)
                        if s:
                            scratches.append(s)
                sibling = sibling.find_next_sibling()

    if not scratches:
        # Estrategia 3: buscar todos los elementos con clase 'scratched'
        for el in bs.find_all(class_=re.compile(r"scratch", re.I)):
            texto = el.get_text(" ", strip=True)
            if re.search(r"\d", texto):  # tiene número (caballo o carrera)
                num_car  = _extract_race_num(texto)
                num_cab  = _extract_horse_num(texto)
                nombre   = _extract_horse_name(texto)
                if num_cab or nombre:
                    scratches.append({
                        "codigo_hipodromo": "",
                        "nombre_hipodromo": "",
                        "numero_carrera":   num_car,
                        "numero_caballo":   num_cab,
                        "nombre_caballo":   nombre,
                    })

    log.info("[SCRATCH-PAGE] %d scratches encontrados en página dedicada", len(scratches))
    return scratches


def _parse_scratch_row(fila, codigo: str, track_name: str) -> dict | None:
    texto = fila.get_text(" ", strip=True)
    if not texto or len(texto) < 3:
        return None
    num_car = _extract_race_num(texto)
    num_cab = _extract_horse_num(texto)
    nombre  = _extract_horse_name(texto)
    if not nombre and not num_cab:
        return None
    return {
        "codigo_hipodromo": codigo,
        "nombre_hipodromo": track_name.title(),
        "numero_carrera":   num_car,
        "numero_caballo":   num_cab or "",
        "nombre_caballo":   nombre,
    }


def _parse_scratch_li(li, codigo: str, track_name: str) -> dict | None:
    texto = li.get_text(" ", strip=True)
    return _parse_scratch_row(li, codigo, track_name)


def _extract_race_num(texto: str) -> int | None:
    m = re.search(r"Race\s*#?\s*(\d+)", texto, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"R(\d+)", texto)
    if m:
        return int(m.group(1))
    return None


def _extract_horse_num(texto: str) -> str:
    m = re.search(r"#(\d+[A-Za-z]?)", texto)
    if m:
        return m.group(1)
    m = re.search(r"\bPP\s*(\d+[A-Za-z]?)\b", texto, re.I)
    if m:
        return m.group(1)
    return ""


def _extract_horse_name(texto: str) -> str:
    # Quitar fragmentos numéricos / Race N / #N / PP N
    limpio = re.sub(r"Race\s*#?\s*\d+", "", texto, flags=re.I)
    limpio = re.sub(r"#\d+[A-Za-z]?", "", limpio)
    limpio = re.sub(r"\bPP\s*\d+\b", "", limpio, flags=re.I)
    limpio = re.sub(r"\bSCR\w*\b", "", limpio, flags=re.I)
    limpio = re.sub(r"\d{1,2}:\d{2}\s*[AP]M", "", limpio, flags=re.I)
    limpio = re.sub(r"\s{2,}", " ", limpio).strip(" -|/,")
    return _norm(limpio) if len(limpio) > 2 else ""


# ---------------------------------------------------------------------------
# Función pública: resultados y pagos de una carrera
# ---------------------------------------------------------------------------

_TVG_GRAPHQL = "https://api.tvg.com/cosmo/v1/graphql"
_TVG_HEADERS = {
    "Content-Type": "application/json",
    "Accept":       "application/json",
    "Origin":       "https://www.tvg.com",
    "Referer":      "https://www.tvg.com/",
}
_TVG_QUERY = """
query getTrackResults($wagerProfile: String, $raceFilters: RaceListFilter, $sortBy: RaceListSort) {
  races(profile: $wagerProfile, filter: $raceFilters, sort: $sortBy) {
    number
    results {
      runners {
        biNumber
        runnerNumber
        runnerName
        finishPosition
        winPayoff
        placePayoff
        showPayoff
      }
      payoffs {
        wagerType { code }
        selections { selection payoutAmount }
      }
    }
  }
}
"""

# Mapeo de nuestros códigos internos → código que usa TVG en su API
_NUESTRO_A_TVG: dict[str, str] = {
    # Harness tracks con código distinto en TVG
    "OGR": "OGM",   # Oak Grove Racing
    "MNT": "MR",    # Monticello Raceway
    "PGR": "PRC",   # Plainridge Park
    "RNA": "RUN",   # Running Aces
    "SCI": "SCD",   # Scioto Downs
    "SGH": "STG",   # Saratoga Harness
    "YON": "YR",    # Yonkers Raceway
    "HOO": "HoP",   # Hoosier Park
    "HAR": "HnD",   # Harrington Raceway
    "POC": "PcD",   # Pocono Downs
    "MEA": "M",     # Meadowlands
    # Thoroughbred con código distinto en TVG
    "PRX": "PHI",   # Parx Racing
    "FMT": "FP",    # Fairmount Park
    "ASD": "ASN",   # Assiniboia Downs
    "IND": "IJN",   # Indiana Grand / Horseshoe Indy
    "GEO": "GEO",   # Georgian Downs (igual)
}


def _get_tvg_results(codigo: str, fecha_carrera: str | None = None) -> list[dict]:
    """Fuente primaria: TVG GraphQL API (tiempo real, sin auth)."""
    # Traducir nuestro código al que TVG usa internamente
    tvg_code = _NUESTRO_A_TVG.get(codigo, codigo)
    try:
        payload = {
            "operationName": "getTrackResults",
            "variables": {
                "wagerProfile": "PORT-Generic",
                "raceFilters": {"trackCode": tvg_code, "allRaceClasses": True, "status": ["RO"]},
                "sortBy": {"byRaceNumber": "ASC"},
            },
            "query": _TVG_QUERY,
        }
        s = _get_session()
        r = s.post(_TVG_GRAPHQL, json=payload, headers=_TVG_HEADERS, timeout=15)
        if r.status_code != 200:
            return []
        data = r.json()
        if "errors" in data:
            log.debug("[TVG] GraphQL errors para %s: %s", codigo, data["errors"])
            return []
        races = (data.get("data") or {}).get("races") or []
        resultados = []
        for race in races:
            res = race.get("results") or {}
            runners = res.get("runners") or []
            if not runners:
                continue
            runners_sorted = sorted(runners, key=lambda x: x.get("finishPosition") or 99)
            ganador  = next((rr for rr in runners_sorted if rr.get("finishPosition") == 1), None)
            segundo  = next((rr for rr in runners_sorted if rr.get("finishPosition") == 2), None)
            tercero  = next((rr for rr in runners_sorted if rr.get("finishPosition") == 3), None)
            cuarto   = next((rr for rr in runners_sorted if rr.get("finishPosition") == 4), None)
            if not ganador:
                continue
            # Exóticas desde payoffs
            exacta_nums = trifecta_nums = superfecta_nums = ""
            pago_exacta = pago_trifecta = pago_superfecta = 0.0
            # LOS CODIGOS REALES DE TVG ("TR", "SU") Y EL PAGO POR $1 SEGUN LA BASE
            # DE CADA APUESTA. Antes buscaba "TRI"/"SUP" (TVG nunca los manda) y
            # dividia todo por 2, como si siempre fuera $2: la trifecta de $0,50
            # quedaba 4 veces mas baja (19 nov 2026). Mismo calculo que el lector
            # principal (daemon_resultados._resultado_desde_tvg).
            _CODIGOS = {"EX": "ex", "EXA": "ex", "EXACTA": "ex",
                        "TR": "tri", "TRI": "tri", "TRIFECTA": "tri",
                        "SU": "sup", "SUP": "sup", "SUPER": "sup", "SF": "sup",
                        "SFC": "sup", "SUPERFECTA": "sup"}
            for po in (res.get("payoffs") or []):
                code = (po.get("wagerType") or {}).get("code", "").upper()
                kind = _CODIGOS.get(code)
                sels = po.get("selections") or []
                if not kind or not sels:
                    continue
                sel_str = str(sels[0].get("selection") or "")
                base = float(po.get("wagerAmount") or 0) or 2.0
                pago = float(sels[0].get("payoutAmount") or 0) / base
                if kind == "ex" and not exacta_nums:
                    exacta_nums, pago_exacta = sel_str, pago
                elif kind == "tri" and not trifecta_nums:
                    trifecta_nums, pago_trifecta = sel_str, pago
                elif kind == "sup" and not superfecta_nums:
                    superfecta_nums, pago_superfecta = sel_str, pago
            resultados.append({
                "numero_carrera":   int(race["number"]),
                "ganador_num":      str(ganador.get("biNumber") or ganador.get("runnerNumber", "")),
                "ganador_nombre":   ganador.get("runnerName", ""),
                "segundo_num":      str(segundo["biNumber"]) if segundo else "",
                "tercero_num":      str(tercero["biNumber"]) if tercero else "",
                "cuarto_num":       str(cuarto["biNumber"])  if cuarto  else "",
                "pago_win":         float(ganador.get("winPayoff")   or 0) / 2,
                "pago_place":       float(ganador.get("placePayoff") or 0) / 2,
                "pago_show":        float(ganador.get("showPayoff")  or 0) / 2,
                "exacta_nums":      exacta_nums,
                "pago_exacta":      pago_exacta,
                "trifecta_nums":    trifecta_nums,
                "pago_trifecta":    pago_trifecta,
                "superfecta_nums":  superfecta_nums,
                "pago_superfecta":  pago_superfecta,
            })
        if fecha_carrera and resultados:
            resultados = [r for r in resultados if r.get("date") == fecha_carrera]
            print(f"📋 TVG: {len(resultados)} resultados para fecha {fecha_carrera}")
        return resultados
    except Exception as exc:
        log.debug("[TVG] %s — %s", codigo, exc)
        return []


def get_results(fecha: str, codigo: str) -> list[dict]:
    """
    Obtiene resultados y pagos de carreras ya corridas.
    Fuentes (en orden de prioridad):
      1. TVG  — hoy y ayer (tiempo real; para harness tracks es la única fuente)
      2. OTB  — hoy e histórico, casi tiempo real (solo thoroughbred en OTB_IDS)
      3. HRN  — histórico, 30-45 min de retraso (solo tracks con slug HRN)
    """
    from datetime import date as _date, timedelta as _td
    from scraper_otb import get_results_otb
    hoy = _date.today().isoformat()
    ayer = (_date.today() - _td(days=1)).isoformat()
    es_reciente = (fecha >= ayer)   # hoy o ayer → TVG puede tenerlo

    # Fuente 1: TVG — hoy y ayer (harness no tiene OTB ni HRN, depende de TVG)
    if es_reciente:
        tvg = _get_tvg_results(codigo, fecha_carrera=fecha)
        if tvg:
            log.debug("[RESULTS] %s — %d carreras desde TVG", codigo, len(tvg))
            return tvg

    # Fuente 2: OTB (hoy e histórico)
    otb = get_results_otb(codigo, fecha)
    if otb:
        log.debug("[RESULTS] %s %s — %d carreras desde OTB", codigo, fecha, len(otb))
        return otb

    # Fuente 3: HRN (fallback histórico)
    slug = _HRN_SLUGS.get(codigo)
    if not slug:
        return []
    url = f"https://entries.horseracingnation.com/entries-results/{slug}/{fecha}/"
    try:
        r = _get_session().get(url, timeout=25)
        if r.status_code != 200:
            return []
        hrn = _parse_hrn_results(r.text)
        if hrn:
            log.debug("[RESULTS] %s %s — %d carreras desde HRN", codigo, fecha, len(hrn))
        return hrn
    except Exception as exc:
        # EN WARNING, NO EN DEBUG. Un fallo de aqui no es "no hubo carreras": en
        # el VPS faltaba lxml y esta linea lo escondia, asi que el registro decia
        # "0 resultados" para TODAS las pistas que dependen de HRN (26 oct 2026).
        log.warning("[RESULTS] %s %s — HRN fallo: %r", codigo, fecha, exc)
        return []


def _pago_float(s: str) -> float:
    """'$16.00' o '16.00' → 8.0  (divide by 2: HRN publica per $2)."""
    s = s.strip().replace("$", "").replace(",", "")
    try:
        return float(s) / 2.0 if s and s != "-" else 0.0
    except ValueError:
        return 0.0


def _parse_hrn_results(html: str) -> list[dict]:
    """
    Parsea resultados de HRN. Estructura real de la página:

    Por cada carrera hay tres tablas:
      table.table-entries       → columnas: [vacía, PP, NombreCaballo(Sire)Sire, Jinete, obs, odds]
      table.table-payouts       → columnas: [Runner(Speed), (vacía), Win, Place, Show]
                                  cada fila = un caballo que finalizó en los puestos de cobro
                                  los valores son per-$2 (dividir por 2 para per-$1)
      table.table-exotic-payouts→ columnas: [Pool, Finish, $2 Payout, Total Pool]
                                  Finish = "1-5" / "5-3-6" / etc. con los PP exactos
    """
    bs = BeautifulSoup(html, "lxml")
    resultados = []

    race_blocks = bs.find_all("div", class_=re.compile(r"my-5|race-card|race-block", re.I))
    if not race_blocks:
        race_blocks = _extract_race_blocks_fallback(bs)

    for block in race_blocks:
        header_text = block.get_text(" ", strip=True)
        num_match = re.search(r"Race\s*#?\s*(\d+)", header_text, re.I)
        if not num_match:
            continue
        numero_carrera = int(num_match.group(1))

        res = {
            "numero_carrera":   numero_carrera,
            "ganador_num":      "", "ganador_nombre": "",
            "segundo_num":      "", "tercero_num":    "", "cuarto_num": "",
            "pago_win":         0.0, "pago_place":   0.0, "pago_show": 0.0,
            "exacta_nums":      "", "pago_exacta":   0.0,
            "trifecta_nums":    "", "pago_trifecta": 0.0,
            "superfecta_nums":  "", "pago_superfecta": 0.0,
        }

        # ── 1. PP → nombre desde table-entries ───────────────────────────────
        pp_to_name: dict[int, str] = {}
        entries_tbl = block.find("table", class_=re.compile(r"table-entries", re.I))
        if entries_tbl:
            for row in entries_tbl.find_all("tr"):
                tds = [td.get_text(strip=True) for td in row.find_all("td")]
                # Columnas: ['', PP, 'NombreCaballo(70)Sire', ...]
                if len(tds) >= 3 and re.match(r"^\d+$", tds[1]):
                    pp = int(tds[1])
                    nombre_completo = tds[2]
                    # Quitar "Sire" parte: "Butler Road(70)Uncle Lino" → "Butler Road"
                    nombre = re.split(r"\(|\d", nombre_completo)[0].strip()
                    pp_to_name[pp] = nombre

        # ── 2. Payouts WIN/PLACE/SHOW desde table-payouts ────────────────────
        payouts_tbl = block.find("table", class_=re.compile(r"table-payouts", re.I))
        if payouts_tbl:
            finish_pos = 0
            for row in payouts_tbl.find_all("tr"):
                tds = [td.get_text(strip=True) for td in row.find_all("td")]
                if not tds or tds[0] in ("Runner(Speed)", "Runner"):
                    continue   # header
                # Columnas: [NombreRunner(Speed?), '', Win/$, Place/$, Show/$]
                # o bien:   [NombreRunner(Speed?), Win/$, Place/$, Show/$]
                runner_raw = tds[0]
                runner_nombre = re.sub(r"\s*\(.*?\)", "", runner_raw).strip()

                # Buscar columnas con valores monetarios
                money = [_pago_float(c) for c in tds[1:]]
                # filtrar ceros de columnas vacías: el patrón es que habrá 0 o más ceros
                # al inicio (empates o columnas skip), seguidos de los pagos reales
                valores = [v for v in money if v > 0]

                finish_pos += 1

                # Identificar PP del caballo haciendo match por nombre
                horse_pp = None
                for pp, name in pp_to_name.items():
                    if (runner_nombre.lower() in name.lower() or
                            name.lower() in runner_nombre.lower()):
                        horse_pp = pp
                        break

                if finish_pos == 1:
                    res["ganador_nombre"] = runner_nombre
                    if horse_pp:
                        res["ganador_num"] = str(horse_pp)
                    if len(valores) >= 1:
                        res["pago_win"]   = valores[0]
                    if len(valores) >= 2:
                        res["pago_place"] = valores[1]
                    if len(valores) >= 3:
                        res["pago_show"]  = valores[2]
                elif finish_pos == 2 and horse_pp:
                    res["segundo_num"] = str(horse_pp)
                elif finish_pos == 3 and horse_pp:
                    res["tercero_num"] = str(horse_pp)
                elif finish_pos == 4 and horse_pp:
                    res["cuarto_num"]  = str(horse_pp)

        # ── 3. Exóticas y orden exacto desde table-exotic-payouts ────────────
        exotic_tbl = block.find("table", class_=re.compile(r"table-exotic", re.I))
        if exotic_tbl:
            for row in exotic_tbl.find_all("tr"):
                tds = [td.get_text(strip=True) for td in row.find_all("td")]
                if len(tds) < 3:
                    continue
                pool   = tds[0].upper()
                finish = tds[1]            # "1-5" / "5-3-6" / "1-5-7-4"
                payout = _pago_float(tds[2])
                pps    = re.findall(r"\d+", finish)

                if "DAILY" in pool:
                    continue   # Daily Double no es exótica de una carrera

                if "SUPERFECTA" in pool:
                    res["superfecta_nums"] = "-".join(pps[:4])
                    res["pago_superfecta"] = payout
                    # El orden de llegada es el más completo → usarlo como fuente primaria
                    if len(pps) >= 1 and not res["ganador_num"]:
                        res["ganador_num"] = pps[0]
                    if len(pps) >= 2 and not res["segundo_num"]:
                        res["segundo_num"] = pps[1]
                    if len(pps) >= 3 and not res["tercero_num"]:
                        res["tercero_num"] = pps[2]
                    if len(pps) >= 4 and not res["cuarto_num"]:
                        res["cuarto_num"]  = pps[3]

                elif "TRIFECTA" in pool:
                    res["trifecta_nums"] = "-".join(pps[:3])
                    res["pago_trifecta"] = payout
                    if len(pps) >= 1 and not res["ganador_num"]:
                        res["ganador_num"] = pps[0]
                    if len(pps) >= 2 and not res["segundo_num"]:
                        res["segundo_num"] = pps[1]
                    if len(pps) >= 3 and not res["tercero_num"]:
                        res["tercero_num"] = pps[2]

                elif "EXACTA" in pool:
                    res["exacta_nums"] = "-".join(pps[:2])
                    res["pago_exacta"] = payout
                    if len(pps) >= 1 and not res["ganador_num"]:
                        res["ganador_num"] = pps[0]
                    if len(pps) >= 2 and not res["segundo_num"]:
                        res["segundo_num"] = pps[1]

        if res["ganador_num"] or res["pago_win"] > 0:
            resultados.append(res)

    return resultados


# ---------------------------------------------------------------------------
# Función pública: scratches del día
# ---------------------------------------------------------------------------

def get_scratches(fecha: str) -> list[dict]:
    """
    Detecta caballos retirados para la fecha dada.

    Estrategia:
      1. Página dedicada de HRN (/entries/scratches)  — 1 sola petición HTTP
      2. Fallback: re-escanear las entries de cada hipódromo con slug conocido

    Returns:
        [{"codigo_hipodromo": str, "numero_carrera": int | None,
          "numero_caballo": str, "nombre_caballo": str}]
    """
    log.info("Buscando scratches para %s…", fecha)

    # ── 1. Página dedicada ────────────────────────────────────────────────
    scratches_pagina = _fetch_scratch_page(fecha)
    log.info("Página dedicada: %d scratches", len(scratches_pagina))

    # Normalizar formato
    resultado: list[dict] = []
    for s in scratches_pagina:
        resultado.append({
            "codigo_hipodromo": s.get("codigo_hipodromo", ""),
            "numero_carrera":   s.get("numero_carrera"),
            "numero_caballo":   str(s.get("numero_caballo", "")),
            "nombre_caballo":   s.get("nombre_caballo", ""),
        })

    # ── 2. Fallback: escanear entries de cada pista ────────────────────────
    # Siempre ejecutamos este paso para capturar lo que la página dedicada
    # no muestre (HRN a veces no publica la sección de scratches).
    fallback_vistos: set[str] = {
        f"{s['codigo_hipodromo']}_{s['numero_carrera']}_{s['numero_caballo']}"
        for s in resultado
        if s["codigo_hipodromo"]
    }

    for codigo in LISTA_HIPODROMOS:
        if codigo not in _HRN_SLUGS:
            continue
        try:
            carreras = _fetch_hrn(fecha, codigo)
        except Exception as exc:
            log.debug("Fallback scratch %s: %s", codigo, exc)
            continue

        for carrera in carreras:
            for cab in carrera.get("caballos", []):
                if not cab.get("retirado"):
                    continue
                clave = f"{codigo}_{carrera.get('numero_carrera')}_{cab.get('numero', '')}"
                if clave in fallback_vistos:
                    continue
                fallback_vistos.add(clave)
                resultado.append({
                    "codigo_hipodromo": codigo,
                    "numero_carrera":   carrera.get("numero_carrera"),
                    "numero_caballo":   str(cab.get("numero", "")),
                    "nombre_caballo":   cab.get("nombre", ""),
                })
                log.debug("[FALLBACK] SCRATCH %s c%s #%s %s",
                          codigo, carrera.get("numero_carrera"),
                          cab.get("numero"), cab.get("nombre"))

        _jitter(1.0)

    log.info("Total scratches detectados: %d", len(resultado))
    return resultado
