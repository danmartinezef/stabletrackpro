# -*- coding: utf-8 -*-
"""LAS HORAS. Una sola verdad guardada, tres maneras de mostrarla.

StableTrackPro ya aprendio esto a golpes (ver `reparar_hora_utc.py` y
`reparar_hora_vista.py` en ese proyecto): si se guarda la hora "como se ve",
tarde o temprano se compara la hora de una pista con la de otra y la cuenta sale
mal. Aqui se guarda SIEMPRE un instante en UTC, y la hora local es una vista.

Tres zonas distintas entran en juego, y conviene no confundirlas nunca:

  HORA DEL HIPODROMO  -> manda para el cierre y los 10 minutos de gracia.
                         Es la hora de salida real de la carrera.
  HORA DEL JUGADOR    -> la web se muestra en la zona de cada jugador.
  HORA OFICIAL        -> los PDFs van en esta, con tabla de equivalencias.

La zona de cada pista NO se adivina: sale de la tabla que StableTrackPro ya
tiene escrita a mano (`STScrap/stabletrack_scraper/config.py`). Si esa tabla no
esta disponible, se cae a una copia minima y se deja dicho de donde salio, para
que nadie crea que una hora es exacta cuando es un supuesto.
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.config import PAIS_OFICIAL, ZONA_OFICIAL

ZONA_POR_DEFECTO = "America/New_York"

# Copia de respaldo, por si la de StableTrackPro no esta a mano. Deliberadamente
# corta: lo que importa es que `zona_de_pista` diga "defecto" y no mienta.
_RESPALDO_PAIS: dict[str, str] = {
    "USA": "America/New_York",
    "CAN": "America/Toronto",
    "GB": "Europe/London",
    "UK": "Europe/London",
    "IRE": "Europe/Dublin",
    "FR": "Europe/Paris",
    "AUS": "Australia/Sydney",
    "NZ": "Pacific/Auckland",
    "JPN": "Asia/Tokyo",
    "HK": "Asia/Hong_Kong",
    "SAF": "Africa/Johannesburg",
    "ARG": "America/Argentina/Buenos_Aires",
    "BRZ": "America/Sao_Paulo",
    "CHI": "America/Santiago",
    "PER": "America/Lima",
    "URU": "America/Montevideo",
    "PAN": "America/Panama",
    "VEN": "America/Caracas",
    "MEX": "America/Mexico_City",
    "PR": "America/Puerto_Rico",
}


def _tabla_de_stabletrack():
    """La tabla de zonas de StableTrackPro, si se puede importar."""
    try:
        import importlib.util
        import sys

        from app.config import STABLETRACK_DB

        ruta = STABLETRACK_DB.parent / "STScrap" / "stabletrack_scraper" / "config.py"
        if not ruta.exists():
            return None
        spec = importlib.util.spec_from_file_location("_st_config", ruta)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_st_config"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        # Que El Burro no se caiga porque el otro proyecto cambio de forma.
        return None


_ST = _tabla_de_stabletrack()


def zona_de_pista(codigo: str, pais: str = "") -> tuple[str, str]:
    """(zona IANA, de donde salio). El segundo valor es para no mentir.

    EL ORDEN IMPORTA, y lo aprendimos mudandonos: primero la lista propia de
    El Burro, que viaja con el. Antes se preguntaba al otro sistema y, en un
    servidor donde ese sistema no esta, la respuesta era siempre la zona por
    defecto: las horas de todas las pistas salian de Nueva York aunque la
    carrera fuera en California, y ninguna pista pasaba el filtro de pais.
    """
    cod = (codigo or "").strip().upper()
    pa = (pais or "").strip().upper()

    from app.hipodromos import DE_ALLA  # noqa: PLC0415  (evita import circular)

    if cod in DE_ALLA:
        return DE_ALLA[cod][1], "lista"

    if _ST is not None:
        try:
            return _ST.zona_de_pista(cod, pa)
        except Exception:
            pass

    if pa in _RESPALDO_PAIS:
        return _RESPALDO_PAIS[pa], "pais"
    return ZONA_POR_DEFECTO, "defecto"


# La galleta donde el navegador deja la zona del aparato de quien mira.
GALLETA_ZONA = "burro_zona"


def zona_de_quien_mira(peticion, usuario=None) -> str:
    """La hora que hay que usar EN LA PANTALLA, para esta persona y ahora.

    MANDA EL APARATO DESDE EL QUE SE MIRA, no una zona guardada en la ficha.
    La guardada se queda vieja en cuanto alguien viaja: Danny vive en
    Colombia, tenia "Caracas" apuntado de cuando se creo la cuenta, y la
    pagina le decia "las horas que ves son las tuyas (Caracas)" cuando no lo
    eran. Una hora equivocada que ademas afirma ser la tuya es peor que no
    decir nada.

    El navegador deja su zona en una galleta al abrir la pagina. Si no hay
    galleta todavia -la primera vez- se usa la de la ficha, y si tampoco, la
    oficial de la polla.

    Esto es SOLO PARA MIRAR. En la base no se guarda nada y la ficha no se
    toca: el dia que vuelva a Venezuela, la pagina le hablara en hora de
    Venezuela sin que nadie cambie nada.
    """
    try:
        cruda = peticion.cookies.get(GALLETA_ZONA, "")
    except Exception:
        cruda = ""
    if cruda:
        buena = zona_valida(cruda)
        # `zona_valida` devuelve la oficial cuando no reconoce la que le dan;
        # si la galleta traia basura, mejor seguir con la de la ficha.
        if buena == cruda:
            return buena
    if usuario is not None and getattr(usuario, "zona_horaria", ""):
        return zona_valida(usuario.zona_horaria)
    return ZONA_OFICIAL


def ahora_utc() -> datetime:
    """Ahora, en UTC y SIN tzinfo.

    Sin tzinfo a proposito: SQLite guarda las fechas sin zona, asi que si estas
    fueran "con zona" cualquier comparacion contra algo leido de la base
    reventaria con "can't compare offset-naive and offset-aware datetimes" —y
    reventaria justo al comparar un cierre, que es el peor momento posible.

    La regla, entonces, es una sola y vale para todo el proyecto: en la base y
    en las cuentas, UTC sin zona. La zona se le pone al MOSTRAR (`en_zona`), que
    es lo unico que la necesita.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def a_utc(local: datetime, zona: str) -> datetime:
    """Una hora de pared en su zona -> el mismo instante en UTC, sin tzinfo."""
    if local.tzinfo is not None:
        return local.astimezone(timezone.utc).replace(tzinfo=None)
    return local.replace(tzinfo=ZoneInfo(zona)).astimezone(timezone.utc).replace(tzinfo=None)


