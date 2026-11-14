"""
Orquestador principal de StableTrack Pro — Scraper.

Reglas:
  - Escribe en C:\\Users\\ASUS\\Desktop\\stabletrack\\stabletrack.db
  - NO modifica la tabla 'tickets' existente
  - Crea tablas solo si no existen (CREATE TABLE IF NOT EXISTS)
  - Usa INSERT OR IGNORE / INSERT OR REPLACE para no borrar datos previos
  - Guarda logs completos en logs/orquestador.log
"""

import io
import json
import re
import logging
import os          # el cerrojo de la carga diaria vive en un archivo
import logging.handlers
import sqlite3
import time
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    _TZ_BOGOTA = ZoneInfo("America/Bogota")
except Exception:
    # En Windows puede faltar el paquete tzdata: pip install tzdata
    _TZ_BOGOTA = None


def _ahora_bogota() -> datetime:
    """
    Hora actual SIEMPRE en zona horaria de Bogotá (COT, UTC-5 fijo, sin DST),
    sin importar cómo esté configurado el reloj/zona horaria de esta máquina
    (importante cuando esto corre en un VPS que puede no estar en hora local).
    """
    if _TZ_BOGOTA is not None:
        return datetime.now(_TZ_BOGOTA).replace(tzinfo=None)
    # Respaldo si falta tzdata: calcular UTC-5 manualmente
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5)


def _hoy_bogota() -> str:
    return _ahora_bogota().date().isoformat()


