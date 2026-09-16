# -*- coding: utf-8 -*-
"""AUDITORIA: la prueba de por que un ticket gano o perdio queda escrita.

Danny (15 sep 2026): "no entiendo por que sigues encontrando errores tan graves
cuando haces auditorias y segun tu no hay mas errores".

Esta auditoria nace de uno de esos. El resultado de un ticket se decide con el
feed EN VIVO de TVG, que vive en la MEMORIA del proceso: `_premio_wps_poll` lee
`carrera["_resultado"]` y al cerrar la app eso se esfuma. De 283 tickets ya
resueltos, 105 no tenian el resultado guardado en NINGUN lado. Entre ellos tres
de $72.000 del 2 de septiembre, sobre una carrera de "Mountaineer" que en la
base no tiene ni un caballo ni una hora: marcados perdedor, sin forma de
comprobarlo.

Ninguna auditoria anterior lo vio porque todas preguntaban "¿decide bien?" y
ninguna preguntaba "¿queda escrito CON QUE decidio?". Un sistema que mueve plata
tiene que poder mostrar por que decidio, meses despues y con la app cerrada.

Corre sobre una COPIA de la base y con los archivos de estado desviados a una
carpeta temporal. No manda un solo mensaje. (La leccion del 6 de septiembre:
copiar la base NO alcanza, las suspensiones viven en JSON al lado del programa.)

    python auditoria_prueba_resultado.py     # 0 si todo bien, 1 si algo falla
"""
import json
import os
import shutil
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
os.chdir(RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import StableTrackPro as core

corral = os.path.join(tempfile.gettempdir(), "st_prueba_resultado")
shutil.rmtree(corral, ignore_errors=True)
os.makedirs(corral)
db = os.path.join(corral, "stabletrack.db")
# La base de VERDAD, no la del worktree (que esta casi vacia): la prueba 6
# solo vale si se leen los 313 tickets reales.
REAL = os.path.join(os.path.dirname(RAIZ), "stabletrack.db")   # la de al lado, si la hay
shutil.copy(REAL if os.path.exists(REAL) else core.DB_PATH, db)
core.DB_PATH = db
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
for n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH", "_CIERRES_MANUALES_PATH",
          "_AVISADOS_PATH", "_SUSP_ARCHIVO", "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH"):
    v = getattr(core, n, None)
    if isinstance(v, str):
        setattr(core, n, os.path.join(corral, os.path.basename(v)))

core.init_db()
fallos = []


def ok(cond, que):
    print(("  OK   " if cond else "  FALLA") + "  " + que)
    if not cond:
        fallos.append(que)


print("=" * 74)
print("  1. la columna existe tras migrar")
print("=" * 74)
import sqlite3
con = sqlite3.connect(db)
cols = {r[1] for r in con.execute("PRAGMA table_info(tickets)")}
ok("prueba_resultado" in cols, "la columna prueba_resultado se creo sola")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  2. un PERDEDOR deja escrito por que perdio")
print("=" * 74)
carrera = {"db_carrera_id": 999001, "numero": 6, "estado": "finished",
           "caballos": [{"num": 3, "nombre": "Myra Fleener", "odds": 16.0},
                        {"num": 5, "nombre": "Amadora's Empire", "odds": 0.8}],
           "_resultado": [{"num": "5", "pos": 1, "win": 3.6, "place": 2.4, "show": 2.1},
                          {"num": "7", "pos": 2, "win": 0, "place": 4.2, "show": 3.0},
                          {"num": "3", "pos": 3, "win": 0, "place": 0, "show": 5.8}]}
core.HIPODROMOS = [{"nombre": "Mountaineer", "carreras": [carrera]}]

tid = core._max_ticket_id() + 1
core.save_ticket({
    "id": tid, "codigo": "PRB-0001", "pin": "999901", "fecha": "2026-09-16 10:00",
    "hipodromo": "Mountaineer", "carrera_id": 1, "carrera_nombre": "#6 Carrera 6",
    "tipo": "Ganador", "caballos": [{"num": 3, "nombre": "Myra Fleener"}],
    "monto": 2000, "premio": 0, "db_carrera_id": 999001, "cliente_id": 1,
    "total_apuesta": 2000, "caja_id": "CAJ001", "num_caja": 901, "caja_num": 901})

