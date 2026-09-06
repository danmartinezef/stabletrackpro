"""DÓNDE ESTÁ CADA COSA, sin escribirlo a mano en cada archivo.

Por qué existe: la ruta `C:\\Users\\ASUS\\Desktop\\...` estaba repetida en el
programa, en los tres daemons y en el vigilante. Mientras todo corra en esta
máquina da igual, pero el VPS no se llama ASUS ni tiene Escritorio — y con las
rutas escritas a mano hay que ir archivo por archivo cambiándolas, que es
exactamente como se olvida una y algo falla en silencio.

Dos carpetas y nada más:

    APP_DIR    la del programa (esta misma, donde vive este archivo)
    SCRAP_DIR  la de los scrapers y daemons (STScrap)

`APP_DIR` se deduce sola: es la carpeta de este archivo. `SCRAP_DIR` se busca en
este orden, y el primero que exista gana:

    1. la variable de entorno STABLETRACK_SCRAP   (por si hace falta moverla)
    2. una carpeta "STScrap" DENTRO de esta        (como está desde el 5 sep 2026)
    3. una carpeta "STScrap" al lado de esta       (como estaba antes)

El 3 se deja solo para no romper una instalación vieja que todavía la tenga
afuera. Iba primero, y eso era un peligro: si quedaba la carpeta antigua sin
borrar, ganaba ella y los daemons seguían leyendo el código viejo sin que nadie
lo notara.

Para el VPS basta con definir la variable antes de arrancar los procesos:

    Windows:  setx STABLETRACK_SCRAP "C:\\stabletrack\\STScrap"
    Linux:    export STABLETRACK_SCRAP=/opt/stabletrack/STScrap
"""
import os

APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _buscar_scrap() -> str:
    env = (os.environ.get("STABLETRACK_SCRAP") or "").strip()
    if env and os.path.isdir(env):
        return env
    candidatos = (
        os.path.join(APP_DIR, "STScrap"),                    # dentro (lo de hoy)
        os.path.join(os.path.dirname(APP_DIR), "STScrap"),   # al lado (lo de antes)
    )
    for c in candidatos:
        if os.path.isdir(c):
            return c
    # Si no se encuentra, se devuelve el de al lado igual: quien lo use verá el
    # error con la ruta concreta, en vez de un None que revienta más adelante y
    # más lejos de la causa.
    return candidatos[0]


SCRAP_DIR = _buscar_scrap()
SCRAPER_DIR = os.path.join(SCRAP_DIR, "stabletrack_scraper")


def en_app(*partes) -> str:
    """Una ruta dentro de la carpeta del programa."""
    return os.path.join(APP_DIR, *partes)


def en_scrap(*partes) -> str:
    """Una ruta dentro de la carpeta de los scrapers."""
    return os.path.join(SCRAP_DIR, *partes)


if __name__ == "__main__":
    print("APP_DIR    :", APP_DIR)
    print("SCRAP_DIR  :", SCRAP_DIR, "" if os.path.isdir(SCRAP_DIR) else "  <-- NO EXISTE")
    print("SCRAPER_DIR:", SCRAPER_DIR, "" if os.path.isdir(SCRAPER_DIR) else "  <-- NO EXISTE")
