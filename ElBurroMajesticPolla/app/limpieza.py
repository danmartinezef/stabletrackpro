# -*- coding: utf-8 -*-
"""LA LIMPIEZA: QUE SE VE EN «JORNADAS» Y QUE SE QUEDA EN EL SERVIDOR.

DOS PLAZOS, Y NINGUNO BORRA LOS NUMEROS
---------------------------------------
1. LOS MARTES A LAS 12 AM (hora oficial) una jornada que ya termino
   -calculada o cancelada- deja de salir en la pagina de Jornadas. Sigue
   entera en el historial: solo se quita de la lista de lo que esta en juego.

2. A LOS 30 DIAS se borra del servidor el detalle -carreras, caballos,
   pollas con sus jugadas, ganadores y sus PDF- para no gastar espacio. Antes
   de borrar se guardan LOS NUMEROS en `resumenes_jornada`: cuantos jugaron,
   cuanto se cobro, quien gano y cuanto, y lo de cada jugador (cuantas jugo,
   su mejor puntaje, cuanto pago y cuanto cobro). El historial sale de ahi.

Lo que NO se borra: la jornada misma (su fecha, pista y monto), el rastro
del dinero (`movimientos_pago`, que se queda sin polla pero con su nota) y
las victorias de cada uno, que viven en su cuenta.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from app.config import SALIDAS, ZONA_OFICIAL
from app.horas import ahora_utc, en_zona

DIAS_EN_SERVIDOR = 30
TERMINADAS = ("calculada", "cancelada")


def proximo_martes(dia: date) -> date:
    """El primer martes DESPUES de ese dia (si es martes, el de la otra semana)."""
    faltan = (1 - dia.weekday()) % 7 or 7
    return dia + timedelta(days=faltan)


def hoy_oficial() -> date:
    return en_zona(ahora_utc(), ZONA_OFICIAL).date()


def se_quita_de_jornadas(jornada) -> bool:
    """¿Ya paso el martes a las 12 am que la saca de la lista de Jornadas?"""
    if jornada.estado not in TERMINADAS:
        return False
    try:
        dia = datetime.strptime(jornada.fecha, "%Y-%m-%d").date()
    except ValueError:
        return False
    return hoy_oficial() >= proximo_martes(dia)


def numeros_de(db, jornada) -> dict:
    """Los numeros de una jornada, como los muestra el historial.

    Los mismos se usan en vivo y para guardar el resumen antes de borrar:
    asi lo que se ve antes y despues de la limpieza es igual.
    """
    from app.modelos import PAGO_PAGADO, POLLA_ACTIVA, Ganador  # noqa: PLC0415

    activas = [p for p in jornada.pollas if p.estado == POLLA_ACTIVA]
    pagadas = [p for p in activas if p.pago_estado == PAGO_PAGADO]
    cuota = float(jornada.cuota or 0)
    ganadores = db.query(Ganador).filter(Ganador.id_jornada == jornada.id).all()

    jugadores: dict[str, dict] = {}
    for p in activas:
        j = jugadores.setdefault(
            str(p.id_usuario),
            {"pollas": 0, "mejor": None, "puntos": 0, "pagado": 0.0, "premio": 0.0, "gano": False},
        )
        j["pollas"] += 1
        j["puntos"] += p.puntos
        j["mejor"] = p.puntos if j["mejor"] is None else max(j["mejor"], p.puntos)
        if p.pago_estado == PAGO_PAGADO:
            j["pagado"] += cuota
    for g in ganadores:
        j = jugadores.setdefault(
            str(g.id_usuario),
            {"pollas": 0, "mejor": None, "puntos": 0, "pagado": 0.0, "premio": 0.0, "gano": False},
        )
        j["gano"] = True
        j["premio"] += float(g.premio or 0)

    return {
        "participantes": len({p.id_usuario for p in pagadas}),
        "pollas": len(pagadas),
        "sin_confirmar": len(activas) - len(pagadas),
        "canceladas": len([p for p in jornada.pollas if p.estado != POLLA_ACTIVA]),
        "cobrado": len(pagadas) * cuota,
        "ganadores": [
            {"etiqueta": g.polla.etiqueta, "puntos": g.puntos, "premio": float(g.premio or 0)}
            for g in ganadores
        ],
        "jugadores": jugadores,
    }


def resumen_guardado(db, jornada) -> dict | None:
    """Los numeros guardados de una jornada ya limpiada, o None."""
    from app.modelos import ResumenJornada  # noqa: PLC0415

    fila = db.query(ResumenJornada).filter(ResumenJornada.id_jornada == jornada.id).first()
    if fila is None:
        return None
    try:
        return json.loads(fila.datos_json)
    except (TypeError, ValueError):
        return None


def limpiar_lo_viejo(db) -> list[int]:
    """Guarda los numeros y borra el detalle de lo que tiene mas de 30 dias.

    Devuelve las jornadas limpiadas. Se puede llamar cuantas veces se quiera:
    lo ya limpiado no se toca.
    """
    from app.modelos import Ganador, Jornada, ResumenJornada  # noqa: PLC0415

    tope = (hoy_oficial() - timedelta(days=DIAS_EN_SERVIDOR)).isoformat()
    viejas = (
        db.query(Jornada)
        .filter(
            Jornada.estado.in_(TERMINADAS),
            Jornada.fecha < tope,
            Jornada.limpiada_utc.is_(None),
        )
        .all()
    )
    hechas = []
    for jornada in viejas:
        numeros = numeros_de(db, jornada)
        db.add(
            ResumenJornada(
                id_jornada=jornada.id,
                datos_json=json.dumps(numeros, ensure_ascii=False),
            )
        )
        db.flush()

        # Primero lo que apunta a las pollas, despues las pollas (con sus
        # jugadas), y al final las carreras (con caballos y llegadas): las
        # jugadas apuntan a las carreras y tienen que irse antes.
        for g in db.query(Ganador).filter(Ganador.id_jornada == jornada.id).all():
            db.delete(g)
        db.flush()
        for polla in list(jornada.pollas):
            db.delete(polla)
        db.flush()
        for carrera in list(jornada.carreras):
            db.delete(carrera)
        jornada.limpiada_utc = ahora_utc()
        db.flush()

        # Los PDF de esa jornada: «Tabla <pista> <fecha>...pdf».
        # Con la misma limpieza de caracteres que `informe_pdf.nombre_archivo`.
        nombre = jornada.hipodromo_nombre or jornada.hipodromo_codigo or "Hipodromo"
        for malo in '\\/:*?"<>|':
            nombre = nombre.replace(malo, " ")
        nombre = " ".join(nombre.split())
        for archivo in SALIDAS.glob(f"Tabla {nombre} {jornada.fecha}*.pdf"):
            try:
                archivo.unlink()
            except OSError:
                pass
        hechas.append(jornada.id)
    db.commit()
    return hechas
