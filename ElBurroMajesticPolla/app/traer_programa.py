# -*- coding: utf-8 -*-
"""EL SCRAPING DEL PROGRAMA: pistas, carreras, horas y caballos, de una vez.

Esto es el motor. Lo llaman dos:

    el servidor            solo, cada pocas horas (ver `vigilante.py`)
    herramientas/traer_programa.py   a mano, cuando uno quiere mirar ya

No hay ningun paso manual entre el scraping y la jornada: lo que se lee aqui
es lo mismo que despues sale en la lista de hipodromos y lo mismo que se copia
dentro de la jornada al crearla, con sus caballos y sus horas.

POR QUE ESTA FUENTE Y NO OTRA
-----------------------------
Antes esto leia un sitio que vive detras de un reto de «no soy un bot»: cada
tanto habia que marcar una casilla a mano, y un sistema que depende de que una
persona marque una casilla no es un sistema, es un recordatorio.

Esta fuente es HTML publico, sin reto y sin sesion: se pide con una peticion
normal y responde. Trae las entradas con dias de antelacion —que era el
problema de fondo: con el programa del mismo dia no da tiempo a cobrar— y
ademas marca los retirados.

LAS HORAS
---------
La pagina da la hora de cada carrera como la pone el hipodromo: su hora local.
Aqui se convierte a UTC con la zona de esa pista, que es el criterio del resto
del sistema. Guardar «1:10 PM» a secas seria guardar una hora que significa
cosas distintas segun quien la lea.

LOS RETIRADOS
-------------
Vienen marcados y se traen. Pero esto se lee cuando se corre, no en vivo: para
los retiros de ultima hora manda el vigilante que mira cada pocos minutos.
Esto es la foto del dia anterior.
"""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from app.config import RAIZ
from app.horas import zona_de_pista
from app.pistas import codigo_por_nombre

DESTINO = RAIZ / "datos" / "programa"
BASE = "https://entries.horseracingnation.com/entries-results"
CABECERAS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
}
# "Belmont Park Race # 1, 1:10 PM"
CABECERA_CARRERA = re.compile(r"Race\s*#\s*(\d+)\s*,\s*(\d{1,2}:\d{2}\s*[AP]M)", re.I)


def _pedir(url: str) -> BeautifulSoup | None:
    """Una petición normal, con una segunda oportunidad si la red falla."""
    for intento in (1, 2):
        try:
            r = httpx.get(url, timeout=30, follow_redirects=True, headers=CABECERAS)
            if r.status_code == 200:
                return BeautifulSoup(r.text, "html.parser")
            if r.status_code == 404:
                return None
        except Exception as e:
            if intento == 2:
                print(f"    no pude leer {url}: {type(e).__name__}")
                return None
            time.sleep(2)
    return None


def _a_utc(hora: str, fecha: str, codigo: str) -> str:
    """«1:10 PM» del día X en la pista Y -> instante en UTC, sin zona.

    La hora que publica la página es la del hipódromo. Convertirla aquí es lo
    que permite después decirle a cada jugador la suya sin que nadie haga
    cuentas de cabeza.
    """
    try:
        t = datetime.strptime(hora.strip().upper().replace(" ", ""), "%I:%M%p").time()
        dia = date.fromisoformat(fecha)
        zona, _ = zona_de_pista(codigo)
        local = datetime.combine(dia, t).replace(tzinfo=ZoneInfo(zona))
        return local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None).isoformat(
            timespec="seconds"
        )
    except Exception:
        return ""


