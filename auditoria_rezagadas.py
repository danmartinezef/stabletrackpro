# -*- coding: utf-8 -*-
"""Que la cola de recuperacion de dividendos AVANCE.

Danny (20 sep 2026): "resuelven menos carreras de las que son".

El log de ese dia lo decia cada diez minutos, siempre igual:

    [REZAGADAS] 40 carreras de dias anteriores siguen sin dividendos
    [REZAGADAS] 40 carreras de dias anteriores siguen sin dividendos

Siempre 40 porque la consulta pedia SIEMPRE las 40 mas recientes sin resolver.
Si esas 40 no las publica nadie, la recuperacion se pasa el dia reintentando las
mismas y nunca llega a la 41 — con 2.546 en cola. Esta prueba trabaja sobre una
COPIA de la base real (no la toca) y comprueba que la cola de verdad avanza, que
da la vuelta, y que no se pisa con el hilo que atiende lo de hoy.

    python auditoria_rezagadas.py
"""
import os, shutil, sqlite3, sys, tempfile
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_AQUI, "STScrap", "stabletrack_scraper"))

# LA BASE BUENA ES LA DE MAS AFUERA, no la primera que aparezca.
#
# Dentro de un worktree suele quedar una `stabletrack.db` de pruebas, vacia y de
# hace dias. Coger esa hace que la prueba mida otra cosa y diga que todo bien:
# paso aqui mismo el 20 sep 2026 —contaba 3.433 carreras de una copia vieja en
# vez de las 21.565 de la de verdad—. Asi que se sube hasta arriba y gana la
# ultima que se encuentre.
RAIZ, _busca = None, _AQUI
for _ in range(6):
    if os.path.exists(os.path.join(_busca, "stabletrack.db")):
        RAIZ = _busca
    _padre = os.path.dirname(_busca)
    if _padre == _busca:
        break
    _busca = _padre
if RAIZ is None:
    print("No encuentro stabletrack.db."); sys.exit(2)
print("base: %s" % os.path.join(RAIZ, "stabletrack.db"))

corral = tempfile.mkdtemp(prefix="rezagadas_")
copia = os.path.join(corral, "stabletrack.db")
shutil.copy(os.path.join(RAIZ, "stabletrack.db"), copia)

import daemon_resultados as dr

con = sqlite3.connect(copia)
con.row_factory = sqlite3.Row

