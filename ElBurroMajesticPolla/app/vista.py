# -*- coding: utf-8 -*-
"""LA PANTALLA, ARMADA UNA SOLA VEZ.

La tabla de la jornada se ve en tres sitios: la web del jugador, la del admin y
el PDF. Si cada uno la armara por su cuenta, tarde o temprano dirian cosas
distintas (StableTrackPro tiene una auditoria entera para eso,
`auditoria_paridad.py`). Aqui se arma UNA vez y los tres la pintan.

DOS COSAS CAMBIAN SEGUN QUIEN MIRE
----------------------------------
`zona_vista`  -> la web va en la hora del jugador; el PDF, en hora de Venezuela.

`publico`     -> LA HOJA QUE VE TODO EL MUNDO SOLO MUESTRA A QUIEN PAGO.
                 Quien no pago no aparece: ni su nombre, ni sus caballos, ni un
                 cartel de "NO PAGADO" al lado. Esa lista es cosa del
                 administrador, y sale en SU pantalla, que es donde sirve para
                 perseguir el cobro. Ponerla en la hoja del grupo es exhibir a
                 alguien delante de veinte personas por una transferencia que a
                 lo mejor hizo y todavia no se confirmo.
"""
from __future__ import annotations

from datetime import date

from app.config import ZONA_VENEZUELA
from app.horas import ahora_utc, en_zona, equivalencias, texto, zona_valida
from app.jugadas import caballos_validos, limite_utc, segundos_para_cerrar
from app.modelos import (
    CARRERA_CANCELADA,
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Jornada,
)
from app.puntos import (
    empates_explicitos,
    lideres,
    puestos_de,
    reparto_del_pozo,
    tabla_de_la_jornada,
)

_FORMATO_HORA = "%I:%M %p"

DIAS = ("LUNES", "MARTES", "MIÉRCOLES", "JUEVES", "VIERNES", "SÁBADO", "DOMINGO")
MESES = (
    "ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO",
    "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE",
)


def _hora(instante, zona: str) -> str:
    if instante is None:
        return "—"
    return (
        en_zona(instante, zona)
        .strftime(_FORMATO_HORA)
        .lstrip("0")
        .replace("AM", "am")
        .replace("PM", "pm")
    )


def fecha_larga(fecha: str) -> str:
    """'2025-10-11' -> 'SABADO, 11 DE OCTUBRE DE 2025'.

    A mano y no con `locale`: el nombre del mes no puede depender de como este
    configurado el Windows de quien corra esto, ni del VPS, que viene en ingles.
    """
    try:
        d = date.fromisoformat(fecha)
    except ValueError:
        return fecha
    return f"{DIAS[d.weekday()]}, {d.day} DE {MESES[d.month - 1]} DE {d.year}"


def _dos(numero: str) -> str:
    """'4' -> '04'. Los numeros de caballo se leen mejor parejos."""
    limpio = (numero or "").strip()
    return limpio.zfill(2) if limpio.isdigit() else limpio.upper()


