# -*- coding: utf-8 -*-
"""LAS JORNADAS: crearlas, abrirlas, cerrarlas, cargar resultados y calcular.

La jornada se crea COPIANDO el programa (ver `programa.py`, regla 3). Desde ese
momento El Burro no depende de StableTrackPro para nada, salvo dos cosas que si
se vuelven a preguntar porque cambian en vivo:

    los RETIRADOS   (un caballo se puede retirar 10 minutos antes de largar)
    los RESULTADOS  (que es lo que se esta esperando todo el dia)
"""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import avisos, calendario, pistas, programa
from app.acceso import admin_actual, usuario_actual
from app.config import CARRERAS_POR_JORNADA, GRACIA_MIN
from app.db import dame_db
from app.esquemas import CargarResultado, NuevaJornada
from app.horas import a_utc, ahora_utc, zona_de_pista
from app.modelos import (
    CARRERA_CANCELADA,
    CARRERA_CORRIDA,
    JORNADA_ABIERTA,
    JORNADA_BORRADOR,
    JORNADA_CALCULADA,
    JORNADA_CANCELADA,
    JORNADA_CERRADA,
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Caballo,
    Carrera,
    Ganador,
    Jornada,
    Resultado,
    Usuario,
)
from app.puntos import hay_empate, recalcular_polla, reparto_del_pozo
from app.vista import armar

ruta = APIRouter(prefix="/api", tags=["jornadas"])

DIAS_PERMITIDOS = {4: "viernes", 5: "sabado", 6: "domingo"}


def _dame_jornada(db: Session, id_jornada: int) -> Jornada:
    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")
    return jornada


@ruta.get("/hipodromos")
def hipodromos(fecha: str, _: Usuario = Depends(admin_actual)):
    """Las pistas que corren ese dia, vengan de donde vengan.

    DOS FUENTES, Y SE USAN EN ESTE ORDEN:

      1. StableTrackPro, que trae el programa COMPLETO —con caballos— pero
         solo del dia en curso.
      2. El calendario de Stake, que llega con dias de antelacion pero solo
         dice que pistas corren y cuantas carreras: los caballos no.

    Para el dia de hoy manda la primera. Para manana y pasado, que es cuando
    hay que armar la polla para que de tiempo a cobrar, manda la segunda, y la
    jornada nace sin caballos hasta que StableTrackPro los traiga.
    """
    if programa.disponible():
        # Sólo Estados Unidos y Canadá, también aquí: el programa del día trae
        # pistas de medio mundo y la polla no es de medio mundo.
        de_stabletrack = [
            h
            for h in programa.hipodromos_con_programa(fecha)
            if pistas.es_de_alla(h["codigo"], h.get("pais", ""))
        ]
        if de_stabletrack:
            return {
                "fuente": "stabletrack",
                "aviso": "",
                "con_caballos": True,
                "hipodromos": de_stabletrack,
            }

    de_stake = calendario.pistas_de(fecha)
    if de_stake:
        return {
            "fuente": "stake",
            "con_caballos": False,
            "aviso": (
                "Esto viene del calendario adelantado: las pistas y cuántas "
                "carreras corren, pero todavía SIN caballos. La jornada se crea "
                "y queda en borrador; los caballos se traen cuando esté el "
                "programa completo de ese día."
            ),
            "hipodromos": [
                {
                    # El codigo del sistema (BEL), no el del calendario: es el
                    # que hace falta despues para casar con el programa cuando
                    # se traigan los caballos.
                    "codigo": p["codigo_pista"],
                    "nombre": p["nombre"],
                    "pais": "USA",
                    "carreras": p["cuantas"],
                }
                for p in de_stake
            ],
        }

    mirado = calendario.mirado(fecha)
    return {
        "fuente": "nada",
        "con_caballos": False,
        "aviso": (
            "Para ese día no hay programa ni calendario guardado."
            + ("" if mirado else " Corre `py herramientas/traer_calendario.py`.")
        ),
        "hipodromos": [],
    }


