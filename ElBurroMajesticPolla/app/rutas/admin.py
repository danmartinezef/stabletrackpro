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

Lo que no se confirma queda "POR CONFIRMAR". No se asume nada.
"""
from __future__ import annotations

import re

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app import notificaciones
from app.acceso import exigir_clave
from app.acceso import admin_actual
from app.config import VENTANA_PAGOS_MIN
from app.db import dame_db
from app.esquemas import AltaUsuario, BorrarPolla, ConfirmarPago, EditarUsuario
from app.jugadas import limite_utc
from app.horas import ahora_utc, texto, zona_valida
from app.modelos import (
    PAGO_POR_CONFIRMAR,
    SesionWeb,
    SolicitudClave,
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


def _pase_vivo(admin: Usuario) -> bool:
    """¿El administrador dijo «no me pidas la clave por una hora», y sigue?"""
    hasta = admin.pago_sin_clave_hasta
    return hasta is not None and hasta > ahora_utc()


def _arranque(jornada: Jornada):
    """Cuando larga la 1a de las 6. Es la hora de la que cuelga todo."""
    primera = next((c for c in jornada.carreras if c.orden == 1), None)
    return primera.hora_utc if primera else None


def _en_ventana(jornada: Jornada) -> bool:
    """¿Se puede confirmar un pago SIN la clave?

    Si hasta DIEZ MINUTOS DESPUES DE QUE LARGUE la primera carrera.

    La cuenta cuelga de la hora de ARRANQUE, no de la del cierre. Son cosas
    distintas desde que la polla se sella diez minutos antes de largar: el
    administrador sigue cobrando mientras la gente llega, y la carrera
    empieza con cobros a medio confirmar. Cortarle en el cierre seria
    pedirle la clave justo en el rato de mas trajin.

    Y ANTES ESTUVO PEOR: contaba desde que el administrador pulsaba
    «Cerrar». Como la polla se cierra sola, ese campo se quedaba vacio y la
    cuenta salia siempre en «ya paso»: pedia la clave para cada cobro desde
    el primer minuto, con la polla abierta y sin que hubiera corrido nada.
    """
    larga = _arranque(jornada)
    if larga is None:
        # Sin hora de la primera, la jornada ni se puede abrir; si acaso
        # esta abierta, que no estorbe.
        return jornada.estado == JORNADA_ABIERTA
    return ahora_utc() <= larga + timedelta(minutes=VENTANA_PAGOS_MIN)


def _por_cobrar(jornada: Jornada, admin: Usuario) -> list[dict]:
    """Lo que falta por cobrar, agrupado por persona y con el total.

    Es lo que hace falta para cobrar de verdad: a quien llamas, a que numero,
    cuantas pollas jugo y CUANTO SUMA. La cuota por polla sola no sirve si la
    persona metio tres.
    """
    por_persona: dict[int, dict] = {}
    for p in jornada.pollas:
        if p.estado != POLLA_ACTIVA or p.pago_estado == PAGO_PAGADO:
            continue
        ficha = por_persona.setdefault(
            p.usuario.id,
            {
                "id_usuario": p.usuario.id,
                "usuario": p.usuario.usuario,
                "nombre_real": p.usuario.nombre_real,
                "telefono": p.usuario.telefono,
                "pollas": [],
                "cuantas": 0,
                "total": 0.0,
            },
        )
        ficha["pollas"].append({"id": p.id, "etiqueta": p.etiqueta})
        ficha["cuantas"] += 1
        ficha["total"] = round(ficha["cuantas"] * float(jornada.cuota or 0), 2)

    return sorted(por_persona.values(), key=lambda f: f["usuario"].lower())


@ruta.post("/jornadas/{id_jornada}/cobrar-todo/{id_usuario}")
def confirmar_todo_de(
    id_jornada: int,
    id_usuario: int,
    datos: ConfirmarPago,
    clave: str | None = None,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Confirma de una vez TODAS las pollas que esa persona tiene pendientes.

    Porque asi es como se cobra: la persona paga el total de sus pollas de una
    transferencia, no una por una.
    """
    jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa jornada no existe")

    paso = _puerta_del_cobro(
        db, admin, jornada, clave, datos.no_pedir_por_una_hora
    )
    dentro = not paso["con_clave"]

    suyas = [
        p
        for p in jornada.pollas
        if p.id_usuario == id_usuario
        and p.estado == POLLA_ACTIVA
        and p.pago_estado != PAGO_PAGADO
    ]
    if not suyas:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Esa persona no tiene nada pendiente aqui"
        )

    for polla in suyas:
        polla.pago_estado = PAGO_PAGADO
        polla.pago_utc = ahora_utc()
        polla.pago_confirmado_por = admin.id
        db.add(
            MovimientoPago(
                id_polla=polla.id,
                estado=PAGO_PAGADO,
                monto=jornada.cuota,
                hecho_por=admin.id,
                con_clave=not dentro,
                nota=datos.nota or "Pago confirmado (todas sus pollas)",
            )
        )

    notificaciones.para(
        db,
        id_usuario,
        "pago_confirmado",
        f"Pago confirmado: {len(suyas)} polla{'' if len(suyas) == 1 else 's'}",
        "Ya estás en la tabla de participantes de "
        f"{jornada.hipodromo_nombre} {jornada.fecha}.",
        f"/jornada/{jornada.id}",
    )
    db.commit()
    return {
        "confirmadas": [p.etiqueta for p in suyas],
        "cuantas": len(suyas),
        "total": round(len(suyas) * float(jornada.cuota or 0), 2),
    }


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
    # La misma cuenta que hace `_en_ventana`, para que la pantalla diga la
    # hora de verdad: diez minutos despues de que largue la primera.
    larga = _arranque(jornada)
    hasta = larga + timedelta(minutes=VENTANA_PAGOS_MIN) if larga else None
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
        # Con el pase vivo la pantalla no la menciona siquiera: si la pidiera
        # y el servidor no la necesitara, el administrador la teclearia para
        # nada y pensaria que el pase no sirve.
        "pide_clave_para_confirmar": not ventana and not _pase_vivo(admin),
        "pase_vale_hasta": (
            texto(admin.pago_sin_clave_hasta, admin.zona_horaria)
            if _pase_vivo(admin)
            else ""
        ),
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
        # POR PERSONA, NO POR POLLA.
        #
        # A quien jugo tres pollas no se le cobra tres veces por separado: se
        # le cobra la cuota por cada una, de una sola vez, y se confirma todo
        # junto. Cobrar de a una es llamar tres veces a la misma persona.
        "por_cobrar": _por_cobrar(jornada, admin),
        "total_cobrado": sum(
            float(jornada.cuota or 0)
            for p in jornada.pollas
            if p.pago_estado == PAGO_PAGADO and p.estado == POLLA_ACTIVA
        ),
    }


