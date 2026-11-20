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

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import CIERRE_ANTES_MIN, CUOTA_POLLA, PLANTILLAS
from app import dinero, limpieza
from app.acceso import usuario_opcional
from app.db import dame_db
from app.horas import ahora_utc, texto, zona_de_quien_mira
from app.jugadas import esta_abierta
from app.modelos import (
    JORNADA_ABIERTA,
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

# Como se LEE cada estado del pago en pantalla. El valor que se guarda y el
# que se muestra no tienen por que ser el mismo, y aqui no lo son: la base
# dice "POR CONFIRMAR" y la pantalla "Por confirmar", que es lo que lee la
# gente.
COMO_SE_LEE = {
    "POR CONFIRMAR": "Por confirmar",
    "PAGADO": "Pagada",
    "REEMBOLSADO": "Reembolsada",
}
plantillas.env.filters["pago"] = lambda estado: COMO_SE_LEE.get(estado, estado)
# LA PLATA SE ESCRIBE EN UN SOLO SITIO (`dinero.py`) y de ahi la piden la
# pantalla, el PDF y Telegram. Si cada uno la escribiera a su manera, un dia
# una dice 1,200 y otra 1.200 y alguien pregunta si son mil doscientos.
plantillas.env.filters["plata"] = dinero.plata
plantillas.env.filters["cifra"] = dinero.cifra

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


# DE DONDE SE VINO, PARA PODER VOLVER.
#
# Las pantallas de la barra de arriba no llevan vuelta: ya estan a un clic.
# Las que si la llevan son las que se abren DESDE otra —una jornada, llenar
# una polla, los pagos de esa jornada, la ficha de un usuario— porque ahi,
# hasta ahora, la unica salida era la flecha del navegador o volver a pulsar
# la opcion del menu. En el telefono eso es peor todavia: la flecha del
# navegador se esconde.
#
# Va aqui y no repetido en cada pantalla para que ninguna se quede sin ella.
def _de_donde_vine(plantilla: str, datos: dict) -> dict | None:
    def id_de_jornada() -> int | None:
        cabecera = datos.get("jornada") or (datos.get("datos") or {}).get("jornada") or {}
        return cabecera.get("id") if isinstance(cabecera, dict) else None

    if plantilla in ("jornada.html", "elegir_jornada.html", "mis_pollas.html"):
        return {"a": "/", "que": "Jornadas"}
    if plantilla in ("usuario.html", "usuario_nuevo.html"):
        return {"a": "/admin/usuarios", "que": "Usuarios"}
    if plantilla in ("jugar.html", "pagos.html"):
        cual = id_de_jornada()
        # Sin el numero de la jornada no se puede volver a ella; antes que
        # una flecha rota, la lista de jornadas.
        if cual:
            return {"a": f"/jornada/{cual}", "que": "la jornada"}
        return {"a": "/", "que": "Jornadas"}
    return None


def _pintar(peticion: Request, plantilla: str, usuario: Usuario | None, **datos):
    return plantillas.TemplateResponse(
        peticion,
        plantilla,
        {
            "usuario": usuario,
            "volver": _de_donde_vine(plantilla, datos),
            # En que hora esta escrita esta pantalla. La plantilla lo dice al
            # pie, y el guion lo compara con la del aparato: si no es la
            # misma, deja la galleta y recarga UNA vez.
            "zona_en_pantalla": zona_de_quien_mira(peticion, usuario),
            **datos,
        },
    )


def _a_entrar() -> RedirectResponse:
    return RedirectResponse("/entrar", status_code=303)


@ruta.get("/entrar", response_class=HTMLResponse)
def pantalla_entrar(peticion: Request, usuario: Usuario | None = Depends(usuario_opcional)):
    if usuario is not None:
        return RedirectResponse("/", status_code=303)
    return _pintar(peticion, "entrar.html", None, pagina="entrar")


@ruta.get("/", response_class=HTMLResponse)
def pantalla_jornadas(
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()

    jornadas = db.query(Jornada).order_by(Jornada.fecha.desc(), Jornada.id.desc()).all()

    # UN JUGADOR SOLO VE LAS SUYAS Y LAS QUE PUEDE JUGAR.
    #
    # Las abiertas las ve todo el mundo: hay que poder entrar para apuntarse.
    # Las demas -cerradas, calculadas, canceladas- solo las ve quien puso una
    # polla ahi. Una jornada vieja en la que no jugaste no es asunto tuyo, y
    # verla en la lista solo invita a abrirla para mirar quien jugo.
    #
    # El administrador las ve todas, que para eso las lleva.
    if not usuario.es_admin:
        jornadas = [
            j
            for j in jornadas
            # ABIERTA DE VERDAD, no solo de nombre: una jornada cuya primera
            # carrera largo hace horas sigue marcada "abierta" hasta que el
            # administrador la cierra, y mientras tanto se la enseñabamos a
            # todo el mundo. Si ya no se puede jugar, no hay por que verla.
            if esta_abierta(j)
            or any(
                p.id_usuario == usuario.id and p.estado == POLLA_ACTIVA for p in j.pollas
            )
        ]

    # LOS MARTES A LAS 12 AM se van de aqui las que ya terminaron: quedan en
    # el historial. Para todos, administrador incluido (ver `limpieza.py`).
    jornadas = [j for j in jornadas if not limpieza.se_quita_de_jornadas(j)]

    lista = [
        {
            "id": j.id,
            "fecha": j.fecha,
            "fecha_larga": fecha_larga(j.fecha),
            "hipodromo": j.hipodromo_nombre,
            "codigo": j.hipodromo_codigo,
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
            # LO QUE FALTA POR COBRAR, A LA VISTA EN LA LISTA. Antes solo se
            # llegaba a cobrar por el aviso de la campana, y un aviso se lee
            # una vez y se va; si no se atendia en ese momento, no quedaba
            # ningun sitio donde volver a verlo.
            "sin_cobrar": sum(
                1
                for p in j.pollas
                if p.estado == POLLA_ACTIVA and p.pago_estado != PAGO_PAGADO
            ),
            # Normalmente la jornada nace con todos sus caballos. Si a alguna
            # carrera le faltan, es que el hipodromo publico el cartel sin las
            # entradas: no se puede abrir, y conviene verlo de un vistazo.
            "sin_caballos": any(not c.caballos for c in j.carreras),
        }
        for j in jornadas
    ]
    return _pintar(
        peticion,
        "jornadas.html",
        usuario,
        monedas=dinero.para_escoger(),
        # La que viene puesta. Estaba escrita a mano en la pantalla y era el
        # dolar, de cuando habia tres monedas; la polla se lleva desde
        # Colombia y se cobra en pesos, asi que abrir en dolares era invitar
        # a crear una jornada en la moneda equivocada de un clic.
        moneda_por_defecto=dinero.POR_DEFECTO,
        cierre_antes_min=CIERRE_ANTES_MIN,
        cuota_polla=CUOTA_POLLA,
        jornadas=lista,
        hoy=date.today().isoformat(),
        pagina="jornadas",
    )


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

    LA TABLA ES DE LOS QUE JUEGAN ESA JORNADA. Quien no esta en ella puede
    entrar -tiene que poder, para apuntarse mientras este abierta- pero no ve
    quien jugo ni con que caballos: eso es de los que pusieron su plata. El
    administrador la ve siempre, que para eso la lleva.
    """
    if usuario is None:
        return _a_entrar()

    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return RedirectResponse("/", status_code=303)

    juega_aqui = any(
        p.id_usuario == usuario.id and p.estado == POLLA_ACTIVA for p in jornada.pollas
    )
    # QUIEN NO JUEGA EN ELLA SOLO VE QUE EXISTE: abierta, el boton de jugar;
    # cerrada, que cerro. Ni tabla, ni carreras, ni lider: eso es de los que
    # pusieron su plata.
    if not usuario.es_admin and not juega_aqui:
        datos = armar(jornada, zona_de_quien_mira(peticion, usuario), publico=True)
        return _pintar(
            peticion,
            "jornada_ajena.html",
            usuario,
            jornada=datos["jornada"],
            abierta=esta_abierta(jornada),
            pagina="jornadas",
        )

    datos = armar(
        jornada,
        zona_de_quien_mira(peticion, usuario),
        publico=not usuario.es_admin,
    )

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
    por_confirmar = sum(
        1
        for p in jornada.pollas
        if p.estado == POLLA_ACTIVA and p.pago_estado != PAGO_PAGADO
    )
    # LA TABLA, solo cuando ya cerro la sellada de pollas y con al menos una
    # polla suya con el pago confirmado. Mientras esta abierta, el jugador ve
    # solo las suyas.
    pago_confirmado = jornada.estado not in ("borrador", "abierta") and any(
        p.id_usuario == usuario.id and p.estado == POLLA_ACTIVA and p.pago_estado == PAGO_PAGADO
        for p in jornada.pollas
    )
    return _pintar(
        peticion,
        "jornada.html",
        usuario,
        mis_pollas=mias,
        por_confirmar=por_confirmar,
        puede_ver_tabla=usuario.es_admin or pago_confirmado,
        pagina="jornadas",
        **datos,
    )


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

    if usuario.es_admin:
        # El administrador no juega para si mismo: primero elige a quien le
        # esta llenando la polla, y eso se hace desde Usuarios.
        return RedirectResponse(
            f"/admin/usuarios?jornada={id_jornada}", status_code=303
        )

    datos = armar(jornada, zona_de_quien_mira(peticion, usuario), publico=True)
    return _pintar(
        peticion,
        "jugar.html",
        usuario,
        # Ya se pueden repetir combinaciones: no hay lista que mandar.
        tomadas=[],
        para=None,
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
        return RedirectResponse("/mi-cuenta", status_code=303)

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
            "creada": texto(p.creada_utc, zona_de_quien_mira(peticion, usuario)),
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


@ruta.get("/mi-cuenta", response_class=HTMLResponse)
def pantalla_mi_cuenta(
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    if usuario is None:
        return _a_entrar()

    # El jugador también tiene cuenta: ve sus datos y cambia su clave. Lo
    # demás —cobros, administradores, salud del sistema— es del administrador
    # y no se le pinta.
    if not usuario.es_admin:
        return _pintar(
            peticion,
            "mi_cuenta.html",
            usuario,
            zonas=ZONAS,
            administradores=[],
            por_cobrar=[],
            solicitudes=[],
            claves_olvidadas=[],
            salud=None,
            mirado="",
            pagina="mi-cuenta",
        )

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

    from app import salud as salud_del_sistema
    from app.rutas.admin import _por_cobrar
    from app.rutas.admin import claves_olvidadas as claves_api

    # Los cobros pendientes de TODAS las jornadas, no de una: es lo primero
    # que hay que hacer y no puede estar escondido dentro de cada jornada.
    por_cobrar = []
    for j in db.query(Jornada).order_by(Jornada.fecha.desc()).all():
        if j.estado in ("cancelada", "borrador"):
            continue
        for c in _por_cobrar(j, usuario):
            por_cobrar.append(
                {
                    **c,
                    "id_jornada": j.id,
                    "jornada": f"{j.hipodromo_nombre} {j.fecha}",
                    "moneda": j.moneda,
                }
            )

    administradores = [
        {
            "usuario": a.usuario,
            "nombre_real": a.nombre_real,
            "activada": bool(a.clave_hash),
            "codigo": a.codigo_activacion,
            "soy_yo": a.id == usuario.id,
        }
        for a in db.query(Usuario).filter(Usuario.es_admin.is_(True)).order_by(Usuario.usuario)
    ]

    return _pintar(
        peticion,
        "mi_cuenta.html",
        usuario,
        zonas=ZONAS,
        administradores=administradores,
        por_cobrar=por_cobrar,
        solicitudes=solicitudes,
        claves_olvidadas=claves_api(db, usuario),
        salud=salud_del_sistema.todo(db),
        mirado=texto(ahora_utc(), zona_de_quien_mira(peticion, usuario)),
        pagina="mi-cuenta",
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
        return RedirectResponse("/mi-cuenta", status_code=303)

    from app.rutas.admin import pagos as pagos_api

    datos = pagos_api(id_jornada, db, usuario)
    datos["ventana_abierta"] = _en_ventana(jornada)
    return _pintar(peticion, "pagos.html", usuario, datos=datos, pagina="admin")


# ── Usuarios (solo el administrador) ────────────────────────────────────────


def _solo_admin(usuario: Usuario | None):
    """Devuelve una redireccion si quien mira no es el administrador."""
    if usuario is None:
        return _a_entrar()
    if not usuario.es_admin:
        return RedirectResponse("/", status_code=303)
    return None


@ruta.get("/admin/usuarios", response_class=HTMLResponse)
def pantalla_usuarios(
    peticion: Request,
    jornada: int | None = None,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """La lista de todos, con buscador. De aqui sale todo lo demas."""
    fuera = _solo_admin(usuario)
    if fuera is not None:
        return fuera

    from app.rutas.admin import usuarios as usuarios_api

    return _pintar(
        peticion,
        "usuarios.html",
        usuario,
        usuarios=usuarios_api("", db, usuario),
        jornada_pendiente=jornada,
        pagina="usuarios",
    )


@ruta.get("/admin/usuarios/nuevo", response_class=HTMLResponse)
def pantalla_usuario_nuevo(  # ¡ojo! declarada antes que /{id_usuario}, a proposito
    peticion: Request,
    usuario: Usuario | None = Depends(usuario_opcional),
):
    fuera = _solo_admin(usuario)
    if fuera is not None:
        return fuera
    return _pintar(peticion, "usuario_nuevo.html", usuario, zonas=ZONAS, pagina="usuarios")


@ruta.get("/admin/usuarios/{id_usuario}", response_class=HTMLResponse)
def pantalla_usuario(
    id_usuario: int,
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    fuera = _solo_admin(usuario)
    if fuera is not None:
        return fuera

    u = db.get(Usuario, id_usuario)
    if u is None:
        return RedirectResponse("/admin/usuarios", status_code=303)

    pollas = [
        {
            "id": p.id,
            "etiqueta": p.etiqueta,
            "activa": p.estado == POLLA_ACTIVA,
            # Los caballos solo se cambian con la polla abierta.
            "editable": p.estado == POLLA_ACTIVA and esta_abierta(p.jornada),
            "jornada": f"{p.jornada.hipodromo_nombre} {p.jornada.fecha}",
            "puntos": p.puntos,
            "pago_estado": p.pago_estado,
            "llenada_por_admin": p.llenada_por is not None,
            "selecciones": [f"{s.numero_caballo}" for s in p.selecciones],
        }
        for p in sorted(u.pollas, key=lambda p: -p.id)
    ]
    return _pintar(
        peticion,
        "usuario.html",
        usuario,
        ficha={
            "id": u.id,
            "usuario": u.usuario,
            "activada": bool(u.clave_hash),
            "codigo": u.codigo_activacion,
            "nombre_real": u.nombre_real,
            "telefono": u.telefono,
            "pais": u.pais,
            "zona_horaria": u.zona_horaria,
            "es_admin": u.es_admin,
            "activo": u.activo,
            "creado": texto(u.creado_utc, zona_de_quien_mira(peticion, usuario)),
        },
        pollas=pollas,
        zonas=ZONAS,
        pagina="usuarios",
    )


@ruta.get("/admin/usuarios/{id_usuario}/jugar", response_class=HTMLResponse)
def pantalla_jugar_por(
    id_usuario: int,
    peticion: Request,
    jornada: int | None = None,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """Llenarle pollas a un jugador. Las que quiera, de una vez.

    Si hay una sola jornada abierta, se entra derecho; si hay varias, primero
    se elige cual.
    """
    fuera = _solo_admin(usuario)
    if fuera is not None:
        return fuera

    destinatario = db.get(Usuario, id_usuario)
    if destinatario is None or destinatario.es_admin:
        return RedirectResponse("/admin/usuarios", status_code=303)

    abiertas = [
        j
        for j in db.query(Jornada).order_by(Jornada.fecha).all()
        if esta_abierta(j)
    ]
    if not abiertas:
        return _pintar(
            peticion,
            "elegir_jornada.html",
            usuario,
            destinatario=destinatario,
            jornadas=[],
            pagina="usuarios",
        )

    elegida = next((j for j in abiertas if j.id == jornada), None)
    if elegida is None:
        if len(abiertas) == 1:
            elegida = abiertas[0]
        else:
            return _pintar(
                peticion,
                "elegir_jornada.html",
                usuario,
                destinatario=destinatario,
                jornadas=[
                    {
                        "id": j.id,
                        "hipodromo": j.hipodromo_nombre,
                        "fecha_larga": fecha_larga(j.fecha),
                        "pozo": float(j.pozo or 0),
                        "moneda": j.moneda,
                    }
                    for j in abiertas
                ],
                pagina="usuarios",
            )

    datos = armar(elegida, zona_de_quien_mira(peticion, usuario), publico=True)
    return _pintar(
        peticion,
        "jugar.html",
        usuario,
        tomadas=[],
        para={"usuario": destinatario.usuario, "nombre_real": destinatario.nombre_real},
        pagina="usuarios",
        **datos,
    )


@ruta.get("/pollas/{id_polla}/editar", response_class=HTMLResponse)
def pantalla_editar_polla(
    id_polla: int,
    peticion: Request,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """La misma pantalla de llenar, con los caballos que tenia ya marcados.

    El jugador, la suya; el administrador, cualquiera.
    """
    if usuario is None:
        return _a_entrar()

    polla = db.get(Polla, id_polla)
    if polla is None or (not usuario.es_admin and polla.id_usuario != usuario.id):
        return RedirectResponse("/", status_code=303)
    volver = (
        f"/admin/usuarios/{polla.id_usuario}" if usuario.es_admin else f"/jornada/{polla.id_jornada}"
    )
    if polla.estado != POLLA_ACTIVA or not esta_abierta(polla.jornada):
        return RedirectResponse(volver, status_code=303)

    datos = armar(polla.jornada, zona_de_quien_mira(peticion, usuario), publico=True)
    return _pintar(
        peticion,
        "jugar.html",
        usuario,
        tomadas=[],
        para=(
            {"usuario": polla.usuario.usuario, "nombre_real": polla.usuario.nombre_real}
            if usuario.es_admin
            else None
        ),
        editando={
            "id": polla.id,
            "etiqueta": polla.etiqueta,
            "volver": volver,
            "elecciones": {str(s.orden): s.numero_caballo for s in polla.selecciones},
        },
        pagina="usuarios",
        **datos,
    )


@ruta.get("/mi-clave", response_class=HTMLResponse)
def pantalla_mi_clave_vieja():
    """Estuvo separada un tiempo; ahora la clave vive dentro de Mi cuenta."""
    return RedirectResponse("/mi-cuenta", status_code=301)


@ruta.get("/admin", response_class=HTMLResponse)
def pantalla_admin_vieja():
    """«Administrar» ya no existe: todo lo suyo está en Mi cuenta."""
    return RedirectResponse("/mi-cuenta", status_code=301)


@ruta.get("/historial", response_class=HTMLResponse)
def pantalla_historial(
    peticion: Request,
    desde: str | None = None,
    hasta: str | None = None,
    db: Session = Depends(dame_db),
    usuario: Usuario | None = Depends(usuario_opcional),
):
    """Lo que ya paso, pero no lo mismo para los dos.

    EL ADMINISTRADOR necesita el expediente: todas las jornadas, quien jugo,
    que jugo, quien pago y quien gano. Es lo que mira cuando alguien reclama
    tres semanas despues, y para eso no sirve un resumen bonito.

    EL JUGADOR no quiere un expediente: quiere saber COMO LE HA IDO. Cuantas
    ha jugado, cuantas gano, cuanta plata se llevo. Lo demas es ruido suyo que
    ya vio en su momento.
    """
    if usuario is None:
        return _a_entrar()


    # EL PERIODO. Las fechas son textos "YYYY-MM-DD", así que compararlas como
    # texto ordena igual que compararlas como fechas: no hace falta convertir
    # nada y no hay zonas horarias de por medio —la fecha de una jornada es la
    # del hipódromo, y es la misma la mire quien la mire—.
    consulta = db.query(Jornada).filter(
        # LA ABIERTA TAMBIEN CUENTA: sus pollas ya estan pagadas y esa plata
        # ya entro. Dejarla fuera hasta que cerrara ponia el historial en 0
        # con la caja llena.
        Jornada.estado.in_(["abierta", "cerrada", "calculada", "cancelada"])
    )
    # HOY, SI NO SE PIDE OTRA COSA: es lo que se quiere ver al entrar. «Todo»
    # manda las dos fechas vacias, que no es lo mismo que no mandarlas.
    hoy_oficial = limpieza.hoy_oficial()
    if desde is None and hasta is None:
        desde = hasta = hoy_oficial.isoformat()
    desde = (desde or "").strip()
    hasta = (hasta or "").strip()
    if desde:
        consulta = consulta.filter(Jornada.fecha >= desde)
    if hasta:
        consulta = consulta.filter(Jornada.fecha <= hasta)

    jornadas = consulta.order_by(Jornada.fecha.desc(), Jornada.id.desc()).all()

    lista, gane_cuantas, premio_total, jugadas_total, puntos_total = [], 0, 0.0, 0, 0
    pagado_total = 0.0
    for j in jornadas:
        # LOS NUMEROS, de la jornada viva o de lo que se guardo al limpiarla:
        # a los 30 dias el detalle se borra y quedan solo estos.
        limpiada = j.limpiada_utc is not None
        n = (limpieza.resumen_guardado(db, j) if limpiada else None) or limpieza.numeros_de(db, j)
        mio = n["jugadores"].get(str(usuario.id))

        if not usuario.es_admin and not (mio and mio["pollas"]):
            continue

        mio = mio or {"pollas": 0, "mejor": None, "puntos": 0, "pagado": 0.0, "premio": 0.0, "gano": False}
        gane = bool(mio["gano"])
        if gane:
            gane_cuantas += 1
            premio_total += float(mio["premio"])
        jugadas_total += mio["pollas"]
        puntos_total += mio["puntos"]
        pagado_total += float(mio["pagado"])

        fila = {
            "id": j.id,
            "fecha": j.fecha,
            "fecha_larga": fecha_larga(j.fecha),
            "hipodromo": j.hipodromo_nombre,
            "estado": j.estado,
            "pozo": float(j.pozo or 0),
            "moneda": j.moneda,
            "participantes": n["participantes"],
            "pollas": n["pollas"],
            "sin_confirmar": n["sin_confirmar"],
            "canceladas": n["canceladas"],
            "cobrado": n["cobrado"],
            "mis_pollas": mio["pollas"],
            "mi_mejor": mio["mejor"],
            "gane": gane,
            "ganadores": n["ganadores"],
            "limpiada": limpiada,
        }

        if usuario.es_admin and not limpiada:
            # El expediente: todo el que jugo esa jornada, con su jugada.
            fila["quienes"] = [
                {
                    "etiqueta": p.etiqueta,
                    "usuario": p.usuario.usuario,
                    "nombre_real": p.usuario.nombre_real,
                    "telefono": p.usuario.telefono,
                    "caballos": " · ".join(s.numero_caballo for s in p.selecciones),
                    "puntos": p.puntos,
                    "pago_estado": p.pago_estado,
                    "cancelada": p.estado != POLLA_ACTIVA,
                    "la_lleno_el_admin": p.llenada_por is not None,
                }
                for p in sorted(j.pollas, key=lambda p: (-p.puntos, p.usuario.usuario))
            ]

        lista.append(fila)

    if usuario.es_admin:
        resumen = [
            {"cifra": len(lista), "etq": "JORNADAS"},
            {"cifra": sum(x["pollas"] for x in lista), "etq": "POLLAS PAGADAS"},
            {"cifra": dinero.cifra(sum(x["cobrado"] for x in lista), 0), "etq": "COBRADO EN TOTAL"},
            # Repartido es lo que ya se pago a ganadores: solo de las
            # jornadas con resultados calculados, no de las que siguen en juego.
            {
                "cifra": dinero.cifra(
                    sum(x["pozo"] for x in lista if x["estado"] == "calculada"), 0
                ),
                "etq": "REPARTIDO EN MONTOS",
            },
        ]
    else:
        # Lo del jugador es un resumen, no un expediente: cuantas, cuantas
        # gano, cuanto se llevo. Y si gano mas de lo que puso, que se vea.
        balance = premio_total - pagado_total
        resumen = [
            {"cifra": jugadas_total, "etq": "POLLAS JUGADAS"},
            {"cifra": gane_cuantas, "etq": "GANADAS", "gana": gane_cuantas > 0},
            {"cifra": f"{premio_total:,.0f}", "etq": "COBRADO EN PREMIOS", "gana": premio_total > 0},
            {"cifra": f"{balance:+,.0f}", "etq": "BALANCE (PREMIOS - PAGADO)", "gana": balance > 0},
            {"cifra": puntos_total, "etq": "PUNTOS EN TOTAL"},
        ]

    hoy = hoy_oficial
    ayer = hoy - timedelta(days=1)
    atajos = [
        {"etq": "Hoy", "desde": hoy.isoformat(), "hasta": hoy.isoformat()},
        {"etq": "Ayer", "desde": ayer.isoformat(), "hasta": ayer.isoformat()},
        {"etq": "Todo", "desde": "", "hasta": ""},
        {
            "etq": "Este mes",
            "desde": hoy.replace(day=1).isoformat(),
            "hasta": hoy.isoformat(),
        },
        {
            "etq": "Mes pasado",
            "desde": (hoy.replace(day=1) - timedelta(days=1)).replace(day=1).isoformat(),
            "hasta": (hoy.replace(day=1) - timedelta(days=1)).isoformat(),
        },
        {
            "etq": "Últimos 3 meses",
            "desde": (hoy - timedelta(days=90)).isoformat(),
            "hasta": hoy.isoformat(),
        },
        {"etq": "Este año", "desde": hoy.replace(month=1, day=1).isoformat(), "hasta": hoy.isoformat()},
    ]

    return _pintar(
        peticion,
        "historial.html",
        usuario,
        jornadas=lista,
        resumen=resumen,
        desde=desde,
        hasta=hasta,
        atajos=atajos,
        pagina="historial",
    )