@ruta.post("/jornadas", status_code=status.HTTP_201_CREATED)
def crear_jornada(
    datos: NuevaJornada,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Crea la jornada con las ULTIMAS 6 carreras de esa pista ese dia.

    El dia se avisa pero no se prohibe: la polla es de viernes, sabado y domingo,
    pero si un feriado corre un jueves no voy a dejar a Danny trancado por una
    regla de calendario. Queda dicho en la nota.
    """
    dia = datetime.strptime(datos.fecha, "%Y-%m-%d").weekday()
    aviso = "" if dia in DIAS_PERMITIDOS else f"Ojo: {datos.fecha} no es viernes, sabado ni domingo."

    codigo = datos.hipodromo_codigo.strip().upper()

    if datos.carreras_manuales:
        if len(datos.carreras_manuales) != CARRERAS_POR_JORNADA:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"Tienen que ser {CARRERAS_POR_JORNADA} carreras, me mandaste {len(datos.carreras_manuales)}",
            )
        nombre_pista, pais = codigo, "USA"
        crudas = None
    else:
        pistas = (
            {h["codigo"]: h for h in programa.hipodromos_con_programa(datos.fecha)}
            if programa.disponible()
            else {}
        )
        if codigo in pistas:
            nombre_pista = pistas[codigo]["nombre"]
            pais = pistas[codigo]["pais"]
            crudas = programa.ultimas_seis(datos.fecha, codigo)
            if len(crudas) < CARRERAS_POR_JORNADA:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Solo encontre {len(crudas)} carreras en {codigo} el {datos.fecha}",
                )
        else:
            # NO ESTA EN STABLETRACKPRO: se arma con el calendario de Stake.
            #
            # Es el caso normal cuando se prepara la polla con un dia o dos de
            # antelacion, que es lo que hace falta para que de tiempo a avisar,
            # cobrar y confirmar. De Stake salen las pistas y cuantas carreras
            # corre cada una; los caballos NO, y por eso la jornada nace sin
            # ellos y no se puede abrir hasta traerlos.
            de_stake = {p["codigo_pista"]: p for p in calendario.pistas_de(datos.fecha)}
            if codigo not in de_stake:
                raise HTTPException(
                    status.HTTP_404_NOT_FOUND,
                    f"{codigo} no corre {CARRERAS_POR_JORNADA} carreras el "
                    f"{datos.fecha}. Si el día está lejos, pon al día el "
                    f"calendario: py herramientas/traer_calendario.py",
                )
            pista_stake = de_stake[codigo]
            nombre_pista = pista_stake["nombre"]
            pais = "USA"
            ultimas = sorted(pista_stake["carreras"])[-CARRERAS_POR_JORNADA:]
            crudas = [
                {
                    "id_origen": None,
                    "numero": numero,
                    "orden": orden,
                    "hora_utc": None,
                    "hora_pista_texto": "",
                    "distancia": "",
                    "superficie": "",
                    "estado_origen": "abierta",
                    "caballos": [],
                }
                for orden, numero in enumerate(ultimas, start=1)
            ]

    zona, origen = zona_de_pista(codigo, pais)

    jornada = Jornada(
        fecha=datos.fecha,
        hipodromo_codigo=codigo,
        hipodromo_nombre=nombre_pista,
        pais=pais,
        zona_horaria=zona,
        zona_origen=origen,
        pozo=datos.pozo,
        cuota=datos.cuota,
        moneda=datos.moneda,
        nota=(datos.nota + (" " + aviso if aviso else "")).strip(),
        gracia_min=GRACIA_MIN,
        estado=JORNADA_BORRADOR,
    )
    db.add(jornada)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Ya hay una jornada de {codigo} el {datos.fecha}"
        )

    if crudas is not None:
        for c in crudas:
            carrera = Carrera(
                id_jornada=jornada.id,
                numero=c["numero"],
                orden=c["orden"],
                hora_utc=c["hora_utc"],
                distancia=c["distancia"],
                superficie=c["superficie"],
                id_origen=c["id_origen"],
                estado=CARRERA_CANCELADA
                if c["estado_origen"].lower() in {"suspendida", "cancelada"}
                else "programada",
            )
            db.add(carrera)
            db.flush()
            for h in c["caballos"]:
                db.add(
                    Caballo(
                        id_carrera=carrera.id,
                        numero=h["numero"],
                        nombre=h["nombre"],
                        jinete=h["jinete"],
                        entrenador=h["entrenador"],
                        retirado=h["retirado"],
                    )
                )
    else:
        for orden, c in enumerate(sorted(datos.carreras_manuales, key=lambda x: x.numero), start=1):
            try:
                pared = datetime.strptime(c.hora_pista.strip()[:16], "%Y-%m-%d %H:%M")
            except ValueError:
                db.rollback()
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    f"Carrera {c.numero}: la hora tiene que ser 'YYYY-MM-DD HH:MM' "
                    f"en hora del hipodromo, me mandaste '{c.hora_pista}'",
                )
            carrera = Carrera(
                id_jornada=jornada.id,
                numero=c.numero,
                orden=orden,
                hora_utc=a_utc(pared, zona).replace(tzinfo=None),
                distancia=c.distancia,
                superficie=c.superficie,
            )
            db.add(carrera)
            db.flush()
            for h in c.caballos:
                db.add(
                    Caballo(
                        id_carrera=carrera.id,
                        numero=h.numero.strip(),
                        nombre=h.nombre,
                        jinete=h.jinete,
                    )
                )

    db.flush()
    _fijar_cierre(db, jornada)
    db.commit()
    db.refresh(jornada)
    return {"id": jornada.id, "aviso": aviso, "vista": armar(jornada, admin.zona_horaria)}


def _fijar_cierre(db: Session, jornada: Jornada) -> None:
    """El cierre es la salida de la 1a de las 6. Ni antes ni despues."""
    db.refresh(jornada)
    primera = next((c for c in jornada.carreras if c.orden == 1), None)
    jornada.cierre_utc = primera.hora_utc if primera else None


@ruta.post("/jornadas/{id_jornada}/abrir")
def abrir(
    id_jornada: int,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Abrir es dejar jugar. Sin hora de la primera carrera no se abre.

    Si se abriera sin saber cuando larga la primera, no habria con que cerrar y
    alguien podria jugar con la carrera ya corrida.
    """
    jornada = _dame_jornada(db, id_jornada)
    _fijar_cierre(db, jornada)
    if jornada.cierre_utc is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "La 1ª de las 6 todavía no tiene hora de salida, así que no hay "
            "con qué cerrar la polla. Si armaste la jornada desde el calendario "
            "adelantado, pulsa «Traer caballos y horas» cuando esté el programa "
            "completo de ese día.",
        )
    if len(jornada.carreras) != CARRERAS_POR_JORNADA:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"La jornada tiene {len(jornada.carreras)} carreras y deben ser {CARRERAS_POR_JORNADA}",
        )
    jornada.estado = JORNADA_ABIERTA
    db.commit()
    # Al grupo: que se juega, por cuanto y hasta que hora. Es el unico aviso
    # que de verdad hace falta que salga temprano.
    luego.add_task(avisos.jornada_abierta, jornada.id)
    return {"estado": jornada.estado, "vista": armar(jornada, admin.zona_horaria)}


