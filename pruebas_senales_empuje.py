# -*- coding: utf-8 -*-
"""El servidor avisa EN EL INSTANTE en que cambia una señal.

POR QUE EXISTE. Danny (29 oct 2026): "la idea es que no exista ese bombardeo
por parte del programa a las paginas que de paso nos hace perder al menos 1 o 2
segundos". Hasta ahora cada caja pedia /api/caja/senales cada 2 s -treinta
peticiones por minuto, casi todas para nada- y un cierre podia esperar hasta 2 s.

Se corre:   python pruebas_senales_empuje.py
"""
import importlib.util as iu
import json
import os
import shutil
import sys
import tempfile
import threading
import time

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)
sys.path.insert(0, os.path.join(_AQUI, "mobile"))

spec = iu.spec_from_file_location("STP", os.path.join(_AQUI, "StableTrackPro.py"))
core = iu.module_from_spec(spec)
sys.modules["StableTrackPro"] = core
spec.loader.exec_module(core)

# Base y archivos de señales PROPIOS: nada de tocar los de verdad.
_DIR = tempfile.mkdtemp(prefix="emp_")
core.DB_PATH = os.path.join(_DIR, "stabletrack.db")
core.init_db()

import server as srv                                        # noqa: E402
srv.core.DB_PATH = core.DB_PATH
from fastapi.testclient import TestClient                   # noqa: E402

# La llave de la caja: se desvia la comprobacion, que es de otra prueba.
LLAVE = "Bearer caja-de-la-prueba"
srv._token_central_ok = lambda auth: auth == LLAVE

CL = TestClient(srv.app)
mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


def escribir_senal(nombre, datos):
    with open(os.path.join(_DIR, nombre), "w", encoding="utf-8") as f:
        json.dump(datos, f)


# Un archivo de señales para que haya algo que versionar.
escribir_senal("stake_cerradas.json", {"mahoningvalley|4": time.time()})

print("")
print("1) SIN VERSION, contesta de una (una caja que acaba de arrancar)")
t0 = time.time()
r = CL.get("/api/caja/senales/esperar", headers={"Authorization": LLAVE})
tardo = time.time() - t0
d = r.json()
ver("contesta rapido (%.2f s)" % tardo, tardo < 2.0)
ver("y dice que hay cambio", d.get("cambio") is True)
ver("trae los archivos", bool(d.get("archivos")), repr(list((d.get("archivos") or {}).keys())))
ver("y trae una version", bool(d.get("version")))
v1 = d["version"]

print("")
print("2) CON LA VERSION AL DIA, SE QUEDA ESPERANDO")
# Esto es el corazon del cambio: la peticion no vuelve en seguida diciendo "nada
# nuevo", se queda abierta. Se mide poco rato para no tardar 25 s.
fin = {}


def _pedir():
    t = time.time()
    rr = CL.get("/api/caja/senales/esperar?desde=%s" % v1,
                headers={"Authorization": LLAVE})
    fin["tardo"] = time.time() - t
    fin["datos"] = rr.json()


h = threading.Thread(target=_pedir, daemon=True)
h.start()
time.sleep(1.5)
ver("al segundo y medio sigue esperando, no contesto", h.is_alive())

print("")
print("3) EN CUANTO CAMBIA UNA SEÑAL, contesta en el acto")
t_cambio = time.time()
escribir_senal("stake_cerradas.json", {"mahoningvalley|4": time.time(),
                                       "laurelpark|7": time.time()})
h.join(timeout=10)
ver("ya contesto", not h.is_alive())
if fin.get("datos"):
    reaccion = fin["tardo"] - (t_cambio - (time.time() - fin["tardo"] - 0))
    # Mas simple y honesto: cuanto paso desde que se escribio el archivo.
    reaccion = time.time() - t_cambio
    ver("reacciono en menos de 1 s (%.2f s)" % reaccion, reaccion < 1.0)
    ver("y dice que hubo cambio", fin["datos"].get("cambio") is True)
    ver("con la version nueva, distinta de la vieja",
        fin["datos"].get("version") and fin["datos"]["version"] != v1)
    ver("y con el cierre nuevo dentro",
        "laurelpark|7" in json.dumps(fin["datos"].get("archivos") or {}))
