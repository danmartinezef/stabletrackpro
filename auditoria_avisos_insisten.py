# -*- coding: utf-8 -*-
"""Que un aviso de fuente caida INSISTA hasta que se arregle.

Danny (20 sep 2026): "reinicie el VPN y todo y el estado de salud nunca se
actualizo ni para bien ni para mal... hay un error grave ahi, el debe seguir
intentando reconectar y si no puede, debe enviar un mensaje cada 5 minutos de
que el estado sigue roto".

Habia dos agujeros y esta prueba cubre los dos:

  1. Solo Stake repetia el aviso. TVG y TwinSpires avisaban UNA vez por caida y
     despues callaban. Un aviso que suena una vez y calla no se distingue de que
     todo este bien.

  2. Peor: el aviso de "ya volvio" solo sale si antes se aviso de la caida. Si la
     caida nunca llego a registrarse —ver `_ciego_desde_guardado` en el lector de
     TwinSpires—, no habia mensaje ni de ida ni de vuelta. Silencio en los dos
     sentidos, que es exactamente lo que el describe.

No toca la red, ni Telegram, ni el archivo de avisos de verdad: trabaja en una
carpeta aparte y se queda con los mensajes en memoria.

    python auditoria_avisos_insisten.py
"""
import json
import os
import shutil
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)

_corral = tempfile.mkdtemp(prefix="avisos_")

import StableTrackPro as core

# ── el corral: nada de esto puede tocar lo de verdad ────────────────────────
core._CAIDAS_FUENTES_PATH = os.path.join(_corral, "alertas_de_mentira.json")
# Y el rastro de cada pasada, tambien al corral: si no, esta prueba escribe
# datos inventados en el archivo que mira la pantalla de verdad.
core._ULTIMA_VIGILANCIA_PATH = os.path.join(_corral, "vigilancia_de_mentira.json")
_mensajes = []
core.notificar_evento_async = lambda t, m="", *a, **k: _mensajes.append(m)
core._tg_enviar = lambda *a, **k: None
core.texto_salud_fuentes = lambda *a, **k: "(salud)"
core._ESTADO_ARRANQUE_ENVIADO[0] = True        # sin el mensaje de arranque

# ── las fuentes, a mano ─────────────────────────────────────────────────────
_estado_falso = {"tvg": False, "twinspires": False, "stake": False}
core._tvg_esta_caido = lambda: _estado_falso["tvg"]
core._ts_esta_caido = lambda: _estado_falso["twinspires"]
# Stake se juzga con `_stake_salud`, igual que la pantalla (ver la prueba 7). Se
# sustituye ENTERA para que la prueba no dependa de como este Stake de verdad en
# esta maquina en este momento: si no, el resultado cambia segun el dia.
_salud_falsa = {"ok": True, "motivo": "leyendo"}
core._stake_salud = lambda: (_salud_falsa["ok"], _salud_falsa["motivo"])

_reloj = [1_000_000.0]
core._time_mod.time = lambda: _reloj[0]
core._caidas_check_inicio = _reloj[0] - 10_000   # fuera del periodo de gracia

fallos = []


