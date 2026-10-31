# -*- coding: utf-8 -*-
"""JUGAR, VER Y CANCELAR UNA POLLA."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import avisos, notificaciones
from app.acceso import exigir_clave, usuario_actual
from app.db import dame_db
from app.esquemas import CancelarPolla, JugarPolla
from app.horas import ahora_utc, texto
from app.jugadas import (
    JugadaRechazada,
    esta_abierta,
    limite_utc,
    revisar_seleccion,
    segundos_para_cerrar,
    siguiente_indice,
)
from app.modelos import (
    PAGO_POR_CONFIRMAR,
    POLLA_ACTIVA,
    POLLA_CANCELADA,
    Jornada,
    MovimientoPago,
    Polla,
    Seleccion,
    SolicitudCancelacion,
    Usuario,
)
from app.puntos import recalcular_polla

ruta = APIRouter(prefix="/api", tags=["pollas"])


@ruta.get("/jornadas/{id_jornada}/tomadas")
def tomadas(
    id_jornada: int,
    db: Session = Depends(dame_db),
    _: Usuario = Depends(usuario_actual),
):
    """Las combinaciones ya jugadas, para que la pantalla avise antes de guardar.

    Esto es ayuda, no control: el que de verdad impide el duplicado es el indice
    unico de la base. Aqui solo se evita que el jugador llene las 6 y se lleve el
    golpe al final.
    """
    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")
    return {
        # Aqui iban las combinaciones ya jugadas, para que la pantalla
        # avisara antes de mandar. Ya se pueden repetir: no hay nada que
        # avisar. Se deja la lista vacia para no romper lo que la lea.
        "firmas": [],
        "abierta": esta_abierta(jornada),
        "segundos_para_cerrar": segundos_para_cerrar(jornada),
    }


@ruta.post("/jornadas/{id_jornada}/pollas", status_code=status.HTTP_201_CREATED)
def jugar(
    id_jornada: int,
    datos: JugarPolla,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Sella una polla. Un jugador puede tener varias; la combinacion, una sola.

    Al guardar queda SELLADA: no hay ruta para modificarla. Si el jugador se
    equivoco, cancela y juega otra. Eso es a proposito.
    """
    # DE QUIEN ES ESTA POLLA
    #
    # El administrador NO juega para si mismo: el que confirma los pagos,
    # carga los resultados y reparte el monto no puede competir por el. Pero SI
    # puede llenarle la polla a otro —al que llamo por telefono, al que no se
    # maneja con la web—, y entonces la polla es de ESE jugador: el cobra, el
    # paga y el aparece en la tabla. Del admin solo queda el rastro de que la
    # cargo el.
    #
    # Un jugador normal no puede llenar por nadie, ni aunque mande el campo.
    dueno = usuario
    if usuario.es_admin:
        if not datos.para:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "El administrador no juega para si mismo. Di para qué jugador "
                "es la polla.",
            )
        dueno = (
            db.query(Usuario)
            .filter(Usuario.usuario == datos.para.strip(), Usuario.activo.is_(True))
            .one_or_none()
        )
        if dueno is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, f"No encuentro al jugador «{datos.para}»"
            )
        if dueno.es_admin:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Esa cuenta es de administrador, y los administradores no juegan.",
            )
    elif datos.para and datos.para.strip() != usuario.usuario:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "No puedes llenarle la polla a otro jugador."
        )

    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")

    if not esta_abierta(jornada):
        tope = limite_utc(jornada)
        cuando = texto(tope, usuario.zona_horaria) if tope else "sin hora"
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"La polla esta cerrada (cerro {cuando}, hora tuya)",
        )

    try:
        resueltas = revisar_seleccion(jornada, datos.elecciones)
    except JugadaRechazada as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, e.motivo)

    polla = Polla(
        id_jornada=jornada.id,
        id_usuario=dueno.id,
        indice=siguiente_indice(jornada, dueno.id),
        estado=POLLA_ACTIVA,
        sellada=True,
        pago_estado=PAGO_POR_CONFIRMAR,
        # Si la lleno el admin por encargo, queda escrito quien fue.
        llenada_por=usuario.id if dueno.id != usuario.id else None,
    )
    db.add(polla)
    # AQUI SE RECHAZABA el duplicado exacto en las 6 carreras. Ya no: dos
    # personas pueden jugar los mismos seis caballos, y si ganan, ganan las
    # dos y el monto se parte, como cualquier empate.
    db.flush()

    for carrera, numero, nombre in resueltas:
        db.add(
            Seleccion(
                id_polla=polla.id,
                id_carrera=carrera.id,
                orden=carrera.orden,
                numero_caballo=numero,
                nombre_caballo=nombre,
            )
        )

    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=PAGO_POR_CONFIRMAR,
            monto=jornada.cuota,
            hecho_por=usuario.id,
            nota="Polla sellada",
        )
    )
    db.commit()
    db.refresh(polla)
    recalcular_polla(polla)
    db.commit()

    # El aviso al admin va DESPUES de responder: el jugador no tiene por que
    # esperar a que Telegram conteste para ver que su polla quedo sellada.
    luego.add_task(avisos.polla_sellada, polla.id)

    return {
        "id": polla.id,
        "etiqueta": polla.etiqueta,
        "de": dueno.usuario,
        "la_lleno_el_admin": polla.llenada_por is not None,
        "pago_estado": polla.pago_estado,
        "selecciones": [
            {
                "carrera": s.carrera.etiqueta,
                "orden": s.orden,
                "numero": s.numero_caballo,
                "nombre": s.nombre_caballo,
            }
            for s in polla.selecciones
        ],
    }


