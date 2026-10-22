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


def ficha_nueva() -> str:
    return secrets.token_urlsafe(32)
