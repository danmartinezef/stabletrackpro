# -*- coding: utf-8 -*-
"""Claves y sesiones, sin dependencias que se rompan al mudar de maquina.

No se usa passlib ni bcrypt a proposito: en Windows esas dos pelean entre
versiones y el dia de la mudanza al VPS no quiero descubrir que nadie puede
entrar. PBKDF2-SHA256 viene en la libreria estandar de Python, es el algoritmo
que recomienda el NIST para esto, y el formato del hash lleva dentro el numero
de vueltas, asi que se puede subir sin invalidar las claves viejas.

Las sesiones son fichas aleatorias guardadas en la base, no cookies firmadas:
asi "cerrar sesion" y "echar a un jugador" son un DELETE y surten efecto ya.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

VUELTAS = 260_000


def cifrar_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    bruto = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, VUELTAS)
    return f"pbkdf2_sha256${VUELTAS}${sal.hex()}${bruto.hex()}"


def clave_correcta(clave: str, guardado: str) -> bool:
    try:
        algoritmo, vueltas, sal_hex, esperado_hex = guardado.split("$")
        if algoritmo != "pbkdf2_sha256":
            return False
        bruto = hashlib.pbkdf2_hmac(
            "sha256", clave.encode("utf-8"), bytes.fromhex(sal_hex), int(vueltas)
        )
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(bruto.hex(), esperado_hex)


# UN HASH DE MENTIRA, PARA PERDER EL MISMO TIEMPO CUANDO EL USUARIO NO EXISTE.
#
# Comprobar una clave cuesta 260.000 vueltas; decir "ese usuario no existe" no
# cuesta nada. Esa diferencia se mide: probando mil nombres y cronometrando,
# cualquiera averigua cuales son cuentas de verdad, y con la lista de usuarios
# en la mano ya solo falta la clave. Asi que cuando el usuario no existe se
# comprueba la clave contra esto, que nunca casa, y se tarda lo mismo.
HASH_DE_MENTIRA = cifrar_clave(secrets.token_urlsafe(32))


def perder_el_tiempo(clave: str) -> None:
    """Tarda lo que tardaria comprobar una clave de verdad."""
    clave_correcta(clave, HASH_DE_MENTIRA)


def iguales(uno: str, otro: str) -> bool:
    """Compara sin delatar en que letra dejaron de parecerse."""
    return hmac.compare_digest(uno.encode("utf-8"), otro.encode("utf-8"))


def ficha_nueva() -> str:
    return secrets.token_urlsafe(32)


# Sin las letras y numeros que se confunden al dictarlos por telefono o al
# copiarlos de una captura: O con 0, I con 1, S con 5. El codigo se lo va a
# pasar Danny a la gente por WhatsApp o de viva voz.
LETRAS_CLARAS = "ABCDEFGHJKLMNPQRTUVWXYZ2346789"


def codigo_nuevo(largo: int = 8) -> str:
    """Un codigo de activacion: BURRO-K7Q3-M9XF, legible y facil de dictar."""
    bruto = "".join(secrets.choice(LETRAS_CLARAS) for _ in range(largo))
    return "-".join(bruto[i : i + 4] for i in range(0, largo, 4))