@ruta.put("/pollas/{id_polla}/caballos")
def editar_caballos(
    id_polla: int,
    datos: JugarPolla,
    db: Session = Depends(dame_db),
    quien: Usuario = Depends(usuario_actual),
):
    """Cambiar los caballos de una polla: el jugador la suya, el admin cualquiera.

    Borrar es solo del administrador; editar no, porque equivocarse de
    caballo es cosa de todos y no deberia hacer falta llamar a nadie.

    Solo mientras la jornada este abierta: cerrada, ya se sabe o se va a saber
    como quedo cada carrera, y cambiar caballos entonces seria hacer trampa.
    La polla sigue siendo la misma -su nombre, su pago- y el cambio queda
    anotado: que habia antes y quien lo cambio.
    """
    polla = db.get(Polla, id_polla)
    # La de otro se contesta igual que la que no existe: ni se confirma que esta.
    if polla is None or (not quien.es_admin and polla.id_usuario != quien.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa polla no existe")
    if polla.estado != POLLA_ACTIVA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esa polla esta cancelada")
    jornada = polla.jornada
    if not esta_abierta(jornada):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "La polla ya cerro: los caballos no se pueden cambiar.",
        )
    try:
        resueltas = revisar_seleccion(jornada, datos.elecciones)
    except JugadaRechazada as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, e.motivo)

    antes = " · ".join(s.numero_caballo for s in polla.selecciones)
    polla.selecciones.clear()
    db.flush()
    for carrera, numero, nombre in resueltas:
        polla.selecciones.append(
            Seleccion(
                id_carrera=carrera.id,
                orden=carrera.orden,
                numero_caballo=numero,
                nombre_caballo=nombre,
            )
        )
    db.flush()
    ahora = " · ".join(s.numero_caballo for s in polla.selecciones)
    recalcular_polla(polla)

    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=polla.pago_estado,
            monto=jornada.cuota,
            hecho_por=quien.id,
            nota=f"EDITADA: antes {antes}, ahora {ahora}",
        )
    )
    # Si se la cambio el administrador, que el jugador se entere.
    if quien.id != polla.id_usuario:
        notificaciones.para(
            db,
            polla.id_usuario,
            "polla_editada",
            f"Se cambiaron los caballos de tu polla {polla.etiqueta}",
            f"Antes: {antes}. Ahora: {ahora}.",
            f"/jornada/{jornada.id}",
        )
    db.commit()
    return {"id": polla.id, "etiqueta": polla.etiqueta, "antes": antes, "ahora": ahora}


@ruta.get("/mis-pollas")
def mis_pollas(
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """El historial del jugador, de lo mas nuevo a lo mas viejo."""
    pollas = (
        db.query(Polla)
        .filter(Polla.id_usuario == usuario.id)
        .order_by(Polla.id.desc())
        .all()
    )
    return [
        {
            "id": p.id,
            "etiqueta": p.etiqueta,
            "jornada": {
                "id": p.jornada.id,
                "fecha": p.jornada.fecha,
                "hipodromo": p.jornada.hipodromo_nombre,
                "estado": p.jornada.estado,
            },
            "estado": p.estado,
            "pago_estado": p.pago_estado,
            "puntos": p.puntos,
            "creada": texto(p.creada_utc, usuario.zona_horaria),
            "selecciones": [
                {
                    "carrera": s.carrera.etiqueta,
                    "orden": s.orden,
                    "numero": s.numero_caballo,
                    "nombre": s.nombre_caballo,
                    "puntos": s.puntos,
                }
                for s in p.selecciones
            ],
        }
        for p in pollas
    ]


@ruta.post("/pollas/{id_polla}/cancelar")
def cancelar(
    id_polla: int,
    datos: CancelarPolla,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Cancela una polla. SOLO EL ADMINISTRADOR. Pide clave: no se deshace.

    El jugador no cancela ni borra por su cuenta: se lo pide al
    administrador. Lo que si puede es editarla mientras la polla este
    abierta. Queda una solicitud para que el admin devuelva la plata.
    """
    if not usuario.es_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Para cancelar o borrar una polla escríbele al administrador. "
            "Mientras la polla esté abierta, puedes editarla.",
        )
    polla = db.get(Polla, id_polla)
    if polla is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa polla no existe")
    if polla.estado == POLLA_CANCELADA:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esa polla ya estaba cancelada")

    exigir_clave(usuario, datos.clave)

    polla.estado = POLLA_CANCELADA
    polla.cancelada_utc = ahora_utc()
    polla.cancelada_motivo = datos.motivo
    db.add(
        SolicitudCancelacion(
            id_polla=polla.id,
            # A nombre del DUEÑO: a el es a quien se le devuelve la plata.
            id_usuario=polla.id_usuario,
            motivo=datos.motivo,
        )
    )
    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=polla.pago_estado,
            monto=polla.jornada.cuota,
            hecho_por=usuario.id,
            con_clave=True,
            nota=f"Cancelada por el administrador, a pedido del jugador: {datos.motivo}".strip(),
        )
    )
    db.commit()
    luego.add_task(avisos.polla_cancelada, polla.id, datos.motivo)
    return {
        "id": polla.id,
        "estado": polla.estado,
        "aviso_al_admin": {
            "nombre_real": polla.usuario.nombre_real,
            "usuario": polla.usuario.usuario,
            "telefono": polla.usuario.telefono,
            "pais": polla.usuario.pais,
            "polla": polla.etiqueta,
            "jornada": f"{polla.jornada.hipodromo_nombre} {polla.jornada.fecha}",
            "reembolso": float(polla.jornada.cuota or 0),
            "se_le_mando_al_admin": True,
        },
    }