def prueba(nombre, cond, detalle=""):
    print("  %-5s %s%s" % ("OK" if cond else "FALLA", nombre,
                           ("   -> " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(nombre)


def vuelta(minutos=0):
    """Pasa el tiempo y deja que el vigilante mire una vez."""
    _reloj[0] += minutos * 60
    del _mensajes[:]
    core._chequear_caidas_fuentes()
    return list(_mensajes)


print("1. AVISA CUANDO SE CAE")
_estado_falso["twinspires"] = True
m = vuelta(0)
prueba("avisa de TwinSpires caído", any("TwinSpires" in x for x in m),
       "mensajes: %s" % m)

print()
print("2. NO REPITE ANTES DE LOS 5 MINUTOS")
m = vuelta(2)
prueba("a los 2 minutos todavía no repite", not m, "repitió: %s" % m)

print()
print("3. A LOS 5 MINUTOS INSISTE — Y ESTO ES LO QUE NO HACÍA")
m = vuelta(4)
prueba("vuelve a avisar", any("TwinSpires" in x for x in m), "no repitió")
prueba("y dice que SIGUE caído", any("sigue caído" in x for x in m),
       "mensajes: %s" % m)
prueba("y dice desde hace cuánto", any("min" in x for x in m),
       "mensajes: %s" % m)

print()
print("4. SIGUE INSISTIENDO, NO SOLO UNA VEZ MÁS")
veces = 0
for _ in range(4):
    if any("TwinSpires" in x for x in vuelta(6)):
        veces += 1
prueba("insiste en las 4 vueltas siguientes", veces == 4,
       "solo insistió %d de 4 veces" % veces)

print()
print("5. TVG TAMBIÉN INSISTE (antes solo lo hacía Stake)")
_estado_falso["tvg"] = True
vuelta(6)
m = vuelta(6)
prueba("TVG repite el aviso", any("TVG" in x for x in m), "mensajes: %s" % m)

print()
print("6. CUANDO VUELVE, LO DICE — Y DEJA DE INSISTIR")
_estado_falso["twinspires"] = False
_estado_falso["tvg"] = False
m = vuelta(1)
prueba("avisa que ya volvió", any("Ya volvió" in x for x in m), "mensajes: %s" % m)
m = vuelta(10)
prueba("y ya no dice nada más", not m, "siguió avisando: %s" % m)

print()
print("7. LA PANTALLA Y EL AVISO JUZGAN CON LA MISMA REGLA")
# El 20 sep 2026 la pantalla decia "Stake CAIDO · te esta pidiendo que inicies
# sesion" y por Telegram no llego nada, porque el aviso tenia su propia regla:
# miraba la edad del archivo de pistas y el latido del userscript, pero no el
# archivo de "pido login" — y tomaba ese latido por "esta leyendo" cuando solo
# significa "sigo vivo". Dos jueces distintos para el mismo hecho.
_salud_falsa.update({"ok": False, "motivo": "te esta pidiendo que inicies sesion"})
m = vuelta(10)
prueba("si la pantalla dice CAÍDO, el aviso sale",
       any("Stake" in x for x in m),
       "la pantalla decia caido y no salio nada: %s" % m)

_salud_falsa.update({"ok": True, "motivo": "leyendo"})
m = vuelta(1)
prueba("y cuando la pantalla dice que lee, avisa que volvió",
       any("Ya volvió" in x and "Stake" in x for x in m), "mensajes: %s" % m)

import inspect
_fuente = inspect.getsource(core._chequear_caidas_fuentes)
prueba("el aviso pregunta por _stake_salud, no por su propia cuenta",
       "_stake_salud()" in _fuente
       and "getmtime(STAKE_PISTAS_PATH)" not in _fuente)

print()
print("8. EL ARCHIVO DE AVISOS DE VERDAD NO SE TOCÓ")
prueba("solo escribió en el corral", os.path.exists(core._CAIDAS_FUENTES_PATH)
       and _corral in core._CAIDAS_FUENTES_PATH)
prueba("el rastro de cada pasada también va al corral",
       _corral in core._ULTIMA_VIGILANCIA_PATH
       and os.path.exists(core._ULTIMA_VIGILANCIA_PATH))
prueba("no quedó un vigilancia_fuentes.json inventado junto al programa",
       not os.path.exists(os.path.join(_AQUI, "vigilancia_fuentes.json")))

shutil.rmtree(_corral, ignore_errors=True)
print()
print("=" * 60)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
# `os._exit` no vacia el buffer: sin esto el informe se pierde entero cuando la
# salida va a un archivo en vez de a la pantalla. Se sale asi, y no con sys.exit,
# porque StableTrackPro deja hilos suyos vivos que no dejarian terminar.
sys.stdout.flush()
os._exit(1 if fallos else 0)
