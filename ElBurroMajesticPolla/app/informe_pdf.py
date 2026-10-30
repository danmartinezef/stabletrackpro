# -*- coding: utf-8 -*-
"""EL PDF DE LA JORNADA. En la hora oficial, con tabla de equivalencias.

POR QUE UNA HORA FIJA Y NO LA DEL QUE LO ABRE
-------------------------------------------------
El PDF se manda al grupo: lo abren veinte personas en cinco paises y TODAS tienen
que leer lo mismo. Un PDF "en tu hora" seria veinte papeles distintos y nadie
podria decir "la carrera de las 3:10". Por eso el PDF va en UNA sola hora,
fijo, y al pie lleva la tabla de equivalencias para que cada uno traduzca.

DOS MANERAS DE IMPRIMIR, Y POR QUE
----------------------------------
WeasyPrint es lo que vamos a usar en el VPS: alla se instala con un `apt install`
y queda. En ESTE Windows no, porque necesita las librerias de GTK3, que no vienen
con pip (comprobado: `cannot load library 'gobject-2.0-0'`).

Asi que hay dos caminos, en este orden:

    1. WeasyPrint, si esta.
    2. Si no, Edge o Chrome en modo oculto, con --print-to-pdf.

El segundo no hace falta instalarlo: Windows ya trae Edge. Y como los dos
imprimen el MISMO HTML con el mismo CSS, el papel sale igual por los dos lados;
lo unico que cambia es quien lo dibuja. Asi Danny tiene PDF hoy y el VPS lo
tendra por la via buena, sin tocar el codigo del informe.
"""
from __future__ import annotations

import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import PLANTILLAS, SALIDAS, ZONA_OFICIAL
from app.modelos import Jornada
from app import dinero
from app.vista import armar

_entorno = Environment(
    loader=FileSystemLoader(str(PLANTILLAS)),
    autoescape=select_autoescape(["html", "xml"]),
)
# El mismo filtro que usa la pantalla: la plata se escribe igual en el papel
# que en la web, que para eso la hoja es la misma.
_entorno.filters["plata"] = dinero.plata
_entorno.filters["cifra"] = dinero.cifra

# Donde suelen estar. El primero que exista, gana.
NAVEGADORES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome",
)


class NoSePudoImprimir(RuntimeError):
    pass


def datos_de(jornada: Jornada) -> dict:
    """Los datos de la hoja publica, una sola vez por informe.

    `papel=True` es lo que enciende la tabla de equivalencias horarias. Va
    aqui y solo aqui: en la pantalla cada quien ve su propia hora, asi que
    convertirla a cuatro paises delante de el es ruido. En el papel hace
    falta, porque esta hoja se manda al grupo entero.
    """
    datos = armar(jornada, ZONA_OFICIAL, publico=True)
    datos["papel"] = True
    return datos


def html_de(jornada: Jornada) -> str:
    """El HTML del informe. Util por si mismo: se puede ver en el navegador.

    Va con `publico=True`: esta hoja se manda al grupo, asi que lleva solo a
    quien pago y confirmado. Los que no pagaron son cosa del administrador.
    """
    plantilla = _entorno.get_template("informe_jornada.html")
    return plantilla.render(**datos_de(jornada))


def nombre_archivo(jornada: Jornada, corte: dict | None = None) -> str:
    """Tabla Lone Star Park 2026-10-17 - despues de la 3a carrera.pdf

    EL NOMBRE SE LEE EN EL TELEFONO DE LA GENTE. Estos archivos se mandan
    uno tras otro por Telegram y acaban todos juntos en la carpeta de
    descargas de alguien; un nombre en clave -«polla_2026-10-17_GP»- obliga
    a abrirlos para saber cual es cual. Asi que va escrito como se diria:
    la palabra Tabla, el hipodromo con su nombre entero y la fecha.

    Y detras, hasta donde llega esa hoja: dos tablas del mismo dia no son la
    misma, y la de «tras 3a» no vale para discutir lo que paso en la 5a.
    """
    nombre = jornada.hipodromo_nombre or jornada.hipodromo_codigo or "Hipodromo"
    # Lo que un nombre de archivo no admite. El resto -acentos, espacios- si,
    # y es justo lo que lo hace legible.
    for malo in '\\/:*?"<>|':
        nombre = nombre.replace(malo, " ")
    nombre = " ".join(nombre.split())

    # EN QUE MOMENTO SE SACO ESTA HOJA. Durante una jornada salen siete
    # tablas de la misma pista y el mismo dia: la de antes de empezar y una
    # detras de cada carrera. Sin esto, en la carpeta de descargas son siete
    # archivos con el mismo nombre y no hay manera de saber cual vale.
    if corte and corte.get("hay"):
        cuando = f" - despues de la {corte['orden']}a carrera"
    else:
        cuando = " - antes de sumar puntos"
    # Sin acentos a proposito: este nombre viaja por Telegram a telefonos de
    # todo tipo y acaba escrito en la carpeta de descargas de cada uno.
    return f"Tabla {nombre} {jornada.fecha}{cuando}.pdf"


