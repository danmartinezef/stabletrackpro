"""
Micro-pulso — detección de scratches y resultados cada 10 minutos.

Escribe en la DB de StableTrack Pro:
  - participantes.retirado  → scratches
  - pagos_carrera           → resultados y pagos oficiales
  - tickets.resultado       → ganador/perdedor según resultado real
  - tickets.premio          → pago real basado en pagos_carrera
"""

import logging
import logging.handlers
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone

# EL EMPATE, DE UN SOLO SITIO. `empates.py` vive en la raiz del proyecto (dos
# carpetas arriba) y lo comparten el cajero y los daemons: si cada lado decidiera
# por su cuenta quien cobra en un empate, tarde o temprano pagarian distinto.
_APP_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    if _APP_DIR not in sys.path:
        sys.path.insert(0, _APP_DIR)
    import empates as _empates
except Exception:          # sin el modulo se sigue trabajando, pero se avisa
    _empates = None

try:
    from zoneinfo import ZoneInfo
    _TZ_BOGOTA = ZoneInfo("America/Bogota")
except Exception:
    _TZ_BOGOTA = None  # En Windows puede faltar tzdata: pip install tzdata


def _ahora_bogota() -> datetime:
    """Hora actual SIEMPRE en zona horaria de Bogotá, sin depender del reloj
    de esta máquina (importante para VPS)."""
    if _TZ_BOGOTA is not None:
        return datetime.now(_TZ_BOGOTA).replace(tzinfo=None)
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=5)


def _hoy_bogota() -> str:
    return _ahora_bogota().date().isoformat()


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

import scraper_hrn as hrn
from config import DB_NAME, LOG_SCRATCHES, LOG_MICROPULSO, LISTA_HIPODROMOS, TIMEZONE_HIPODROMOS, zona_de_pista


# ── Logging ───────────────────────────────────────────────────────────────────

