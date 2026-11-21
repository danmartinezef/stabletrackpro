"""
Daemon de resultados — reemplaza el Task Scheduler de micro_pulso.

Estrategia:
  1. Cada 10 segundos consulta TVG para el status en vivo de TODAS las carreras.
  2. En cuanto una carrera pasa a RO (Race Official), la busca inmediatamente.
  3. Para tracks sin TVG (IND, PRX, etc.) hace polling de OTB cada 20 seg
     cuando hay carreras que ya deberían haber terminado.
  4. Scratches: cada 3 minutos (no cambian tan rápido).

Correr como proceso permanente:
  python daemon_resultados.py

Para instalar como servicio Windows ver abajo.
"""

import logging
import logging.handlers
import os
import sqlite3
import sys
import time
import threading
import json
from datetime import date, datetime, timedelta, timezone

import scraper_racingpost
import scraper_oddschecker

# EL EMPATE, DE UN SOLO SITIO (ver empates.py, en la raiz del proyecto).
_APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    if _APP_DIR not in sys.path:
        sys.path.insert(0, _APP_DIR)
    import empates as _empates
except Exception:
    _empates = None
import time as _time
from pathlib import Path

# La carpeta del programa son DOS niveles arriba: desde el 5 sep 2026
# STScrap/ vive DENTRO de stabletrack/, no al lado. Ya no depende de como
# se llame esa carpeta -- subir dos niveles da siempre con el programa.
_APP_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", ".."))

MULTI_FUENTE_PATH = os.path.join(_APP_DIR, "multi_fuente_off.json")

# Heartbeat de salud: la app (StableTrackPro) revisa este archivo. Si queda RANCIO
# (el hilo de status TVG dejó de latir), asume que el daemon se colgó y lo REINICIA
# — no basta con que el proceso exista, un hilo trabado en una llamada de red sigue
# "vivo". Debe apuntar a la MISMA carpeta que lee la app.
HB_PATH = os.path.join(_APP_DIR, "resultados_daemon.hb")

# Latido COMPARTIDO de TVG, para StableTrackPro.
#
# Este daemon corre SIEMPRE; los perfiles no. Solo Cajero y Dueño sondean TVG, así
# que con el Superadmin abierto solo —que es como se trabaja— nadie sabía si TVG
# vivía y la pantalla lo daba por caído con TVG perfecto.
#
# OJO con la diferencia: HB_PATH de arriba se escribe al EMPEZAR cada vuelta, viva
# o no TVG; sirve para saber si el hilo se colgó. Este otro se escribe SOLO tras un
# HTTP 200 de verdad, así que un latido fresco significa "TVG contestó". Nunca
# puede producir un verde mentiroso, que es el error que importa evitar.
TVG_POLL_HB = os.path.join(_APP_DIR, "tvg_poll.hb")


def _latido():
    """Marca 'estoy produciendo resultados' (se llama en cada ciclo del hilo TVG)."""
    try:
        Path(HB_PATH).write_text(str(time.time()), encoding="utf-8")
    except Exception:
        pass


try:
    from zoneinfo import ZoneInfo
    _TZ_BOGOTA = ZoneInfo("America/Bogota")
except Exception:
    _TZ_BOGOTA = None  # En Windows puede faltar tzdata: pip install tzdata


def _ahora_bogota() -> datetime:
    """Hora actual en Bogotá — se usa SOLO para decisiones de "qué día es hoy"
    (referencia estable). NO se usa para decidir si una carrera ya corrió."""
    if _TZ_BOGOTA is not None:
        return datetime.now(_TZ_BOGOTA).replace(tzinfo=None)
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5)


def _hoy_bogota() -> str:
    return _ahora_bogota().date().isoformat()


def _pais_de_pista(codigo: str, _cache={}) -> str:
    """El pais de esa pista, de la base. Se guarda en memoria: se pregunta una
    vez por pista."""
    cod = (codigo or "").strip().upper()
    if cod in _cache:
        return _cache[cod]
    pais = ""
    try:
        _c = sqlite3.connect(DB_NAME, timeout=10)
        _f = _c.execute("SELECT pais FROM hipodromos WHERE codigo = ?", (cod,)).fetchone()
        _c.close()
        pais = (_f[0] if _f else "") or ""
    except Exception:
        pais = ""
    _cache[cod] = pais
    return pais


def _hora_track_a_utc(fecha: str, hora_str: str, codigo: str) -> datetime | None:
    """
    Convierte fecha+hora (hora LOCAL real del track, según TIMEZONE_HIPODROMOS
    en config.py) a un datetime UTC real, usando zoneinfo — maneja horario de
    verano automáticamente, sin aproximaciones manuales.
    """
    if not hora_str:
        return None
    hora_str = hora_str.strip()
    dt_naive = None
    for fmt in ("%Y-%m-%d %I:%M %p", "%Y-%m-%d %H:%M"):
        try:
            dt_naive = datetime.strptime(f"{fecha} {hora_str}", fmt)
            break
        except ValueError:
            continue
    if dt_naive is None:
        return None
    # La misma regla que el orquestador: lista, pais, y Nueva York como
    # ultimo recurso. Ver `zona_de_pista` en config.py.
    tz_nombre, _ = zona_de_pista(codigo, _pais_de_pista(codigo))
    try:
        tz_track = ZoneInfo(tz_nombre)
    except Exception:
        tz_track = ZoneInfo("America/New_York")
    return dt_naive.replace(tzinfo=tz_track).astimezone(timezone.utc)


from pathlib import Path

import requests

import scraper_hrn as hrn
import scraper_harness as harness
from config import DB_NAME, LOG_MICROPULSO, LOG_SCRATCHES, LISTA_HIPODROMOS, TIMEZONE_HIPODROMOS, zona_de_pista
from micro_pulso import (
    _guardar_pago_carrera,
    _actualizar_tickets,
    _init_pagos_table,
    ejecutar_pulso as _ejecutar_scratches,
)

# ── Logging ───────────────────────────────────────────────────────────────────

