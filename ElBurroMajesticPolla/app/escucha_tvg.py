# -*- coding: utf-8 -*-
"""TVG EN VIVO: una conexion que TVG deja abierta y por la que avisa cada vez
que una carrera cambia de estado (SK = salio, RO = resultado oficial...).

Danny (19 nov 2026): que el vigilante, como en StableTrack, espere a que la
fuente avise en vez de preguntar cada minuto: asi todo se ve antes.

Cuando llega un aviso de una pista que tiene jornada en curso, se despierta al
vigilante de la jornada (`despertar`) y hace su vuelta de siempre en ese
momento. LA PREGUNTA DE CADA MINUTO SIGUE COMO RESPALDO: si TVG corta la
conexion o no avisa, todo funciona igual que antes, solo que al minuto.

Solo se suscribe a los ESTADOS (raceStatusUpdate), igual que StableTrack. La
de resultados (raceResultsUpdate) hacia que TVG cortara la conexion, y no
hace falta: el estado RO ya dice que hay resultado oficial.
"""
from __future__ import annotations

import asyncio
import json
import time

URL = "wss://api.tvg.com/cosmo/v1/graphql"
ESTADOS = (
    'subscription { raceStatusUpdate(profile: "PORT-Generic") '
    "{ number status { code } track { code } } }"
)

# Las pistas con jornada en curso. Las pone el vigilante en cada vuelta.
pistas: set[str] = set()

estado: dict = {"conectado": False, "ultimo": 0.0, "avisos": 0, "error": ""}


def vivo() -> bool:
    """Conectada y con señales de vida hace menos de 2 minutos."""
    return estado["conectado"] and time.time() - estado["ultimo"] < 120


async def escuchar(despertar: asyncio.Event) -> None:
    """El bucle: conecta, escucha, y si se cae vuelve a conectar sola."""
    espera = 5
    while True:
        try:
            await _una_conexion(despertar)
            espera = 5
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            estado["error"] = f"{type(e).__name__}: {e}"
        estado["conectado"] = False
        await asyncio.sleep(espera)
        espera = min(espera * 2, 120)


async def _una_conexion(despertar: asyncio.Event) -> None:
    from websockets.asyncio.client import connect  # noqa: PLC0415

    # Sin los pings propios de la libreria: TVG no los contesta y la conexion
    # se caia. Se usa el ping del protocolo, que TVG si contesta.
    async with connect(
        URL,
        subprotocols=["graphql-transport-ws"],
        origin="https://www.tvg.com",
        user_agent_header="Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36",
        open_timeout=15,
        ping_interval=None,
    ) as ws:
        await ws.send(json.dumps({"type": "connection_init", "payload": {}}))
        respuesta = json.loads(await asyncio.wait_for(ws.recv(), 15))
        if respuesta.get("type") != "connection_ack":
            raise RuntimeError("TVG no acepto la conexion en vivo")
        await ws.send(json.dumps({"id": "1", "type": "subscribe", "payload": {"query": ESTADOS}}))
        estado.update(conectado=True, ultimo=time.time(), error="")
        while True:
            try:
                mensaje = await asyncio.wait_for(ws.recv(), 30)
            except asyncio.TimeoutError:
                # Sin novedades en 30 s: se le pregunta si sigue ahi.
                await ws.send(json.dumps({"type": "ping"}))
                if time.time() - estado["ultimo"] > 90:
                    raise RuntimeError("TVG no contesta")
                continue
            estado["ultimo"] = time.time()
            d = json.loads(mensaje)
            tipo = d.get("type")
            if tipo == "ping":
                await ws.send(json.dumps({"type": "pong"}))
            elif tipo == "next":
                carrera = ((d.get("payload") or {}).get("data") or {}).get("raceStatusUpdate") or {}
                pista = ((carrera.get("track") or {}).get("code") or "").upper()
                if pista and pista in pistas:
                    estado["avisos"] += 1
                    despertar.set()
            elif tipo in ("error", "complete"):
                raise RuntimeError(f"TVG corto la suscripcion: {mensaje[:200]}")
