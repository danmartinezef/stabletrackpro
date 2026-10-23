# -*- coding: utf-8 -*-
"""Que NUNCA corran dos lectores a la vez — ni en Windows ni en Linux.

Es la prueba mas importante de la mudanza al servidor, y conviene decir por que.

Los dos lectores tenian su candado escrito SOLO para Windows (un mutex del
sistema), y las dos funciones terminaban igual:

    except Exception:
        return True          # "no pude poner el candado, arranca igual"

En Windows esa rama casi nunca se toca. En Linux se toca SIEMPRE, en la primera
linea, porque `ctypes.WinDLL` no existe. Resultado: al mudarnos al servidor los
dos lectores habrian arrancado **sin candado y sin avisar**.

Y eso no es un detalle de limpieza. Dos lectores machacando el mismo sitio es la
forma exacta del problema que le costo una IP a Danny; esta escrito en el propio
daemon de TwinSpires: *"insistir es lo que convierte un bloqueo temporal en
definitivo"*.

Esta prueba levanta procesos de verdad y comprueba que el segundo NO entra.
Corre igual en Windows y en Linux, que es justo lo que hay que demostrar.

    python auditoria_candado.py
"""
import os
import subprocess
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_AQUI, "STScrap"))

import candado_unico

fallos = []


def ok(cond, que, detalle=""):
    print(("  OK    " if cond else "  FALLA ") + que
          + (("\n        " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(que)


# El hijo intenta tomar el mismo candado y dice si pudo.
_HIJO = """
import os, sys, time
sys.path.insert(0, %r)
import candado_unico
tomado = candado_unico.adquirir(%r)
print("TOMADO" if tomado else "OCUPADO", flush=True)
if tomado:
    time.sleep(%d)
"""

_NOMBRE = "prueba_%d" % os.getpid()
_RUTA = os.path.join(_AQUI, "STScrap")

print("=" * 70)
print("  UN SOLO LECTOR A LA VEZ  ·  %s" % sys.platform)
print("=" * 70)
print()

print("1. EL PRIMERO ENTRA")
primero = subprocess.Popen(
    [sys.executable, "-c", _HIJO % (_RUTA, _NOMBRE, 25)],
    stdout=subprocess.PIPE, text=True)
linea = (primero.stdout.readline() or "").strip()
ok(linea == "TOMADO", "el primer proceso se queda con el candado",
   "dijo %r" % linea)

print()
print("2. EL SEGUNDO **NO** ENTRA  (esto es lo que fallaba en Linux)")
segundo = subprocess.run(
    [sys.executable, "-c", _HIJO % (_RUTA, _NOMBRE, 0)],
    capture_output=True, text=True, timeout=60)
salida = (segundo.stdout or "").strip()
ok(salida == "OCUPADO", "el segundo proceso se queda fuera",
   "dijo %r — si dice TOMADO, hay DOS lectores corriendo" % salida)

print()
print("3. AL MORIR EL PRIMERO, EL CANDADO SE SUELTA SOLO")
# Se mata de golpe, sin dejarle limpiar nada: es el caso real (se cae, lo matan,
# se apaga el equipo). Un candado de archivo con PID se quedaria puesto para
# siempre; el mutex y el flock los suelta el sistema.
primero.kill()
primero.wait(timeout=20)
time.sleep(1.5)
tercero = subprocess.run(
    [sys.executable, "-c", _HIJO % (_RUTA, _NOMBRE, 0)],
    capture_output=True, text=True, timeout=60)
salida3 = (tercero.stdout or "").strip()
ok(salida3 == "TOMADO", "despues de morir el dueño, otro puede entrar",
   "dijo %r — el candado quedo huerfano y habria que borrarlo a mano" % salida3)

print()
print("4. LOS DOS LECTORES DE VERDAD USAN ESTE CANDADO")
import io
for archivo, etiqueta in (("STScrap/daemon_stake.py", "stake"),
                          ("STScrap/daemon_twinspires.py", "twinspires")):
    _src = io.open(os.path.join(_AQUI, archivo), encoding="utf-8").read()
    ok("candado_unico.adquirir(%r)" % etiqueta in _src.replace('"', "'"),
       "%s pide el candado a candado_unico" % archivo)
    ok("CreateMutexW" not in _src,
       "%s ya no tiene el mutex de Windows suelto" % archivo)

print()
print("5. NINGUNA RENDICION EN SILENCIO")
# ESTE ERA EL FALLO ORIGINAL, letra por letra:
#
#     except Exception:
#         return True
#
# Un `except` que se rinde y deja arrancar SIN DECIR NADA. En Windows casi
# nunca se tocaba; en Linux se tocaba siempre. Lo que se vigila aqui no es
# cuantos `return True` hay —los de exito son legitimos— sino que ninguno
# cuelgue de un `except` mudo.
import ast


def _except_mudos(ruta):
    """Lineas donde un `except` solo hace `return True`, sin decir nada.

    Con AST y no con texto: buscandolo con una expresion regular, la primera
    version de esta prueba se señalaba a si misma — encontraba el ejemplo del
    fallo citado DENTRO del comentario que lo explica. Una prueba que lee prosa
    y la confunde con codigo es una prueba que no se puede creer.
    """
    arbol = ast.parse(io.open(ruta, encoding="utf-8").read())
    malos = []
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Try):
            continue
        for manejador in nodo.handlers:
            cuerpo = [x for x in manejador.body if not isinstance(x, ast.Pass)]
            if (len(cuerpo) == 1 and isinstance(cuerpo[0], ast.Return)
                    and isinstance(cuerpo[0].value, ast.Constant)
                    and cuerpo[0].value.value is True):
                malos.append(manejador.lineno)
    return malos


for archivo in ("STScrap/candado_unico.py", "STScrap/daemon_stake.py",
                "STScrap/daemon_twinspires.py"):
    _m = _except_mudos(os.path.join(_AQUI, archivo))
    ok(not _m, "%s: ningun `except` se rinde sin avisar" % archivo,
       "lineas %s — es el fallo original tal cual" % _m)

print()
print("=" * 70)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
sys.exit(1 if fallos else 0)