def _setup_log():
    # Log permanente a resultados_daemon.log (rotativo), en la carpeta logs/.
    # Requisito: el daemon corre oculto (pythonw / .bat sin consola), así que los
    # errores solo son visibles si van a un archivo.
    log_path = Path(LOG_MICROPULSO).parent / "resultados_daemon.log"
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    logger = logging.getLogger("daemon")
    logger.setLevel(logging.DEBUG)
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    ch.stream = open(sys.stdout.fileno(), mode='w', encoding='utf-8', buffering=1, closefd=False) if hasattr(sys.stdout, 'fileno') else sys.stdout
    logger.addHandler(ch)
    fh = logging.handlers.RotatingFileHandler(str(log_path), maxBytes=10*1024*1024, backupCount=5, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    return logger

log = _setup_log()

# ── Config ────────────────────────────────────────────────────────────────────

TVG_GQL  = "https://api.tvg.com/cosmo/v1/graphql"
TVG_HDR  = {"Content-Type": "application/json", "Accept": "application/json",
            "Origin": "https://www.tvg.com", "Referer": "https://www.tvg.com/",
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/125.0.0.0 Safari/537.36")}

TVG_STATUS_Q = """
{
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number mtp postTime
    status { code name }
    track { code }
    results {
      runners { biNumber runnerName finishPosition winPayoff placePayoff showPayoff }
      payoffs {
        wagerAmount
        wagerType { code name }
        selections { payoutAmount selection }
      }
    }
    bettingInterests {
      biNumber
      runners { horseName scratched }
      currentOdds { numerator denominator }
    }
  }
}
"""

INTERVALO_TVG_STATUS  = 10    # seg — poll status en vivo
INTERVALO_OTB_POLL    = 20    # seg — poll resultados OTB para tracks sin TVG
INTERVALO_SCRATCHES   = 180   # seg — scratches cada 3 min
INTERVALO_PASADOS     = 300   # seg — revisar tickets de días anteriores cada 5 min

# TVG usa sus propios códigos; este mapa traduce a los nuestros (DB/config)
TVG_A_NUESTRO: dict[str, str] = {
    "PHI": "PRX",   # Parx Racing
    "FP":  "FMT",   # Fairmount Park
    "ASN": "ASD",   # Assiniboia Downs
    "IJN": "IND",   # Horseshoe Indianapolis (antes Indiana Grand)
    "GEO": "GEO",   # Georgian Downs
    "MR":  "MNT",   # Monticello Raceway
    "OGM": "OGR",   # Oak Grove Racing
    "PRC": "PGR",   # Plainridge Park
    "RUN": "RNA",   # Running Aces
    "SCD": "SCI",   # Scioto Downs
    "STG": "SGH",   # Saratoga Harness
    # Nuevos tracks harness
    "MMA": "MMA",   # The Meadows, PA
    "NFL": "NFL",   # Northfield Park, OH
    "NFL2":"NFL",   # alias alternativo TVG
    "OCD": "OCD",   # Ocean Downs, MD
    "TGD": "TGD",   # Tioga Downs, NY
    "MEA": "MEA",   # Meadowlands, NJ
    "M":   "MEA",   # alias TVG Meadowlands
    "DED": "DED",   # Delta Downs
    "HOO": "HOO",   # Hoosier Park
    "WBS": "WBS",   # Woodbine Standardbred (Mohawk Park)
    "YON": "YON",   # Yonkers Raceway
    "CHT": "CT",    # Charles Town Races (TVG=CHT, nosotros=CT)
    "RD":  "BTP",   # Belterra Park (TVG=RD, nosotros=BTP)
    "CHS": "CHS",   # Harrah's Philadelphia
    "ABQ": "ALB",   # Albuquerque Downs (TVG=ABQ, nosotros=ALB)
}

# Tracks que TVG NO cubre en vivo → Equibase/OTB como fuente de resultado
TVG_SIN_COBERTURA: set[str] = {
    # Tracks originales
    "ARP",  # Arapahoe Park
    "CMR",  # Camarero (Puerto Rico)
    "SGH",  # Saratoga Harness (TVG usa STG pero sin resultados útiles)
    "LS",   # Lone Star Park
    "CML",  # Century Mile (Canadá)
    # Grandes pistas thoroughbred — confirmado NO aparecen en la API pública de TVG
    "BEL",  # Belmont at the Big A
    "GP",   # Gulfstream Park
    "CD",   # Churchill Downs
    "LRL",  # Laurel Park
    "MTH",  # Monmouth Park
    "SAR",  # Saratoga (thoroughbred)
    "AQU",  # Aqueduct
    "KEE",  # Keeneland
    "SA",   # Santa Anita
    "DMR",  # Del Mar
    "TAM",  # Tampa Bay Downs
    "CBY",  # Canterbury Park
    "HAW",  # Hawthorne Race Course
    "FG",   # Fair Grounds
    "PRM",  # Prairie Meadows
    "EMD",  # Emerald Downs
    "LRC",  # Los Alamitos Race Course
    "WO",   # Woodbine (thoroughbred; WBS=standardbred sí está en TVG)
    "CNL",  # Colonial Downs
    "ABQ",  # Albuquerque Downs. OJO: aqui decia "ALB", que es el codigo al que
            # TVG lo traduce — pero en NUESTRA base el hipodromo esta guardado
            # como ABQ. Este conjunto se compara contra el codigo de la base, asi
            # que "ALB" no coincidia con nada: la linea llevaba meses sin hacer
            # nada. 89 carreras sin dividendos desde el 6 sep. Lo caza ahora
            # auditoria_cobertura_fuentes.py.
    "LAD",  # Louisiana Downs
    "RET",  # Retama Park
    "FMT",  # Fairmount Park (TVG tiene mapeo FP→FMT pero no devuelve datos)
    "PGR",  # Plainridge Park (TVG tiene mapeo PRC→PGR pero no devuelve datos)
    "POC",  # Pocono Downs
    "FE",   # Fort Erie
    "FNO",  # Fonner Park
    "ZIA",  # Zia Park
    "TUP",  # Turf Paradise
    "SUN",  # Sunland Park
    "RUI",  # Ruidoso Downs
}

# ── Estado global ─────────────────────────────────────────────────────────────

# Carreras ya procesadas en esta sesión (id_carrera DB)
_ya_procesadas: set[int] = set()
# Cuando se vio OFICIAL cada carrera y cuando se repaso por ultima vez: se
# vuelve a leer cada minuto durante 40 para completar pagos que lleguen tarde.
_ro_visto: dict = {}
_ro_repaso: dict = {}
_lock = threading.Lock()

# Status TVG más reciente: track_code -> set(numero_carrera) en RO/IC
_tvg_ro: dict[str, set] = {}

# Disponibilidad TVG: timestamp del último poll exitoso
_tvg_ultimo_ok: float = 0.0

def _tvg_esta_caido() -> bool:
    """True si TVG no responde hace más de 60 segundos."""
    import time as _t
    return _tvg_ultimo_ok > 0 and (_t.monotonic() - _tvg_ultimo_ok) > 60

# Tracks ya intentados cargar hoy (para no re-scrapear si HRN no tiene datos)
_scrape_intentado: set[str] = set()

# ── Helpers DB ───────────────────────────────────────────────────────────────

def _get_conn():
    conn = sqlite3.connect(DB_NAME, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    _init_pagos_table(conn)
    return conn


def _scrape_track_hoy(codigo: str, fecha: str):
    """
    Si TVG muestra un track activo que no está en DB hoy, lo scrapea de HRN.
    Solo se intenta una vez por track por día (_scrape_intentado).
    """
    with _lock:
        if codigo in _scrape_intentado:
            return
        _scrape_intentado.add(codigo)

    log.info("[LAZY] %s activo en TVG pero sin entries en DB — cargando desde HRN...", codigo)
    try:
        import orquestador as orq
        conn = sqlite3.connect(DB_NAME, timeout=15)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        orq.init_db(conn)

        hip = conn.execute("SELECT id, nombre FROM hipodromos WHERE codigo=?", (codigo,)).fetchone()
        if not hip:
            log.warning("[LAZY] %s no en hipodromos DB", codigo)
            conn.close()
            return

        carreras = hrn.get_entries(fecha, codigo)
        if not carreras and codigo in harness.NUESTRO_A_USTA:
            log.info("[LAZY] HRN sin entries de %s, probando USTA harness...", codigo)
            carreras = harness.get_entries(fecha, codigo)
        if not carreras:
            log.info("[LAZY] Sin entries de %s para %s en ninguna fuente", codigo, fecha)
            conn.close()
            return

        id_hip = hip["id"]
        n_carreras = n_caballos = 0
        for car in carreras:
            id_car = orq._upsert_carrera(
                conn, id_hip, fecha,
                car.get("numero_carrera", 0),
                car.get("hora", ""),
                car.get("distancia", ""),
                car.get("superficie", ""),
            )
            for cab in car.get("caballos", []):
                orq._upsert_participante(conn, id_car, cab)
                n_caballos += 1
            n_carreras += 1
        conn.commit()
        conn.close()
        log.info("[LAZY] %s: %d carreras / %d caballos cargados", codigo, n_carreras, n_caballos)
    except Exception as exc:
        log.warning("[LAZY] Error scrapeando %s: %s", codigo, exc)


def _instante_utc(hora_utc, fecha="", hora="", codigo=""):
    """El instante en que corre una carrera. MANDA `hora_utc`.

    `hora` es la caratula y desde el 19 sep 2026 va en hora de COLOMBIA. Pasarla
    por `_hora_track_a_utc` —que la lee como hora del reloj de la PISTA— da un
    instante corrido: una hora para las de la costa este, muchas mas para las de
    Australia. Eso hacia que carreras ya corridas se dieran por futuras y no se
    les pidiera nunca el resultado (19 de cada 60 de la cola, el 20 sep 2026).

    `hora_utc` no tiene esa ambiguedad. La cuenta vieja queda solo para las filas
    que no lo tengan guardado.
    """
    if hora_utc:
        try:
            i = datetime.fromisoformat(str(hora_utc).strip().replace("Z", "+00:00"))
            return i if i.tzinfo else i.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    if fecha and hora:
        return _hora_track_a_utc(fecha, hora, codigo)
    return None


def _carreras_pendientes_hoy(conn, fecha: str) -> list:
    """Carreras de hoy sin resultado todavía, ordenadas por hora."""
    ahora_utc = datetime.now(timezone.utc)
    rows = conn.execute("""
        SELECT c.id, h.codigo, h.nombre, c.numero, c.hora, c.hora_utc
          FROM carreras c
          JOIN hipodromos h ON c.id_hipodromo = h.id
         WHERE c.fecha = ?
           AND c.id NOT IN (SELECT id_carrera FROM pagos_carrera WHERE ganador_num != '')
         ORDER BY c.hora_utc
    """, (fecha,)).fetchall()
    resultado = []
    for r in rows:
        # EL INSTANTE, SI LO HAY. `hora` es una caratula y desde el 19 sep 2026
        # va en hora de COLOMBIA (antes, segun la fuente, podia ir en la del
        # track). Interpretarla como hora de la pista daria un instante corrido
        # —una hora para las de la costa este— y esta carrera no se miraria hasta
        # una hora mas tarde de lo debido. `hora_utc` no tiene esa ambiguedad.
        hora_dt_utc = None
        _hu = (r["hora_utc"] or "").strip() if "hora_utc" in r.keys() else ""
        if _hu:
            try:
                hora_dt_utc = datetime.fromisoformat(_hu.replace("Z", "+00:00"))
                if hora_dt_utc.tzinfo is None:
                    hora_dt_utc = hora_dt_utc.replace(tzinfo=timezone.utc)
            except Exception:
                hora_dt_utc = None
        if hora_dt_utc is None:
            hora_str = r["hora"] or "00:00"
            hora_dt_utc = _hora_track_a_utc(fecha, hora_str, r["codigo"])
        # Solo carreras que ya deberían haber terminado (>= hora real del track)
        if hora_dt_utc is not None and hora_dt_utc <= ahora_utc:
            resultado.append(dict(r))
    return resultado


def _procesar_carrera(conn, id_car: int, codigo: str, num_car: int, fecha: str,
                      resultados_cache: dict) -> bool:
    """Busca resultado de una carrera y lo guarda. Devuelve True si fue nuevo."""
    # Guardia: no guardar resultados para carreras que aún no han corrido.
    # Equibase a veces retorna datos de reuniones anteriores con fecha de hoy.
    #
    # EL INSTANTE ES `hora_utc`, NO `hora`. Esto leia `hora` y la pasaba por
    # `_hora_track_a_utc`, que la interpreta como hora del RELOJ DE LA PISTA.
    # Desde el 19 sep `hora` es la caratula en hora de Colombia —se unifico
    # justo para que las dos no discreparan—, asi que la cuenta salia corrida y
    # la guardia daba por FUTURAS carreras que ya habian corrido: medido el 20
    # sep, 19 de cada 60 de la cola de recuperacion. A esas ni se les pedia el
    # resultado. Es el mismo error que ya habia mordido en
    # `_carreras_pendientes_hoy`; aqui quedo vivo.
    hora_row = conn.execute("SELECT hora, hora_utc FROM carreras WHERE id=?",
                            (id_car,)).fetchone()
    if hora_row:
        hora_dt_utc = None
        _hu = _col(hora_row, "hora_utc")
        if _hu:
            try:
                hora_dt_utc = datetime.fromisoformat(str(_hu).replace("Z", "+00:00"))
                if hora_dt_utc.tzinfo is None:
                    hora_dt_utc = hora_dt_utc.replace(tzinfo=timezone.utc)
            except Exception:
                hora_dt_utc = None
        if hora_dt_utc is None:
            # Sin instante guardado: la cuenta de siempre, con la hora de la pista.
            hora_str = (hora_row["hora"] if isinstance(hora_row, dict) else hora_row[0]) or "00:00"
            hora_dt_utc = _hora_track_a_utc(fecha, hora_str, codigo)
        if hora_dt_utc is not None and hora_dt_utc > datetime.now(timezone.utc):
            return False  # Carrera aún no ha corrido — ignorar resultados anticipados

    with _lock:
        ya_procesada = id_car in _ya_procesadas

    if ya_procesada:
        # Resultado ya guardado, pero puede haber tickets emitidos después o con
        # carrera_id stale → llamar _actualizar_tickets con el resultado en DB.
        pago = conn.execute(
            "SELECT * FROM pagos_carrera WHERE id_carrera = ?", (id_car,)
        ).fetchone()
        if pago:
            res_cached = {
                "ganador_num":    pago["ganador_num"],
                "segundo_num":    pago["segundo_num"],
                "tercero_num":    pago["tercero_num"],
                "cuarto_num":     pago["cuarto_num"],
                "pago_win":       pago["pago_win"],
                "pago_place":     pago["pago_place"],
                "pago_show":      pago["pago_show"],
                "exacta_nums":    pago["exacta_nums"],
                "pago_exacta":    pago["pago_exacta"],
                "trifecta_nums":  pago["trifecta_nums"],
                "pago_trifecta":  pago["pago_trifecta"],
                "superfecta_nums": pago["superfecta_nums"],
                "pago_superfecta": pago["pago_superfecta"],
                "empate":          _col(pago, "empate"),
            }
            n = _actualizar_tickets(conn, id_car, res_cached, codigo, num_car, fecha)
            if n:
                log.info("  -> %d ticket(s) pendientes actualizados (resultado ya conocido) %s C%s",
                         n, codigo, num_car)
        return False

    if codigo not in resultados_cache:
        try:
            resultados_cache[codigo] = hrn.get_results(fecha, codigo)
            log.debug("[FETCH] %s %s: %d resultados", codigo, fecha, len(resultados_cache[codigo]))
        except Exception as exc:
            log.warning("[FETCH] Error %s: %s", codigo, exc)
            resultados_cache[codigo] = []

    res_list = resultados_cache.get(codigo, [])
    res = next((r for r in res_list if r["numero_carrera"] == num_car), None)
    if not res or not res.get("ganador_num"):
        return False
    # Si TVG la dio por suspendida (devolvio todo), otra fuente no le pone ganador.
    if _suspendida_por_tvg(codigo, num_car):
        return False
    # Y SI LA SUSPENDIO CUALQUIER OTRA FUENTE (Stake "Abandoned", NYRA cancelada,
    # TwinSpires, o a mano) tampoco se le pone una llegada SIN PAGOS. Danny (20 nov
    # 2026): "si Stake o NYRA la marcan como suspendida tambien es informacion
    # clave... fue gracias a Stake que supimos". Woodbine 3: Stake la paso a
    # Abandoned a las 14:16 y a las 15:15 este camino le guardo "gano el 4, win
    # $0". Con PAGOS de verdad si se guarda: es que corrio y la suspension era
    # falsa (Finger Lakes 2, 18 nov: Stake la marco y despues se corrio).
    if not float(res.get("pago_win") or 0) > 0 and _suspendida_por_alguna(conn, codigo, num_car):
        log.info("[SUSPENDIDA] %s C%s: llegada sin pagos de una carrera suspendida -> no se guarda",
                 codigo, num_car)
        return False

    if _guardar_pago_carrera(conn, id_car, res):
        log.info("RESULTADO %s C%s: ganador #%s win=$%.2f",
                 codigo, num_car, res["ganador_num"], res.get("pago_win", 0))

    n = _actualizar_tickets(conn, id_car, res, codigo, num_car, fecha)
    if n:
        log.info("  -> %d ticket(s) actualizados", n)

    with _lock:
        _ya_procesadas.add(id_car)
    return True


def _col(fila, nombre, por_defecto=""):
    """Una columna que puede no estar. `empate` se agrego el 17 sep 2026 y una
    base que no haya pasado por la migracion no la tiene: preguntar por ella con
    `fila["empate"]` reventaria el resolutor de tickets entero."""
    try:
        return fila[nombre]
    except Exception:
        return por_defecto


def _resultado_desde_tvg(race: dict) -> dict | None:
    """
    Extrae resultado completo desde un objeto race de TVG GraphQL.
    Incluye Win/Place/Show de runners y Exacta/Trifecta/Superfecta de payoffs.
    Devuelve None si la carrera no tiene resultado oficial aún.
    """
    res_tvg = race.get("results") or {}
    runners = res_tvg.get("runners") or []
    if not runners:
        return None

    ordered = sorted(runners, key=lambda r: r.get("finishPosition") or 99)
    g1 = next((r for r in ordered if r.get("finishPosition") == 1), None)
    if not g1 or not g1.get("biNumber"):
        return None

    def _bi(pos):
        return next((str(r.get("biNumber", "")) for r in ordered if r.get("finishPosition") == pos), "")

    # Parsear payoffs de exacta/trifecta/superfecta
    # TVG devuelve: wagerType.code = "EX"/"TR"/"SU", selections[0].selection = "4-2"
    exacta_nums = ""
    pago_exacta = 0.0
    trifecta_nums = ""
    pago_trifecta = 0.0
    superfecta_nums = ""
    pago_superfecta = 0.0

    # TVG MANDA "TR" Y "SU". Aca solo estaban "TRI" y "SFC"/"SF", asi que la
    # trifecta y la superfecta de TVG NUNCA se guardaban: desde el 20 oct 2026,
    # de 12.172 carreras solo 102 tenian trifecta. Danny (19 nov 2026): la
    # trifecta en caja de Parx 3 (CAJ001-0051) salio PERDEDOR por esto. Los
    # mismos codigos que ya usa el programa (_PAYOFF_CODES en StableTrackPro).
    _WAGER_MAP = {
        "EX":  "exacta",
        "EXA": "exacta",
        "EXACTA": "exacta",
        "TR":  "trifecta",
        "TRI": "trifecta",
        "TRIFECTA": "trifecta",
        "SU":  "superfecta",
        "SUP": "superfecta",
        "SUPER": "superfecta",
        "SFC": "superfecta",
        "SF":  "superfecta",
        "SUPERFECTA": "superfecta",
    }
    for pay in (res_tvg.get("payoffs") or []):
        wt_code = ((pay.get("wagerType") or {}).get("code") or "").upper()
        kind = _WAGER_MAP.get(wt_code)
        if not kind:
            continue
        sels = pay.get("selections") or []
        if not sels:
            continue
        # Tomar la primera selección (la ganadora)
        sel = sels[0]
        nums = str(sel.get("selection") or "").replace("-", "-")
        payout = float(sel.get("payoutAmount") or 0)
        # Normalizar a DIVIDENDO POR $1 apostado: TVG da el pago por 'wagerAmount'
        # (que varía: exacta $1 o $2, trifecta $0.10/$0.50/$1...). El premio del
        # cajero es monto*dividendo, así que aquí dejamos el dividendo por $1.
        base = float(pay.get("wagerAmount") or 0) or 1.0
        div = payout / base
        if kind == "exacta" and not exacta_nums:
            exacta_nums = nums
            pago_exacta = div
        elif kind == "trifecta" and not trifecta_nums:
            trifecta_nums = nums
            pago_trifecta = div
        elif kind == "superfecta" and not superfecta_nums:
            superfecta_nums = nums
            pago_superfecta = div

    # ¿EMPATE? TVG lo dice repitiendo el puesto (dos caballos en el 1, y el
    # siguiente en el 3) y mandando un payoff por cada cosa que pago: dos EX, dos
    # TR... De todo eso, arriba se guarda UNO. Lo demas —las otras combinaciones
    # ganadoras y lo que cobro cada caballo— va entero en `empate`, porque si no
    # la mitad de los que acertaron sale perdedora. Ver empates.py.
    empate = _empates.de_tvg(runners, res_tvg.get("payoffs")) if _empates else {}
    if empate:
        log.info("[EMPATE] %s: dos caballos comparten puesto (%s)",
                 g1.get("runnerName", ""), empate.get("puestos"))

    return {
        "empate":           empate,
        "ganador_num":      str(g1.get("biNumber", "")),
        "ganador_nombre":   g1.get("runnerName", ""),
        "segundo_num":      _bi(2),
        "tercero_num":      _bi(3),
        "cuarto_num":       _bi(4),
        # Win/Place/Show de TVG vienen POR $2 → dividir entre 2 para dejar el
        # dividendo por $1 apostado (premio del cajero = monto * dividendo).
        "pago_win":         float(g1.get("winPayoff")   or 0) / 2.0,
        "pago_place":       float(g1.get("placePayoff") or 0) / 2.0,
        "pago_show":        float(g1.get("showPayoff")  or 0) / 2.0,
        "exacta_nums":      exacta_nums,
        "pago_exacta":      pago_exacta,
        "trifecta_nums":    trifecta_nums,
        "pago_trifecta":    pago_trifecta,
        "superfecta_nums":  superfecta_nums,
        "pago_superfecta":  pago_superfecta,
    }


# ── Hilo 1: TVG status en vivo ────────────────────────────────────────────────

def _carrera_por_salida(conn, track: str, num_car: int, fecha: str, post_time=None):
    """(id, hora, hora_utc) de NUESTRA carrera que corresponde a la de TVG.

    LA CARRERA SE ELIGE POR SU HORA DE SALIDA, NO POR LA FECHA DE HOY EN COLOMBIA.
    Danny (16 nov 2026): "a veces en una de esas pistas ya es 'manana' pero para
    la sesion sigue siendo hoy". Las de Japon y Australia corren despues de
    medianoche en Colombia y son de la jornada ANTERIOR: buscando "codigo +
    numero + fecha de hoy", el resultado de Tokyo 1 de anoche (12:49 am) quedo
    en la Tokyo 1 de la noche siguiente, que la dejo cerrada antes de correr.
    573 resultados asi desde el 9 nov (Japon, Australia y hasta Los Alamitos).

    Con la hora de TVG (postTime) se mira la jornada de hoy, la de ayer y la de
    manana, y se toma la carrera cuya hora_utc este mas cerca, a 3 horas como
    mucho. Si ninguna esta tan cerca, no es ninguna: no se guarda nada."""
    post = None
    try:
        if post_time:
            post = datetime.fromisoformat(str(post_time).strip().replace("Z", "+00:00"))
            if post.tzinfo is None:
                post = post.replace(tzinfo=timezone.utc)
    except Exception:
        post = None
    if post is None:
        return conn.execute("""
            SELECT c.id, c.hora, c.hora_utc FROM carreras c
              JOIN hipodromos h ON c.id_hipodromo = h.id
             WHERE h.codigo = ? AND c.numero = ? AND c.fecha = ?
        """, (track, num_car, fecha)).fetchone()
    d = date.fromisoformat(fecha)
    dias = [(d + timedelta(days=k)).isoformat() for k in (-1, 0, 1)]
    mejor, dif_mejor = None, None
    for row in conn.execute("""
            SELECT c.id, c.hora, c.hora_utc FROM carreras c
              JOIN hipodromos h ON c.id_hipodromo = h.id
             WHERE h.codigo = ? AND c.numero = ? AND c.fecha IN (?, ?, ?)
        """, (track, num_car, *dias)).fetchall():
        try:
            hu = datetime.fromisoformat(str(row[2]).strip().replace("Z", "+00:00"))
            if hu.tzinfo is None:
                hu = hu.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        dif = abs((hu - post).total_seconds())
        if dif_mejor is None or dif < dif_mejor:
            mejor, dif_mejor = row, dif
    if mejor is None or dif_mejor > 3 * 3600:
        return None
    return mejor


def _procesar_scratches_tvg(races: list, fecha: str):
    """Marca como retirados los runners con scratched=True en TVG (via bettingInterests)."""
    try:
        conn = _get_conn()
        nuevos = 0
        total_bi = sum(len(rc.get("bettingInterests") or []) for rc in races)
        log.debug("[SCRATCHES_TVG] %d carreras / %d BIs a revisar", len(races), total_bi)
        for rc in races:
            track   = (rc.get("track") or {}).get("code", "")
            track   = TVG_A_NUESTRO.get(track, track)
            num_car = rc.get("number")
            bis     = rc.get("bettingInterests") or []
            if not track or num_car is None:
                continue
            if not any(rn.get("scratched") for bi in bis for rn in (bi.get("runners") or [])):
                continue
            # La carrera por su HORA (ver _carrera_por_salida): un retiro de la
            # Tokyo 1 de anoche no puede retirar al caballo de la de esta noche.
            car = _carrera_por_salida(conn, track, int(num_car), fecha, rc.get("postTime"))
            if not car:
                continue
            for bi in bis:
                bi_num = str(bi.get("biNumber") or "")
                if not bi_num:
                    continue
                for rn in (bi.get("runners") or []):
                    if not rn.get("scratched"):
                        continue
                    nombre = rn.get("horseName") or ""
                    # Buscar participante por numero_caballo = biNumber
                    row = conn.execute("""
                        SELECT p.id, p.retirado FROM participantes p
                         WHERE p.id_carrera = ? AND p.numero_caballo = ?
                    """, (car[0], bi_num)).fetchone()
                    if row and not row[1]:
                        conn.execute("UPDATE participantes SET retirado=1 WHERE id=?", (row[0],))
                        conn.commit()
                        log.info("[SCRATCH] %s C%s #%s %s", track, num_car, bi_num, nombre)
                        nuevos += 1
        conn.close()
        if nuevos:
            log.info("[SCRATCHES] %d nuevos marcados", nuevos)
    except Exception as exc:
        log.warning("[SCRATCHES_TVG] %s", exc)


def _procesar_resultado_tvg_inline(race: dict, track: str, fecha: str):
    """
    Guarda resultado directamente desde TVG (sin esperar Equibase/OTB).
    TVG devuelve winPayoff/placePayoff/showPayoff inmediatamente cuando status=RO.
    """
    try:
        num_car = int(race.get("number") or 0)
        if not num_car:
            return
        if _tvg_devolvio_todo(race):
            if not _suspendida_por_tvg(track, num_car):
                log.info("[TVG] %s C%s: devolvio TODAS las apuestas -> suspendida", track, num_car)
            _guardar_suspendida_tvg(track, num_car)
            return
        res = _resultado_desde_tvg(race)
        if not res or not res.get("ganador_num"):
            return

        conn = _get_conn()
        # La carrera por su HORA de salida, no por la fecha de hoy (ver
        # _carrera_por_salida): las de madrugada son de la jornada de ayer.
        row = _carrera_por_salida(conn, track, num_car, fecha, race.get("postTime"))
        if not row:
            conn.close()
            return

        id_car, hora_str, hora_utc_row = row[0], row[1], row[2]

        # GUARDIA: no escribir resultado si, según el horario programado, la
        # carrera todavía no debería haber corrido. TVG puede reportar "RO"
        # erróneamente para una carrera equivocada o repetida en su feed.
        # Misma guardia que ya existe en _procesar_carrera(), aplicada aquí
        # también porque esta función escribe directo sin pasar por ella.
        if hora_str or hora_utc_row:
            hora_dt_utc = _instante_utc(hora_utc_row, fecha, hora_str, track)
            if hora_dt_utc is not None and hora_dt_utc > datetime.now(timezone.utc) + timedelta(minutes=2):
                log.warning(
                    "[TVG-RO] IGNORADO %s C%s: TVG dice RO pero programada "
                    "para %s (aún no debería haber corrido)", track, num_car, hora_str)
                conn.close()
                return

        id_car = row[0]
        # TVG es fuente autoritativa — siempre sobreescribe resultado aunque Equibase lo haya
        # guardado antes (Equibase puede traer datos stale de reuniones anteriores).
        if _guardar_pago_carrera(conn, id_car, res):
            log.info("RESULTADO [TVG] %s C%s: ganador #%s win=$%.2f",
                     track, num_car, res["ganador_num"], res.get("pago_win", 0))
        else:
            log.debug("[TVG-inline] %s C%s resultado ya en DB (sin cambio)", track, num_car)

        # (wagerTypes de TVG no se persisten — la tabla mercados se llena desde el orquestador)

        n = _actualizar_tickets(conn, id_car, res, track, num_car, fecha)
        if n:
            log.info("  -> %d ticket(s) actualizados [TVG-inline]", n)

        conn.commit()
        with _lock:
            _ya_procesadas.add(id_car)
        conn.close()
    except Exception as exc:
        log.warning("[TVG-inline] %s C%s: %s", track, race.get("number"), exc)


APP_DIR_ST   = _APP_DIR   # la misma carpeta de la app, resuelta arriba
PROXY_FILE   = os.path.join(APP_DIR_ST, "tvg_proxy.txt")


def _leer_proxy():
    """Proxy SOLO para las consultas de este daemon, desde tvg_proxy.txt.

    TVG y FanDuel solo responden desde Estados Unidos. La salida obvia es un VPN
    de sistema, pero eso mete a TODA la máquina por el túnel y en la de Danny
    tumbaba el internet. Con esto sale por ahí solo este daemon.

    Formato: una línea, por ejemplo
        http://usuario:clave@ip:puerto
        socks5://ip:puerto
    Vacío o sin archivo = sin proxy (usa la conexión del sistema).
    """
    # Línea por línea, saltando comentarios: el archivo arranca con las
    # instrucciones comentadas y hay que llegar a la línea buena de más abajo.
    try:
        if os.path.exists(PROXY_FILE):
            for ln in open(PROXY_FILE, encoding="utf-8"):
                ln = ln.strip()
                if ln and not ln.startswith("#"):
                    return ln
    except Exception:
        pass
    return ""


def _aplicar_proxy(session):
    """Le pone el proxy a una sesión HTTP, si hay uno configurado."""
    p = _leer_proxy()
    if p:
        session.proxies.update({"http": p, "https": p})
        log.info("  Usando proxy dedicado: %s", p.split("@")[-1])
    return session
SUSP_PATH    = os.path.join(APP_DIR_ST, "carreras_suspendidas.json")   # el MISMO de Stake
DESC_PATH    = os.path.join(APP_DIR_ST, "estados_desconocidos.log")

# Códigos de TVG que ya sabemos qué significan (comprobados contra el feed en vivo:
# O=Open, IC=Up Next, SK=Race Off, RO=Race Official).
_TVG_CONOCIDOS = {"O", "IC", "SK", "RO"}
_TVG_PALABRAS_SUSP = ("cancel", "abandon", "postpon", "suspend", "called off")
_tvg_desconocidos = set()


def _guardar_suspendida_tvg(track, num):
    """Anota la carrera como suspendida en el archivo COMPARTIDO con Stake y
    TwinSpires, para que la app la trate igual venga de donde venga: reembolso.

    La clave lleva el prefijo "cod:" porque acá solo tenemos el CÓDIGO de la pista
    (GP, FRT…), no su nombre. Stake y TwinSpires guardan el nombre normalizado, y
    la app los casa por subcadena: un código de dos o tres letras metido en esa
    bolsa podría casar con la pista equivocada y reembolsar una carrera que no era.
    Con el prefijo, la app lo compara EXACTO contra el código y no hay forma de
    confundirse."""
    idk = f"cod:{str(track).upper()}|{num}"
    try:
        d = {}
        if os.path.exists(SUSP_PATH):
            with open(SUSP_PATH, encoding="utf-8") as f:
                d = json.load(f) or {}
        if idk in d:
            return
        d[idk] = time.time()
        tmp = SUSP_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, SUSP_PATH)
        log.info("  [SUSPENDIDA] TVG %s carrera %s", track, num)
    except Exception:
        pass


# TODO DEVUELTO = SUSPENDIDA. Danny (20 nov 2026): Woodbine 3 corrio, Stake la
# paso a "Abandoned" y TVG la dejo "Race Official" pero pago "Refund" en TODAS
# las apuestas (el orden de llegada que muestra es de relleno). Eso es una
# carrera suspendida: se anota como tal y su "resultado" NO se guarda, o la
# caja la daria por corrida con un ganador que no cobra nada.
_PALABRAS_DEVOLUCION = {"refund", "refunded"}


def _tvg_devolvio_todo(race: dict) -> bool:
    """True si TVG pago devolucion en las apuestas de ESTA carrera.

    El Ganador tiene que venir devuelto. Las demas, devueltas tambien, salvo las
    de varias carreras (Daily Double, Pick 3...) que terminan en esta: esas
    pagan con esta pata como "ALL" -todos los caballos-, que es justo como se
    paga una pata anulada (Woodbine 3: DB "7-ALL", P3 "1-7-ALL").
    """
    pagos = ((race.get("results") or {}).get("payoffs")) or []
    win = False
    for pay in pagos:
        codigo = ((pay.get("wagerType") or {}).get("code") or "").upper()
        sels = pay.get("selections") or []
        if not sels:
            return False
        for s in sels:
            sel = str(s.get("selection") or "").strip().lower()
            if sel in _PALABRAS_DEVOLUCION:
                continue
            if "all" in sel.split("-")[-1:]:
                continue
            return False
        if codigo == "WN":
            win = True
    return win


# UNA SUSPENSION VALE TODO EL DIA EN QUE SE MARCO (hora de Colombia), y como
# minimo 4 h por las carreras de madrugada. Danny (20 nov 2026): Woodbine 3
# (todas las apuestas devueltas) volvio a mostrar el cuadro de TVG a las 4 h,
# cuando su marca se vencio. El dia en la regla evita cruzarla con la carrera
# del mismo numero de manana.
def _susp_vigente(ts, ahora=None):
    import time as _t
    ahora = _t.time() if ahora is None else ahora
    try:
        ts = float(ts)
    except Exception:
        return False
    return (ahora - ts) < 4 * 3600 or _t.gmtime(ts - 5 * 3600)[:3] == _t.gmtime(ahora - 5 * 3600)[:3]


def _suspendida_por_alguna(conn, track, num) -> bool:
    """True si CUALQUIER fuente marco la carrera suspendida en las ultimas 4 horas
    (el mismo archivo y la misma vigencia que usa la app): TVG ("cod:"), Stake,
    TwinSpires o el dueño ("man:"), y NYRA (que escribe por la app con "cod:").
    El nombre se compara EXACTO: "woodbine" no es "woodbinemohawkpark"."""
    import re
    try:
        with open(SUSP_PATH, encoding="utf-8") as f:
            d = json.load(f) or {}
    except Exception:
        return False
    try:
        fila = conn.execute("SELECT nombre FROM hipodromos WHERE codigo=?", (track,)).fetchone()
        nombre = re.sub(r"[^a-z0-9]", "", str(fila[0] if fila else "").lower())
    except Exception:
        nombre = ""
    cod = str(track).upper()
    ahora = time.time()
    for k, ts in d.items():
        try:
            if not _susp_vigente(ts, ahora):
                continue
            k = str(k)
            if k.startswith("man:"):
                k = k[4:]
            clave, _, n = k.rpartition("|")
            if str(n) != str(num):
                continue
            if clave.startswith("cod:"):
                if clave[4:].upper() == cod:
                    return True
            elif nombre and clave == nombre:
                return True
        except Exception:
            continue
    return False


def _suspendida_por_tvg(track, num) -> bool:
    """True si ya esta anotada como suspendida por TVG (clave "cod:")."""
    try:
        with open(SUSP_PATH, encoding="utf-8") as f:
            return f"cod:{str(track).upper()}|{num}" in (json.load(f) or {})
    except Exception:
        return False


def _clasificar_estado_tvg(track, num, codigo, nombre):
    """Decide si un estado de TVG que no es RO ni SK significa 'suspendida'.

    Se mira el NOMBRE legible, no el código: TVG no publica la lista de códigos y
    el nombre ("Canceled", "Abandoned"…) es mucho más estable que una letra.
    """
    if any(p in str(nombre or "").lower() for p in _TVG_PALABRAS_SUSP):
        _guardar_suspendida_tvg(track, num)
        return
    if codigo in _TVG_CONOCIDOS or not codigo:
        return
    clave = f"{codigo}|{nombre}"
    if clave in _tvg_desconocidos:
        return
    _tvg_desconocidos.add(clave)
    try:
        with open(DESC_PATH, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\ttvg\t{track}\t"
                    f"carrera {num}\tcodigo={codigo!r}\tnombre={nombre!r}\n")
    except Exception:
        pass
    log.warning("  [ESTADO NUEVO] TVG %s c%s: codigo=%r nombre=%r", track, num, codigo, nombre)


_tvg_despertar = threading.Event()
_tvg_escucha = [None]


def _tvg_aviso_en_vivo(tipo, rc):
    st = (rc.get("status") or {}).get("code", "")
    # Despiertan: un resultado publicado, una carrera oficial y cualquier cambio
    # (retiros). Un "Race Off" no: el resultado todavia no esta.
    if tipo in ("resultados", "cambios") or st == "RO":
        _tvg_despertar.set()


def _arrancar_tvg_en_vivo():
    if _tvg_escucha[0] is not None:
        return
    try:
        from escucha_viva import EscuchaTVG
        _tvg_escucha[0] = EscuchaTVG(_tvg_aviso_en_vivo,
                                     que=("estado", "resultados", "cambios"),
                                     nombre="tvg-en-vivo-resultados").arrancar()
    except Exception as e:
        log.warning("[TVG EN VIVO] no arranco: %r", e)


def _hilo_tvg_status():
    """
    Consulta TVG cada 10 seg.
    - RO  → extrae resultado directamente de TVG (sin Equibase); también dispara fetch de Equibase como respaldo
    - SK  → Race Off (carrera arrancó); dispara fetch inmediato para cuando haya resultado
    - IC  → acumulado en nuevo_ro para seguimiento
    - Scratches → procesados inline desde bettingInterests
    """
    global _tvg_ro
    session = requests.Session()
    session.headers.update(TVG_HDR)
    _aplicar_proxy(session)
    prev_ro:  dict[str, set] = {}
    prev_sk:  dict[str, set] = {}   # Race Off: carreras que arrancaron

    while True:
        _latido()   # heartbeat: si este hilo se cuelga, la app reinicia el daemon
        try:
            r = session.post(TVG_GQL, json={"query": TVG_STATUS_Q}, timeout=8)
            if r.status_code == 200:
                global _tvg_ultimo_ok
                _tvg_ultimo_ok = time.monotonic()
                # TVG contestó de verdad: dejarlo por escrito para que lo vean los
                # perfiles que no sondean. Va aquí, y solo aquí.
                try:
                    Path(TVG_POLL_HB).write_text(str(time.time()), encoding="utf-8")
                except Exception:
                    pass
                races = (r.json().get("data") or {}).get("races") or []
                nuevo_ro: dict[str, set] = {}
                nuevo_sk: dict[str, set] = {}
                fecha = _hoy_bogota()

                tracks_en_db_hoy: set[str] | None = None  # lazy init

                for rc in races:
                    _stt  = rc.get("status") or {}
                    st    = _stt.get("code", "")
                    track = (rc.get("track") or {}).get("code", "")
                    track = TVG_A_NUESTRO.get(track, track)
                    num   = rc.get("number")
                    if not track or num is None:
                        continue

                    if st == "RO":
                        nuevo_ro.setdefault(track, set()).add(int(num))
                    elif st == "SK":
                        # SK = "Race Off" — carrera arrancó, resultado pendiente
                        nuevo_sk.setdefault(track, set()).add(int(num))
                    else:
                        # Suspendida / cancelada / aplazada. TVG no documenta el
                        # código que usa para eso, así que se reconoce por el NOMBRE
                        # legible (viene en el mismo campo: "Open", "Race Off",
                        # "Race Official"…). Lo que no encaje en nada conocido queda
                        # anotado, para tratarlo con certeza la próxima vez.
                        _clasificar_estado_tvg(track, int(num), st, _stt.get("name", ""))

                    # Lazy-load entries si track activo sin datos hoy
                    if track and track in LISTA_HIPODROMOS and track not in _scrape_intentado:
                        if tracks_en_db_hoy is None:
                            try:
                                _c = _get_conn()
                                tracks_en_db_hoy = {
                                    r2[0] for r2 in _c.execute(
                                        "SELECT DISTINCT h.codigo FROM carreras c "
                                        "JOIN hipodromos h ON h.id=c.id_hipodromo WHERE c.fecha=?",
                                        (fecha,)
                                    ).fetchall()
                                }
                                _c.close()
                            except Exception:
                                tracks_en_db_hoy = set()
                        if track not in tracks_en_db_hoy:
                            threading.Thread(
                                target=_scrape_track_hoy,
                                args=(track, fecha),
                                daemon=True,
                            ).start()

                # Scratches en tiempo real desde bettingInterests
                if races:
                    threading.Thread(
                        target=_procesar_scratches_tvg,
                        args=(races, fecha),
                        daemon=True,
                    ).start()

                # Carreras que acaban de pasar a RO → resultado disponible en TVG ahora mismo
                races_by_key: dict[str, dict] = {}
                for rc in races:
                    tr_raw = (rc.get("track") or {}).get("code", "")
                    tr     = TVG_A_NUESTRO.get(tr_raw, tr_raw)
                    races_by_key[f"{tr}_{rc.get('number')}"] = rc

                for track, nums in nuevo_ro.items():
                    # MANDA EL DATO, NO LA LISTA.
                    #
                    # Danny (19 sep 2026): "no salen los dividendos bien o los
                    # resultados de esas carreras de carretas o trote? Eso hay
                    # que arreglarlo".
                    #
                    # Aqui habia un `if track in TVG_SIN_COBERTURA: continue`,
                    # que TIRABA el resultado que TVG acababa de mandar, para 36
                    # pistas, porque una lista escrita a mano decia que TVG no
                    # las cubria. Cuando se escribio era verdad. Medido el 19 sep
                    # contra el feed en vivo, ya no lo es para CATORCE de ellas:
                    #
                    #     STG (Saratoga Harness) 13 carreras, 13 con pagos
                    #     POC (Pocono)           13 · 13
                    #     GP  (Gulfstream)       10 · 10
                    #     CD  (Churchill Downs)  11 ·  9
                    #     WO, BEL, LRL, PRM, CBY, LRC, LS, ALB, LAD, FP
                    #
                    # Saratoga Harness llevaba 277 carreras corridas y CERO
                    # dividendos por esto: el dato llegaba y se descartaba.
                    #
                    # Es la misma forma que la lista vieja de pistas sin Stake.
                    # Se arregla igual: se mira lo que la fuente manda HOY. Si
                    # TVG trae los pagos, se usan; la lista solo decide a quien
                    # ADEMAS se le pregunta a OTB, que es para lo que sirve.
                    prev = prev_ro.get(track, set())
                    recien_ro = nums - prev
                    # SE SIGUE MIRANDO 40 MIN DESPUES DE OFICIAL, cada minuto: TVG
                    # publica algunos pagos (la trifecta de Parx 3, 19 nov 2026)
                    # minutos despues de marcarla oficial. Volver a procesarla
                    # completa lo que falto (ver _guardar_pago_carrera).
                    _ahora_ro = time.time()
                    for num in recien_ro:
                        _ro_visto.setdefault((track, num), _ahora_ro)
                    _otra_vez = {num for num in nums - recien_ro
                                 if _ahora_ro - _ro_visto.setdefault((track, num), _ahora_ro) < 2400
                                 and _ahora_ro - _ro_repaso.get((track, num), 0) >= 60}
                    for num in _otra_vez:
                        _ro_repaso[(track, num)] = _ahora_ro
                    for num in sorted(recien_ro | _otra_vez):
                        rc_data = races_by_key.get(f"{track}_{num}")
                        _trae_pagos = bool((rc_data or {}).get("results", {}).get("payoffs"))
                        if track in TVG_SIN_COBERTURA and not _trae_pagos:
                            continue          # TVG no la cubre de verdad: que la tome OTB
                        if rc_data:
                            # Fuente primaria: resultado inline desde TVG (inmediato)
                            threading.Thread(
                                target=_procesar_resultado_tvg_inline,
                                args=(rc_data, track, fecha),
                                daemon=True,
                            ).start()
                    if recien_ro:
                        log.info("[TVG-RO] %s carreras %s", track, sorted(recien_ro))

                # Carreras SK nuevas (Race Off) → monitorear para cuando llegue el resultado
                for track, nums in nuevo_sk.items():
                    prev = prev_sk.get(track, set())
                    recien_sk = nums - prev
                    if recien_sk:
                        log.info("[TVG-SK] %s carreras %s (Race Off — esperando resultado)",
                                 track, sorted(recien_sk))

                prev_ro = nuevo_ro
                prev_sk = nuevo_sk
                with _lock:
                    _tvg_ro.clear()
                    _tvg_ro.update(nuevo_ro)

        except Exception as exc:
            log.debug("[TVG_STATUS] %s", exc)

        # CON TVG EN VIVO (ver escucha_viva.py) LA PREGUNTA ES DE RESPALDO: cada
        # 60 s, o en cuanto TVG avise un resultado, un oficial (RO) o un cambio
        # (retiros), con 2 s de pausa minima. Sin la conexion en vivo, cada 10 s.
        if _tvg_escucha[0] is not None and _tvg_escucha[0].vivo():
            time.sleep(2)
            _tvg_despertar.wait(58)
            _tvg_despertar.clear()
        else:
            time.sleep(INTERVALO_TVG_STATUS)


def _fetch_track_inmediato(track: str, nums_ro: set, fecha: str):
    """Fetch inmediato de resultados para un track que acaba de tener RO."""
    try:
        conn = _get_conn()
        cache = {}
        for num in sorted(nums_ro):
            # Buscar el id_carrera en DB
            row = conn.execute("""
                SELECT c.id FROM carreras c
                  JOIN hipodromos h ON c.id_hipodromo = h.id
                 WHERE h.codigo = ? AND c.numero = ? AND c.fecha = ?
            """, (track, num, fecha)).fetchone()
            if row:
                _procesar_carrera(conn, row[0], track, num, fecha, cache)
        conn.close()
    except Exception as exc:
        log.warning("[FETCH_INMEDIATO] %s %s: %s", track, nums_ro, exc)


# ── Hilo 2: OTB polling para tracks sin TVG ──────────────────────────────────

# Cuantos dias atras se vuelve a mirar lo que quedo sin dividendos. Dos semanas
# cubre de sobra cualquier corte de red, un fin de semana con la maquina apagada o
# una fuente que publique tarde.
DIAS_REZAGADOS = 14
# Cada 5 minutos, 40 carreras por tanda. Con la cola de hoy (2.546 atrasadas en
# 14 dias) eso es una vuelta completa cada ~5 horas: todas se reintentan varias
# veces al dia. Las tandas comparten cache por pista, asi que 40 carreras no son
# 40 peticiones.
INTERVALO_REZAGADAS = 300
_ultimo_rezagadas = 0.0
# POR DONDE VA LA VUELTA, Y CUANTAS QUEDAN. Sin esto la recuperacion se atasca:
# ver el porque en `_carreras_rezagadas`.
#
# Y EL PUNTERO SOBREVIVE AL REINICIO, a proposito. Este daemon lo relanza un
# bucle (run_daemon.bat) cada vez que se cae, y el 20 sep 2026 se vio lo que
# pasaba con el puntero en memoria: arrancaba en cero, se comia otra vez las
# primeras tandas —que son las de Australia, que no publica nadie— y volvia a
# caerse antes de llegar a la parte de la cola donde SI hay dividendos. Reiniciar
# lo dejaba exactamente igual de atascado que antes, solo que sin decirlo.
_REZAGADAS_PUNTERO = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "rezagadas_puntero.json")
_rezagadas_total = 0


def _puntero_guardado():
    try:
        with open(_REZAGADAS_PUNTERO, encoding="utf-8") as f:
            return int(json.load(f).get("desde") or 0)
    except Exception:
        return 0


def _guardar_puntero(n):
    try:
        tmp = _REZAGADAS_PUNTERO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"desde": int(n), "ts": time.time()}, f)
        os.replace(tmp, _REZAGADAS_PUNTERO)
    except Exception:
        pass


