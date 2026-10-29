# -*- coding: utf-8 -*-
"""ENTRAR, ACTIVAR LA CUENTA Y CAMBIAR LA CLAVE.

AQUI NADIE SE REGISTRA SOLO. Las cuentas las crea el administrador, porque
esta polla es entre gente conocida: si cualquiera pudiera registrarse, Danny
tendria que andar adivinando quien es cada usuario nuevo antes de cobrarle.

El camino es este, y no tiene vuelta:

    1. El admin crea la cuenta con los datos de la persona y recibe un
       CODIGO DE UN SOLO USO.
    2. La persona entra la primera vez con su usuario y ese codigo EN LUGAR
       DE LA CLAVE. El sistema lo reconoce, le enseña sus datos para que los
       confirme y le pide su clave, dos veces para no equivocarse. Ahi el
       codigo se gasta y se guarda otro.
    3. De ahi en adelante entra con usuario y clave, y lo unico que puede
       cambiar de su cuenta es la clave —poniendo la anterior—. El resto de
       sus datos los corrige el administrador.
    4. Si la olvida, pulsa «se me olvidó» y el admin le vacia la clave: sale
       un CODIGO NUEVO. Entra con ese y escribe otra clave, igual que la
       primera vez. La cuenta no se rehace: sus pollas, sus puntos y sus
       victorias siguen ahi.

Hay UNA SOLA PUERTA: usuario y clave. No hay pantalla de «es mi primera vez»,
porque obligaba a saber de antemano en cual de las dos estaba uno.

Nadie, ni el administrador, conoce la clave de nadie: solo se guarda el hash.
"""
from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.acceso import (
    COOKIE,
    DIAS_DE_SESION,
    abrir_sesion,
    cerrar_sesion,
    quien_entra,
    usuario_actual,
)
from app import intentos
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
from app.horas import ahora_utc
from app.seguridad import (
    cifrar_clave,
    clave_correcta,
    codigo_nuevo,
    iguales,
    perder_el_tiempo,
)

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
def entrar(
    datos: Entrada,
    peticion: Request,
    respuesta: Response,
    db: Session = Depends(dame_db),
):
    """UNA SOLA PUERTA: usuario y clave.

    No hay "es mi primera vez" ni ningun otro camino. La primera vez, la
    clave que escribe la persona es el CODIGO DE UN SOLO USO que le dio el
    administrador; el sistema lo reconoce, le enseña sus datos para que los
    confirme y le pide poner su clave. De ahi en adelante entra igual, con lo
    que puso.

    Que haya un solo formulario no es solo comodidad: con dos, la persona
    tenia que saber de antemano en cual de los dos estaba, y equivocarse de
    pestaña daba un error que no explicaba nada.
    """
    # YA NO SE CIERRA LA PUERTA POR FALLAR LA CLAVE.
    #
    # Lo tuvo: al quinto intento la cuenta quedaba cerrada diez minutos. En
    # un grupo de conocidos eso estorba mas de lo que protege —el que se
    # equivoca tres veces es el dueño de la cuenta, no un ladron— y el
    # castigo caia justo cuando la persona ya estaba nerviosa por entrar
    # antes de que cerrara la polla.
    #
    # Lo que SI se queda es la cuenta de los fallos, porque no molesta a
    # nadie y deja rastro en el registro de quien estuvo probando.
    de_donde = peticion.client.host if peticion.client else "?"

    usuario = quien_entra(db, datos.usuario, datos.clave)
    if usuario is not None:
        intentos.acerto(datos.usuario, de_donde)
        _poner_cookie(respuesta, abrir_sesion(db, usuario))
        return usuario

    # ¿Sera la primera vez? Hace falta el usuario Y su codigo; ni el codigo
    # suelto ni el usuario suelto sirven de nada.
    # Sin mirar mayusculas, por lo mismo que al entrar: el teclado del
    # telefono pone mayuscula a la primera letra y la cuenta no aparecia.
    buscado = datos.usuario.strip().casefold()
    sin_activar = next(
        (
            u
            for u in db.query(Usuario)
            .filter(Usuario.clave_hash == "", Usuario.activo.is_(True))
            .all()
            if u.usuario.casefold() == buscado
        ),
        None,
    )
    if sin_activar is not None and sin_activar.codigo_activacion:
        # El codigo se compara sin mirar mayusculas a proposito: se dicta por
        # telefono o se copia de un mensaje, y no esta hecho para recordarse.
        # La CLAVE, en cambio, se compara tal cual se escribio.
        if iguales(
            sin_activar.codigo_activacion.strip().upper(), datos.clave.strip().upper()
        ):
            intentos.acerto(datos.usuario, de_donde)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail={
                    "hay_que_activar": True,
                    "usuario": sin_activar.usuario,
                    "nombre_real": sin_activar.nombre_real,
                    "telefono": sin_activar.telefono,
                    "pais": sin_activar.pais,
                },
            )

    # Todo lo demas es el MISMO error, siempre. Que el usuario no exista, que
    # la clave este mal, que la cuenta este inhabilitada o que el codigo no
    # sea el suyo: si cada caso dijera algo distinto, probando nombres se
    # averiguaria quien juega en esta polla.
    # QUE QUEDE ESCRITO QUE FALLO, Y CON QUE.
    #
    # NUNCA la clave, ni entera ni en trozos: en el registro de un servidor
    # la lee cualquiera que entre a mirar por que algo no arranca. Lo que si
    # queda es el nombre tal como llego y CUANTAS LETRAS traia la clave, que
    # es lo que hace falta para distinguir los tres fallos de siempre y que
    # no se pueden distinguir de otra forma:
    #
    #   el nombre venia con mayuscula del teclado del telefono,
    #   la clave se pego con un espacio detras,
    #   o la clave se pego a medias.
    #
    # Sin esto, "usuario o clave incorrectos" es todo lo que hay, y se acaba
    # adivinando por mensajes de ida y vuelta.
    print(
        f"ENTRADA FALLIDA · usuario recibido: {datos.usuario!r} "
        f"· letras de la clave: {len(datos.clave)} "
        f"· desde: {de_donde}",
        flush=True,
    )
    intentos.fallo(datos.usuario, de_donde)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o clave incorrectos")


