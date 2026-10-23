# -*- coding: utf-8 -*-
"""EL QUE MIRA LA JORNADA DEL DÍA, MINUTO A MINUTO.

El otro vigilante —el del programa— mira cada tres horas y trae lo que va a
correr dentro de unos días. Este mira lo que está corriendo HOY, y por eso va
mucho más rápido: cada dos minutos y medio.

QUÉ PROBLEMA RESUELVE
---------------------
Que los retiros de última hora y los resultados entraran porque alguien
pulsaba un botón. Lo primero falla callado: si nadie pulsa, un caballo que ya
no corre se queda en la pizarra y alguien lo juega. Lo segundo es peor,
porque la gente está esperando: termina una carrera y la tabla no cambia
hasta que al administrador le da por mirar el teléfono.

Así que no hay botón. Mientras haya una jornada abierta o cerrada del día de
hoy, esto la mira solo y hace tres cosas:

    RETIROS      marca el caballo que ya no corre. Nunca lo des-marca: si
                 quedó fuera, se queda fuera. Devolverlo a la carrera por un
                 dato que llegó a medias sería darle puntos a quien no los
                 tiene.
    LLEGADAS     carga el 1º, 2º y 3º en cuanto aparecen, vuelve a calcular
                 los puntos de todas las pollas y manda la tabla al grupo con
                 su PDF.
    HORAS        si el hipódromo mueve una carrera, se mueve también aquí.

LOS EMPATES SALEN SOLOS
-----------------------
El puesto no se lee del orden de las filas sino de lo que pagó cada caballo
(ver `traer_programa.resultados_de`). Cuando dos llegan juntos, los dos cobran
como ganador y los dos quedan en el puesto 1: el empate se carga solo, con sus
5 puntos para cada uno, que es la regla de esta polla.

CUÁNDO TRABAJA Y CUÁNDO NO
--------------------------
Solo cuando hay algo que mirar: una jornada de hoy, abierta o cerrada. Si no
hay ninguna, se duerme. No tiene sentido pedirle la misma página a nadie un
martes a las tres de la mañana.
"""
from __future__ import annotations

import asyncio
import json
from datetime import date, datetime

CADA_SEGUNDOS = 150

ultima_vuelta: dict = {"cuando": None, "jornadas": 0, "retiros": 0, "llegadas": 0, "error": ""}


def _una_vuelta() -> None:
    """Mira las jornadas de hoy. Se corre en un hilo: las peticiones esperan."""
    from app import avisos, calendario
    from app.db import Sesion
    from app.horas import ahora_utc
    from app.modelos import (
        CARRERA_CORRIDA,
        JORNADA_ABIERTA,
        JORNADA_CERRADA,
        Caballo,
        Jornada,
        Resultado,
    )
    from app.puntos import hay_empate, recalcular_polla
    from app.traer_programa import resultados_de

    hoy = date.today().isoformat()
    retiros = llegadas = 0
    cuantas = 0

    with Sesion() as db:
        jornadas = (
            db.query(Jornada)
            .filter(
                Jornada.fecha == hoy,
                Jornada.estado.in_([JORNADA_ABIERTA, JORNADA_CERRADA]),
            )
            .all()
        )
        cuantas = len(jornadas)
        if not jornadas:
            ultima_vuelta.update(
                cuando=datetime.now().isoformat(timespec="seconds"),
                jornadas=0,
                retiros=0,
                llegadas=0,
            )
            return

        for jornada in jornadas:
            ficha = calendario.pista(jornada.fecha, jornada.hipodromo_codigo)
            slug = ficha.get("slug") if ficha else ""

            # ── Retiros y horas, de lo último que se leyó del programa ──────
            leidas = {
                c["numero"]: c
                for c in calendario.ultimas_seis(jornada.fecha, jornada.hipodromo_codigo)
            }
            for carrera in jornada.carreras:
                leida = leidas.get(carrera.numero)
                if leida is None:
                    continue
                if leida["hora_utc"] and carrera.hora_utc != leida["hora_utc"]:
                    carrera.hora_utc = leida["hora_utc"]
                fuera = {
                    h["numero"].strip().upper()
                    for h in leida["caballos"]
                    if h["retirado"]
                }
                for caballo in carrera.caballos:
                    if caballo.numero.strip().upper() in fuera and not caballo.retirado:
                        caballo.retirado = True
                        caballo.retirado_utc = ahora_utc()
                        retiros += 1

            # ── Llegadas ────────────────────────────────────────────────────
            if not slug:
                continue
            puestos_por_carrera = resultados_de(slug, jornada.fecha)
            nuevas = []
            for carrera in jornada.carreras:
                if carrera.resultado is not None:
                    continue  # ya la tiene: no se pisa lo que ya se cargó
                crudos = puestos_por_carrera.get(carrera.numero)
                if not crudos:
                    continue

                conocidos = {c.numero.strip().upper() for c in carrera.caballos}
                puestos = {
                    n.strip().upper(): p
                    for n, p in crudos.items()
                    if n.strip().upper() in conocidos
                }
                if not puestos:
                    # Los números no casan con los de esta carrera: antes que
                    # cargar una llegada inventada, se deja para el admin.
                    continue

                carrera.estado = CARRERA_CORRIDA
                carrera.resultado = Resultado(id_carrera=carrera.id)
                carrera.resultado.puestos_json = json.dumps(puestos)
                carrera.resultado.hubo_empate = hay_empate(puestos)
                carrera.resultado.fuente = "scraping"
                carrera.resultado.cargado_utc = ahora_utc()
                nuevas.append(carrera.orden)
                llegadas += 1

            if nuevas:
                db.flush()
                for polla in jornada.pollas:
                    recalcular_polla(polla)

            db.commit()

            # El aviso al grupo va DESPUÉS de guardar: si algo falla al
            # guardar, no se manda una tabla que no existe.
            if nuevas:
                avisos.tras_carrera(jornada.id, max(nuevas))

    ultima_vuelta.update(
        cuando=datetime.now().isoformat(timespec="seconds"),
        jornadas=cuantas,
        retiros=retiros,
        llegadas=llegadas,
    )


async def mirar_la_jornada() -> None:
    """El bucle. Cada CADA_SEGUNDOS mientras el servidor esté encendido."""
    while True:
        try:
            await asyncio.to_thread(_una_vuelta)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            # Una vuelta que se cae no tumba al vigilante ni al servidor: se
            # anota y se vuelve a intentar en dos minutos y medio.
            ultima_vuelta["error"] = f"{type(e).__name__}: {e}"
        await asyncio.sleep(CADA_SEGUNDOS)
