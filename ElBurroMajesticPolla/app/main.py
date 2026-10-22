# -*- coding: utf-8 -*-
"""EL BURRO MAJESTIC — el servidor.

Arrancar en Windows, desde la carpeta del proyecto:

    py -m uvicorn app.main:aplicacion --reload --port 8010

Y abrir http://127.0.0.1:8010/docs para probar todo a mano.

Fase 1: esto es solo el nucleo (base de datos + API + informe). La pantalla del
jugador y la del admin son la Fase 2; Telegram es la Fase 3.
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import programa, telegram, vigilante
from app.config import BURRO_DB, STABLETRACK_DB
from app.db import crear_tablas
from app.informe_pdf import como_se_imprime

from app.rutas import acceso, admin, informes, jornadas, paginas, pollas

@asynccontextmanager
async def al_arrancar(_: FastAPI) -> AsyncIterator[None]:
    """Levanta las tablas y pone a mirar el programa.

    El scraping no es un boton que alguien pulse: arranca con el servidor y
    sigue solo. Si el servidor se apaga, al prenderlo vuelve a mirar antes de
    nada, asi que nunca se trabaja con un programa viejo sin saberlo.
    """
    crear_tablas()
    mirando = asyncio.create_task(vigilante.mirar_el_programa())
    try:
        yield
    finally:
        mirando.cancel()


aplicacion = FastAPI(
    title="El Burro Majestic",
    description="Pollas hipicas. Fase 1: nucleo y backend.",
    version="0.1.0",
    lifespan=al_arrancar,
)

aplicacion.include_router(acceso.ruta)
aplicacion.include_router(jornadas.ruta)
aplicacion.include_router(pollas.ruta)
aplicacion.include_router(admin.ruta)
aplicacion.include_router(informes.ruta)
# Las pantallas van al final: la API manda, y lo que sobra lo pinta la web.
aplicacion.include_router(paginas.ruta)


@aplicacion.get("/api/salud")
def salud() -> dict:
    """Si algo no esta, que se vea aqui y no a mitad de una jornada.

    StableTrackPro aprendio esto por las malas: un vigilante que no deja rastro
    de haber mirado es un vigilante que nadie sabe si esta vivo.
    """
    return {
        "sistema": "El Burro Majestic",
        "base_propia": str(BURRO_DB),
        "base_propia_existe": BURRO_DB.exists(),
        "programa_stabletrack": str(STABLETRACK_DB),
        "programa_disponible": programa.disponible(),
        "pdf_se_imprime_con": como_se_imprime(),
        "telegram": telegram.como_esta(),
    }