_rezagadas_desde = _puntero_guardado()


def _carreras_rezagadas(conn, hasta_fecha: str, limite: int = 40) -> list:
    """Carreras de dias ANTERIORES que corrieron y siguen sin dividendos.

    Danny (19 sep 2026): "ve si en OTB si salen los dividendos de esas
    especificas o que es lo que esta pasando".

    Salio que si: OTB tenia los 9 dividendos de Belmont del 18 sep y nuestra base
    tenia CERO. Y el procesador funciona — llamado a mano saco el resultado y lo
    guardo. Lo que faltaba era que alguien lo llamara.

    `_carreras_pendientes_hoy` solo mira `fecha = hoy`. Si los dividendos de una
    carrera no llegan EL MISMO DIA —la fuente publica tarde, se cayo la red, la
    maquina estaba apagada— nadie vuelve nunca por ellos. Medido el 19 sep: 6.712
    carreras corridas sin un solo dividendo.

    Un ticket sobre una de esas no se puede resolver ni pagar. Todavia no habia
    mordido porque se vendio en pocas pistas, pero es suerte, no proteccion.

    DOS COSAS QUE ESTABAN MAL, Y LAS DOS SE VEN EN EL LOG DEL 20 SEP 2026:

        [REZAGADAS] 40 carreras de dias anteriores siguen sin dividendos
        [REZAGADAS] 40 carreras ...      (cada 10 minutos, siempre 40)

    1. SE ATASCABA EN LAS PRIMERAS 40. La consulta pedia SIEMPRE las 40 mas
       recientes sin dividendos. Si esas 40 no se pueden resolver —porque
       ninguna fuente las publica—, la recuperacion se pasa el dia reintentando
       las mismas y no llega nunca a la 41. Con 6.650 pendientes, eso es una
       cola que no avanza. Ahora se recorre la cola por tandas, con un puntero
       que da la vuelta: en unas horas se pasa por todas.

    2. SE SALTABA LO DE HOY. `c.fecha < hasta_fecha` dejaba fuera las carreras
       de HOY que ya corrieron hace rato. Justo las que se pierden cuando el
       equipo estuvo dormido de madrugada: corrieron a las 2 a.m., nadie las
       miro, y habia que esperar a mañana para que alguien volviera. Ahora
       entran en cuanto pasa su hora — menos las que ya atiende el hilo de
       hoy, para no hacer el trabajo dos veces.
    """
    global _rezagadas_desde, _rezagadas_total
    desde = (datetime.strptime(hasta_fecha, "%Y-%m-%d")
             - timedelta(days=DIAS_REZAGADOS)).strftime("%Y-%m-%d")
    hasta = (datetime.strptime(hasta_fecha, "%Y-%m-%d")
             + timedelta(days=1)).strftime("%Y-%m-%d")
    ahora_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    # Las de hoy que ya atiende `_hilo_otb_poll` por su cuenta no se repiten.
    sin_cob = tuple(TVG_SIN_COBERTURA)
    huecos = ",".join("?" * len(sin_cob)) or "''"
    base = """
          FROM carreras c
          JOIN hipodromos h ON c.id_hipodromo = h.id
         WHERE c.fecha >= ? AND c.fecha < ?
           AND c.hora_utc IS NOT NULL AND c.hora_utc <> ''
           AND c.hora_utc < ?
           AND NOT (c.fecha = ? AND h.codigo IN (%s))
           AND c.id NOT IN (SELECT id_carrera FROM pagos_carrera WHERE ganador_num != '')
    """ % huecos
    args = [desde, hasta, ahora_utc, hasta_fecha] + list(sin_cob)
    total = conn.execute("SELECT COUNT(*) " + base, args).fetchone()[0]
    _rezagadas_total = total
    if not total:
        _rezagadas_desde = 0
        _guardar_puntero(0)
        return []
    if _rezagadas_desde >= total:
        _rezagadas_desde = 0                 # se dio la vuelta entera
    # PRIMERO LO QUE TIENE PLATA ENCIMA.
    #
    # Ordenar por fecha y codigo dejaba la cola en orden alfabetico dentro de
    # cada dia, o sea que arrancaba por A02, A03, A72, AU2... todas las pistas de
    # Australia, que son justo las que ninguna fuente publica. La vuelta entera
    # se pasaba horas masticando lo imposible antes de llegar a una carrera
    # americana. Y el orden alfabetico no le importa a nadie.
    #
    # Lo que si importa es si alguien aposto. Una carrera sin dividendo y sin
    # ticket es un hueco en la base; una carrera sin dividendo y CON ticket
    # pendiente es un cliente que no puede cobrar. Esas van de primeras siempre.
    rows = conn.execute(
        "SELECT c.id, h.codigo, h.nombre, c.numero, c.fecha, "
        "       (SELECT COUNT(*) FROM tickets t "
        "         WHERE t.db_carrera_id = c.id AND COALESCE(t.anulado,0) = 0 "
        "           AND COALESCE(t.resultado,'') NOT IN ('ganador','perdedor')) con_plata "
        + base +
        " ORDER BY con_plata DESC, c.fecha DESC, h.codigo, c.numero LIMIT ? OFFSET ?",
        args + [limite, _rezagadas_desde]).fetchall()
    _rezagadas_desde += len(rows)
    _guardar_puntero(_rezagadas_desde)
    return [dict(r) for r in rows]


