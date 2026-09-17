# -*- coding: utf-8 -*-
"""Vuelve a resolver los 18 Pick que quedaron marcados PERDEDOR a ciegas.

SIMULACION por defecto. Con --aplicar corrige solo los que resultan GANADORES,
que son los unicos que estarian mal de forma comprobable.

COMO SE RECONSTRUYE UNA APUESTA
  · Las patas de un Pick son carreras SEGUIDAS. `carrera_nombre` guarda el numero
    de la primera y el tipo dice cuantas son.
  · `caballos` guarda los elegidos EN ORDEN pero sin decir donde acaba una pata:
    si hay tantos caballos como patas, la correspondencia es 1 a 1 y es segura.

DOS REGLAS QUE PERMITEN DECIDIR AUNQUE FALTEN DATOS
  1. Si UNA pata evaluable se perdio, el Pick se perdio. Da igual lo que pase con
     las demas: hay que acertarlas todas.
  2. Aunque no se sepa que caballo iba en que pata, si el ganador de una carrera
     NO ESTA entre NINGUNO de los caballos del ticket, esa pata no pudo acertarse
     de ninguna forma posible. Tambien es una derrota segura.

DONDE SI HAY QUE PARARSE
  Si el caballo elegido estaba RETIRADO, la regla del hipodromo lo sustituye por
  el favorito de post-time, asi que una pata "fallada" puede en realidad ser
  buena. Esos casos no se declaran perdidos: se marcan como dudosos.

LO QUE NO SE PUEDE RECUPERAR
  `pagos_carrera` no guarda el dividendo de los Pick. De un Pick ganador se puede
  afirmar QUE gano, pero no cuanto pagar: ese numero hay que buscarlo en el
  hipodromo.
"""
import sys, os, re, json, sqlite3, shutil
from datetime import datetime
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
os.chdir(r'C:\Users\valen05\Desktop\stabletrack')

APLICAR = "--aplicar" in sys.argv
DB = 'stabletrack.db'
PATAS = {"Daily Double": 2, "Pick 3": 3, "Pick 4": 4, "Pick 5": 5, "Pick 6": 6}

con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row
filas = con.execute("""SELECT id,codigo,tipo,hipodromo,carrera_nombre,fecha,caballos,
                              monto,total_apuesta,resultado,caja_id
                         FROM tickets
                        WHERE tipo IN ('Daily Double','Pick 3','Pick 4','Pick 5','Pick 6')
                        ORDER BY id""").fetchall()

def _nom(x):
    """Nombre comparable. La base guarda "Lou`sbodaciousgirl" con acento grave y
    el ticket "Lou'sbodaciousgirl" con apostrofo: sin igualarlos, ningun caballo
    con apostrofo casaba y patas enteras quedaban como "no se sabe".
    """
    x = (x or "").strip().lower()
    for a, b in (("`", "'"), ("’", "'"), ("´", "'"), ("  ", " ")):
        x = x.replace(a, b)
    return x


gano, perdio, dudoso = [], [], []


# ── La misma pista con dos nombres ──────────────────────────────────────────
#
# Una pista puede estar guardada DOS VECES, con dos nombres y dos codigos, si la
# fuente le cambio el nombre: el programa creo un hipodromo nuevo en vez de
# reconocerla. Pasa de verdad —
#
#     id=12     ALB  "Albuquerque Downs"    263 carreras, 19 jun a 16 ago
#     id=59872  ABQ  "Downs at Albuquerque" 107 carreras, 14 ago a 11 sep
#
# — y con eso el Pick CAJ001-0094, de $72.000, llevaba desde el 4 de septiembre
# como "no se puede determinar": el ticket dice "Downs at Albuquerque" y sus
# carreras del 13 de agosto estan guardadas bajo el otro nombre.
#
# Buscar por subcadena NO sirve aqui: "albuquerquedowns" y "downsatalbuquerque"
# no se contienen. Se comparan las PALABRAS, sin las cortas ("at", "the"), que es
# lo que de verdad identifica la pista aunque le den la vuelta al nombre.
#
# CON UNA REGLA DURA: si mas de una pista encaja y las dos corrieron ese dia, NO
# se elige ninguna y el ticket se queda dudoso. Hay pistas distintas que se
# llaman igual —Newcastle de Inglaterra y Newcastle de Australia— y aqui se esta
# decidiendo si se le paga a alguien: ante la duda, no se adivina.
_CORTAS = {"at", "de", "del", "the", "of", "la", "el", "los", "las", "y", "and"}


