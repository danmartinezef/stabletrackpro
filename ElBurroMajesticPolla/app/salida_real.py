# -*- coding: utf-8 -*-
"""CUANDO ARRANCA DE VERDAD UNA CARRERA: lo dicen Stake y NYRA.

Danny (20 nov 2026): la hora de cierre sale de TVG, pero el arranque de la
carrera -cuando salen los caballos- debe salir de Stake, como en StableTrack.

No se lee Stake desde aqui: StableTrack ya tiene sus lectores corriendo en el
mismo servidor y dejan lo que ven en archivos. Se leen esos mismos archivos:
  - stake_cerradas.json  {"<pista normalizada>|<numero>": epoch}  (Stake "Closed")
  - nyra_off.json        {"ts": epoch, "carreras": {"<PAIS>:<pista>|<num>|<AAAA-MM-DD>":
                           {"t": epoch de la salida, "e": estado, "p": salida pautada}}}

LA REGLA (Danny, 20 nov 2026): "Stake y NYRA son confiables, la SALIDA la
deben determinar ellos y los resultados TVG". La primera de las dos que la
marque salida, manda. TVG solo da la salida si ninguna de las dos cubre la
pista o estan caidas.

OJO CON LA HORA DE STAKE: su lector la reescribe en cada repaso, asi que es
«la ultima vez que la vio cerrada», no cuando cerro. Lo que cuenta es que la
carrera ESTE en el archivo.

Y no se pregunta cada tanto: `vigilar` mira cada segundo si esos archivos
cambiaron (leer un archivo del mismo disco no es preguntarle a nadie) y, si
aparece la salida de una carrera de una pista con jornada, despierta al
vigilante en ese momento.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

CARPETA = os.getenv("BURRO_ST_DIR", "/home/azureuser/st")
VIVO_SEGUNDOS = 180  # sin latido en 3 minutos, ese lector se da por caido
VALE_SEGUNDOS = 4 * 3600  # un "Closed" de Stake vale unas horas (no trae fecha)
ANTES_DE_LA_HORA = 5 * 60  # ni una salida mas de 5 min antes de la hora pautada

# Las pistas con jornada en curso, normalizadas. Las pone el vigilante.
pistas: set[str] = set()

_ACENTOS = str.maketrans("áéíóúñ", "aeioun")


def normalizar(nombre: str | None) -> str:
    """Igual que StableTrack: minusculas y solo letras y numeros."""
    return re.sub(r"[^a-z0-9]", "", (nombre or "").lower().translate(_ACENTOS))


def _ruta(nombre: str) -> str:
    return os.path.join(CARPETA, nombre)


def _leer(nombre: str):
    try:
        with open(_ruta(nombre), encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def _edad(nombre: str) -> float | None:
    try:
        return time.time() - os.path.getmtime(_ruta(nombre))
    except OSError:
        return None


def stake_vivo() -> bool:
    edad = _edad("stake_daemon.hb")
    return edad is not None and edad < VIVO_SEGUNDOS


def nyra_vivo(datos: dict | None = None) -> bool:
    datos = datos if datos is not None else _leer("nyra_off.json")
    ts = (datos or {}).get("ts") if isinstance(datos, dict) else None
    return bool(ts) and time.time() - float(ts) < VIVO_SEGUNDOS


def _stake_pistas() -> set[str]:
    datos = _leer("stake_pistas.json") or {}
    return {normalizar(p) for p in (datos.get("pistas") or [])}


def salidas(nombre_pista: str, fecha: str, horas: dict[int, object]) -> dict | None:
    """Las carreras de esa pista y ese dia que YA SALIERON, segun Stake o NYRA.

    `horas`: {numero de carrera: hora pautada (datetime UTC)}. Devuelve el
    conjunto de numeros, o None si ni Stake ni NYRA cubren hoy esa pista (y
    entonces manda TVG).
    """
    pista = normalizar(nombre_pista)
    if not pista:
        return None
    cubierta = False
    salieron: set[int] = set()

    # STAKE
    if stake_vivo() and pista in _stake_pistas():
        cubierta = True
        for clave, ts in (_leer("stake_cerradas.json") or {}).items():
            try:
                sn, num = clave.rsplit("|", 1)
                num, ts = int(num), float(ts)
            except (ValueError, TypeError):
                continue
            if sn != pista or num not in horas or time.time() - ts > VALE_SEGUNDOS:
                continue
            # Su hora es la del ultimo repaso: basta con que la hora pautada
            # este cerca (no una «Closed» de otro dia con el mismo numero).
            if _no_antes(time.time(), horas[num]):
                salieron.add(num)

    # NYRA
    nyra = _leer("nyra_off.json")
    if nyra_vivo(nyra):
        for clave, d in ((nyra or {}).get("carreras") or {}).items():
            try:
                pais_pista, num, dia = clave.split("|")
                num = int(num)
            except ValueError:
                continue
            if pais_pista.split(":", 1)[-1] != pista or dia != fecha:
                continue
            cubierta = True
            # 1 abierta, 2 aplazada, 6 cancelada: no salio.
            if num in horas and isinstance(d, dict) and d.get("e") in (3, 4, 5, 7):
                if _no_antes(float(d.get("t") or 0), horas[num]):
                    salieron.add(num)

    return salieron if cubierta else None


def _no_antes(ts: float, hora) -> bool:
    """Una salida no vale mucho antes de la hora pautada (como en StableTrack)."""
    if hora is None:
        return True
    from datetime import timezone  # noqa: PLC0415

    pautada = hora.replace(tzinfo=timezone.utc).timestamp() if hora.tzinfo is None else hora.timestamp()
    return ts >= pautada - ANTES_DE_LA_HORA


def estados_con_salida_real(estados_tvg: dict, nombre_pista: str, fecha: str, horas: dict) -> dict:
    """Los estados de TVG, con la SALIDA puesta por Stake y NYRA.

    Si Stake o NYRA cubren la pista, ellos dicen si salio: «SK» si salio y,
    si no, «IC» aunque TVG diga otra cosa. El oficial de TVG (RO) se respeta
    siempre: eso es el resultado, no la salida. Si ninguna de las dos cubre la
    pista, TVG tal cual.
    """
    reales = salidas(nombre_pista, fecha, horas)
    if reales is None:
        return dict(estados_tvg)
    final = dict(estados_tvg)
    for num in horas:
        actual = estados_tvg.get(num)
        if actual == "RO":
            continue
        if num in reales:
            final[num] = "SK"
        elif actual not in (None, "O", "IC"):
            final[num] = "IC"
    return final


async def vigilar(despertar: asyncio.Event, al_salir=None) -> None:
    """Cada segundo mira si los archivos de Stake y NYRA cambiaron; si aparece
    una salida nueva de una pista con jornada, despierta al vigilante."""
    visto: dict[str, float] = {}
    conocidas: set[str] = set()
    primera = True
    while True:
        try:
            cambio = False
            for nombre in ("stake_cerradas.json", "nyra_off.json"):
                try:
                    m = os.path.getmtime(_ruta(nombre))
                except OSError:
                    continue
                if visto.get(nombre) != m:
                    visto[nombre] = m
                    cambio = True
            if cambio and pistas:
                nuevas = _claves_de_mis_pistas() - conocidas
                if nuevas:
                    conocidas |= nuevas
                    if not primera:
                        # El arranque YA (sin esperar la vuelta completa), y
                        # despues la vuelta de siempre.
                        if al_salir is not None:
                            try:
                                await asyncio.to_thread(al_salir)
                            except Exception as e:  # noqa: BLE001
                                # Que quede en el registro: el 20 nov fallo
                                # callado y no se supo por que.
                                print(f"[salida real] el arranque rapido fallo: {type(e).__name__}: {e}", flush=True)
                        despertar.set()
            primera = False
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(1)


def _claves_de_mis_pistas() -> set[str]:
    claves = set()
    for clave in (_leer("stake_cerradas.json") or {}):
        if clave.rsplit("|", 1)[0] in pistas:
            claves.add("s:" + clave)
    for clave, d in (((_leer("nyra_off.json") or {}).get("carreras")) or {}).items():
        partes = clave.split("|")
        if partes and partes[0].split(":", 1)[-1] in pistas and isinstance(d, dict) and d.get("e") in (3, 4, 5, 7):
            claves.add("n:" + clave)
    return claves