def en_zona(instante: datetime, zona: str) -> datetime:
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    return instante.astimezone(ZoneInfo(zona))


def texto(instante: datetime | None, zona: str, formato: str = "%d/%m/%Y %I:%M %p") -> str:
    if instante is None:
        return "—"
    return en_zona(instante, zona).strftime(formato).replace("AM", "am").replace("PM", "pm")


def hora_oficial(instante: datetime | None) -> str:
    return texto(instante, ZONA_OFICIAL, "%I:%M %p")


def equivalencias(instante: datetime, zona_pista: str, zona_jugador: str | None = None) -> list[dict]:
    """La tabla de equivalencias que va al pie del PDF.

    Mismo instante, dicho en las zonas que le importan a quien lo lee.
    """
    zonas = [
        (PAIS_OFICIAL, ZONA_OFICIAL),
        ("Hipódromo", zona_pista),
        ("Este (EE. UU.)", "America/New_York"),
        ("España", "Europe/Madrid"),
    ]
    if zona_jugador and zona_jugador not in {z for _, z in zonas}:
        zonas.append(("Tu hora", zona_jugador))

    vistas: list[dict] = []
    puestas: set[str] = set()
    for etiqueta, z in zonas:
        if z in puestas:
            continue
        puestas.add(z)
        local = en_zona(instante, z)
        vistas.append(
            {
                "etiqueta": etiqueta,
                "zona": z,
                "hora": local.strftime("%I:%M %p").lstrip("0").replace("AM", "am").replace("PM", "pm"),
                "fecha": local.strftime("%d/%m/%Y"),
            }
        )
    return vistas


def zona_valida(zona: str | None) -> str:
    """Nunca devolver una zona que haga reventar un strftime mas adelante."""
    if not zona:
        return ZONA_OFICIAL
    try:
        ZoneInfo(zona)
    except Exception:
        return ZONA_OFICIAL
    return zona