def _hilo_otb_poll():
    """
    Polling de OTB para resultados.
    - TVG en línea: solo procesa tracks sin cobertura TVG, cada 20 seg
    - TVG caído:    procesa TODOS los tracks pendientes, cada 5 seg (modo emergencia)
    """
    while True:
        try:
            fecha = _hoy_bogota()
            conn  = _get_conn()
            pendientes = _carreras_pendientes_hoy(conn, fecha)

            tvg_caido = _tvg_esta_caido()
            if tvg_caido:
                # Emergencia: intentar todos los tracks con OTB/Equibase
                a_procesar = pendientes
                if a_procesar:
                    log.info("[OTB_POLL] TVG caído — procesando %d carreras pendientes con OTB/Equibase",
                             len(a_procesar))
            else:
                # Normal: solo tracks sin cobertura TVG
                a_procesar = [c for c in pendientes if c["codigo"] in TVG_SIN_COBERTURA]

            if a_procesar:
                cache: dict[str, list] = {}
                for car in a_procesar:
                    _procesar_carrera(conn, car["id"], car["codigo"],
                                      car["numero"], fecha, cache)
            # LO DE ATRAS, CON SU PROPIO RELOJ.
            #
            # El primer intento (19 sep 2026) puso esto en un `else`: "cuando no
            # haya nada de hoy que hacer". Ese rato NO LLEGA NUNCA en pleno dia de
            # carreras — medido esa tarde: 323 carreras pendientes de hoy, 41 de
            # ellas sin cobertura de TVG, a todas horas. Asi que la recuperacion
            # no corrio ni una vez y yo lo habria dado por hecho.
            #
            # Ahora va cada 10 minutos pase lo que pase, en tandas cortas: no le
            # quita sitio a lo de hoy —que es lo urgente, hay gente esperando su
            # premio— y avanza igual.
            global _ultimo_rezagadas
            if (time.time() - _ultimo_rezagadas) >= INTERVALO_REZAGADAS:
                _ultimo_rezagadas = time.time()
                rezagadas = _carreras_rezagadas(conn, fecha)
                if rezagadas:
                    log.info("[REZAGADAS] %d carreras de dias anteriores siguen sin "
                             "dividendos: se reintentan", len(rezagadas))
                    cache = {}
                    _hechas = 0
                    for car in rezagadas:
                        try:
                            if _procesar_carrera(conn, car["id"], car["codigo"],
                                                 car["numero"], car["fecha"], cache):
                                _hechas += 1
                        except Exception as _e:
                            log.debug("[REZAGADAS] %s c%s: %s", car["codigo"],
                                      car["numero"], _e)
                    # SE DICE SIEMPRE, AUNQUE SEAN CERO. Antes esta linea
                    # estaba dentro de `if _hechas:`, asi que una recuperacion
                    # que no recuperaba nada se veia igual que una que si:
                    # callada. El log de hoy decia "40 carreras" cada diez
                    # minutos y nada mas, y eso era precisamente el sintoma.
                    log.info("[REZAGADAS] resueltas %d de %d · la cola entera son "
                             "%d y vamos por la %d",
                             _hechas, len(rezagadas), _rezagadas_total,
                             _rezagadas_desde)
            conn.close()
        except Exception as exc:
            log.debug("[OTB_POLL] %s", exc)

        intervalo = 5 if _tvg_esta_caido() else INTERVALO_OTB_POLL
        time.sleep(intervalo)