def _hora_track_a_utc(fecha: str, hora_str: str, codigo: str) -> datetime | None:
    """
    Convierte fecha+hora — publicadas en la hora LOCAL REAL del track (según
    TIMEZONE_HIPODROMOS en config.py) — a un datetime UTC real y correcto,
    usando zoneinfo (maneja horario de verano automáticamente, sin
    aproximaciones). Devuelve None si no se puede parsear.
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
    # SI LA PISTA NO ESTA EN LA LISTA, SE DICE. No se calla.
    #
    # Danny (16 sep 2026): "la solucion a todo eso es que las fuentes deben leer
    # directamente desde la pagina y no desde una lista externa que tu creaste
    # hace 3 meses". Tiene razon, y por eso este camino YA CASI NO SE USA: desde
    # el arreglo de las horas, el instante viene tal cual de TVG
    # (`hora_utc_fuente`) y esto solo corre cuando la fuente no lo manda.
    #
    # Pero `TIMEZONE_HIPODROMOS` tiene 108 pistas y hoy corrieron 68, de las
    # cuales 47 NO estan en ella. Si TVG dejara de mandar el instante, esas 47
    # caerian a "America/New_York" —hasta 14 horas de error para una australiana—
    # y no habria ni una linea en ningun lado diciendolo. Un valor por defecto
    # que se aplica en silencio es una mentira que nadie puede ver.
    # Tres escalones: la lista exacta, el pais, y Nueva York. Ver
    # `zona_de_pista` en config.py: con el pais, una australiana deja de caer en
    # Nueva York (14 horas) y cae en Sydney (dos, como mucho, entre estados).
    tz_nombre, _de_donde = zona_de_pista(codigo, _pais_de_pista(codigo))
    if _de_donde == "defecto":
        log.warning("La pista %s no esta en la lista de zonas NI trae pais: se le "
                    "pone hora de Nueva York, que puede estar MUY equivocada.",
                    codigo)
    elif _de_donde == "pais":
        log.info("La pista %s no esta en la lista de zonas: se usa la de su pais "
                 "(%s).", codigo, tz_nombre)
    try:
        tz_track = ZoneInfo(tz_nombre)
    except Exception:
        log.warning("Huso horario desconocido para %s (%r): se cae a Nueva York.",
                    codigo, tz_nombre)
        tz_track = ZoneInfo("America/New_York")
    dt_track_aware = dt_naive.replace(tzinfo=tz_track)
    return dt_track_aware.astimezone(timezone.utc)


_PAIS_CACHE = {}


def _pais_de_pista(codigo: str) -> str:
    """El pais que la fuente le puso a esa pista, desde la base. En memoria: esto
    se pregunta una vez por pista y corrida."""
    cod = (codigo or "").strip().upper()
    if cod in _PAIS_CACHE:
        return _PAIS_CACHE[cod]
    pais = ""
    try:
        conn = sqlite3.connect(DB_NAME, timeout=10)
        fila = conn.execute("SELECT pais FROM hipodromos WHERE codigo = ?", (cod,)).fetchone()
        conn.close()
        pais = (fila[0] if fila else "") or ""
    except Exception:
        pais = ""
    _PAIS_CACHE[cod] = pais
    return pais


import scraper_tvg as tvg


def _tracks_de_todas_las_fuentes():
    """La UNION de los hipodromos que ve cada fuente, sin repetir.

    Antes esto era `LISTA_HIPODROMOS`, una lista FIJA escrita a mano en
    config.py: lo que no estuviera ahi no llegaba nunca a la base, por mas que el
    cajero lo estuviera viendo. El 13 ago 2026 eran 22 hipodromos guardados
    contra 55 en vivo.

    OJO CON LO QUE ESTO **NO** ES. Es la lista de hipodromos que TVG tiene ABIERTOS
    en este momento, y encoge segun avanza el dia: el 19 sep a las 21:00 daba 65 y
    el 20 sep a las 09:00 daba 37, porque las reuniones de la madrugada ya habian
    terminado y TVG las quita. Si la maquina estuvo apagada mientras corrian, esas
    pistas no vuelven a ofrecerse nunca. De ahi salen las carreras que se quedan
    sin dividendos; quien vuelve por ellas es la recuperacion de rezagadas del
    daemon de resultados, no esta funcion.

    Ninguna fuente contiene a la otra —ese dia TVG daba 55 y la lista fija tenia
    104, y solo 22 de esos 104 respondian—, asi que se suman todas y despues cada
    una aporta lo que tenga. El que ya vino de una fuente no se pisa con el de
    otra: manda el primero que lo trajo.
    """
    salida, vistos = [], set()
    # HRN se quito el 15 ago 2026. Aportaba 85 pistas que TVG no tiene, pero
    # devuelve CERO carreras para todas —comprobado con hoy, mañana y pasado—,
    # asi que esas pistas entraban a la base como filas vacias: hipodromos sin
    # jornada, que despues hay que filtrar en todas las pantallas.
    for nombre_fuente, fn in (("TVG", tvg.get_tracks),):
        try:
            encontrados = fn() or []
        except Exception as e:
            log.warning("   %s no pudo dar la lista de hipodromos: %s", nombre_fuente, e)
            continue
        nuevos = 0
        for t in encontrados:
            cod = (t.get("codigo") or "").strip().upper()
            if not cod or cod in vistos:
                continue
            vistos.add(cod)
            salida.append(t)
            nuevos += 1
        log.info("   %-10s aporta %3d hipodromos (%d nuevos)", nombre_fuente,
                 len(encontrados), nuevos)
    return salida
import scraper_harness as harness
import scraper_betfair as betfair
from config import (
    LISTA_HIPODROMOS,
    NOMBRE_HIPODROMOS,
    TIMEZONE_HIPODROMOS,
    zona_de_pista,
    DELAY_ENTRE_PETICIONES,
    DELAY_LOTE,
    DB_NAME,
    DATA_DIR,
    LOG_ORQUESTADOR,
    LOGS_DIR,
)

# ── Logging ───────────────────────────────────────────────────────────────────

def _setup_logging() -> logging.Logger:
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logger = logging.getLogger("orquestador")
    logger.setLevel(logging.DEBUG)

    # Consola
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    # Archivo rotativo (10 MB × 5 backups)
    fh = logging.handlers.RotatingFileHandler(
        LOG_ORQUESTADOR, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    return logger


log = _setup_logging()

# ── Base de datos ─────────────────────────────────────────────────────────────

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS hipodromos (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo  TEXT    UNIQUE NOT NULL,
    nombre  TEXT    NOT NULL,
    pais    TEXT    NOT NULL DEFAULT 'USA'
);

CREATE TABLE IF NOT EXISTS carreras (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    id_hipodromo    INTEGER NOT NULL REFERENCES hipodromos(id),
    fecha           TEXT    NOT NULL,
    numero          INTEGER NOT NULL,
    hora            TEXT,
    hora_utc        TEXT,
    distancia       TEXT,
    superficie      TEXT,
    UNIQUE(id_hipodromo, fecha, numero)
);

CREATE TABLE IF NOT EXISTS participantes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    id_carrera      INTEGER NOT NULL REFERENCES carreras(id),
    numero_caballo  TEXT    NOT NULL,
    nombre_caballo  TEXT,
    jinete          TEXT,
    entrenador      TEXT,
    peso            TEXT,
    odds            TEXT,
    retirado        INTEGER NOT NULL DEFAULT 0,
    UNIQUE(id_carrera, numero_caballo)
);

CREATE TABLE IF NOT EXISTS mercados (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    id_carrera    INTEGER NOT NULL UNIQUE REFERENCES carreras(id),
    win           INTEGER NOT NULL DEFAULT 0,
    place         INTEGER NOT NULL DEFAULT 0,
    show          INTEGER NOT NULL DEFAULT 0,
    exacta        INTEGER NOT NULL DEFAULT 0,
    trifecta      INTEGER NOT NULL DEFAULT 0,
    superfecta    INTEGER NOT NULL DEFAULT 0,
    daily_double  INTEGER NOT NULL DEFAULT 0,
    pick3         INTEGER NOT NULL DEFAULT 0,
    pick4         INTEGER NOT NULL DEFAULT 0,
    pick5         INTEGER NOT NULL DEFAULT 0,
    pick6         INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pagos_carrera (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    id_carrera          INTEGER NOT NULL UNIQUE REFERENCES carreras(id),
    ganador_num         TEXT,
    ganador_nombre      TEXT,
    segundo_num         TEXT,
    tercero_num         TEXT,
    cuarto_num          TEXT,
    pago_win            REAL,
    pago_place          REAL,
    pago_show           REAL,
    exacta_nums         TEXT,
    pago_exacta         REAL,
    trifecta_nums       TEXT,
    pago_trifecta       REAL,
    superfecta_nums     TEXT,
    pago_superfecta     REAL,
    fecha_resultado     TEXT,
    -- EMPATE (dead heat): cuando dos caballos comparten puesto, la pista paga
    -- VARIAS combinaciones y varios dividendos, y las columnas de arriba solo
    -- tienen sitio para uno. Aca va todo lo que publico la fuente, en JSON.
    -- Vacio en las carreras normales, que son casi todas. Ver empates.py.
    empate              TEXT DEFAULT ''
);
"""


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    # Migración: agrega hora_utc si la tabla 'carreras' ya existía sin esa columna
    try:
        conn.execute("ALTER TABLE carreras ADD COLUMN hora_utc TEXT")
    except sqlite3.OperationalError:
        pass  # la columna ya existe
    # Migración: el empate, en las bases que ya existían sin esa columna.
    try:
        conn.execute("ALTER TABLE pagos_carrera ADD COLUMN empate TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    log.debug("Esquema verificado/creado en: %s", DB_NAME)


def _upsert_hipodromo(conn: sqlite3.Connection, codigo: str, nombre: str, pais: str = "USA") -> int:
    """Guarda la pista, y CORRIGE el pais si el que llega es mejor que el guardado.

    Antes esto era solo `INSERT OR IGNORE`: la primera fuente que nombrara una
    pista le fijaba el pais PARA SIEMPRE. Y dos de las fuentes -Equibase y HRN-
    le ponen "USA" a todo lo que listan sin mirar, porque sus listas son de
    Estados Unidos. Resultado medido el 23 oct 2026: tres pistas llamadas
    "Ascot", dos "Gore", dos "Warwick" y un "Japan - Hanshin RC", todas
    guardadas como USA. El pais elige huso horario cuando la pista no esta en
    la lista exacta (ver `zona_de_pista`), asi que eso son horas de error.

    La regla para corregir es estrecha a proposito, para que una fuente que no
    sabe no pise a una que si:
      · si lo guardado esta vacio, entra cualquier cosa que no lo este;
      · si lo guardado es "USA" y llega algo distinto y concreto, gana lo nuevo,
        porque "USA" es justamente el valor que esas fuentes ponen por defecto;
      · "USA" que llega NUNCA pisa un pais ya concreto.
    """
    conn.execute(
        "INSERT OR IGNORE INTO hipodromos (codigo, nombre, pais) VALUES (?, ?, ?)",
        (codigo, nombre, pais),
    )
    nuevo = (pais or "").strip().upper()
    if nuevo and nuevo != "USA":
        fila = conn.execute("SELECT pais FROM hipodromos WHERE codigo = ?",
                            (codigo,)).fetchone()
        viejo = ((fila[0] if fila else "") or "").strip().upper()
        if viejo in ("", "USA") and viejo != nuevo:
            conn.execute("UPDATE hipodromos SET pais = ? WHERE codigo = ?",
                         (nuevo, codigo))
            log.info("Pista %s: el pais pasa de %r a %r (lo dijo la fuente).",
                     codigo, viejo or "(vacio)", nuevo)
    conn.commit()
    return conn.execute(
        "SELECT id FROM hipodromos WHERE codigo = ?", (codigo,)
    ).fetchone()[0]


def _hora_utc_desde_mtp(mtp) -> str | None:
    """El instante de largada a partir de los MINUTOS QUE FALTAN.

    Danny (17 sep 2026): "es tan sencillo como saber la hora actual de colombia,
    ver la hora que marca en tvg y hacer el calculo matematico para saber la
    hora real de una carrera sin importar su zona horaria".

    Tiene razon, y esto lo hace literal: ahora + los minutos que faltan. No hace
    falta saber en que pais esta la pista, ni si alla es de dia o de noche, ni si
    tienen horario de verano. Un dato que no se necesita no se puede equivocar.

    Se redondea al medio minuto porque `mtp` viene en minutos enteros: pedir mas
    precision de la que trae el dato seria inventarla.
    """
    try:
        m = int(mtp)
    except (TypeError, ValueError):
        return None
    # CERO NO SIRVE, Y ES LA TRAMPA. TVG deja `mtp: 0` en las carreras que YA
    # corrieron —comprobado el 17 sep: Albuquerque c1 habia salido a las 19:35 y
    # seguia con mtp 0 a las 22:53—, asi que tomarlo al pie de la letra le pondria
    # a una carrera de hace tres horas la hora de AHORA. Solo vale hacia adelante.
    #
    # Con esa regla es exacto: de las 196 carreras futuras del feed, NINGUNA se
    # aparta mas de medio minuto del postTime real.
    if m < 1 or m > 1440:          # mas de un dia no es un "faltan N minutos"
        return None
    return (datetime.now(timezone.utc).replace(second=30, microsecond=0)
            + timedelta(minutes=m)).isoformat()


def _calcular_hora_utc(fecha: str, hora_str: str, codigo: str = "",
                       mtp=None) -> str | None:
    """El instante de largada en UTC, por el camino mas seguro que haya.

        1. los MINUTOS QUE FALTAN (`mtp`), si la fuente los manda: pura resta
           contra el reloj, sin zonas horarias de por medio
        2. si no, la hora de reloj interpretada en la zona de la pista, que es
           donde hace falta acertar con el pais (ver `zona_de_pista`)

    Antes solo existia el segundo, y por eso una lista de zonas incompleta podia
    dejar una carrera con 14 horas de error.
    """
    por_mtp = _hora_utc_desde_mtp(mtp)
    if por_mtp:
        return por_mtp
    dt_utc = _hora_track_a_utc(fecha, hora_str, codigo)
    return dt_utc.isoformat() if dt_utc is not None else None


# CARRERAS DE OTRO PAIS COLGADAS DE UNA PISTA DE ESTADOS UNIDOS O CANADA.
#
# Danny (13 nov 2026): "eso de Laurel esta raro porque me parece que es una
# carrera en Chile o algo asi, eso no puede pasar". Tenia razon: TVG y
# TwinSpires le pegan a la cartelera de Laurel Park carreras de Chile o de Brasil
# (el 13 nov, de la 11 a la 16: handicaps de 1000 metros con caballos "(Chi)";
# el 4 y el 25 oct, de la 11 a la 14 con caballos "(Brz)"), y aqui salian como
# "Laurel Park #11". Stake no las tiene en Laurel, asi que nunca les llegaba el
# cierre de Stake. Revisado octubre y noviembre entero: solo pasa en Laurel.
#
# Se reconocen por las dos cosas juntas: distancia en METROS (las de galope de
# alla se miden en furlongs o millas; el trote de alla tambien usa metros, por
# eso no basta con eso) y la MAYORIA de los caballos con pais sudamericano.
_PAISES_SUDAMERICA = {"chi", "arg", "uru", "per", "brz", "bra", "pan", "ven",
                      "col", "ecu", "mex", "par"}
_PAISES_NORTEAMERICA = {"", "usa", "us", "estados unidos", "canada", "canadá", "can", "ca"}


def _es_carrera_de_otro_pais(pais_pista, distancia, nombres) -> bool:
    """True si esa carrera, en una pista de Estados Unidos o Canada, en realidad
    es de Sudamerica (ver arriba)."""
    if str(pais_pista or "").strip().lower() not in _PAISES_NORTEAMERICA:
        return False
    if not re.search(r"\d\s*(mtr|mts|m)\b", str(distancia or "").lower()):
        return False
    nombres = [str(n or "") for n in (nombres or []) if n]
    if not nombres:
        return False
    sud = 0
    for n in nombres:
        m = re.search(r"\((\w{2,3})\)\s*$", n)
        if m and m.group(1).lower() in _PAISES_SUDAMERICA:
            sud += 1
    return sud * 2 > len(nombres)


def _cartelera_coherente(carreras) -> tuple[bool, str]:
    """(va_bien, motivo). Las horas de una jornada SUBEN con el numero de carrera.

    La 7 no puede arrancar antes que la 6. Parece obvio, pero nadie lo comprobaba:
    el 4 sep 2026 Hoosier Park quedo guardado con la 6 a las 6:37 PM y la 7 a las
    5:36 PM, y con eso el programa dio por cerradas carreras que no habian corrido.

    Empates SI valen: dos carreras pueden compartir post time (Hoosier tenia dos
    a las 7:25 PM ese mismo dia, y era correcto).

    Las carreras sin hora no cuentan: faltar un dato no es lo mismo que tenerlo mal.

    SE COMPARAN INSTANTES, NO HORAS DEL RELOJ. Esto miraba solo `hora` —un texto
    como "11:55 PM"— y se le caia la fecha. Una jornada que cruza la medianoche
    (11:55 PM la 1, 12:36 AM la 2) parecia entonces imposible, y la pista entera
    se descartaba SIN GUARDAR NI UNA CARRERA. El 5 sep 2026 eran 26 pistas en un
    dia —Japon, Australia, Hong Kong, Suecia, casi todas las de afuera— dando
    vueltas en el log cada dos minutos sin que nadie las viera en la base.

    Con `hora_utc` (que trae el instante completo) eso deja de pasar. El texto
    solo se usa cuando no hay `hora_utc`, que es el caso de la fuente USTA.
    """
    from datetime import datetime as _dt
    vistos = []
    for c in sorted(carreras, key=lambda x: int(x.get("numero_carrera") or 0)):
        num = int(c.get("numero_carrera") or 0)
        crudo = (c.get("hora_utc") or "").strip()
        if crudo:
            try:
                vistos.append((num, _dt.fromisoformat(crudo.replace("Z", "+00:00")),
                               (c.get("hora") or crudo)))
                continue
            except ValueError:
                pass
        h = (c.get("hora") or "").strip()
        if not h:
            continue
        for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M"):
            try:
                vistos.append((num, _dt.strptime(h, fmt), h))
                break
            except ValueError:
                continue
    # Los dos formatos no se pueden comparar entre si (uno lleva huso y el otro
    # no). Si en la misma cartelera aparecen mezclados, no se juzga: no hay con
    # que, y descartar por no poder comprobar es justo el error que se arreglo.
    if len({t.tzinfo is None for _n, t, _h in vistos}) > 1:
        return True, ""
    for (n1, t1, h1), (n2, t2, h2) in zip(vistos, vistos[1:]):
        if t2 < t1:
            return False, "la carrera %d (%s) sale ANTES que la %d (%s)" % (n2, h2, n1, h1)
    return True, ""


def _upsert_carrera(
    conn: sqlite3.Connection,
    id_hip: int, fecha: str, numero: int,
    hora: str, distancia: str, superficie: str,
    codigo: str = "", hora_utc_fuente: str = "", mtp=None,
) -> int:
    # SI LA FUENTE YA SABE EL INSTANTE, SE USA TAL CUAL.
    #
    # `_calcular_hora_utc` lee el TEXTO de `hora` y lo interpreta como la hora
    # local del hipodromo. Eso vale para USTA, que publica en la hora de la
    # pista; NO vale para TVG, cuyo `hora` ya viene en hora de COLOMBIA — y como
    # TVG es hoy la fuente de casi todo, casi toda la base quedaba con la
    # `hora_utc` corrida (ver el comentario largo en scraper_tvg._hora_utc).
    #
    # Adivinar el huso a partir de un texto es fragil hasta cuando acierta:
    # depende de que el codigo este en TIMEZONE_HIPODROMOS, y lo que no este cae
    # en New York por defecto sin decir nada. Cuando la fuente puede dar el
    # instante exacto, no hay nada que adivinar.
    hora_utc = ((hora_utc_fuente or "").strip()
                or _calcular_hora_utc(fecha, hora, codigo, mtp))

    # ── LA HORA QUE SE VE SALE DE LA QUE MANDA, SIEMPRE ─────────────────────
    #
    # Danny (19 sep 2026): "Northfield, Scioto, Hoosier y Tioga, todas tienen
    # problemas de horario"... "eso no puede pasar en NINGUN hipodromo NINGUN
    # dia".
    #
    # Tenia razon, y no era el trote siendo raro: eran 60 minutos EXACTOS en las
    # cuatro y en todas sus carreras. Las cuatro son de USTA, y USTA publica la
    # hora del RELOJ DE LA PISTA. En septiembre el este de EE.UU. va en EDT
    # (UTC-4) y Colombia en UTC-5: una hora de diferencia, clavada.
    #
    # El fallo de fondo era que `hora` y `hora_utc` se guardaban CADA UNA POR SU
    # LADO. En las pistas de TVG las dos salen del mismo postTime y coinciden; en
    # las de USTA, una venia del reloj de la pista y la otra de TVG, y podian
    # decir cosas distintas sin que nada lo impidiera.
    #
    # Se cierra por construccion: si sabemos el instante, la caratula se CALCULA
    # de el. Asi las dos no pueden discrepar — ni hoy, ni en una pista nueva, ni
    # el dia que cambie el horario de verano.
    if hora_utc:
        try:
            _i = datetime.fromisoformat(str(hora_utc).replace("Z", "+00:00"))
            if _i.tzinfo is None:
                _i = _i.replace(tzinfo=timezone.utc)
            hora = _i.astimezone(_TZ_BOGOTA).strftime("%I:%M %p").lstrip("0")
        except Exception:
            pass          # si el instante viene ilegible, se deja lo que habia

    # LA MISMA CARRERA NO PUEDE ESTAR EN DOS DIAS.
    #
    # Danny (22 oct 2026): "si tu dejas abierto el programa de un dia para otro,
    # el no detecta que la fecha cambio con la hora".
    #
    # El fondo es peor que eso y no depende de dejarlo abierto. A TVG se le pide
    # la jornada SIN decirle de que dia: `_cargar_desde_tvg` no manda fecha, y
    # devuelve la que este sirviendo en ese momento. La carga diaria corre pasada
    # la medianoche de Colombia —00:21— y a esa hora en Estados Unidos todavia es
    # AYER: TVG sigue dando la jornada de ayer y nosotros la guardabamos con la
    # fecha de hoy. Resultado: una jornada entera que nace con todas sus carreras
    # ya pasadas, o sea cerradas, y que no se puede ni vender ni pagar. Es lo que
    # Danny vio en dos pistas de Estados Unidos.
    #
    # Medido el 22 oct 2026: 5.683 carreras duplicadas en la base, cada una
    # guardada bajo dos fechas distintas con el MISMO instante. Pasa todos los
    # dias desde el principio.
    #
    # El instante es lo que decide: dos carreras de la misma pista con el mismo
    # numero y el mismo instante no son dos carreras, son una. Si ya esta
    # guardada con otra fecha, esta es la copia y no se crea.
    if hora_utc:
        _ya = conn.execute(
            """SELECT fecha FROM carreras
                WHERE id_hipodromo = ? AND numero = ? AND hora_utc = ?
                  AND fecha <> ? LIMIT 1""",
            (id_hip, numero, hora_utc, fecha)).fetchone()
        if _ya:
            log.info("   %s c%s ya esta guardada el %s con el mismo instante: "
                     "no se duplica en %s", codigo or id_hip, numero, _ya[0], fecha)
            return conn.execute(
                """SELECT id FROM carreras
                    WHERE id_hipodromo = ? AND fecha = ? AND numero = ?""",
                (id_hip, _ya[0], numero)).fetchone()[0]

    conn.execute(
        """INSERT OR IGNORE INTO carreras
           (id_hipodromo, fecha, numero, hora, hora_utc, distancia, superficie)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (id_hip, fecha, numero, hora, hora_utc, distancia, superficie),
    )
    # Actualizar hora/distancia/superficie si ya existía.
    #
    # LA HORA CALCULADA NO PISA A LA QUE MANDO LA FUENTE. `hora_utc` puede venir
    # de tres sitios, y no valen lo mismo: el instante que manda TVG es un hecho;
    # el que se saca de los minutos que faltan es bueno pero se recalcula en cada
    # vuelta; el que se deduce de la zona horaria es el mas flojo. Si en una
    # vuelta posterior la fuente ya no manda el instante, lo que hay guardado no
    # se reemplaza por uno peor: solo se rellena si esta vacio.
    _fuente_firme = bool((hora_utc_fuente or "").strip())
    if _fuente_firme:
        conn.execute(
            """UPDATE carreras SET hora=?, hora_utc=?, distancia=?, superficie=?
               WHERE id_hipodromo=? AND fecha=? AND numero=?""",
            (hora, hora_utc, distancia, superficie, id_hip, fecha, numero),
        )
    else:
        conn.execute(
            """UPDATE carreras SET hora=?, distancia=?, superficie=?,
                      hora_utc = CASE WHEN hora_utc IS NULL OR hora_utc = ''
                                      THEN ? ELSE hora_utc END
               WHERE id_hipodromo=? AND fecha=? AND numero=?""",
            (hora, distancia, superficie, hora_utc, id_hip, fecha, numero),
        )
    conn.commit()
    return conn.execute(
        "SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=? AND numero=?",
        (id_hip, fecha, numero),
    ).fetchone()[0]


def _upsert_participante(conn: sqlite3.Connection, id_carrera: int, cab: dict) -> None:
    num = str(cab.get("numero") or "")
    # Migración en caliente: agregar columna odds si no existe
    try:
        conn.execute("ALTER TABLE participantes ADD COLUMN odds TEXT")
        conn.commit()
    except Exception:
        pass  # ya existe
    conn.execute(
        """INSERT OR REPLACE INTO participantes
           (id_carrera, numero_caballo, nombre_caballo, jinete, entrenador, peso, odds, retirado)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            id_carrera,
            num,
            cab.get("nombre", ""),
            cab.get("jinete", ""),
            cab.get("entrenador", ""),
            cab.get("peso", ""),
            cab.get("odds", ""),
            1 if cab.get("retirado") else 0,
        ),
    )


