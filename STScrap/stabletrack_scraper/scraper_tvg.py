"""TVG como fuente de hipódromos y carteleras, con las MISMAS formas que las demás.

Por qué existe: hasta ahora la lista de hipódromos que se guardaba en la base salía
de `LISTA_HIPODROMOS`, una lista escrita a mano en config.py. Todo lo que no
estuviera ahí no existía para la base, por más que el cajero lo estuviera viendo en
pantalla. El 13 ago 2026 eso eran 22 hipódromos guardados contra 55 en vivo.

Este módulo lee de TVG lo mismo que ve el cajero, y expone las dos funciones que ya
usa el orquestador, devolviendo exactamente la misma forma que `scraper_hrn`:

    get_tracks()               -> [{"codigo", "nombre", "pais"}]
    get_entries(fecha, codigo) -> [{"numero_carrera", "hora", "hora_raw",
                                    "hora_utc", "distancia", "superficie",
                                    "caballos", "wager_types"}]

Así se puede sumar a la cadena de fuentes sin tocar a las demás: ninguna se pisa
con otra, y el orquestador se queda con la primera que responda.

La lectura de TVG se reutiliza del programa (`StableTrackPro._cargar_desde_tvg`) a
propósito, en vez de escribir otra: si fueran dos implementaciones distintas
terminarían dando datos distintos, y la base tiene que decir EXACTAMENTE lo mismo
que la pantalla del cajero.
"""
from __future__ import annotations

import datetime as _dt
import importlib.util as _iu
import logging
import os
import sys

log = logging.getLogger(__name__)

# La carpeta del programa son DOS niveles arriba: desde el 5 sep 2026 STScrap/
# vive DENTRO de stabletrack/, no al lado. Ya no depende de como se llame esa
# carpeta -- subir dos niveles da siempre con el programa.
APP_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", ".."))
_core = None
_cache: dict = {"fecha": None, "hips": None}


def _nucleo():
    """Carga el programa como módulo, una sola vez. Si no se puede (ruta movida,
    dependencia faltante), devuelve None y esta fuente simplemente no aporta nada:
    las otras siguen funcionando igual."""
    global _core
    if _core is not None:
        return _core
    try:
        if APP_DIR not in sys.path:
            sys.path.insert(0, APP_DIR)
        ruta = os.path.join(APP_DIR, "StableTrackPro.py")
        spec = _iu.spec_from_file_location("StableTrackPro", ruta)
        mod = _iu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _core = mod
    except Exception as e:
        log.warning("[TVG] no se pudo cargar el nucleo: %s", e)
        _core = False
    return _core or None


def _hipodromos(fecha: str):
    """Los hipódromos de TVG con sus carreras. Se piden UNA vez por corrida: el
    orquestador recorre pista por pista y sería absurdo bajar todo el feed en cada
    una."""
    if _cache["fecha"] == fecha and _cache["hips"] is not None:
        return _cache["hips"]
    core = _nucleo()
    if core is None:
        return []
    try:
        hips, _ = core._cargar_desde_tvg()
    except Exception as e:
        log.warning("[TVG] fallo la lectura: %s", e)
        return []
    _cache["fecha"] = fecha
    _cache["hips"] = hips or []
    return _cache["hips"]


# Prefijos que TVG escribe con el nombre entero en vez de con las dos letras.
# Visto en vivo: "Japan - Hanshin RC" quedaba como USA porque "JAPAN" tiene
# cinco letras y el filtro solo aceptaba de una a tres. Una pista japonesa con
# hora de Nueva York se equivoca en trece horas.
_PAIS_POR_NOMBRE = {
    "JAPAN": "JP", "FRANCE": "FR", "IRELAND": "IE", "GERMANY": "DE",
    "SWEDEN": "SE", "NORWAY": "NO", "DENMARK": "DK", "AUSTRALIA": "AU",
    "ENGLAND": "GB", "BRITAIN": "GB", "SCOTLAND": "GB", "CANADA": "CA",
    "CHILE": "CL", "ARGENTINA": "AR", "URUGUAY": "UY", "PERU": "PE",
    "BRAZIL": "BR", "MEXICO": "MX", "JAMAICA": "JM", "MALAYSIA": "MY",
    "SINGAPORE": "SG", "KOREA": "KR", "INDIA": "IN", "DUBAI": "AE",
}


