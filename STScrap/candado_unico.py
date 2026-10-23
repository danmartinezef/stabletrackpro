# -*- coding: utf-8 -*-
"""UN SOLO LECTOR A LA VEZ, en Windows y en Linux.

Por que existe este archivo
---------------------------
Los dos lectores —Stake y TwinSpires— tenian cada uno su propio candado, y los
dos estaban escritos SOLO para Windows, con un mutex del sistema. El final de
esas funciones era asi:

    except Exception:
        return True          # <- "no pude poner el candado, arranca igual"

En Windows eso casi nunca pasa. En Linux pasa SIEMPRE, en la primera linea:
`ctypes.WinDLL` no existe. O sea que al mudarnos al servidor los dos lectores
se habrian quedado **sin candado y sin avisar**, permitiendo que corrieran dos
a la vez.

Y eso no es un detalle: dos lectores a la vez machacando el sitio es la forma
EXACTA del problema que le costo una IP a Danny. Esta escrito en el propio
daemon de TwinSpires: *"insistir es lo que convierte un bloqueo temporal en
definitivo"*.

Como funciona en cada sistema
-----------------------------
  · Windows: el mutex con nombre de siempre. No se cambia lo que ya funciona.
  · Linux:   un archivo con `flock` exclusivo. Es mejor que un archivo de PID,
             porque el sistema SUELTA el candado solo cuando el proceso muere —
             aunque muera de golpe, sin poder limpiar nada. Un archivo de PID
             mal cerrado deja el candado puesto para siempre y hay que borrarlo
             a mano; esto no.

El descriptor se guarda en una variable de modulo a proposito: si se cierra, el
candado se suelta. Tiene que vivir lo que viva el proceso.
"""
import os
import sys
import tempfile

_HANDLE = {}          # nombre -> handle (Windows) o descriptor (Linux)


def adquirir(nombre: str) -> bool:
    """True si ESTE proceso se quedo con el candado; False si ya lo tiene otro.

    `nombre` identifica al lector, por ejemplo "stake" o "twinspires".

    Si algo falla de una forma que no sepamos interpretar, devuelve True —
    arrancar es menos malo que no arrancar— pero lo DICE por la salida, que es
    lo que no hacia la version vieja.
    """
    if nombre in _HANDLE:
        return True

    if sys.platform.startswith("win"):
        return _adquirir_windows(nombre)
    return _adquirir_posix(nombre)


def _adquirir_windows(nombre: str) -> bool:
    ERROR_ALREADY_EXISTS = 183
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPCVOID, wintypes.BOOL, wintypes.LPCWSTR]
        h = k32.CreateMutexW(None, False, "Local\\stabletrack_%s_daemon_v1" % nombre)
        err = ctypes.get_last_error()
        if not h:
            print("[CANDADO] no se pudo crear el mutex de %s: se arranca igual."
                  % nombre, flush=True)
            return True
        if err == ERROR_ALREADY_EXISTS:
            return False
        _HANDLE[nombre] = h
        return True
    except Exception as e:
        print("[CANDADO] fallo el candado de %s (%r): se arranca igual." % (nombre, e),
              flush=True)
        return True


def _adquirir_posix(nombre: str) -> bool:
    try:
        import fcntl
    except ImportError:
        print("[CANDADO] este sistema no tiene flock: %s arranca SIN candado."
              % nombre, flush=True)
        return True
    # En /tmp y no junto al programa: la carpeta del programa puede estar en un
    # disco de red o de solo lectura, y el candado tiene que poder escribirse
    # siempre. /tmp es local por definicion.
    ruta = os.path.join(tempfile.gettempdir(), "stabletrack_%s.lock" % nombre)
    try:
        fd = os.open(ruta, os.O_CREAT | os.O_RDWR, 0o644)
    except Exception as e:
        print("[CANDADO] no se pudo abrir %s (%r): se arranca igual." % (ruta, e),
              flush=True)
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return False                      # lo tiene otro: esto es un NO limpio
    try:
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
    except Exception:
        pass                              # el PID es informativo; el candado es el flock
    _HANDLE[nombre] = fd                  # NO cerrar: cerrarlo suelta el candado
    return True
