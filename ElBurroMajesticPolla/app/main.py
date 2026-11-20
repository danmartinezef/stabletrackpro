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
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app import escucha_tvg, programa, salida_real, telegram, vigilante, vigilante_jornada
from app.acceso import admin_actual
from app.config import BURRO_DB, STABLETRACK_DB
from app.db import crear_tablas
from app.informe_pdf import como_se_imprime
from app.modelos import Usuario

from app.rutas import acceso, admin, informes, jornadas, paginas, pollas

def direcciones_en_la_red() -> list[str]:
    """Las direcciones de ESTA maquina en la red de la casa, para el telefono.

    127.0.0.1 solo sirve aqui mismo; desde el telefono no existe. Hay que
    darle la direccion de la maquina en el wifi, y esa cambia: depende del
    router, y el router la reparte de nuevo cada tanto. Preguntarsela al
    sistema cada vez que arranca es la unica forma de que no quede escrita en
    ningun sitio una direccion que manana ya no es.

    POR QUE NO SE PREGUNTA "POR DONDE SALGO A INTERNET"
    ---------------------------------------------------
    Porque en esta maquina hay VPN, y entonces la respuesta es la direccion
    del tunel (10.2.0.2), que no sirve: el telefono esta en el wifi de la
    casa, no dentro del tunel. Asi que se miran TODAS las direcciones de la
    maquina y se ponen adelante las del wifi de casa, que son las 192.168.
    Las de tunel, 10.x, van al final porque casi siempre son eso.
    """
    sueltas = set()
    try:
        _, _, ips = socket.gethostbyname_ex(socket.gethostname())
        sueltas.update(ips)
    except Exception:
        pass
    try:
        for dato in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            sueltas.add(dato[4][0])
    except Exception:
        pass

    def que_tan_buena(ip: str) -> int:
        if ip.startswith("192.168."):
            return 0                      # el wifi de casa, casi siempre
        if ip.startswith("172."):
            return 1
        if ip.startswith("10."):
            return 2                      # suele ser VPN
        return 3

    utiles = [
        ip
        for ip in sueltas
        if not ip.startswith(("127.", "169.254."))
    ]
    return sorted(utiles, key=lambda ip: (que_tan_buena(ip), ip))


@asynccontextmanager
async def al_arrancar(_: FastAPI) -> AsyncIterator[None]:
    """Levanta las tablas y pone a mirar el programa.

    El scraping no es un boton que alguien pulse: arranca con el servidor y
    sigue solo. Si el servidor se apaga, al prenderlo vuelve a mirar antes de
    nada, asi que nunca se trabaja con un programa viejo sin saberlo.
    """
    crear_tablas()

    # Que la direccion del telefono se vea al arrancar, y no haya que
    # buscarla en ningun lado ni acordarse de ella.
    en_la_red = direcciones_en_la_red()
    print("\n  EL BURRO MAJESTIC")
    print("  En esta maquina:   http://127.0.0.1:8010/")
    if en_la_red:
        print(f"  Desde el telefono: http://{en_la_red[0]}:8010/")
        print("  (el telefono tiene que estar en el mismo wifi)")
        for otra in en_la_red[1:]:
            print(f"  Si esa no abre, prueba: http://{otra}:8010/")
    else:
        print("  No pude averiguar la direccion de esta maquina en el wifi.")
    print("")

    # DOS VIGILANTES, A DOS VELOCIDADES.
    # El del programa mira cada tres horas lo que va a correr en unos dias.
    # El de la jornada mira cada minuto lo que esta corriendo
    # HOY: retiros de ultima hora y llegadas. Ninguno de los dos es un boton.
    mirando = [
        asyncio.create_task(vigilante.mirar_el_programa()),
        asyncio.create_task(vigilante_jornada.mirar_la_jornada()),
        # TVG en vivo: despierta al de la jornada en cuanto algo cambia.
        asyncio.create_task(escucha_tvg.escuchar(vigilante_jornada.despertar)),
    ]
    # Stake y NYRA (los lectores de StableTrack): el arranque de verdad, en su
    # propio hilo (ver `salida_real.arrancar`).
    salida_real.arrancar(
        vigilante_jornada.despertar, vigilante_jornada.arranque_rapido, asyncio.get_running_loop()
    )
    try:
        yield
    finally:
        for tarea in mirando:
            tarea.cancel()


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
def salud(_: Usuario = Depends(admin_actual)) -> dict:
    """Si algo no esta, que se vea aqui y no a mitad de una jornada.

    StableTrackPro aprendio esto por las malas: un vigilante que no deja rastro
    de haber mirado es un vigilante que nadie sabe si esta vivo.

    SOLO EL ADMINISTRADOR. Esto contestaba a cualquiera que escribiera la
    direccion, y de paso le decia en que carpeta vive la base de datos y los
    numeros de los dos chats de Telegram. Ninguna de las dos cosas es una
    llave, pero las dos son el plano de la casa, y el plano no se deja en la
    acera. Quien lo mira de verdad es el administrador, desde «Mi cuenta».
    """
    return {
        "sistema": "El Burro Majestic",
        "base_propia": str(BURRO_DB),
        "base_propia_existe": BURRO_DB.exists(),
        # Solo se nombra si de verdad esta: una ruta a un archivo que no
        # existe, puesta ahi como si fuera un dato, hace perder el tiempo a
        # quien venga a mirar por que algo no va.
        "programa_otro_sistema": (
            str(STABLETRACK_DB) if STABLETRACK_DB.exists() else "no esta en esta maquina"
        ),
        "programa_disponible": programa.disponible(),
        "pdf_se_imprime_con": como_se_imprime(),
        "telegram": telegram.como_esta(),
    }
