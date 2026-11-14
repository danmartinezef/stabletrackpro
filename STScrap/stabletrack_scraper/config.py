import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ── Hipódromos activos ───────────────────────────────────────────────────────
LISTA_HIPODROMOS = [
    # USA — Tier 1 (major meets)
    "GP",  "CD",  "SA",  "BEL", "SAR", "AQU", "KEE", "DMR", "PIM", "FG",
    "TAM", "DEL", "PRX", "PEN", "LRL", "MTH", "OP",
    # USA — regionales activos
    "AJX", "ALB", "ARP", "AZD", "ATC", "BAT", "BAQ",
    "BTP", "BUF", "BUT", "CAL", "CFD", "CMR", "CBY", "CT",  "CNL",
    "COL", "DED", "DOV", "ELP", "EMD", "EMM", "EVD",
    "FMT", "FAN", "FAR", "FER", "FL",  "FON", "FRE", "FNO", "GPW",
    "HAR", "HAW", "HIA", "HOO", "IND", "KD",
    "LS",  "LRC", "LAD", "MVR", "MED", "MNR", "NP",  "OAK",
    "PBI", "PLR", "PLN", "POC", "PRM",
    "PID", "RP",  "RET", "RUI", "SAC", "SF",  "SR",  "SH",  "SDY", "SUN",
    "TDN", "TIM", "TUP", "WRO", "YON", "ZIA", "WHE", "TRI",
    # Canadá
    "WO",  "FE",  "HAS", "ASD", "CML", "MOH", "GEO",
    # Harness USA activos (OTB/TVG)
    "MNT", "OGR", "PGR", "RNA", "SCI", "SGH",
    # Harness USA nuevos
    "MMA", "NFL", "MEA", "OCD", "TGD",
]