def _pais(nombre: str) -> str:
    """El pais de la pista, sacado del nombre que manda TVG.

    TVG antepone el pais en MUCHOS de afuera ('AU - Taree', 'GB - Lingfield') y
    los de Estados Unidos y Canada vienen sin prefijo. Pero NO siempre: medido
    el 23 oct 2026, TVG mandaba 'Ascot' y 'Selangor Turf Club' pelados, sin
    prefijo, siendo uno australiano o britanico y el otro malasio.

    Por eso aca se devuelve "" -no se sabe- en vez de "USA" cuando hay un
    prefijo que no se entiende. "USA" es una respuesta con la misma cara de
    seguridad que una correcta, y aguas abajo elige huso horario: `zona_de_pista`
    con pais="USA" contesta Nueva York y nadie se entera, mientras que con "" el
    orquestador escribe un aviso diciendo que no lo sabe. Un valor por defecto
    que se aplica en silencio es una mentira que nadie puede ver.

    Sin prefijo se sigue devolviendo "USA": esa es la convencion real de TVG
    para Estados Unidos y Canada, y son la gran mayoria. Lo que cambia es que un
    prefijo RARO ya no se traga como si fuera de Kentucky.
    """
    n = (nombre or "").strip()
    if " - " not in n:
        return "USA"
    pref = n.split(" - ", 1)[0].strip().upper()
    if 1 <= len(pref) <= 3 and pref.isalpha():
        return pref
    if pref in _PAIS_POR_NOMBRE:
        return _PAIS_POR_NOMBRE[pref]
    return ""     # hay prefijo y no se entiende: se dice que no se sabe


def get_tracks() -> list[dict]:
    """Los hipódromos que TVG está dando HOY. Nada de listas escritas a mano."""
    hoy = _dt.date.today().isoformat()
    salida, vistos = [], set()
    for h in _hipodromos(hoy):
        codigo = (h.get("codigo") or "").strip().upper()
        nombre = (h.get("nombre") or "").strip()
        if not codigo or codigo in vistos:
            continue
        # LAS APUESTAS NO SE GUARDAN COMO PISTAS. Un futures o un Pick que cruza
        # hipodromos no es una pista (Danny, 29 oct 2026). Se filtra tambien
        # aqui, no solo al mostrarlas: si entran a `hipodromos` se quedan para
        # siempre y vuelven a salir en cualquier lista que lea la base.
        _nucleo_mod = _nucleo()
        if _nucleo_mod is not None and getattr(_nucleo_mod, "es_apuesta_no_pista", None):
            if _nucleo_mod.es_apuesta_no_pista(nombre, codigo):
                continue
        vistos.add(codigo)
        salida.append({"codigo": codigo, "nombre": nombre or codigo,
                       "pais": _pais(nombre)})
    return salida


def _hora_utc(carrera: dict) -> str:
    """El instante EXACTO de salida de esa carrera, en UTC e ISO-8601.

    El nucleo guarda `cierre` como un datetime SIN huso pegado pero en hora de
    COLOMBIA. Aca se le pega el huso y se pasa a UTC. Se prefiere
    `_cierre_original` —la hora pautada, que no la pisa nadie— sobre `cierre`,
    que el programa sobrescribe con "ahora" en cuanto una fuente da la carrera
    por cerrada.

    Devuelve "" si no se puede: el orquestador cae entonces a su calculo de
    siempre, que es lo que habia antes de esto.
    """
    core = _nucleo()
    if core is None:
        return ""
    cierre = carrera.get("_cierre_original") or carrera.get("cierre")
    if not isinstance(cierre, _dt.datetime):
        return ""
    try:
        if cierre.tzinfo is None:
            cierre = cierre.replace(tzinfo=core.ZONA_COLOMBIA)
        return cierre.astimezone(_dt.timezone.utc).isoformat()
    except Exception:
        return ""


