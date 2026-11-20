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
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import avisos, calendario, dinero, pistas, programa
from app.acceso import admin_actual, exigir_clave, usuario_actual
from app.config import CARRERAS_POR_JORNADA, CIERRE_ANTES_MIN, CUOTA_POLLA, GRACIA_MIN
from app.cuenta_final import cerrar_la_cuenta
from app.db import dame_db
from app.esquemas import CargarResultado, EditarJornada, NuevaJornada
from app.horas import a_utc, ahora_utc, zona_de_pista
from app.modelos import (
    CARRERA_CANCELADA,
    CARRERA_CORRIDA,
    JORNADA_ABIERTA,
    JORNADA_BORRADOR,
    JORNADA_CANCELADA,
    JORNADA_CERRADA,
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Caballo,
    Carrera,
    Jornada,
    Resultado,
    Usuario,
)
from app.traspaso import pasar_los_retirados
from app.puntos import hay_empate, recalcular_polla
from app.jugadas import GRACIA_REABIERTA, minutos_antes, reabierta
from app.vista import armar

ruta = APIRouter(prefix="/api", tags=["jornadas"])

DIAS_PERMITIDOS = {4: "viernes", 5: "sabado", 6: "domingo"}


def _dame_jornada(db: Session, id_jornada: int) -> Jornada:
    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")
    return jornada


def _separar_por_la_hora(fecha: str, pistas: list[dict]) -> tuple[list[dict], list[str]]:
    """Aparta las pistas cuya 1a de las 6 ya largo. No se puede armar esa polla.

    Una polla cierra cuando sale la primera de sus 6 carreras. Si esa hora ya
    paso, armarla es armar una polla nacida cerrada: nadie podria jugar. Antes
    salian igual en la lista y uno se daba cuenta al final, despues de ponerle
    el monto.

    Solo mira las que ya corrieron; las que faltan se quedan aunque el dia
    este empezado, que es el caso normal de una jornada de tarde.
    """
    ahora = ahora_utc()
    a_tiempo, tarde = [], []
    for p in pistas:
        carreras = sorted(p.get("carreras", []), key=lambda c: c["numero"])
        ultimas = carreras[-CARRERAS_POR_JORNADA:]
        primera = ultimas[0].get("hora_utc") if ultimas else ""
        if not primera:
            # Sin hora no se puede decir que ya paso: se deja, y al crearla
            # ya avisara si algo no cuadra.
            a_tiempo.append(p)
            continue
        try:
            cuando = datetime.fromisoformat(primera)
        except Exception:
            a_tiempo.append(p)
            continue
        if cuando <= ahora:
            tarde.append(p.get("nombre", p.get("codigo", "?")))
        else:
            a_tiempo.append(p)
    return a_tiempo, tarde


@ruta.get("/hipodromos")
def hipodromos(fecha: str, _: Usuario = Depends(admin_actual)):
    """Las pistas que corren ese dia, con sus carreras y sus caballos.

    El scraping trae las tres cosas juntas —pistas, horas y caballos— y con
    dias de antelacion, que es lo que hace falta: con el programa del mismo
    dia no da tiempo a armar la polla, avisar, cobrar y confirmar.

    Si de ese dia todavia no se ha leido nada, se mira el programa del dia en
    curso, que es la otra puerta de entrada y solo sirve para hoy.
    """
    del_scraping = calendario.pistas_de(fecha)
    if del_scraping:
        a_tiempo, tarde = _separar_por_la_hora(fecha, del_scraping)
        return {
            "fuente": "scraping",
            # Si se cayeron pistas por la hora se dice, en vez de dejar que
            # alguien se pregunte por que no esta la que buscaba.
            "aviso": (
                f"{len(tarde)} pista(s) ya no se pueden armar hoy: "
                + ", ".join(tarde)
                + ". La polla cierra cuando larga la 1ª de las 6."
                if tarde
                else ""
            ),
            "con_caballos": True,
            "hipodromos": [
                {
                    "codigo": p["codigo"],
                    "nombre": p["nombre"],
                    "pais": "USA",
                    "carreras": p["cuantas"],
                }
                for p in a_tiempo
            ],
        }

    if programa.disponible():
        # Solo Estados Unidos y Canada, tambien aqui: el programa del dia trae
        # pistas de medio mundo y la polla no es de medio mundo.
        del_dia = [
            h
            for h in programa.hipodromos_con_programa(fecha)
            if pistas.es_de_alla(h["codigo"], h.get("pais", ""))
        ]
        if del_dia:
            return {
                "fuente": "programa-del-dia",
                "aviso": "",
                "con_caballos": True,
                "hipodromos": del_dia,
            }

    return {
        "fuente": "nada",
        "con_caballos": False,
        "aviso": (
            "De ese dia todavia no hay nada leido. El servidor lo mira varias "
            "veces al dia; si el dia esta lejos, puede que el hipodromo no "
            "haya publicado sus entradas."
        ),
        "hipodromos": [],
    }


