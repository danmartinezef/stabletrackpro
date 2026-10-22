# -*- coding: utf-8 -*-
"""Quien eres y que te deja hacer el sistema.

La ficha de sesion va en una cookie HttpOnly: el JavaScript de la pagina no
puede leerla, asi que un script colado en la pantalla no se puede llevar la
sesion del admin. La ficha vive en la base, no firmada en el aire, para que
"sacar a alguien" sea borrar una fila y surta efecto en el acto.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import dame_db
from app.horas import ahora_utc
from app.modelos import SesionWeb, Usuario
from app.seguridad import clave_correcta, perder_el_tiempo, ficha_nueva

COOKIE = "burro_sesion"
DIAS_DE_SESION = 30


def abrir_sesion(db: Session, usuario: Usuario) -> str:
    ficha = ficha_nueva()
    db.add(
        SesionWeb(
            ficha=ficha,
            id_usuario=usuario.id,
            expira_utc=ahora_utc() + timedelta(days=DIAS_DE_SESION),
        )
    )
    db.commit()
    return ficha


def cerrar_sesion(db: Session, ficha: str | None) -> None:
    if not ficha:
        return
    db.query(SesionWeb).filter(SesionWeb.ficha == ficha).delete()
    db.commit()


def quien_entra(db: Session, usuario: str, clave: str) -> Usuario | None:
    """Devuelve el usuario si la clave es correcta. Nada de pistas al fallar.

    DA LO MISMO SI EL USUARIO NO EXISTE O SI LA CLAVE ESTA MAL: el error que
    se devuelve es el mismo, y el tiempo que se tarda tambien. Lo segundo
    importa tanto como lo primero: comprobar una clave cuesta 260.000 vueltas
    y decir "no existe" no cuesta nada, asi que cronometrando las respuestas
    se averigua que cuentas son de verdad. Por eso, cuando no hay usuario, se
    pierde el mismo tiempo contra un hash que nunca casa.

    EL NOMBRE DE USUARIO DISTINGUE MAYUSCULAS. "Danny" y "danny" no son el
    mismo: se compara tal cual se escribio. Lo que no se permite es CREAR dos
    cuentas que solo se diferencien en eso —de eso se encarga quien las crea—,
    porque entonces nadie sabria a quien le esta cobrando.
    """
    buscado = usuario.strip()
    fila = (
        db.query(Usuario)
        .filter(Usuario.usuario == buscado, Usuario.activo.is_(True))
        .one_or_none()
    )
    # Ojo: SQLite compara con la collation de la columna. Si alguna vez se
    # pone NOCASE, esto seguiria casando de mas; se comprueba aparte.
    if fila is not None and fila.usuario != buscado:
        fila = None
    if fila is None:
        perder_el_tiempo(clave)
        return None
    if not clave_correcta(clave, fila.clave_hash):
        return None
    return fila


def usuario_actual(
    burro_sesion: str | None = Cookie(default=None),
    db: Session = Depends(dame_db),
) -> Usuario:
    if not burro_sesion:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Entra con tu usuario y clave")

    sesion = (
        db.query(SesionWeb).filter(SesionWeb.ficha == burro_sesion).one_or_none()
    )
    if sesion is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tu sesion ya no vale, entra otra vez")
    if sesion.expira_utc <= ahora_utc():
        db.delete(sesion)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tu sesion vencio, entra otra vez")
    if not sesion.usuario.activo:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tu usuario esta inhabilitado")

    return sesion.usuario


def usuario_opcional(
    burro_sesion: str | None = Cookie(default=None),
    db: Session = Depends(dame_db),
) -> Usuario | None:
    """Como `usuario_actual`, pero sin echar a nadie.

    Es para las PANTALLAS: una pagina web no puede responder 401 y ya; tiene
    que llevar al jugador a la de entrar. El 401 es para la API.
    """
    try:
        return usuario_actual(burro_sesion, db)
    except HTTPException:
        return None


def admin_actual(usuario: Usuario = Depends(usuario_actual)) -> Usuario:
    if not usuario.es_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Esto solo lo hace el administrador")
    return usuario


def exigir_clave(usuario: Usuario, clave: str) -> None:
    """Para lo que no se puede deshacer: cancelar una polla, borrar una fila."""
    if not clave_correcta(clave, usuario.clave_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "La clave no es correcta")