NOMBRE_HIPODROMOS = {
    "GP":   "Gulfstream Park",
    "CD":   "Churchill Downs",
    "SA":   "Santa Anita Park",
    "BEL":  "Belmont Park",
    "SAR":  "Saratoga",
    "AJX":  "Ajax Downs",
    "ALB":  "Albuquerque Downs",
    "AQU":  "Aqueduct",
    "ARP":  "Arapahoe Park",
    "AZD":  "Arizona Downs",
    "ATC":  "Atokad Downs",
    "BAR":  "Barretts",
    "BAT":  "Batavia Downs",
    "BAQ":  "Balmoral Park",
    "BTP":  "Belterra Park",
    "BUF":  "Buffalo Raceway",
    "BUT":  "Butte",
    "CAL":  "Cal Expo",
    "CFD":  "Central Fair Downs",
    "CMR":  "Camarero",
    "CBY":  "Canterbury Park",
    "CT":   "Charles Town Races",
    "CNL":  "Connell",
    "COL":  "Columbus",
    "DMR":  "Del Mar",
    "DEL":  "Delaware Park",
    "DED":  "Delta Downs",
    "DOV":  "Dover Downs",
    "ELP":  "El Paso",
    "EMD":  "Emerald Downs",
    "EMM":  "Emmett",
    "EVD":  "Evangeline Downs",
    "FG":   "Fair Grounds",
    "FMT":  "Fairmount Park",
    "FAN":  "Fanfaron",
    "FAR":  "Färjestad",        # Suecia (trote). No es Far Hills de EE.UU.: sus carreras son de 1640 y 2140 m
    "FER":  "Fernandina Beach",
    "FL":   "Finger Lakes",
    "FON":  "Fonner Park",
    "FRE":  "Fresno",
    "FNO":  "Fresno Fair",
    "GPW":  "Grand Prairie",
    "HAR":  "Harrington Raceway",
    "HAW":  "Hawthorne Race Course",
    "HIA":  "Hialeah Park",
    "HOO":  "Hoosier Park",
    "IND":  "Indiana Grand",
    "KEE":  "Keeneland",
    "KD":   "Kentucky Downs",
    "LRL":  "Laurel Park",
    "LS":   "Lone Star Park",
    "LRC":  "Los Alamitos",
    "LAD":  "Louisiana Downs",
    "MVR":  "Mahoning Valley",
    "MTH":  "Monmouth Park",
    "MED":  "Meadowlands",
    "MNR":  "Mountaineer Park",
    "NP":   "Northlands Park",
    "OAK":  "Oakland Park",
    "OP":   "Oaklawn Park",
    "PBI":  "Palm Beach International",
    "PRX":  "Parx Racing",
    "PEN":  "Penn National",
    "PIM":  "Pimlico",
    "PLR":  "Pleasanton",
    "PLN":  "Plains",
    "POC":  "Pocono Downs",
    "PRM":  "Prairie Meadows",
    "PID":  "Presque Isle Downs",
    "RP":   "Remington Park",
    "RET":  "Retama Park",
    "RUI":  "Ruidoso Downs",
    "SAC":  "Sacramento",
    "SF":   "San Francisco",
    "SR":   "Santa Rosa",
    "SH":   "Sam Houston Race Park",
    "SDY":  "Sunray Park",
    "SUN":  "Sunland Park",
    "TAM":  "Tampa Bay Downs",
    "TDN":  "Thistledown",
    "TIM":  "Timonium",
    "TUP":  "Turf Paradise",
    "WHE":  "Wheeling Island",
    "WRO":  "Will Rogers Downs",
    "YON":  "Yonkers Raceway",
    "ZIA":  "Zia Park",
    "TRI":  "Turfway Park",
    # Canadá
    "WO":   "Woodbine",
    "FE":   "Fort Erie",
    "HAS":  "Hastings Racecourse",
    "ASD":  "Assiniboia Downs",
    "CML":  "Century Mile",
    "MOH":  "Mohawk Park",
    "GEO":  "Georgian Downs",
    # Harness USA activos
    "MNT":  "Monticello Raceway",
    "OGR":  "Oak Grove Racing",
    "PGR":  "Plainridge Park",
    "RNA":  "Running Aces",
    "SCI":  "Scioto Downs",
    "SGH":  "Saratoga Harness",
    # Harness USA nuevos
    "MMA":  "The Meadows",
    "NFL":  "Northfield Park",
    "MEA":  "Meadowlands",
    "OCD":  "Ocean Downs",
    "TGD":  "Tioga Downs",
}

