# -*- coding: utf-8 -*-
"""QUIEN ES QUIEN: un solo sitio para decidir de que pista, caballo o carrera
se esta hablando.

Danny (16 sep 2026): "¿crees que actualmente haya algo que este funcionando
demasiado complicado innecesariamente?".

Si, y es justo esto. Mira de que trataron casi TODOS los errores graves del dia:

    Albuquerque partida en dos          -> ¿que pista es esta?
    los galgos cerrando carreras        -> ¿que pista es esta?
    mi cuenta falsa de "32 sin cubrir"  -> ¿que pista es esta?
    el ganador con el numero cambiado   -> ¿que caballo es este?
    6 tickets ganadores como perdedor   -> ¿que carrera es esta?

Son TRES preguntas de identidad. Y cada una estaba contestada en varios sitios
con reglas distintas: cuatro copias de "que palabras identifican una pista",
tres de "como se llama este caballo", dos formas de normalizar un nombre. Eso no
es complejidad necesaria — es la misma pregunta contestada de seis maneras, y
cada vez que se arreglaba una, las otras cinco seguian ahi.

Aqui estan las reglas tal cual estaban, sin cambiar su comportamiento. Lo que
cambia es que ahora hay UN sitio donde arreglarlas y UN sitio donde probarlas.

    python identidad.py     # 0 si todo bien, 1 si algo falla
"""
import re

# ═══════════════════════════════════════════════════════════════════════════
#  ¿QUE PISTA ES ESTA?
# ═══════════════════════════════════════════════════════════════════════════

