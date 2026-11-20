# -*- coding: utf-8 -*-
"""LAS REGLAS DE UNA JUGADA: cuando se puede, y cuando ya esta tomada.

LA FIRMA
--------
Una polla son 6 elecciones en 6 carreras concretas.

AQUI SE CALCULABA UNA FIRMA -las 6 elecciones hechas un hash- para que no
existieran dos pollas iguales. Esa regla se quito: ahora dos personas
pueden jugar exactamente los mismos seis caballos.

Se guarda en una columna con indice UNICO por jornada, asi que la que decide si
hay duplicado es la base de datos, no una consulta previa. La diferencia
importa: entre "consultar si existe" y "guardar" pasan milisegundos, y dos
jugadores pulsando a la vez en el ultimo minuto se cuelan por ese hueco. Con el
indice unico, el segundo recibe un error y vuelve a elegir.

EL CIERRE Y LOS 10 MINUTOS
--------------------------
La polla cierra a la hora de salida de la 1a de las 6, mas los minutos de
gracia. Y esa hora es LA DEL HIPODROMO: si la pista corre a las 2:10 pm de su
hora, el cierre es ese instante, aunque el jugador lo vea como 2:40 pm en
Caracas o 7:10 pm en Madrid. Por eso todo se compara en UTC, que es el mismo
instante para todos, y la hora local solo se muestra.

SUPUESTO QUE CONVIENE CONFIRMAR: entiendo "10 minutos de gracia" como que la
polla se sigue aceptando hasta 10 minutos DESPUES de la salida de la primera.
Si lo que quieres es que cierre 10 minutos ANTES, es cambiar el signo en
`limite_utc` y nada mas.
"""
from __future__ import annotations

from datetime import timedelta

from app.config import CIERRE_ANTES_MIN
from app.horas import ahora_utc
from app.modelos import (
    CARRERA_CANCELADA,
    JORNADA_ABIERTA,
    POLLA_ACTIVA,
    Carrera,
    Jornada,
    Polla,
)


# REABIERTA POR EL ADMIN: se queda abierta hasta que entra la llegada de la
# siguiente carrera (o un admin la cierra). Se marca con una gracia tan larga
# que el reloj nunca la cierra; la cierra el vigilante al ver la llegada.
GRACIA_REABIERTA = 100_000


def reabierta(jornada: Jornada) -> bool:
    return (jornada.gracia_min or 0) >= GRACIA_REABIERTA


def minutos_antes(jornada: Jornada) -> int:
    """Cuantos minutos antes de la 1a cierra esta jornada."""
    if jornada.cierre_antes_min is None:
        return CIERRE_ANTES_MIN
    return jornada.cierre_antes_min


def al_arrancar(jornada: Jornada) -> bool:
    """Cierra cuando la 1a ARRANCA de verdad (TVG la marca salida), no a una hora."""
    return minutos_antes(jornada) == 0 and not reabierta(jornada)


def limite_utc(jornada: Jornada):
    """El instante exacto en que deja de aceptarse una polla. None si no se sabe."""
    if jornada.cierre_utc is None:
        return None
    return jornada.cierre_utc + timedelta(minutes=jornada.gracia_min or 0)


def esta_abierta(jornada: Jornada) -> bool:
    if jornada.estado != JORNADA_ABIERTA:
        return False
    if al_arrancar(jornada):
        # No hay hora: la cierra el vigilante en cuanto la 1a arranca.
        return True
    tope = limite_utc(jornada)
    if tope is None:
        # Sin hora de la primera carrera no hay como cerrar: mejor no aceptar
        # jugadas que aceptarlas sin saber si ya largo.
        return False
    return ahora_utc() < tope


def segundos_para_cerrar(jornada: Jornada) -> int:
    """Para el contador de la pantalla. Nunca negativo."""
    tope = limite_utc(jornada)
    if tope is None:
        return 0
    return max(0, int((tope - ahora_utc()).total_seconds()))


def caballos_validos(carrera: Carrera) -> list[dict]:
    """Los caballos que se pueden elegir. El retirado se muestra, pero no vale.

    La pantalla pinta en verde los validos; aqui se dice cual es cual, para que
    el verde no sea una opinion del frontend.
    """
    cancelada = carrera.estado == CARRERA_CANCELADA
    return [
        {
            "numero": c.numero,
            "nombre": c.nombre,
            "jinete": c.jinete,
            # El entrenador tambien: al abrir una carrera se quiere ver quien
            # la corre y quien la prepara, no solo el numero.
            "entrenador": c.entrenador,
            "retirado": c.retirado,
            "cuota": c.cuota or "",
            "valido": (not c.retirado) and (not cancelada),
        }
        for c in sorted(carrera.caballos, key=lambda c: (len(c.numero), c.numero))
    ]


def siguiente_indice(jornada: Jornada, id_usuario: int) -> int:
    """El numero que va detras del nombre: "JuanPerez 1", "JuanPerez 2"...

    Se cuentan TODAS las pollas del jugador en la jornada, canceladas incluidas:
    si la 2 se cancelo, la siguiente es la 3. Reusar el 2 haria que dos papeles
    distintos tuvieran el mismo nombre.
    """
    usadas = [p.indice for p in jornada.pollas if p.id_usuario == id_usuario]
    return (max(usadas) + 1) if usadas else 1


class JugadaRechazada(Exception):
    """Con un motivo que se le puede mostrar al jugador tal cual."""

    def __init__(self, motivo: str, codigo: str = "rechazada"):
        super().__init__(motivo)
        self.motivo = motivo
        self.codigo = codigo


def revisar_seleccion(jornada: Jornada, elegidos: dict[int, str]) -> list[tuple[Carrera, str, str]]:
    """Comprueba las 6 elecciones y devuelve [(carrera, numero, nombre)].

    Revienta con `JugadaRechazada` y un motivo en castellano llano. No se acepta
    una polla a medias: o estan las 6, o no hay jugada.
    """
    carreras = {c.orden: c for c in jornada.carreras}
    faltan = sorted(set(carreras) - set(elegidos))
    if faltan:
        cuales = ", ".join(carreras[o].etiqueta for o in faltan)
        raise JugadaRechazada(f"Faltan carreras por elegir: {cuales}", "incompleta")

    sobran = sorted(set(elegidos) - set(carreras))
    if sobran:
        raise JugadaRechazada(f"Esa jornada no tiene las carreras {sobran}", "carrera_ajena")

    resueltas: list[tuple[Carrera, str, str]] = []
    for orden in sorted(carreras):
        carrera = carreras[orden]
        pedido = (elegidos[orden] or "").strip().upper()
        if not pedido:
            raise JugadaRechazada(f"{carrera.etiqueta}: no elegiste caballo", "incompleta")

        caballo = next(
            (c for c in carrera.caballos if c.numero.strip().upper() == pedido), None
        )
        if caballo is None:
            raise JugadaRechazada(
                f"{carrera.etiqueta}: el caballo {pedido} no esta en esa carrera", "caballo_ajeno"
            )
        if caballo.retirado:
            raise JugadaRechazada(
                f"{carrera.etiqueta}: {pedido} {caballo.nombre} esta retirado, elige otro",
                "retirado",
            )
        resueltas.append((carrera, caballo.numero, caballo.nombre))

    return resueltas