tks = [t for t in core.load_tickets() if t["codigo"] == "PRB-0001"]
core._resolver_tickets(tks)
fila = con.execute("SELECT resultado, prueba_resultado FROM tickets WHERE codigo='PRB-0001'").fetchone()
ok(fila[0] == "perdedor", "el ticket queda perdedor (jugo el 3, gano el 5)")
ok(bool(fila[1]), "quedo escrita la prueba")
if fila[1]:
    p = json.loads(fila[1])
    print("      %s" % fila[1][:160])
    lleg = (p.get("carrera") or {}).get("llegada") or []
    gan = [x for x in lleg if x.get("pos") == 1]
    ok(gan and gan[0]["num"] == "5", "la prueba dice que gano el 5")
    ok((p.get("carrera") or {}).get("fuente") == "tvg-vivo", "dice de donde salio")
    ok("cuando" in p, "dice cuando se decidio")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  3. un GANADOR tambien, con su dividendo")
print("=" * 74)
core.save_ticket({
    "id": core._max_ticket_id() + 1, "codigo": "PRB-0002", "pin": "999902", "fecha": "2026-09-16 10:00",
    "hipodromo": "Mountaineer", "carrera_id": 1, "carrera_nombre": "#6 Carrera 6",
    "tipo": "Ganador", "caballos": [{"num": 5, "nombre": "Amadora's Empire"}],
    "monto": 2000, "premio": 0, "db_carrera_id": 999001, "cliente_id": 1,
    "total_apuesta": 2000, "caja_id": "CAJ001", "num_caja": 902, "caja_num": 902})
tks = [t for t in core.load_tickets() if t["codigo"] == "PRB-0002"]
core._resolver_tickets(tks)
fila = con.execute("SELECT resultado, premio, prueba_resultado FROM tickets WHERE codigo='PRB-0002'").fetchone()
ok(fila[0] == "ganador", "el ticket queda ganador")
ok(fila[1] == int(2000 * 3.6 / 2), "el premio sale del dividendo: 2000 x 3.6/2 = %d" % int(2000*3.6/2))
ok(bool(fila[2]), "quedo escrita la prueba")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  4. sin feed vivo, la prueba sale de pagos_carrera")
print("=" * 74)
con.execute("""INSERT INTO pagos_carrera (id_carrera, ganador_num, ganador_nombre,
               segundo_num, tercero_num, pago_win, pago_place, pago_show,
               exacta_nums, pago_exacta, fecha_resultado)
               VALUES (999002,'4','Un Caballo','2','9',5.4,2.2,1.8,'4-2',22.5,'2026-09-16T10:00:00')""")
con.commit()
core._olvidar_resultados_cacheados()
core.HIPODROMOS = []          # nada en memoria: la app acaba de arrancar
core.save_ticket({
    "id": core._max_ticket_id() + 1, "codigo": "PRB-0003", "pin": "999903", "fecha": "2026-09-16 10:00",
    "hipodromo": "Mountaineer", "carrera_id": 2, "carrera_nombre": "#7 Carrera 7",
    "tipo": "Ganador", "caballos": [{"num": 4, "nombre": "Un Caballo"}],
    "monto": 1000, "premio": 0, "db_carrera_id": 999002, "cliente_id": 1,
    "total_apuesta": 1000, "caja_id": "CAJ001", "num_caja": 903, "caja_num": 903})
tks = [t for t in core.load_tickets() if t["codigo"] == "PRB-0003"]
core._resolver_tickets(tks)
fila = con.execute("SELECT resultado, prueba_resultado FROM tickets WHERE codigo='PRB-0003'").fetchone()
ok(fila[0] == "ganador", "resuelve sin feed vivo, desde pagos_carrera")
ok(bool(fila[1]), "y tambien deja la prueba")
if fila[1]:
    p = json.loads(fila[1])
    ok((p.get("carrera") or {}).get("fuente") == "pagos_carrera", "dice que salio de pagos_carrera")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  5. la prueba NO se reescribe despues")
print("=" * 74)
antes = con.execute("SELECT prueba_resultado FROM tickets WHERE codigo='PRB-0001'").fetchone()[0]
core.update_ticket_prueba(tid, json.dumps({"cuando": "otra cosa"}))
despues = con.execute("SELECT prueba_resultado FROM tickets WHERE codigo='PRB-0001'").fetchone()[0]
ok(antes == despues, "lo que se vio al decidir no se puede sobreescribir")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  6. los tickets viejos siguen leyendose igual")
print("=" * 74)
try:
    viejos = core.load_tickets()
    ok(len(viejos) >= 3, "se leen los %d tickets de la base sin romperse" % len(viejos))
    ok(all("prueba_resultado" in t for t in viejos[:20]), "todos traen el campo nuevo")
except Exception as e:
    ok(False, "load_tickets fallo: %s" % e)

