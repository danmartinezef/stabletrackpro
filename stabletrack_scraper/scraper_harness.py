# -*- coding: utf-8 -*-
"""
Scraper de harness racing desde USTA (racing.ustrotting.com).
Soporta: YON, HOO, HAR, SCI, PGR, POC, SGH, MNT, OGR, RNA, GEO
"""
import re
import html as _html
import logging
from datetime import date
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_BASE   = "https://racing.ustrotting.com/default.aspx"
_TC_URL = "https://racing.ustrotting.com/trackcards.aspx"
_CA_URL = "https://racing.ustrotting.com/card.aspx"

# Código de track en USTA → código en nuestro sistema
NUESTRO_A_USTA: dict[str, str] = {
    "YON": "YR",
    "HOO": "HoP",
    "HAR": "Har",
    "SCI": "ScD",
    "PGR": "PRc",
    "POC": "PcD",
    "SGH": "Stga",
    "MNT": "MR",
    "OGR": "OakGr",
    "RNA": "Aces",
    "GEO": "GeoD",
    # Nuevos tracks harness
    "MMA": "Mea",    # The Meadows, PA
    "NFL": "Nfld",   # Northfield Park, OH
    "MEA": "M",      # Meadowlands, NJ
    "OCD": "OD",     # Ocean Downs, MD
    "TGD": "TgDn",   # Tioga Downs, NY
}

_HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def _vs(bs: BeautifulSoup) -> dict:
    """Extraer ViewState de un BeautifulSoup."""
    return {k: (bs.find("input", {"name": k}) or {}).get("value", "")
            for k in ["__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"]}


def _postback(ses: requests.Session, url: str, bs: BeautifulSoup,
              target: str, extra: dict | None = None) -> tuple[requests.Response, BeautifulSoup]:
    data = {**_vs(bs), "__EVENTTARGET": target, "__EVENTARGUMENT": ""}
    if extra:
        data.update(extra)
    r = ses.post(url, data=data, timeout=20)
    return r, BeautifulSoup(r.text, "lxml")


def _get_today_card_targets(bs: BeautifulSoup, hoy: date) -> list[str]:
    """Devolver TODOS los PostBack targets de race cards de hoy en trackcards.aspx.
    Un track puede tener múltiples cards el mismo día (qualifying + overnight)."""
    fecha_str = f"{hoy.month}/{hoy.day}/{hoy.year}"
    targets = []
    for a in bs.find_all("a", href=True):
        txt = a.get_text(strip=True)
        if txt.strip() == fecha_str:
            m = re.search(r"__doPostBack\('([^']*lnkbtnrace_card\d+[^']*)'", _html.unescape(a["href"]))
            if m and m.group(1) not in targets:
                targets.append(m.group(1))
    return targets


