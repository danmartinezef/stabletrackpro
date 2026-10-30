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


def _de_la_marca(texto: str) -> str:
    """«2026-10-24T18:50:00Z» -> instante en UTC, sin zona."""
    try:
        limpio = texto.strip().replace("Z", "+00:00")
        momento = datetime.fromisoformat(limpio)
        if momento.tzinfo is not None:
            momento = momento.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        return momento.isoformat(timespec="seconds")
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


DISTANCIA_Y_PISO = re.compile(
    r"^\s*([0-9][^,]{0,18}?)\s*,\s*([A-Za-z][A-Za-z\s]{1,18}?)\s*,", re.I
)


def _ficha_de_la_carrera(cabecera) -> dict:
    """Lo que dice la linea de debajo del titulo: «6F, Turf, Nombre... Purse: $X».

    Siempre empieza igual —distancia, coma, piso, coma— y despues viene el
    nombre de la carrera y las condiciones. Se parte por esa forma y no por
    posiciones fijas, que es lo que se rompe en cuanto una carrera no tiene
    nombre propio.
    """
    hermano = cabecera.find_next_sibling() if cabecera is not None else None
    if hermano is None:
        return {"distancia": "", "superficie": "", "nombre": ""}
    linea = " ".join(hermano.get_text(" ").split())
    casa = DISTANCIA_Y_PISO.match(linea)
    if not casa:
        return {"distancia": "", "superficie": "", "nombre": linea[:80]}
    return {
        "distancia": casa.group(1).strip(),
        "superficie": casa.group(2).strip(),
        "nombre": linea[casa.end():].strip()[:80],
    }


def carreras_de(slug: str, fecha: str, codigo: str) -> list[dict]:
    """Las carreras de una pista, con su hora, su ficha y sus caballos."""
    sopa = _pedir(f"{BASE}/{slug}/{fecha}")
    if sopa is None:
        return []

    carreras = []
    for tabla in sopa.find_all("table", class_="table-entries"):
        # El encabezado de la carrera es lo ultimo que hay antes de la tabla.
        titulo = ""
        anterior = tabla.find_previous(["h2", "h3", "h4"])
        if anterior is not None:
            titulo = " ".join(anterior.get_text(" ").split())
        casa = CABECERA_CARRERA.search(titulo)
        if not casa:
            continue

        numero = int(casa.group(1))
        hora_pista = casa.group(2).upper().replace(" ", "")

        # LA HORA, DE LA PROPIA PAGINA Y EN UTC.
        # El encabezado trae un <time datetime="...Z"> con el instante exacto.
        # Es mejor que convertir "2:50 PM" con la zona de la pista: no depende
        # de que yo tenga bien la zona ni de cuando cambia el horario de
        # verano en ese estado. La conversion a mano se queda de respaldo.
        hora_utc = ""
        marca = anterior.find("time") if anterior is not None else None
        if marca is not None and marca.get("datetime"):
            hora_utc = _de_la_marca(marca["datetime"])
        if not hora_utc:
            hora_utc = _a_utc(hora_pista, fecha, codigo)

        ficha = _ficha_de_la_carrera(anterior)

        caballos = []
        for fila in tabla.find_all("tr"):
            celdas = fila.find_all("td")
            if len(celdas) < 3:
                continue
            num = " ".join(celdas[1].get_text(" ").split())
            if not num or not num[0].isdigit():
                continue

            # El nombre esta en el enlace; el texto suelto trae ademas la
            # cifra de velocidad y el nombre del padre, que aqui sobran.
            enlace = celdas[2].find("a")
            nombre = (
                " ".join(enlace.get_text(" ").split())
                if enlace
                else " ".join(celdas[2].get_text(" ").split()).split("(")[0].strip()
            )

            # Entrenador y jinete van en la misma celda, uno debajo del otro.
            entrenador = jinete = ""
            if len(celdas) > 3:
                parrafos = [
                    " ".join(x.get_text(" ").split()) for x in celdas[3].find_all("p")
                ]
                parrafos = [x for x in parrafos if x]
                if parrafos:
                    entrenador = parrafos[0]
                if len(parrafos) > 1:
                    jinete = parrafos[1]

            # LA COLUMNA DE RETIRADOS NO DICE SOLO "RETIRADO".
            #
            # Esto estuvo mal desde el primer dia y no se noto porque no
            # reventaba nada: daba por retirado a cualquier caballo con algo
            # escrito en esa columna, y esa columna tiene cuatro valores:
            #
            #     (vacio)             corre
            #     (Scratched)         RETIRADO de verdad
            #     (Also-eligible)     esta en lista de espera; puede correr
            #     (Main Track only)   corre solo si la carrera se sale de la
            #                         grama a la arena
            #
            # Los dos ultimos NO son retiros. En una sola tarde habia 75
            # "also-eligible" y 13 "main track only" marcados como retirados,
            # y en la 3a de Lone Star salia retirado el 11 -que era lista de
            # espera- mientras el que de verdad no corrio no salia. Es decir:
            # tachaba caballos que corrian y dejaba corriendo a los que no.
            #
            # Solo cuenta "(Scratched)".
            retirado = False
            for celda in celdas:
                clases = celda.get("class") or []
                if any("scratch" in c for c in clases):
                    dice = " ".join(celda.get_text(" ").split()).lower()
                    retirado = "scratch" in dice
                    break

            caballos.append(
                {
                    "numero": num,
                    "nombre": nombre,
                    "jinete": jinete,
                    "entrenador": entrenador,
                    "retirado": retirado,
                }
            )

        if caballos:
            carreras.append(
                {
                    "numero": numero,
                    "hora_pista": hora_pista,
                    "hora_utc": hora_utc,
                    "distancia": ficha["distancia"],
                    "superficie": ficha["superficie"],
                    "nombre": ficha["nombre"],
                    "caballos": caballos,
                }
            )

    carreras.sort(key=lambda c: c["numero"])
    return carreras


