# -*- coding: utf-8 -*-
"""ENTRAR, ACTIVAR LA CUENTA Y CAMBIAR LA CLAVE.

AQUI NADIE SE REGISTRA SOLO. Las cuentas las crea el administrador, porque
esta polla es entre gente conocida: si cualquiera pudiera registrarse, Danny
tendria que andar adivinando quien es cada usuario nuevo antes de cobrarle.

El camino es este, y no tiene vuelta:

    1. El admin crea la cuenta con los datos de la persona y recibe un
       CODIGO DE ACTIVACION.
    2. La persona entra la primera vez con ese codigo y escribe SU clave,
       dos veces para no equivocarse.
    3. De ahi en adelante entra con usuario y clave, y lo unico que puede
       cambiar de su cuenta es la clave —poniendo la anterior—. El resto de
       sus datos los corrige el administrador.
    4. Si la olvida, pulsa «se me olvidó» y el admin le vacia la clave. Vuelve
       a entrar con EL MISMO codigo de siempre y escribe una nueva. La cuenta
       no se rehace: sus pollas, sus puntos y sus victorias siguen ahi.

Nadie, ni el administrador, conoce la clave de nadie: solo se guarda el hash.
"""
from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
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
from app.esquemas import (
    Activar,
    CambiarClave,
    Entrada,
    MisDatos,
    OlvideLaClave,
    SalidaUsuario,
)
from app.modelos import SesionWeb, SolicitudClave, Usuario
from app.seguridad import cifrar_clave, clave_correcta

ruta = APIRouter(prefix="/api", tags=["acceso"])


def _poner_cookie(respuesta: Response, ficha: str) -> None:
    respuesta.set_cookie(
        COOKIE,
        ficha,
        httponly=True,
        samesite="lax",
        max_age=DIAS_DE_SESION * 24 * 3600,
        # En el VPS, detras de HTTPS, esto pasa a True. En local no, o la
        # cookie no viaja y nadie puede entrar durante las pruebas.
        secure=False,
    )


@ruta.post("/entrar", response_model=SalidaUsuario)
def entrar(datos: Entrada, respuesta: Response, db: Session = Depends(dame_db)):
    usuario = quien_entra(db, datos.usuario, datos.clave)
    if usuario is None:
        # Si la cuenta existe pero esta sin activar, decirlo ayuda y no delata
        # nada: el codigo lo tiene esa persona, no quien esta probando claves.
        sin_activar = (
            db.query(Usuario)
            .filter(Usuario.usuario == datos.usuario.strip(), Usuario.clave_hash == "")
            .one_or_none()
        )
        if sin_activar is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Esa cuenta todavía no está activada. Entra con el código de "
                "activación que te dio el administrador y escribe tu clave.",
            )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o clave incorrectos")

    _poner_cookie(respuesta, abrir_sesion(db, usuario))
    return usuario


@ruta.post("/activar", response_model=SalidaUsuario)
def activar(datos: Activar, respuesta: Response, db: Session = Depends(dame_db)):
    """La primera entrada: con el código, la persona escribe su clave.

    Sirve tambien cuando el admin le reinicia la clave a alguien que la
    olvido: el codigo es el mismo de siempre y la cuenta sigue siendo la suya,
    con todo su historial.
    """
    if datos.clave != datos.clave_otra_vez:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Las dos claves no son iguales. Escríbelas de nuevo."
        )
    if len(datos.clave) < 4:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "La clave es muy corta: ponle 4 o más."
        )

    codigo = datos.codigo.strip().upper()
    usuario = (
        db.query(Usuario)
        .filter(Usuario.codigo_activacion == codigo, Usuario.activo.is_(True))
        .one_or_none()
    )
    if usuario is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Ese código no es de ninguna cuenta. Pídeselo al administrador.",
        )
    if usuario.clave_hash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Esa cuenta ya tiene clave. Entra con tu usuario y tu clave; si la "
            "olvidaste, pulsa «se me olvidó mi clave».",
        )

    usuario.clave_hash = cifrar_clave(datos.clave)
    # Lo que estuviera pedido queda atendido: ya entro.
    for s in (
        db.query(SolicitudClave)
        .filter(SolicitudClave.id_usuario == usuario.id, SolicitudClave.atendida_utc.is_(None))
        .all()
    ):
        s.atendida_utc = usuario.creado_utc  # marca de atendida; el admin ya actuo
    db.commit()

    _poner_cookie(respuesta, abrir_sesion(db, usuario))
    return usuario


