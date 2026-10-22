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
from app.seguridad import clave_correcta, ficha_nueva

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

    Da lo mismo si el usuario no existe o si la clave esta mal: el error es el
    mismo. Si no, cualquiera puede averiguar que usuarios existen probando.
    """
    fila = (
        db.query(Usuario)
        .filter(Usuario.usuario == usuario.strip(), Usuario.activo.is_(True))
        .one_or_none()
    )
    if fila is None or not clave_correcta(clave, fila.clave_hash):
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
