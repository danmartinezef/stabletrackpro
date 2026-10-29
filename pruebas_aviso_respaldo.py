# -*- coding: utf-8 -*-
"""El aviso del respaldo no se repite: una vez al dia, y cuando cambie.

POR QUE EXISTE. Danny (29 oct 2026): "es fastidioso que mande tantos avisos de
«La copia diaria de la base se esta guardando pero solo en el mismo disco», no
tienes que decirmelo 70 veces en el dia, basta con que me lo digas una sola vez
al dia o si eso cambia de alguna manera".

Se corre:   python pruebas_aviso_respaldo.py
"""
import importlib.util as iu
import os
import shutil
import sys
import tempfile

_AQUI = os.path.dirname(os.path.abspath(__file__))
spec = iu.spec_from_file_location("STP", os.path.join(_AQUI, "StableTrackPro.py"))
core = iu.module_from_spec(spec)
sys.path.insert(0, _AQUI)
spec.loader.exec_module(core)

base = tempfile.mkdtemp(prefix="res_")
core.DB_PATH = os.path.join(base, "stabletrack.db")
core.init_db()

mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


# Los avisos no salen de verdad: se cuentan.
MANDADOS = []
core.notificar_evento = lambda ev, txt, *a, **k: MANDADOS.append(ev)

# La marca se guarda de verdad, que es justo lo que se esta probando: antes
# vivia en la memoria del proceso y por eso cada arranque volvia a avisar.
_GUARDADO = {}
core.neg_get = lambda cid, k, d="": _GUARDADO.get((cid, k), d)
core.neg_set = lambda cid, k, v: _GUARDADO.__setitem__((cid, k), v)

# El dia se puede mover, para probar el "una vez al dia" sin esperar.
DIA = {"hoy": "2026-10-29 10:00:00"}
import datetime as _dt
core.ahora_colombia = lambda: _dt.datetime.strptime(DIA["hoy"], "%Y-%m-%d %H:%M:%S")

print("")
print("1) VA MAL: avisa UNA vez, y no mas en el dia")
MANDADOS[:] = []
ver("la primera vez avisa", core._avisar_estado_respaldo(False) is True)
ver("la segunda NO", core._avisar_estado_respaldo(False) is False)
for _ in range(68):
    core._avisar_estado_respaldo(False)
ver("ni las 70 veces del dia de Danny (%d avisos en total)" % len(MANDADOS),
    len(MANDADOS) == 1, repr(MANDADOS))

print("")
print("2) UN REINICIO no vuelve a avisar")
# Esto es el fallo: la guarda vivia en la memoria del proceso. Se simula un
# arranque nuevo volviendo a cargar el modulo; la marca esta en la base.
spec2 = iu.spec_from_file_location("STP2", os.path.join(_AQUI, "StableTrackPro.py"))
core2 = iu.module_from_spec(spec2)
spec2.loader.exec_module(core2)
core2.DB_PATH = core.DB_PATH
core2.notificar_evento = lambda ev, txt, *a, **k: MANDADOS.append("reinicio:" + ev)
core2.neg_get = core.neg_get
core2.neg_set = core.neg_set
core2.ahora_colombia = core.ahora_colombia
ver("tras reiniciar sigue callado", core2._avisar_estado_respaldo(False) is False)
ver("y no se colo ningun aviso (%d)" % len(MANDADOS), len(MANDADOS) == 1)

print("")
print("3) AL DIA SIGUIENTE, lo recuerda UNA vez")
DIA["hoy"] = "2026-10-30 09:00:00"
ver("el dia nuevo avisa", core._avisar_estado_respaldo(False) is True)
ver("y despues se calla otra vez", core._avisar_estado_respaldo(False) is False)
ver("dos dias, dos avisos (%d)" % len(MANDADOS), len(MANDADOS) == 2)

print("")
print("4) SI SE ARREGLA, lo dice EN EL MOMENTO y una sola vez")
MANDADOS[:] = []
ver("al pasar a bien, avisa", core._avisar_estado_respaldo(True) is True)
ver("y el aviso dice que YA sale del disco",
    MANDADOS and "ya sale" in MANDADOS[0].lower(), repr(MANDADOS))
ver("estando bien, no se repite", core._avisar_estado_respaldo(True) is False)
DIA["hoy"] = "2026-10-31 09:00:00"
ver("ni al dia siguiente: que funcione no se avisa a diario",
    core._avisar_estado_respaldo(True) is False)

print("")
print("5) SI SE VUELVE A ROMPER, avisa en el momento sin esperar al dia")
MANDADOS[:] = []
ver("al volver a fallar, avisa ya", core._avisar_estado_respaldo(False) is True)
ver("y es el aviso de que NO sale del disco",
    MANDADOS and "no sale" in MANDADOS[0].lower(), repr(MANDADOS))

shutil.rmtree(base, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
