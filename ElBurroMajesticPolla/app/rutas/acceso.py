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

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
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
from app import intentos
from app.config import CLAVE_GENERICA, COOKIE_SEGURA
from app.db import dame_db
from app import avisos
from app.horas import zona_valida
from app.esquemas import (
    PrimeraClave,
    Registro,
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
        # En el VPS, detras de HTTPS, va en True. En local no, o la cookie no
        # viaja y nadie puede entrar durante las pruebas (ver config).
        secure=COOKIE_SEGURA,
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

    # LA PRIMERA VEZ DE UNA CUENTA QUE CREO EL ADMINISTRADOR: nace sin
    # clave, y se entra con el usuario y la clave generica. No abre la
    # sesion: contesta que hay que poner la clave, y la pantalla la pide.
    nueva = _sin_clave(db, datos.usuario)
    if nueva is not None and datos.clave.strip() == CLAVE_GENERICA:
        intentos.acerto(datos.usuario, de_donde)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "hay_que_poner_clave": True,
                "usuario": nueva.usuario,
                "nombre_real": nueva.nombre_real,
            },
        )

    intentos.fallo(datos.usuario, de_donde)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o clave incorrectos")




def _sin_clave(db: Session, escrito: str) -> Usuario | None:
    """La cuenta de JUGADOR activa y SIN CLAVE con ese usuario, sin mirar
    mayusculas. Nunca la de un administrador: esas no se abren con 1234."""
    buscado = (escrito or "").strip().casefold()
    return next(
        (
            u
            for u in db.query(Usuario)
            .filter(
                Usuario.clave_hash == "",
                Usuario.activo.is_(True),
                Usuario.es_admin.is_(False),
            )
            .all()
            if u.usuario.casefold() == buscado
        ),
        None,
    )


@ruta.post("/primera-clave", response_model=SalidaUsuario)
def primera_clave(datos: PrimeraClave, respuesta: Response, db: Session = Depends(dame_db)):
    """Pone la clave de una cuenta que creo el administrador, y entra.

    Sin pedir la vieja: no hay vieja, solo la generica con la que entro.
    Solo sirve mientras la cuenta no tenga clave; despues, esta puerta ya
    no abre nada.
    """
    if datos.clave != datos.clave_otra_vez:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Las dos claves no son iguales. Escríbelas de nuevo.",
        )
    if datos.clave.strip() != datos.clave:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "La clave no puede empezar ni terminar con un espacio: se pierde al copiarla.",
        )
    if datos.clave.strip() == CLAVE_GENERICA:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Pon una clave tuya, no la de la primera vez."
        )
    persona = _sin_clave(db, datos.usuario)
    if persona is None or datos.generica.strip() != CLAVE_GENERICA:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o clave incorrectos")

    persona.clave_hash = cifrar_clave(datos.clave)
    db.commit()
    _poner_cookie(respuesta, abrir_sesion(db, persona))
    return persona


@ruta.post("/registro", response_model=SalidaUsuario, status_code=status.HTTP_201_CREATED)
def registro(
    datos: Registro,
    respuesta: Response,
    luego: BackgroundTasks,
    db: Session = Depends(dame_db),
):
    """CADA UNO SE CREA SU CUENTA. Nombre, telefono, usuario y clave.

    Antes la creaba el administrador y mandaba un codigo por WhatsApp. Eso
    era un cuello de botella: nadie podia jugar hasta que el estuviera
    disponible, y las pollas cierran a una hora fija.

    Abrir esto NO abre la polla. Cualquiera puede hacerse una cuenta, pero
    para entrar en la tabla y cobrar hace falta que el administrador le
    confirme el pago, y eso no lo toca nadie mas. Una cuenta de mas sin
    pagar no estorba a nadie: no sale en la hoja ni cuenta para el monto.

    Al terminar queda dentro, sin tener que escribir otra vez lo mismo.
    """
    from app.rutas.admin import _nombre_de_usuario_valido, nombre_bien_escrito, telefono_valido

    if datos.clave != datos.clave_otra_vez:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Las dos claves no son iguales. Escribelas de nuevo.",
        )
    if datos.clave.strip() != datos.clave:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "La clave no puede empezar ni terminar con un espacio: se pierde al copiarla.",
        )

    # NOMBRE Y APELLIDO, LOS DOS: sin apellido, en la tabla de cobros dos
    # «Carlos» no se distinguen. Vale lo mismo si vienen en sus dos casillas
    # o juntos en `nombre_real`.
    completo = (
        f"{datos.nombre.strip()} {datos.apellido.strip()}"
        if datos.nombre.strip() or datos.apellido.strip()
        else datos.nombre_real
    )
    if len(completo.split()) < 2 or len(completo.strip()) < 3:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Escribe tu nombre y tu apellido."
        )

    # LA MISMA REGLA QUE CUANDO LA CREA EL ADMINISTRADOR: una sola, en un
    # solo sitio. Antes cada puerta tenia la suya y no coincidian.
    nombre = _nombre_de_usuario_valido(datos.usuario, db)

    persona = Usuario(
        usuario=nombre,
        nombre_real=nombre_bien_escrito(completo),
        telefono=telefono_valido(datos.telefono),
        pais="",
        zona_horaria=zona_valida(datos.zona_horaria),
        clave_hash=cifrar_clave(datos.clave),
        codigo_activacion="",
        es_admin=False,
        activo=True,
    )
    db.add(persona)
    # DOS ENVIOS A LA VEZ. Paso de verdad: tocaron «Crear mi cuenta» tres
    # veces seguidas, las tres pasaron la comprobacion de arriba antes de que
    # la primera se guardara, y las otras dos chocaron con la base y salieron
    # como error 500. Ahora el choque se contesta como lo que es.
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Ya hay alguien con el usuario «{nombre}». Si es tuya, entra con tu clave.",
        )
    db.refresh(persona)

    _poner_cookie(respuesta, abrir_sesion(db, persona))
    # El aviso al administrador va DESPUES de contestar: esperar a Telegram
    # era lo que hacia tardar el boton, y por eso lo tocaban otra vez.
    luego.add_task(avisos.cuenta_nueva, persona.id)
    return persona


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
            "Listo. El administrador te va a dar una CLAVE PROVISIONAL. "
            "Entras con tu usuario y esa clave, y la cambias desde «Mi "
            "cuenta». No pierdes nada de tu historial."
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
    from app.rutas.admin import _nombre_de_usuario_valido, nombre_bien_escrito, telefono_valido

    nuevo = (datos.usuario or "").strip()
    if nuevo and nuevo != usuario.usuario:
        # Las mismas reglas que al crear: letras y numeros, y que no choque
        # con otra cuenta ni siquiera en mayusculas.
        usuario.usuario = _nombre_de_usuario_valido(nuevo, db, menos=usuario.id)

    usuario.nombre_real = nombre_bien_escrito(datos.nombre_real)
    usuario.telefono = telefono_valido(datos.telefono, obligatorio=False)
    usuario.pais = datos.pais.strip()
    usuario.zona_horaria = zona_valida(datos.zona_horaria)
    db.commit()
    return usuario