def get_entries(fecha: str, codigo_hipodromo: str) -> list[dict]:
    """La cartelera de un hipódromo, en la forma que espera el orquestador.

    Devuelve [] si TVG no tiene esa pista: ahí el orquestador sigue con la fuente
    siguiente de la cadena, que es justo la idea.
    """
    cod = (codigo_hipodromo or "").strip().upper()
    hip = next((h for h in _hipodromos(fecha)
                if (h.get("codigo") or "").strip().upper() == cod), None)
    if not hip:
        return []

    carreras = []
    for c in hip.get("carreras", []):
        caballos = []
        for cab in c.get("caballos", []):
            caballos.append({
                "numero":   cab.get("num"),
                "nombre":   cab.get("nombre") or "",
                "jinete":   cab.get("jinete") or "",
                "entrenador": cab.get("entrenador") or "",
                "peso":     cab.get("peso") or "",
                "odds":     cab.get("odds_str") or "",
                "retirado": bool(cab.get("retirado")),
            })
        carreras.append({
            "numero_carrera": c.get("numero"),
            "hora":        c.get("hora") or "",
            "hora_raw":    c.get("hora") or "",
            # LA HORA UTC VIAJA HECHA, NO SE DEDUCE DEL TEXTO.
            #
            # `hora` sale de `_hora_12(cierre)` y `cierre` YA ESTA EN HORA DE
            # COLOMBIA (lo convierte `_tvg_posttime_local`). El orquestador, sin
            # saberlo, leia ese texto y lo volvia a convertir como si fuera la
            # hora LOCAL DEL HIPODROMO —o New York por defecto, para el que no
            # estuviera en TIMEZONE_HIPODROMOS—, asi que `hora_utc` quedaba
            # corrida por la diferencia entre Colombia y ese huso:
            #
            #     Eastern y todo lo que caia en el "por defecto"   60 min ANTES
            #     Los Angeles / Phoenix                           120 min DESPUES
            #     Chicago                                          bien, de pura casualidad
            #
            # Y `hora_utc` es la que manda de verdad: con ella se decide si una
            # carrera sigue abierta (hora_utc + 25 min) y en que orden salen las
            # pistas. O sea que la mayoria se daba por corrida 35 minutos ANTES
            # de largar, las de California seguian abiertas 2 horas DESPUES, y la
            # lista salia revuelta porque cada pista arrastraba un error distinto.
            # Comprobado el 5 sep 2026: Pocono Downs carrera 8 arranco a las 2:19
            # PM y en la base figuraba a la 1:14 PM.
            #
            # Aca se manda el instante exacto, tomado del datetime que ya trae la
            # carrera. Sin texto de por medio no hay nada que reinterpretar.
            "hora_utc":    _hora_utc(c),
            # LOS MINUTOS QUE FALTAN, que no necesitan zona horaria ninguna.
            #
            # Danny (17 sep 2026): "las horas deben ser la de colombia y es tan
            # sencillo como saber la hora actual de colombia, ver la hora que
            # marca en tvg y hacer el calculo matematico... sin importar su zona
            # horaria". Exacto: TVG manda `mtp` —minutos para la largada— y con
            # eso el instante sale de una resta contra el reloj de Colombia, sin
            # saber donde queda la pista. Es el respaldo del respaldo, para
            # cuando no venga `hora_utc`.
            "mtp":         c.get("mtp"),
            "distancia":   c.get("distancia") or "",
            "superficie":  c.get("superficie") or "",
            "caballos":    caballos,
            "wager_types": list(c.get("tipos_disponibles") or []),
        })
    return sorted(carreras, key=lambda x: x["numero_carrera"] or 0)
