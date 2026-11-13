# -*- coding: utf-8 -*-
"""LA PANTALLA, ARMADA UNA SOLA VEZ.

La tabla de la jornada se ve en tres sitios: la web del jugador, la del admin y
el PDF. Si cada uno la armara por su cuenta, tarde o temprano dirian cosas
distintas (StableTrackPro tiene una auditoria entera para eso,
`auditoria_paridad.py`). Aqui se arma UNA vez y los tres la pintan.

DOS COSAS CAMBIAN SEGUN QUIEN MIRE
----------------------------------
`zona_vista`  -> la web va en la hora del aparato de cada quien; el PDF, en
                 la hora oficial de la polla.

`publico`     -> LA HOJA QUE VE TODO EL MUNDO SOLO MUESTRA A QUIEN PAGO.
                 Quien no pago no aparece: ni su nombre, ni sus caballos, ni un
                 cartel de "POR CONFIRMAR" al lado. Esa lista es cosa del
                 administrador, y sale en SU pantalla, que es donde sirve para
                 perseguir el cobro. Ponerla en la hoja del grupo es exhibir a
                 alguien delante de veinte personas por una transferencia que a
                 lo mejor hizo y todavia no se confirmo.
"""
from __future__ import annotations

import json

from datetime import date, timedelta

from app.config import PAIS_OFICIAL, ZONA_OFICIAL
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


# LA DISTANCIA Y EL PISO, COMO SE DICEN AQUI. El programa viene de EE. UU.:
# furlongs y millas («6F», «1 1/16M», «1M 70Y») y el piso en ingles.
_METROS = {"F": 201.168, "M": 1609.344, "Y": 0.9144}
_PISOS = {
    "DIRT": "Arena",
    "TURF": "Turf",
    "INNER TURF": "Turf",
    "OUTER TURF": "Turf",
    "ALL WEATHER TRACK": "Sintética",
    "ALL WEATHER": "Sintética",
    "SYNTHETIC": "Sintética",
    "POLYTRACK": "Sintética",
    "TAPETA": "Sintética",
}


def en_metros(distancia: str | None) -> str:
    """«1 1/16M» -> «1.710 m». Redondeado a la decena. Si no se entiende, tal cual."""
    crudo = (distancia or "").strip().upper()
    if not crudo:
        return ""
    import re  # noqa: PLC0415

    total, cuenta = 0.0, 0
    # Cada trozo: un numero (entero, fraccion o los dos) y su unidad.
    for entero, fraccion, unidad in re.findall(
        r"(\d+)?\s*(?:(\d+/\d+))?\s*([FMY])\b", crudo.replace("MILES", "M").replace("MILE", "M")
    ):
        valor = float(entero) if entero else 0.0
        if fraccion:
            arriba, abajo = fraccion.split("/")
            valor += int(arriba) / int(abajo)
        if valor <= 0:
            continue
        total += valor * _METROS[unidad]
        cuenta += 1
    if not cuenta:
        return distancia or ""
    metros = int(round(total / 10.0) * 10)
    return f"{metros:,}".replace(",", ".") + " m"


def piso_en_espanol(superficie: str | None) -> str:
    """«Dirt» -> «Arena». Turf se queda Turf. Lo desconocido, tal cual."""
    crudo = (superficie or "").strip()
    return _PISOS.get(crudo.upper(), crudo)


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


TAPADO = "*****"


def ya_arranco(jornada: Jornada) -> bool:
    """¿Ya largo la 1a carrera de verdad?

    Lo dice el aviso de arranque que deja el vigilante cuando TVG la marca
    salida, o cualquier llegada ya cargada. Si TVG no dijo nada, a los 10
    minutos de su hora se da por arrancada igual.
    """
    from sqlalchemy.orm import object_session  # noqa: PLC0415

    from app.modelos import JORNADA_CALCULADA, Aviso  # noqa: PLC0415

    if jornada.estado == JORNADA_CALCULADA:
        return True
    if any(c.resultado is not None for c in jornada.carreras):
        return True
    db = object_session(jornada)
    if db is not None and db.query(Aviso).filter(
        Aviso.clase == f"arranco_{jornada.id}_1"
    ).first():
        return True
    primera = next((c for c in jornada.carreras if c.orden == 1), None)
    if primera is not None and primera.hora_utc is not None:
        return ahora_utc() >= primera.hora_utc + timedelta(minutes=10)
    return False