def _setup_logging() -> logging.Logger:
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logger = logging.getLogger("micro_pulso")
    logger.setLevel(logging.DEBUG)

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    fh = logging.handlers.RotatingFileHandler(
        LOG_MICROPULSO, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    return logger


log = _setup_logging()


# ── Lógica principal ──────────────────────────────────────────────────────────

def _id_participante(conn: sqlite3.Connection, codigo_hip: str,
                     numero_carrera, numero_caballo: str, fecha: str) -> int | None:
    """Localiza el id del participante cruzando hipodromo + carrera + caballo."""
    cur = conn.execute(
        """
        SELECT p.id, p.retirado
          FROM participantes p
          JOIN carreras      c ON p.id_carrera   = c.id
          JOIN hipodromos    h ON c.id_hipodromo = h.id
         WHERE h.codigo         = ?
           AND c.numero         = ?
           AND p.numero_caballo = ?
           AND c.fecha          = ?
        """,
        (codigo_hip, numero_carrera, str(numero_caballo), fecha),
    )
    row = cur.fetchone()
    return row if row else None


def _marcar_retirado(conn: sqlite3.Connection, participante_id: int) -> bool:
    """Marca como retirado. Devuelve True si el estado cambió."""
    conn.execute(
        "UPDATE participantes SET retirado = 1 WHERE id = ? AND retirado = 0",
        (participante_id,),
    )
    conn.commit()
    return conn.total_changes > 0


def _append_scratch_log(entries: list[dict]) -> None:
    ts = _ahora_bogota().strftime("%Y-%m-%d %H:%M:%S")
    with Path(LOG_SCRATCHES).open("a", encoding="utf-8") as f:
        for e in entries:
            linea = (
                f"[{ts}] SCRATCH NUEVO — "
                f"{e.get('codigo_hipodromo', '?'):4s} "
                f"Carrera {str(e.get('numero_carrera', '?')):>2s} "
                f"#{str(e.get('numero_caballo', '?')):>2s} "
                f"{e.get('nombre_caballo', '')}\n"
            )
            f.write(linea)


def ejecutar_pulso() -> int:
    """
    Consulta scratches del día y actualiza la DB.
    Devuelve número de scratches NUEVOS marcados.
    """
    fecha = _hoy_bogota()
    log.info("Micro-pulso iniciado — %s", fecha)

    scratches = hrn.get_scratches(fecha)
    log.debug("Scratches totales encontrados en fuente: %d", len(scratches))

    if not scratches:
        log.info("Micro-pulso: 0 scratches detectados (fuente vacía)")
        return 0

    try:
        conn = sqlite3.connect(DB_NAME)
        conn.execute("PRAGMA foreign_keys=ON")
    except Exception as exc:
        log.error("No se pudo abrir la DB: %s", exc)
        return 0

    nuevos = []
    for scratch in scratches:
        codigo   = scratch.get("codigo_hipodromo", "")
        num_car  = scratch.get("numero_carrera")
        num_cab  = scratch.get("numero_caballo", "")
        nombre   = scratch.get("nombre_caballo", "")

        row = _id_participante(conn, codigo, num_car, num_cab, fecha)
        if row is None:
            log.debug("Participante no encontrado en DB: %s c%s #%s", codigo, num_car, num_cab)
            continue

        pid, ya_retirado = row
        if ya_retirado:
            log.debug("Ya marcado como retirado: %s c%s #%s %s", codigo, num_car, num_cab, nombre)
            continue

        if _marcar_retirado(conn, pid):
            nuevos.append(scratch)
            log.info("SCRATCH NUEVO → %s Carrera %s #%s %s", codigo, num_car, num_cab, nombre)

    conn.close()

    if nuevos:
        _append_scratch_log(nuevos)

    log.info(
        "Micro-pulso finalizado: %d scratches NUEVOS (de %d totales en fuente)",
        len(nuevos), len(scratches),
    )
    return len(nuevos)


# ── Resultados y pagos ────────────────────────────────────────────────────────

def _init_pagos_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pagos_carrera (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            id_carrera          INTEGER NOT NULL UNIQUE REFERENCES carreras(id),
            ganador_num         TEXT,
            ganador_nombre      TEXT,
            segundo_num         TEXT,
            tercero_num         TEXT,
            cuarto_num          TEXT,
            pago_win            REAL DEFAULT 0,
            pago_place          REAL DEFAULT 0,
            pago_show           REAL DEFAULT 0,
            exacta_nums         TEXT DEFAULT '',
            pago_exacta         REAL DEFAULT 0,
            trifecta_nums       TEXT DEFAULT '',
            pago_trifecta       REAL DEFAULT 0,
            superfecta_nums     TEXT DEFAULT '',
            pago_superfecta     REAL DEFAULT 0,
            fecha_resultado     TEXT,
            -- EMPATE: ver empates.py. Vacio salvo cuando dos caballos comparten
            -- puesto y la pista paga mas de una combinacion.
            empate              TEXT DEFAULT ''
        )
    """)
    try:
        conn.execute("ALTER TABLE pagos_carrera ADD COLUMN empate TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass          # ya la tiene
    conn.commit()


def _id_carrera(conn: sqlite3.Connection, codigo_hip: str,
                numero_carrera: int, fecha: str) -> int | None:
    cur = conn.execute(
        """SELECT c.id FROM carreras c
             JOIN hipodromos h ON c.id_hipodromo = h.id
            WHERE h.codigo = ? AND c.numero = ? AND c.fecha = ?""",
        (codigo_hip, numero_carrera, fecha),
    )
    row = cur.fetchone()
    return row[0] if row else None


_TIPO_A_COL = {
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


def _actualizar_mercados_desde_dividendos(
    conn: sqlite3.Connection, id_carrera: int, res: dict
) -> None:
    """
    Actualiza la tabla mercados con los tipos de apuesta reales detectados
    en los dividendos de esta carrera ya finalizada.
    Solo activa columnas — nunca desactiva las que ya estaban en 1.
    """
    try:
        from scraper_otb import _BET_MAP as _BM
    except ImportError:
        return

    tipos_presentes: set[str] = set()

    # WIN/PLACE/SHOW siempre disponibles si hay resultado
    if res.get("ganador_num"):
        tipos_presentes.update(["Ganador", "Place", "Show"])

    # Exacta/Trifecta/Superfecta desde los campos de resultado
    if res.get("pago_exacta"):
        tipos_presentes.add("Exacta")
    if res.get("pago_trifecta"):
        tipos_presentes.add("Trifecta")
    if res.get("pago_superfecta"):
        tipos_presentes.add("Superfecta")

    # Tipos adicionales desde el campo extra "bet_types" que puede venir de OTB
    for tipo_nombre in res.get("bet_types", []):
        if tipo_nombre in _TIPO_A_COL:
            tipos_presentes.add(tipo_nombre)

    if not tipos_presentes:
        return

    cols_a_activar = [_TIPO_A_COL[t] for t in tipos_presentes if t in _TIPO_A_COL]
    if not cols_a_activar:
        return

    set_clause = ", ".join(f"{col} = 1" for col in cols_a_activar)
    try:
        conn.execute(
            f"UPDATE mercados SET {set_clause} WHERE id_carrera = ?",
            (id_carrera,),
        )
        conn.commit()
    except Exception as exc:
        log.debug("_actualizar_mercados_desde_dividendos: %s", exc)


def _nombre_plano(s):
    """El nombre del caballo sin el pais pegado, para comparar entre fuentes."""
    t = str(s or "").lower().strip()
    for abre in ("[", "("):
        if abre in t:
            t = t.split(abre)[0]
    return " ".join(t.replace("'", "").split())


def _alinear_con_la_carta(conn, id_carrera: int, res: dict) -> dict:
    """Deja el orden de llegada en los MISMOS numeros que ve el cajero.

    EL PROBLEMA, encontrado el 16 sep 2026. TVG devuelve el orden de llegada con
    `biNumber`, y cuando hay retirados ese numero NO es el de la carta. Caso
    comprobado — Del Mar, 6 sep, carrera 3, con el #8 retirado:

        orden guardado   9-3-2-12
        superfecta       10-3-2-13
        nuestra carta    #10 = "Ah Jeez"  (y OTB dice que gano el 10)

    Los tres testigos —la carta, la combinacion de la superfecta y OTB— dicen
    10; solo el orden de llegada decia 9. Y con ESE numero se decide quien cobra
    un Ganador: quien jugo al 10 (el que de verdad gano) salia PERDEDOR, y quien
    jugo al 9 salia ganador.

    Pasa en 16 de 12.416 carreras. Ni un ticket afectado todavia, pero el dia
    que caiga uno encima, se le paga al que no era.

    COMO SE ARREGLA, sin adivinar:

      1. Se busca al ganador POR NOMBRE en la carta. Si su numero coincide con el
         guardado, no hay nada que hacer y no se toca nada.
      2. Si no coincide, el orden de llegada esta en otra numeracion. Entonces se
         reconstruye desde la combinacion exotica mas larga que haya
         —superfecta, trifecta o exacta—, que SI viene en los numeros de la
         carta (por eso coincide con ella y con OTB).
      3. Si NO hay exotica de donde reconstruirlo, NO SE TOCA NADA y se deja
         anotado en el registro.

    El punto 3 es importante y se aprendio corriendolo en seco: corregir solo al
    ganador dejaba el resto en la numeracion vieja y salian ordenes imposibles
    —"3-3-2-1", con el mismo caballo primero y segundo—. Un orden corregido a
    medias es PEOR que uno mal pero coherente: el primero parece bueno y nadie
    lo vuelve a mirar.

    Nunca se inventa un numero: si el nombre no esta en la carta, se deja todo
    como estaba.
    """
    gan_nombre = _nombre_plano(res.get("ganador_nombre"))
    if not gan_nombre:
        return res
    try:
        carta = {_nombre_plano(n): str(num) for num, n in conn.execute(
            "SELECT numero_caballo, nombre_caballo FROM participantes WHERE id_carrera=?",
            (id_carrera,))}
    except Exception:
        return res
    if not carta:
        return res
    en_carta = carta.get(gan_nombre)
    if not en_carta or en_carta == str(res.get("ganador_num", "")):
        return res            # coincide: no hay nada que corregir

    combo = ""
    for clave in ("superfecta_nums", "trifecta_nums", "exacta_nums"):
        v = str(res.get(clave) or "")
        partes = [p for p in v.split("-") if p.strip().isdigit()]
        if len(partes) >= 2 and partes[0] == en_carta and len(partes) > len(
                [p for p in str(combo).split("-") if p.strip().isdigit()]):
            combo = v
    if not combo:
        log.warning("[NUMEROS] carrera %s: el orden viene en otra numeracion "
                    "(ganador %s, pero '%s' es el #%s en la carta) y no hay exotica "
                    "de donde reconstruirlo. SE DEJA COMO ESTA.",
                    id_carrera, res.get("ganador_num"), res.get("ganador_nombre"), en_carta)
        return res
    salida = dict(res)
    partes = [p.strip() for p in combo.split("-")]
    for i, clave in enumerate(("ganador_num", "segundo_num", "tercero_num", "cuarto_num")):
        if i < len(partes) and partes[i].isdigit():
            salida[clave] = partes[i]
    log.info("[NUMEROS] carrera %s: orden %s-%s-%s-%s -> %s (por '%s', desde la exotica)",
             id_carrera, res.get("ganador_num"), res.get("segundo_num"),
             res.get("tercero_num"), res.get("cuarto_num"), combo, res.get("ganador_nombre"))
    return salida


def _avisar_si_empate(res: dict, id_carrera) -> None:
    """Deja escrito en el log cuando una carrera viene con empate.

    AQUI VIVIA `_ordenar_exoticas`, Y ESTABA MAL. La escribi el 16 sep 2026
    creyendo que Belterra c2 traia la exotica "al reves" —llegada 5-1-2-4 y
    trifecta 1-5-2— y la enderezaba contra el orden de llegada. La fila quedaba
    prolija y MENTIROSA: la combinacion de una llegada con el dividendo de la
    otra (5-1-2 con los 62,30 que eran del 1-5-2).

    No habia ningun desorden que arreglar: era un EMPATE. Los caballos #1 y #5
    llegaron juntos y la pista pago LAS DOS llegadas, cada una con su dividendo.
    Las 12 filas que "corregi" eran las 12 empates, comprobado contra OTB.

    La combinacion y su dividendo vienen juntos de la fuente y no se separan
    nunca. Lo que faltaba no era ordenar: era tener sitio para las dos, y eso es
    la columna `empate` (ver empates.py).
    """
    if res.get("empate"):
        log.info("[EMPATE] carrera %s: dos caballos comparten puesto; se guardan "
                 "todas las combinaciones que pago la pista.", id_carrera)


def _guardar_pago_carrera(conn: sqlite3.Connection, id_carrera: int, res: dict) -> bool:
    """Guarda el resultado en pagos_carrera. Devuelve True si fue nuevo.
    También actualiza mercados con los tipos detectados en los dividendos."""
    # ANTES DE GUARDAR NADA: que los numeros sean los de la carta del cajero.
    try:
        res = _alinear_con_la_carta(conn, id_carrera, res)
        _avisar_si_empate(res, id_carrera)
    except Exception:
        pass          # si algo falla aqui, se guarda como venia: nunca se pierde el resultado
    existing = conn.execute(
        "SELECT id, exacta_nums, pago_exacta, trifecta_nums, pago_trifecta, "
        "superfecta_nums, pago_superfecta FROM pagos_carrera WHERE id_carrera = ?",
        (id_carrera,)
    ).fetchone()
    if existing:
        # LOS PAGOS QUE LLEGAN TARDE SE COMPLETAN. Danny (19 nov 2026): Parx 3 se
        # guardo a las 13:13 con la trifecta en blanco —TVG la publico minutos
        # despues— y como el registro ya existia, nunca se completo; la trifecta
        # en caja 1-5-2 (CAJ001-0051) salio PERDEDOR. Solo se llena lo VACIO:
        # lo que ya estaba escrito no se toca.
        _cambios = {}
        for _i, (_n, _p) in enumerate((("exacta_nums", "pago_exacta"),
                                         ("trifecta_nums", "pago_trifecta"),
                                         ("superfecta_nums", "pago_superfecta"))):
            _vn, _vp = existing[1 + 2 * _i], existing[2 + 2 * _i]
            if (not str(_vn or "").strip() or not float(_vp or 0)) \
                    and str(res.get(_n) or "").strip() and float(res.get(_p) or 0):
                _cambios[_n] = res.get(_n)
                _cambios[_p] = res.get(_p)
        if _cambios:
            conn.execute("UPDATE pagos_carrera SET %s WHERE id = ?"
                         % ", ".join("%s = ?" % k for k in _cambios),
                         list(_cambios.values()) + [existing[0]])
            conn.commit()
            log.info("[PAGOS] carrera %s completada con %s", id_carrera,
                     ", ".join(k for k in _cambios if k.endswith("_nums")))
        _actualizar_mercados_desde_dividendos(conn, id_carrera, res)
        return bool(_cambios)
    conn.execute(
        """INSERT OR IGNORE INTO pagos_carrera
           (id_carrera, ganador_num, ganador_nombre, segundo_num, tercero_num, cuarto_num,
            pago_win, pago_place, pago_show,
            exacta_nums, pago_exacta, trifecta_nums, pago_trifecta,
            superfecta_nums, pago_superfecta, fecha_resultado, empate)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (id_carrera,
         res.get("ganador_num",""), res.get("ganador_nombre",""),
         res.get("segundo_num",""), res.get("tercero_num",""), res.get("cuarto_num",""),
         res.get("pago_win",0), res.get("pago_place",0), res.get("pago_show",0),
         res.get("exacta_nums",""), res.get("pago_exacta",0),
         res.get("trifecta_nums",""), res.get("pago_trifecta",0),
         res.get("superfecta_nums",""), res.get("pago_superfecta",0),
         _ahora_bogota().isoformat(),
         # El empate ya viene armado de la fuente (empates.de_tvg / de_otb).
         # Vacio en las carreras normales, que son casi todas.
         (_empates.texto(res.get("empate")) if _empates else "")),
    )
    conn.commit()
    _actualizar_mercados_desde_dividendos(conn, id_carrera, res)
    return conn.total_changes > 0