@ruta.post("/activar", response_model=SalidaUsuario)
def activar(datos: Activar, respuesta: Response, db: Session = Depends(dame_db)):
    """El segundo paso de la primera entrada: confirmar y poner la clave.

    Sirve tambien cuando el admin le reinicia la clave a alguien que la
    olvido: el codigo es el mismo de siempre y la cuenta sigue siendo la
    suya, con todo su historial —sus pollas, sus puntos y sus victorias—.
    """
    if datos.clave != datos.clave_otra_vez:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Las dos claves no son iguales. Escríbelas de nuevo."
        )
    if datos.clave.strip() != datos.clave:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "La clave no puede empezar ni terminar con un espacio: se pierde al copiarla.",
        )

    nombre = datos.usuario.strip()
    codigo = datos.codigo.strip().upper()
    usuario = next(
        (
            u
            for u in db.query(Usuario).filter(Usuario.activo.is_(True)).all()
            if u.usuario.casefold() == nombre.casefold()
        ),
        None,
    )
    # El mismo error para todo: codigo que no es, usuario que no existe,
    # cuenta que ya tiene clave. No se dice cual de las tres.
    malo = HTTPException(
        status.HTTP_403_FORBIDDEN,
        "Ese código no sirve para esa cuenta. Pídele al administrador que te lo dé otra vez.",
    )
    if usuario is None:
        perder_el_tiempo(datos.clave)
        raise malo
    if usuario.clave_hash:
        raise malo
    if not usuario.codigo_activacion or not iguales(
        usuario.codigo_activacion.strip().upper(), codigo
    ):
        raise malo

    # LA CLAVE DISTINGUE MAYUSCULAS, porque se guarda tal cual: lo que se
    # cifra son los bytes que escribio su dueño.
    usuario.clave_hash = cifrar_clave(datos.clave)
    # EL CODIGO ERA DE UN SOLO USO, y se gasta aqui. Si mañana esta persona
    # olvida la clave, el administrador le genera uno nuevo: dejar el viejo
    # vivo seria dejar una segunda llave dando vueltas por WhatsApp.
    usuario.codigo_activacion = codigo_nuevo()
    # Lo que estuviera pedido queda atendido: ya entro.
    for s in (
        db.query(SolicitudClave)
        .filter(SolicitudClave.id_usuario == usuario.id, SolicitudClave.atendida_utc.is_(None))
        .all()
    ):
        s.atendida_utc = ahora_utc()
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
            "Listo. El administrador te va a dar un CÓDIGO NUEVO. Entras con "
            "tu usuario y ese código en lugar de la clave, y ahí mismo pones "
            "una clave nueva. No pierdes nada de tu historial."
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

    EL NOMBRE DE USUARIO: el administrador SI se lo puede cambiar. A un
    jugador no se le cambia nunca, porque el suyo es la identidad de todas
    sus pollas viejas y cambiarlo se las cambia a todas. El admin no juega,
    asi que el suyo no identifica ninguna jugada; es solo con lo que entra.
    """
    if not usuario.es_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Tus datos los corrige el administrador. Tú puedes cambiar tu clave.",
        )

    from app.horas import zona_valida
    from app.rutas.admin import _nombre_de_usuario_valido

    nuevo = (datos.usuario or "").strip()
    if nuevo and nuevo != usuario.usuario:
        # Las mismas reglas que al crear: letras y numeros, y que no choque
        # con otra cuenta ni siquiera en mayusculas.
        usuario.usuario = _nombre_de_usuario_valido(nuevo, db, menos=usuario.id)

    usuario.nombre_real = datos.nombre_real.strip()
    usuario.telefono = datos.telefono.strip()
    usuario.pais = datos.pais.strip()
    usuario.zona_horaria = zona_valida(datos.zona_horaria)
    db.commit()
    return usuario