PASE_DE_COBRO_MIN = 60


def _puerta_del_cobro(
    db: Session,
    admin: Usuario,
    jornada: Jornada,
    clave: str | None,
    quiere_pase: bool,
) -> dict:
    """Decide si este cobro necesita la clave, y da el pase si lo piden.

    TRES MANERAS DE PASAR, en este orden:

    1. DENTRO DE LA VENTANA (la polla abierta, y diez minutos mas). Ahi se
       esta cobrando en caliente, con la gente delante, y pedir la clave en
       cada uno solo estorba.

    2. CON EL PASE VIVO. El administrador dijo «no me la pidas por la
       proxima hora» y esa hora no ha pasado.

    3. CON LA CLAVE. Lo de siempre.

    EL PASE SOLO SE DA JUNTO A LA CLAVE BUENA. No se pide sin entrar: quien
    no sabe la clave no puede abrirse la puerta para la hora siguiente. Y
    dura una hora, no una noche, porque lo que se quiere evitar es teclearla
    treinta veces seguidas, no dejar la caja abierta.
    """
    if _en_ventana(jornada):
        return {"con_clave": False, "pase": "ventana"}

    ahora = ahora_utc()
    hasta = admin.pago_sin_clave_hasta
    if hasta is not None and hasta > ahora:
        return {"con_clave": False, "pase": "vivo", "vale_hasta": hasta}

    if not clave:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Pasaron los {VENTANA_PAGOS_MIN} minutos: manda tu clave en `clave` para confirmar",
        )
    exigir_clave(admin, clave)

    if quiere_pase:
        admin.pago_sin_clave_hasta = ahora + timedelta(minutes=PASE_DE_COBRO_MIN)
        db.flush()
        return {
            "con_clave": True,
            "pase": "recien dado",
            "vale_hasta": admin.pago_sin_clave_hasta,
        }
    return {"con_clave": True, "pase": "no"}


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
    paso = _puerta_del_cobro(
        db, admin, polla.jornada, clave, datos.no_pedir_por_una_hora
    )
    dentro = not paso["con_clave"]

    polla.pago_estado = PAGO_PAGADO
    polla.pago_utc = ahora_utc()
    polla.pago_confirmado_por = admin.id
    # Que el jugador se entere de que ya entro en la tabla: es lo que estaba
    # esperando desde que jugo.
    notificaciones.para(
        db,
        polla.id_usuario,
        "pago_confirmado",
        f"Pago confirmado: {polla.etiqueta}",
        "Ya estás en la tabla de participantes de "
        f"{polla.jornada.hipodromo_nombre} {polla.jornada.fecha}.",
        f"/jornada/{polla.jornada.id}",
    )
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
    return {
        "id": polla.id,
        "pago_estado": polla.pago_estado,
        "con_clave": paso["con_clave"],
        "pase": paso["pase"],
        "pase_vale_hasta": paso.get("vale_hasta"),
    }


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
    paso = _puerta_del_cobro(
        db, admin, polla.jornada, clave, datos.no_pedir_por_una_hora
    )
    dentro = not paso["con_clave"]

    polla.pago_estado = PAGO_POR_CONFIRMAR
    polla.pago_utc = None
    db.add(
        MovimientoPago(
            id_polla=polla.id,
            estado=PAGO_POR_CONFIRMAR,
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
    # Que el jugador sepa que se la borraron y que la puede volver a hacer:
    # casi siempre se borra porque el se equivoco y lo pidio.
    notificaciones.para(
        db,
        polla.id_usuario,
        "polla_borrada",
        f"Se borró tu polla {etiqueta}",
        "Puedes volver a hacerla mientras la polla esté abierta.",
        f"/jornada/{polla.jornada.id}",
    )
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
        # Las pollas de alguien son las que CUENTAN: activas y con el pago
        # confirmado. Las que están por confirmar no son suyas todavía —ni
        # salen en la tabla ni cobran—, así que sumarlas a su total es contar
        # algo que no existe.
        activas = [
            p
            for p in u.pollas
            if p.estado == POLLA_ACTIVA and p.pago_estado == PAGO_PAGADO
        ]
        debiendo = [
            p
            for p in u.pollas
            if p.estado == POLLA_ACTIVA and p.pago_estado != PAGO_PAGADO
        ]
        pidio = (
            db.query(SolicitudClave)
            .filter(
                SolicitudClave.id_usuario == u.id,
                SolicitudClave.atendida_utc.is_(None),
            )
            .first()
            is not None
        )
        salida.append(
            {
                "id": u.id,
                "usuario": u.usuario,
                "activada": bool(u.clave_hash),
                "codigo": u.codigo_activacion,
                "clave_olvidada": pidio,
                "nombre_real": u.nombre_real,
                "telefono": u.telefono,
                "pais": u.pais,
                "zona_horaria": u.zona_horaria,
                "es_admin": u.es_admin,
                "activo": u.activo,
                "victorias": u.victorias,
                "pollas": len(activas),
                "por_confirmar": len(debiendo),
                # CUANTO DEBE Y DONDE SE LE COBRA. Saber que alguien tiene
                # "2 por confirmar" no sirve de nada si desde ahi no se puede
                # ir a cobrarle: habia que acordarse de en que jornada fue.
                "debe": round(
                    sum(float(p.jornada.cuota or 0) for p in debiendo), 2
                ),
                "moneda": debiendo[0].jornada.moneda if debiendo else "",
                # La jornada mas vieja en la que debe: es la que apura.
                "cobrar_en": (
                    min(debiendo, key=lambda p: p.jornada.fecha).id_jornada
                    if debiendo
                    else None
                ),
            }
        )
    return salida


# Lo que se acepta como nombre de usuario. Letras y numeros sin acentos, y
# punto, guion y guion bajo. Nada de espacios: "Juan Perez" y "Juan  Perez" se
# ven iguales y no lo son.
FORMA_DEL_USUARIO = re.compile(r"^[A-Za-z0-9._-]{3,40}$")

# EL TELEFONO, CON SU CODIGO DE PAIS Y PEGADO: +573001234567. Sin el codigo
# no se sabe a que pais llamar, y con espacios cada uno lo escribia distinto.
FORMA_DEL_TELEFONO = re.compile(r"^\+\d{8,15}$")


def telefono_valido(crudo: str, obligatorio: bool = True) -> str:
    """El telefono tal cual se guarda, o un error que dice como escribirlo."""
    tel = (crudo or "").strip()
    if not tel and not obligatorio:
        return ""
    if any(c.isspace() for c in tel):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Escribe el teléfono sin espacios. Ejemplo: +573001234567",
        )
    if not FORMA_DEL_TELEFONO.match(tel):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Escribe el teléfono con el código del país delante. "
            "Ejemplo para Colombia: +573001234567",
        )
    return tel


