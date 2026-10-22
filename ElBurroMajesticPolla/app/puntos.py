# -*- coding: utf-8 -*-
"""LA CUENTA DE LOS PUNTOS. Puntuacion oficial: 1o = 5, 2o = 3, 3o = 1.

EL EMPATE ES LA PARTE QUE SE EQUIVOCA SOLA
------------------------------------------
StableTrackPro ya pago el precio de esto (ver `empates.py` alla): cuando dos
caballos llegan juntos, la pista paga LAS DOS COSAS, y cualquier cuenta que
dependa de "el segundo puesto" se rompe, porque EL SEGUNDO PUESTO NO EXISTE.

    Empate en la meta -> puestos {"1": 1, "5": 1, "2": 3}
                         el #1 y el #5 cobran 5 puntos CADA UNO
                         el #2 llego tercero y cobra 1
                         nadie cobra 3

Por eso aqui no se recorre una lista de llegada: se mira el PUESTO que la fuente
le dio a cada caballo, y se busca en la tabla de puntos. El empate no es un caso
especial, es el caso normal visto de frente.

LAS TRES MANERAS DE SACAR CERO
------------------------------
  carrera cancelada  -> 0 para TODOS (regla del negocio, no se reparte nada)
  caballo retirado   -> 0 para quien lo jugo (la jugada queda, el punto no)
  caballo que no entro en los 3 -> 0, obviamente

No se "devuelve" ni se promedia nada: una carrera cancelada vale cero y la
jornada se decide con las otras cinco.
"""
from __future__ import annotations

import json
from collections import defaultdict

from app.config import PUNTOS_POR_PUESTO
from app.modelos import (
    CARRERA_CANCELADA,
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Carrera,
    Jornada,
    Polla,
)


def puestos_de(carrera: Carrera) -> dict[str, int]:
    """{"numero_caballo": puesto}. Vacio si todavia no hay resultado."""
    if carrera.resultado is None:
        return {}
    try:
        crudo = json.loads(carrera.resultado.puestos_json or "{}")
    except json.JSONDecodeError:
        return {}
    salida: dict[str, int] = {}
    for num, puesto in crudo.items():
        try:
            salida[str(num).strip().upper()] = int(puesto)
        except (TypeError, ValueError):
            continue
    return salida


def hay_empate(puestos: dict[str, int]) -> bool:
    vistos: dict[int, int] = defaultdict(int)
    for puesto in puestos.values():
        if puesto in PUNTOS_POR_PUESTO:
            vistos[puesto] += 1
    return any(c > 1 for c in vistos.values())


def empates_explicitos(carrera: Carrera) -> list[dict]:
    """Los empates, dichos con nombre y apellido, para mostrarlos en pantalla.

    El negocio pide que el empate se VEA, no que se adivine del puntaje.
    """
    puestos = puestos_de(carrera)
    por_puesto: dict[int, list[str]] = defaultdict(list)
    for num, puesto in puestos.items():
        por_puesto[puesto].append(num)

    nombres = {c.numero.strip().upper(): (c.nombre or "") for c in carrera.caballos}
    salida = []
    for puesto in sorted(por_puesto):
        iguales = sorted(por_puesto[puesto])
        if len(iguales) < 2 or puesto not in PUNTOS_POR_PUESTO:
            continue
        salida.append(
            {
                "puesto": puesto,
                "puntos": PUNTOS_POR_PUESTO[puesto],
                "caballos": [{"numero": n, "nombre": nombres.get(n, "")} for n in iguales],
            }
        )
    return salida


def puntos_de_caballo(carrera: Carrera, numero_caballo: str) -> int:
    """Lo que vale ese caballo en esa carrera. Cero por cualquiera de las tres."""
    if carrera.estado == CARRERA_CANCELADA:
        return 0

    num = (numero_caballo or "").strip().upper()

    for caballo in carrera.caballos:
        if caballo.numero.strip().upper() == num and caballo.retirado:
            return 0

    puesto = puestos_de(carrera).get(num)
    if puesto is None:
        return 0
    return PUNTOS_POR_PUESTO.get(puesto, 0)


def recalcular_polla(polla: Polla) -> int:
    """Pone al dia los puntos de cada seleccion y el total. Devuelve el total."""
    total = 0
    for sel in polla.selecciones:
        sel.puntos = puntos_de_caballo(sel.carrera, sel.numero_caballo)
        total += sel.puntos
    polla.puntos = total
    return total


def tabla_de_la_jornada(jornada: Jornada, solo_pagadas: bool = False) -> list[Polla]:
    """Las pollas activas ordenadas por puntos. El orden es automatico.

    Se desempata por hora de creacion: a igualdad de puntos, la que se jugo
    primero va arriba. Es un orden de VISTA; el pozo se reparte igual entre
    todas las que empaten en el primer lugar (ver `reparto_del_pozo`).

    `solo_pagadas` es para LA HOJA PUBLICA: ahi solo se muestra a quien pago y
    el admin confirmo. Quien no pago no sale en la hoja que ve todo el mundo;
    sale en la pantalla del administrador, que es donde hay que perseguirlo.
    """
    activas = [
        p
        for p in jornada.pollas
        if p.estado == POLLA_ACTIVA and (not solo_pagadas or p.pago_estado == PAGO_PAGADO)
    ]
    for p in activas:
        recalcular_polla(p)
    return sorted(activas, key=lambda p: (-p.puntos, p.creada_utc, p.id))


def lideres(jornada: Jornada, solo_pagadas: bool = False) -> list[Polla]:
    """Quien va ganando ahora mismo. Varias si van iguales."""
    tabla = tabla_de_la_jornada(jornada, solo_pagadas)
    if not tabla:
        return []
    tope = tabla[0].puntos
    return [p for p in tabla if p.puntos == tope]


def reparto_del_pozo(jornada: Jornada, solo_pagadas: bool = False) -> list[dict]:
    """Todo al primero. Si empatan, partes iguales y +1 victoria a cada uno.

    El ultimo centavo no se pierde: la division deja un resto en centavos que se
    le suma a la primera polla por hora de creacion. Si no, la suma de los
    premios no da el pozo y el cuadre no cierra.
    """
    ganadoras = lideres(jornada, solo_pagadas)
    if not ganadoras:
        return []

    pozo_centavos = int(round(float(jornada.pozo or 0) * 100))
    cuantos = len(ganadoras)
    base, resto = divmod(pozo_centavos, cuantos)

    reparto = []
    for i, polla in enumerate(ganadoras):
        centavos = base + (resto if i == 0 else 0)
        reparto.append(
            {
                "polla": polla,
                "puntos": polla.puntos,
                "premio": round(centavos / 100, 2),
                "compartido_entre": cuantos,
            }
        )
    return reparto