# ── Hilo 3: Fallback general (tracks no cubiertos por TVG ni OTB) ─────────────

def _resolver_tickets_huerfanos(conn, fecha: str) -> int:
    """
    Busca tickets con resultado pendiente cuya carrera ya tiene resultado guardado.
    Ocurre cuando el ticket fue emitido DESPUÉS de que el resultado ya fue procesado,
    o cuando el carrera_id del ticket quedó obsoleto (stale) tras un Refrescar.
    Devuelve total de tickets actualizados.
    """
    # Tickets pendientes de hoy
    pendientes = conn.execute("""
        SELECT t.id, t.carrera_id, t.hipodromo, t.carrera_nombre, t.fecha
          FROM tickets t
         WHERE t.fecha LIKE ?
           AND t.anulado = 0
           AND (t.resultado IS NULL OR t.resultado NOT IN ('ganador','perdedor'))
    """, (f"{fecha}%",)).fetchall()

    if not pendientes:
        return 0

    total = 0
    for t in pendientes:
        carrera_id = t["carrera_id"]
        # Caso 1: carrera_id válido con resultado en pagos_carrera
        pago = conn.execute(
            "SELECT * FROM pagos_carrera WHERE id_carrera = ? AND ganador_num != ''",
            (carrera_id,)
        ).fetchone() if carrera_id else None

        if not pago:
            # Caso 2: carrera_id obsoleto — buscar por nombre de hipodromo + carrera
            # carrera_nombre tiene formato "#N Carrera N · Superficie"
            carrera_nombre = t["carrera_nombre"] or ""
            num_match = None
            import re as _re
            m = _re.match(r"#(\d+)\s", carrera_nombre)
            if m:
                num_match = int(m.group(1))
            if num_match and t["hipodromo"]:
                row_car = conn.execute("""
                    SELECT c.id FROM carreras c
                      JOIN hipodromos h ON h.id = c.id_hipodromo
                     WHERE h.nombre = ? AND c.numero = ? AND c.fecha = ?
                """, (t["hipodromo"], num_match, fecha)).fetchone()
                if row_car:
                    real_id = row_car[0]
                    pago = conn.execute(
                        "SELECT * FROM pagos_carrera WHERE id_carrera = ? AND ganador_num != ''",
                        (real_id,)
                    ).fetchone()
                    if pago:
                        # Corregir carrera_id obsoleto en el ticket
                        conn.execute("UPDATE tickets SET carrera_id = ? WHERE id = ?",
                                     (real_id, t["id"]))
                        conn.commit()
                        carrera_id = real_id

        if pago:
            res = {
                "ganador_num":     pago["ganador_num"],
                "segundo_num":     pago["segundo_num"],
                "tercero_num":     pago["tercero_num"],
                "cuarto_num":      pago.get("cuarto_num", ""),
                "pago_win":        pago["pago_win"],
                "pago_place":      pago["pago_place"],
                "pago_show":       pago["pago_show"],
                "exacta_nums":     pago["exacta_nums"],
                "pago_exacta":     pago["pago_exacta"],
                "trifecta_nums":   pago["trifecta_nums"],
                "pago_trifecta":   pago["pago_trifecta"],
                "superfecta_nums": pago["superfecta_nums"],
                "pago_superfecta": pago["pago_superfecta"],
                # El empate tambien: sin el, al reintentar un ticket huerfano se
                # volveria a decidir con una sola combinacion.
                "empate":          _col(pago, "empate"),
            }
            n = _actualizar_tickets(conn, carrera_id, res)
            if n:
                total += n
                log.info("[HUERFANOS] %d ticket(s) resueltos (carrera_id=%s hip=%s)",
                         n, carrera_id, t["hipodromo"])
    return total