# ── Zona horaria por hipódromo (IANA) ────────────────────────────────────────
# Las horas que HRN publica están en la zona local de la pista.
# El scraper convierte esas horas a la hora local del sistema antes de guardar.
TIMEZONE_HIPODROMOS: dict[str, str] = {
    # Eastern (ET) — UTC-5 invierno / UTC-4 verano (EDT)
    "GP":   "America/New_York",
    "BEL":  "America/New_York",
    "SAR":  "America/New_York",
    "AQU":  "America/New_York",
    "LRL":  "America/New_York",
    "PIM":  "America/New_York",
    "TIM":  "America/New_York",
    "DEL":  "America/New_York",
    "MTH":  "America/New_York",
    "PHA":  "America/New_York",
    "PRX":  "America/New_York",
    "PEN":  "America/New_York",
    "PID":  "America/New_York",
    "MNR":  "America/New_York",
    "TDN":  "America/New_York",
    "MVR":  "America/New_York",
    "BTP":  "America/New_York",
    "CT":   "America/New_York",
    "CNL":  "America/New_York",
    "YON":  "America/New_York",
    "MED":  "America/New_York",
    "FAR":  "Europe/Stockholm",
    "FL":   "America/New_York",
    "BUF":  "America/New_York",
    "POC":  "America/New_York",
    "DOV":  "America/New_York",
    "HAR":  "America/New_York",
    "WHE":  "America/New_York",
    "HIA":  "America/New_York",
    "TAM":  "America/New_York",
    "FER":  "America/New_York",
    "PBI":  "America/New_York",
    # Eastern (KY/OH/IN) — misma zona que New York
    "CD":   "America/New_York",  # Churchill Downs, Louisville KY
    "KEE":  "America/New_York",  # Keeneland, Lexington KY
    "KD":   "America/New_York",  # Kentucky Downs, Franklin KY
    "TRI":  "America/New_York",  # Thistledown, North Randall OH
    "HOL":  "America/Indiana/Indianapolis",  # Hoosier Park, Anderson IN
    "HOO":  "America/Indiana/Indianapolis",  # Indiana Grand, Shelbyville IN
    "IND":  "America/Indiana/Indianapolis",  # Indiana Downs
    # Central (CT) — UTC-6 invierno / UTC-5 verano (CDT)
    "HAW":  "America/Chicago",
    "FG":   "America/Chicago",
    "EVD":  "America/Chicago",
    "DED":  "America/Chicago",
    "LAD":  "America/Chicago",
    "LS":   "America/Chicago",
    "SH":   "America/Chicago",
    "RET":  "America/Chicago",
    "OAK":  "America/Chicago",
    "OP":   "America/Chicago",    # Oaklawn Park, Hot Springs AR
    "FMT":  "America/Chicago",
    "PRM":  "America/Chicago",
    "WO":   "America/Toronto",   # Woodbine, Ontario → Eastern
    "CBY":  "America/Chicago",
    "RP":   "America/Chicago",
    "WRO":  "America/Chicago",
    "GPW":  "America/Chicago",
    "COL":  "America/Chicago",
    "FON":  "America/Chicago",
    "ATC":  "America/Chicago",
    "BAT":  "America/New_York",  # Buffalo area → Eastern
    "CMR":  "America/Puerto_Rico",  # Puerto Rico → AST (UTC-4, sin cambio de hora)
    # Mountain (MT) — UTC-7 invierno / UTC-6 verano (MDT)
    "TUP":  "America/Phoenix",    # Arizona no usa DST
    "SUN":  "America/Denver",
    "ELP":  "America/Denver",
    "RUI":  "America/Denver",
    "ZIA":  "America/Denver",
    "ALB":  "America/Denver",
    "ARP":  "America/Denver",
    "AZD":  "America/Phoenix",
    "SDY":  "America/Denver",
    "BUT":  "America/Denver",
    "PLN":  "America/Denver",
    "CFD":  "America/Denver",
    "EMM":  "America/Denver",
    # Pacific (PT) — UTC-8 invierno / UTC-7 verano (PDT)
    "SA":   "America/Los_Angeles",
    "DMR":  "America/Los_Angeles",
    "LRC":  "America/Los_Angeles",
    "EMD":  "America/Los_Angeles",
    "PLR":  "America/Los_Angeles",
    "FRE":  "America/Los_Angeles",
    "FNO":  "America/Los_Angeles",
    "CAL":  "America/Los_Angeles",
    "SAC":  "America/Los_Angeles",
    "SR":   "America/Los_Angeles",
    "SF":   "America/Los_Angeles",
    "GG":   "America/Los_Angeles",
    # Canada
    "AJX":  "America/Toronto",    # Ontario → Eastern
    "WO":   "America/Toronto",    # Woodbine, Ontario
    "FE":   "America/Toronto",    # Fort Erie, Ontario
    "MOH":  "America/Toronto",    # Mohawk Park, Ontario
    "GEO":  "America/Toronto",    # Georgian Downs, Ontario
    "HAS":  "America/Vancouver",  # Hastings, BC → Pacific
    "ASD":  "America/Winnipeg",   # Assiniboia Downs, Manitoba → Central
    "CML":  "America/Edmonton",   # Century Mile, Alberta → Mountain
    "NP":   "America/Edmonton",   # Northlands Park, Alberta
    # Harness USA
    "MNT":  "America/New_York",   # Monticello Raceway, NY
    "OGR":  "America/Chicago",    # Oak Grove Racing, KY
    "PGR":  "America/New_York",   # Plainridge Park, MA
    "RNA":  "America/Chicago",    # Running Aces, MN
    "SCI":  "America/New_York",   # Scioto Downs, OH
    "SGH":  "America/New_York",   # Saratoga Harness, NY
    # Harness USA nuevos
    "MMA":  "America/New_York",   # The Meadows, PA
    "NFL":  "America/New_York",   # Northfield Park, OH
    "MEA":  "America/New_York",   # Meadowlands, NJ
    "OCD":  "America/New_York",   # Ocean Downs, MD
    "TGD":  "America/New_York",   # Tioga Downs, NY
    # Otros / sin confirmación → Eastern por defecto
    "BAR":  "America/New_York",
    "BAQ":  "America/Chicago",
    "FAN":  "America/New_York",
}

