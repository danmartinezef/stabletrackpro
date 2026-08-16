#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Mantiene vivo el servidor móvil. Se arranca UNA vez y se olvida.

    pythonw servidor_movil.pyw

Existe porque el servidor se caía "a cada rato": no se rompía solo, se caía cada
vez que alguien tocaba el código y tenía que reiniciarlo a mano. Da igual la
causa — para quien está usando el teléfono el efecto es el mismo. Este vigilante
lo levanta de nuevo en menos de dos segundos, pase lo que pase.

Qué hace:
  · lo arranca y se queda mirando
  · si el proceso muere, lo vuelve a levantar
  · si el proceso vive pero NO contesta (colgado), lo mata y lo levanta
  · si se cae muchas veces seguidas, espera más entre intentos en vez de
    machacar — un bucle de reinicios hace más daño que la caída (ya pasó con el
    vigilante de TwinSpires: 37 intentos en una noche)
  · deja un registro de cada caída, para saber POR QUÉ se cayó
"""

import os
import subprocess
import sys
import time
import urllib.request

DIR = os.path.dirname(os.path.abspath(__file__))
PUERTO = 8100
LOG = os.path.join(DIR, "servidor_movil.log")

ESPERA_OK = 5          # cada cuánto se comprueba, con todo bien
ESPERA_MIN = 2         # cuánto se espera antes de volver a levantarlo
ESPERA_MAX = 60        # tope, para no machacar si algo está roto de verdad
FALLOS_PARA_FRENAR = 3 # a partir de acá, la espera crece


def apuntar(texto):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), texto))
    except Exception:
        pass


def _python():
    """El python del entorno del proyecto, no el del sistema: el del sistema no
    tiene instaladas las librerías."""
    for rel in (r".venv\Scripts\pythonw.exe", r".venv\Scripts\python.exe"):
        ruta = os.path.join(DIR, rel)
        if os.path.exists(ruta):
            return ruta
    return sys.executable


def contesta():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/" % PUERTO, timeout=6) as r:
            return r.status < 500
    except Exception:
        return False


def levantar():
    banderas = 0
    if os.name == "nt":
        banderas = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(
        [_python(), os.path.join("mobile", "server.py")],
        cwd=DIR, creationflags=banderas,
        stdout=open(os.path.join(DIR, "_srv_out.txt"), "a", encoding="utf-8", errors="replace"),
        stderr=open(os.path.join(DIR, "_srv_err.txt"), "a", encoding="utf-8", errors="replace"))


def main():
    apuntar("vigilante arrancado")
    proc = None
    fallos = 0
    while True:
        try:
            murio = proc is None or proc.poll() is not None
            # Colgado cuenta como caído: un proceso vivo que no contesta es peor
            # que uno muerto, porque nadie se entera hasta que alguien lo usa.
            colgado = (not murio) and (not contesta())
            if murio or colgado:
                fallos += 1
                motivo = "el proceso murió" if murio else "vivo pero no contesta"
                apuntar("caído (%s) — intento %d" % (motivo, fallos))
                if colgado:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                espera = ESPERA_MIN
                if fallos > FALLOS_PARA_FRENAR:
                    espera = min(ESPERA_MIN * 2 ** (fallos - FALLOS_PARA_FRENAR), ESPERA_MAX)
                    apuntar("van %d caídas seguidas: se espera %ds antes de reintentar"
                            % (fallos, espera))
                time.sleep(espera)
                proc = levantar()
                time.sleep(ESPERA_MIN)
                if contesta():
                    apuntar("levantado y contestando")
                    fallos = 0
            else:
                fallos = 0
            time.sleep(ESPERA_OK)
        except KeyboardInterrupt:
            break
        except Exception as e:
            apuntar("el propio vigilante falló: %r" % (e,))
            time.sleep(ESPERA_MAX)
    try:
        if proc:
            proc.kill()
    except Exception:
        pass
    apuntar("vigilante detenido")


if __name__ == "__main__":
    main()