def armar(
    jornada: Jornada,
    zona_vista: str | None = None,
    publico: bool = False,
    jugador_que_mira: int | None = None,
) -> dict:
    """Todo lo que la pantalla necesita. Sin consultas sueltas por el camino.

    `jugador_que_mira`: el id del JUGADOR que pide la tabla. Hasta que arranca
    la 1a carrera, las pollas que no son suyas salen con asteriscos, nombre y
    caballos. Se tapan aqui y no en la pantalla: lo que no se manda no se ve
    ni mirando el codigo de la pagina. El admin no lo pasa y lo ve todo.
    """
    zona = zona_valida(zona_vista or ZONA_OFICIAL)
    tapar = jugador_que_mira is not None and not ya_arranco(jornada)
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
                "hora_oficial": _hora(c.hora_utc, ZONA_OFICIAL),
                "distancia": en_metros(c.distancia),
                "superficie": piso_en_espanol(c.superficie),
                "caballos": caballos_validos(c),
                "puestos": puestos_de(c),
                "empates": empates_explicitos(c),
                "tiene_resultado": c.resultado is not None,
            }
        )

    ordenadas = tabla_de_la_jornada(jornada, solo_pagadas=True)

    # Que caballo no corre, por carrera. Se arma una vez y se consulta para
    # cada seleccion: son 6 carreras por polla y puede haber veinte pollas.
    fuera_de_carrera = {
        (c.orden, _dos(cab.numero)): True
        for c in jornada.carreras
        for cab in c.caballos
        if cab.retirado
    }

    # Cuantas pollas muestra cada jugador EN ESTA LISTA. Sirve para no ponerle
    # un "1" al lado a quien solo jugo una vez: un numero que siempre dice lo
    # mismo no informa de nada y encima hace pensar que falta algo. El numero
    # aparece solo cuando hay varias y hay que distinguirlas.
    cuantas_por_jugador: dict[int, int] = {}
    for p in ordenadas:
        cuantas_por_jugador[p.id_usuario] = cuantas_por_jugador.get(p.id_usuario, 0) + 1

    tabla = []
    for puesto, polla in enumerate(ordenadas, start=1):
        fila = {
            "puesto": puesto,
            "id": polla.id,
            # En la tabla manda el USUARIO, no el nombre real: dos personas se
            # pueden llamar igual, y entonces nadie sabe cual de las dos gano.
            # El usuario es unico en todo el sistema. Y el numero de atras dice
            # cual de SUS pollas es, que es la otra mitad del lio: un mismo
            # jugador puede tener tres jugadas en la misma jornada.
            "etiqueta": polla.etiqueta,
            "jugador": polla.usuario.usuario,
            "indice": polla.indice,
            "varias": cuantas_por_jugador.get(polla.id_usuario, 1) > 1,
            # Como se le llama en pantalla: "JuanPerez" a secas si solo jugo
            # una, "JuanPerez 2" si tiene varias.
            "como_sale": (
                polla.etiqueta
                if cuantas_por_jugador.get(polla.id_usuario, 1) > 1
                else polla.usuario.usuario
            ),
            "puntos": polla.puntos,
            # Los numeros van con DOS CIFRAS, igual que en los retirados y en
            # la pizarra. Si en la tabla dice "1" y en los retirados "01",
            # quien busca su caballo no sabe si es el mismo.
            "selecciones": [
                {
                    "orden": s.orden,
                    "numero": _dos(s.numero_caballo),
                    "nombre": s.nombre_caballo,
                    "puntos": s.puntos,
                    # SI EL CABALLO QUE ESCOGIO SE RETIRO, SE DICE EN SU FILA.
                    # Antes solo se decia en el recuadro de retirados, y eso
                    # obliga a cruzar dos sitios: el jugador veia su numero
                    # normal y se enteraba al final, cuando esa casilla daba
                    # cero y no sabia por que.
                    "retirado": fuera_de_carrera.get((s.orden, _dos(s.numero_caballo)), False),
                }
                for s in polla.selecciones
            ],
        }
        if tapar and polla.id_usuario != jugador_que_mira:
            fila.update(etiqueta=TAPADO, jugador=TAPADO, como_sale=TAPADO, varias=False)
            fila["selecciones"] = [
                {"orden": s["orden"], "numero": "**", "nombre": "", "puntos": 0, "retirado": False}
                for s in fila["selecciones"]
            ]
        if not publico:
            # El estado del pago y el nombre real son cosa del administrador.
            # En la hoja publica no viajan ni como dato: lo que no se manda no
            # se puede filtrar.
            fila["nombre_real"] = polla.usuario.nombre_real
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

    # La pizarra: las 6 llegadas. EL EMPATE SE DICE EN SU PROPIA CARRERA.
    #
    # Antes los empates iban juntos en un recuadro al final del panel, y eso
    # obliga a leer dos sitios y cruzarlos: ves "04-05-07" en la 1a y tienes que
    # bajar a ver que el 04 y el 05 llegaron juntos. Ahora la fila de ESA
    # carrera lo dice sola: los caballos que empataron van unidos con un "=",
    # y al lado va el cartel con el puesto y los puntos que cobro cada uno.
    pizarra = []
    for c in carreras:
        llegada = _llegada(c)
        grupos = []
        for puesto in llegada:
            grupos.append("=".join(_dos(cab["numero"]) for cab in puesto["caballos"]))
        pizarra.append(
            {
                "orden": c["orden"],
                "titulo": f"{c['orden']}ª",
                "carrera": c["etiqueta"],
                "del_programa": c["del_programa"],
                "cancelada": c["cancelada"],
                "hay_resultado": c["tiene_resultado"],
                "llegada": llegada,
                # "04=05-07": el 04 y el 05 entraron juntos, el 07 fue tercero.
                "numeros": "-".join(grupos),
                "empates": c["empates"],
                "hay_empate": bool(c["empates"]),
            }
        )

    # HASTA DONDE VA ESTA HOJA. El PDF se manda despues de cada carrera, asi
    # que tiene que decir en su cara cual acaba de terminar: si no, dos hojas
    # del mismo dia se confunden y alguien reclama con la vieja en la mano.
    corte = _corte(carreras, jornada)

    horarios = _horarios(carreras, jornada, zona)

    # NADIE VA GANANDO MIENTRAS NADIE HAYA PUNTUADO. Antes de que corra la
    # primera carrera todos estan a cero, y «van empatados» los treinta: la
    # hoja sellada salia con la lista entera puesta de lideres, que no dice
    # nada y encima la alarga. Lider es quien SACO puntos.
    punteros = [p for p in lideres(jornada, solo_pagadas=True) if p.puntos > 0]
    reparto = reparto_del_pozo(jornada, solo_pagadas=True) if punteros else []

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
        "cierre_oficial": texto(jornada.cierre_utc, ZONA_OFICIAL),
        "gracia_min": jornada.gracia_min,
        "limite_local": texto(tope, zona),
        "segundos_para_cerrar": segundos_para_cerrar(jornada),
        # LA SIGUIENTE QUE CORRE, para el contador: la primera de las seis sin
        # llegada ni cancelada, a su hora del programa.
        "siguiente": _siguiente(jornada, zona),
        # PARTICIPANTES son PERSONAS, no jugadas: si JuanPerez metio tres
        # pollas, sigue siendo un participante. Contar pollas y llamarlas
        # participantes seria inflar la cifra justo en el numero que la gente
        # mira para saber cuanta gente hay.
        "participantes": len(cuantas_por_jugador),
        "pollas_en_juego": len(tabla),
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
        # PAPEL O PANTALLA. Es lo unico que distingue a las dos, y distingue
        # una sola cosa: la tabla de equivalencias horarias. En la pantalla
        # cada quien ve SU hora y no necesita convertir nada; en el papel si,
        # porque esa hoja se manda al grupo y la lee gente en cuatro paises.
        # Lo pone a True `informe_pdf.datos_de`.
        "papel": False,
        # Como se llama el sitio cuya hora lleva el papel. Va aqui y no
        # escrito en la plantilla para que cambiarlo sea cambiar una linea.
        "pais_oficial": PAIS_OFICIAL,
        # Las 6 carreras con sus caballos, para la ventana que se abre al
        # pulsar una casilla. Va como JSON y no como otra consulta porque ya
        # esta todo aqui: pedirlo otra vez seria pedir dos veces lo mismo.
        "carreras_json": json.dumps(
            [
                {
                    "orden": c["orden"],
                    "titulo": c["titulo"],
                    "del_programa": c["del_programa"],
                    "hora_local": c["hora_local"],
                    "hora_hipodromo": c["hora_hipodromo"],
                    "distancia": c["distancia"],
                    "superficie": c["superficie"],
                    "cancelada": c["cancelada"],
                    "caballos": c["caballos"],
                }
                for c in carreras
            ],
            ensure_ascii=False,
        ),
        "jornada": cabecera,
        "corte": corte,
        "carreras": carreras,
        "tabla": tabla,
        "pizarra": pizarra,
        "retirados": retirados,
        "horarios": horarios,
        "lider": [
            {
                "etiqueta": p.etiqueta,
                "puntos": p.puntos,
                "jugador": p.usuario.usuario,
                "varias": cuantas_por_jugador.get(p.id_usuario, 1) > 1,
                "como_sale": (
                    p.etiqueta
                    if cuantas_por_jugador.get(p.id_usuario, 1) > 1
                    else p.usuario.usuario
                ),
            }
            for p in punteros
        ],
        "empate_en_punta": len(punteros) > 1,
        # EL TOP 3, por si el dueño decide premiar tambien al 2º y al 3º.
        # Por PUNTOS: las que empatan comparten el lugar, como en la tabla.
        "podio": _podio(ordenadas, cuantas_por_jugador),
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
        "generado_oficial": texto(ahora_utc(), ZONA_OFICIAL),
    }