def _hilo_fallback():
    """
    Cada 60 seg procesa carreras pendientes que no fueron capturadas por
    los hilos anteriores (tracks solo en HRN, retrasos, etc).
    También resuelve tickets huérfanos: emitidos después de que la carrera ya tenía resultado.
    Red de seguridad: si una carrera TVG lleva >10 min sin resultado, la busca vía Equibase.
    """
    while True:
        time.sleep(60)
        try:
            fecha = _hoy_bogota()
            conn  = _get_conn()

            pendientes = _carreras_pendientes_hoy(conn, fecha)

            # 1. Tracks sin cobertura TVG → Equibase siempre
            sin_tvg = [c for c in pendientes if c["codigo"] in TVG_SIN_COBERTURA]
            if sin_tvg:
                cache: dict[str, list] = {}
                for car in sin_tvg:
                    _procesar_carrera(conn, car["id"], car["codigo"],
                                      car["numero"], fecha, cache)

            # 2. Red de seguridad: tracks TVG con >10 min de demora también van a Equibase.
            #    Cubre el caso en que _hilo_tvg_status falló (daemon estuvo caído, excepción, etc.)
            ahora_utc = datetime.now(timezone.utc)
            con_tvg_atrasados = []
            for c in pendientes:
                if c["codigo"] in TVG_SIN_COBERTURA:
                    continue
                hora_dt_utc = _instante_utc(c.get("hora_utc"), fecha,
                                            c.get("hora") or "00:00", c["codigo"])
                if hora_dt_utc is None:
                    continue
                if (ahora_utc - hora_dt_utc).total_seconds() > 600:  # >10 min
                    con_tvg_atrasados.append(c)

            if con_tvg_atrasados:
                log.info("[FALLBACK] %d carrera(s) TVG con >10 min sin resultado — intentando Equibase",
                         len(con_tvg_atrasados))
                cache2: dict[str, list] = {}
                for car in con_tvg_atrasados:
                    _procesar_carrera(conn, car["id"], car["codigo"],
                                      car["numero"], fecha, cache2)

            # 3. Tickets pendientes cuya carrera ya tiene resultado (emitidos tarde o ID stale)
            _resolver_tickets_huerfanos(conn, fecha)

            conn.close()
        except Exception as exc:
            log.warning("[FALLBACK] %s", exc)


# ── Hilo 4: Scratches — HRN (fuente principal) + OTB (IND/PRX) ──────────────

def _aplicar_scratch_db(conn, codigo: str, num_car, num_cab: str, nombre: str, fuente: str) -> bool:
    """Marca un participante como retirado si no lo estaba. Devuelve True si fue nuevo."""
    try:
        num_car = int(float(str(num_car)))
    except Exception:
        return False
    if not num_cab:
        return False
    row = conn.execute("""
        SELECT p.id, p.retirado FROM participantes p
          JOIN carreras c ON c.id = p.id_carrera
          JOIN hipodromos h ON h.id = c.id_hipodromo
         WHERE h.codigo=? AND c.numero=? AND c.fecha=?
           AND p.numero_caballo=?
    """, (codigo, num_car, _hoy_bogota(), num_cab)).fetchone()
    if row and not row[1]:
        conn.execute("UPDATE participantes SET retirado=1 WHERE id=?", (row[0],))
        conn.commit()
        log.info("[SCRATCH-%s] %s C%s #%s %s", fuente, codigo, num_car, num_cab, nombre)
        return True
    return False


