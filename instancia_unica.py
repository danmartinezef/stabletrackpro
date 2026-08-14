"""UN PROCESO, UNA SOLA COPIA.

Por qué existe: el 15 ago 2026 había 3 copias de `daemon_resultados` (302 MB entre
las tres) y 2 de `receptor_stake` corriendo a la vez. Solo `daemon_twinspires`
tenía candado, y por eso era el único que nunca se duplicaba.

Y no es solo memoria desperdiciada: tres daemons de resultados consultan lo mismo
tres veces —el triple de tráfico contra la fuente, que es como a uno lo bloquean—
y escriben en la misma base pisándose.

Usa un MUTEX de Windows, que es un objeto del kernel: es atómico e instantáneo, y
si el proceso muere el sistema lo suelta solo. Mirar la lista de procesos con
tasklist/PID-files no sirve: en esta máquina es lento y errático, y dejaba correr
duplicados igual.

Uso:

    from instancia_unica import solo_una_copia
    if not solo_una_copia("daemon_resultados"):
        print("Ya hay otra copia corriendo. Saliendo.")
        raise SystemExit

En sistemas que no son Windows devuelve True (deja pasar): el programa es de
Windows, y bloquear el arranque ahí sería peor que no tener candado.
"""
import sys

# El mutex se guarda vivo TODA la vida del proceso. Si se recolecta, Windows lo
# libera y otra copia puede arrancar — que es justo lo que queremos evitar.
_MUTEXES = []


def solo_una_copia(nombre: str) -> bool:
    """True si esta es la única copia. False si ya hay otra corriendo."""
    if not sys.platform.startswith("win"):
        return True
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return True
    ERROR_ALREADY_EXISTS = 183
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [wintypes.LPCVOID, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        # "Global\\" haría falta solo para cruzar sesiones de Windows; acá todo
        # corre en la sesión del usuario, y un mutex local no necesita permisos
        # especiales de administrador.
        h = k32.CreateMutexW(None, True, f"stabletrack_{nombre}_mutex")
        if not h:
            return True          # no se pudo crear: mejor dejar arrancar que bloquear
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            return False
        _MUTEXES.append(h)       # se conserva viva: NO cerrar
        return True
    except Exception:
        # Ante cualquier problema con el candado se deja arrancar. Un duplicado
        # gasta memoria; no arrancar deja al local sin la fuente.
        return True
