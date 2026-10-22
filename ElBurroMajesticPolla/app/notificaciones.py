# -*- coding: utf-8 -*-
"""LA CAMPANA: lo que le paso a cada quien mientras no estaba mirando.

Son dos cosas distintas y conviene no mezclarlas:

    TELEGRAM (`avisos.py`)   sale del sistema: al privado del admin y al grupo.
    LA CAMPANA (esto)        vive dentro: es de UNA persona y se lee entrando.

Muchas veces el mismo hecho genera las dos, y esta bien: el admin ve el aviso
en el telefono aunque no entre, y lo encuentra otra vez en la campana cuando
entra. Lo que no puede pasar es que algo importante solo exista en Telegram,
porque Telegram se cae, se silencia o se borra el chat.

QUIEN RECIBE QUE
----------------
  AL ADMIN   que alguien sello una polla (hay que confirmarle el pago), que
             alguien cancelo, que a alguien se le olvido la clave.
  AL JUGADOR que le confirmaron el pago y ya esta en la tabla, que se abrio
             una jornada, que salieron los resultados, que gano.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.modelos import Notificacion, Usuario


def _para(db: Session, id_usuario: int, clase: str, titulo: str, texto: str, enlace: str) -> None:
    db.add(
        Notificacion(
            id_usuario=id_usuario,
            clase=clase,
            titulo=titulo,
            texto=texto,
            enlace=enlace,
        )
    )
    db.commit()


def para_el_admin(db: Session, clase: str, titulo: str, texto: str = "", enlace: str = "") -> None:
    """A todos los administradores que haya (hoy hay uno, manana quien sabe)."""
    for admin in db.query(Usuario).filter(Usuario.es_admin.is_(True)).all():
        _para(db, admin.id, clase, titulo, texto, enlace)


def para(db: Session, id_usuario: int, clase: str, titulo: str, texto: str = "", enlace: str = "") -> None:
    _para(db, id_usuario, clase, titulo, texto, enlace)


def para_todos_los_jugadores(
    db: Session, clase: str, titulo: str, texto: str = "", enlace: str = ""
) -> None:
    """Para lo que le importa a todo el mundo: se abrio la polla, hay resultados."""
    for u in (
        db.query(Usuario)
        .filter(Usuario.es_admin.is_(False), Usuario.activo.is_(True))
        .all()
    ):
        _para(db, u.id, clase, titulo, texto, enlace)


def sin_leer(db: Session, id_usuario: int) -> int:
    return (
        db.query(Notificacion)
        .filter(Notificacion.id_usuario == id_usuario, Notificacion.leida.is_(False))
        .count()
    )


def ultimas(db: Session, id_usuario: int, cuantas: int = 20) -> list[Notificacion]:
    return (
        db.query(Notificacion)
        .filter(Notificacion.id_usuario == id_usuario)
        .order_by(Notificacion.id.desc())
        .limit(cuantas)
        .all()
    )


def marcar_leidas(db: Session, id_usuario: int) -> int:
    cuantas = (
        db.query(Notificacion)
        .filter(Notificacion.id_usuario == id_usuario, Notificacion.leida.is_(False))
        .update({Notificacion.leida: True})
    )
    db.commit()
    return cuantas