def _hilo_scratches():
    """
    Scratches cada 180s usando HRN como fuente principal (funciona siempre,
    independientemente de TVG) y OTB para IND/PRX como complemento.

    Estrategia HRN: llama get_scratches() solo para los tracks que tienen
    participantes en DB hoy (evita scraping innecesario de 92 tracks).
    """
    from scraper_otb import OTB_IDS, _fetch_otb
    import scraper_hrn as eq

    while True:
        time.sleep(INTERVALO_SCRATCHES)
        fecha = _hoy_bogota()
        nuevos = 0

        # ── 1. HRN: tracks con entries en DB hoy ─────────────────────────────
        try:
            conn = _get_conn()
            tracks_hoy = [r[0] for r in conn.execute("""
                SELECT DISTINCT h.codigo FROM carreras c
                  JOIN hipodromos h ON h.id = c.id_hipodromo
                 WHERE c.fecha = ?
            """, (fecha,)).fetchall()]
            conn.close()

            if tracks_hoy:
                log.debug("[SCRATCHES-HRN] revisando %d tracks", len(tracks_hoy))
                # get_scratches() internamente escanea entries de HRN
                scratches = eq.get_scratches(fecha)
                if scratches:
                    conn = _get_conn()
                    for s in scratches:
                        cod     = s.get("codigo_hipodromo", "")
                        num_car = s.get("numero_carrera")
                        num_cab = str(s.get("numero_caballo") or "")
                        nombre  = s.get("nombre_caballo", "")
                        if cod and num_car and num_cab:
                            if _aplicar_scratch_db(conn, cod, num_car, num_cab, nombre, "HRN"):
                                nuevos += 1
                    conn.close()
                log.debug("[SCRATCHES-HRN] %d scratches en HRN, %d nuevos en DB", len(scratches), nuevos)
        except Exception as exc:
            log.warning("[SCRATCHES-HRN] %s", exc)

        # ── 2. OTB: IND y PRX (HRN no siempre los tiene) ────────────────────
        try:
            conn = _get_conn()
            for cod in TVG_SIN_COBERTURA:
                otb_id = OTB_IDS.get(cod)
                if not otb_id:
                    continue
                try:
                    events = _fetch_otb(otb_id, fecha) or []
                except Exception:
                    continue
                for ev in events:
                    num_car = ev.get("eventNo") or 0
                    runners = ev.get("entries") or ev.get("runners") or []
                    for rr in runners:
                        if not (rr.get("scratched") or rr.get("isScratched")):
                            continue
                        num_cab = str(rr.get("programNumber") or rr.get("saddleClothNumber") or "")
                        nombre  = rr.get("horseName") or ""
                        if _aplicar_scratch_db(conn, cod, num_car, num_cab, nombre, "OTB"):
                            nuevos += 1
            conn.close()
        except Exception as exc:
            log.warning("[SCRATCHES-OTB] %s", exc)

        if nuevos:
            log.info("[SCRATCHES] %d nuevos marcados en total", nuevos)


# ── Hilo 5: Tickets pendientes de días anteriores ────────────────────────────

_pasados_avisados: set = set()
HORAS_TIMEOUT_TICKET = 48   # ticket pendiente >48 h sin resultado → perdedor automático


def _hilo_pasados():
    """
    Cada 5 min resuelve tickets pendientes de fechas anteriores.
    Cubre 4 casos:
      A) Ticket con carrera_id válido → intenta buscar resultado en equibase/TVG.
      B) Ticket con carrera_id que ya no existe en DB → busca por nombre+numero.
      C) Ticket de hipódromo que nunca estará en nuestro sistema → marca perdedor.
      D) Ticket con >48 h sin resultado (fuente de datos no disponible) → marca perdedor.
    """
    while True:
        time.sleep(INTERVALO_PASADOS)
        try:
            conn = _get_conn()
            hoy  = _hoy_bogota()

            # Todos los tickets pendientes de días anteriores
            # NOTA: NULL NOT IN (...) es falsy en SQLite → usar IS NULL explícito
            tickets_pend = conn.execute("""
                SELECT t.id, t.hipodromo, t.carrera_nombre, t.carrera_id,
                       date(t.fecha) as fecha_t
                  FROM tickets t
                 WHERE t.anulado = 0 AND t.cobrado = 0
                   -- LOS PICK NO. Las tres salidas de este bucle escriben
                   -- 'perdedor' sin mirar el resultado: por tiempo, porque el
                   -- hipodromo no esta, o porque no aparece la carrera. El
                   -- carrera_id de un Pick es solo su PRIMERA pata, asi que
                   -- ninguna de esas tres razones dice nada sobre si el Pick
                   -- gano. Quien sabe resolverlos es _resultado_pick.
                   AND t.tipo NOT IN ('Daily Double','Pick 3','Pick 4','Pick 5','Pick 6')
                   AND (t.resultado IS NULL OR t.resultado = '' OR t.resultado = 'pendiente')
                   AND date(t.fecha) < ?
                   AND date(t.fecha) >= date(?, '-14 days')
                 ORDER BY t.fecha
            """, (hoy, hoy)).fetchall()

            if not tickets_pend:
                conn.close()
                continue

            log.info("[PASADOS] %d ticket(s) pendientes de dias anteriores", len(tickets_pend))

            # Hipódromos válidos en nuestra DB
            hipodromos_validos = {r[0] for r in conn.execute(
                "SELECT nombre FROM hipodromos"
            ).fetchall()}

            fechas_procesadas: set[str] = set()
            cache: dict[str, list] = {}

            ahora_dt = _ahora_bogota()

            for tk in tickets_pend:
                tk_id      = tk["id"]
                hip_nombre = tk["hipodromo"]
                car_nombre = tk["carrera_nombre"]   # "#4 Stakes" o "#1 Carrera 1 · Harness"
                car_id     = tk["carrera_id"]
                fecha_t    = tk["fecha_t"]

                # Caso D: timeout — ticket pendiente más de HORAS_TIMEOUT_TICKET horas
                try:
                    fecha_dt = datetime.strptime(fecha_t, "%Y-%m-%d")
                    horas_pendiente = (ahora_dt - fecha_dt).total_seconds() / 3600
                except Exception:
                    horas_pendiente = 0
                # NUNCA PERDEDOR SIN HABER VISTO EL RESULTADO. Danny (19 nov
                # 2026): un ganador marcado perdedor es de lo mas grave. Estos
                # tres casos (por tiempo, pista que no esta, carrera que no
                # aparece) escribian 'perdedor' a ciegas. Ahora se quedan en
                # pendiente —que es la verdad— y se anota una vez.
                if horas_pendiente >= HORAS_TIMEOUT_TICKET:
                    if tk_id not in _pasados_avisados:
                        _pasados_avisados.add(tk_id)
                        log.warning("[PASADOS] Ticket #%d — %s %s — lleva %.0fh sin resultado: queda PENDIENTE (revisar a mano)",
                                    tk_id, hip_nombre, car_nombre, horas_pendiente)
                    continue

                # Caso C: hipódromo no está en nuestro sistema (pista internacional eliminada)
                if hip_nombre not in hipodromos_validos:
                    if tk_id not in _pasados_avisados:
                        _pasados_avisados.add(tk_id)
                        log.warning("[PASADOS] Ticket #%d — hipódromo '%s' no está en el sistema: queda PENDIENTE",
                                    tk_id, hip_nombre)
                    continue

                # Caso B: carrera_id no existe en DB (ID stale de DB reseteada)
                car_existe = False
                if car_id:
                    car_existe = bool(conn.execute(
                        "SELECT 1 FROM carreras WHERE id=?", (car_id,)
                    ).fetchone())

                if car_id and not car_existe:
                    # Intentar encontrar la carrera por nombre de hipódromo + número
                    import re as _re
                    m = _re.match(r"#(\d+)", car_nombre or "")
                    num_car = int(m.group(1)) if m else None
                    if num_car:
                        nueva_car = conn.execute("""
                            SELECT c.id, h.codigo FROM carreras c
                              JOIN hipodromos h ON h.id=c.id_hipodromo
                             WHERE h.nombre=? AND c.numero=? AND c.fecha=?
                        """, (hip_nombre, num_car, fecha_t)).fetchone()
                        if nueva_car:
                            log.info("[PASADOS] Ticket #%d — reparando carrera_id %d→%d",
                                     tk_id, car_id, nueva_car[0])
                            conn.execute(
                                "UPDATE tickets SET carrera_id=? WHERE id=?",
                                (nueva_car[0], tk_id)
                            )
                            conn.commit()
                            car_id = nueva_car[0]
                            car_existe = True
                        else:
                            # No se puede encontrar la carrera → perdedor
                            if tk_id not in _pasados_avisados:
                                _pasados_avisados.add(tk_id)
                                log.warning("[PASADOS] Ticket #%d — carrera_id=%d no existe y no hay alternativa: queda PENDIENTE",
                                            tk_id, car_id)
                            continue

                # Caso A: intentar procesar carrera normal si aún no lo hemos hecho
                if car_existe and fecha_t not in fechas_procesadas:
                    fechas_procesadas.add(fecha_t)
                    rows = conn.execute("""
                        SELECT c.id, h.codigo, c.numero FROM carreras c
                          JOIN hipodromos h ON c.id_hipodromo = h.id
                         WHERE c.fecha = ?
                         ORDER BY h.codigo, c.numero
                    """, (fecha_t,)).fetchall()
                    for row in rows:
                        _procesar_carrera(conn, row[0], row[1], row[2], fecha_t, cache)

            conn.close()
        except Exception as exc:
            log.warning("[PASADOS] %s", exc)


# ── Hilo 6: Recarga automática a las 10 AM y 2 PM ───────────────────────────

_recargas_hechas: set[str] = set()  # "YYYY-MM-DD_HH" para no repetir

def _hilo_recarga():
    """
    A las 10:00 y 14:00 de cada día vuelve a correr el orquestador completo.
    Cada hora entre 14:00-23:00 actualiza horas de carreras de harness (USTA da
    'Off Time' real solo después de que la carrera corre, no al inicio del día).
    """
    while True:
        time.sleep(60)
        try:
            ahora = _ahora_bogota()
            hora  = ahora.hour
            hoy   = _ahora_bogota().date().isoformat()

            # Recarga completa 10:00 y 14:00
            if hora in (10, 14):
                clave = f"{hoy}_{hora}"
                if clave not in _recargas_hechas:
                    _recargas_hechas.add(clave)
                    log.info("[RECARGA] Lanzando carga diaria adicional (hora=%d)...", hora)
                    import orquestador as orq
                    try:
                        res = orq.carga_diaria()
                        log.info("[RECARGA] Completada: %d carreras / %d caballos",
                                 res.get("carreras", 0), res.get("caballos", 0))
                    except Exception as exc:
                        log.warning("[RECARGA] Error en carga_diaria: %s", exc)

            # Actualizar horas de harness cada hora entre 15:00-23:00
            # USTA actualiza las "Off Time" reales conforme corren las carreras
            elif 15 <= hora <= 23:
                clave = f"{hoy}_harness_{hora}"
                if clave not in _recargas_hechas:
                    _recargas_hechas.add(clave)
                    log.info("[RECARGA] Actualizando horas de harness (hora=%d)...", hora)
                    try:
                        _actualizar_horas_harness(hoy)
                    except Exception as exc:
                        log.warning("[RECARGA] Error actualizando harness: %s", exc)

        except Exception as exc:
            log.debug("[RECARGA] %s", exc)