def _parse_chart(html_text: str, codigo: str, hoy: date) -> list[dict]:
    """
    Parsear el HTML de chart.aspx usando la tabla principal tabData.
    Formato salida: [{numero_carrera, hora, distancia, superficie, caballos:[{...}]}]
    """
    bs = BeautifulSoup(html_text, "lxml")
    carreras = []

    # La tabla principal tiene id terminando en "tabData"
    main_tbl = bs.find("table", id=re.compile(r"tabData$"))
    if not main_tbl:
        # Fallback: tabla más grande con datos de caballos
        for t in bs.find_all("table"):
            rows = t.find_all("tr")
            if len(rows) > 50:
                main_tbl = t
                break

    if not main_tbl:
        log.warning("[USTA] No se encontró tabla de datos para %s", codigo)
        return []

    rows = main_tbl.find_all("tr")
    carrera_actual: dict | None = None
    metadatos_pendiente: str = ""

    for row in rows:
        cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
        if not cells:
            continue

        row_txt = " ".join(cells)

        # Detectar encabezado de carrera: "RACE N - ..."
        race_m = re.search(r"RACE\s+(\d+)\s*[-–]", row_txt, re.I)
        if race_m:
            # Guardar carrera anterior
            if carrera_actual and carrera_actual.get("caballos"):
                carreras.append(carrera_actual)
            num = int(race_m.group(1))
            # Extraer metadatos de este row_txt
            # USTA usa "Off Time" (carrera completada) o "Post Time" (programada)
            # Buscar cualquier patrón de hora HH:MM AM/PM en el header
            horas_m = re.findall(r"(\d+:\d+)\s*[\xa0 ]*(AM|PM)", row_txt, re.I)
            hora_str = ""
            if horas_m:
                h, ap = horas_m[0]
                hora_str = f"{h} {ap.upper()}"
            gait_m = re.search(r"Gait[:\s\xa0]*(Pace|Trot)", row_txt, re.I)
            dist_m = re.search(r"Distance[:\s\xa0]*([\d.]+)[\s\xa0]*(Mile|Furlongs?)", row_txt, re.I)
            dist_str = f"{dist_m.group(1)} {dist_m.group(2)}" if dist_m else ""
            carrera_actual = {
                "numero_carrera": num,
                "hora": hora_str,
                "distancia": dist_str,
                "superficie": gait_m.group(1).strip() if gait_m else "Harness",
                "caballos": [],
            }
            metadatos_pendiente = row_txt
            continue

        if carrera_actual is None:
            continue

        # Actualizar metadatos si aún no los tenemos (en filas subsiguientes del header)
        if not carrera_actual["hora"]:
            horas_m = re.findall(r"(\d+:\d+)\s*[\xa0 ]*(AM|PM)", row_txt, re.I)
            if horas_m:
                h, ap = horas_m[0]
                carrera_actual["hora"] = f"{h} {ap.upper()}"
        if not carrera_actual["distancia"]:
            dist_m = re.search(r"Distance[:\s\xa0]*([\d.]+)[\s\xa0]*(Mile|Furlongs?)", row_txt, re.I)
            if dist_m:
                carrera_actual["distancia"] = f"{dist_m.group(1)} {dist_m.group(2)}"
        if carrera_actual["superficie"] == "Harness":
            gait_m = re.search(r"Gait[:\s\xa0]*(Pace|Trot)", row_txt, re.I)
            if gait_m:
                carrera_actual["superficie"] = gait_m.group(1).strip()

        # Detectar fila de caballo: cells[0] es número de PP
        # La estructura expandida tiene cells con el PP en posición 0
        # (['1', 'Spirit Of Pearl A', 'L', '14', '2', '2', '0', '1:55.0H', ...])
        if len(cells) >= 4 and re.match(r"^\d+$", cells[0]):
            pp_str = cells[0]
            pp = int(pp_str)
            if pp < 1 or pp > 30:
                continue

            # Nombre del caballo está en cells[1]
            nombre = cells[1].strip() if len(cells) > 1 else ""
            if not nombre or re.match(r"^\d", nombre):
                continue

            # Quitar genealogía (", Sire-Dam") que USTA incluye después de la coma
            nombre = nombre.split(',')[0].strip()
            # Quitar dígito de año de nacimiento que USTA agrega al final (ej. "Watchfire3" → "Watchfire")
            nombre = re.sub(r'\d+$', '', nombre).strip()
            # Limpiar sufijo de medicación (última letra mayúscula suelta)
            nombre = re.sub(r'\s+[A-Z]$', '', nombre).strip()

            # Driver: buscar en cells ~9-14 (Joe Bongiorno, Jordan Stratton, etc.)
            driver = ""
            for ci in range(7, min(16, len(cells))):
                val = cells[ci].strip()
                if val and re.match(r"[A-Z][a-z]+\s+[A-Z]", val) and not re.match(r"^\d", val):
                    driver = val
                    break

            if nombre:
                carrera_actual["caballos"].append({
                    "numero": pp,
                    "nombre": nombre,
                    "jockey": driver,
                    "retirado": False,
                })

    # Agregar última carrera
    if carrera_actual and carrera_actual.get("caballos"):
        carreras.append(carrera_actual)

    # Deduplicar caballos por número de PP (el chart puede tener filas duplicadas)
    for car in carreras:
        seen: set[int] = set()
        car["caballos"] = [
            c for c in car["caballos"]
            if not (c["numero"] in seen or seen.add(c["numero"]))  # type: ignore[func-returns-value]
        ]

    return sorted(carreras, key=lambda c: c["numero_carrera"])


def _parse_chart_text(txt_pipe: str, codigo: str) -> list[dict]:
    """Fallback: parsear desde texto pipe-separated."""
    carreras = []
    sections = re.split(r"RACE\s+(\d+)\s*[-–]", txt_pipe, flags=re.I)
    i = 1
    while i < len(sections) - 1:
        try:
            num = int(sections[i])
            body = sections[i + 1]
            hora_m = re.search(r"(\d+:\d+\s*[AP]M)", body, re.I)
            hora = hora_m.group(1) if hora_m else ""
            dist_m = re.search(r"(\d+\s*Mile)", body, re.I)
            distancia = dist_m.group(1) if dist_m else ""
            # Parsear caballos: |PP| |nombre|
            caballos = []
            for m in re.finditer(r"\|(\d+)\|\s*\|([^|]{3,50})\|", body):
                pp, nombre = m.group(1), m.group(2).strip()
                if nombre and not re.match(r"^\d", nombre):
                    nombre = re.sub(r'\s*[A-Z]{1,2}$', '', nombre).strip()
                    if nombre:
                        caballos.append({"numero": int(pp), "nombre": nombre, "jockey": "", "retirado": False})
            carreras.append({"numero_carrera": num, "hora": hora, "distancia": distancia, "superficie": "Harness", "caballos": caballos})
        except (ValueError, IndexError):
            pass
        i += 2
    return carreras