def _con_weasyprint(html: str, destino: Path) -> bool:
    try:
        from weasyprint import HTML
    except Exception:
        # ImportError si no esta instalado, OSError si falta GTK. Las dos
        # significan lo mismo para nosotros: por aqui no se puede.
        return False
    HTML(string=html, base_url=str(PLANTILLAS)).write_pdf(str(destino))
    return True


def _navegador() -> str | None:
    return next((n for n in NAVEGADORES if Path(n).exists()), None)


def _con_navegador(html: str, destino: Path) -> bool:
    """Imprime con Edge/Chrome oculto. Sin ventanas, sin perfil, sin internet.

    Ojo con una trampa que ya nos hizo creer que no funcionaba: el navegador
    DEVUELVE 0 y se va ANTES de que el archivo este cerrado en el disco. Si se
    comprueba `destino.exists()` justo despues, sale que no, y el PDF aparece
    dos segundos mas tarde. Por eso se espera a que el archivo este ahi y haya
    dejado de crecer, en vez de preguntar una sola vez.
    """
    navegador = _navegador()
    if navegador is None:
        return False

    destino.unlink(missing_ok=True)

    # ignore_cleanup_errors: el navegador deja un archivo del Crashpad tomado y
    # borrar la carpeta temporal falla. Eso no es un error del informe.
    with tempfile.TemporaryDirectory(prefix="burro_pdf_", ignore_cleanup_errors=True) as temporal:
        fuente = Path(temporal) / "informe.html"
        fuente.write_text(html, encoding="utf-8")

        salida = subprocess.run(  # noqa: S603 (ruta fija, sin entrada del usuario)
            [
                navegador,
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--no-pdf-header-footer",
                "--virtual-time-budget=4000",
                f"--user-data-dir={Path(temporal) / 'perfil'}",
                f"--print-to-pdf={destino}",
                fuente.as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )

        if _esperar_archivo(destino):
            return True

    raise NoSePudoImprimir(
        f"{Path(navegador).name} no genero el PDF. {(salida.stderr or '')[-300:]}"
    )


def _esperar_archivo(destino: Path, segundos: float = 20.0) -> bool:
    """True cuando el archivo existe y dejo de crecer."""
    anterior, quieto = -1, 0
    esperado = 0.0
    while esperado < segundos:
        if destino.exists():
            tamano = destino.stat().st_size
            if tamano > 0 and tamano == anterior:
                quieto += 1
                if quieto >= 2:
                    return True
            else:
                quieto = 0
            anterior = tamano
        time.sleep(0.4)
        esperado += 0.4
    return destino.exists() and destino.stat().st_size > 0


def pdf_de(jornada: Jornada) -> Path:
    """Escribe el PDF en `salidas/` y devuelve la ruta."""
    datos = datos_de(jornada)
    html = _entorno.get_template("informe_jornada.html").render(**datos)
    destino = SALIDAS / nombre_archivo(jornada, datos["corte"])

    if _con_weasyprint(html, destino):
        return destino
    if _con_navegador(html, destino):
        return destino

    raise NoSePudoImprimir(
        "No hay con que imprimir: ni WeasyPrint (le falta el runtime GTK3 en "
        "Windows) ni Edge/Chrome. El HTML del informe si sale, en "
        "/api/jornadas/{id}/informe.html. Ver README_PRUEBAS.md."
    )


def como_se_imprime() -> str:
    """Para /api/salud: con que se va a imprimir en esta maquina, hoy."""
    try:
        from weasyprint import HTML  # noqa: F401

        return "weasyprint"
    except Exception:
        navegador = _navegador()
        return f"navegador ({Path(navegador).name})" if navegador else "nada"