def armar(jornada: Jornada, zona_vista: str | None = None, publico: bool = False) -> dict:
    """Todo lo que la pantalla necesita. Sin consultas sueltas por el camino."""
    zona = zona_valida(zona_vista or ZONA_VENEZUELA)
    zona_pista = jornada.zona_horaria

    carreras = []
    for c in jornada.carreras:
        carreras.append(
            {
                "id": c.id,
                "numero": c.numero,
                "orden": c.orden,
                "etiqueta": c.etiqueta,
                # "1a CARRERA" de la polla; el numero del programa va aparte.
                "titulo": f"{c.orden}ª CARRERA",
                "del_programa": f"Carrera {c.numero} del programa",
                "estado": c.estado,
                "cancelada": c.estado == CARRERA_CANCELADA,
                "hora_utc": c.hora_utc,
                "hora_local": _hora(c.hora_utc, zona),
                "hora_hipodromo": _hora(c.hora_utc, zona_pista),
                "hora_venezuela": _hora(c.hora_utc, ZONA_VENEZUELA),
                "distancia": c.distancia,
                "superficie": c.superficie,
                "caballos": caballos_validos(c),
                "puestos": puestos_de(c),
                "empates": empates_explicitos(c),
                "tiene_resultado": c.resultado is not None,
            }
        )

    tabla = []
    for puesto, polla in enumerate(tabla_de_la_jornada(jornada, publico), start=1):
        fila = {
            "puesto": puesto,
            "id": polla.id,
            "etiqueta": polla.etiqueta,
            "nombre": polla.usuario.nombre_real or polla.usuario.usuario,
            "jugador": polla.usuario.usuario,
            "indice": polla.indice,
            "puntos": polla.puntos,
            "selecciones": [
                {
                    "orden": s.orden,
                    "numero": s.numero_caballo,
                    "nombre": s.nombre_caballo,
                    "puntos": s.puntos,
                }
                for s in polla.selecciones
            ],
        }
        if not publico:
            # El estado del pago es cosa del administrador. En la hoja publica
            # no viaja ni como dato: lo que no se manda no se puede filtrar.
            fila["pagada"] = polla.pago_estado == PAGO_PAGADO
            fila["pago_estado"] = polla.pago_estado
        tabla.append(fila)

    # Retirados, por carrera, agrupados como en la hoja: "4a) 02-03".
    retirados = []
    for c in jornada.carreras:
        fuera = [cab for cab in c.caballos if cab.retirado]
        if not fuera:
            continue
        retirados.append(
            {
                "orden": c.orden,
                "titulo": f"{c.orden}ª",
                "carrera": c.etiqueta,
                "del_programa": f"Carrera {c.numero} del programa",
                "numeros": "-".join(_dos(cab.numero) for cab in fuera),
                "caballos": [{"numero": _dos(cab.numero), "nombre": cab.nombre} for cab in fuera],
            }
        )

    # La pizarra: las 6 llegadas, con los empates dichos en voz alta.
    pizarra = []
    for c in carreras:
        llegada = _llegada(c)
        pizarra.append(
            {
                "orden": c["orden"],
                "titulo": f"{c['orden']}ª",
                "carrera": c["etiqueta"],
                "del_programa": c["del_programa"],
                "cancelada": c["cancelada"],
                "hay_resultado": c["tiene_resultado"],
                "llegada": llegada,
                # "04-05-07": los tres primeros, en orden, como se canta.
                "numeros": "-".join(
                    _dos(cab["numero"]) for puesto in llegada for cab in puesto["caballos"]
                ),
                "empates": c["empates"],
            }
        )

    punteros = lideres(jornada, publico)
    reparto = reparto_del_pozo(jornada, publico) if punteros and punteros[0].puntos > 0 else []

    tope = limite_utc(jornada)
    cabecera = {
        "id": jornada.id,
        "fecha": jornada.fecha,
        "fecha_larga": fecha_larga(jornada.fecha),
        "hipodromo": jornada.hipodromo_nombre,
        "codigo": jornada.hipodromo_codigo,
        "pais": jornada.pais,
        "estado": jornada.estado,
        "pozo": float(jornada.pozo or 0),
        "moneda": jornada.moneda,
        "nota": jornada.nota,
        "zona_hipodromo": zona_pista,
        "zona_hipodromo_origen": jornada.zona_origen,
        "zona_vista": zona,
        "cierre_local": texto(jornada.cierre_utc, zona),
        "cierre_hipodromo": texto(jornada.cierre_utc, zona_pista),
        "cierre_venezuela": texto(jornada.cierre_utc, ZONA_VENEZUELA),
        "gracia_min": jornada.gracia_min,
        "limite_local": texto(tope, zona),
        "segundos_para_cerrar": segundos_para_cerrar(jornada),
        # Participantes: las pollas que se muestran, que en la hoja publica son
        # las pagadas. No se dice "2 pollas": se dice cuanta gente esta jugando.
        "participantes": len(tabla),
        "equivalencias": equivalencias(jornada.cierre_utc, zona_pista, zona)
        if jornada.cierre_utc
        else [],
    }
    if not publico:
        # La cuota NO va en la hoja: el pozo no se calcula con ella, asi que
        # ponerla al lado invita a sumar lo que no se suma. Al admin si le hace
        # falta, para cobrar.
        cabecera["cuota"] = float(jornada.cuota or 0)
        cabecera["pollas_activas"] = sum(1 for p in jornada.pollas if p.estado == POLLA_ACTIVA)
        cabecera["pollas_pagadas"] = sum(
            1 for p in jornada.pollas if p.estado == POLLA_ACTIVA and p.pago_estado == PAGO_PAGADO
        )

    return {
        "publico": publico,
        "jornada": cabecera,
        "carreras": carreras,
        "tabla": tabla,
        "pizarra": pizarra,
        "retirados": retirados,
        "lider": [
            {
                "etiqueta": p.etiqueta,
                "nombre": p.usuario.nombre_real or p.usuario.usuario,
                "puntos": p.puntos,
                "jugador": p.usuario.usuario,
            }
            for p in punteros
        ],
        "empate_en_punta": len(punteros) > 1,
        "reparto": [
            {
                "etiqueta": r["polla"].etiqueta,
                "nombre": r["polla"].usuario.nombre_real or r["polla"].usuario.usuario,
                "jugador": r["polla"].usuario.usuario,
                "puntos": r["puntos"],
                "premio": r["premio"],
                "compartido_entre": r["compartido_entre"],
            }
            for r in reparto
        ],
        "generado_utc": ahora_utc(),
        "generado_venezuela": texto(ahora_utc(), ZONA_VENEZUELA),
    }


def _llegada(carrera: dict) -> list[dict]:
    """1o, 2o, 3o de una carrera, con el numero y el nombre del caballo."""
    if carrera["cancelada"]:
        return []
    nombres = {c["numero"].strip().upper(): c["nombre"] for c in carrera["caballos"]}
    por_puesto: dict[int, list[str]] = {}
    for num, puesto in carrera["puestos"].items():
        por_puesto.setdefault(puesto, []).append(num)
    return [
        {
            "puesto": puesto,
            "caballos": [
                {"numero": n, "nombre": nombres.get(n, "")} for n in sorted(por_puesto[puesto])
            ],
        }
        for puesto in sorted(por_puesto)
        if puesto <= 3
    ]
