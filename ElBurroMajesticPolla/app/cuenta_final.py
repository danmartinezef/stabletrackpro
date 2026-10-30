# -*- coding: utf-8 -*-
"""LA CUENTA FINAL: puntos definitivos, ganadores, monto repartido, victorias.

POR QUÉ ESTO VIVE APARTE
------------------------
Porque lo hacen dos: el administrador cuando pulsa «Calcular», y el vigilante
cuando ve que las seis carreras ya tienen llegada. Si cada uno lo escribiera a
su manera, tarde o temprano uno reparte el monto como el otro no, y la
diferencia aparece el día que hay plata encima de la mesa.

CUÁNDO SE PUEDE CALCULAR SOLO
-----------------------------
No en cuanto llega la última llegada. Hace falta ESPERAR A QUE SE CIERREN LOS
COBROS, porque del monto sólo participa quien tiene el pago confirmado, y el
administrador tiene un rato después del cierre para ir confirmando. Si se
calculara al segundo de la última carrera, alguien que sí pagó quedaría fuera
del reparto por un papeleo que todavía estaba a tiempo.

Así que la cuenta sola se hace cuando pasan las dos cosas: las seis resueltas
y la ventana de cobros ya cerrada. Antes de eso, el botón sigue estando ahí
para quien tenga prisa.

Y si después aparece un pago, se vuelve a calcular y se vuelve a repartir: la
cuenta se puede hacer dos veces sin que queden dos juegos de ganadores
pegados, porque lo primero que hace es borrar los de antes.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.config import VENTANA_PAGOS_MIN
from app.horas import ahora_utc
from app.jugadas import limite_utc
from app.modelos import (
    CARRERA_CANCELADA,
    JORNADA_ABIERTA,
    JORNADA_CALCULADA,
    JORNADA_CERRADA,
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Ganador,
    Jornada,
)
from app.puntos import recalcular_polla, reparto_del_pozo


def faltan_llegadas(jornada: Jornada) -> list[str]:
    """Las carreras que todavía no están resueltas. Vacía = se puede calcular."""
    return [
        c.etiqueta
        for c in jornada.carreras
        if c.estado != CARRERA_CANCELADA and c.resultado is None
    ]


def fin_de_los_cobros(jornada: Jornada):
    """El instante en que ya no se puede confirmar un pago. None si no se sabe."""
    paro = jornada.cerrada_utc or limite_utc(jornada)
    if paro is None:
        return None
    return paro + timedelta(minutes=VENTANA_PAGOS_MIN)


def le_toca_sola(jornada: Jornada) -> bool:
    """¿Se puede hacer la cuenta sin que nadie pulse nada?"""
    if jornada.estado not in (JORNADA_ABIERTA, JORNADA_CERRADA):
        return False
    if faltan_llegadas(jornada):
        return False
    fin = fin_de_los_cobros(jornada)
    if fin is None:
        # Sin hora de cierre no hay manera de saber si los cobros ya pasaron:
        # eso lo decide una persona, no esto.
        return False
    return ahora_utc() >= fin


def cerrar_la_cuenta(db: Session, jornada: Jornada) -> dict:
    """Hace la cuenta. Devuelve los ganadores y a quién dejó fuera el pago.

    Levanta ValueError con la lista de carreras si falta alguna llegada:
    calcular con una carrera a medias es declarar un ganador que puede
    cambiar, y eso después se arregla a los gritos, no con código.

    NO manda el aviso al grupo: eso lo hace quien llama, después de guardar.
    """
    pendientes = faltan_llegadas(jornada)
    if pendientes:
        raise ValueError(", ".join(pendientes))

    for polla in jornada.pollas:
        recalcular_polla(polla)
    db.flush()

    # EL MONTO SOLO LO COBRA QUIEN PAGO. Va de la mano con la hoja publica: si
    # al que no pago no se le muestra en la tabla que ve el grupo, tampoco
    # puede llevarse el monto. Lo contrario seria premiar al unico que no puso.
    # Si quieres que el que no pago igual pueda ganar, es quitar el True.
    reparto = reparto_del_pozo(jornada, solo_pagadas=True)

    sin_pagar = [
        p.etiqueta
        for p in jornada.pollas
        if p.estado == POLLA_ACTIVA and p.pago_estado != PAGO_PAGADO
    ]

    # Se borran los ganadores anteriores: recalcular dos veces no puede dejar
    # dos juegos de ganadores pegados uno al lado del otro.
    for viejo in db.query(Ganador).filter(Ganador.id_jornada == jornada.id).all():
        viejo.usuario.victorias = max(0, viejo.usuario.victorias - 1)
        db.delete(viejo)
    db.flush()

    ganadores = []
    for r in reparto:
        polla = r["polla"]
        db.add(
            Ganador(
                id_jornada=jornada.id,
                id_polla=polla.id,
                id_usuario=polla.id_usuario,
                puntos=r["puntos"],
                premio=r["premio"],
                compartido_entre=r["compartido_entre"],
            )
        )
        # Empate = reparto igualitario Y +1 victoria historica a CADA UNO.
        polla.usuario.victorias += 1
        ganadores.append(
            {
                "etiqueta": polla.etiqueta,
                "jugador": polla.usuario.usuario,
                "puntos": r["puntos"],
                "premio": r["premio"],
                "compartido_entre": r["compartido_entre"],
            }
        )

    jornada.estado = JORNADA_CALCULADA
    jornada.calculada_utc = ahora_utc()
    return {"ganadores": ganadores, "dejadas_fuera_por_pago": sin_pagar}
