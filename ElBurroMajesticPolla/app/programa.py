# -*- coding: utf-8 -*-
"""DE DONDE SALEN LOS HIPODROMOS, LAS CARRERAS Y LOS CABALLOS.

El Burro NO scrapea nada. StableTrackPro ya tiene tres daemons mirando TVG,
Stake y TwinSpires todo el dia; montar un cuarto seria pedirle la misma pagina
dos veces y arriesgarse a que las dos pantallas digan cosas distintas.

Asi que esto es una VENTANA DE SOLO LECTURA a la base de StableTrackPro:

    hipodromos    -> la lista de pistas para elegir la de la jornada
    carreras      -> el programa del dia, con hora_utc ya calculada
    participantes -> los caballos, con `retirado` en vivo
    pagos_carrera -> el resultado, con la columna `empate` para los dead heats

TRES REGLAS QUE NO SON NEGOCIABLES
----------------------------------
1. SOLO LECTURA. Se abre con `mode=ro`. Si manana alguien cambia esta funcion
   para "corregir" algo alla, El Burro puede corromper la base del negocio de
   Danny. No se escribe. Nunca.

2. SI NO ESTA, NO SE CAE. El VPS puede no tener todavia la base copiada, o
   puede estar en medio de un respaldo. `disponible()` dice la verdad y el admin
   carga el programa a mano.

3. SE COPIA, NO SE APUNTA. Al crear la jornada, las carreras y los caballos se
   COPIAN a la base de El Burro. Si StableTrackPro borra una fila o unifica dos
   hipodromos (ya paso: `herramientas_unificar_hipodromos.py`), la polla sellada
   sigue diciendo lo mismo. Se guarda `id_origen` para poder volver a preguntar.

QUIEN MANDA EN CADA COSA (regla de StableTrackPro, se respeta igual)
-------------------------------------------------------------------
  carrera suspendida -> TVG y Stake. TwinSpires NO: alla ponen resultados
                        inventados en vez de marcar la carrera como suspendida.
  caballo retirado   -> TVG, y nadie mas.
Como aqui se lee la base YA consolidada de StableTrackPro, esa decision ya viene
tomada por quien corresponde. Por eso se lee la base y no las fuentes.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from app.config import CARRERAS_POR_JORNADA, STABLETRACK_DB


def disponible() -> bool:
    return STABLETRACK_DB.exists()


def _conexion() -> sqlite3.Connection:
    if not disponible():
        raise FileNotFoundError(f"No encuentro la base de StableTrackPro en {STABLETRACK_DB}")
    # mode=ro: el propio SQLite rechaza cualquier escritura.
    uri = f"file:{STABLETRACK_DB.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _hora_utc(texto: str | None) -> datetime | None:
    if not texto:
        return None
    for formato in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(texto.strip()[:19], formato)
        except ValueError:
            continue
    return None


def hipodromos_con_programa(fecha: str) -> list[dict]:
    """Las pistas que ESE dia tienen al menos las 6 carreras de la polla.

    No sirve ofrecer una pista con 4 carreras: la polla no se podria armar.
    """
    with _conexion() as con:
        filas = con.execute(
            """
            SELECT h.codigo, h.nombre, h.pais, COUNT(c.id) AS cuantas
              FROM hipodromos h
              JOIN carreras  c ON c.id_hipodromo = h.id
             WHERE c.fecha = ?
             GROUP BY h.id
             HAVING cuantas >= ?
             ORDER BY h.nombre
            """,
            (fecha, CARRERAS_POR_JORNADA),
        ).fetchall()
    return [
        {
            "codigo": f["codigo"],
            "nombre": f["nombre"],
            "pais": f["pais"],
            "carreras": f["cuantas"],
        }
        for f in filas
    ]


def ultimas_seis(fecha: str, codigo: str) -> list[dict]:
    """Las ULTIMAS 6 del programa, con sus caballos. En orden de carrera.

    "Ultimas" se decide por el NUMERO de carrera del programa, no por la hora:
    una carrera atrasada no cambia cual es la ultima del dia.
    """
    with _conexion() as con:
        pista = con.execute(
            "SELECT id, codigo, nombre, pais FROM hipodromos WHERE codigo = ?",
            (codigo.strip().upper(),),
        ).fetchone()
        if pista is None:
            return []

        carreras = con.execute(
            """
            SELECT id, numero, hora, hora_utc, distancia, superficie, estado
              FROM carreras
             WHERE id_hipodromo = ? AND fecha = ?
             ORDER BY numero DESC
             LIMIT ?
            """,
            (pista["id"], fecha, CARRERAS_POR_JORNADA),
        ).fetchall()
        carreras = list(reversed(carreras))

        salida = []
        for orden, c in enumerate(carreras, start=1):
            caballos = con.execute(
                """
                SELECT numero_caballo, nombre_caballo, jinete, entrenador, retirado
                  FROM participantes
                 WHERE id_carrera = ?
                 ORDER BY CAST(numero_caballo AS INTEGER), numero_caballo
                """,
                (c["id"],),
            ).fetchall()
            salida.append(
                {
                    "id_origen": c["id"],
                    "numero": c["numero"],
                    "orden": orden,
                    "hora_utc": _hora_utc(c["hora_utc"]),
                    "hora_pista_texto": c["hora"] or "",
                    "distancia": c["distancia"] or "",
                    "superficie": c["superficie"] or "",
                    "estado_origen": c["estado"] or "abierta",
                    "caballos": [
                        {
                            "numero": str(h["numero_caballo"]).strip(),
                            "nombre": h["nombre_caballo"] or "",
                            "jinete": h["jinete"] or "",
                            "entrenador": h["entrenador"] or "",
                            "retirado": bool(h["retirado"]),
                        }
                        for h in caballos
                    ],
                }
            )
        return salida


def retirados_en_vivo(ids_origen: list[int]) -> dict[int, set[str]]:
    """{id_carrera_origen: {numeros retirados}}. Para el panel de Retirados.

    Esto es lo unico que se vuelve a preguntar despues de sellar: un caballo
    puede retirarse 10 minutos antes de la salida y hay que mostrarlo en vivo.
    """
    if not ids_origen:
        return {}
    marcas = ",".join("?" for _ in ids_origen)
    with _conexion() as con:
        filas = con.execute(
            f"""
            SELECT id_carrera, numero_caballo
              FROM participantes
             WHERE retirado = 1 AND id_carrera IN ({marcas})
            """,
            tuple(ids_origen),
        ).fetchall()
    salida: dict[int, set[str]] = {}
    for f in filas:
        salida.setdefault(f["id_carrera"], set()).add(str(f["numero_caballo"]).strip().upper())
    return salida


def resultado_de(id_origen: int) -> dict | None:
    """El resultado de una carrera, con los empates enteros si los hubo.

    Devuelve {"puestos": {"1": 1, "5": 1, "2": 3}, "hubo_empate": bool}.

    Sin empate, los puestos salen de las columnas de siempre (ganador, segundo,
    tercero). Con empate, salen de la columna `empate`, que es donde
    StableTrackPro guarda lo que la fuente publico, ENTERO. No se deduce quien
    cobra a partir de numeros de puesto: en un empate en la meta los dos
    primeros ocupan el 1 y el 3, y toda cuenta hecha a mano se equivoca.
    """
    with _conexion() as con:
        fila = con.execute(
            """
            SELECT ganador_num, segundo_num, tercero_num, empate, fecha_resultado
              FROM pagos_carrera
             WHERE id_carrera = ?
            """,
            (id_origen,),
        ).fetchone()
        estado = con.execute("SELECT estado FROM carreras WHERE id = ?", (id_origen,)).fetchone()

    cancelada = bool(estado and (estado["estado"] or "").lower() in {"suspendida", "cancelada"})
    if cancelada:
        return {"puestos": {}, "hubo_empate": False, "cancelada": True}

    if fila is None:
        return None

    crudo = (fila["empate"] or "").strip()
    if crudo:
        try:
            datos = json.loads(crudo)
            puestos = {
                str(k).strip().upper(): int(v)
                for k, v in (datos.get("puestos") or {}).items()
            }
            if puestos:
                return {"puestos": puestos, "hubo_empate": True, "cancelada": False}
        except (json.JSONDecodeError, TypeError, ValueError):
            # Un empate ilegible es peor que ninguno: se cae a las columnas
            # normales y el admin lo ve raro, en vez de cobrar mal en silencio.
            pass

    puestos = {}
    for columna, puesto in (("ganador_num", 1), ("segundo_num", 2), ("tercero_num", 3)):
        valor = (fila[columna] or "").strip().upper()
        if valor:
            puestos[valor] = puesto
    if not puestos:
        return None
    return {"puestos": puestos, "hubo_empate": False, "cancelada": False}