def nombre_bien_escrito(crudo: str) -> str:
    """«CARLOS ramírez» -> «Carlos Ramírez». Como se escriba, se guarda igual."""
    return " ".join(
        "-".join(trozo.capitalize() for trozo in palabra.split("-"))
        for palabra in (crudo or "").split()
    )


def _nombre_de_usuario_valido(crudo: str, db: Session, menos: int | None = None) -> str:
    """Comprueba el nombre y devuelve el que se va a guardar.

    DOS REGLAS QUE PARECEN CONTRARIAS Y NO LO SON:

      al ENTRAR, el nombre distingue mayusculas: se compara tal cual se
      escribio, porque es parte de la credencial;

      al CREAR, no puede haber dos que solo se diferencien en mayusculas. Si
      existieran "Danny" y "danny", en la tabla de participantes y en la
      pantalla de cobros nadie sabria cual es cual, y cobrarle al equivocado
      es un lio que no se arregla con codigo.

    Lo mismo con los caracteres raros: se dejan fuera los que sirven para
    hacer pasar una cuenta por otra.
    """
    nombre = crudo.strip()
    if not FORMA_DEL_USUARIO.match(nombre):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "El usuario va de 3 a 40 letras o números, sin espacios ni acentos. "
            "Se permiten punto, guion y guion bajo.",
        )

    # `menos` es la cuenta que se esta editando: no choca consigo misma.
    parecidos = [
        u.usuario
        for u in db.query(Usuario).all()
        if u.usuario.casefold() == nombre.casefold() and u.id != menos
    ]
    if parecidos:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Ya existe «{parecidos[0]}», y «{nombre}» solo se diferencia en "
            f"mayúsculas. Ponle otro nombre: dos cuentas que se ven iguales "
            f"acaban en un cobro al equivocado.",
        )
    return nombre


