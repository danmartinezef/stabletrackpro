# -*- coding: utf-8 -*-
"""EL PROGRAMA DE LOS PRÓXIMOS DÍAS: qué corre, a qué hora y con qué caballos.

El Burro no sale a buscarlo: eso lo hace `herramientas/traer_programa.py`, que
corre aparte y deja un archivo por día en `datos/programa/`. Aquí sólo se lee.

POR QUÉ HACE FALTA
------------------
El programa completo del día en curso llega el mismo día, de madrugada, y para
la polla no sirve: hay que armarla, avisar, cobrar y confirmar antes de que
largue la primera. Esta fuente publica las entradas con días de antelación, y
con caballos, así que la jornada del sábado se puede dejar lista el jueves.

LO QUE TRAE Y LO QUE NO
-----------------------
  SÍ   las pistas de cada día, sus carreras, la hora de cada una y los
       caballos, con los retirados que ya estuvieran marcados.
  NO   los retirados de última hora. Eso se mira en vivo, cada pocos minutos,
       y de eso se encarga el vigilante de siempre. Esto es la foto del día
       anterior: buena para armar, insuficiente para la media hora previa.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from app.config import CARRERAS_POR_JORNADA, RAIZ

CARPETA = RAIZ / "datos" / "programa"


def _archivo(fecha: str) -> Path:
    return CARPETA / f"{fecha}.json"


def hay(fecha: str) -> bool:
    return _archivo(fecha).exists()


def mirado(fecha: str) -> dict | None:
    """Lo que se leyó de ese día, o None si nunca se miró."""
    ruta = _archivo(fecha)
    if not ruta.exists():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return None


def pistas_de(fecha: str, minimo: int = CARRERAS_POR_JORNADA) -> list[dict]:
    """Las pistas de ese día que sirven para una polla.

    Con menos de 6 carreras no sirve, porque la polla son las últimas 6. El
    filtro por país ya lo hizo quien trajo el programa.
    """
    datos = mirado(fecha)
    if not datos:
        return []
    return [p for p in datos.get("pistas", []) if p.get("cuantas", 0) >= minimo]


def pista(fecha: str, codigo: str) -> dict | None:
    for p in pistas_de(fecha, minimo=1):
        if p.get("codigo") == codigo.upper():
            return p
    return None


def ultimas_seis(fecha: str, codigo: str) -> list[dict]:
    """Las últimas 6 carreras de esa pista, listas para crear la jornada.

    Devuelve lo mismo que da el programa del día en curso, con la misma forma,
    para que a quien crea la jornada le dé igual de dónde vino: una carrera es
    una carrera.
    """
    ficha = pista(fecha, codigo)
    if ficha is None:
        return []

    carreras = sorted(ficha.get("carreras", []), key=lambda c: c["numero"])
    ultimas = carreras[-CARRERAS_POR_JORNADA:]
    salida = []
    for orden, c in enumerate(ultimas, start=1):
        salida.append(
            {
                "id_origen": None,
                "numero": c["numero"],
                "orden": orden,
                "hora_utc": (
                    datetime.fromisoformat(c["hora_utc"]) if c.get("hora_utc") else None
                ),
                "hora_pista_texto": c.get("hora_pista", ""),
                "distancia": c.get("distancia", ""),
                "superficie": c.get("superficie", ""),
                "estado_origen": "abierta",
                "caballos": [
                    {
                        "numero": h["numero"],
                        "nombre": h["nombre"],
                        "jinete": h.get("jinete", ""),
                        "entrenador": h.get("entrenador", ""),
                        "retirado": bool(h.get("retirado")),
                    }
                    for h in c.get("caballos", [])
                ],
            }
        )
    return salida