# ---------------------------------------------------------------------------
print("=" * 74)
print("  7. un ticket NO se juzga contra otra carrera")
print("=" * 74)
# El ticket sabe su carrera (999003) pero esa carrera NO esta cargada. En memoria
# hay OTRA con el mismo carrera_id volatil (90999) — que es justo lo que pasa: el
# id volatil se reasigna en cada recarga. Si el programa cae a ese id, juzga el
# ticket contra una carrera ajena y lo marca perdedor. Paso de verdad con
# CAJ001-0264, 0265 y 0078.
otra = {"id": 90999, "db_carrera_id": 999001, "numero": 3, "estado": "finished",
        "caballos": [{"num": 9, "nombre": "Otro Caballo", "odds": 2.0}],
        "_resultado": [{"num": "9", "pos": 1, "win": 5.0, "place": 2.0, "show": 1.5}]}
core.HIPODROMOS = [{"nombre": "Otra Pista", "carreras": [otra]}]
tk_falso = {"db_carrera_id": 999003, "carrera_id": 90999,
            "tipo": "Ganador", "monto": 5000,
            "caballos": [{"num": 4, "nombre": "El Mio"}]}
ok(core._carrera_viva(tk_falso) is None,
   "sabiendo su carrera y no estando cargada, no agarra otra")
premio, hay = core._resultado_ticket(tk_falso)
ok(not hay, "sin resultado de SU carrera, se queda pendiente en vez de perdedor")

# Y con el resultado de SU carrera guardado, se resuelve bien: no se pierde nada.
con.execute("""INSERT INTO pagos_carrera (id_carrera, ganador_num, ganador_nombre,
               segundo_num, tercero_num, pago_win, pago_place, pago_show, fecha_resultado)
               VALUES (999003,'4','El Mio','1','2',4.37,2.1,1.6,'2026-09-16T11:00:00')""")
con.commit()
core._olvidar_resultados_cacheados()
premio, hay = core._resultado_ticket(tk_falso)
ok(hay and premio == int(5000 * 4.37),
   "con el resultado de su carrera gana: 5000 x 4.37 = %d (dio %s)" % (int(5000*4.37), premio))

# Un ticket VIEJO sin id estable si puede seguir usando el volatil: es lo unico
# que tiene.
tk_viejo = {"carrera_id": 90999, "tipo": "Ganador", "monto": 1000,
            "caballos": [{"num": 9, "nombre": "Otro Caballo"}]}
ok(core._carrera_viva(tk_viejo) is otra,
   "un ticket sin id estable sigue usando el volatil (es lo unico que tiene)")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  8. alguien vuelve a mirar los tickets YA decididos")
print("=" * 74)
# Tres tickets sobre la carrera 999002, donde gano el 4 (ya insertada arriba en
# pagos_carrera). El primero jugo el 4 y esta marcado PERDEDOR: eso es lo que
# paso de verdad con CAJ001-0264. El segundo jugo el 9 y esta marcado GANADOR.
# El tercero jugo el 9, esta marcado ganador y YA ESTA COBRADO.
def _mete(cod, num, resultado, cobrado=0):
    tid = core._max_ticket_id() + 1
    core.save_ticket({
        "id": tid, "codigo": cod, "pin": "9999%02d" % (tid % 100),
        "fecha": core.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "hipodromo": "Mountaineer", "carrera_id": 2, "carrera_nombre": "#7 Carrera 7",
        "tipo": "Ganador", "caballos": [{"num": num, "nombre": "X"}],
        "monto": 1000, "premio": 0, "db_carrera_id": 999002, "cliente_id": 1,
        "total_apuesta": 1000, "caja_id": "CAJ001", "num_caja": tid, "caja_num": tid})
    con.execute("UPDATE tickets SET resultado=?, cobrado=? WHERE id=?", (resultado, cobrado, tid))
    con.commit()
    return tid

id_mal   = _mete("PRB-0010", 4, "perdedor")        # gano y dice que perdio
id_alrev = _mete("PRB-0011", 9, "ganador")         # perdio y dice que gano
id_cobr  = _mete("PRB-0012", 9, "ganador", 1)      # idem, pero ya cobrado

avisados = []
core.notificar_evento = lambda t, m="", *a, **k: avisados.append("%s %s" % (t, m))
core._ultima_revision_veredictos = 0.0
n = core._revisar_veredictos_decididos(intervalo=0)

def _res(tid):
    return con.execute("SELECT resultado, premio, prueba_resultado FROM tickets WHERE id=?",
                       (tid,)).fetchone()