def _leer_carreras(fecha: str, codigo: str, manuales) -> tuple[str, str, list | None]:
    """El nombre de la pista, su pais y las ULTIMAS 6 carreras de ese dia.

    Lo usan crear y editar una jornada. `crudas` es None cuando las carreras
    vienen a mano (las herramientas de prueba).
    """
    if manuales:
        if len(manuales) != CARRERAS_POR_JORNADA:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"Tienen que ser {CARRERAS_POR_JORNADA} carreras, me mandaste {len(manuales)}",
            )
        nombre_pista, pais = codigo, "USA"
        crudas = None
    else:
        # UNA SOLA PUERTA, Y EN ESTE ORDEN. Las dos entregan lo mismo —las 6
        # carreras con su hora en UTC y sus caballos—, asi que a partir de
        # aqui da igual de donde vino: la jornada nace lista para abrir y no
        # hay ningun paso manual despues.
        ficha = calendario.pista(fecha, codigo)
        if ficha is not None:
            nombre_pista = ficha["nombre"]
            pais = "USA"
            crudas = calendario.ultimas_seis(fecha, codigo)
        elif programa.disponible() and codigo in {
            h["codigo"] for h in programa.hipodromos_con_programa(fecha)
        }:
            del_dia = {
                h["codigo"]: h for h in programa.hipodromos_con_programa(fecha)
            }[codigo]
            nombre_pista = del_dia["nombre"]
            pais = del_dia["pais"]
            crudas = programa.ultimas_seis(fecha, codigo)
        else:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"De {codigo} el {fecha} no tengo nada leido. Escoge una "
                f"pista de la lista: ahi solo salen las que ya estan completas.",
            )

        if len(crudas) < CARRERAS_POR_JORNADA:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Solo tengo {len(crudas)} carreras de {codigo} el {fecha}, "
                f"y la polla son {CARRERAS_POR_JORNADA}",
            )

    return nombre_pista, pais, crudas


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

    # NO SE SUBE A MEDIO LLENAR. Lo unico que el admin escribe es el pozo
    # (la cuota es fija); sin el, la polla saldria anunciando un premio de 0.
    if not datos.pozo or datos.pozo <= 0:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Falta el monto del pozo. Llénalo antes de crear la jornada.",
        )

    nombre_pista, pais, crudas = _leer_carreras(datos.fecha, codigo, datos.carreras_manuales)

    zona, origen = zona_de_pista(codigo, pais)

    jornada = Jornada(
        fecha=datos.fecha,
        hipodromo_codigo=codigo,
        hipodromo_nombre=nombre_pista,
        pais=pais,
        zona_horaria=zona,
        zona_origen=origen,
        pozo=datos.pozo,
        cuota=CUOTA_POLLA,
        moneda=dinero.moneda_valida(datos.moneda),
        nota=(datos.nota + (" " + aviso if aviso else "")).strip(),
        gracia_min=GRACIA_MIN,
        cierre_antes_min=(
            CIERRE_ANTES_MIN if datos.cierre_antes_min is None else datos.cierre_antes_min
        ),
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

    _poner_carreras(db, jornada, crudas, datos.carreras_manuales, zona)

    db.flush()
    _fijar_cierre(db, jornada)
    db.commit()
    db.refresh(jornada)
    return {"id": jornada.id, "aviso": aviso, "vista": armar(jornada, admin.zona_horaria)}


def _poner_carreras(db: Session, jornada: Jornada, crudas, manuales, zona: str) -> None:
    """Crea las 6 carreras de la jornada, con sus caballos."""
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
        for orden, c in enumerate(sorted(manuales, key=lambda x: x.numero), start=1):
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



def _fijar_cierre(db: Session, jornada: Jornada) -> None:
    """LOS MINUTOS QUE SE ELIGIERON AL CREARLA antes de que largue la 1a.

    Antes se cerraba justo al largar. Dejarlo ahi tenia dos problemas: se
    podia jugar con los caballos ya en el aparato -cuando media carrera se
    ve venir- y al administrador no le quedaba ni un minuto de margen para
    cobrar antes de que empezara todo.
    """
    db.refresh(jornada)
    primera = next((c for c in jornada.carreras if c.orden == 1), None)
    jornada.cierre_utc = (
        primera.hora_utc - timedelta(minutes=minutos_antes(jornada))
        if primera and primera.hora_utc
        else None
    )


@ruta.put("/jornadas/{id_jornada}")
def editar_jornada(
    id_jornada: int,
    datos: EditarJornada,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Corrige una jornada que todavia no termino. Pide la clave.

    El monto y la moneda se cambian siempre. La fecha y la pista, solo si
    nadie ha sellado todavia: las pollas ya jugadas son de esas carreras, y
    cambiarlas por las de otro dia dejaria a la gente con caballos que no
    corren.
    """
    exigir_clave(admin, datos.clave)
    jornada = _dame_jornada(db, id_jornada)
    if jornada.estado in ("calculada", "cancelada"):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Esta jornada ya terminó: ya no se edita."
        )
    if not datos.pozo or datos.pozo <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Falta el monto del pozo.")

    codigo = datos.hipodromo_codigo.strip().upper()
    if (datos.fecha, codigo) != (jornada.fecha, jornada.hipodromo_codigo):
        if any(p.estado == POLLA_ACTIVA for p in jornada.pollas):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Ya hay pollas selladas en esta jornada: la fecha y la pista no se "
                "pueden cambiar.",
            )
        otra = (
            db.query(Jornada)
            .filter(
                Jornada.fecha == datos.fecha,
                Jornada.hipodromo_codigo == codigo,
                Jornada.id != jornada.id,
            )
            .first()
        )
        if otra is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Ya hay una jornada de {codigo} el {datos.fecha}"
            )
        nombre_pista, pais, crudas = _leer_carreras(datos.fecha, codigo, datos.carreras_manuales)
        for carrera in list(jornada.carreras):
            db.delete(carrera)
        db.flush()
        zona, origen = zona_de_pista(codigo, pais)
        jornada.fecha = datos.fecha
        jornada.hipodromo_codigo = codigo
        jornada.hipodromo_nombre = nombre_pista
        jornada.pais = pais
        jornada.zona_horaria = zona
        jornada.zona_origen = origen
        _poner_carreras(db, jornada, crudas, datos.carreras_manuales, zona)
        db.flush()
        db.refresh(jornada)
        _fijar_cierre(db, jornada)

    jornada.pozo = datos.pozo
    jornada.moneda = dinero.moneda_valida(datos.moneda)
    db.commit()
    db.refresh(jornada)
    return {"id": jornada.id, "vista": armar(jornada, admin.zona_horaria)}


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
            "La 1ª de las 6 no tiene hora de salida, así que no hay con qué "
            "cerrar la polla. Pulsa «Revisar retirados» para volver a leer el "
            "programa de ese día.",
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


@ruta.post("/jornadas/{id_jornada}/reabrir")
def reabrir(
    id_jornada: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Vuelve a dejar jugar una jornada cerrada, aunque ya hayan arrancado las
    carreras. Se cierra sola cuando entra la llegada de la siguiente carrera,
    o antes si un admin pulsa «Cerrar»."""
    jornada = _dame_jornada(db, id_jornada)
    if jornada.estado != JORNADA_CERRADA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Solo se reabre una jornada cerrada")
    # Desde aqui cuenta «la siguiente llegada», la que la vuelve a cerrar.
    jornada.cierre_utc = ahora_utc()
    jornada.estado = JORNADA_ABIERTA
    jornada.cerrada_utc = None
    jornada.gracia_min = GRACIA_REABIERTA
    db.commit()
    return {"estado": jornada.estado, "vista": armar(jornada, admin.zona_horaria)}


@ruta.post("/jornadas/{id_jornada}/cerrar")
def cerrar(
    id_jornada: int,
    luego: BackgroundTasks,
    clave: str = "",
    cuerpo: dict | None = Body(default=None),
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Sella la jornada. PIDE LA CLAVE, siempre.

    Cerrar no se deshace: a partir de aqui nadie mas puede jugar, y la hoja
    que sale es la que vale. Un clic de mas en el telefono no puede acabar
    con la polla cerrada media hora antes de tiempo.
    """
    jornada = _dame_jornada(db, id_jornada)
    exigir_clave(admin, (cuerpo or {}).get("clave") or clave)
    jornada.estado = JORNADA_CERRADA
    jornada.cerrada_utc = ahora_utc()
    if reabierta(jornada):
        jornada.gracia_min = 0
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


@ruta.delete("/jornadas/{id_jornada}")
def borrar_jornada(
    id_jornada: int,
    clave: str = "",
    cuerpo: dict | None = Body(default=None),
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """BORRA la jornada entera: sus carreras, sus caballos y sus pollas.

    Cancelar y borrar no son lo mismo, y conviene saber cual se quiere:

      CANCELAR  la jornada se queda, marcada como cancelada, con sus pollas.
                Es lo que se usa cuando el hipodromo suspende y hay que
                devolver la plata: el reembolso necesita contra que
                compararse.
      BORRAR    no queda nada. Es para la jornada que se creo por error -la
                pista equivocada, el dia equivocado- antes de que nadie
                juegue de verdad.

    Pide la clave SIEMPRE, y avisa si habia pollas de por medio. No se niega
    a borrar una jornada con pollas, porque la que se crea por error a veces
    ya tiene una jugada de prueba; pero dice cuantas se llevo por delante,
    que es lo que uno necesita saber justo despues.
    """
    jornada = _dame_jornada(db, id_jornada)
    exigir_clave(admin, (cuerpo or {}).get("clave") or clave)
    # UNA JORNADA QUE YA CERRO NO SE BORRA NUNCA: tiene plata cobrada y
    # resultados. Se va sola de la lista de Jornadas el martes y queda para
    # siempre en el historial. Paso el 1-nov: se borro la del sabado, con sus
    # 15 pollas pagadas, y desaparecio del historial.
    if jornada.estado not in ("borrador", "abierta"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Esta jornada ya cerró: no se puede borrar. Se quita sola de Jornadas "
            "el martes y se queda en el historial.",
        )

    cuantas = sum(1 for p in jornada.pollas if p.estado == POLLA_ACTIVA)
    quienes = sorted({p.usuario.usuario for p in jornada.pollas if p.estado == POLLA_ACTIVA})
    resumen = {
        "fecha": jornada.fecha,
        "hipodromo": jornada.hipodromo_nombre,
        "pollas_borradas": cuantas,
        "jugadores": quienes,
    }
    # Las carreras, los caballos y las pollas se van con ella: la jornada es
    # su dueña en la base (cascade), asi que no quedan huerfanos sueltos.
    db.delete(jornada)
    db.commit()
    return resumen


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


@ruta.post("/jornadas/{id_jornada}/revisar-retirados")
def revisar_retirados(
    id_jornada: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Vuelve a mirar quien se retiro, y rellena lo que faltara.

    La jornada nace completa: caballos y horas entran solos al crearla. Lo que
    SI cambia entre que se arma y que larga es quien corre: un caballo se puede
    retirar diez minutos antes. Esto es para eso.

    Mira en dos sitios, y los dos suman:

      el programa leido de ese dia  -> retirados que se marcaron despues de
                                       armar la jornada, y cualquier hora o
                                       caballo que faltara
      el vigilante en vivo          -> los retiros de ultima hora

    Nunca des-retira a nadie: si un caballo quedo marcado como retirado, se
    queda. Devolverlo a la carrera por un dato que llego a medias seria darle
    puntos a quien no los tiene.
    """
    jornada = _dame_jornada(db, id_jornada)
    nuevos_retiros, completadas = [], []

    # 1) El programa leido: lo que falte, y los retirados ya publicados.
    leidas = {
        c["numero"]: c
        for c in calendario.ultimas_seis(jornada.fecha, jornada.hipodromo_codigo)
    }
    for carrera in jornada.carreras:
        leida = leidas.get(carrera.numero)
        if leida is None:
            continue
        if carrera.hora_utc is None and leida["hora_utc"]:
            carrera.hora_utc = leida["hora_utc"]
        if not carrera.caballos:
            for h in leida["caballos"]:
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
            continue
        fuera = {
            h["numero"].strip().upper() for h in leida["caballos"] if h["retirado"]
        }
        for caballo in carrera.caballos:
            if caballo.numero.strip().upper() in fuera and not caballo.retirado:
                caballo.retirado = True
                caballo.retirado_utc = ahora_utc()
                nuevos_retiros.append(f"{carrera.etiqueta} · {caballo.nombre}")

    # 2) El vigilante en vivo, para los de ultima hora.
    if programa.disponible():
        ids = [c.id_origen for c in jornada.carreras if c.id_origen]
        if ids:
            en_vivo = programa.retirados_en_vivo(ids)
            for carrera in jornada.carreras:
                fuera = en_vivo.get(carrera.id_origen, set())
                for caballo in carrera.caballos:
                    if caballo.numero.strip().upper() in fuera and not caballo.retirado:
                        caballo.retirado = True
                        caballo.retirado_utc = ahora_utc()
                        nuevos_retiros.append(f"{carrera.etiqueta} · {caballo.nombre}")

    # CON TODOS LOS RETIROS YA MARCADOS -los del programa y los de ultima
    # hora- las apuestas que se quedaron sin caballo pasan al siguiente
    # numero. Va al final a proposito: hacerlo entre los dos bloques movia
    # una apuesta y acto seguido le retiraban tambien el caballo nuevo.
    db.flush()
    movidas = pasar_los_retirados(db, jornada)

    db.flush()
    _fijar_cierre(db, jornada)
    db.commit()
    db.refresh(jornada)
    return {
        "nuevos_retiros": nuevos_retiros,
        "apuestas_movidas": movidas,
        "completadas": completadas,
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
        tenia_retiro_nuevo = False
        for caballo in carrera.caballos:
            if caballo.numero.strip().upper() in fuera and not caballo.retirado:
                caballo.retirado = True
                caballo.retirado_utc = ahora_utc()
                tenia_retiro_nuevo = True

        # ANTES de cargar la llegada: si el retiro se entera a la vez que el
        # resultado, la apuesta tiene que estar ya movida para que el caballo
        # nuevo puntue en esta misma carrera.
        if tenia_retiro_nuevo:
            db.flush()
            pasar_los_retirados(db, jornada)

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
    """Cierra la cuenta a mano. La misma cuenta que hace el vigilante solo.

    El boton sigue aqui para quien tenga prisa: el vigilante espera a que se
    cierren los cobros antes de calcular, y hay dias en que ya se sabe que no
    falta ningun pago por confirmar. Lo que hacen los dos es lo mismo, escrito
    en un solo sitio (`app/cuenta_final.py`), para que no puedan diferir.
    """
    jornada = _dame_jornada(db, id_jornada)

    try:
        hecho = cerrar_la_cuenta(db, jornada)
    except ValueError as falta:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Faltan resultados: " + str(falta),
        )

    db.commit()
    # Los resultados al grupo, con el PDF final.
    luego.add_task(avisos.resultados, jornada.id)
    return {
        "ganadores": hecho["ganadores"],
        # Que no sea una sorpresa: si alguien quedo fuera por no tener el pago
        # confirmado, se dice aqui, con nombre, mientras todavia se puede
        # confirmar y volver a calcular.
        "dejadas_fuera_por_pago": hecho["dejadas_fuera_por_pago"],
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
    """La pantalla completa, en la hora del jugador que la pide.

    Al jugador, la hoja PUBLICA: solo quien pago, sin nombres reales ni
    estado del pago. Lo demas es del administrador, igual que en la pagina.
    """
    jornada = _dame_jornada(db, id_jornada)
    # La tabla es de los que juegan esa jornada CON EL PAGO CONFIRMADO, y
    # solo cuando ya cerro la sellada de pollas: aqui igual que en la pagina.
    if not usuario.es_admin and not any(
        p.id_usuario == usuario.id and p.estado == POLLA_ACTIVA and p.pago_estado == PAGO_PAGADO
        for p in jornada.pollas
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Esta jornada es de quienes están jugando en ella"
        )
    if not usuario.es_admin and jornada.estado in (JORNADA_BORRADOR, JORNADA_ABIERTA):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "La tabla se ve cuando cierra la polla"
        )
    return armar(
        jornada,
        usuario.zona_horaria,
        publico=not usuario.es_admin,
    )
