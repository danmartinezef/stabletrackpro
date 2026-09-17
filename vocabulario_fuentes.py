# -*- coding: utf-8 -*-
"""LAS PALABRAS QUE SIGNIFICAN LO MISMO, EN UN SOLO SITIO.

Danny (16 sep 2026): "Abandoned es una de las palabras posibles, creo que en TVG
y en TwinSpires deberia buscar todas las mismas para poder determinar realmente
lo que paso".

Tiene razon, y hasta hoy cada fuente tenia SU PROPIA lista:

    Stake        abandoned, abandonada, abandonado, cancelada, cancelado,
                 suspendida, suspendido          -> le faltaban postponed y
                                                    "no contest"
    TwinSpires   cancel, abandon, postpon, suspend, "called off"
                                                 -> le faltaba "no contest"/NC
    TVG (nucleo) abandoned, abandonada, abandonado, suspendida, no contest,
                 nocontest, no_contest, nc, canceled, cancelled, cancelada,
                 postponed, pospuesta

O sea que la MISMA carrera, con la MISMA palabra, se suspendia o no segun quien
la viera primero. Una carrera que TVG daba por "no contest" seguia abierta si
quien la vio fue Stake, porque Stake no conocia esa palabra.

Tres vocabularios para un solo idioma es la forma mas silenciosa de que dos
pantallas digan cosas distintas. Ahora hay uno.

QUIEN MANDA EN CADA COSA (Danny, 16 sep 2026)
---------------------------------------------
Compartir el vocabulario NO significa que las tres fuentes valgan lo mismo:

  CARRERA SUSPENDIDA  ->  TVG y STAKE. TwinSpires NO.
  CABALLO RETIRADO    ->  TVG, y nadie mas.

Y lo de TwinSpires no es una opinion, es algo que Danny comprobo: *"de
TwinSpires no se puede sacar lo de carreras canceladas, ya yo comprobe una vez
que ahi ponen unos resultados random en vez de marcar la carrera como
suspendida"*.

Eso es peor que no decir nada: una carrera que no se corrio aparece con
resultados inventados. Si se le hiciera caso, se pagarian tickets de una carrera
que nunca largo, en vez de devolver la plata.

TwinSpires sigue siendo la MEJOR para lo que si sabe hacer —el instante exacto
en que el tote cierra— y ahi se queda. Lo que diga sobre anulaciones se toma
como un extra, nunca como la unica razon para suspender.

DOS FORMAS DE COMPARAR, Y NO SON INTERCAMBIABLES
------------------------------------------------
  `es_void_exacto`  — para un campo de ESTADO ("status": "Abandoned"). Compara
                      el texto entero. Hace falta que sea exacto porque un
                      estado como "not started" CONTIENE "no" y no es una
                      anulacion.

  `contiene_void`   — para TEXTO LIBRE, como el renglon que Stake pinta dentro
                      del enlace de la carrera ("Race 4 - Abandoned"). Ahi la
                      palabra viene rodeada de otras cosas y hay que buscarla
                      dentro, con limites de palabra.

Usar la exacta donde hace falta la otra deja carreras anuladas sin detectar;
usar la otra donde hace falta la exacta suspende carreras que estan bien. Por
eso son dos funciones con nombre distinto y no un parametro.
"""
import re

# ── El vocabulario, uno solo ────────────────────────────────────────────────
# Cada palabra que, venga de donde venga, significa que la carrera NO se corre y
# hay que devolver la plata. Si aparece una nueva en cualquier fuente, se agrega
# AQUI y la conocen las tres.
TEXTOS_VOID = frozenset({
    # ingles
    "abandoned", "cancelled", "canceled", "postponed", "called off",
    "no contest", "nocontest", "no_contest", "nc", "void", "abandon",
    # español
    "abandonada", "abandonado", "cancelada", "cancelado",
    "suspendida", "suspendido", "pospuesta", "pospuesto", "anulada", "anulado",
})

# Las RAICES, para buscar dentro de texto libre. Van sin terminacion para que
# "cancel" pille cancelled/canceled/cancelada, y "abandon" pille abandoned y
# abandonada. Se comparan con limite de palabra, no sueltas.
RAICES_VOID = ("abandon", "cancel", "postpon", "suspend", "called off",
               "no contest", "nocontest", "anulad", "pospuest", "void")

_RE_VOID = re.compile(r"\b(" + "|".join(re.escape(r) for r in RAICES_VOID) + r")",
                      re.IGNORECASE)


def _limpiar(texto):
    t = str(texto or "").strip().lower().replace("-", " ").replace("_", " ")
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u")):
        t = t.replace(a, b)
    while "  " in t:
        t = t.replace("  ", " ")
    return t


def es_void_exacto(texto) -> bool:
    """El texto ENTERO significa carrera nula. Para campos de estado."""
    return _limpiar(texto) in TEXTOS_VOID


def contiene_void(texto) -> bool:
    """El texto CONTIENE una palabra de anulacion. Para texto libre.

    Con limite de palabra por delante: asi "nc" no salta dentro de "encierro" ni
    "void" dentro de "avoided".
    """
    t = _limpiar(texto)
    if not t:
        return False
    if t in TEXTOS_VOID:
        return True
    return bool(_RE_VOID.search(t))


def patron_javascript() -> str:
    """El mismo vocabulario como expresion regular de JavaScript.

    Stake se lee ejecutando JS dentro de la pagina, asi que su lista vivia
    escrita a mano dentro de una cadena de JS y se quedo atras. Se genera desde
    aqui para que no vuelva a separarse.
    """
    return "\\b(" + "|".join(RAICES_VOID).replace(" ", "\\s+") + ")"


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print("VOCABULARIO DE ANULACION — %d textos, %d raices" % (len(TEXTOS_VOID), len(RAICES_VOID)))
    print()
    pruebas = [
        ("Abandoned", True, True), ("ABANDONED", True, True),
        ("abandonada", True, True), ("Cancelled", True, True),
        ("Postponed", True, True), ("No Contest", True, True),
        # "NC" entero SI es una anulacion, asi que las dos dan True: cuando el
        # texto completo esta en la lista, contiene_void tambien lo acepta.
        ("NC", True, True), ("Race 4 - Abandoned", False, True),
        ("Called Off", True, True), ("suspendida", True, True),
        ("Open", False, False), ("Closed", False, False),
        ("not started", False, False), ("Off", False, False),
        ("Race Off", False, False), ("encierro", False, False),
    ]
    mal = 0
    for txt, exacto, contiene in pruebas:
        e, c = es_void_exacto(txt), contiene_void(txt)
        ok = (e == exacto and c == contiene)
        if not ok:
            mal += 1
        print("  %s %-22s exacto=%-5s (esperado %-5s)  contiene=%-5s (esperado %s)"
              % ("OK  " if ok else "FALLA", repr(txt), e, exacto, c, contiene))
    print()
    print("javascript: %s" % patron_javascript())
    print("FALLARON %d" % mal if mal else "TODO BIEN")
    sys.exit(1 if mal else 0)