def _podio(ordenadas: list, cuantas_por_jugador: dict) -> list[dict]:
    """1º, 2º y 3º lugar por puntos, con quienes estan en cada uno."""
    podio: list[dict] = []
    for p in ordenadas:
        if p.puntos <= 0:
            break
        if not podio or podio[-1]["puntos"] != p.puntos:
            if len(podio) == 3:
                break
            podio.append({"lugar": len(podio) + 1, "puntos": p.puntos, "quienes": []})
        podio[-1]["quienes"].append(
            p.etiqueta if cuantas_por_jugador.get(p.id_usuario, 1) > 1 else p.usuario.usuario
        )
    return podio


def _siguiente(jornada: Jornada, zona: str) -> dict | None:
    """La proxima carrera por correr y cuantos segundos faltan para su hora.

    `en_curso`: ya largo de verdad (TVG la marco salida y el vigilante dejo el
    aviso de arranque) y todavia no tiene llegada.
    """
    from sqlalchemy.orm import object_session  # noqa: PLC0415

    from app.modelos import Aviso  # noqa: PLC0415

    for c in sorted(jornada.carreras, key=lambda c: c.orden):
        if c.resultado is not None or c.estado == CARRERA_CANCELADA or c.hora_utc is None:
            continue
        db = object_session(jornada)
        en_curso = bool(
            db is not None
            and db.query(Aviso).filter(Aviso.clase == f"arranco_{jornada.id}_{c.orden}").first()
        )
        return {
            "orden": c.orden,
            "numero": c.numero,
            "hora_local": _hora(c.hora_utc, zona),
            "segundos": max(0, int((c.hora_utc - ahora_utc()).total_seconds())),
            "en_curso": en_curso,
        }
    return None