fallos = []
def prueba(nombre, cond, detalle=""):
    print("  %-5s %s%s" % ("OK" if cond else "FALLA", nombre,
                           ("   -> " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(nombre)

from datetime import datetime as _dtc, timedelta as _tdc, timezone as _tzc
HOY = (_dtc.now(_tzc.utc) - _tdc(hours=5)).strftime("%Y-%m-%d")

print("1. LA COLA AVANZA (antes daba SIEMPRE las mismas 40)")
dr._rezagadas_desde = 0
tandas = []
for _ in range(6):
    tandas.append([r["id"] for r in dr._carreras_rezagadas(con, HOY, limite=40)])
print("     tamaño de la cola entera: %d" % dr._rezagadas_total)
for i, t in enumerate(tandas):
    print("     tanda %d: %d carreras, primera id %s" % (i + 1, len(t), t[0] if t else "-"))
prueba("cada tanda trae carreras distintas",
       len({tuple(t) for t in tandas}) == len(tandas),
       "hay tandas repetidas")
todas = {x for t in tandas for x in t}
prueba("en 6 tandas ya vio %d carreras distintas" % len(todas),
       len(todas) > 40, "solo %d" % len(todas))

print()
print("2. LA VUELTA SE CIERRA Y VUELVE A EMPEZAR")
dr._rezagadas_desde = max(dr._rezagadas_total - 5, 0)
_ = dr._carreras_rezagadas(con, HOY, limite=40)
antes = dr._rezagadas_desde
_ = dr._carreras_rezagadas(con, HOY, limite=40)
prueba("al pasarse del final, el puntero vuelve a cero",
       dr._rezagadas_desde <= 40, "quedo en %d" % dr._rezagadas_desde)

print()
print("3. ENTRAN LAS DE HOY QUE YA CORRIERON")
dr._rezagadas_desde = 0
vistas_hoy = 0
for _ in range(40):
    tanda = dr._carreras_rezagadas(con, HOY, limite=100)
    vistas_hoy += sum(1 for c in tanda if c["fecha"] == HOY)
    if not tanda:
        break
prueba("la recuperacion ya mira carreras de HOY", vistas_hoy > 0,
       "no vio ninguna de hoy")
print("     carreras de hoy en la cola: %d" % vistas_hoy)

print()
print("4. NO SE PISA CON EL HILO DE HOY")
dr._rezagadas_desde = 0
repetidas = 0
for _ in range(40):
    tanda = dr._carreras_rezagadas(con, HOY, limite=100)
    if not tanda:
        break
    repetidas += sum(1 for c in tanda
                     if c["fecha"] == HOY and c["codigo"] in dr.TVG_SIN_COBERTURA)
prueba("no repite las que ya atiende el otro hilo", repetidas == 0,
       "%d repetidas" % repetidas)

print()
print("5. NINGUNA DE LAS QUE TRAE TIENE YA DIVIDENDOS")
dr._rezagadas_desde = 0
tanda = dr._carreras_rezagadas(con, HOY, limite=60)
con_pagos = sum(1 for c in tanda if con.execute(
    "SELECT 1 FROM pagos_carrera WHERE id_carrera=? AND ganador_num!=''",
    (c["id"],)).fetchone())
prueba("no trae carreras ya resueltas", con_pagos == 0, "%d ya tenian" % con_pagos)

print()
print("6. NINGUNA ES DEL FUTURO")
futuras = 0
from datetime import datetime, timezone
ahora = datetime.now(timezone.utc)
for c in tanda:
    hu = con.execute("SELECT hora_utc FROM carreras WHERE id=?", (c["id"],)).fetchone()[0]
    i = datetime.fromisoformat(str(hu).replace("Z", "+00:00"))
    if i.tzinfo is None:
        i = i.replace(tzinfo=timezone.utc)
    if i > ahora:
        futuras += 1
prueba("no trae carreras que todavia no han corrido", futuras == 0,
       "%d del futuro" % futuras)

print()
print("7. LA CARRERA CON UN TICKET ENCIMA VA DE PRIMERAS")
# Una carrera sin dividendo y sin ticket es un hueco en la base. Una carrera sin
# dividendo y CON ticket pendiente es un cliente que no puede cobrar. El orden
# alfabetico que habia antes dejaba la cola arrancando por A02, A03, A72... las
# pistas de Australia, que no publica nadie, mientras un ticket esperaba detras.
dr._rezagadas_desde = 0
_ultima = dr._carreras_rezagadas(con, HOY, limite=200)
_victima = _ultima[-1] if _ultima else None
if _victima is None:
    print("     (la cola esta vacia: no se puede probar)")
else:
    con.execute("""INSERT INTO tickets (codigo, fecha, db_carrera_id, monto,
                                        anulado, resultado)
                   VALUES ('PRUEBA-REZ', ?, ?, 1000, 0, 'pendiente')""",
                (_victima["fecha"], _victima["id"]))
    con.commit()
    dr._rezagadas_desde = 0
    _tanda = dr._carreras_rezagadas(con, HOY, limite=40)
    _ids = [c["id"] for c in _tanda]
    prueba("la que tiene ticket se adelanta a las demas",
           _ids and _ids[0] == _victima["id"],
           "quedo en la posicion %s de %d"
           % ((_ids.index(_victima["id"]) + 1) if _victima["id"] in _ids else "fuera",
              len(_ids)))
    print("     (era la %d de la cola; con el ticket encima, la 1)" % len(_ultima))

print()
print("8. LA GUARDIA NO DA POR FUTURAS LAS QUE YA CORRIERON")
# `_procesar_carrera` no le pide el resultado a nadie si cree que la carrera
# todavia no ha corrido. Leia la CARATULA (hora de Colombia) como si fuera la
# hora del reloj de la pista: el 20 sep 2026 eso frenaba 19 de cada 60 de la
# cola —todas las de Australia— y por eso la recuperacion sacaba cero.
dr._rezagadas_desde = 0
tanda = dr._carreras_rezagadas(con, HOY, limite=60)
frenadas = []
for c in tanda:
    f = con.execute("SELECT hora, hora_utc FROM carreras WHERE id=?",
                    (c["id"],)).fetchone()
    calc = dr._instante_utc(f["hora_utc"], c["fecha"], f["hora"] or "00:00", c["codigo"])
    if calc is not None and calc > ahora:
        frenadas.append((c["codigo"], c["numero"], f["hora"]))
prueba("ninguna de la cola se da por futura", not frenadas,
       "%d frenadas, p.ej. %s" % (len(frenadas), frenadas[:3]))

print()
print("9. CUANTAS DE LA COLA NO LAS PUBLICA NADIE (informativo)")
try:
    from scraper_otb import OTB_IDS
    sin_otb = sum(1 for c in tanda if c["codigo"] not in OTB_IDS)
    print("     de %d miradas, %d no tienen id de OTB: si TVG ya las quito de "
          "su lista, no hay de donde sacarlas" % (len(tanda), sin_otb))
    pistas = sorted({c["nombre"] for c in tanda if c["codigo"] not in OTB_IDS})
    print("     pistas: %s" % ", ".join(p[:18] for p in pistas[:10]))
except Exception as _e:
    print("     no se pudo mirar OTB: %s" % _e)

con.close()
shutil.rmtree(corral, ignore_errors=True)
print()
print("=" * 60)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
sys.exit(1 if fallos else 0)