# ── Scraping ──────────────────────────────────────────────────────────────────
DELAY_ENTRE_PETICIONES = 2.5   # seg entre hipódromos (reducido para 109 tracks)
DELAY_LOTE             = 10    # seg de pausa cada 15 hipódromos

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)

# ── Base de datos — apunta a StableTrack Pro (producción) ────────────────────
# La carpeta del programa son DOS niveles arriba: desde el 5 sep 2026 STScrap/
# vive DENTRO de stabletrack/, no al lado. Ya no depende de como se llame esa
# carpeta -- subir dos niveles da siempre con el programa.
DB_PATH_STABLETRACK = os.path.normpath(os.path.join(
    BASE_DIR, "..", "..", "stabletrack.db"))
DB_PATH_LOCAL       = os.path.join(BASE_DIR, "stabletrack.db")
DB_NAME             = DB_PATH_STABLETRACK

# ── Logs ──────────────────────────────────────────────────────────────────────
LOGS_DIR        = os.path.join(BASE_DIR, "logs")
LOG_SCRATCHES   = os.path.join(LOGS_DIR, "scratches_log.txt")
LOG_ORQUESTADOR = os.path.join(LOGS_DIR, "orquestador.log")
LOG_MICROPULSO  = os.path.join(LOGS_DIR, "micro_pulso.log")

# ── Directorio de datos JSON ──────────────────────────────────────────────────
DATA_DIR = os.path.join(BASE_DIR, "data")

# Crear directorios si no existen
os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)