def _corte(carreras: list[dict], jornada: Jornada) -> dict:
    """La ultima carrera que ya termino, con su fecha y su hora.

    "Terminar" es tener resultado o estar cancelada: una carrera suspendida
    tambien cerro, y los puntos de esa ya no cambian.
    """
    corridas = [c for c in carreras if c["tiene_resultado"] or c["cancelada"]]
    if not corridas:
        return {
            "hay": False,
            "texto": "Todavía no ha terminado ninguna de las 6",
            "titulo": "",
            "numero": None,
        }

    ultima = corridas[-1]
    cuando = ultima["hora_oficial"]
    return {
        "hay": True,
        "orden": ultima["orden"],
        "titulo": ultima["titulo"],          # "3ª CARRERA"
        "numero": ultima["numero"],          # la del programa
        "cancelada": ultima["cancelada"],
        "hora": cuando,
        "fecha": fecha_larga(jornada.fecha),
        "cuantas_van": len(corridas),
        "texto": (
            f"{ultima['orden']}ª de 6 — Carrera {ultima['numero']} del programa"
            + (" (CANCELADA)" if ultima["cancelada"] else f" — corrió {cuando}")
        ),
    }


# LAS OTRAS HORAS DEL PAPEL.
#
# Van al final de la tabla, despues de la oficial y de la pista, para quien lee
# la hoja desde afuera. No es una lista de paises: es una lista de RELOJES, y
# por eso cada fila nombra ciudades. "Colombia" y "Peru" son el mismo reloj, y
# ponerlos en dos filas con la misma hora hace dudar de que esten bien.
#
# Si dos de estos marcan la misma hora ese dia —pasa seguido, y cambia segun
# el horario de verano de cada pais— se juntan solos en una sola fila. Asi la
# tabla no crece con filas gemelas.
OTROS_RELOJES: tuple[tuple[str, str], ...] = (
    ("Nueva York · Miami · Toronto", "America/New_York"),
    ("Santo Domingo · Puerto Rico", "America/Santo_Domingo"),
    ("Bogotá · Lima · Panamá", "America/Bogota"),
    ("Chicago · Houston", "America/Chicago"),
    ("Ciudad de México", "America/Mexico_City"),
    ("Los Ángeles", "America/Los_Angeles"),
    ("Buenos Aires · Montevideo", "America/Argentina/Buenos_Aires"),
    ("Santiago de Chile", "America/Santiago"),
    ("São Paulo", "America/Sao_Paulo"),
    ("Madrid · Barcelona", "Europe/Madrid"),
)