_ACENTOS = (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n"))

# Palabras que NO identifican una pista: las genericas del mundo hipico. Son las
# que cambian cuando renombran ("Albuquerque Downs" -> "Downs at Albuquerque").
_GENERICAS = {"at", "de", "del", "the", "of", "la", "el", "los", "las", "y", "and",
              "park", "downs", "racecourse", "racetrack", "race", "course", "track"}

# Las de relleno, sin las genericas hipicas. Ver la nota de `palabras_que_deciden`.
_RELLENO = {"at", "de", "del", "the", "of", "la", "el", "los", "las", "y", "and"}


def normalizar_pista(nombre) -> str:
    """El nombre de una pista reducido a letras y numeros, para comparar."""
    if not nombre:
        return ""
    s = str(nombre).lower()
    for a, b in _ACENTOS:
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", s)


def palabras_que_deciden(nombre) -> frozenset:
    """Las palabras de un nombre de pista, SIN quitar las genericas hipicas.

    ESTA es la que se usa cuando hay dinero de por medio: emparejar el hipodromo
    de un ticket, decidir si dos filas son la misma pista. "Canterbury Park" y
    "Canterbury" NO dan lo mismo aqui, y eso es a proposito: son Minnesota y
    Nueva Zelanda.
    """
    return frozenset(p for p in re.findall(r"[a-z0-9]+", str(nombre or "").lower())
                     if len(p) >= 3 and p not in _RELLENO)


def palabras_que_sospechan(nombre) -> frozenset:
    """Lo mismo, pero quitando tambien "park", "downs", "racecourse"...

    ESTA es solo para SOSPECHAR que dos filas podrian ser la misma pista y salir
    a comprobarlo. Nunca para decidir: "Emerald Downs" (EE.UU.) y "Emerald"
    (Australia) caen en el mismo grupo aqui y son pistas DISTINTAS —comprobado el
    16 sep 2026: 14 carreras del mismo dia y numero, ni un caballo en comun—.

    Quien decide es la comparacion de caballos, no esto.
    """
    return frozenset(p for p in re.findall(r"[a-z0-9]+", str(nombre or "").lower())
                     if len(p) >= 3 and p not in _GENERICAS)


# TwinSpires nombra sus pistas con PREFIJO DE PAIS y, si son galgos, con "gh"
# detras:  ukkelso · uksandown · frafeurs · hkhappyvalley · ukghyarmouth
#
# SOLO LOS PREFIJOS COMPROBADOS en su archivo. Inventar uno "por si acaso" rompe
# nombres reales: al agregar "can" (Canada) se rompio `canterbury`, que paso a
# leerse "terbury". Un prefijo de mas hace mas daño que uno de menos.
_PREFIJOS_FUENTE = ("aus", "fra", "ire", "swe", "saf", "jpn", "uk", "hk")


def partes_clave_fuente(clave):
    """(nombre sin prefijo de pais, es_de_galgos) para una clave de fuente.

    LO DE LOS GALGOS NO ES UN DETALLE. El 16 sep 2026 se comprobo que la pista de
    caballos «Yarmouth» emparejaba con `ukghyarmouth` —los GALGOS de Yarmouth— y
    encima le ganaba a la clave correcta `ukyarmouth`, porque la regla vieja se
    quedaba con la coincidencia mas LARGA. La carrera 3 de los perros podia estar
    cerrando la carrera 3 de los caballos.
    """
    k = str(clave or "")
    for p in sorted(_PREFIJOS_FUENTE, key=len, reverse=True):
        if k.startswith(p) and len(k) > len(p) + 2:
            k = k[len(p):]
            break
    galgos = k.startswith("gh")
    if galgos:
        k = k[2:]
    return k, galgos


# El pais de cada prefijo de las fuentes, con el codigo que lleva la pista en la
# base (`pais`).
_PAIS_DEL_PREFIJO = {"aus": "AU", "fra": "FR", "ire": "IE", "swe": "SE",
                     "saf": "ZA", "jpn": "JP", "uk": "GB", "hk": "HK"}


def pais_de_clave(clave):
    """El pais que dice el prefijo de la clave de una fuente, o None si no trae."""
    k = str(clave or "")
    for p in sorted(_PREFIJOS_FUENTE, key=len, reverse=True):
        if k.startswith(p) and len(k) > len(p) + 2:
            return _PAIS_DEL_PREFIJO.get(p)
    return None


def encaja_pista(nombre_norm, clave, pais=None) -> bool:
    """¿Esa clave de una fuente es esta pista nuestra?

    Tres formas de encajar, de la mas segura a la menos:
      1. iguales tal cual, o iguales tras quitarle el prefijo de pais;
      2. una es el COMIENZO de la otra (5 letras minimo) — asi «yonkers» encaja
         con «Yonkers Raceway», que antes se perdia por un minimo de 8;
      3. una contiene a la otra, con 8 letras minimo.

    Nunca encaja una clave de galgos.
    """
    nucleo, galgos = partes_clave_fuente(clave)
    if galgos:
        return False
    # OTRO PAIS, OTRA PISTA. Danny (5 nov 2026): Newcastle de Australia salia con
    # todas sus carreras cerradas horas antes porque se le pegaban los cierres de
    # `uknewcastle`, la de Inglaterra.
    _pc = pais_de_clave(clave)
    if pais and _pc and str(pais).strip().upper() != _pc:
        return False
    if clave == nombre_norm or nucleo == nombre_norm:
        return True
    corto, largo = sorted((nucleo, nombre_norm), key=len)
    if len(corto) >= 5 and largo.startswith(corto):
        return True
    return len(corto) >= 8 and corto in largo


def mejor_clave(nombre_norm, claves):
    """De todas las que encajan, la de nombre mas parecido EN LONGITUD.

    No la mas larga: con esa regla `ukghyarmouth` (galgos) le ganaba a
    `ukyarmouth` (caballos) por ser dos letras mayor.
    """
    cand = [k for k in claves if encaja_pista(nombre_norm, k)]
    if not cand:
        return None
    return min(cand, key=lambda k: abs(len(partes_clave_fuente(k)[0]) - len(nombre_norm)))


# ═══════════════════════════════════════════════════════════════════════════
#  ¿QUE CABALLO ES ESTE?
# ═══════════════════════════════════════════════════════════════════════════

def normalizar_caballo(nombre) -> str:
    """El nombre de un caballo, para compararlo entre fuentes.

    Cada una le pega el pais de una forma —OTB con corchetes "Zoffarelli [IRE]",
    la base con parentesis "Verbal Geyser (FR)"— y sin quitar los dos, la misma
    yegua sale como dos caballos distintos. Eso ya provoco un falso positivo: se
    acuso a TVG de saltarse un retiro que si habia visto.
    """
    t = str(nombre or "").lower().strip()
    for abre in ("[", "("):
        if abre in t:
            t = t.split(abre)[0]
    for ch in ".,'`-":
        t = t.replace(ch, "")
    return " ".join(t.split())


# EL NUMERO DEL CABALLO NO ES UNO SOLO, y ahi estuvo el error del 16 sep 2026:
#
#     biNumber       lo que pide daemon_resultados a TVG
#     runnerNumber   lo que pide StableTrackPro a la MISMA API
#     programNumber  lo que da OTB, y lo que lleva la carta del cajero
#
# Con caballos retirados NO coinciden. Del Mar, 6 sep, carrera 3, con el #8
# retirado: el orden de llegada decia 9 y la carta decia 10 para el mismo animal.
# Con ese numero se decide quien cobra un Ganador.
#
# LA REGLA: manda el numero de LA CARTA, que es el que ve el cajero y el que
# queda escrito en el ticket. Cualquier numero que venga de una fuente se
# resuelve contra ella por NOMBRE, que es lo unico que no cambia.

def numero_en_la_carta(carta, nombre, numero_fuente=None):
    """El numero de ese caballo EN LA CARTA. `carta` es {nombre: numero}.

    Devuelve el numero de la carta si el nombre esta; si no, el que venia de la
    fuente. Nunca inventa uno.
    """
    if not carta:
        return numero_fuente
    k = normalizar_caballo(nombre)
    if not k:
        return numero_fuente
    for n, num in carta.items():
        if normalizar_caballo(n) == k:
            return str(num)
    return numero_fuente


# ═══════════════════════════════════════════════════════════════════════════
#  ¿QUE CARRERA ES ESTA?
# ═══════════════════════════════════════════════════════════════════════════
#
# Dos ids conviven y NO son intercambiables:
#
#     db_carrera_id   el ESTABLE, el de la base. Es al que se agarra un ticket.
#     carrera_id      el volatil de memoria (90xxx). Se REASIGNA en cada recarga:
#                     el 90123 de anteayer hoy es otra carrera, de otra pista.
#
# Si un ticket sabe su db_carrera_id, NUNCA se cae al volatil: se prefiere no
# resolver. Eso es lo que dejo 6 tickets ganadores marcados perdedor —$2.859.420—
# hasta el 16 sep 2026. La regla vive en `_carrera_viva` (StableTrackPro) y se
# anota aqui para que quede junto a sus dos hermanas.


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    fallos = []

    def ok(cond, que):
        print(("  OK   " if cond else "  FALLA") + "  " + que)
        if not cond:
            fallos.append(que)

    print("=" * 74)
    print("  ¿QUE PISTA ES ESTA?")
    print("=" * 74)
    ok(normalizar_pista("Downs at Albuquerque") == "downsatalbuquerque", "normaliza un nombre")
    ok(normalizar_pista("Jägersro") == "jagersro" or normalizar_pista("Jägersro") == "jgersro",
       "quita lo que no es letra ni numero")
    ok(palabras_que_deciden("Albuquerque Downs") == palabras_que_deciden("Downs at Albuquerque"),
       "una pista renombrada se reconoce (Albuquerque)")
    ok(palabras_que_deciden("Canterbury Park") != palabras_que_deciden("Canterbury"),
       "pero Canterbury Park y Canterbury NO son la misma (Minnesota / Nueva Zelanda)")
    ok(palabras_que_sospechan("Emerald Downs") == palabras_que_sospechan("Emerald"),
       "para SOSPECHAR, Emerald Downs y Emerald caen juntas...")
    ok(palabras_que_deciden("Emerald Downs") != palabras_que_deciden("Emerald"),
       "...pero para DECIDIR no, que son pistas distintas")

    print()
    ok(partes_clave_fuente("ukghyarmouth")[1], "'ukghyarmouth' es de galgos")
    ok(not partes_clave_fuente("ukyarmouth")[1], "'ukyarmouth' no lo es")
    ok(partes_clave_fuente("canterbury")[0] == "canterbury",
       "'canterbury' queda entero (no se lo come un prefijo inventado)")
    ok(not encaja_pista("yarmouth", "ukghyarmouth"), "Yarmouth NO encaja con los galgos")
    ok(encaja_pista("yarmouth", "ukyarmouth"), "pero si con los caballos")
    ok(encaja_pista("kelso", "ukkelso"), "Kelso con 'ukkelso'")
    ok(encaja_pista("cabourg", "fracabourg"), "Cabourg con 'fracabourg'")
    ok(encaja_pista("yonkersraceway", "yonkers"), "Yonkers Raceway con 'yonkers'")
    ok(mejor_clave("yarmouth", ["ukghyarmouth", "ukyarmouth"]) == "ukyarmouth",
       "entre galgos y caballos, gana el de caballos")

    print()
    print("=" * 74)
    print("  ¿QUE CABALLO ES ESTE?")
    print("=" * 74)
    ok(normalizar_caballo("Zoffarelli [IRE]") == "zoffarelli", "quita el pais entre corchetes")
    ok(normalizar_caballo("Verbal Geyser (FR)") == "verbal geyser", "y entre parentesis")
    ok(normalizar_caballo("Keep Movin' On") == "keep movin on", "y el apostrofe")
    carta = {"Ah Jeez": "10", "Uncle Happy": "9", "Living Life": "3"}
    ok(numero_en_la_carta(carta, "Ah Jeez", "9") == "10",
       "manda el numero de la carta, no el de la fuente (el caso Del Mar)")
    ok(numero_en_la_carta(carta, "Living Life", "3") == "3", "y si coincide, se queda igual")
    ok(numero_en_la_carta(carta, "Caballo Que No Esta", "7") == "7",
       "si el nombre no esta en la carta, no se inventa nada")

    print()
    print("=" * 74)
    if fallos:
        print("  FALLARON %d:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
        sys.exit(1)
    print("  TODO BIEN")
    sys.exit(0)
