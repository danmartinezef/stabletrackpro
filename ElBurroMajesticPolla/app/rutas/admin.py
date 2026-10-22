# -*- coding: utf-8 -*-
"""LO DEL ADMINISTRADOR: pagos, solicitudes y borrados.

LA VENTANA DE LOS 10 MINUTOS
----------------------------
Tras cerrar la jornada, el admin tiene 10 minutos para ir marcando pagos SIN
que el sistema le pida la clave a cada rato: en ese momento esta con el telefono
en la mano, mirando transferencias, y pedirle la clave 30 veces es garantizar
que la deje pegada en un papel.

Pasados los 10 minutos, marcar un pago SI pide clave. Y BORRAR una polla de la
tabla pide clave SIEMPRE, dentro o fuera de la ventana: confirmar un pago se
puede deshacer marcandolo de nuevo; borrar una fila, no.

Lo que no se confirma queda "NO PAGADO". No se asume nada.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.acceso import exigir_clave
from app.acceso import admin_actual
from app.config import VENTANA_PAGOS_MIN
from app.db import dame_db
from app.esquemas import BorrarPolla, ConfirmarPago, EditarUsuario
from app.horas import ahora_utc, texto, zona_valida
from app.modelos import (
    PAGO_NO_PAGADO,
    PAGO_PAGADO,
    PAGO_REEMBOLSADO,
    POLLA_ACTIVA,
    Jornada,
    MovimientoPago,
    Polla,
    SolicitudCancelacion,
    Usuario,
)

ruta = APIRouter(prefix="/api/admin", tags=["admin"])


def _dame_polla(db: Session, id_polla: int) -> Polla:
    polla = db.get(Polla, id_polla)
    if polla is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa polla no existe")
    return polla


def _en_ventana(jornada: Jornada) -> bool:
    """True si estamos dentro de los 10 minutos de gracia para pagos."""
    if jornada.cerrada_utc is None:
        return False
    return ahora_utc() <= jornada.cerrada_utc + timedelta(minutes=VENTANA_PAGOS_MIN)


@ruta.get("/jornadas/{id_jornada}/pagos")
def pagos(
    id_jornada: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """La lista para ir marcando: quien pago, quien no, y cuanto tiempo queda."""
    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")

    ventana = _en_ventana(jornada)
    hasta = (
        jornada.cerrada_utc + timedelta(minutes=VENTANA_PAGOS_MIN)
        if jornada.cerrada_utc
        else None
    )
    return {
        "jornada": {
            "id": jornada.id,
            "fecha": jornada.fecha,
            "hipodromo": jornada.hipodromo_nombre,
            "cuota": float(jornada.cuota or 0),
            "moneda": jornada.moneda,
        },
        "ventana_abierta": ventana,
        "ventana_hasta": texto(hasta, admin.zona_horaria) if hasta else "—",
        "ventana_minutos": VENTANA_PAGOS_MIN,
        "pide_clave_para_confirmar": not ventana,
        "pollas": [
            {
                "id": p.id,
                "etiqueta": p.etiqueta,
                "jugador": p.usuario.usuario,
                "nombre_real": p.usuario.nombre_real,
                "telefono": p.usuario.telefono,
                "pais": p.usuario.pais,
                "estado": p.estado,
                "pago_estado": p.pago_estado,
                "puntos": p.puntos,
                "cobrado": texto(p.pago_utc, admin.zona_horaria) if p.pago_utc else "—",
            }
            for p in sorted(jornada.pollas, key=lambda p: (p.usuario.usuario, p.indice))
        ],
        "total_cobrado": sum(
            float(jornada.cuota or 0)
            for p in jornada.pollas
            if p.pago_estado == PAGO_PAGADO and p.estado == POLLA_ACTIVA
        ),
    }


@ruta.post("/pollas/{id_polla}/pagada")
def confirmar_pago(
    id_polla: int,
    datos: ConfirmarPago,
    clave: str | None = None,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Marca la polla como PAGADA. Dentro de la ventana, sin clave."""
    polla = _dame_polla(db, id_polla)
    dentro = _en_ventana(polla.jornada)
    if not dentro:
        if not clave:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Pasaron los {VENTANA_PAGOS_MIN} minutos: manda tu clave en `clave` para confirmar",
            )
        exigir_clave(admin, clave)

    polla.pago_estado = PAGO_PAGADO
    polla.pago_utc = ahora_utc()
    polla.pago_confirmado_por = admin.id
    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=PAGO_PAGADO,
            monto=polla.jornada.cuota,
            hecho_por=admin.id,
            con_clave=not dentro,
            nota=datos.nota or "Pago confirmado",
        )
    )
    db.commit()
    return {"id": polla.id, "pago_estado": polla.pago_estado, "con_clave": not dentro}