@ruta.post("/usuarios", status_code=status.HTTP_201_CREATED)
def crear_usuario(
    datos: AltaUsuario,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Crea la cuenta de un jugador y devuelve una CLAVE PROVISIONAL.

    Ahora cada uno se hace su cuenta solo, asi que esto es para el que no
    puede o no quiere: el administrador se la crea y le pasa una clave
    provisional, que el cambia desde «Mi cuenta» cuando entre.

    Antes aqui salia un codigo de activacion. Se quitaron: eran un paso de
    mas y un cuello de botella -nadie jugaba hasta que el administrador
    estuviera disponible, y las pollas cierran a una hora fija.
    """
    from app.seguridad import cifrar_clave, codigo_nuevo

    nombre = _nombre_de_usuario_valido(datos.usuario, db)

    # Una clave provisional que se pueda dictar por telefono: las mismas
    # letras claras de siempre, sin las que se confunden.
    provisional = codigo_nuevo()

    nuevo = Usuario(
        usuario=nombre,
        nombre_real=nombre_bien_escrito(datos.nombre_real),
        telefono=telefono_valido(datos.telefono, obligatorio=False),
        pais=datos.pais.strip(),
        zona_horaria=zona_valida(datos.zona_horaria),
        clave_hash=cifrar_clave(provisional),
        codigo_activacion="",
        es_admin=False,
        activo=True,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return {
        "id": nuevo.id,
        "usuario": nuevo.usuario,
        "codigo_activacion": provisional,
        "aviso": (
            f"Pásale esta clave a {nuevo.nombre_real}. Con ella entra, y la "
            "cambia desde «Mi cuenta» cuando quiera."
        ),
    }


@ruta.post("/administradores", status_code=status.HTTP_201_CREATED)
def crear_administrador(
    datos: AltaUsuario,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Crea otro administrador, con una CLAVE PROVISIONAL que el cambia.

    Un administrador no juega, asi que esto no es un jugador con permisos: es
    otra cuenta distinta. Antes nacia sin clave y con un codigo de
    activacion; los codigos se quitaron y la cuenta quedaba sin manera de
    entrar. Ahora nace como las demas que crea el admin: con una provisional.
    """
    from app.seguridad import cifrar_clave, codigo_nuevo

    nombre = _nombre_de_usuario_valido(datos.usuario, db)
    provisional = codigo_nuevo()

    nuevo = Usuario(
        usuario=nombre,
        nombre_real=nombre_bien_escrito(datos.nombre_real),
        telefono=telefono_valido(datos.telefono, obligatorio=False),
        pais=datos.pais.strip(),
        zona_horaria=zona_valida(datos.zona_horaria),
        clave_hash=cifrar_clave(provisional),
        codigo_activacion="",
        es_admin=True,
        activo=True,
    )
    db.add(nuevo)
    db.commit()
    return {
        "id": nuevo.id,
        "usuario": nuevo.usuario,
        "codigo_activacion": provisional,
        "aviso": (
            f"Pásale esta clave a {nuevo.nombre_real}. Con ella entra, y la "
            "cambia desde «Mi cuenta»."
        ),
    }


@ruta.post("/usuarios/{id_usuario}/reiniciar-clave")
def reiniciar_clave(
    id_usuario: int,
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    """Se le olvido la clave: se le vacia y vuelve a entrar con su codigo.

    No se le inventa una clave nueva ni se le manda nada: la cuenta queda como
    el primer dia, pero SIN TOCARLE EL HISTORIAL. Sus pollas, sus puntos y sus
    victorias siguen donde estaban.
    """
    u = db.get(Usuario, id_usuario)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese usuario no existe")
    if u.es_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "La clave del administrador se cambia con herramientas/crear_admin.py",
        )

    from app.seguridad import cifrar_clave, codigo_nuevo

    # UNA CLAVE PROVISIONAL NUEVA CADA VEZ. La anterior ya anda dando
    # vueltas por WhatsApp o en la libreta de alguien, asi que reusarla
    # seria dejar una segunda llave de esa cuenta suelta para siempre.
    #
    # La cuenta NO se queda sin clave, como antes: se queda con esta, que
    # su dueño cambia desde «Mi cuenta». Dejarla vacia era lo que hacia
    # falta cuando existian los codigos de activacion, y ya no existen.
    provisional = codigo_nuevo()
    u.codigo_activacion = ""
    u.clave_hash = cifrar_clave(provisional)
    db.query(SesionWeb).filter(SesionWeb.id_usuario == u.id).delete()
    for s in (
        db.query(SolicitudClave)
        .filter(SolicitudClave.id_usuario == u.id, SolicitudClave.atendida_utc.is_(None))
        .all()
    ):
        s.atendida_utc = ahora_utc()
        s.atendida_por = admin.id
    db.commit()
    return {
        "usuario": u.usuario,
        "codigo_activacion": provisional,
        "aviso": (
            f"Pásale esta clave provisional a {u.nombre_real}. Con ella entra, y "
            "la cambia desde «Mi cuenta»."
        ),
    }


@ruta.get("/claves-olvidadas")
def claves_olvidadas(
    db: Session = Depends(dame_db),
    admin: Usuario = Depends(admin_actual),
):
    pendientes = (
        db.query(SolicitudClave)
        .filter(SolicitudClave.atendida_utc.is_(None))
        .order_by(SolicitudClave.id.desc())
        .all()
    )
    return [
        {
            "id": s.id,
            "id_usuario": s.id_usuario,
            "usuario": s.usuario.usuario,
            "nombre_real": s.usuario.nombre_real,
            "telefono": s.usuario.telefono,
            "pedida": texto(s.pedida_utc, admin.zona_horaria),
        }
        for s in pendientes
    ]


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

    u.nombre_real = nombre_bien_escrito(datos.nombre_real)
    u.telefono = telefono_valido(datos.telefono, obligatorio=False)
    u.pais = datos.pais.strip()
    u.zona_horaria = zona_valida(datos.zona_horaria)
    u.activo = datos.activo
    db.commit()
    return {"id": u.id, "usuario": u.usuario}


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