def _diferencia(instante, zona: str) -> str:
    """«3 horas menos», «misma hora», «6 horas más» — respecto a la oficial.

    Se dice en palabras y no con un signo porque un «-2» al lado de una hora
    se lee como si hubiera que restarselo a ESA hora, y es al reves: la hoja
    ya trae la hora de la polla, y esto dice que marca el reloj de allá.
    """
    if instante is None:
        return ""
    aqui = en_zona(instante, ZONA_OFICIAL)
    alla = en_zona(instante, zona)
    minutos = int(
        (alla.utcoffset().total_seconds() - aqui.utcoffset().total_seconds()) // 60
    )
    if minutos == 0:
        return "misma hora"
    signo = "más" if minutos > 0 else "menos"
    minutos = abs(minutos)
    horas, resto = divmod(minutos, 60)
    if horas and resto:
        cuanto = f"{horas} h {resto} min"
    elif horas:
        cuanto = f"{horas} hora" + ("s" if horas != 1 else "")
    else:
        cuanto = f"{resto} min"
    return f"{cuanto} {signo}"


def _horarios(carreras: list[dict], jornada: Jornada, zona_vista: str) -> dict:
    """LAS SEIS HORAS, DICHAS EN CADA SITIO, UNA FILA POR SITIO.

    Esta tabla es del PAPEL. En la pantalla cada quien ve ya su propia hora,
    asi que alli no se pinta (ver `_hoja.html`).

    Lo que habia antes era una sola hora (la del cierre) repetida en cuatro
    zonas, y no se entendia: quien lo leia no sabia si eso era la primera
    carrera, la ultima o que. Esto dice lo unico que la gente quiere saber —
    *a que hora corre cada una donde yo estoy*— y lo dice de corrido: una
    columna por carrera, una fila por lugar.

    EL ORDEN IMPORTA. Arriba van las dos horas que mandan —la OFICIAL de la
    polla, que es la que lleva el papel, y la de la pista— y de ahi para
    abajo el resto de America y España, que son para ubicarse, no para
    regirse.

    La fila del hipodromo lleva el nombre de la pista, no el de la zona IANA:
    "Gulfstream Park" se entiende, "America/New_York" no.
    """

    # El instante sobre el que se calculan las diferencias: la 1a de las 6.
    momento = next(
        (c["hora_utc"] for c in carreras if c["hora_utc"]), None
    ) or ahora_utc()

    def _fila(etiqueta: str, zona: str, aclara: str = "") -> dict:
        return {
            "etiqueta": etiqueta,
            "zona": zona,
            "aclara": aclara,
            "es_referencia": zona == ZONA_OFICIAL,
            "horas": [
                "—" if c["cancelada"] else _hora(c["hora_utc"], zona) for c in carreras
            ],
            "dia": en_zona(carreras[0]["hora_utc"], zona).strftime("%d/%m")
            if carreras and carreras[0]["hora_utc"]
            else "",
            "cierre": _hora(limite_utc(jornada), zona) if limite_utc(jornada) else "—",
            # CUANTO HAY QUE SUMAR O RESTAR. Es lo unico que de verdad hace
            # falta saber: la hoja ya trae las horas de la polla, y quien
            # esta en Madrid solo necesita "seis horas mas" para situarse.
            # Se calcula sobre el instante de la 1a carrera y no sobre "hoy",
            # porque el horario de verano cambia la cuenta segun el dia.
            "diferencia": _diferencia(momento, zona),
        }

    # 1) Las que mandan. La de la pista va siempre, aunque marque lo mismo que
    #    la oficial: a veces coinciden y en noviembre, cuando alla atrasen el
    #    reloj, se separan. Quitarla el dia que coinciden seria enseñar a no
    #    buscarla.
    filas = [_fila(PAIS_OFICIAL, ZONA_OFICIAL, "hora oficial de la polla")]
    filas.append(_fila(jornada.hipodromo_nombre, jornada.zona_horaria, "hora de la pista"))
    puestas = {ZONA_OFICIAL, jornada.zona_horaria}

    cabeza = len(filas)

    # 2) El resto, al final. Los que dan la misma hora se juntan en una fila.
    for etiqueta, zona in OTROS_RELOJES:
        if zona == jornada.zona_horaria:
            # El reloj de la pista ya tiene su fila, pero quien lee desde
            # Miami busca "Miami", no "Belmont Park". Se le suman las
            # ciudades a esa misma fila en vez de abrir otra identica.
            filas[1]["etiqueta"] += " · " + etiqueta
            continue
        if zona in puestas:
            continue
        puestas.add(zona)
        fila = _fila(etiqueta, zona)
        gemela = next(
            (f for f in filas[cabeza:] if f["horas"] == fila["horas"]),
            None,
        )
        if gemela is not None:
            gemela["etiqueta"] += " · " + etiqueta
        else:
            filas.append(fila)

    return {
        "titulos": [c["titulo"] for c in carreras],
        "filas": filas,
        "desde_donde": cabeza,
        "gracia_min": jornada.gracia_min,
        # Para la pantalla, que no lleva tabla: la hora del cierre en la hora
        # del que esta mirando, y como se llama esa hora.
        "cierre_tuyo": _hora(limite_utc(jornada), zona_vista) if limite_utc(jornada) else "",
        "zona_tuya": zona_vista.split("/")[-1].replace("_", " "),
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
            # Con dos cifras, igual que la linea de arriba de la pizarra y
            # que los retirados: si arriba dice "04=05" y abajo "#4 y #5",
            # parecen dos cosas distintas.
            "caballos": [
                {"numero": _dos(n), "nombre": nombres.get(n, "")}
                for n in sorted(por_puesto[puesto])
            ],
        }
        for puesto in sorted(por_puesto)
        if puesto <= 3
    ]
