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

# ARRANCAR TARDA, Y ESO NO ES ESTAR COLGADO.
#
# El servidor importa StableTrackPro entero antes de abrir el puerto, y eso lleva
# entre quince y treinta segundos. El vigilante esperaba DOS y, si no contestaba,
# en la vuelta siguiente lo daba por colgado y lo mataba. O sea que mataba
# sistemáticamente un servidor sano que solo estaba arrancando, y volvía a
# lanzarlo para matarlo otra vez.
#
# Se vio el 6 sep 2026 al ponerlo en marcha: dos muertes seguidas —"el proceso
# murió" y "vivo pero no contesta"— antes de quedarse quieto. Y cada muerte
# dejaba un orquestador huérfano corriendo, porque el servidor ya levanta a los
# colectores y a nadie se le mataba con él.
GRACIA_ARRANQUE = 90   # s de margen tras lanzarlo, antes de juzgarlo
# Entre una pregunta sin respuesta y la siguiente. Tres preguntas con este
# espacio son ~45 s de margen: mas que cualquier rato ocupado que se le conoce,
# y mucho menos de lo que tardaria alguien en notar que esta colgado de verdad.
ESPERA_SONDEO = 15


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


def matar(proc):
    """Mata el servidor Y TODO LO QUE COLGABA DE ÉL.

    `proc.kill()` a secas se lleva solo al padre. Desde que el servidor levanta a
    los colectores y al orquestador, eso dejaba hijos sueltos corriendo sin nadie
    que los vigilara — y al arrancar el servidor nuevo se sumaban a los viejos.
    Con /T se va el árbol entero.
    """
    if not proc:
        return
    try:
        if os.name == "nt":
            subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main():
    # UN SOLO VIGILANTE. Dos se pelearian a muerte: cada uno vigila el mismo
    # puerto, ve el servidor del otro, lo mata por "colgado" y levanta el suyo,
    # que el otro mata a su vez. Un bucle de reinicios hace mas dano que la
    # caida que se intenta evitar — ya paso con el vigilante de TwinSpires, 37
    # intentos en una noche.
    #
    # Hace falta ahora de verdad: desde el 6 sep 2026 esto lo arranca una tarea
    # programada al iniciar sesion, y mientras se termina de mudar el arranque
    # tambien puede lanzarlo la app. El candado es lo unico que impide que
    # coincidan. Los daemons ya lo tenian; este no.
    try:
        sys.path.insert(0, DIR)
        from instancia_unica import solo_una_copia
        if not solo_una_copia("servidor_movil"):
            apuntar("ya habia otro vigilante corriendo: este se retira")
            return
    except Exception as e:
        apuntar("no se pudo poner el candado (%r); se sigue igual" % (e,))
    apuntar("vigilante arrancado")
    proc = None
    fallos = 0
    lanzado = 0.0          # cuándo se lanzó el que está corriendo
    while True:
        try:
            murio = proc is None or proc.poll() is not None
            # Colgado cuenta como caído: un proceso vivo que no contesta es peor
            # que uno muerto, porque nadie se entera hasta que alguien lo usa.
            #
            # PERO SOLO PASADA LA GRACIA. Un servidor recién lanzado que todavía
            # no contesta no está colgado: está arrancando. Ver GRACIA_ARRANQUE.
            arrancando = (time.time() - lanzado) < GRACIA_ARRANQUE
            # ── OCUPADO NO ES COLGADO ───────────────────────────────────────
            #
            # Danny (19 sep 2026): "revisa eso del servidor central y busca
            # arreglarlo".
            #
            # Aqui se preguntaba UNA vez, con 6 segundos de plazo, y si no
            # contestaba se daba por colgado y se lo mataba. Pero el servidor
            # tiene ratos legitimamente ocupados —comprimir el respaldo diario de
            # la base, bajarse la cartelera de TVG (4,6 s de por si), la vuelta
            # del orquestador— en los que puede tardar mas de seis segundos sin
            # estar roto.
            #
            # Y matarlo no es gratis: `matar()` se lleva por delante TODO lo que
            # colgaba de el, o sea los cuatro colectores. El 19 sep el registro
            # mostraba siete caidas en una tarde, cada una tumbando a Stake y a
            # TwinSpires con ella. El vigilante estaba causando justo lo que
            # existe para evitar.
            #
            # Ahora hacen falta TRES preguntas seguidas sin respuesta, separadas
            # entre si, antes de tocarlo. Un proceso MUERTO se repone al instante
            # como siempre: eso no admite paciencia.
            colgado = False
            if (not murio) and (not arrancando) and (not contesta()):
                for _intento in range(2):
                    time.sleep(ESPERA_SONDEO)
                    if proc.poll() is not None:
                        break                      # se murio mientras mirabamos
                    if contesta():
                        break                      # solo estaba ocupado
                else:
                    colgado = proc.poll() is None
            if murio or colgado:
                fallos += 1
                # ARRANCAR NO ES CAERSE. En la primera vuelta no hay proceso
                # todavia, y esto anotaba "caído (el proceso murió) — intento 1"
                # como si algo hubiera fallado. Este registro existe para saber
                # POR QUÉ se cayó el servidor: si la primera línea de cada
                # arranque dice que se cayó, deja de servir para eso.
                if proc is None:
                    apuntar("el servidor no estaba corriendo: se levanta")
                else:
                    motivo = ("el proceso murió" if murio
                              else "vivo pero no contestó en 3 intentos (~45 s)")
                    apuntar("caído (%s) — intento %d" % (motivo, fallos))
                if colgado:
                    matar(proc)
                espera = ESPERA_MIN
                if fallos > FALLOS_PARA_FRENAR:
                    espera = min(ESPERA_MIN * 2 ** (fallos - FALLOS_PARA_FRENAR), ESPERA_MAX)
                    apuntar("van %d caídas seguidas: se espera %ds antes de reintentar"
                            % (fallos, espera))
                time.sleep(espera)
                proc = levantar()
                lanzado = time.time()
                # Se le espera DE VERDAD, comprobando cada dos segundos hasta que
                # conteste o se acabe la gracia. Antes se miraba una sola vez a
                # los dos segundos: nunca daba tiempo, así que nunca se anotaba
                # "levantado y contestando" y el contador de fallos no se
                # reiniciaba — con lo que la espera entre intentos iba creciendo
                # aunque el servidor estuviera perfecto.
                while (time.time() - lanzado) < GRACIA_ARRANQUE:
                    if proc.poll() is not None:
                        break                     # se murió solo; se ve arriba
                    if contesta():
                        apuntar("levantado y contestando (%ds)"
                                % int(time.time() - lanzado))
                        fallos = 0
                        break
                    time.sleep(ESPERA_MIN)
                else:
                    apuntar("lanzado, pero no contestó en %ds" % GRACIA_ARRANQUE)
            else:
                fallos = 0
            time.sleep(ESPERA_OK)
        except KeyboardInterrupt:
            break
        except Exception as e:
            apuntar("el propio vigilante falló: %r" % (e,))
            time.sleep(ESPERA_MAX)
    matar(proc)
    apuntar("vigilante detenido")


if __name__ == "__main__":
    main()