r_mal = _res(id_mal)
ok(r_mal[0] == "ganador", "el que habia GANADO y decia perdedor: corregido")
ok(r_mal[1] == int(1000 * 5.4), "con su premio bien puesto (1000 x 5.4 = 5400, dio %s)" % r_mal[1])
ok(bool(r_mal[2]), "y queda escrita la prueba de la correccion")
ok(_res(id_alrev)[0] == "ganador",
   "el que decia ganador y habia perdido: NO se toca solo (quitar un premio no lo hace un programa)")
ok(_res(id_cobr)[0] == "ganador", "el ya COBRADO no se toca")
ok(any("PRB-0011" in a for a in avisados), "pero avisa del que dice ganador y perdio")
ok(any("PRB-0012" in a for a in avisados), "y avisa del cobrado")
ok(n == 1, "corrige uno solo, no los tres (corrigio %d)" % n)

core._ultima_revision_veredictos = 0.0
antes = len(avisados)
core._revisar_veredictos_decididos(intervalo=0)
ok(_res(id_mal)[0] == "ganador", "al repasar otra vez no deshace lo ya corregido")

import time as _t
core._ultima_revision_veredictos = _t.time()
ok(core._revisar_veredictos_decididos(intervalo=600) == 0,
   "y no se repite antes de tiempo: lleva su propio reloj")

# ---------------------------------------------------------------------------
print("=" * 74)
print("  9. el programa detecta solo un cambio de codigo de pista")
print("=" * 74)
core._PISTAS_AVISADAS_PATH = os.path.join(corral, "pistas_avisadas.json")


def _pista(codigo, nombre):
    con.execute("INSERT INTO hipodromos (codigo, nombre, pais) VALUES (?,?,'USA')",
                (codigo, nombre))
    return con.execute("SELECT id FROM hipodromos WHERE codigo=?", (codigo,)).fetchone()[0]


def _carrera(hid, fecha, numero, caballos):
    # Solo las columnas que existen seguro: esta prueba corre sobre una copia que
    # puede venir de una base vieja (la del worktree no tiene `estado`).
    cur = con.execute("INSERT INTO carreras (id_hipodromo, fecha, numero, hora) "
                      "VALUES (?,?,?,'1:00 PM')", (hid, fecha, numero))
    cid = cur.lastrowid
    for i, nom in enumerate(caballos, start=1):
        con.execute("INSERT INTO participantes (id_carrera, numero_caballo, nombre_caballo, retirado) "
                    "VALUES (?,?,?,0)", (cid, i, nom))
    return cid


# (a) LA MISMA pista con dos codigos: mismos caballos el mismo dia y numero.
v = _pista("ZZ1", "Pruebalandia Downs")
n = _pista("ZZ2", "Downs at Pruebalandia")
_carrera(v, "2026-09-16", 1, ["Rayo", "Trueno", "Centella"])
_carrera(n, "2026-09-16", 1, ["Rayo", "Trueno", "Centella"])

# (b) DOS pistas distintas que se llaman igual: el caso Emerald.
e1 = _pista("ZZ3", "Esmeralda Downs")
e2 = _pista("ZZ4", "Esmeralda")
_carrera(e1, "2026-09-16", 1, ["Uno", "Dos", "Tres"])
_carrera(e2, "2026-09-16", 1, ["Cuatro", "Cinco", "Seis"])
con.commit()

avisos = []
core.notificar_evento = lambda t, m="", *a, **k: avisos.append("%s %s" % (t, m))
core._ultima_revision_pistas = 0.0
cuantos = core._vigilar_pistas_duplicadas(intervalo=0)

texto = " ".join(avisos)
ok("ZZ1" in texto and "ZZ2" in texto, "avisa de la pista que cambio de codigo")
ok("ZZ3" not in texto and "ZZ4" not in texto,
   "NO avisa de dos pistas distintas que se llaman igual (el caso Emerald)")
ok(cuantos == 1, "avisa de una sola pareja (aviso de %d)" % cuantos)

avisos.clear()
core._ultima_revision_pistas = 0.0
core._vigilar_pistas_duplicadas(intervalo=0)
ok(not avisos, "no repite el aviso de la misma pareja (no se vuelve ruido)")

core._ultima_revision_pistas = _t.time()
ok(core._vigilar_pistas_duplicadas(intervalo=600) == 0,
   "y lleva su propio reloj: no se revisa a cada rato")

print("=" * 74)
if fallos:
    print("  FALLARON %d:" % len(fallos))
    for f in fallos:
        print("    - %s" % f)
    sys.exit(1)
print("  TODO BIEN")
sys.exit(0)
