# -*- coding: utf-8 -*-
"""LA PANTALLA, ARMADA UNA SOLA VEZ.

La tabla de la jornada se ve en tres sitios: la web del jugador, la del admin y
el PDF. Si cada uno la armara por su cuenta, tarde o temprano dirian cosas
distintas (StableTrackPro tiene una auditoria entera para eso,
`auditoria_paridad.py`). Aqui se arma UNA vez y los tres la pintan.

La unica diferencia entre la web y el PDF es la ZONA HORARIA: la web va en la
hora del jugador, el PDF en hora de Venezuela. Por eso `armar` recibe la zona y
nada mas.
"""
from __future__ import annotations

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


def _hora(instante, zona: str) -> str:
    if instante is None:
        return "—"
    return en_zona(instante, zona).strftime(_FORMATO_HORA).lstrip("0").replace("AM", "am").replace("PM", "pm")


def armar(jornada: Jornada, zona_vista: str | None = None) -> dict:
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
    for puesto, polla in enumerate(tabla_de_la_jornada(jornada), start=1):
        tabla.append(
            {
                "puesto": puesto,
                "id": polla.id,
                "etiqueta": polla.etiqueta,
                "jugador": polla.usuario.usuario,
                "nombre_real": polla.usuario.nombre_real,
                "indice": polla.indice,
                "puntos": polla.puntos,
                "pagada": polla.pago_estado == PAGO_PAGADO,
                "pago_estado": polla.pago_estado,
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
        )

    # Retirados, en vivo y por carrera: es el panel de la derecha.
    retirados = [
        {
            "carrera": c.etiqueta,
            "orden": c.orden,
            "numero": cab.numero,
            "nombre": cab.nombre,
        }
        for c in jornada.carreras
        for cab in c.caballos
        if cab.retirado
    ]

    # La pizarra: las 6 llegadas, con los empates dichos en voz alta.
    pizarra = [
        {
            "carrera": c["etiqueta"],
            "orden": c["orden"],
            "cancelada": c["cancelada"],
            "hay_resultado": c["tiene_resultado"],
            "llegada": _llegada(c),
            "empates": c["empates"],
        }
        for c in carreras
    ]

    punteros = lideres(jornada)
    reparto = reparto_del_pozo(jornada) if punteros and punteros[0].puntos > 0 else []

    tope = limite_utc(jornada)
    return {
        "jornada": {
            "id": jornada.id,
            "fecha": jornada.fecha,
            "hipodromo": jornada.hipodromo_nombre,
            "codigo": jornada.hipodromo_codigo,
            "pais": jornada.pais,
            "estado": jornada.estado,
            "pozo": float(jornada.pozo or 0),
            "cuota": float(jornada.cuota or 0),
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
            "pollas_activas": sum(1 for p in jornada.pollas if p.estado == POLLA_ACTIVA),
            "equivalencias": equivalencias(jornada.cierre_utc, zona_pista, zona)
            if jornada.cierre_utc
            else [],
        },
        "carreras": carreras,
        "tabla": tabla,
        "pizarra": pizarra,
        "retirados": retirados,
        "lider": [
            {"etiqueta": p.etiqueta, "puntos": p.puntos, "jugador": p.usuario.usuario}
            for p in punteros
        ],
        "empate_en_punta": len(punteros) > 1,
        "reparto": [
            {
                "etiqueta": r["polla"].etiqueta,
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
