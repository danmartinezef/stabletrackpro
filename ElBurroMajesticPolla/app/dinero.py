# -*- coding: utf-8 -*-
"""LA PLATA: cómo se escribe y en qué monedas.

UN SOLO SITIO PARA TODO EL SISTEMA
----------------------------------
La misma cifra sale en la pantalla, en el PDF y en los mensajes de Telegram.
Si cada uno la escribe a su manera, tarde o temprano una dice 1,200 y otra
1.200 y alguien pregunta si son mil doscientos o uno coma dos. Así que se
escribe aquí y los tres la piden aquí.

CÓMO SE ESCRIBEN LAS CIFRAS
---------------------------
Como se escriben en Venezuela y en Colombia: el PUNTO separa los miles y la
COMA los decimales.

    1.200,00        mil doscientos
    1.234.567,50    un millón doscientos treinta y cuatro mil...

Python escribe al revés —1,200.00—, así que hay que darle la vuelta a mano.
No se usa `locale` a propósito: depende de qué idiomas tenga instalados la
máquina, y el servidor es un Ubuntu pelado donde el español puede no estar.
Una cifra que cambia de forma según el servidor donde corra no es una cifra,
es una sorpresa.

LAS MONEDAS
-----------
Dos: pesos colombianos y dólares. No es una lista cerrada por capricho:
escribir la moneda a mano dejaba entrar "usd", "Usd", "dolares" y "$" como si fueran
cuatro monedas distintas, y después no hay manera de sumar lo cobrado.
"""
from __future__ import annotations

# DELANTE DE LA CIFRA VA LA SIGLA, NO EL SÍMBOLO.
#
# Se probó con símbolos y no sirve: el peso colombiano y el dólar usan los dos
# el signo «$», así que «$ 1.200» no dice si son mil doscientos dólares o mil
# doscientos pesos, que no se parecen en nada. Inventarse un «COL$» tampoco
# vale: COL no es la sigla de ninguna moneda y el que la lea va a dudar.
#
# Las siglas de verdad son tres letras y están en una norma internacional
# (ISO 4217). Son las que usa un banco, las que salen en una transferencia y
# las que no se pueden confundir:
#
#     USD   dólares estadounidenses
#     VES   bolívares
#     COP   pesos colombianos
#
# {código: (cómo se llama, qué se pone delante de la cifra)}
# Dos, que son con las que se cobra. Los bolívares estuvieron y salieron:
# la polla se lleva desde Colombia y nadie pagaba en bolívares, así que era
# una opción más que equivocarse al escoger.
MONEDAS: dict[str, tuple[str, str]] = {
    "COP": ("Pesos colombianos", "COP"),
    "USD": ("Dólares", "USD"),
}

POR_DEFECTO = "COP"


def moneda_valida(codigo: str) -> str:
    """El código de moneda, o el de por defecto si no es ninguno de los tres."""
    cod = (codigo or "").strip().upper()
    # «BS» y «BSS» son como la gente escribe los bolívares; se aceptan y se
    # guardan como VES, que es el código de verdad.
    if cod in ("DOLARES", "DÓLARES", "DOLAR", "$"):
        return "USD"
    if cod in ("PESOS", "PESO"):
        return "COP"
    return cod if cod in MONEDAS else POR_DEFECTO


def simbolo(codigo: str) -> str:
    return MONEDAS[moneda_valida(codigo)][1]


def nombre(codigo: str) -> str:
    return MONEDAS[moneda_valida(codigo)][0]


def cifra(monto, decimales: int = 2) -> str:
    """1234567.5 -> «1.234.567,50». Punto para los miles, coma para el resto."""
    try:
        valor = float(monto or 0)
    except (TypeError, ValueError):
        valor = 0.0
    # Se formatea a la inglesa y se cambian los separadores de un golpe: si se
    # hiciera en dos pasos, el punto de los decimales se volvería a convertir.
    escrito = f"{valor:,.{decimales}f}"
    return escrito.translate(str.maketrans({",": ".", ".": ","}))


def plata(monto, codigo: str = POR_DEFECTO, decimales: int = 2) -> str:
    """«COP 1.200,00». Lo que se enseña en pantalla y se manda por Telegram."""
    return f"{simbolo(codigo)} {cifra(monto, decimales)}"


def para_escoger() -> list[dict]:
    """La lista para el desplegable: código y cómo se lee."""
    return [
        {"codigo": c, "nombre": n, "simbolo": s, "etiqueta": f"{n} ({c})"}
        for c, (n, s) in MONEDAS.items()
    ]