def _pistas_del_dia(fecha: str) -> list[dict]:
    """Las pistas que corren ese día, con su hora de inicio y su dirección."""
    sopa = _pedir(f"{BASE}/{fecha}")
    if sopa is None:
        return []

    tabla = sopa.find("table")
    if tabla is None:
        return []

    pistas = []
    for fila in tabla.find_all("tr")[1:]:
        celdas = fila.find_all("td")
        if len(celdas) < 2:
            continue
        enlace = celdas[1].find("a")
        if enlace is None:
            continue
        nombre = " ".join(celdas[1].get_text(" ").split())
        pistas.append(
            {
                "nombre": nombre,
                "slug": (enlace.get("href") or "").rstrip("/").split("/")[-2],
                "primera_hora": " ".join(celdas[0].get_text(" ").split()),
                "codigo": codigo_por_nombre(nombre),
            }
        )
    return pistas


def _carreras_de(slug: str, fecha: str, codigo: str) -> list[dict]:
    """Las carreras de una pista, con su hora y sus caballos."""
    sopa = _pedir(f"{BASE}/{slug}/{fecha}")
    if sopa is None:
        return []

    carreras = []
    for tabla in sopa.find_all("table", class_="table-entries"):
        # El encabezado de la carrera es lo último que hay antes de la tabla.
        titulo = ""
        anterior = tabla.find_previous(["h2", "h3", "h4"])
        if anterior is not None:
            titulo = " ".join(anterior.get_text(" ").split())
        casa = CABECERA_CARRERA.search(titulo)
        if not casa:
            continue

        numero = int(casa.group(1))
        hora_pista = casa.group(2).upper().replace(" ", "")

        caballos = []
        for fila in tabla.find_all("tr"):
            celdas = fila.find_all("td")
            if len(celdas) < 3:
                continue
            num = " ".join(celdas[1].get_text(" ").split())
            if not num or not num[0].isdigit():
                continue

            # El nombre está en el enlace; el texto suelto trae además la
            # cifra de velocidad y el nombre del padre, que aquí sobran.
            enlace = celdas[2].find("a")
            nombre = (
                " ".join(enlace.get_text(" ").split())
                if enlace
                else " ".join(celdas[2].get_text(" ").split()).split("(")[0].strip()
            )

            # La columna de retirados: si trae algo, ese caballo no corre.
            retirado = False
            for celda in celdas:
                clases = celda.get("class") or []
                if any("scratch" in c for c in clases):
                    retirado = bool(" ".join(celda.get_text(" ").split()))
                    break

            caballos.append({"numero": num, "nombre": nombre, "retirado": retirado})

        if caballos:
            carreras.append(
                {
                    "numero": numero,
                    "hora_pista": hora_pista,
                    "hora_utc": _a_utc(hora_pista, fecha, codigo),
                    "caballos": caballos,
                }
            )

    carreras.sort(key=lambda c: c["numero"])
    return carreras


def traer(fecha: str) -> dict:
    print(f"Programa del {fecha}")
    pistas = _pistas_del_dia(fecha)
    if not pistas:
        print("  no hay nada publicado para ese día todavía")

    sirven = [p for p in pistas if p["codigo"]]
    print(f"  {len(pistas)} pistas publicadas · {len(sirven)} de Estados Unidos y Canadá")

    salida = []
    for p in sirven:
        carreras = _carreras_de(p["slug"], fecha, p["codigo"])
        if not carreras:
            print(f"    {p['nombre']}: sin entradas todavía")
            continue
        caballos = sum(len(c["caballos"]) for c in carreras)
        print(f"    {p['nombre']} ({p['codigo']}): {len(carreras)} carreras, {caballos} caballos")
        salida.append(
            {
                "codigo": p["codigo"],
                "nombre": p["nombre"],
                "slug": p["slug"],
                "primera_hora": p["primera_hora"],
                "cuantas": len(carreras),
                "carreras": carreras,
            }
        )

    datos = {
        "fecha": fecha,
        "mirado": datetime.now().isoformat(timespec="seconds"),
        "pistas": salida,
    }
    DESTINO.mkdir(parents=True, exist_ok=True)
    archivo = DESTINO / f"{fecha}.json"
    archivo.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  guardado en {archivo.name}")
    return datos
