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
    return salida


def _dias(cuantos: int = 4) -> list[dict]:
    """UNA SOLA FILA POR DÍA, con las dos cosas que hay que saber.

    Antes esto eran dos tarjetas —una por cada sitio de donde salen los datos—
    y era un lío: la de arriba decía «mañana: todavía no hay nada cargado» y la
    de abajo «mañana: 11 pistas». Las dos ciertas y aparentemente contrarias,
    porque hablaban de cosas distintas sin decirlo.

    La pregunta de verdad es una sola, y tiene dos partes:

        ¿puedo ARMAR la jornada de ese día?   -> hace falta saber qué pistas
                                                 corren, y eso llega con días
                                                 de antelación;
        ¿puedo ABRIRLA?                       -> hace falta que las carreras
                                                 tengan sus caballos, y eso
                                                 llega el mismo día.

    Así que se contesta así, en una línea por día.
    """
    from app import calendario

    hay_programa = STABLETRACK_DB.exists()
    con = None
    if hay_programa:
        con = sqlite3.connect(
            f"file:{STABLETRACK_DB.as_posix()}?mode=ro", uri=True, timeout=5
        )

    dias = []
    try:
        for n in range(cuantos):
            dia = (date.today() + timedelta(days=n)).isoformat()
            cuando = ["Hoy", "Mañana", "Pasado mañana"][n] if n < 3 else dia

            carreras = con_caballos = pistas_programa = 0
            if con is not None:
                fila = con.execute(
                    """
                    SELECT COUNT(*),
                           SUM(CASE WHEN (SELECT COUNT(*) FROM participantes p
                                           WHERE p.id_carrera = c.id) > 0
                               THEN 1 ELSE 0 END),
                           COUNT(DISTINCT c.id_hipodromo)
                      FROM carreras c WHERE c.fecha = ?
                    """,
                    (dia,),
                ).fetchone()
                carreras = fila[0] or 0
                con_caballos = fila[1] or 0
                pistas_programa = fila[2] or 0

            del_calendario = len(calendario.pistas_de(dia))
            para_armar = max(del_calendario, 0)

            if con_caballos:
                veredicto = "se puede abrir"
                dice = (
                    f"{para_armar or pistas_programa} pistas para elegir · "
                    f"{con_caballos} carreras ya con sus caballos"
                )
                luz = "bien"
            elif para_armar:
                veredicto = "se puede armar"
                dice = (
                    f"{para_armar} pistas para elegir · los caballos llegan el "
                    f"mismo día"
                )
                luz = "tibio"
            else:
                veredicto = "nada todavía"
                dice = "ni pistas ni caballos; pon al día el calendario"
                luz = "mal"

            dias.append(
                {
                    "fecha": dia,
                    "cuando": cuando,
                    "para_armar": para_armar,
                    "carreras": carreras,
                    "con_caballos": con_caballos,
                    "veredicto": veredicto,
                    "dice": dice,
                    "luz": luz,
                }
            )
    finally:
        if con is not None:
            con.close()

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
