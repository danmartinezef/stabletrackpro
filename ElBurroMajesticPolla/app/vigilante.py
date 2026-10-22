# -*- coding: utf-8 -*-
"""EL QUE MIRA SOLO. Arranca con el servidor y no hay que acordarse de él.

QUÉ PROBLEMA RESUELVE
---------------------
Que el programa de carreras entrara al sistema porque alguien se acordó de
pulsar un botón. Eso falla el día que nadie se acuerda, y falla callado: la
jornada del sábado simplemente no está, y uno se enfera el sábado.

Así que esto va dentro del servidor: mientras El Burro esté encendido, cada
pocas horas lee el programa de hoy y de los tres días siguientes, con sus
caballos y sus horas. Cuando el administrador abre «Jornadas», las pistas ya
están ahí; crear la jornada es escoger una y ponerle el pozo.

POR QUÉ CADA TRES HORAS Y NO CADA MINUTO
----------------------------------------
Porque esto es el programa, no los retirados. Un hipódromo publica sus
entradas una vez y las retoca; no cambia cada minuto. Los retiros de última
hora, que sí cambian, son otra cosa y los mira el vigilante en vivo.

SI FALLA, NO TUMBA EL SERVIDOR
------------------------------
Una ronda que se cae (la página no responde, se cayó internet) se anota y se
sigue. El servidor tiene que seguir atendiendo aunque hoy no haya programa:
las jornadas ya creadas no dependen de esto para nada.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta

# Cada cuánto se vuelve a mirar, y hasta cuántos días adelante. Tres días es
# lo que hay publicado de verdad: más allá casi nunca hay entradas.
CADA_HORAS = 3
DIAS_ADELANTE = 4

ultima_ronda: dict = {"cuando": None, "dias": 0, "pistas": 0, "error": ""}


def _una_ronda() -> None:
    """Lee los próximos días. Se corre en un hilo: `httpx.get` es bloqueante."""
    from app.traer_programa import traer

    dias = pistas = 0
    for n in range(DIAS_ADELANTE):
        dia = (date.today() + timedelta(days=n)).isoformat()
        try:
            datos = traer(dia)
            dias += 1
            pistas += len(datos.get("pistas", []))
        except Exception as e:
            # Un día que falla no arrastra a los demás: puede ser que ese día
            # todavía no exista en la página.
            ultima_ronda["error"] = f"{dia}: {type(e).__name__}"
    ultima_ronda.update(
        cuando=datetime.now().isoformat(timespec="seconds"), dias=dias, pistas=pistas
    )


async def mirar_el_programa() -> None:
    """El bucle. Mira al arrancar y luego cada CADA_HORAS."""
    while True:
        try:
            await asyncio.to_thread(_una_ronda)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            ultima_ronda["error"] = f"{type(e).__name__}: {e}"
        await asyncio.sleep(CADA_HORAS * 3600)