def _palabras(nombre):
    """Las palabras que IDENTIFICAN la pista. Vive en identidad.py.

    Ojo con la variante: esta es la que DECIDE (no quita "downs" ni "park"),
    porque aqui se empareja el hipodromo de un ticket. La que quita las genericas
    sirve solo para sospechar.
    """
    from identidad import palabras_que_deciden
    return palabras_que_deciden(nombre)


def _hipodromos_de(nombre_ticket, fecha, con):
    """Los id de hipodromo que pueden ser esta pista y corrieron ESE dia."""
    objetivo = _palabras(nombre_ticket)
    if not objetivo:
        return []
    salida = []
    for h in con.execute("SELECT id, nombre FROM hipodromos"):
        if _palabras(h["nombre"]) != objetivo:
            continue
        n = con.execute("SELECT COUNT(*) FROM carreras WHERE id_hipodromo=? AND fecha=?",
                        (h["id"], fecha)).fetchone()[0]
        if n:
            salida.append(h["id"])
    return salida


for t in filas:
    n_patas = PATAS[t["tipo"]]
    cab = json.loads(t["caballos"] or "[]")
    nums_todos = {str(c.get("num")) for c in cab}
    uno_a_uno = (len(cab) == n_patas)
    m = re.match(r"#(\d+)", t["carrera_nombre"] or "")
    fecha = (t["fecha"] or "")[:10]
    hip = con.execute("SELECT id FROM hipodromos WHERE nombre=?", (t["hipodromo"],)).fetchone()
    hip_ids = [hip["id"]] if hip else []

    if not m:
        dudoso.append((t, "falta el numero de carrera", []))
        continue

    # Si por el nombre exacto no hay carreras ese dia, puede ser una pista
    # renombrada: se buscan las que tengan las MISMAS palabras y corrieran ese
    # dia. Ver la nota de arriba.
    _fecha_tmp = (t["fecha"] or "")[:10]
    _hay = 0
    if hip_ids:
        _hay = con.execute("SELECT COUNT(*) FROM carreras WHERE id_hipodromo=? AND fecha=?",
                           (hip_ids[0], _fecha_tmp)).fetchone()[0]
    if not _hay:
        _otros = _hipodromos_de(t["hipodromo"], _fecha_tmp, con)
        if len(_otros) == 1:
            hip_ids = _otros
        elif len(_otros) > 1:
            dudoso.append((t, "hay %d pistas con ese nombre que corrieron ese dia; "
                              "no se elige a ciegas" % len(_otros), []))
            continue

    if not hip_ids:
        dudoso.append((t, "el hipodromo ya no esta", []))
        continue
    hip = {"id": hip_ids[0]}

    n0 = int(m.group(1))
    det, perdida_segura, patas_ok, incompleto = [], None, 0, None

    for i in range(n_patas):
        num = n0 + i
        car = con.execute("SELECT id FROM carreras WHERE id_hipodromo=? AND numero=? AND fecha=?",
                          (hip["id"], num, fecha)).fetchone()
        if not car:
            incompleto = incompleto or "la carrera #%d no esta en la base" % num
            det.append("#%d: sin datos de la carrera" % num); continue
        pg = con.execute("SELECT ganador_num FROM pagos_carrera WHERE id_carrera=?",
                         (car["id"],)).fetchone()
        if not pg or pg["ganador_num"] in (None, ""):
            incompleto = incompleto or "la carrera #%d no tiene resultado guardado" % num
            det.append("#%d: sin resultado" % num); continue
        gn = str(pg["ganador_num"])

        if uno_a_uno:
            elegido = str(cab[i].get("num"))
            retirado = con.execute(
                "SELECT retirado FROM participantes WHERE id_carrera=? AND numero_caballo=?",
                (car["id"], elegido)).fetchone()
            if gn == elegido:
                patas_ok += 1
                det.append("#%d: jugo %s, gano %s -> ACERTO" % (num, elegido, gn))
            elif retirado and retirado["retirado"]:
                # Retirado -> sustituye el favorito. No se puede afirmar que fallo.
                incompleto = incompleto or ("en la #%d le retiraron el caballo %s "
                                            "(sustituye el favorito)" % (num, elegido))
                det.append("#%d: jugo %s (RETIRADO), gano %s -> dudoso" % (num, elegido, gn))
            else:
                perdida_segura = perdida_segura or ("#%d: jugo %s y gano %s" % (num, elegido, gn))
                det.append("#%d: jugo %s, gano %s -> FALLO" % (num, elegido, gn))
        else:
            # NO SE GUARDO que caballo iba en que pata, pero SI su NOMBRE, y cada
            # nombre pertenece a UNA carrera. Se mira quien corrio en esta y se
            # reparten solos, sin adivinar nada.
            corrieron = {(str(x["numero_caballo"]), _nom(x["nombre_caballo"]))
                         for x in con.execute(
                             "SELECT numero_caballo, nombre_caballo FROM participantes "
                             "WHERE id_carrera=?", (car["id"],))}
            nombres_de_esta = {nm for _n, nm in corrieron}
            de_esta_pata = {str(c.get("num")) for c in cab
                            if _nom(c.get("nombre")) in nombres_de_esta}
            if de_esta_pata:
                if gn in de_esta_pata:
                    patas_ok += 1
                    det.append("#%d: jugo %s, gano %s -> ACERTO"
                               % (num, "/".join(sorted(de_esta_pata)), gn))
                else:
                    perdida_segura = perdida_segura or (
                        "#%d: jugo %s y gano %s" % (num, "/".join(sorted(de_esta_pata)), gn))
                    det.append("#%d: jugo %s, gano %s -> FALLO"
                               % (num, "/".join(sorted(de_esta_pata)), gn))
                continue
            # Ni por nombre se pudo: queda la comprobacion debil.
            if gn not in nums_todos:
                perdida_segura = perdida_segura or (
                    "#%d: gano el %s y ese caballo no esta en el ticket" % (num, gn))
                det.append("#%d: gano %s — no esta en el ticket -> FALLO SEGURO" % (num, gn))
            else:
                det.append("#%d: gano %s — si esta en el ticket, no se sabe en que pata" % (num, gn))

    if perdida_segura:
        perdio.append((t, perdida_segura, det))
    elif patas_ok == n_patas and not incompleto:
        gano.append((t, "acerto las %d patas" % n_patas, det))
    else:
        dudoso.append((t, incompleto or "no se puede afirmar nada con lo guardado", det))


