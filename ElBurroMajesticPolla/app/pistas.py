# -*- coding: utf-8 -*-
"""DE DÓNDE ES CADA HIPÓDROMO. Aquí sólo corren Estados Unidos y Canadá.

Esta polla es de allá y de ningún otro sitio. No es un capricho: las pistas de
Australia o Suecia corren de madrugada hora de Venezuela, con caballos que
nadie del grupo conoce. Ofrecerlas es invitar a un lío.

CÓMO SE SABE, QUE TIENE SU MIGA
-------------------------------
Lo primero que probé fue la columna «país» de la lista de hipódromos, y NO
SIRVE: vale "USA" por defecto, así que Flemington, Eagle Farm y Toowoomba
—australianas las tres— figuran como estadounidenses. Con ese filtro se colaban
nueve de un tirón.

Lo que sí es fiable es la ZONA HORARIA, porque está escrita a mano pista por
pista: nadie pone Australia/Melbourne por descuido. Así que vale una pista
cuando su zona está escrita (no deducida del país) y cae en Estados Unidos o
Canadá. Lo que no se reconoce queda fuera: mejor que falte una pista rara a que
se cuele una de Nueva Zelanda.
"""
from __future__ import annotations

from app.config import STABLETRACK_DB
from app.hipodromos import DE_ALLA
from app.horas import zona_de_pista

ZONAS_DE_ALLA = (
    "America/New_York", "America/Chicago", "America/Denver",
    "America/Los_Angeles", "America/Phoenix", "America/Detroit",
    "America/Kentucky/Louisville", "America/Indiana/Indianapolis",
    "America/Puerto_Rico", "America/Anchorage",
    "America/Toronto", "America/Winnipeg", "America/Edmonton",
    "America/Vancouver", "America/Halifax", "America/Montreal",
    "America/Regina", "America/St_Johns",
)


def es_de_alla(codigo: str, pais: str = "") -> bool:
    """¿Esta pista es de Estados Unidos o Canadá?

    MANDA LA LISTA PROPIA (`hipodromos.py`), que viaja con El Burro. Antes
    esto se preguntaba al otro sistema, y el día de la mudanza al servidor
    aquella base no estaba: la respuesta era «no» para todas, sin un solo
    error en el registro, y no se podía crear ninguna jornada.

    Si la pista no está en la lista propia se pregunta igual al otro sistema,
    por si está corriendo al lado y sabe de alguna que aquí no esté. Pero ya
    no hace falta que esté.
    """
    cod = (codigo or "").strip().upper()
    if cod in DE_ALLA:
        return True
    zona, origen = zona_de_pista(cod, pais)
    return origen == "lista" and zona in ZONAS_DE_ALLA


def pelado(nombre: str) -> str:
    """Para comparar nombres de pista sin pelearse con tildes ni mayúsculas."""
    s = (nombre or "").lower()
    for de, a in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n")):
        s = s.replace(de, a)
    return "".join(c for c in s if c.isalnum())


_conocidas: dict[str, str] | None = None


def conocidas() -> dict[str, str]:
    """{nombre pelado: código} de las pistas de allá. Se lee una vez."""
    global _conocidas
    if _conocidas is not None:
        return _conocidas

    # PRIMERO LA LISTA PROPIA: es la que siempre está, viva o no la otra.
    _conocidas = {pelado(nombre): codigo for codigo, (nombre, _z) in DE_ALLA.items()}

    # Y después, si el otro sistema anda por aquí, lo que él sepa de más. No
    # pisa lo propio: si los dos conocen la misma pista, manda la de casa.
    if not STABLETRACK_DB.exists():
        return _conocidas
    try:
        import sqlite3

        con = sqlite3.connect(
            f"file:{STABLETRACK_DB.as_posix()}?mode=ro", uri=True, timeout=5
        )
        for codigo, nombre, pais in con.execute(
            "SELECT codigo, nombre, pais FROM hipodromos"
        ):
            if es_de_alla(codigo, pais):
                _conocidas.setdefault(pelado(nombre), codigo)
        con.close()
    except Exception:
        pass
    return _conocidas


def codigo_por_nombre(nombre: str) -> str | None:
    """El código de la pista si es de allá; None si no la reconozco.

    Los nombres no casan letra por letra —el calendario dice «Belmont Park»
    donde la lista dice «Belmont»—, así que vale también que uno contenga al
    otro, con un mínimo de cinco letras para que no case cualquier cosa.
    """
    buscado = pelado(nombre)
    if not buscado:
        return None

    todas = conocidas()
    if buscado in todas:
        return todas[buscado]
    for suyo, codigo in todas.items():
        if len(suyo) >= 5 and len(buscado) >= 5 and (suyo in buscado or buscado in suyo):
            return codigo
    return None