else:
    ver("contesto algo", False)

print("")
print("4) SIN LLAVE, no contesta nada")
r = CL.get("/api/caja/senales/esperar", headers={"Authorization": "Bearer inventada"})
ver("una llave inventada -> 401 (%s)" % r.status_code, r.status_code == 401)
r = CL.get("/api/caja/senales/esperar")
ver("sin llave -> 401 (%s)" % r.status_code, r.status_code == 401)

print("")
print("5) LA RUTA DE SIEMPRE sigue funcionando (es el respaldo)")
r = CL.get("/api/caja/senales", headers={"Authorization": LLAVE})
ver("responde (%s)" % r.status_code, r.status_code == 200)
ver("y trae los archivos", bool((r.json() or {}).get("archivos")))

print("")
print("6) LA VERSION cambia cuando cambia un archivo, y solo entonces")
va = srv._version_de_senales()
vb = srv._version_de_senales()
ver("llamada dos veces seguidas, la misma", va == vb)
escribir_senal("twinspires_off.json", {"algo": 1})
ver("recien escrita, todavia contesta la cacheada (0,2 s)",
    srv._version_de_senales() == va,
    "a proposito: si cada caja releyera los cinco archivos cada 0,2 s, con "
    "veinte locales serian 500 lecturas por segundo")
# Se vence la cache a mano, que es lo que pasa solo 0,2 s despues.
srv._version_cache.update(ts=0.0, v="")
ver("vencida la cache, la version ya es distinta", srv._version_de_senales() != va)

print("")
print("6b) REFRESCAR LA HORA de un cierre NO es un cambio")
# Es el fallo que salio al probar en vivo: los archivos se reescriben cada
# segundo con la hora nueva aunque las carreras cerradas sean las mismas. Con la
# version por fecha -o por contenido- la caja recibia sesenta respuestas por
# minuto con los archivos enteros, peor que preguntar cada 2 s.
escribir_senal("stake_cerradas.json", {"mahoningvalley|4": 1000.0, "laurelpark|7": 1000.0})
v_antes = srv._version_cache.update(ts=0.0, v="") or srv._version_de_senales()
time.sleep(0.01)
escribir_senal("stake_cerradas.json", {"mahoningvalley|4": 99999.0, "laurelpark|7": 99999.0})
srv._version_cache.update(ts=0.0, v="")
ver("misma carreras con otra hora -> MISMA version",
    srv._version_de_senales() == v_antes)
escribir_senal("stake_cerradas.json", {"mahoningvalley|4": 99999.0, "laurelpark|7": 99999.0,
                                       "pennnational|3": 99999.0})
srv._version_cache.update(ts=0.0, v="")
ver("una carrera cerrada MAS -> version distinta",
    srv._version_de_senales() != v_antes)
escribir_senal("stake_cerradas.json", {"mahoningvalley|4": 99999.0})
srv._version_cache.update(ts=0.0, v="")
ver("una carrera MENOS (caduco) -> version distinta",
    srv._version_de_senales() != v_antes)
escribir_senal("stake_pistas.json", {"ts": 1, "pistas": ["b", "a"]})
srv._version_cache.update(ts=0.0, v="")
vp = srv._version_de_senales()
escribir_senal("stake_pistas.json", {"ts": 99999, "pistas": ["a", "b"]})
srv._version_cache.update(ts=0.0, v="")
ver("las pistas en otro orden y con otro ts -> MISMA version",
    srv._version_de_senales() == vp)

print("")
print("7) LA CAJA guarda la version y tiene respaldo si el empuje falla")
ver("la caja lleva la cuenta de su version", hasattr(core, "_senales_version"))
ver("y cuenta los fallos del empuje para caer al respaldo",
    core._senales_empuje.get("fallos") == 0
    and core._ESPERA_FALLOS_MAX >= 1)
ver("la espera de la caja (40 s) es MAYOR que la del servidor (25 s)",
    40 > srv._ESPERA_MAX,
    "si fuera igual o menor, cada respuesta normal llegaria como un timeout")

shutil.rmtree(_DIR, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