@ruta.post("/mi-clave")
def cambiar_mi_clave(
    datos: CambiarClave,
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Cambiar la propia clave. Hay que poner la anterior.

    Se pide la anterior aunque la sesion ya este abierta: si alguien deja el
    telefono desbloqueado encima de la mesa, que no pueda cambiarle la clave a
    su dueño en dos toques y dejarlo fuera.
    """
    if not clave_correcta(datos.actual, usuario.clave_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "La clave actual no es correcta")
    if datos.nueva != datos.nueva_otra_vez:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Las dos claves nuevas no son iguales"
        )
    if len(datos.nueva) < 4:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La clave es muy corta: ponle 4 o más")

    usuario.clave_hash = cifrar_clave(datos.nueva)
    # Se cierran las demas sesiones: si la cambio porque alguien se la sabia,
    # dejarle la sesion abierta al otro no arregla nada.
    db.query(SesionWeb).filter(SesionWeb.id_usuario == usuario.id).delete()
    db.commit()
    return {"cambiada": True, "aviso": "Tienes que entrar otra vez con tu clave nueva."}


@ruta.post("/olvide-mi-clave")
def olvide_mi_clave(datos: OlvideLaClave, db: Session = Depends(dame_db)):
    """Le pide al administrador que reinicie la clave.

    Contesta lo mismo exista o no el usuario: si dijera "ese usuario no
    existe", cualquiera podria averiguar quien juega probando nombres.
    """
    usuario = (
        db.query(Usuario).filter(Usuario.usuario == datos.usuario.strip()).one_or_none()
    )
    if usuario is not None:
        ya_pedida = (
            db.query(SolicitudClave)
            .filter(
                SolicitudClave.id_usuario == usuario.id,
                SolicitudClave.atendida_utc.is_(None),
            )
            .first()
        )
        if ya_pedida is None:
            db.add(SolicitudClave(id_usuario=usuario.id))
            db.commit()
            from app import avisos

            avisos.clave_olvidada(usuario.id)

    return {
        "pedido": True,
        "aviso": (
            "Listo. El administrador lo va a reiniciar y te avisa; después "
            "entras con el mismo código de activación de la primera vez."
        ),
    }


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


# ── La campana ──────────────────────────────────────────────────────────────


@ruta.get("/notificaciones")
def mis_notificaciones(
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    from app import notificaciones
    from app.horas import texto as hora_texto

    return {
        "sin_leer": notificaciones.sin_leer(db, usuario.id),
        "lista": [
            {
                "id": n.id,
                "clase": n.clase,
                "titulo": n.titulo,
                "texto": n.texto,
                "enlace": n.enlace,
                "leida": n.leida,
                "cuando": hora_texto(n.creada_utc, usuario.zona_horaria),
            }
            for n in notificaciones.ultimas(db, usuario.id)
        ],
    }


@ruta.post("/notificaciones/leidas")
def marcar_leidas(
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    from app import notificaciones

    return {"leidas": notificaciones.marcar_leidas(db, usuario.id)}


@ruta.put("/mis-datos", response_model=SalidaUsuario)
def cambiar_mis_datos(
    datos: MisDatos,
    db: Session = Depends(dame_db),
    usuario: Usuario = Depends(usuario_actual),
):
    """Corregir los datos de uno mismo.

    SOLO EL ADMINISTRADOR. A un jugador se los corrige el admin, y es a
    proposito: el telefono y el nombre son con lo que se le cobra y se le
    paga, y si cada quien pudiera cambiarlos a media jornada el cuadre se
    vuelve un juego de adivinanzas. El administrador no tiene a nadie encima,
    asi que los suyos los arregla el mismo.

    El NOMBRE DE USUARIO no se toca nunca: es con lo que se entra y con lo que
    se sale en la tabla.
    """
    if not usuario.es_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Tus datos los corrige el administrador. Tú puedes cambiar tu clave.",
        )

    from app.horas import zona_valida

    usuario.nombre_real = datos.nombre_real.strip()
    usuario.telefono = datos.telefono.strip()
    usuario.pais = datos.pais.strip()
    usuario.zona_horaria = zona_valida(datos.zona_horaria)
    db.commit()
    return usuario
