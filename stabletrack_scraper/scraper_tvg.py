"""TVG como fuente de hipódromos y carteleras, con las MISMAS formas que las demás.

Por qué existe: hasta ahora la lista de hipódromos que se guardaba en la base salía
de `LISTA_HIPODROMOS`, una lista escrita a mano en config.py. Todo lo que no
estuviera ahí no existía para la base, por más que el cajero lo estuviera viendo en
pantalla. El 13 ago 2026 eso eran 22 hipódromos guardados contra 55 en vivo.

Este módulo lee de TVG lo mismo que ve el cajero, y expone las dos funciones que ya
usa el orquestador, devolviendo exactamente la misma forma que `scraper_hrn`:

    get_tracks()               -> [{"codigo", "nombre", "pais"}]
    get_entries(fecha, codigo) -> [{"numero_carrera", "hora", "hora_raw",
                                    "distancia", "superficie", "caballos",
                                    "wager_types"}]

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

# Ruta RELATIVA (antes hardcodeada a C:\Users\ASUS\...): STScrap\ y stabletrack\
# son hermanas, así que esto vale en cualquier computador.
APP_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "stabletrack"))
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


def _pais(nombre: str) -> str:
    """TVG antepone el país en los de afuera ('AU - Taree', 'GB - Lingfield'). Los
    de Estados Unidos y Canadá vienen sin prefijo."""
    n = (nombre or "").strip()
    if " - " in n:
        pref = n.split(" - ", 1)[0].strip().upper()
        if 1 <= len(pref) <= 3 and pref.isalpha():
            return pref
    return "USA"


def get_tracks() -> list[dict]:
    """Los hipódromos que TVG está dando HOY. Nada de listas escritas a mano."""
    hoy = _dt.date.today().isoformat()
    salida, vistos = [], set()
    for h in _hipodromos(hoy):
        codigo = (h.get("codigo") or "").strip().upper()
        nombre = (h.get("nombre") or "").strip()
        if not codigo or codigo in vistos:
            continue
        vistos.add(codigo)
        salida.append({"codigo": codigo, "nombre": nombre or codigo,
                       "pais": _pais(nombre)})
    return salida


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
            "distancia":   c.get("distancia") or "",
            "superficie":  c.get("superficie") or "",
            "caballos":    caballos,
            "wager_types": list(c.get("tipos_disponibles") or []),
        })
    return sorted(carreras, key=lambda x: x["numero_carrera"] or 0)