# ── La zona horaria de una pista, POR REGLA ───────────────────────────────────
#
# `TIMEZONE_HIPODROMOS` es una lista escrita a mano: 108 pistas. En la base hay
# 265 con carreras del ultimo mes, asi que 218 caian al respaldo —hora de NUEVA
# YORK— sin que nadie lo viera. Para una de Australia eso son CATORCE HORAS de
# error, y para una sueca ocho.
#
# Hoy no muerde porque TVG manda el instante ya hecho y este calculo casi no se
# usa; el dia que TVG falle, si. Y ampliar la lista a mano solo cambia el numero:
# la siguiente pista nueva vuelve a caer en Nueva York.
#
# Danny (17 sep 2026), sobre otra lista escrita a mano: "en vez de leer las
# disponibles y agregarlas, supones desde una lista de otro dia".
#
# Asi que se decide por regla, en tres escalones:
#   1. la pista esta en la lista de siempre  -> esa, exacta
#   2. si no, la del PAIS que trae la fuente -> buena para los paises de una
#      sola zona (casi todos), y para los de varias una MUCHO mejor que Nueva
#      York: en Australia el error pasa de 14 horas a 2 como mucho
#   3. si no se sabe el pais                 -> Nueva York, y se avisa
#
# Los paises de varias zonas (USA, Canada, Australia, Brasil) llevan la de su
# zona de carreras principal; las pistas concretas que importan ya estan arriba
# con su zona exacta, y se les puede seguir agregando.
ZONA_POR_PAIS: dict[str, str] = {
    "USA": "America/New_York",      "US":  "America/New_York",
    "CA":  "America/Toronto",       "CAN": "America/Toronto",
    "AU":  "Australia/Sydney",      "AUS": "Australia/Sydney",
    "NZ":  "Pacific/Auckland",      "NZL": "Pacific/Auckland",
    "GB":  "Europe/London",         "UK":  "Europe/London",
    "IE":  "Europe/Dublin",         "IRE": "Europe/Dublin",
    "FR":  "Europe/Paris",          "FRA": "Europe/Paris",
    "SE":  "Europe/Stockholm",      "SWE": "Europe/Stockholm",
    "NO":  "Europe/Oslo",           "DK":  "Europe/Copenhagen",
    "FI":  "Europe/Helsinki",       "DE":  "Europe/Berlin",
    "IT":  "Europe/Rome",           "ES":  "Europe/Madrid",
    "JP":  "Asia/Tokyo",            "JPN": "Asia/Tokyo",
    "KR":  "Asia/Seoul",            "HK":  "Asia/Hong_Kong",
    "SG":  "Asia/Singapore",        "MY":  "Asia/Kuala_Lumpur",
    "IN":  "Asia/Kolkata",          "AE":  "Asia/Dubai",
    "BH":  "Asia/Bahrain",
    "ZA":  "Africa/Johannesburg",   "SAF": "Africa/Johannesburg",
    "MU":  "Indian/Mauritius",      "TR":  "Europe/Istanbul",
    "AR":  "America/Argentina/Buenos_Aires",
    "CL":  "America/Santiago",      "UY":  "America/Montevideo",
    "BR":  "America/Sao_Paulo",     "PE":  "America/Lima",
    "MX":  "America/Mexico_City",   "PA":  "America/Panama",
    "VE":  "America/Caracas",       "CO":  "America/Bogota",
    "PR":  "America/Puerto_Rico",   "JM":  "America/Jamaica",
    "DO":  "America/Santo_Domingo",
}

# Las que la fuente manda SIN PAIS y por tanto no puede resolver la regla. Son
# pistas identificadas a mano porque no hay de donde sacarlo: aca la lista si es
# el sitio correcto, y son nueve, no doscientas.
TIMEZONE_HIPODROMOS.update({
    "CHS": "America/New_York",      # Harrah's Philadelphia, Pensilvania
    "VER": "America/New_York",      # Vernon Downs, Nueva York
    "TRV": "America/Toronto",       # Hippodrome 3R, Trois-Rivieres (Quebec)
    "GRV": "America/Toronto",       # Grand River, Ontario
    "CND": "America/Edmonton",      # Century Downs, Calgary (Alberta)
    "CNM": "America/Edmonton",      # Century Mile, Edmonton (Alberta)
    "SKB": "Asia/Seoul",            # Korea Busan
    "SK3": "Asia/Seoul",            # Korea Seoul
    "WBS": "America/Toronto",       # Woodbine Mohawk Park, Ontario
    # "SX5" (Cross Country Pick 5) NO es una pista: es una apuesta que
    # cruza varios hipodromos. No tiene hora local propia y no debe
    # tenerla; queda con la de por defecto a proposito.
})

ZONA_POR_DEFECTO = "America/New_York"


def zona_de_pista(codigo: str, pais: str = "") -> tuple[str, str]:
    """(zona horaria, de donde salio) para esa pista.

    El segundo valor dice cual de los tres escalones se uso —"lista", "pais" o
    "defecto"— para poder avisarlo sin tener que adivinar despues.
    """
    z = TIMEZONE_HIPODROMOS.get((codigo or "").strip().upper())
    if z:
        return z, "lista"
    z = ZONA_POR_PAIS.get((pais or "").strip().upper())
    if z:
        return z, "pais"
    return ZONA_POR_DEFECTO, "defecto"