@ruta.post("/pollas/{id_polla}/no-pagada")
def desmarcar_pago(
    id_polla: int,
    datos: ConfirmarPago,
    clave: str | None = None,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Vuelve a NO PAGADO. Misma regla de la ventana: se puede deshacer."""
    polla = _dame_polla(db, id_polla)
    dentro = _en_ventana(polla.jornada)
    if not dentro:
        if not clave:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Pasaron los {VENTANA_PAGOS_MIN} minutos: manda tu clave en `clave`",
            )
        exigir_clave(admin, clave)

    polla.pago_estado = PAGO_NO_PAGADO
    polla.pago_utc = None
    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=PAGO_NO_PAGADO,
            monto=polla.jornada.cuota,
            hecho_por=admin.id,
            con_clave=not dentro,
            nota=datos.nota or "Pago desmarcado",
        )
    )
    db.commit()
    return {"id": polla.id, "pago_estado": polla.pago_estado}


@ruta.post("/pollas/{id_polla}/reembolsada")
def reembolsar(
    id_polla: int,
    datos: ConfirmarPago,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Deja constancia de que se le devolvio la plata al jugador."""
    polla = _dame_polla(db, id_polla)
    polla.pago_estado = PAGO_REEMBOLSADO
    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=PAGO_REEMBOLSADO,
            monto=polla.jornada.cuota,
            hecho_por=admin.id,
            nota=datos.nota or "Reembolso entregado",
        )
    )
    for s in (
        db.query(SolicitudCancelacion)
        .filter(SolicitudCancelacion.id_polla == polla.id, SolicitudCancelacion.atendida_utc.is_(None))
        .all()
    ):
        s.atendida_utc = ahora_utc()
        s.atendida_por = admin.id
    db.commit()
    return {"id": polla.id, "pago_estado": polla.pago_estado}


@ruta.delete("/pollas/{id_polla}")
def borrar_polla(
    id_polla: int,
    datos: BorrarPolla,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Saca la polla de la tabla. PIDE CLAVE SIEMPRE: esto no se deshace.

    No se borra el rastro del dinero: los movimientos de esa polla se quedan,
    con una linea final que dice quien la borro y por que. Si manana hay un
    reclamo, hay con que responder.
    """
    polla = _dame_polla(db, id_polla)
    exigir_clave(admin, datos.clave)

    etiqueta = polla.etiqueta
    db.add(
        MovimientoPago(
            id_polla=None,
            estado=polla.pago_estado,
            monto=polla.jornada.cuota,
            hecho_por=admin.id,
            con_clave=True,
            nota=f"BORRADA la polla {etiqueta} (id {polla.id}): {datos.motivo}",
        )
    )
    db.delete(polla)
    db.commit()
    return {"borrada": etiqueta}


@ruta.get("/usuarios")
def usuarios(
    busca: str = "",
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """La lista de jugadores, con lo que hace falta para encontrarlos.

    Se busca por usuario, nombre, telefono o pais: cuando Danny tiene a alguien
    al telefono no siempre sabe su nombre de usuario, pero el numero lo tiene
    delante.
    """
    texto_busca = busca.strip().lower()
    filas = db.query(Usuario).order_by(Usuario.usuario).all()
    salida = []
    for u in filas:
        if texto_busca and texto_busca not in " ".join(
            [u.usuario, u.nombre_real, u.telefono, u.pais]
        ).lower():
            continue
        activas = [p for p in u.pollas if p.estado == POLLA_ACTIVA]
        salida.append(
            {
                "id": u.id,
                "usuario": u.usuario,
                "nombre_real": u.nombre_real,
                "telefono": u.telefono,
                "pais": u.pais,
                "zona_horaria": u.zona_horaria,
                "es_admin": u.es_admin,
                "activo": u.activo,
                "victorias": u.victorias,
                "pollas": len(activas),
                "sin_pagar": sum(1 for p in activas if p.pago_estado != PAGO_PAGADO),
            }
        )
    return salida


@ruta.put("/usuarios/{id_usuario}")
def editar_usuario(
    id_usuario: int,
    datos: EditarUsuario,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Corrige los datos de un jugador. El nombre de usuario no se toca."""
    u = db.get(Usuario, id_usuario)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese usuario no existe")
    if u.es_admin and u.id != admin.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "No se edita a otro administrador desde aqui"
        )

    u.nombre_real = datos.nombre_real.strip()
    u.telefono = datos.telefono.strip()
    u.pais = datos.pais.strip()
    u.zona_horaria = zona_valida(datos.zona_horaria)
    u.activo = datos.activo
    if datos.clave:
        if len(datos.clave) < 4:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "La clave es muy corta")
        from app.seguridad import cifrar_clave

        u.clave_hash = cifrar_clave(datos.clave)
    db.commit()
    return {"id": u.id, "usuario": u.usuario, "clave_cambiada": bool(datos.clave)}


@ruta.get("/solicitudes")
def solicitudes(
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Las cancelaciones que esperan reembolso."""
    pendientes = (
        db.query(SolicitudCancelacion)
        .filter(SolicitudCancelacion.atendida_utc.is_(None))
        .order_by(SolicitudCancelacion.id.desc())
        .all()
    )
    return [
        {
            "id": s.id,
            "polla": s.polla.etiqueta,
            "id_polla": s.id_polla,
            "jugador": s.polla.usuario.usuario,
            "nombre_real": s.polla.usuario.nombre_real,
            "telefono": s.polla.usuario.telefono,
            "pais": s.polla.usuario.pais,
            "jornada": f"{s.polla.jornada.hipodromo_nombre} {s.polla.jornada.fecha}",
            "reembolso": float(s.polla.jornada.cuota or 0),
            "motivo": s.motivo,
            "pedida": texto(s.pedida_utc, admin.zona_horaria),
        }
        for s in pendientes
    ]


@ruta.get("/movimientos/{id_polla}")
def movimientos(
    id_polla: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """El rastro completo de una polla. Para cuando alguien reclama."""
    filas = (
        db.query(MovimientoPago)
        .filter(MovimientoPago.id_polla == id_polla)
        .order_by(MovimientoPago.id)
        .all()
    )
    return [
        {
            "estado": m.estado,
            "monto": float(m.monto or 0),
            "con_clave": m.con_clave,
            "nota": m.nota,
            "cuando": texto(m.utc, admin.zona_horaria),
        }
        for m in filas
    ]