def bloque(titulo, items, detalle=True):
    print(); print("=" * 78); print(titulo); print("=" * 78)
    if not items:
        print("  (ninguno)"); return
    for t, motivo, det in items:
        print("  %-13s %-13s %-22s %s  jugo $%s" % (
            t["codigo"], t["tipo"], t["hipodromo"][:22], t["fecha"][:10],
            "{:,}".format(t["total_apuesta"] or t["monto"]).replace(",", ".")))
        print("        %s" % motivo)
        if detalle:
            for d in det:
                print("           %s" % d)


bloque("GANARON — mal marcados, hay que pagarlos", gano)
bloque("PERDIERON — comprobado, 'perdedor' es correcto", perdio, detalle=False)
bloque("DUDOSOS — no se puede afirmar, los mira Danny", dudoso)

print(); print("=" * 78)
print("  ganaron: %d   |   perdieron: %d   |   dudosos: %d   |   total: %d"
      % (len(gano), len(perdio), len(dudoso), len(filas)))
print("=" * 78)

if not APLICAR:
    print("\nSIMULACION: no se escribio nada.")
elif gano:
    resp = 'stabletrack.db.antes_reparar_picks_%s' % datetime.now().strftime('%Y%m%d_%H%M%S')
    shutil.copy2(DB, resp)
    print("\nrespaldo:", resp)
    for t, _m, _d in gano:
        con.execute("UPDATE tickets SET resultado='ganador' WHERE id=?", (t["id"],))
        print("  %s -> ganador" % t["codigo"])
    con.commit()
    print("\nOJO: el premio hay que ponerlo a mano — pagos_carrera no guarda el")
    print("dividendo de los Pick.")
else:
    print("\nNo hay ganadores que corregir: no se escribio nada.")
con.close()
