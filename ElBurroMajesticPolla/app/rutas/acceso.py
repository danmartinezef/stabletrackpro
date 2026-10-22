# -*- coding: utf-8 -*-
"""Entrar y salir."""
from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.acceso import (
    COOKIE,
    DIAS_DE_SESION,
    abrir_sesion,
    cerrar_sesion,
    quien_entra,
    usuario_actual,
)
from app.db import dame_db
from app.esquemas import AltaUsuario, Entrada, SalidaUsuario
from app.horas import zona_valida
from app.modelos import Usuario
from app.seguridad import cifrar_clave

ruta = APIRouter(prefix="/api", tags=["acceso"])


@ruta.post("/registro", response_model=SalidaUsuario, status_code=status.HTTP_201_CREATED)
def registrarse(datos: AltaUsuario, db: Session = Depends(dame_db)):
    """El alta de un jugador. El telefono y el pais son para el aviso al admin.

    (Fase 3: cuando se conecte Telegram, estos datos son los que van al privado
    del administrador. Por eso se piden ahora y no despues.)
    """
    nuevo = Usuario(
        usuario=datos.usuario.strip(),
        nombre_real=datos.nombre_real.strip(),
        telefono=datos.telefono.strip(),
        pais=datos.pais.strip(),
        zona_horaria=zona_valida(datos.zona_horaria),
        clave_hash=cifrar_clave(datos.clave),
    )
    db.add(nuevo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Ese nombre de usuario ya esta tomado")
    db.refresh(nuevo)
    return nuevo


@ruta.post("/entrar", response_model=SalidaUsuario)
def entrar(datos: Entrada, respuesta: Response, db: Session = Depends(dame_db)):
    usuario = quien_entra(db, datos.usuario, datos.clave)
    if usuario is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o clave incorrectos")

    ficha = abrir_sesion(db, usuario)
    respuesta.set_cookie(
        COOKIE,
        ficha,
        httponly=True,
        samesite="lax",
        max_age=DIAS_DE_SESION * 24 * 3600,
        # En el VPS, detras de HTTPS, esto pasa a True. En local no, o la cookie
        # no viaja y nadie puede entrar durante las pruebas.
        secure=False,
    )
    return usuario


@ruta.post("/salir", status_code=status.HTTP_204_NO_CONTENT)
def salir(
    respuesta: Response,
    burro_sesion: str | None = Cookie(default=None),
    db: Session = Depends(dame_db),
):
    cerrar_sesion(db, burro_sesion)
    respuesta.delete_cookie(COOKIE)


@ruta.get("/yo", response_model=SalidaUsuario)
def yo(usuario: Usuario = Depends(usuario_actual)):
    return usuario
