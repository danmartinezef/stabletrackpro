# -*- coding: utf-8 -*-
"""LAS PANTALLAS. Lo que el jugador y el administrador ven de verdad.

Se arman en el servidor, no en el navegador. Es a proposito y por dos razones
que pesan mas que la moda:

1. La tabla ya la arma `vista.armar`, y es LA MISMA que sale en el PDF. Si la
   pantalla la volviera a armar en JavaScript, habria dos cuentas distintas del
   mismo puntaje y un dia dirian cosas distintas. Asi hay una sola.

2. Mucha de esta gente va a entrar desde el telefono, con mala senal, diez
   minutos antes de que largue la primera. Una pagina que ya viene hecha se ve;
   una que tiene que bajar un armatoste de JavaScript y despues pedir los
   datos, a veces no.

El JavaScript que hay es el justo: el reloj del cierre, elegir caballos y
mandar lo que el jugador apreto. Nada de eso decide puntajes.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import programa, telegram
from app.config import PLANTILLAS
from app.acceso import usuario_opcional
from app.db import dame_db
from app.horas import texto
from app.jugadas import combinaciones_tomadas
from app.modelos import (
    AVISO_FALLIDO,
    AVISO_PENDIENTE,
    AVISO_SIN_CONFIGURAR,
    Aviso,
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Jornada,
    Polla,
    SolicitudCancelacion,
    Usuario,
)
from app.rutas.admin import _en_ventana  # la misma regla de los 10 minutos
from app.vista import armar, fecha_larga

ruta = APIRouter(tags=["pantallas"])

plantillas = Jinja2Templates(directory=str(PLANTILLAS))

# Las zonas que de verdad usa esta gente. La lista entera de IANA son 600 y
# nadie encuentra la suya; estas son las de los paises donde hay jugadores.
ZONAS = [
    "America/Caracas",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Bogota",
    "America/Lima",
    "America/Santiago",
    "America/Argentina/Buenos_Aires",
    "America/Sao_Paulo",
    "America/Panama",
    "America/Mexico_City",
    "America/Santo_Domingo",
    "Europe/Madrid",
    "Europe/London",
]


def _pintar(peticion: Request, plantilla: str, usuario: Usuario | None, **datos):
    return plantillas.TemplateResponse(
        peticion, plantilla, {"usuario": usuario, **datos}
    )


def _a_entrar() -> RedirectResponse:
    return RedirectResponse("/entrar", status_code=303)


@ruta.get("/entrar", response_class=HTMLResponse)
def pantalla_entrar(peticion: Request, usuario: Usuario | None = Depends(usuario_opcional)):
    if usuario is not None:
        return RedirectResponse("/", status_code=303)
    return _pintar(peticion, "entrar.html", None, zonas=ZONAS, pagina="entrar")


@ruta.get("/", response_class=HTMLResponse)
def pantalla_jornadas(
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()

    jornadas = db.query(Jornada).order_by(Jornada.fecha.desc(), Jornada.id.desc()).all()
    lista = [
        {
            "id": j.id,
            "fecha": j.fecha,
            "fecha_larga": fecha_larga(j.fecha),
            "hipodromo": j.hipodromo_nombre,
            "estado": j.estado,
            "pozo": float(j.pozo or 0),
            "moneda": j.moneda,
            # Participantes son PERSONAS, no jugadas, y solo las que pagaron:
            # igual que en la hoja.
            "participantes": len(
                {
                    p.id_usuario
                    for p in j.pollas
                    if p.estado == POLLA_ACTIVA and p.pago_estado == PAGO_PAGADO
                }
            ),
            "mis_pollas": sum(
                1 for p in j.pollas if p.id_usuario == usuario.id and p.estado == POLLA_ACTIVA
            ),
        }
        for j in jornadas
    ]
    return _pintar(peticion, "jornadas.html", usuario, jornadas=lista, pagina="jornadas")


@ruta.get("/jornada/{id_jornada}", response_class=HTMLResponse)
def pantalla_jornada(
    id_jornada: int,
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """La hoja, en vivo y en la hora del que mira.

    El jugador la ve PUBLICA aunque sea suya la polla que no pago: la tabla es
    la del grupo. Sus propias pollas, con su estado de pago, las ve abajo, que
    es asunto suyo y de nadie mas.
    """
    if usuario is None:
        return _a_entrar()

    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return RedirectResponse("/", status_code=303)

    datos = armar(jornada, usuario.zona_horaria, publico=not usuario.es_admin)

    mias = [
        {
            "id": p.id,
            "etiqueta": p.etiqueta,
            "estado": p.estado,
            "pago_estado": p.pago_estado,
            "puntos": p.puntos,
            "selecciones": [
                {"orden": s.orden, "numero": s.numero_caballo, "nombre": s.nombre_caballo}
                for s in p.selecciones
            ],
        }
        for p in sorted(jornada.pollas, key=lambda p: p.indice)
        if p.id_usuario == usuario.id
    ]
    return _pintar(peticion, "jornada.html", usuario, mis_pollas=mias, pagina="jornadas", **datos)


@ruta.get("/jornada/{id_jornada}/jugar", response_class=HTMLResponse)
def pantalla_jugar(
    id_jornada: int,
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()

    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return RedirectResponse("/", status_code=303)

    # Para el admin, la lista de jugadores: el no juega para si mismo, llena
    # la polla de otro. Para un jugador la lista va vacia y ni se pinta.
    jugadores = []
    if usuario.es_admin:
        jugadores = [
            {"usuario": u.usuario, "nombre_real": u.nombre_real}
            for u in db.query(Usuario)
            .filter(Usuario.es_admin.is_(False), Usuario.activo.is_(True))
            .order_by(Usuario.usuario)
            .all()
        ]

    datos = armar(jornada, usuario.zona_horaria, publico=True)
    return _pintar(
        peticion,
        "jugar.html",
        usuario,
        tomadas=sorted(combinaciones_tomadas(jornada)),
        jugadores=jugadores,
        pagina="jornadas",
        **datos,
    )


@ruta.get("/mis-pollas", response_class=HTMLResponse)
def pantalla_mis_pollas(
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()
    if usuario.es_admin:
        return RedirectResponse("/admin", status_code=303)

    pollas = (
        db.query(Polla).filter(Polla.id_usuario == usuario.id).order_by(Polla.id.desc()).all()
    )
    lista = [
        {
            "id": p.id,
            "etiqueta": p.etiqueta,
            "estado": p.estado,
            "pago_estado": p.pago_estado,
            "puntos": p.puntos,
            "creada": texto(p.creada_utc, usuario.zona_horaria),
            "jornada": {
                "id": p.jornada.id,
                "fecha": p.jornada.fecha,
                "hipodromo": p.jornada.hipodromo_nombre,
                "estado": p.jornada.estado,
            },
            "selecciones": [
                {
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
    return _pintar(peticion, "mis_pollas.html", usuario, pollas=lista, pagina="mis-pollas")


@ruta.get("/admin", response_class=HTMLResponse)
def pantalla_admin(
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()
    if not usuario.es_admin:
        return RedirectResponse("/", status_code=303)

    jornadas = db.query(Jornada).order_by(Jornada.fecha.desc(), Jornada.id.desc()).all()
    lista = []
    for j in jornadas:
        activas = [p for p in j.pollas if p.estado == POLLA_ACTIVA]
        pagadas = [p for p in activas if p.pago_estado == PAGO_PAGADO]
        personas = len({p.id_usuario for p in pagadas})
        lista.append(
            {
                "id": j.id,
                "fecha": j.fecha,
                "hipodromo": j.hipodromo_nombre,
                "estado": j.estado,
                "pozo": float(j.pozo or 0),
                "moneda": j.moneda,
                "participantes": personas,
                "pollas_pagadas": len(pagadas),
                "sin_pagar": len(activas) - len(pagadas),
                "cobrado": len(pagadas) * float(j.cuota or 0),
            }
        )

    pendientes = (
        db.query(SolicitudCancelacion)
        .filter(SolicitudCancelacion.atendida_utc.is_(None))
        .order_by(SolicitudCancelacion.id.desc())
        .all()
    )
    solicitudes = [
        {
            "id": s.id,
            "id_polla": s.id_polla,
            "polla": s.polla.etiqueta,
            "usuario": s.polla.usuario.usuario,
            "nombre_real": s.polla.usuario.nombre_real,
            "telefono": s.polla.usuario.telefono,
            "pais": s.polla.usuario.pais,
            "jornada": f"{s.polla.jornada.hipodromo_nombre} {s.polla.jornada.fecha}",
            "reembolso": float(s.polla.jornada.cuota or 0),
            "motivo": s.motivo,
        }
        for s in pendientes
    ]

    return _pintar(
        peticion,
        "admin.html",
        usuario,
        jornadas=lista,
        solicitudes=solicitudes,
        programa_disponible=programa.disponible(),
        telegram=telegram.como_esta(),
        avisos_sin_salir=db.query(Aviso)
        .filter(Aviso.estado.in_([AVISO_PENDIENTE, AVISO_FALLIDO, AVISO_SIN_CONFIGURAR]))
        .count(),
        hoy=date.today().isoformat(),
        pagina="admin",
    )


@ruta.get("/admin/pagos/{id_jornada}", response_class=HTMLResponse)
def pantalla_pagos(
    id_jornada: int,
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()
    if not usuario.es_admin:
        return RedirectResponse("/", status_code=303)

    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return RedirectResponse("/admin", status_code=303)

    from app.rutas.admin import pagos as pagos_api

    datos = pagos_api(id_jornada, db, usuario)
    datos["ventana_abierta"] = _en_ventana(jornada)
    return _pintar(peticion, "pagos.html", usuario, datos=datos, pagina="admin")
