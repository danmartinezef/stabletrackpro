# -*- coding: utf-8 -*-
"""AUDITORIA: las tres fuentes entienden lo mismo y hablan de la misma pista.

Danny (16 sep 2026): "Abandoned es una de las palabras posibles, creo que en TVG
y en TwinSpires deberia buscar todas las mismas para poder determinar realmente
lo que paso... es imposible que haya una sola fuente para esas 32 pistas".

Tenia razon en las dos cosas, y las dos eran fallos distintos:

1. TRES VOCABULARIOS. Cada fuente traia su propia lista de palabras para "esta
   carrera no se corre". A Stake le faltaban "postponed" y "no contest"; a
   TwinSpires le faltaba "no contest"/NC. La MISMA carrera con la MISMA palabra
   se suspendia o no segun quien la viera primero.

2. LOS GALGOS. TwinSpires nombra sus pistas con prefijo de pais y, si son
   galgos, con "gh": `ukyarmouth` son los caballos de Yarmouth y `ukghyarmouth`
   son los PERROS. La regla vieja emparejaba por subcadena y se quedaba con la
   coincidencia mas LARGA, asi que la pista de caballos Yarmouth se emparejaba
   con los galgos. La carrera 3 de los perros podia cerrar la carrera 3 de los
   caballos.

Esto comprueba las dos cosas, y se corre sin red: el vocabulario es codigo, y el
emparejamiento se prueba contra las claves reales que TwinSpires dejo escritas.

    python auditoria_fuentes_iguales.py     # 0 si esta bien, 1 si algo falla
"""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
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
print("  1. las tres fuentes conocen las MISMAS palabras")
print("=" * 74)
import vocabulario_fuentes as voc
import StableTrackPro as core

# Las que a alguna fuente le faltaban antes de unificar.
for palabra in ("abandoned", "cancelled", "postponed", "no contest", "nc",
                "called off", "suspendida", "cancelada", "abandonada"):
    ok(core.es_estado_void(palabra), "el nucleo (TVG) reconoce %r" % palabra)

print()
for palabra in ("open", "closed", "off", "race off", "not started", "up next"):
    ok(not core.es_estado_void(palabra), "y NO se inventa que %r sea anulacion" % palabra)

print()
ok(voc.contiene_void("Race 4 - Abandoned"),
   "dentro de texto libre tambien: 'Race 4 - Abandoned'")
ok(not voc.contiene_void("encierro"), "pero 'encierro' no lleva 'nc' dentro")
ok(not voc.contiene_void("avoided"), "ni 'avoided' lleva 'void' dentro")

print()
js = voc.patron_javascript()
ok("abandon" in js and "postpon" in js and "contest" in js,
   "el patron de Stake sale del mismo vocabulario")

print()
print("=" * 74)
print("  2. los GALGOS no pueden cerrar una carrera de caballos")
print("=" * 74)
ok(core._ts_partes("ukghyarmouth")[1], "reconoce que 'ukghyarmouth' es de galgos")
ok(not core._ts_partes("ukyarmouth")[1], "y que 'ukyarmouth' no lo es")
ok(not core._ts_encaja("yarmouth", "ukghyarmouth"),
   "la pista de caballos Yarmouth NO empareja con los galgos")
ok(core._ts_encaja("yarmouth", "ukyarmouth"),
   "pero SI con los caballos de Yarmouth")
for k in ("ausghcasino", "ireghmullingar", "ukghnewcastle"):
    ok(not core._ts_encaja(core._norm_pista(k[5:]), k),
       "ninguna pista empareja con %s" % k)

print()
print("=" * 74)
print("  3. los prefijos de pais no estorban")
print("=" * 74)
ok(core._ts_encaja("kelso", "ukkelso"), "Kelso encaja con 'ukkelso'")
ok(core._ts_encaja("sandownpark", "uksandown"), "Sandown Park con 'uksandown'")
ok(core._ts_encaja("cabourg", "fracabourg"), "Cabourg con 'fracabourg'")
ok(core._ts_encaja("yonkersraceway", "yonkers"),
   "Yonkers Raceway con 'yonkers' (7 letras: antes se perdia por el minimo de 8)")
ok(core._ts_encaja("canterburypark", "canterbury"),
   "Canterbury Park con 'canterbury' (no se lo come el prefijo 'can')")
ok(core._ts_partes("canterbury")[0] == "canterbury",
   "y 'canterbury' se queda entero, no en 'terbury'")

print()
print("=" * 74)
print("  4. contra las claves REALES que dejo TwinSpires")
print("=" * 74)
ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                    "twinspires_off.json")
if not os.path.exists(ruta):
    ruta = os.path.join(RAIZ, "twinspires_off.json")
try:
    claves = list((json.load(open(ruta, encoding="utf-8")).get("pistas") or {}).keys())
except Exception as e:
    claves = []
    print("  (no hay twinspires_off.json que mirar: %s)" % e)

if claves:
    h, _e = core._cargar_cartelera()
    core.HIPODROMOS = h or []
    con_galgos = 0
    for x in core.HIPODROMOS:
        nn = core._norm_pista(x.get("nombre", ""))
        cand = [k for k in claves if core._ts_encaja(nn, k)]
        if cand:
            el = min(cand, key=lambda k: abs(len(core._ts_partes(k)[0]) - len(nn)))
            if core._ts_partes(el)[1]:
                con_galgos += 1
                print("     %s -> %s" % (x.get("nombre"), el))
    ok(con_galgos == 0,
       "ninguna de las %d pistas de hoy empareja con galgos" % len(core.HIPODROMOS))

print()
print("=" * 74)
print("  5. una exotica DEVUELTA por la pista no es un ticket perdedor")
print("=" * 74)
# La combinacion ganadora no siempre es una combinacion: la pista puede devolver
# el pozo ("Refund") o pasarlo al dia siguiente ("CarryOver"). Antes,
# "Refund".split("-") daba un solo elemento y el ticket salia PERDEDOR.
for v in ("5-1", "5-1-2", "3-11", ""):
    ok(core._estado_exotica(v) == "normal", "%r es una combinacion normal" % v)
for v in ("Refund", "refund", "REFUND", "Refunded"):
    ok(core._estado_exotica(v) == "devuelta", "%r significa que devolvieron el pozo" % v)
for v in ("CarryOver", "carry over", "Jackpot"):
    ok(core._estado_exotica(v) == "sin_ganador",
       "%r significa que nadie acerto (eso SI se pierde)" % v)

print()
print("=" * 74)
if fallos:
    print("  FALLARON %d:" % len(fallos))
    for f in fallos:
        print("    · %s" % f)
    sys.exit(1)
print("  TODO BIEN")
sys.exit(0)