def _actualizar_horas_harness(fecha: str):
    """Re-scrapea las horas de carreras de harness y actualiza la DB sin tocar caballos."""
    import scraper_harness as h
    import orquestador as orq
    conn = sqlite3.connect(DB_NAME, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.row_factory = sqlite3.Row
    actualizados = 0
    for codigo in h.NUESTRO_A_USTA:
        carreras = h.get_entries(fecha, codigo)
        if not carreras:
            continue
        hip = conn.execute("SELECT id FROM hipodromos WHERE codigo=?", (codigo,)).fetchone()
        if not hip:
            continue
        for car in carreras:
            hora_nueva = car.get("hora", "")
            if not hora_nueva:
                continue
            # HORA_UTC TAMBIEN. Esto actualizaba solo `hora` -lo que se lee en
            # pantalla- y dejaba `hora_utc` -lo que decide si la carrera esta
            # abierta o cerrada- con el valor viejo. Las dos se separaban y la
            # pista quedaba mostrando una hora y cerrando por otra: es lo que
            # Danny vio en Hoosier Park el 4 sep 2026, "todas las carreras como
            # cerradas, desordenadas y con horas erroneas".
            #
            # Se usa la MISMA funcion del orquestador para no tener dos maneras
            # distintas de calcular lo mismo.
            hora_utc = orq._calcular_hora_utc(fecha, hora_nueva, codigo)
            # Y LA CARATULA SALE DEL INSTANTE, igual que en el orquestador.
            #
            # Danny (19 sep 2026), despues de arreglarlo alla: "Northfield,
            # Scioto, Hoosier y Tioga, todas tienen problemas de horario"... y
            # seguian volviendo tras repararlas.
            #
            # `hora_nueva` es la hora del RELOJ DE LA PISTA, que es como la
            # publica USTA. El orquestador ya la convertia a la de Colombia antes
            # de guardar, pero ESTE camino —que corre cada pocos minutos— la
            # volvia a escribir cruda, y deshacia el arreglo unos minutos despues.
            # Dos sitios escribiendo el mismo dato con reglas distintas: el que
            # corre mas seguido gana.
            _vista = hora_nueva
            if hora_utc and _TZ_BOGOTA is not None:
                try:
                    _i = datetime.fromisoformat(str(hora_utc).replace("Z", "+00:00"))
                    if _i.tzinfo is None:
                        _i = _i.replace(tzinfo=timezone.utc)
                    _vista = _i.astimezone(_TZ_BOGOTA).strftime("%I:%M %p").lstrip("0")
                except Exception:
                    pass
            conn.execute(
                "UPDATE carreras SET hora=?, hora_utc=COALESCE(?, hora_utc) "
                "WHERE id_hipodromo=? AND fecha=? AND numero=?",
                (_vista, hora_utc, hip["id"], fecha, car["numero_carrera"])
            )
            actualizados += 1
        conn.commit()
    conn.close()
    log.info("[RECARGA] Horas harness actualizadas: %d carreras", actualizados)


# ── Hilo 7: Multi-fuente (Racing Post + Oddschecker) ─────────────────────────

def _norm_pista_multi(nombre: str) -> str:
    if not nombre:
        return ""
    s = nombre.lower()
    s = s.replace(" ", "").replace("-", "").replace("'", "")
    for a, b in [("á","a"),("é","e"),("í","i"),("ó","o"),("ú","u"),("ñ","n")]:
        s = s.replace(a, b)
    return s

def _carreras_candidatas_multi_fuente(conn, fecha: str, ventana_segundos: int = 300) -> list:
    """Carreras de hoy dentro de la ventana de cierre (default 5 min)."""
    ahora_utc = datetime.now(timezone.utc)
    rows = conn.execute("""
        SELECT c.id, h.codigo, h.nombre, c.numero, c.hora, c.hora_utc
          FROM carreras c
          JOIN hipodromos h ON h.id = c.id_hipodromo
         WHERE c.fecha = ?
           AND c.id NOT IN (SELECT id_carrera FROM pagos_carrera WHERE ganador_num != '')
    """, (fecha,)).fetchall()
    candidatos = []
    for r in rows:
        # Con la caratula esto elegia las carreras equivocadas: la ventana de
        # cierre son 5 minutos y el error era de una hora para arriba.
        hora_dt_utc = _instante_utc(_col(r, "hora_utc"), fecha,
                                    r["hora"] or "00:00", r["codigo"])
        if hora_dt_utc is None:
            continue
        diff = (hora_dt_utc - ahora_utc).total_seconds()
        if 0 <= diff <= ventana_segundos:
            candidatos.append(dict(r))
    return candidatos


def _escribir_multi_fuente(pistas_dict: dict):
    try:
        data = {"ts": _time.time(), "pistas": pistas_dict}
        with open(MULTI_FUENTE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        log.warning("[MULTI_FUENTE] Error escribiendo: %s", e)


_mf_ignoradas: set = set()


def _hilo_multi_fuente():
    """Cada 5 seg consulta RP/OC para carreras próximas a cerrar y escribe multi_fuente_off.json."""
    import scraper_racingpost as rp
    import scraper_oddschecker as oc

    while True:
        try:
            fecha = _hoy_bogota()
            conn = _get_conn()
            candidatos = _carreras_candidatas_multi_fuente(conn, fecha, ventana_segundos=300)
            conn.close()

            if not candidatos:
                time.sleep(5)
                continue

            cambios: dict[str, dict[str, str]] = {}
            for c in candidatos:
                codigo = c.get("codigo", "")
                numero = c.get("numero", 0)
                nombre = c.get("nombre", "")
                if not codigo or not numero:
                    continue

                hora_str = c.get("hora") or "18:05"
                try:
                    cerrada_rp = rp.get_race_status(codigo, numero, fecha)
                except Exception:
                    cerrada_rp = None
                try:
                    cerrada_oc = oc.get_race_status(codigo, numero, fecha, hora_str)
                except Exception:
                    cerrada_oc = None

                # NUNCA ANTES DE LA HORA PAUTADA. Danny (19 nov 2026): "lo que no
                # puede pasar es cerrar una carrera antes de la hora pautada a
                # menos que salga como suspendida". Racing Post / Oddschecker la
                # dan "cerrada" en cuanto entra en sus ultimos 5 minutos: cerraron
                # Evangeline 1-7 el 18 nov y la 1 el 19 nov, 5 a 10 min antes de
                # largar (TVG la dio salida a las 18:38, pautada 18:35).
                if cerrada_rp or cerrada_oc:
                    _h_pautada = _instante_utc(c.get("hora_utc"), fecha,
                                               c.get("hora") or "00:00", codigo)
                    if _h_pautada is not None and datetime.now(timezone.utc) < _h_pautada:
                        if (codigo, numero) not in _mf_ignoradas:
                            _mf_ignoradas.add((codigo, numero))
                            log.info("[MULTI-FUENTE] %s %s IGNORADA: dice cerrada antes de su hora",
                                     codigo, numero)
                        continue
                    norm = _norm_pista_multi(nombre or codigo)
                    pistas = cambios.setdefault(norm, {})
                    pistas[str(numero)] = "Closed"

            if cambios:
                _escribir_multi_fuente(cambios)
                log.info("[MULTI-FUENTE] Actualizado: %d pistas, %d carreras cerradas",
                         len(cambios), sum(len(v) for v in cambios.values()))
        except Exception as exc:
            log.debug("[MULTI-FUENTE] %s", exc)

        time.sleep(5)


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # UNA SOLA COPIA. El 15 ago 2026 había TRES de estas corriendo a la vez, 302 MB
    # entre las tres. Y no era solo memoria: las tres consultaban las mismas
    # fuentes —el triple de tráfico, que es como a uno lo terminan bloqueando— y
    # escribían en la misma base pisándose.
    try:
        if APP_DIR_ST not in sys.path:
            sys.path.insert(0, APP_DIR_ST)
        from instancia_unica import solo_una_copia
        if not solo_una_copia("daemon_resultados"):
            log.warning("Ya hay otro daemon de resultados corriendo. Saliendo.")
            sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        pass      # sin candado se sigue igual: un duplicado es mejor que no arrancar

    log.info("=" * 60)
    log.info("Daemon de resultados iniciado")
    log.info("  TVG status poll:  cada %ds", INTERVALO_TVG_STATUS)
    log.info("  OTB poll:         cada %ds (tracks: %s)", INTERVALO_OTB_POLL, sorted(TVG_SIN_COBERTURA))
    log.info("  Fallback:         cada 60s")
    log.info("  Scratches:        cada %ds", INTERVALO_SCRATCHES)
    log.info("  Recarga:          a las 10:00 y 14:00")
    log.info("  Multi-fuente:     cada 5s (Racing Post + Oddschecker)")
    log.info("=" * 60)

    # Pre-cargar carreras ya procesadas para no re-procesar al arrancar
    try:
        conn0 = _get_conn()
        ya = conn0.execute(
            "SELECT id_carrera FROM pagos_carrera WHERE ganador_num != ''"
        ).fetchall()
        with _lock:
            _ya_procesadas.update(r[0] for r in ya)
        conn0.close()
        log.info("Cargadas %d carreras ya procesadas", len(_ya_procesadas))
    except Exception as e:
        log.warning("No se pudo pre-cargar procesadas: %s", e)

    # Carga inicial: si no hay datos de hoy en la DB, cargarlos antes de arrancar hilos
    try:
        conn0b = _get_conn()
        hoy_str = _hoy_bogota()
        n_hoy = conn0b.execute(
            "SELECT COUNT(*) FROM carreras WHERE fecha=?", (hoy_str,)
        ).fetchone()[0]
        conn0b.close()
        if n_hoy == 0:
            log.info("[ARRANQUE] No hay datos para %s — lanzando carga diaria inicial...", hoy_str)
            import orquestador as orq
            try:
                res = orq.carga_diaria(hoy_str)
                log.info("[ARRANQUE] Carga inicial completada: %s carreras / %s caballos",
                         res.get("carreras", 0), res.get("caballos", 0))
            except Exception as exc:
                log.warning("[ARRANQUE] Error en carga inicial: %s", exc)
        else:
            log.info("[ARRANQUE] DB tiene %d carreras para hoy (%s) — omitiendo carga inicial",
                     n_hoy, hoy_str)
    except Exception as exc:
        log.warning("[ARRANQUE] Error verificando datos de hoy: %s", exc)

    _arrancar_tvg_en_vivo()      # TVG avisa en vivo (ver escucha_viva.py)
    _HILOS_DEF = [
        ("tvg-status", _hilo_tvg_status),
        ("otb-poll",   _hilo_otb_poll),
        ("fallback",   _hilo_fallback),
        ("scratches",  _hilo_scratches),
        ("pasados",    _hilo_pasados),
        ("recarga",    _hilo_recarga),
        ("multi-fuente", _hilo_multi_fuente),
    ]

    def _new_hilo(nombre, fn):
        h = threading.Thread(target=fn, daemon=True, name=nombre)
        h.start()
        return h

    hilos = {nombre: _new_hilo(nombre, fn) for nombre, fn in _HILOS_DEF}
    for nombre in hilos:
        log.info("Hilo iniciado: %s", nombre)

    log.info("Todos los hilos activos. Ctrl+C para detener.")
    _hilos_fn = dict(_HILOS_DEF)
    try:
        while True:
            time.sleep(30)
            activos = 0
            for nombre, h in list(hilos.items()):
                if h.is_alive():
                    activos += 1
                else:
                    log.warning("Hilo '%s' muerto — reiniciando...", nombre)
                    hilos[nombre] = _new_hilo(nombre, _hilos_fn[nombre])
            log.debug("Heartbeat — %d/%d hilos activos, %d carreras procesadas",
                      activos, len(hilos), len(_ya_procesadas))
    except KeyboardInterrupt:
        log.info("Daemon detenido por usuario.")