def _actualizar_tickets(conn: sqlite3.Connection, id_carrera: int, res: dict,
                        codigo_hip: str = "", num_carrera: int = 0,
                        fecha_carrera: str = "") -> int:
    """
    Actualiza tickets.resultado y tickets.premio para la carrera dada.
    Usa los datos reales de pagos_carrera.
    Devuelve número de tickets actualizados.

    Busca tickets por carrera_id exacto primero; si no encuentra,
    hace fallback por nombre de hipódromo + número de carrera (para tickets
    creados con IDs de una sesión anterior del DB).
    """
    ganador_num  = res.get("ganador_num", "")
    segundo_num  = res.get("segundo_num", "")
    tercero_num  = res.get("tercero_num", "")
    exacta_nums  = res.get("exacta_nums", "")
    trifecta_nums = res.get("trifecta_nums", "")
    superfecta_nums = res.get("superfecta_nums", "")

    pago_win   = res.get("pago_win",   0.0)
    pago_place = res.get("pago_place", 0.0)
    pago_show  = res.get("pago_show",  0.0)
    pago_ex    = res.get("pago_exacta",   0.0)
    pago_tri   = res.get("pago_trifecta", 0.0)
    pago_sup   = res.get("pago_superfecta", 0.0)

    # EL EMPATE, SI LO HAY. Cuando dos caballos comparten puesto la pista paga
    # mas de una combinacion y cada ganador cobra SU dividendo; las variables de
    # arriba solo tienen sitio para uno. `empates` sabe de eso y contesta None
    # cuando no hay empate, que es casi siempre: ahi todo sigue igual que antes.
    empate = res.get("empate") or ""
    def _combos(tipo, sel, div):
        if _empates is None:
            return [(sel, div)] if sel else []
        return _empates.combinaciones(empate, tipo, sel, div)
    def _wps(num, tipo_apuesta):
        if _empates is None:
            return None, None
        return _empates.gana_wps(empate, num, tipo_apuesta)

    rows = conn.execute(
        """SELECT id, tipo, caballos, monto, resultado
             FROM tickets WHERE carrera_id = ? AND anulado = 0""",
        (id_carrera,),
    ).fetchall()

    # Fallback: buscar por nombre de hipódromo + número de carrera
    # (tickets creados con IDs de una sesión anterior del DB)
    if not rows and codigo_hip and num_carrera:
        nombre_hip = conn.execute(
            "SELECT nombre FROM hipodromos WHERE codigo = ?", (codigo_hip,)
        ).fetchone()
        if nombre_hip:
            nombre_hip = nombre_hip[0]
            # Filtrar por fecha si se provee, para no cruzar tickets de distintos días
            if fecha_carrera:
                rows = conn.execute(
                    """SELECT id, tipo, caballos, monto, resultado
                         FROM tickets
                        WHERE hipodromo = ?
                          AND carrera_nombre LIKE ?
                          AND fecha LIKE ?
                          AND anulado = 0
                          AND (resultado IS NULL OR resultado NOT IN ('ganador','perdedor'))""",
                    (nombre_hip, f"#{num_carrera} %", f"{fecha_carrera}%"),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT id, tipo, caballos, monto, resultado
                         FROM tickets
                        WHERE hipodromo = ?
                          AND carrera_nombre LIKE ?
                          AND anulado = 0
                          AND (resultado IS NULL OR resultado NOT IN ('ganador','perdedor'))""",
                    (nombre_hip, f"#{num_carrera} %"),
                ).fetchall()
            if rows:
                # Actualizar carrera_id para que futuras búsquedas sean directas
                for row in rows:
                    conn.execute(
                        "UPDATE tickets SET carrera_id = ? WHERE id = ?",
                        (id_carrera, row[0]),
                    )
                conn.commit()
                log.debug("[TICKETS] Corregidos carrera_id para %d tickets de %s C%s",
                          len(rows), codigo_hip, num_carrera)

    actualizados = 0
    import json as _json

    for row in rows:
        tid, tipo, caballos_json, monto, resultado_actual = row
        if resultado_actual in ("ganador", "perdedor"):
            continue
        try:
            caballos = _json.loads(caballos_json)
        except Exception:
            caballos = []
        nums = [str(c.get("num","")) for c in caballos]

        ganador = False
        premio  = 0

        tipo_up = (tipo or "").upper()

        # LOS PICK NO SE TOCAN AQUI.
        #
        # El `carrera_id` de un Pick apunta a su PRIMERA pata, asi que entra en
        # esta lista en cuanto esa carrera da resultado. Pero abajo no hay ni una
        # rama para Daily Double ni Pick 3-6: el ticket caia por todos los elif,
        # `ganador` se quedaba en False y se escribia PERDEDOR.
        #
        # Resultado medido el 4 sep 2026: 18 de 18 Pick de la base marcados
        # perdedor, cero ganadores, uno de ellos con premio 259.200.600 anotado.
        # Un Pick 6 que acertara las seis quedaba perdedor al terminar la primera
        # carrera y no se pagaba nunca.
        #
        # Resolverlos necesita saber de patas, de comodines por suspension y de
        # sustitucion por el favorito de post-time. Eso vive en StableTrackPro
        # (_resultado_pick) y no se puede aproximar desde aca.
        #
        # La regla de fondo: "perdedor" NO puede ser el valor por defecto de algo
        # que no se entendio. Sin resolver se queda PENDIENTE, que es la verdad.
        if tipo_up in ("DAILY DOUBLE", "PICK 3", "PICK 4", "PICK 5", "PICK 6"):
            continue

        # CON EMPATE MANDA QUIEN COBRO DE VERDAD. En Belterra ganaron el #1 y el
        # #5 a la vez, y con las columnas de siempre el #1 salia perdedor porque
        # `ganador_num` solo tiene sitio para uno. Ademas cada uno pago lo suyo
        # (3,70 y 2,90): pagarles a los dos lo del #5 es robarle a uno.
        if empate and tipo_up in ("WIN", "GANADOR", "PLACE", "SHOW"):
            _t = "GANADOR" if tipo_up == "WIN" else tipo_up
            for _n in nums:
                _g, _d = _wps(_n, _t)
                if _g:
                    ganador, premio = True, int(monto * _d)
                    break
            conn.execute(
                "UPDATE tickets SET resultado = ?, premio = ? WHERE id = ?",
                ("ganador" if ganador else "perdedor", premio if ganador else 0, tid))
            actualizados += 1
            continue

        # SOLO LO QUE SE SABE CON CERTEZA. Danny (19 nov 2026): "lo mas GRAVE
        # fue lo de poner como perdedor un ticket ganador". Esta tabla tiene UN
        # pago de place y UNO de show (los del ganador) y las exoticas pueden
        # llegar tarde: un acierto sin su pago, o el place/show de un caballo
        # que no gano, NO se toca aqui (lo resuelve el programa con el pago de
        # cada caballo). Perdedor solo cuando no acerto, sin duda.
        if tipo_up in ("WIN", "GANADOR", "WIN/PLACE/SHOW"):
            if ganador_num and ganador_num in nums:
                if not pago_win:
                    continue
                ganador = True
                premio  = int(monto * pago_win)
            elif tipo_up == "WIN/PLACE/SHOW":
                if any(n in nums for n in [segundo_num, tercero_num] if n):
                    continue

        elif tipo_up == "PLACE":
            if ganador_num and ganador_num in nums:
                if not pago_place:
                    continue
                ganador = True
                premio  = int(monto * pago_place)
            elif segundo_num and segundo_num in nums:
                continue

        elif tipo_up == "SHOW":
            if ganador_num and ganador_num in nums:
                if not pago_show:
                    continue
                ganador = True
                premio  = int(monto * pago_show)
            elif any(n in nums for n in [segundo_num, tercero_num] if n):
                continue

        # SE SUMAN las combinaciones acertadas, no se toma la primera. Con una
        # apuesta derecha solo puede acertar una, asi que no cambia nada. Con una
        # en CAJA y un empate acierta las dos —1-5 y 5-1 salieron las dos— y el
        # ticket ya pago las dos al comprarse (monto x jugadas): pagarle una sola
        # seria cobrarle dos y pagarle una.
        elif tipo_up == "EXACTA":
            for _sel, _div in _combos("exacta", exacta_nums, pago_ex):
                w = set(_sel.split("-"))
                if "-".join(nums[:2]) == _sel or (len(nums) >= 2 and w == set(nums)):
                    ganador = True
                    premio += int(monto * _div)

        elif tipo_up == "TRIFECTA":
            for _sel, _div in _combos("trifecta", trifecta_nums, pago_tri):
                w = set(_sel.split("-"))
                if "-".join(nums[:3]) == _sel or (len(nums) >= 3 and w == set(nums)):
                    ganador = True
                    premio += int(monto * _div)

        elif tipo_up == "SUPERFECTA":
            for _sel, _div in _combos("superfecta", superfecta_nums, pago_sup):
                w = set(_sel.split("-"))
                if "-".join(nums[:4]) == _sel or (len(nums) >= 4 and w == set(nums)):
                    ganador = True
                    premio += int(monto * _div)

        # Una exotica que no se pudo dar por acertada aqui (falta su pago, o es
        # un box de mas caballos que esta cuenta no sabe leer) no se marca
        # perdedora: la decide el programa, que si lee el box.
        if tipo_up in ("EXACTA", "TRIFECTA", "SUPERFECTA") and not ganador:
            continue
        nuevo_resultado = "ganador" if ganador else "perdedor"
        conn.execute(
            "UPDATE tickets SET resultado = ?, premio = ? WHERE id = ?",
            (nuevo_resultado, premio if ganador else 0, tid),
        )
        actualizados += 1

    conn.commit()
    return actualizados


def ejecutar_resultados(fecha: str | None = None) -> dict:
    """
    Consulta resultados de carreras ya finalizadas y actualiza DB.
    Procesa hoy Y fechas anteriores que tengan tickets pendientes (hasta 14 días).

    Returns: {"carreras_procesadas": int, "tickets_actualizados": int}
    """
    if fecha is None:
        fecha = _hoy_bogota()

    ahora = _ahora_bogota()

    try:
        conn = sqlite3.connect(DB_NAME)
        conn.execute("PRAGMA foreign_keys=ON")
        _init_pagos_table(conn)
    except Exception as exc:
        log.error("DB error: %s", exc)
        return {"carreras_procesadas": 0, "tickets_actualizados": 0}

    # Fechas a procesar: hoy + cualquier fecha anterior con tickets pendientes
    fechas_pendientes = conn.execute(
        """SELECT DISTINCT c.fecha
             FROM tickets t
             JOIN hipodromos h ON h.nombre = t.hipodromo
             JOIN carreras c ON c.id_hipodromo = h.id
               AND t.carrera_nombre LIKE '#' || c.numero || ' %'
            WHERE t.anulado = 0
              AND t.resultado NOT IN ('ganador','perdedor')
              AND c.fecha < ?
              AND c.fecha >= date(?, '-14 days')
            ORDER BY c.fecha""",
        (fecha, fecha),
    ).fetchall()
    fechas_a_procesar = [r[0] for r in fechas_pendientes] + [fecha]

    carreras_procesadas = 0
    tickets_actualizados = 0

    for fecha_proc in fechas_a_procesar:
        es_pasado = (fecha_proc < fecha)
        if es_pasado:
            log.info("Procesando tickets pendientes de fecha anterior: %s…", fecha_proc)
        else:
            log.info("Procesando resultados para %s…", fecha_proc)

        # Carreras de esta fecha con tickets pendientes o sin resultado
        carreras_db = conn.execute(
            """SELECT c.id, h.codigo, c.numero, c.hora, c.hora_utc
                 FROM carreras c
                 JOIN hipodromos h ON c.id_hipodromo = h.id
                WHERE c.fecha = ?
                  AND (
                    c.id NOT IN (SELECT id_carrera FROM pagos_carrera)
                    OR EXISTS (
                        SELECT 1 FROM tickets t
                        WHERE t.hipodromo = h.nombre
                          AND t.carrera_nombre LIKE '#' || c.numero || ' %'
                          AND t.anulado = 0
                          AND t.resultado NOT IN ('ganador','perdedor')
                          AND c.id IN (SELECT id_carrera FROM pagos_carrera)
                    )
                  )
                ORDER BY h.codigo, c.numero""",
            (fecha_proc,),
        ).fetchall()

        codigos_vistos: dict[str, list] = {}

        for id_car, codigo, num_car, hora_str, hora_utc_row in carreras_db:
            # Para fechas pasadas, no verificar hora (ya terminaron todas)
            if not es_pasado and (hora_str or hora_utc_row):
                # MANDA `hora_utc`. `hora` es la caratula y desde el 19 sep 2026
                # va en hora de Colombia; leerla como hora de la PISTA daba un
                # instante corrido y carreras ya corridas se saltaban aqui.
                hora_dt_utc = None
                if hora_utc_row:
                    try:
                        hora_dt_utc = datetime.fromisoformat(
                            str(hora_utc_row).strip().replace("Z", "+00:00"))
                        if hora_dt_utc.tzinfo is None:
                            hora_dt_utc = hora_dt_utc.replace(tzinfo=timezone.utc)
                    except Exception:
                        hora_dt_utc = None
                if hora_dt_utc is None and hora_str:
                    hora_dt_utc = _hora_track_a_utc(fecha_proc, hora_str, codigo)
                if hora_dt_utc is not None and hora_dt_utc > datetime.now(timezone.utc):
                    continue  # Carrera aún no corrida

            # Obtener resultados del track (una sola vez por track/fecha)
            if codigo not in codigos_vistos:
                try:
                    codigos_vistos[codigo] = hrn.get_results(fecha_proc, codigo)
                    log.debug("[RESULTS] %s %s: %d carreras", codigo, fecha_proc, len(codigos_vistos[codigo]))
                except Exception as exc:
                    log.warning("[RESULTS] Error %s %s: %s", codigo, fecha_proc, exc)
                    codigos_vistos[codigo] = []

            resultados = codigos_vistos.get(codigo, [])
            res_carrera = next((r for r in resultados if r["numero_carrera"] == num_car), None)
            if not res_carrera or not res_carrera.get("ganador_num"):
                continue

            if _guardar_pago_carrera(conn, id_car, res_carrera):
                log.info("RESULTADO %s c%s (%s): ganador #%s %s — win $%.2f",
                         codigo, num_car, fecha_proc, res_carrera["ganador_num"],
                         res_carrera.get("ganador_nombre", ""), res_carrera.get("pago_win", 0))
                carreras_procesadas += 1

            n_upd = _actualizar_tickets(conn, id_car, res_carrera, codigo, num_car, fecha_proc)
            tickets_actualizados += n_upd
            if n_upd:
                log.info("  → %d ticket(s) actualizados para %s c%s (%s)",
                         n_upd, codigo, num_car, fecha_proc)

    conn.close()
    log.info("Resultados: %d carreras procesadas, %d tickets actualizados",
             carreras_procesadas, tickets_actualizados)
    return {"carreras_procesadas": carreras_procesadas, "tickets_actualizados": tickets_actualizados}


if __name__ == "__main__":
    n = ejecutar_pulso()
    r = ejecutar_resultados()
    print(f"\nMicro-pulso finalizado — {n} scratches nuevos marcados en DB")
    print(f"Resultados — {r['carreras_procesadas']} carreras, {r['tickets_actualizados']} tickets actualizados")
    print(f"Log: {LOG_MICROPULSO}")
    print(f"DB:  {DB_NAME}")
