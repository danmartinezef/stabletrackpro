# -*- coding: utf-8 -*-
"""CUÁNTAS VECES SE PUEDE FALLAR LA CLAVE ANTES DE QUE SE CIERRE LA PUERTA.

El problema que resuelve es viejo y aburrido: una clave de seis letras se
adivina probando, y probar no cuesta nada cuando el servidor contesta mil
veces por segundo. Con esto, a partir del quinto fallo la puerta se queda
cerrada un rato para ESE usuario, y probar deja de ser gratis.

POR QUÉ POR USUARIO Y TAMBIÉN POR DIRECCIÓN
-------------------------------------------
Por usuario solo, cualquiera puede dejar fuera a otro a propósito: falla
cinco veces con el nombre de Juan y Juan no entra. Por dirección solo, no
sirve de nada cuando el que prueba va cambiando de red. Así que se cuentan
las dos cosas y se cierra la que se pase, con un límite más alto para la
dirección, que es la que comparte toda una casa.

POR QUÉ EN MEMORIA Y NO EN LA BASE
----------------------------------
Porque reiniciar el servidor borra la cuenta de intentos, y eso está bien:
el que estaba probando ya perdió su racha, y el que se equivocó tres veces
no arrastra el castigo para siempre. Guardarlo en la base sería escribir en
disco en cada intento fallido, que es justo lo que quiere el que ataca.

En el VPS, con un solo proceso de uvicorn, esto es exacto. Si algún día hay
varios procesos, cada uno llevará su cuenta y el límite real será el que se
ponga aquí multiplicado por el número de procesos; cuando llegue ese día se
pasa a la base o a Redis y ya.
"""
from __future__ import annotations

import time

# Cuántos fallos se aguantan y cuánto dura el castigo.
FALLOS_POR_USUARIO = 5
FALLOS_POR_DIRECCION = 20
VENTANA_SEG = 15 * 60
CASTIGO_SEG = 10 * 60

# {clave: [cuántos, cuándo fue el primero, hasta cuándo está cerrado]}
_cuenta: dict[str, list[float]] = {}


def _limpiar(ahora: float) -> None:
    """Saca lo que ya no sirve. Si no, esto crece para siempre."""
    viejos = [
        k
        for k, (_, primero, hasta) in _cuenta.items()
        if ahora - primero > VENTANA_SEG and ahora > hasta
    ]
    for k in viejos:
        _cuenta.pop(k, None)


def _cerrado(clave: str, ahora: float) -> int:
    fila = _cuenta.get(clave)
    if fila is None:
        return 0
    return max(0, int(fila[2] - ahora))


def cuanto_falta(usuario: str, direccion: str) -> int:
    """Siempre 0: ya no se cierra la puerta por fallar la clave.

    Se deja la funcion en pie para no romper a quien la llame, y porque el
    dia que esto deje de ser un grupo de conocidos basta con devolver otra
    vez lo que calcula `_cerrado`.
    """
    _limpiar(time.time())
    return 0


def _apuntar(clave: str, tope: int, ahora: float) -> None:
    cuantos, primero, hasta = _cuenta.get(clave, [0, ahora, 0.0])
    if ahora - primero > VENTANA_SEG:
        cuantos, primero = 0, ahora
    cuantos += 1
    if cuantos >= tope:
        hasta = ahora + CASTIGO_SEG
        cuantos, primero = 0, ahora
    _cuenta[clave] = [cuantos, primero, hasta]


def fallo(usuario: str, direccion: str) -> None:
    """Un intento que no era. Se cuenta para el usuario y para la dirección."""
    ahora = time.time()
    _apuntar("u:" + usuario.strip().casefold(), FALLOS_POR_USUARIO, ahora)
    _apuntar("d:" + direccion, FALLOS_POR_DIRECCION, ahora)


def acerto(usuario: str, direccion: str) -> None:
    """Entró bien: se le borra la racha de fallos."""
    _cuenta.pop("u:" + usuario.strip().casefold(), None)
    _cuenta.pop("d:" + direccion, None)


def olvidar_todo() -> None:
    """Para las pruebas: dejar la cuenta en cero."""
    _cuenta.clear()
