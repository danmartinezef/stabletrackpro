# -*- coding: utf-8 -*-
"""El contador de Stake: se usa para mostrar y NUNCA para cerrar.

POR QUE EXISTE. Danny (29 oct 2026): "el contador de Stake esta como mas
adelantado que el que usa actualmente y cuando llega a 0, sube automaticamente a
casi un minuto de retraso porque es donde va Stake. ¿Sera que para las pistas en
Stake usamos especificamente su contador?".

Se corre:   python pruebas_contador_stake.py
"""
import importlib.util as iu
import json
import os
import shutil
import sys
import tempfile
import time

_AQUI = os.path.dirname(os.path.abspath(__file__))
spec = iu.spec_from_file_location("STP", os.path.join(_AQUI, "StableTrackPro.py"))
core = iu.module_from_spec(spec)
sys.path.insert(0, _AQUI)
spec.loader.exec_module(core)

base = tempfile.mkdtemp(prefix="mtp_")
core._STAKE_MTP_PATH = os.path.join(base, "stake_mtp.json")
core._STAKE_CERRADAS_PATH = getattr(core, "_STAKE_CERRADAS_PATH", None)
core.HIPODROMOS = [{"codigo": "MVD", "nombre": "Mahoning Valley"}]

mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


def escribir(mtp):
    with open(core._STAKE_MTP_PATH, "w", encoding="utf-8") as f:
        json.dump({"ts": time.time(), "mtp": mtp}, f)
    core._stake_mtp_cache["mtime"] = None      # que lo relea


# Stake cubre MVD. Se finge lo que Stake esta mostrando, no la decision:
# `_stake_cubre` compara el NOMBRE de la pista contra esa lista, y esa
# comparacion -que es la que se esta probando- sigue siendo la de verdad.
#
# Hay que neutralizar `_pista_sin_stake` porque `_stake_cubre` lo llama primero
# para refrescar la cache compartida, y al hacerlo la volveria a leer del disco
# -donde en esta prueba no hay nada- borrando lo que se acaba de poner.
core._pista_sin_stake = lambda cod: False
core._sin_stake_cache.update({"ts": time.time() + 9999, "manual": frozenset(),
                              # YA NORMALIZADOS, que es como los deja
                              # `_pista_sin_stake`: con el guion de "mahoning-valley"
                              # la comparacion de `_stake_cubre` no encaja, y la
                              # prueba acusaba al programa de un fallo que era suyo.
                              "stake": ["mahoningvalley", "laurelpark"]})

print("")
print("1) CON EL CONTADOR DE STAKE, se usa el de Stake")
escribir({"mahoningvalley|5": time.time() + 222})
v = core._stake_mtp_de("MVD", 5)
ver("da los segundos que faltan (%r, esperaba ~222)" % v,
    v is not None and 215 <= v <= 222)

print("")
print("2) SI STAKE NO SABE DE ESA CARRERA, no inventa")
ver("carrera que no esta -> None (%r)" % core._stake_mtp_de("MVD", 9),
    core._stake_mtp_de("MVD", 9) is None)

print("")
print("3) SI STAKE NO CUBRE LA PISTA, no se usa su contador")
# Es la regla de siempre: si Stake no reporta esa pista, su numero no existe y
# hay que quedarse con el de TVG.
core.HIPODROMOS = [{"codigo": "XXX", "nombre": "Pista Inventada"}]
escribir({"pistainventada|3": time.time() + 100})
ver("pista fuera de Stake -> None (%r)" % core._stake_mtp_de("XXX", 3),
    core._stake_mtp_de("XXX", 3) is None)
core.HIPODROMOS = [{"codigo": "MVD", "nombre": "Mahoning Valley"}]

print("")
print("4) UN DATO ABSURDO se descarta, no se pinta")
escribir({"mahoningvalley|5": time.time() + 99999})
ver("mas de dos horas -> None (%r)" % core._stake_mtp_de("MVD", 5),
    core._stake_mtp_de("MVD", 5) is None)

print("")
print("5) PASADA LA HORA da 0, no un negativo")
escribir({"mahoningvalley|5": time.time() - 90})
ver("ya paso -> 0 (%r)" % core._stake_mtp_de("MVD", 5),
    core._stake_mtp_de("MVD", 5) == 0)

print("")
print("6) SIN ARCHIVO, no revienta")
os.remove(core._STAKE_MTP_PATH)
core._stake_mtp_cache["mtime"] = None
ver("sin archivo -> None (%r)" % core._stake_mtp_de("MVD", 5),
    core._stake_mtp_de("MVD", 5) is None)
escribir({"roto": "no es un numero", "mahoningvalley|5": "tampoco"})
ver("con basura dentro -> None (%r)" % core._stake_mtp_de("MVD", 5),
    core._stake_mtp_de("MVD", 5) is None)

print("")
print("7) Y LO QUE DE VERDAD IMPORTA: el contador NO CIERRA")
# Aunque el contador diga 0 -o diga que ya paso-, la carrera solo cierra si
# llega la senal "Closed". Un contador sacado de una pagina no puede tener
# permiso para cerrar una carrera.
escribir({"mahoningvalley|7": time.time() - 600})
ver("el contador dice que paso hace rato (%r)" % core._stake_mtp_de("MVD", 7),
    core._stake_mtp_de("MVD", 7) == 0)
ver("y AUN ASI Stake no la da por cerrada",
    core._stake_esta_cerrada("MVD", 7) is False)
# Y el viaje de las senales lo lleva como archivo normal, no como cierre.
ver("el archivo viaja a la caja", "stake_mtp.json" in core._SENALES_DE_LA_CAJA)
ver("y con frescura corta (%s s)" % core._SENALES_FRESCO.get("stake_mtp.json"),
    core._SENALES_FRESCO.get("stake_mtp.json") == 20)
ver("no esta entre los archivos que se funden como cierres",
    "stake_mtp.json" not in ("stake_cerradas.json", "carreras_suspendidas.json"))

shutil.rmtree(base, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