def _upsert_mercados(conn: sqlite3.Connection, id_carrera: int, m: dict) -> None:
    # Añadir columnas nuevas si la DB es antigua (migración automática)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(mercados)").fetchall()}
    for col in ("daily_double", "pick3", "pick4", "pick5", "pick6"):
        if col not in cols:
            conn.execute(f"ALTER TABLE mercados ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")

    conn.execute(
        """INSERT OR REPLACE INTO mercados
           (id_carrera, win, place, show, exacta, trifecta, superfecta,
            daily_double, pick3, pick4, pick5, pick6)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            id_carrera,
            int(bool(m.get("win"))),
            int(bool(m.get("place"))),
            int(bool(m.get("show"))),
            int(bool(m.get("exacta"))),
            int(bool(m.get("trifecta"))),
            int(bool(m.get("superfecta"))),
            int(bool(m.get("daily_double"))),
            int(bool(m.get("pick3"))),
            int(bool(m.get("pick4"))),
            int(bool(m.get("pick5"))),
            int(bool(m.get("pick6"))),
        ),
    )

# ── Carga diaria ──────────────────────────────────────────────────────────────

_CERROJO = os.path.join(DATA_DIR, "orquestador.corriendo")
_CERROJO_VIEJO = 45 * 60          # 45 min: mas que cualquier carga normal


def _duenio_del_cerrojo():
    """El PID que anoto el cerrojo, o None si no se puede leer."""
    try:
        return int(io.open(_CERROJO, encoding="utf-8").read().strip())
    except Exception:
        return None


def _proceso_vivo(pid) -> bool:
    """¿Existe ese proceso? SIN tocarlo.

    Nada de `os.kill(pid, 0)`: en Windows `os.kill` no manda una señal, llama a
    TerminateProcess — o sea que el "¿estas vivo?" MATARIA el proceso. En un
    sistema que carga carteleras eso seria un desastre silencioso.

    En Windows se pregunta con OpenProcess y permiso de solo consulta; en lo
    demas, con la señal 0, que ahi si es una pregunta de verdad.

    Ante la duda devuelve True: preferimos esperar de mas a pisar una carga que
    si esta corriendo.
    """
    if not pid:
        return False
    try:
        if os.name == "nt":
            import ctypes
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h = ctypes.windll.kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not h:
                return False
            codigo = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(codigo))
            ctypes.windll.kernel32.CloseHandle(h)
            return codigo.value == 259        # STILL_ACTIVE
        os.kill(int(pid), 0)
        return True
    except (ProcessLookupError, ValueError, TypeError):
        return False
    except Exception:
        return True


def _tomar_cerrojo() -> bool:
    """True si esta carga puede correr; False si ya hay otra en marcha.

    HACE FALTA PORQUE HAY DOS PROGRAMADORES lanzando el mismo trabajo, por
    caminos distintos:

      · `mobile/server.py` corre `orquestador.py` como SUBPROCESO cada 20 min.
      · `daemon_resultados.py` llama a `carga_diaria()` DENTRO de su proceso,
        a las 10:00 y a las 14:00.

    Ninguno sabe del otro. El 16 sep 2026, al reiniciar el sistema, llegaron a
    correr CUATRO cargas a la vez sobre la misma base. No se corrompe nada —todo
    es INSERT OR IGNORE— pero se pelean por el disco, y en el registro llevaba
    desde el 15 sep 22:18 fallando cada 20 minutos con el codigo 3221225786
    (0xC000013A en Windows: el proceso lo mataron desde fuera).

    El cerrojo va AQUI y no en quien llama, porque es el unico punto por el que
    pasan los dos caminos. Uno puesto en el servidor no sabria nada del daemon.

    Se crea el archivo con O_EXCL, que es atomico: si ya existe, gana el otro. Un
    cerrojo de mas de 45 minutos se considera abandonado —el proceso murio sin
    soltarlo— y se lo queda el nuevo, para que un cuelgue no deje el sistema sin
    carteleras para siempre.
    """
    try:
        os.makedirs(os.path.dirname(_CERROJO), exist_ok=True)
    except Exception:
        pass
    try:
        fd = os.open(_CERROJO, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        pass
    except Exception:
        return True          # si el cerrojo falla, mejor cargar que no cargar
    try:
        edad = time.time() - os.path.getmtime(_CERROJO)
    except Exception:
        return True
    # ¿EL QUE LO TOMO SIGUE VIVO? Si murio de golpe —lo mataron, se corto la
    # luz— nunca llego a soltarlo, y esperar 45 minutos por un cerrojo de un
    # muerto es dejar al sistema sin cartelera para nada. Paso el mismo dia que
    # se escribio esto: el PID 8764 murio y su cerrojo quedo puesto.
    huerfano = not _proceso_vivo(_duenio_del_cerrojo())
    if huerfano:
        log.warning("El cerrojo era del proceso %s, que ya no existe: murio sin "
                    "soltarlo. Se lo queda esta carga.", _duenio_del_cerrojo())
    elif edad > _CERROJO_VIEJO:
        log.warning("El cerrojo lleva %.0f min puesto y su dueño sigue vivo pero "
                    "colgado. Se lo queda esta carga.", edad / 60)
    if huerfano or edad > _CERROJO_VIEJO:
        try:
            os.remove(_CERROJO)
            fd = os.open(_CERROJO, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except Exception:
            return False
    log.info("Ya hay otra carga diaria corriendo (hace %.0f min). Esta se salta.",
             edad / 60)
    return False


def _soltar_cerrojo():
    try:
        os.remove(_CERROJO)
    except Exception:
        pass


def carga_diaria(fecha: str | None = None) -> dict:
    """
    Ejecuta la carga completa del día para todos los hipódromos.
    Seguro de ejecutar varias veces: solo inserta/actualiza, nunca borra.

    Si ya hay otra carga en marcha, ESTA NO CORRE y devuelve
    {"saltada": True, ...}. Ver `_tomar_cerrojo`.

    Returns:
        {"fecha": str, "hipodromos": int, "carreras": int, "caballos": int,
         "errores": int}
    """
    if fecha is None:
        fecha = _hoy_bogota()

    if not _tomar_cerrojo():
        return {"fecha": fecha, "hipodromos": 0, "carreras": 0, "caballos": 0,
                "errores": 0, "saltada": True}
    try:
        return _carga_diaria_real(fecha)
    finally:
        _soltar_cerrojo()


def _carga_diaria_real(fecha: str) -> dict:

    sep = "=" * 65
    log.info(sep)
    log.info("INICIO CARGA DIARIA — %s", fecha)
    log.info("Base de datos: %s", DB_NAME)
    log.info(sep)

    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA journal_mode=WAL")   # escritura segura concurrente
    conn.execute("PRAGMA foreign_keys=ON")
    init_db(conn)

    tracks = _tracks_de_todas_las_fuentes()
    if not tracks:
        # TRAER CERO PISTAS NO ES UNA CARGA BIEN HECHA.
        #
        # Paso el 17 sep 2026: a las 10:44, un minuto despues de arrancar la
        # maquina, TVG contesto vacio. El log decia "Errores: 0" y el proceso
        # salia con exito, asi que para el servidor —que solo mira el codigo de
        # salida— la carga del dia habia ido bien. La cartelera de hoy quedo
        # VACIA y nada aviso: el cajero se quedo sin una sola carrera que vender
        # hasta la vuelta siguiente, 17 minutos despues.
        #
        # Se dice fuerte y se devuelve como error, para que el vigilante lo
        # cuente y avise si se repite.
        log.error("NINGUNA FUENTE DIO PISTAS para %s: no se cargo nada. "
                  "Casi siempre es el VPN o la red recien levantada.", fecha)
        conn.close()
        return {"fecha": fecha, "hipodromos": 0, "carreras": 0, "caballos": 0,
                "errores": 1, "sin_pistas": True}
    total_carreras = 0
    total_caballos = 0
    total_errores  = 0
    resumen_json   = {}

    for idx, track in enumerate(tracks, 1):
        codigo = track["codigo"]
        nombre = track["nombre"]
        pais   = track["pais"]
        log.info("▶ [%d/%d] %s (%s)…", idx, len(tracks), nombre, codigo)

        try:
            id_hip = _upsert_hipodromo(conn, codigo, nombre, pais)

            # Gana la PRIMERA fuente que responda. Los participantes y los
            # dividendos salen del hipodromo, asi que las fuentes no se
            # contradicen: no hay que elegir una "mejor", solo la que conteste.
            carreras = tvg.get_entries(fecha, codigo)
            # Las de otro pais pegadas a esta pista no se guardan (ver
            # _es_carrera_de_otro_pais).
            _ajenas = [c for c in (carreras or []) if _es_carrera_de_otro_pais(
                pais, c.get("distancia"),
                [x.get("nombre") for x in (c.get("caballos") or [])])]
            if _ajenas:
                log.warning("   %s: %d carrera(s) de otro pais colgadas de la pista "
                            "(%s): no se guardan", codigo, len(_ajenas),
                            ", ".join(str(c.get("numero_carrera")) for c in _ajenas))
                carreras = [c for c in carreras if c not in _ajenas]
            # UNA CARTELERA CON LAS HORAS AL REVES NO SE GUARDA.
            #
            # "Gana la primera fuente que responda" estaba bien mientras las dos
            # respondieran cosas sensatas. El 4 sep 2026 la primera contesto una
            # cartelera de Hoosier con la carrera 7 una hora ANTES que la 6, y
            # como contesto algo, el respaldo -que tenia el dato bueno- ni se
            # consulto. Responder no es lo mismo que responder bien.
            _ok, _motivo = _cartelera_coherente(carreras)
            _descartadas = []
            if carreras and not _ok:
                log.warning("   TVG dio una cartelera imposible para %s: %s "
                            "— se descarta y se prueba el respaldo.", codigo, _motivo)
                _descartadas = carreras
                carreras = []
            # HRN estaba aca como respaldo y devolvia siempre 0: era una peticion
            # de mas por pista, en cada corrida, para no traer nada.
            if not carreras and codigo in harness.NUESTRO_A_USTA:
                log.info("   TVG sin entries para %s, probando USTA harness...", codigo)
                carreras = harness.get_entries(fecha, codigo)
                _ok, _motivo = _cartelera_coherente(carreras)
                if carreras and not _ok:
                    # Se guarda igual: quedarse sin carreras es peor que tenerlas
                    # con una hora dudosa. Pero queda dicho, que es justo lo que
                    # falto — esto lo tuvo que ver Danny en pantalla.
                    log.error("   NINGUNA fuente dio una cartelera coherente para "
                              "%s: %s — se guarda, pero REVISAR.", codigo, _motivo)
            # LA MISMA REGLA PARA TVG, QUE ES DONDE FALTABA.
            #
            # Descartar la cartelera de TVG solo tiene sentido si hay otra que
            # ponga en su lugar. Cuando no la hay —y no la hay para ninguna pista
            # fuera de USTA— la pista se quedaba SIN UNA SOLA CARRERA: no sale en
            # la lista, no se puede cerrar a mano, y ningun ticket se enlaza. Se
            # cambiaba una hora dudosa por un hipodromo entero desaparecido.
            #
            # Es la misma decision que ya estaba escrita tres lineas mas arriba
            # para USTA ("quedarse sin carreras es peor"), solo que ahi si se
            # aplicaba. Aca se guarda igual y queda gritado en el log.
            if not carreras and _descartadas:
                log.error("   NINGUN respaldo para %s: se guarda la cartelera de "
                          "TVG tal como vino (%s). REVISAR esa pista.",
                          codigo, _motivo)
                carreras = _descartadas
            if not carreras:
                log.warning("   Sin carreras para %s en %s", codigo, fecha)
                time.sleep(DELAY_ENTRE_PETICIONES)
                continue

            markets = betfair.get_markets(codigo, fecha)
            log.debug("   Mercados %s: %s", codigo, markets)

            # Tipos de apuesta reales desde OTB (hoy o ayer como referencia)
            from scraper_otb import get_bet_types_otb as _otb_bet_types, OTB_IDS as _OTB_IDS
            from datetime import timedelta as _td
            otb_tipos: dict[int, list[str]] = {}
            _otb_tipos_union: set[str] = set()
            if codigo in _OTB_IDS:
                try:
                    otb_tipos = _otb_bet_types(codigo, fecha)
                    if not otb_tipos:
                        # Usar ayer como referencia del track
                        ayer_str = (date.fromisoformat(fecha) - _td(days=1)).isoformat()
                        otb_tipos = _otb_bet_types(codigo, ayer_str)
                    for _ts in otb_tipos.values():
                        _otb_tipos_union.update(_ts)
                    log.debug("   OTB tipos %s: %s", codigo, sorted(_otb_tipos_union))
                except Exception as _e:
                    log.debug("   OTB tipos %s — %s", codigo, _e)

            _TIPO_A_KEY = {
                "Ganador":      "win",
                "Place":        "place",
                "Show":         "show",
                "Exacta":       "exacta",
                "Trifecta":     "trifecta",
                "Superfecta":   "superfecta",
                "Daily Double": "daily_double",
                "Pick 3":       "pick3",
                "Pick 4":       "pick4",
                "Pick 5":       "pick5",
                "Pick 6":       "pick6",
            }

            track_json = []
            for carrera in carreras:
                num = int(carrera.get("numero_carrera") or 0)
                if num == 0:
                    continue

                id_car = _upsert_carrera(
                    conn, id_hip, fecha, num,
                    carrera.get("hora", ""),
                    carrera.get("distancia", ""),
                    carrera.get("superficie", ""),
                    codigo,
                    carrera.get("hora_utc", ""),
                    carrera.get("mtp"),
                )

                # Combinar mercados: betfair base + OTB + wager_types de HRN para esta carrera
                m = dict(markets)
                for tipo in _otb_tipos_union:
                    key = _TIPO_A_KEY.get(tipo)
                    if key:
                        m[key] = True
                for tipo in (carrera.get("wager_types") or []):
                    key = _TIPO_A_KEY.get(tipo)
                    if key:
                        m[key] = True
                _upsert_mercados(conn, id_car, m)

                caballos = carrera.get("caballos") or []
                for cab in caballos:
                    _upsert_participante(conn, id_car, cab)

                total_carreras += 1
                total_caballos += len(caballos)

                track_json.append({
                    "numero_carrera": num,
                    "hora":           carrera.get("hora"),
                    "distancia":      carrera.get("distancia"),
                    "superficie":     carrera.get("superficie"),
                    "mercados":       m,
                    "caballos":       caballos,
                })

            conn.commit()

            # Guardar JSON por hipódromo
            json_file = Path(DATA_DIR) / f"{codigo}_{fecha}.json"
            json_file.write_text(
                json.dumps(track_json, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            resumen_json[codigo] = track_json
            log.info("   ✓  %d carreras | %d caballos → %s",
                     len(carreras),
                     sum(len(c.get("caballos", [])) for c in carreras),
                     json_file.name)

        except Exception as exc:
            total_errores += 1
            log.error("   ERROR en %s: %s", codigo, exc, exc_info=True)
            conn.rollback()

        pausa = DELAY_ENTRE_PETICIONES + random.uniform(0, 1.5)
        # Pausa larga cada 15 hipódromos para no saturar el servidor
        if idx % 15 == 0:
            log.info("  [lote %d] Pausa larga %ds…", idx // 15, DELAY_LOTE)
            pausa = DELAY_LOTE
        time.sleep(pausa)

    conn.close()

    log.info(sep)
    log.info("FIN CARGA DIARIA — %s", fecha)
    log.info("  Hipódromos procesados : %d", len(tracks))
    log.info("  Carreras guardadas    : %d", total_carreras)
    log.info("  Caballos guardados    : %d", total_caballos)
    log.info("  Errores               : %d", total_errores)
    log.info(sep)

    return {
        "fecha":       fecha,
        "hipodromos":  len(tracks),
        "carreras":    total_carreras,
        "caballos":    total_caballos,
        "errores":     total_errores,
    }


# ── Verificación post-carga ───────────────────────────────────────────────────

def verificar_db() -> dict:
    """Lee la DB y devuelve conteos actuales."""
    conn = sqlite3.connect(DB_NAME)
    try:
        tablas = {
            row[0]: conn.execute(f"SELECT COUNT(*) FROM {row[0]}").fetchone()[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            ).fetchall()
        }
    except Exception as exc:
        log.error("Error verificando DB: %s", exc)
        tablas = {}
    finally:
        conn.close()
    return tablas


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys as _sys

    resultado = carga_diaria()

    print()
    print("=" * 50)
    print("RESUMEN EJECUCIÓN")
    print("=" * 50)
    for k, v in resultado.items():
        print(f"  {k:<20}: {v}")

    print()
    print("ESTADO DE LA BASE DE DATOS")
    print("-" * 50)
    for tabla, count in verificar_db().items():
        print(f"  {tabla:<20}: {count:>6} registros")

    print()
    print(f"Log completo: {LOG_ORQUESTADOR}")
    print(f"Base de datos: {DB_NAME}")

    # EL CODIGO DE SALIDA DICE LA VERDAD. El servidor lanza esto cada 20 minutos
    # y solo mira ese numero: si una corrida que no trajo NADA sale con exito, el
    # vigilante no cuenta el fallo y nadie se entera de que hoy no hay cartelera.
    # Saltada (otra carga en marcha) no es un fallo: se sale con 0.
    #
    # FALLO = NO SE CARGO NADA. Que una pista de 46 falle no es una carga
    # fallida: el resto entro, el cajero tiene su jornada, y avisar por eso seria
    # el aviso que se aprende a ignorar. Fallo es quedarse sin cartelera.
    if resultado.get("saltada"):
        _sys.exit(0)
    _sys.exit(1 if resultado.get("sin_pistas") else 0)
