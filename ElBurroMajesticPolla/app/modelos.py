# -*- coding: utf-8 -*-
"""LAS TABLAS. Lo que el sistema recuerda cuando se apaga la maquina.

Tres cosas estan puestas a proposito y conviene no deshacerlas:

1. TODA hora es UTC. Las columnas se llaman `_utc` para que no haya duda. La
   hora oficial y la del hipodromo son vistas, no datos.

2. UNA POLLA SELLADA NO SE TOCA. Por eso la seleccion guarda tambien el NOMBRE
   del caballo, no solo su numero: si manana el programa cambia o el caballo se
   retira, el papel sigue diciendo lo que el jugador jugo. El puntaje se
   recalcula; la jugada, nunca.

3. La FIRMA de la polla (las 6 selecciones, en orden, hechas un hash) se guarda
   en una columna con indice unico por jornada. La duplicidad no la cuida el
   codigo con un condicional: la cuida la base de datos. Dos jugadores pulsando
   "guardar" en el mismo segundo no pueden colarse.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import CUOTA_POLLA
from app.db import Base
from app.horas import ahora_utc

# -- Estados, escritos una sola vez ------------------------------------------
JORNADA_BORRADOR = "borrador"
JORNADA_ABIERTA = "abierta"
JORNADA_CERRADA = "cerrada"
JORNADA_CALCULADA = "calculada"
JORNADA_CANCELADA = "cancelada"

CARRERA_PROGRAMADA = "programada"
CARRERA_CORRIDA = "corrida"
CARRERA_CANCELADA = "cancelada"

POLLA_ACTIVA = "activa"
POLLA_CANCELADA = "cancelada"

# "POR CONFIRMAR" y no "POR CONFIRMAR": casi siempre la plata YA la mandaron y lo
# que falta es que el administrador la vea. Poner "POR CONFIRMAR" al lado del
# nombre de alguien que acaba de transferir es acusarlo de algo que no hizo.
PAGO_POR_CONFIRMAR = "POR CONFIRMAR"
PAGO_PAGADO = "PAGADO"
PAGO_REEMBOLSADO = "REEMBOLSADO"


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    nombre_real: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str] = mapped_column(String(40), default="")
    pais: Mapped[str] = mapped_column(String(60), default="")
    zona_horaria: Mapped[str] = mapped_column(String(60), default="America/Caracas")
    # LA CLAVE LA PONE SU DUEÑO, NO EL ADMINISTRADOR.
    #
    # El admin crea la cuenta y entrega un CODIGO DE ACTIVACION; con ese codigo
    # la persona entra la primera vez y escribe su clave, dos veces. Mientras
    # `clave_hash` este vacio, la cuenta esta sin activar y el codigo sirve.
    #
    # Asi nadie —ni Danny— conoce la clave de nadie. Y cuando alguien la
    # olvida, el admin no se la inventa: le vacia la clave y sale un CODIGO
    # NUEVO, con el que esa persona entra y escribe otra. La cuenta no se
    # rehace, asi que el historial, las victorias y las pollas se quedan.
    #
    # El codigo es DE UN SOLO USO: se gasta al activar la cuenta y se guarda
    # otro en su lugar. El anterior ya anda dando vueltas por WhatsApp, y
    # dejarlo vivo seria dejar una segunda llave de esa cuenta para siempre.
    clave_hash: Mapped[str] = mapped_column(String(200), default="")
    codigo_activacion: Mapped[str] = mapped_column(String(16), default="", index=True)
    # EL PASE DE COBRO. Confirmar un pago pide la clave, y en una noche de
    # treinta pollas eso son treinta veces la misma clave. Marcando «no me
    # la pidas por la proxima hora» se guarda aqui hasta cuando vale.
    # Vacio = pidesela siempre.
    pago_sin_clave_hasta: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    es_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    # Victorias historicas. Un empate suma +1 a CADA ganador (regla del pozo).
    victorias: Mapped[int] = mapped_column(Integer, default=0)
    telegram_id: Mapped[str] = mapped_column(String(40), default="")
    creado_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)

    pollas: Mapped[list["Polla"]] = relationship(
        back_populates="usuario", foreign_keys="Polla.id_usuario"
    )


class SesionWeb(Base):
    __tablename__ = "sesiones"

    ficha: Mapped[str] = mapped_column(String(64), primary_key=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    creada_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    expira_utc: Mapped[datetime] = mapped_column(DateTime)

    usuario: Mapped[Usuario] = relationship()


class Jornada(Base):
    """Un dia de polla: un solo hipodromo, sus ultimas 6 carreras, un pozo."""

    __tablename__ = "jornadas"
    __table_args__ = (
        UniqueConstraint("fecha", "hipodromo_codigo", name="una_jornada_por_pista_y_dia"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    fecha: Mapped[str] = mapped_column(String(10), index=True)  # YYYY-MM-DD del hipodromo
    hipodromo_codigo: Mapped[str] = mapped_column(String(12))
    hipodromo_nombre: Mapped[str] = mapped_column(String(120))
    pais: Mapped[str] = mapped_column(String(60), default="USA")
    zona_horaria: Mapped[str] = mapped_column(String(60), default="America/New_York")
    zona_origen: Mapped[str] = mapped_column(String(20), default="defecto")

    # El pozo lo pone el admin a mano; la cuota es fija (config.CUOTA_POLLA).
    pozo: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    cuota: Mapped[float] = mapped_column(Numeric(12, 2), default=CUOTA_POLLA)
    moneda: Mapped[str] = mapped_column(String(8), default="USD")

    estado: Mapped[str] = mapped_column(String(20), default=JORNADA_BORRADOR)
    # Salida de la 1a de las 6: es la hora de cierre. La gracia se suma aparte.
    cierre_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    gracia_min: Mapped[int] = mapped_column(Integer, default=0)
    # Minutos antes de la 1a en que cierra; 0 = al arrancar la 1a de verdad.
    # Vacio en las jornadas de antes: vale lo de config (CIERRE_ANTES_MIN).
    cierre_antes_min: Mapped[int | None] = mapped_column(Integer, nullable=True)

    nota: Mapped[str] = mapped_column(Text, default="")
    creada_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    cerrada_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    calculada_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Cuando se le borro el detalle del servidor (a los 30 dias, ver
    # `limpieza.py`). Desde ahi el historial sale de `resumenes_jornada`.
    limpiada_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    carreras: Mapped[list["Carrera"]] = relationship(
        back_populates="jornada", cascade="all, delete-orphan", order_by="Carrera.orden"
    )
    pollas: Mapped[list["Polla"]] = relationship(
        back_populates="jornada", cascade="all, delete-orphan"
    )


class Carrera(Base):
    """Una de las 6. `numero` es el del programa (10), `orden` el de la polla (1)."""

    __tablename__ = "carreras"
    __table_args__ = (
        UniqueConstraint("id_jornada", "orden", name="un_orden_por_jornada"),
        UniqueConstraint("id_jornada", "numero", name="un_numero_por_jornada"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_jornada: Mapped[int] = mapped_column(
        ForeignKey("jornadas.id", ondelete="CASCADE"), index=True
    )
    numero: Mapped[int] = mapped_column(Integer)
    orden: Mapped[int] = mapped_column(Integer)
    hora_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    distancia: Mapped[str] = mapped_column(String(40), default="")
    superficie: Mapped[str] = mapped_column(String(40), default="")
    estado: Mapped[str] = mapped_column(String(20), default=CARRERA_PROGRAMADA)
    # De donde salio, para poder volver a preguntarle al scraper por esta misma.
    id_origen: Mapped[int | None] = mapped_column(Integer, nullable=True)

    jornada: Mapped[Jornada] = relationship(back_populates="carreras")
    caballos: Mapped[list["Caballo"]] = relationship(
        back_populates="carrera", cascade="all, delete-orphan"
    )
    resultado: Mapped["Resultado"] = relationship(
        back_populates="carrera", cascade="all, delete-orphan", uselist=False
    )

    @property
    def etiqueta(self) -> str:
        """Carrera 10 (1ª de 6): que nadie tenga que adivinar de cual hablamos.

        Las dos numeraciones juntas y siempre en el mismo orden: primero la del
        programa del hipodromo, que es la que se canta en la pista, y entre
        parentesis la de la polla. Decir solo "la primera" ya costo discusiones
        en otros lados: la primera de la polla es la decima del programa.
        """
        return f"Carrera {self.numero} ({self.orden}ª de 6)"


class Caballo(Base):
    __tablename__ = "caballos"
    __table_args__ = (UniqueConstraint("id_carrera", "numero", name="un_numero_por_carrera"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_carrera: Mapped[int] = mapped_column(
        ForeignKey("carreras.id", ondelete="CASCADE"), index=True
    )
    numero: Mapped[str] = mapped_column(String(8))  # "1", "1A", "7B": texto, no entero
    nombre: Mapped[str] = mapped_column(String(120), default="")
    jinete: Mapped[str] = mapped_column(String(120), default="")
    entrenador: Mapped[str] = mapped_column(String(120), default="")
    # En vivo: lo que diga TVG. Un retirado vale 0 puntos, pero la jugada queda.
    retirado: Mapped[bool] = mapped_column(Boolean, default=False)
    retirado_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # LA CUOTA (odds) de la casa de apuestas, como se dice alla: «5-2», «4-1».
    # La pone el vigilante en cada vuelta; vacia hasta que TVG la publica.
    cuota: Mapped[str] = mapped_column(String(12), default="")

    carrera: Mapped[Carrera] = relationship(back_populates="caballos")


class Resultado(Base):
    """Quien llego donde. Los empates se guardan enteros, no se eligen.

    `puestos_json` es {"numero_caballo": puesto}. En un empate en la meta hay
    DOS primeros y el siguiente es TERCERO: {"1": 1, "5": 1, "2": 3}. Esa es la
    forma que ya usa StableTrackPro en `empates.py`, y copiarla aqui significa
    que los dos sistemas no se van a contradecir.
    """

    __tablename__ = "resultados"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_carrera: Mapped[int] = mapped_column(
        ForeignKey("carreras.id", ondelete="CASCADE"), unique=True, index=True
    )
    puestos_json: Mapped[str] = mapped_column(Text, default="{}")
    hubo_empate: Mapped[bool] = mapped_column(Boolean, default=False)
    fuente: Mapped[str] = mapped_column(String(40), default="manual")
    cargado_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)

    carrera: Mapped[Carrera] = relationship(back_populates="resultado")


class Polla(Base):
    """Una jugada. Un jugador puede tener varias; cada una con su numero."""

    __tablename__ = "pollas"
    __table_args__ = (
        # AQUI VIVIA «no hay dos pollas con los mismos seis caballos», y se
        # quito: ahora se puede repetir combinacion. Lo unico que queda es
        # que a cada jugador sus pollas le salgan numeradas 1, 2, 3...
        UniqueConstraint("id_jornada", "id_usuario", "indice", name="un_indice_por_jugador"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_jornada: Mapped[int] = mapped_column(
        ForeignKey("jornadas.id", ondelete="CASCADE"), index=True
    )
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    indice: Mapped[int] = mapped_column(Integer, default=1)  # "JuanPerez 1"
    estado: Mapped[str] = mapped_column(String(20), default=POLLA_ACTIVA)
    sellada: Mapped[bool] = mapped_column(Boolean, default=True)
    puntos: Mapped[int] = mapped_column(Integer, default=0)

    pago_estado: Mapped[str] = mapped_column(String(20), default=PAGO_POR_CONFIRMAR)
    pago_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    pago_confirmado_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )

    creada_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    cancelada_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelada_motivo: Mapped[str] = mapped_column(Text, default="")

    # Quien la LLENO, que no siempre es de quien ES. El administrador puede
    # llenarle la polla a alguien que llamo por telefono o que no se maneja con
    # la web. La polla es del jugador —el es quien cobra— pero queda escrito
    # que la cargo el admin: el dia que alguien diga "yo no jugue eso", la
    # respuesta tiene que estar guardada, no en la memoria de nadie.
    llenada_por: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id"), nullable=True
    )

    jornada: Mapped[Jornada] = relationship(back_populates="pollas")
    usuario: Mapped[Usuario] = relationship(
        back_populates="pollas", foreign_keys=[id_usuario]
    )
    selecciones: Mapped[list["Seleccion"]] = relationship(
        back_populates="polla", cascade="all, delete-orphan", order_by="Seleccion.orden"
    )

    @property
    def etiqueta(self) -> str:
        return f"{self.usuario.usuario} {self.indice}"


class Seleccion(Base):
    """Un caballo elegido para una de las 6. Guarda el nombre, no solo el numero."""

    __tablename__ = "selecciones"
    __table_args__ = (UniqueConstraint("id_polla", "orden", name="una_eleccion_por_carrera"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_polla: Mapped[int] = mapped_column(ForeignKey("pollas.id", ondelete="CASCADE"), index=True)
    id_carrera: Mapped[int] = mapped_column(ForeignKey("carreras.id"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    numero_caballo: Mapped[str] = mapped_column(String(8))
    nombre_caballo: Mapped[str] = mapped_column(String(120), default="")
    # EL CABALLO QUE ELIGIO EL, si luego se lo retiraron y la apuesta paso al
    # siguiente. Vacio mientras juegue el suyo. No es decoracion: es lo que
    # permite ensenarle «jugaste el 5, te paso al 6» en vez de que vea un
    # numero que el no puso y piense que el sistema se equivoco.
    numero_original: Mapped[str] = mapped_column(String(8), default="")
    puntos: Mapped[int] = mapped_column(Integer, default=0)

    polla: Mapped[Polla] = relationship(back_populates="selecciones")
    carrera: Mapped[Carrera] = relationship()


class SolicitudCancelacion(Base):
    """El jugador cancela su polla; el admin se entera y devuelve la plata."""

    __tablename__ = "solicitudes_cancelacion"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_polla: Mapped[int] = mapped_column(ForeignKey("pollas.id", ondelete="CASCADE"), index=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    motivo: Mapped[str] = mapped_column(Text, default="")
    pedida_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    atendida_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    atendida_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)

    polla: Mapped[Polla] = relationship()


class Notificacion(Base):
    """LA CAMPANA. Lo que a cada uno le paso mientras no estaba mirando.

    Es distinto de `Aviso` (Telegram) a proposito, aunque muchas veces el
    mismo hecho genere los dos: Telegram le llega al admin al telefono y al
    grupo; esto vive DENTRO del sistema y es de UNA persona. El jugador no
    tiene Telegram del grupo abierto a las 3 de la tarde, pero si entra a ver
    como va la polla.

    Se guarda el texto ya escrito, no el hecho: si manana cambia como se
    cuenta algo, las notificaciones viejas siguen diciendo lo que decian
    cuando pasaron, que es lo que la persona leyo.
    """

    __tablename__ = "notificaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_usuario: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id", ondelete="CASCADE"), index=True
    )
    clase: Mapped[str] = mapped_column(String(40), default="")
    titulo: Mapped[str] = mapped_column(String(120))
    texto: Mapped[str] = mapped_column(Text, default="")
    enlace: Mapped[str] = mapped_column(String(200), default="")
    leida: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    creada_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)


class SolicitudClave(Base):
    """«Se me olvidó la clave». El jugador lo pide, el administrador lo resuelve.

    No se manda ninguna clave por ningun lado: el admin le vacia la clave y la
    persona vuelve a entrar con su codigo de activacion de siempre, como la
    primera vez, y escribe una nueva. Su historial no se toca.
    """

    __tablename__ = "solicitudes_clave"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    pedida_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    atendida_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    atendida_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)

    usuario: Mapped[Usuario] = relationship(foreign_keys=[id_usuario])


class MovimientoPago(Base):
    """El rastro de la plata. Nada se cambia en silencio: se agrega una linea.

    StableTrackPro lo aprendio en `LOGICA_DINERO_REFERENCIA.md`: si el estado del
    pago se sobreescribe, cuando hay un reclamo no hay con que responder.
    """

    __tablename__ = "movimientos_pago"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Nullable y SET NULL a proposito: si el admin borra la polla de la tabla,
    # el rastro del dinero NO se va con ella. La nota guarda la etiqueta y el id
    # que tenia, asi que se sigue sabiendo de quien era.
    id_polla: Mapped[int | None] = mapped_column(
        ForeignKey("pollas.id", ondelete="SET NULL"), index=True, nullable=True
    )
    estado: Mapped[str] = mapped_column(String(20))
    monto: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    hecho_por: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    con_clave: Mapped[bool] = mapped_column(Boolean, default=False)
    nota: Mapped[str] = mapped_column(Text, default="")
    utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)


AVISO_PENDIENTE = "pendiente"
AVISO_ENVIADO = "enviado"
AVISO_FALLIDO = "fallido"
AVISO_SIN_CONFIGURAR = "sin configurar"


class Aviso(Base):
    """CADA AVISO DE TELEGRAM DEJA RASTRO, SALGA O NO SALGA.

    StableTrackPro ya pago esta: un vigilante que no deja rastro de haber
    mirado es un vigilante que nadie sabe si esta vivo. Con los avisos es peor,
    porque el silencio se parece muchisimo a "no habia nada que avisar".

    Asi que el aviso se GUARDA PRIMERO y se manda despues. Si Telegram esta
    caido, si el token esta vencido o si todavia no hay credenciales, el texto
    queda aqui con el motivo, y `reenviar_avisos.py` lo manda cuando se pueda.
    Lo que no puede pasar nunca es que una polla no se selle porque Telegram
    tuvo un mal dia.
    """

    __tablename__ = "avisos"

    id: Mapped[int] = mapped_column(primary_key=True)
    destino: Mapped[str] = mapped_column(String(20))  # "admin" o "grupo"
    clase: Mapped[str] = mapped_column(String(40), default="")  # para no repetir
    texto: Mapped[str] = mapped_column(Text)
    archivo: Mapped[str] = mapped_column(String(400), default="")
    estado: Mapped[str] = mapped_column(String(20), default=AVISO_PENDIENTE, index=True)
    intentos: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    creado_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    enviado_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ResumenJornada(Base):
    """Los NUMEROS de una jornada, guardados antes de borrarle el detalle.

    Lo que muestra el historial: cuantos jugaron, cuanto se cobro, quien gano
    y lo de cada jugador. Ver `limpieza.py`.
    """

    __tablename__ = "resumenes_jornada"

    id: Mapped[int] = mapped_column(primary_key=True)
    id_jornada: Mapped[int] = mapped_column(
        ForeignKey("jornadas.id", ondelete="CASCADE"), unique=True, index=True
    )
    datos_json: Mapped[str] = mapped_column(Text, default="{}")
    creado_utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)


class Ganador(Base):
    """Quien cobro el pozo de una jornada. Si empataron, hay varias filas."""

    __tablename__ = "ganadores"
    __table_args__ = (UniqueConstraint("id_jornada", "id_polla", name="un_ganador_por_polla"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_jornada: Mapped[int] = mapped_column(
        ForeignKey("jornadas.id", ondelete="CASCADE"), index=True
    )
    id_polla: Mapped[int] = mapped_column(ForeignKey("pollas.id", ondelete="CASCADE"))
    id_usuario: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    puntos: Mapped[int] = mapped_column(Integer, default=0)
    premio: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    compartido_entre: Mapped[int] = mapped_column(Integer, default=1)
    utc: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)

    polla: Mapped[Polla] = relationship()
    usuario: Mapped[Usuario] = relationship()