# Cuanto paga un caballo, o "-" si no pago nada en ese renglon.
def _pago(celda) -> bool:
    texto = " ".join(celda.get_text(" ").split())
    return bool(texto) and texto != "-"


def resultados_de(slug: str, fecha: str) -> dict[int, dict[str, int]]:
    """Las llegadas de esa pista: {numero de carrera: {caballo: puesto}}.

    EL PUESTO SALE DE LO QUE PAGO, NO DEL ORDEN DE LAS FILAS.
    La tabla de pagos tiene tres columnas —ganador, place y show— y solo el
    primero cobra en las tres, el segundo en dos y el tercero en una. Leerlo
    asi, y no por el orden en que estan escritas las filas, es lo que hace
    que LOS EMPATES SALGAN SOLOS: cuando dos caballos llegan juntos a la
    meta, los dos cobran como ganador, y los dos quedan en el puesto 1 sin
    que haya que adivinar nada.

    Del cuarto para abajo no se devuelve nada: esta polla paga 5, 3 y 1, asi
    que lo demas no cambia ninguna cuenta.
    """
    sopa = _pedir(f"{BASE}/{slug}/{fecha}")
    if sopa is None:
        return {}

    salida: dict[dict] = {}
    for tabla in sopa.find_all("table", class_="table-payouts"):
        # A que carrera pertenece: el ancla <a id="race-N"> que va antes.
        ancla = tabla.find_previous("a", class_="race-header")
        if ancla is None or not (ancla.get("id") or "").startswith("race-"):
            continue
        try:
            numero = int(ancla["id"].split("-")[-1])
        except ValueError:
            continue

        puestos: dict[str, int] = {}
        for fila in tabla.find_all("tr"):
            celdas = fila.find_all("td")
            if len(celdas) < 5:
                continue
            marca = fila.find("img")
            caballo = (marca.get("alt") or "").strip() if marca else ""
            if not caballo:
                continue
            gano, place, show = _pago(celdas[2]), _pago(celdas[3]), _pago(celdas[4])
            if gano:
                puestos[caballo] = 1
            elif place:
                puestos[caballo] = 2
            elif show:
                puestos[caballo] = 3

        if puestos:
            salida[numero] = puestos
    return salida


def traer(fecha: str) -> dict:
    print(f"Programa del {fecha}")
    pistas = _pistas_del_dia(fecha)
    if not pistas:
        print("  no hay nada publicado para ese día todavía")

    sirven = [p for p in pistas if p["codigo"]]
    print(f"  {len(pistas)} pistas publicadas · {len(sirven)} de Estados Unidos y Canadá")

    salida = []
    for p in sirven:
        carreras = carreras_de(p["slug"], fecha, p["codigo"])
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
