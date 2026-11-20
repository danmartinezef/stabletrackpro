# -*- coding: utf-8 -*-
"""Lo que entra y lo que sale por la API, dicho una sola vez."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AltaUsuario(BaseModel):
    """La crea el ADMINISTRADOR, para quien no se la pueda crear solo.

    Lleva clave porque ya no hay codigos de activacion: el administrador
    pone una provisional y se la pasa, y el dueño la cambia cuando entra.
    """

    usuario: str = Field(min_length=3, max_length=40)
    nombre_real: str = Field(min_length=3, max_length=120)
    telefono: str = Field(default="", max_length=40)
    pais: str = Field(default="", max_length=60)
    zona_horaria: str = Field(default="America/Caracas", max_length=60)


class Registro(BaseModel):
    """LA CUENTA SE LA CREA LA PERSONA. Esto es lo que escribe, y nada mas.

    Antes la creaba el administrador y mandaba un codigo por WhatsApp. Eso
    era un cuello de botella: nadie podia jugar hasta que el estuviera
    disponible para darle de alta, y las pollas cierran a una hora.

    Lo que NO cambia es que el pago lo confirma el: cualquiera puede
    hacerse una cuenta, pero nadie entra en la tabla ni cobra sin que el
    administrador le confirme el pago. Esa es la puerta que importa.
    """

    usuario: str = Field(min_length=3, max_length=40)
    # NOMBRE Y APELLIDO, CADA UNO EN SU CASILLA. Se guardan juntos en
    # `nombre_real`. Quien llame sin ellos (las herramientas) manda el
    # nombre entero en `nombre_real`.
    nombre: str = Field(default="", max_length=60)
    apellido: str = Field(default="", max_length=60)
    nombre_real: str = Field(default="", max_length=120)
    telefono: str = Field(min_length=5, max_length=40)
    clave: str = Field(min_length=6, max_length=120)
    clave_otra_vez: str = Field(min_length=6, max_length=120)
    zona_horaria: str = Field(default="America/Bogota", max_length=60)


class Activar(BaseModel):
    """La primera entrada: el usuario y su codigo, y la clave que elige.

    Van los dos —usuario y codigo— y no solo el codigo: asi el codigo por si
    solo no abre ninguna cuenta, y quien lo intente tiene que saber ademas a
    quien pertenece.
    """

    usuario: str = Field(min_length=1, max_length=40)
    codigo: str = Field(min_length=4, max_length=20)
    clave: str = Field(min_length=6, max_length=120)
    clave_otra_vez: str = Field(min_length=6, max_length=120)


class PrimeraClave(BaseModel):
    """La primera vez de una cuenta que creo el administrador: su clave.

    Lleva la generica (config.CLAVE_GENERICA) para que esta puerta solo se
    abra a quien entro con ella, y la clave nueva dos veces.
    """

    usuario: str = Field(min_length=1, max_length=40)
    generica: str = Field(min_length=1, max_length=20)
    clave: str = Field(min_length=6, max_length=120)
    clave_otra_vez: str = Field(min_length=6, max_length=120)


class CambiarClave(BaseModel):
    actual: str
    nueva: str = Field(min_length=4, max_length=120)
    nueva_otra_vez: str = Field(min_length=4, max_length=120)


class MisDatos(BaseModel):
    """Lo que uno puede corregirse a sí mismo.

    El administrador SÍ puede cambiarse el nombre de usuario; un jugador no,
    porque el suyo es la identidad de todas sus pollas viejas. El admin no
    juega, así que el suyo no identifica nada que haya que conservar.
    """

    usuario: str = Field(default="", max_length=40)
    nombre_real: str = Field(min_length=3, max_length=120)
    telefono: str = Field(default="", max_length=40)
    pais: str = Field(default="", max_length=60)
    zona_horaria: str = Field(default="America/Caracas", max_length=60)


class OlvideLaClave(BaseModel):
    usuario: str = Field(min_length=1, max_length=40)


class Entrada(BaseModel):
    usuario: str
    clave: str


class NuevaJornada(BaseModel):
    fecha: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    hipodromo_codigo: str = Field(min_length=1, max_length=12)
    pozo: float = Field(default=0, ge=0)
    # La cuota ya no viene de aqui: es fija (config.CUOTA_POLLA).
    moneda: str = Field(default="USD", max_length=8)
    nota: str = ""
    # Cuantos minutos antes de la 1a cierra; 0 = al arrancar la 1a.
    cierre_antes_min: int | None = Field(default=None, ge=0, le=120)
    # Si no hay base de StableTrackPro, el admin manda el programa a mano.
    carreras_manuales: list["CarreraManual"] | None = None


class EditarJornada(BaseModel):
    """Lo que se puede cambiar de una jornada, con la clave del admin."""

    fecha: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    hipodromo_codigo: str = Field(min_length=1, max_length=12)
    pozo: float = Field(default=0, ge=0)
    moneda: str = Field(default="USD", max_length=8)
    clave: str = ""
    carreras_manuales: list["CarreraManual"] | None = None


class CaballoManual(BaseModel):
    numero: str = Field(min_length=1, max_length=8)
    nombre: str = ""
    jinete: str = ""


class CarreraManual(BaseModel):
    numero: int = Field(ge=1, le=30)
    # Hora de pared EN LA ZONA DEL HIPODROMO. "2026-10-24 14:10"
    hora_pista: str
    distancia: str = ""
    superficie: str = ""
    caballos: list[CaballoManual]


class JugarPolla(BaseModel):
    # {orden de la carrera (1..6): numero del caballo}
    elecciones: dict[int, str]
    # Solo el administrador lo usa: el usuario del jugador para quien llena la
    # polla. Un jugador no puede jugar por otro, y el admin no puede jugar
    # para si mismo.
    para: str | None = None


class CargarResultado(BaseModel):
    # {numero de caballo: puesto}. Empate = dos numeros con el mismo puesto.
    puestos: dict[str, int]
    cancelada: bool = False
    fuente: str = "manual"


class CancelarPolla(BaseModel):
    clave: str
    motivo: str = ""


class ConfirmarPago(BaseModel):
    nota: str = ""
    # «No me pidas la clave por la proxima hora». Solo se hace caso cuando
    # viene JUNTO A la clave buena: el pase se da al entrar, no se pide sin
    # entrar. Asi nadie lo activa sin saber la clave.
    no_pedir_por_una_hora: bool = False
    # LA CLAVE VA AQUI, EN EL CUERPO, y no en la direccion: lo que va en la
    # direccion queda escrito en el registro del servidor.
    clave: str | None = None


class BorrarPolla(BaseModel):
    clave: str
    motivo: str = ""


class EditarUsuario(BaseModel):
    """Lo que el administrador puede cambiarle a un jugador.

    El NOMBRE DE USUARIO no esta: es con lo que entra y con lo que sale en la
    tabla, y cambiarlo seria cambiarle la identidad a todas sus pollas viejas.
    Si de verdad hay que cambiarlo, se hace un usuario nuevo.
    """

    nombre_real: str = Field(min_length=3, max_length=120)
    telefono: str = Field(default="", max_length=40)
    pais: str = Field(default="", max_length=60)
    zona_horaria: str = Field(default="America/Caracas", max_length=60)
    activo: bool = True
    # LA CLAVE NO ESTÁ, Y NO ES UN OLVIDO. Nadie le pone la clave a otro: la
    # pone su dueño. Si se le olvidó, el administrador se la REINICIA y esa
    # persona vuelve a entrar con su código y escribe una nueva. Así nadie
    # —tampoco el administrador— llega a conocer la clave de nadie.


class SalidaUsuario(BaseModel):
    id: int
    usuario: str
    nombre_real: str
    pais: str
    zona_horaria: str
    es_admin: bool
    victorias: int


class SalidaCaballo(BaseModel):
    numero: str
    nombre: str
    jinete: str = ""
    retirado: bool = False
    valido: bool = True


class SalidaCarrera(BaseModel):
    id: int
    numero: int
    orden: int
    etiqueta: str
    estado: str
    hora_utc: datetime | None
    hora_local: str
    hora_oficial: str
    hora_hipodromo: str
    caballos: list[SalidaCaballo] = []


NuevaJornada.model_rebuild()
EditarJornada.model_rebuild()