@ruta.post("/jornadas/{id_jornada}/cerrar")
def cerrar(
    id_jornada: int,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    jornada = _dame_jornada(db, id_jornada)
    jornada.estado = JORNADA_CERRADA
    jornada.cerrada_utc = ahora_utc()
    db.commit()
    # Al grupo, la hoja sellada; al admin, a quien le falta pagar y su
    # telefono, que es justo lo que necesita en estos 10 minutos.
    luego.add_task(avisos.jornada_cerrada, jornada.id)
    luego.add_task(avisos.resumen_de_cobro, jornada.id)
    return {
        "estado": jornada.estado,
        # Los 10 minutos que tiene el admin para confirmar pagos sin clave
        # arrancan AQUI, no en la hora de la carrera.
        "pagos_sin_clave_hasta": jornada.cerrada_utc,
        "vista": armar(jornada, admin.zona_horaria),
    }


@ruta.post("/jornadas/{id_jornada}/cancelar")
def cancelar_jornada(
    id_jornada: int,
    luego: BackgroundTasks,
    motivo: str = "",
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Hipodromo cancelado y el admin decide cancelar en vez de cambiar.

    No borra nada: la jornada queda cancelada, con sus pollas, para que el
    reembolso tenga contra que compararse.
    """
    jornada = _dame_jornada(db, id_jornada)
    jornada.estado = JORNADA_CANCELADA
    jornada.nota = (jornada.nota + f" | Cancelada: {motivo}").strip(" |")
    db.commit()
    luego.add_task(avisos.jornada_cancelada, jornada.id, motivo)
    return {"estado": jornada.estado, "vista": armar(jornada, admin.zona_horaria)}


@ruta.post("/carreras/{id_carrera}/cancelar")
def cancelar_carrera(
    id_carrera: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Carrera cancelada: 0 puntos para TODOS. No se reparte ni se promedia."""
    carrera = db.get(Carrera, id_carrera)
    if carrera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa carrera no existe")
    carrera.estado = CARRERA_CANCELADA
    db.flush()
    for polla in carrera.jornada.pollas:
        recalcular_polla(polla)
    db.commit()
    return {"estado": carrera.estado, "vista": armar(carrera.jornada, admin.zona_horaria)}


@ruta.post("/carreras/{id_carrera}/resultado")
def cargar_resultado(
    id_carrera: int,
    datos: CargarResultado,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Carga la llegada a mano. Los empates se cargan como dos puestos iguales.

    Para cargar un empate en la meta: {"1": 1, "5": 1, "2": 3}. Si se manda
    {"1": 1, "5": 2} no hay empate, hay un primero y un segundo.
    """
    carrera = db.get(Carrera, id_carrera)
    if carrera is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa carrera no existe")

    if datos.cancelada:
        carrera.estado = CARRERA_CANCELADA
        puestos: dict[str, int] = {}
    else:
        conocidos = {c.numero.strip().upper() for c in carrera.caballos}
        puestos = {}
        for num, puesto in datos.puestos.items():
            limpio = str(num).strip().upper()
            if limpio not in conocidos:
                raise HTTPException(
                    status.HTTP_400_BAD_REQUEST,
                    f"El caballo {limpio} no corre en {carrera.etiqueta}",
                )
            if puesto < 1:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Los puestos empiezan en 1")
            puestos[limpio] = int(puesto)
        carrera.estado = CARRERA_CORRIDA

    if carrera.resultado is None:
        carrera.resultado = Resultado(id_carrera=carrera.id)
    carrera.resultado.puestos_json = json.dumps(puestos)
    carrera.resultado.hubo_empate = hay_empate(puestos)
    carrera.resultado.fuente = datos.fuente
    carrera.resultado.cargado_utc = ahora_utc()

    db.flush()
    for polla in carrera.jornada.pollas:
        recalcular_polla(polla)
    db.commit()
    # Termino una de las 6: al grupo, la tabla al dia con su PDF.
    luego.add_task(avisos.tras_carrera, carrera.jornada.id, carrera.orden)
    return {
        "etiqueta": carrera.etiqueta,
        "hubo_empate": carrera.resultado.hubo_empate,
        "vista": armar(carrera.jornada, admin.zona_horaria),
    }


@ruta.post("/jornadas/{id_jornada}/traer-caballos")
def traer_caballos(
    id_jornada: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Completa una jornada armada desde Stake con lo que falta.

    Stake dice QUE se corre; StableTrackPro, QUIENES corren y A QUE HORA. Esto
    es el momento en que se juntan las dos: cuando el programa del dia ya
    aparecio, esta ruta le pone a cada carrera su hora y sus caballos.

    No pisa lo que ya este: si una carrera ya tiene caballos, se deja. Asi se
    puede llamar las veces que haga falta sin miedo —que es justo lo que uno
    hace cuando esta esperando a que el programa salga—.
    """
    jornada = _dame_jornada(db, id_jornada)
    if not programa.disponible():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No hay conexión con el programa de carreras"
        )

    crudas = {
        c["numero"]: c
        for c in programa.ultimas_seis(jornada.fecha, jornada.hipodromo_codigo)
    }
    if not crudas:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"Todavía no está el programa completo de "
            f"{jornada.hipodromo_nombre} del {jornada.fecha}.",
        )

    completadas, ya_estaban, sin_programa = [], [], []
    for carrera in jornada.carreras:
        if carrera.caballos:
            ya_estaban.append(carrera.etiqueta)
            continue
        cruda = crudas.get(carrera.numero)
        if cruda is None:
            sin_programa.append(carrera.etiqueta)
            continue

        carrera.hora_utc = cruda["hora_utc"]
        carrera.distancia = cruda["distancia"]
        carrera.superficie = cruda["superficie"]
        carrera.id_origen = cruda["id_origen"]
        for h in cruda["caballos"]:
            db.add(
                Caballo(
                    id_carrera=carrera.id,
                    numero=h["numero"],
                    nombre=h["nombre"],
                    jinete=h["jinete"],
                    entrenador=h["entrenador"],
                    retirado=h["retirado"],
                )
            )
        completadas.append(carrera.etiqueta)

    db.flush()
    _fijar_cierre(db, jornada)
    db.commit()
    db.refresh(jornada)
    return {
        "completadas": completadas,
        "ya_estaban": ya_estaban,
        "sin_programa": sin_programa,
        "lista_para_abrir": bool(jornada.cierre_utc)
        and all(c.caballos for c in jornada.carreras),
        "vista": armar(jornada, admin.zona_horaria),
    }


@ruta.post("/jornadas/{id_jornada}/traer-resultados")
def traer_resultados(
    id_jornada: int,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Le pregunta a StableTrackPro por las 6 llegadas y los retirados.

    Es lo mismo que cargarlas a mano, pero sin tipear. Lo que no esta todavia
    se queda como esta: no se inventa una llegada vacia.
    """
    jornada = _dame_jornada(db, id_jornada)
    if not programa.disponible():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "No hay conexión con el programa de carreras"
        )

    ids = [c.id_origen for c in jornada.carreras if c.id_origen]
    retirados = programa.retirados_en_vivo(ids)

    traidas, faltan, nuevas = [], [], []
    for carrera in jornada.carreras:
        if carrera.id_origen is None:
            faltan.append(carrera.etiqueta)
            continue

        fuera = retirados.get(carrera.id_origen, set())
        for caballo in carrera.caballos:
            if caballo.numero.strip().upper() in fuera and not caballo.retirado:
                caballo.retirado = True
                caballo.retirado_utc = ahora_utc()

        res = programa.resultado_de(carrera.id_origen)
        if res is None:
            faltan.append(carrera.etiqueta)
            continue
        if res["cancelada"]:
            carrera.estado = CARRERA_CANCELADA
        else:
            carrera.estado = CARRERA_CORRIDA
        if carrera.resultado is None:
            carrera.resultado = Resultado(id_carrera=carrera.id)
        carrera.resultado.puestos_json = json.dumps(res["puestos"])
        carrera.resultado.hubo_empate = res["hubo_empate"]
        carrera.resultado.fuente = "stabletrack"
        carrera.resultado.cargado_utc = ahora_utc()
        traidas.append(carrera.etiqueta)
        nuevas.append(carrera.orden)

    db.flush()
    for polla in jornada.pollas:
        recalcular_polla(polla)
    db.commit()
    # Un solo aviso por tanda, por la ultima que entro: si acaban de llegar
    # tres resultados de golpe, el grupo no necesita tres mensajes seguidos
    # con la misma tabla.
    if nuevas:
        luego.add_task(avisos.tras_carrera, jornada.id, max(nuevas))
    return {
        "traidas": traidas,
        "faltan": faltan,
        "vista": armar(jornada, admin.zona_horaria),
    }


@ruta.post("/jornadas/{id_jornada}/calcular")
def calcular(
    id_jornada: int,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Cierra la cuenta: puntos finales, ganadores, pozo repartido, victorias.

    Se exige que las 6 esten resueltas (corrida o cancelada). Calcular con una
    carrera a medias es declarar un ganador que puede cambiar: eso se arregla
    despues a los gritos, no con codigo.
    """
    jornada = _dame_jornada(db, id_jornada)

    pendientes = [
        c.etiqueta
        for c in jornada.carreras
        if c.estado != CARRERA_CANCELADA and c.resultado is None
    ]
    if pendientes:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Faltan resultados: " + ", ".join(pendientes),
        )

    for polla in jornada.pollas:
        recalcular_polla(polla)
    db.flush()

    # EL POZO SOLO LO COBRA QUIEN PAGO. Va de la mano con la hoja publica: si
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
    db.commit()
    # Los resultados al grupo, con el PDF final.
    luego.add_task(avisos.resultados, jornada.id)
    return {
        "ganadores": ganadores,
        # Que no sea una sorpresa: si alguien quedo fuera por no tener el pago
        # confirmado, se dice aqui, con nombre, mientras todavia se puede
        # confirmar y volver a calcular.
        "dejadas_fuera_por_pago": sin_pagar,
        "vista": armar(jornada, admin.zona_horaria),
    }


@ruta.get("/jornadas")
def listar(db: Session = Depends(dame_db), usuario: Usuario = Depends(usuario_actual)):
    """El historial. Las abiertas primero, y de ahi para atras por fecha."""
    jornadas = db.query(Jornada).order_by(Jornada.fecha.desc(), Jornada.id.desc()).all()
    return [
        {
            "id": j.id,
            "fecha": j.fecha,
            "hipodromo": j.hipodromo_nombre,
            "codigo": j.hipodromo_codigo,
            "estado": j.estado,
            "pozo": float(j.pozo or 0),
            "cuota": float(j.cuota or 0),
            "moneda": j.moneda,
            "pollas": sum(1 for p in j.pollas if p.estado == POLLA_ACTIVA),
            "mis_pollas": sum(
                1 for p in j.pollas if p.id_usuario == usuario.id and p.estado == POLLA_ACTIVA
            ),
        }
        for j in jornadas
    ]


@ruta.get("/jornadas/{id_jornada}")
def ver(
    id_jornada: int,
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """La pantalla completa, en la hora del jugador que la pide."""
    jornada = _dame_jornada(db, id_jornada)
    return armar(jornada, usuario.zona_horaria)
