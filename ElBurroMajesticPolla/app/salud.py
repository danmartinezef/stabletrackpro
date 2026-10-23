# -*- coding: utf-8 -*-
"""EL ESTADO DE SALUD, EN UNA PANTALLA.

LO QUE SE VE AQUÍ NO NOMBRA NINGUNA FUENTE. Se dice qué trae cada vigilante y
si responde, no de dónde lo saca: eso es lo que de verdad vale del sistema y
no tiene por qué leerlo quien lo use.

Lo que de verdad hace falta saber antes de abrir una jornada no es si el
servidor responde —eso ya se ve, estás leyendo la página— sino si HAY PROGRAMA:
si los scrapers de StableTrackPro ya trajeron las carreras del día con sus
caballos. Sin eso no hay jornada que abrir, y enterarse media hora antes del
cierre es tarde.

De dónde sale cada cosa:

    los daemons     de sus latidos (`*.hb`): un archivo con la hora de la
                    última vuelta. Si el archivo es de hace tres horas, ese
                    daemon está muerto aunque el proceso siga en la lista de
                    tareas.
    las fuentes     de `twinspires_salud.json` y `tvg_off.json`, que es donde
                    StableTrackPro deja lo que ve.
    el programa     de la base: cuántas carreras hay para hoy y mañana, y
                    cuántas tienen ya sus caballos.

Esto NO toca nada de StableTrackPro: solo lee, igual que `programa.py`.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from app.config import BURRO_DB, STABLETRACK_DB
from app.horas import ahora_utc

DIAS_SEMANA = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")

# Cada latido, con cuánto tiempo sin latir ya es para preocuparse. Los números
# salen de cada cuánto da la vuelta ese daemon en StableTrackPro.
# A la vista NO SE NOMBRAN LAS FUENTES. Quien use este sistema no tiene por
# qué saber de dónde sale cada dato: esa parte es la que costó años de
# afinar. En pantalla se dice qué trae cada vigilante —horas, suspensiones,
# resultados— y si está vivo. En el código, que es nuestro, los archivos se
# llaman como se llaman.
LATIDOS = {
    "tvg_poll.hb": ("Horas y retirados", 15),
    "stake_daemon.hb": ("Suspensiones y cierres", 15),
    "resultados_daemon.hb": ("Resultados", 30),
}
# TwinSpires NO aparece aqui a proposito: no publica latido. Su estado sale de
# `twinspires_salud.json`, que es donde StableTrackPro anota si responde. Si se
# la pusiera como latido, estaria siempre en rojo por un archivo que nunca va a
# existir, y una luz roja que siempre esta roja deja de significar nada.


def _edad(marca: float) -> tuple[int, str]:
    """Minutos desde esa marca de tiempo, y cómo se lee."""
    minutos = int((datetime.now().timestamp() - marca) / 60)
    if minutos < 1:
        return minutos, "hace un momento"
    if minutos < 60:
        return minutos, f"hace {minutos} min"
    horas = minutos // 60
    if horas < 24:
        return minutos, f"hace {horas} h"
    return minutos, f"hace {horas // 24} días"


def _lee_json(ruta: Path):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except Exception:
        return None


def _latidos(carpeta: Path) -> list[dict]:
    salida = []
    for archivo, (nombre, tope) in LATIDOS.items():
        ruta = carpeta / archivo
        if not ruta.exists():
            salida.append(
                {
                    "nombre": nombre,
                    "estado": "sin datos",
                    "bien": False,
                    "dice": "nunca ha latido (no existe el archivo)",
                }
            )
            continue
        try:
            marca = float(ruta.read_text(encoding="utf-8").strip().split()[0][:18])
        except Exception:
            marca = ruta.stat().st_mtime
        minutos, como = _edad(marca)
        salida.append(
            {
                "nombre": nombre,
                "estado": "latiendo" if minutos <= tope else "callado",
                "bien": minutos <= tope,
                "dice": f"último latido {como}",
                "minutos": minutos,
                "tope": tope,
            }
        )
    return salida


def _fuentes(carpeta: Path) -> list[dict]:
    salida = []

    ts = _lee_json(carpeta / "twinspires_salud.json")
    if isinstance(ts, dict):
        _, como = _edad(float(ts.get("ts", 0)))
        salida.append(
            {
                "nombre": "Cobertura de resultados",
                "bien": bool(ts.get("ok")),
                "dice": (ts.get("motivo") or "responde bien") + f" · visto {como}",
            }
        )

    tvg = _lee_json(carpeta / "tvg_off.json")
    if isinstance(tvg, dict):
        apagadas = len(tvg.get("off_desde", {}))
        _, como = _edad(float(tvg.get("ts", 0)))
        salida.append(
            {
                "nombre": "Cobertura de carreras",
                "bien": True,
                "dice": f"{apagadas} carreras sin cobertura ahora · visto {como}",
            }
        )

    # El scraping del programa vive dentro de este mismo servidor, así que no
    # deja archivo de latido: se le pregunta directamente.
    from app.vigilante import CADA_HORAS, ultima_ronda

    if ultima_ronda["cuando"] is None:
        salida.append(
            {
                "nombre": "Programa de los próximos días",
                "estado": "arrancando",
                "bien": False,
                "dice": "leyendo los próximos días, aún no termina la primera vuelta",
            }
        )
    else:
        try:
            visto = datetime.fromisoformat(ultima_ronda["cuando"])
            minutos = int((datetime.now() - visto).total_seconds() // 60)
        except Exception:
            minutos = 0
        tope = CADA_HORAS * 60 + 30
        salida.append(
            {
                "nombre": "Programa de los próximos días",
                "estado": "latiendo" if minutos <= tope else "callado",
                "bien": minutos <= tope,
                "dice": (
                    f"{ultima_ronda['dias']} días leídos, "
                    f"{ultima_ronda['pistas']} pistas · hace {minutos} min"
                    + (f" · último tropiezo: {ultima_ronda['error']}" if ultima_ronda["error"] else "")
                ),
                "minutos": minutos,
                "tope": tope,
            }
        )
    return salida


def _dias(cuantos: int = 4) -> list[dict]:
    """UNA SOLA FILA POR DÍA: ¿hay polla para ese día o no?

    Antes esto eran dos preguntas distintas —si se podía ARMAR la jornada y si
    se podía ABRIR— porque las pistas llegaban con días de antelación y los
    caballos sólo el mismo día. Eso se acabó: el scraping trae las tres cosas
    juntas (pistas, horas y caballos), así que la jornada del sábado se deja
    lista el jueves y no hay un segundo paso que esperar.

    Queda una sola pregunta por día, y se contesta en una línea.
    """
    from app import calendario

    dias = []
    for n in range(cuantos):
        dia = (date.today() + timedelta(days=n)).isoformat()
        cuando = (
            ["Hoy", "Mañana", "Pasado mañana"][n]
            if n < 3
            else DIAS_SEMANA[date.fromisoformat(dia).weekday()]
        )

        listas = calendario.pistas_de(dia)
        carreras = sum(p.get("cuantas", 0) for p in listas)
        con_caballos = sum(
            1 for p in listas for c in p.get("carreras", []) if c.get("caballos")
        )
        con_hora = sum(
            1 for p in listas for c in p.get("carreras", []) if c.get("hora_utc")
        )

        leido = calendario.mirado(dia)
        como = "nunca"
        if leido:
            try:
                visto = datetime.fromisoformat(leido.get("mirado", ""))
                horas = int((datetime.now() - visto).total_seconds() // 3600)
                como = "hace un momento" if horas < 1 else f"hace {horas} h"
            except Exception:
                como = leido.get("mirado", "—")

        if listas and con_caballos and con_hora:
            veredicto = "listo"
            dice = (
                f"{len(listas)} pistas para elegir · {carreras} carreras con "
                f"caballos y hora · leído {como}"
            )
            luz = "bien"
        elif listas:
            # Pasa cuando el hipódromo publicó el cartel pero todavía no las
            # entradas: hay pistas, pero media jornada sin caballos.
            veredicto = "a medias"
            dice = (
                f"{len(listas)} pistas, pero sólo {con_caballos} de {carreras} "
                f"carreras tienen caballos · leído {como}"
            )
            luz = "tibio"
        elif leido:
            veredicto = "nada ese día"
            dice = f"ninguna pista con 6 carreras o más · leído {como}"
            luz = "tibio"
        else:
            veredicto = "sin leer"
            dice = "de ese día no se ha leído nada todavía"
            luz = "mal"

        dias.append(
            {
                "fecha": dia,
                "cuando": cuando,
                "para_armar": len(listas),
                "carreras": carreras,
                "con_caballos": con_caballos,
                "veredicto": veredicto,
                "dice": dice,
                "luz": luz,
            }
        )
    return dias


def _burro(db) -> dict:
    from app.modelos import AVISO_ENVIADO, Aviso, Jornada, Polla, Usuario

    tamano = BURRO_DB.stat().st_size / 1048576 if BURRO_DB.exists() else 0
    sin_salir = db.query(Aviso).filter(Aviso.estado != AVISO_ENVIADO).count()
    return {
        "base_mb": round(tamano, 2),
        "usuarios": db.query(Usuario).count(),
        "jornadas": db.query(Jornada).count(),
        "pollas": db.query(Polla).count(),
        "avisos_sin_salir": sin_salir,
    }


def todo(db) -> dict:
    """Todo junto, listo para pintar."""
    from app import programa, telegram
    from app.informe_pdf import como_se_imprime

    carpeta = STABLETRACK_DB.parent
    return {
        "burro": _burro(db),
        "telegram": telegram.como_esta(),
        "pdf": como_se_imprime(),
        "programa_disponible": programa.disponible(),
        "programa_en": "conectado" if programa.disponible() else "sin conexión",
        "latidos": _latidos(carpeta),
        "fuentes": _fuentes(carpeta),
        "dias": _dias(),
        "mirado_utc": ahora_utc(),
    }
