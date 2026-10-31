# -*- coding: utf-8 -*-
"""Lo que cambia de una maquina a otra, en un solo sitio.

Hoy esto corre en Windows, en la maquina de Danny. Manana corre en el VPS, al
lado de StableTrackPro. Para que mudarlo no sea reescribirlo, NADA en el codigo
sabe rutas absolutas: todas salen de aqui, y todas salen del .env.

La ruta de StableTrackPro es la unica que apunta fuera de este proyecto, y es de
SOLO LECTURA. El Burro no escribe ni una letra en la base de StableTrack: si esa
base no esta (porque todavia no se copio al VPS, o porque se esta respaldando),
El Burro sigue funcionando y el admin carga el programa a mano.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent

load_dotenv(RAIZ / ".env")


def _ruta(valor: str, defecto: str) -> Path:
    """Una ruta del .env. Si es relativa, es relativa a la raiz del proyecto."""
    p = Path(os.getenv(valor, defecto))
    return p if p.is_absolute() else (RAIZ / p)


SECRETO: str = os.getenv("BURRO_SECRETO", "") or "burro-sin-secreto-solo-para-pruebas"
BURRO_DB: Path = _ruta("BURRO_DB", "datos/burro.db")
# LA BASE DEL OTRO SISTEMA, SI ES QUE ESTA.
#
# El Burro ya no la necesita -trae su programa y sus resultados por su
# cuenta-, pero si los dos corren en la misma maquina la mira igual, porque da
# una segunda opinion sobre retirados y suspensiones.
#
# El defecto es una ruta de Windows, y ahi hay una trampa: en Linux,
# "C:/Users/..." NO cuenta como ruta absoluta, asi que se pegaba detras de la
# carpeta del proyecto y salia "/opt/elburro/C:/Users/valen05/...". No rompia
# nada, pero cualquiera que lo leyera pensaria que si. En Linux, si nadie dice
# lo contrario, se apunta a una ruta que no existe y se acabo.
STABLETRACK_DB: Path = _ruta(
    "STABLETRACK_DB",
    "C:/Users/valen05/Desktop/stabletrack/stabletrack.db"
    if os.name == "nt"
    else "/no-esta/stabletrack.db",
)
SALIDAS: Path = RAIZ / "salidas"
PLANTILLAS: Path = RAIZ / "app" / "plantillas"

# CUANTO ANTES DEL ARRANQUE SE CIERRA. La polla se sella diez minutos antes
# de que largue la primera de las seis, no al largar: asi nadie juega con el
# caballo ya en el aparato y al administrador le queda un rato para cobrar.
CIERRE_ANTES_MIN: int = int(os.getenv("BURRO_CIERRE_ANTES_MIN", "10"))

# Los minutos de gracia DESPUES del cierre. En cero: el cierre es el cierre.
# Existian para no cortar a quien estaba mandando la jugada justo entonces,
# pero sumados a los diez de antes dejaban el plazo real en la hora de
# arranque, que es de donde se queria mover.
GRACIA_MIN: int = int(os.getenv("BURRO_GRACIA_MIN", "0"))
VENTANA_PAGOS_MIN: int = int(os.getenv("BURRO_VENTANA_PAGOS_MIN", "10"))

# LA COOKIE DE SESION SOLO VIAJA POR HTTPS. En el servidor todo va por
# HTTPS (Caddy), asi que alli es obligatorio. En Windows, donde se prueba por
# http://127.0.0.1, no: si no, la cookie no viaja y nadie puede entrar.
COOKIE_SEGURA: bool = os.getenv(
    "BURRO_COOKIE_SEGURA", "0" if os.name == "nt" else "1"
) == "1"

# LA CLAVE DE LA PRIMERA VEZ, la misma para todos. Las cuentas que crea el
# administrador nacen sin clave; la persona entra con su usuario y esta, y
# en ese momento pone la suya. Solo sirve mientras la cuenta no tenga clave.
CLAVE_GENERICA: str = "1234"

# LO QUE CUESTA CADA POLLA, FIJO. Antes lo escribia el admin al crear la
# jornada, y un dia se le olvido: la jornada quedo en 0 y no habia con que
# cobrar. Ahora no se escribe: vale esto siempre.
CUOTA_POLLA: float = 20000

# Las 6 carreras de la polla son las ULTIMAS 6 del programa.
CARRERAS_POR_JORNADA: int = 6

# Puntuacion oficial.
PUNTOS_POR_PUESTO: dict[int, int] = {1: 5, 2: 3, 3: 1}

# Los PDFs se emiten en la hora oficial de la polla, siempre.
# LA HORA OFICIAL DE LA POLLA: la que lleva el papel.
#
# El PDF sale una sola vez y lo lee gente en varios paises, asi que tiene que
# ir escrito en UNA hora y decir cual. Esa es Colombia, que es donde esta
# quien lleva la polla. La pantalla es otra cosa: ahi cada quien ve la hora de
# SU aparato, y por eso no hay ninguna zona guardada que mande sobre ella.
#
# Se llama ZONA_OFICIAL y no "zona de Colombia" a proposito: el dia que la
# polla se lleve desde otro sitio, se cambia aqui y cambia en todas partes.
ZONA_OFICIAL: str = os.getenv("BURRO_ZONA_OFICIAL", "America/Bogota").strip()
PAIS_OFICIAL: str = os.getenv("BURRO_PAIS_OFICIAL", "Colombia").strip()

# El nombre viejo, por si queda algo apuntando a el.
ZONA_VENEZUELA: str = ZONA_OFICIAL

# Dias de jornada: viernes(4), sabado(5), domingo(6) de datetime.weekday()
DIAS_DE_JORNADA: tuple[int, ...] = (4, 5, 6)

# ── Telegram ────────────────────────────────────────────────────────────────
# Las credenciales SOLO salen del .env, que no se sube al repo. Aqui no hay
# ningun valor por defecto a proposito: un token escrito en el codigo termina
# en el historial de git para siempre, y de ahi no se saca.
TELEGRAM_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_ADMIN: str = os.getenv("TELEGRAM_CHAT_ADMIN", "").strip()
TELEGRAM_GRUPO: str = os.getenv("TELEGRAM_CHAT_GRUPO", "").strip()
TELEGRAM_SEGUNDOS: int = int(os.getenv("TELEGRAM_SEGUNDOS", "15"))

SALIDAS.mkdir(exist_ok=True)
BURRO_DB.parent.mkdir(parents=True, exist_ok=True)