def get_entries(fecha: str, codigo: str) -> list[dict]:
    """
    Obtener entries de un track de harness para una fecha dada.
    fecha: 'YYYY-MM-DD'
    codigo: nuestro código de track (YON, HOO, HAR, etc.)
    Devuelve lista de carreras en el mismo formato que scraper_equibase.
    """
    usta_code = NUESTRO_A_USTA.get(codigo)
    if not usta_code:
        log.debug("[USTA] Track %s no tiene código USTA", codigo)
        return []

    try:
        hoy = date.fromisoformat(fecha)
    except ValueError:
        return []

    ses = requests.Session()
    ses.headers.update(_HDR)

    try:
        # Paso 1: GET default.aspx
        r0 = ses.get(_BASE, timeout=15)
        bs0 = BeautifulSoup(r0.text, "lxml")

        # Paso 2: POST search por track → trackcards.aspx
        r1 = ses.post(_BASE, data={
            **_vs(bs0),
            "__EVENTTARGET": "ctl00$ctl00$cphContentArea$cphContentArea$lnkbtnsearchtrack_pm",
            "__EVENTARGUMENT": "",
            "ctl00$ctl00$cphContentArea$cphContentArea$ddlsearchtrack_pm": usta_code,
        }, timeout=15)
        bs1 = BeautifulSoup(r1.text, "lxml")

        if r1.url != _TC_URL and "trackcards" not in r1.url:
            log.warning("[USTA] %s no llegó a trackcards.aspx: %s", codigo, r1.url)
            return []

        # Paso 3: encontrar TODOS los race cards de hoy (qualifying + overnight)
        card_targets = _get_today_card_targets(bs1, hoy)
        if not card_targets:
            log.info("[USTA] %s no tiene race card para %s", codigo, fecha)
            return []

        # Recolectar todos los cards; luego elegir solo el overnight (el que más carreras tiene).
        # Los tracks con qualifying + overnight generan 2 cards: el qualifying (mañana, pocas carreras)
        # y el overnight (tarde, la mayoría de carreras). TVG solo muestra el overnight.
        cards_data: list[list[dict]] = []

        for card_target in card_targets:
            # Paso 4: POST para ir a card.aspx
            r2, bs2 = _postback(ses, _TC_URL, bs1, card_target)
            if "card.aspx" not in r2.url:
                log.warning("[USTA] %s no llegó a card.aspx: %s", codigo, r2.url)
                continue

            # Paso 5: POST lnkbtnViewCard → chart.aspx
            r3, bs3 = _postback(ses, _CA_URL, bs2,
                                "ctl00$ctl00$ctl00$cphContentArea$cphContentArea$cphContentArea$lnkbtnViewCard")
            if "chart.aspx" not in r3.url:
                log.warning("[USTA] %s no llegó a chart.aspx: %s", codigo, r3.url)
                continue

            carreras_card = _parse_chart(r3.text, codigo, hoy)
            if carreras_card:
                cards_data.append(carreras_card)
            # Volver a trackcards para el siguiente card
            bs1 = BeautifulSoup(ses.get(_TC_URL, timeout=15).text, "lxml")

        if not cards_data:
            return []

        # Si hay más de un card, usar solo el que tiene más carreras (overnight).
        # Así los números de carrera coinciden con TVG (R1, R2, ...).
        if len(cards_data) > 1:
            todas_carreras = max(cards_data, key=len)
            log.info("[USTA] %s: %d cards encontrados — usando el overnight (%d carreras)",
                     codigo, len(cards_data), len(todas_carreras))
        else:
            todas_carreras = cards_data[0]

        log.info("[USTA] %s: %d carreras obtenidas (%d cards)", codigo, len(todas_carreras), len(cards_data))
        return sorted(todas_carreras, key=lambda c: c["numero_carrera"])

    except Exception as exc:
        log.warning("[USTA] Error obteniendo %s %s: %s", codigo, fecha, exc)
        return []


if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.INFO)
    HOY = date.today().isoformat()
    for cod in ["YON", "HOO", "HAR", "SCI"]:
        carreras = get_entries(HOY, cod)
        print(f"\n{cod}: {len(carreras)} carreras")
        for c in carreras[:2]:
            print(f"  C{c['numero_carrera']} {c['hora']} {c['distancia']} [{c['superficie']}]: {len(c['caballos'])} caballos")
            for cab in c['caballos'][:3]:
                print(f"    PP{cab['numero']} {cab['nombre']}")
