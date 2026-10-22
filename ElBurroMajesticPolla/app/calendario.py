# -*- coding: utf-8 -*-
"""LO QUE SE CORRE MAÑANA Y PASADO, SEGÚN STAKE.

El Burro no abre navegadores: eso lo hace `herramientas/mirar_stake.py`, que
corre aparte y deja un archivo por día en `datos/stake/<fecha>.json`. Aquí sólo
se leen esos archivos.

POR QUÉ HACE FALTA
------------------
Los scrapers de StableTrackPro traen el programa de un día ESE MISMO día, de
madrugada. Para la polla no sirve: hay que armarla, avisar, cobrar y confirmar
antes de que largue la primera. Stake publica su calendario con días de
antelación, así que de ahí salen las pistas y cuántas carreras corre cada una.

LO QUE DA Y LO QUE NO
---------------------
  SÍ   qué hipódromos corren ese día y cuántas carreras tiene cada uno.
  NO   los caballos. Esos salen después, y se traen de StableTrackPro cuando
       aparezcan (`traer-caballos`).

Por eso una jornada armada desde Stake nace SIN caballos y no se puede abrir
hasta tenerlos: dejar jugar sin caballos sería dejar elegir sobre una lista
vacía.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from app.config import RAIZ, CARRERAS_POR_JORNADA
from app.pistas import codigo_por_nombre

CARPETA = RAIZ / "datos" / "stake"

def _archivo(fecha: str) -> Path:
    return CARPETA / f"{fecha}.json"


def hay(fecha: str) -> bool:
    return _archivo(fecha).exists()


def mirado(fecha: str) -> dict | None:
    """Lo que vio el lector de Stake ese día, o None si nunca lo miró."""
    ruta = _archivo(fecha)
    if not ruta.exists():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return None


def pistas_de(fecha: str, minimo: int = CARRERAS_POR_JORNADA) -> list[dict]:
    """Las pistas de ese día que sirven: de Estados Unidos o Canadá, y con al
    menos `minimo` carreras.

    Una pista con 4 carreras no sirve, porque la polla son las últimas 6. Y una
    de Australia tampoco, aunque tenga doce.

    El filtro se hace AQUÍ y no al guardar: el archivo se queda con todo lo que
    publicó el calendario, así que si mañana hay que aceptar otro país se
    cambia esta función y ya, sin volver a mirar nada.
    """
    datos = mirado(fecha)
    if not datos:
        return []

    salida = []
    for p in datos.get("pistas", []):
        if p.get("cuantas", 0) < minimo:
            continue
        codigo = codigo_por_nombre(p.get("nombre", ""))
        if codigo is None:
            continue
        salida.append({**p, "codigo_pista": codigo})
    return salida


def resumen_proximos(dias: int = 4) -> list[dict]:
    """Para la pantalla de salud: qué sabemos de los próximos días."""
    salida = []
    for cuantos in range(dias):
        dia = (date.today() + timedelta(days=cuantos)).isoformat()
        datos = mirado(dia)
        if datos is None:
            salida.append(
                {
                    "fecha": dia,
                    "cuando": ["hoy", "mañana", "pasado mañana"][cuantos]
                    if cuantos < 3
                    else dia,
                    "mirado": "",
                    "pistas": 0,
                    "con_seis": 0,
                    "bien": False,
                    "dice": "nunca se ha mirado",
                }
            )
            continue

        con_seis = len(pistas_de(dia))
        cuando_lo_vio = datos.get("mirado", "")
        try:
            visto = datetime.fromisoformat(cuando_lo_vio)
            edad = (datetime.now() - visto)
            horas = int(edad.total_seconds() // 3600)
            como = "hace un momento" if horas < 1 else f"hace {horas} h"
        except Exception:
            como = cuando_lo_vio or "—"

        salida.append(
            {
                "fecha": dia,
                "cuando": ["hoy", "mañana", "pasado mañana"][cuantos]
                if cuantos < 3
                else dia,
                "mirado": cuando_lo_vio,
                "pistas": len(datos.get("pistas", [])),
                "con_seis": con_seis,
                "bien": con_seis > 0,
                "dice": f"{con_seis} pistas con 6 carreras o más · visto {como}",
            }
        )
    return salida
