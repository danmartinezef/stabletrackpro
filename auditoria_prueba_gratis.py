# -*- coding: utf-8 -*-
"""Los 5 dias de prueba: se ven, no se cobran, y al terminar el contador arranca de cero.

Danny (22 oct 2026): "la posibilidad de entregar un periodo de prueba de 5 dias
en el que yo pueda ver lo que producen pero que eso no se cobre, es decir no va
al historial como tal y cuando finalizan los 5 dias, se reinicia el contador".

Son tres cosas distintas y las tres se prueban aqui:

  1. SE VEN. Lo apostado en la prueba se puede mirar aparte, con lo que se dejo
     de cobrar. Una prueba cuyo resultado no se puede medir no sirve para
     decidir si el cliente vale la pena.
  2. NO SE COBRAN. Ni durante ni despues: lo que cae dentro de la ventana no
     entra en la deuda nunca. Si se cobrara al terminar no seria una prueba
     gratis, seria un aplazamiento.
  3. EL CONTADOR ARRANCA DE CERO. Lo que se apuesta DESPUES si se cobra, y se
     cobra entero.

Y una cuarta que no pidio pero que es la que puede costar plata: que la deuda
del cliente siga siendo igual a la suma de sus locales. El descuento se aplica
en DOS consultas distintas —una mira el cliente entero y otra un local—, asi
que si una descuenta y la otra no, las pantallas empiezan a decir cifras
distintas. Eso es justo lo que `cuadre_deuda` vigila.

Trabaja sobre una COPIA de la base: no toca nada real.

    python auditoria_prueba_gratis.py
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)

import StableTrackPro as core

_corral = os.path.join(tempfile.gettempdir(), "st_prueba_gratis")
shutil.rmtree(_corral, ignore_errors=True)
os.makedirs(_corral, exist_ok=True)

# La base buena es la de mas afuera (en un worktree suele quedar una de pruebas).
_real, _b = None, RAIZ
for _ in range(6):
    if os.path.exists(os.path.join(_b, "stabletrack.db")):
        _real = os.path.join(_b, "stabletrack.db")
    _p = os.path.dirname(_b)
    if _p == _b:
        break
    _b = _p
if not _real:
    _real = core.DB_PATH
_db = os.path.join(_corral, "stabletrack.db")
shutil.copy(_real, _db)
core.DB_PATH = _db
core._DIR = _corral
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
core.EXIGIR_IMPRESORA = False
# La clave del superadmin vive FUERA de la base: copiarla no la protege.
core._SUPERADMIN_FLAGS = os.path.join(_corral, "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_corral, "flags_espejo_de_mentira.json")
for _n in ("_AVISADOS_PATH", "_CAIDAS_FUENTES_PATH", "_SUSPENDIDAS_LOCALES_PATH",
           "RESPALDO_DIR", "SOLICITUDES_PATH"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))

fallos = []


def ok(cond, que, detalle=""):
    print(("  OK    " if cond else "  FALLA ") + que
          + (("\n        " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(que)


def _ticket(cli, local, monto, cuando):
    """Un ticket crudo, con la fecha que queramos."""
    con = sqlite3.connect(_db, timeout=15)
    con.execute("""INSERT INTO tickets (codigo, fecha, cliente_id, local_id, monto,
                                        total_apuesta, anulado, cobrado, resultado)
                   VALUES (?,?,?,?,?,?,0,0,'pendiente')""",
                ("PR-%s" % cuando.strftime("%d%H%M%S%f")[:12],
                 cuando.strftime("%Y-%m-%d %H:%M:%S"), cli, local, monto, monto))
    con.commit(); con.close()


print("=" * 72)
print("  LA PRUEBA GRATIS DE %d DIAS" % core.DIAS_PRUEBA)
print("  base de mentira: %s" % _db)
print("=" * 72)
print()

# ── un cliente nuevo, con su local, al 10% ──────────────────────────────────
cid = core.crear_cliente("prueba_gratis_%s" % os.getpid(), "x1234",
                         nombre_negocio="Negocio de prueba", porcentaje=0.5,
                         nombre="Prueba", apellido="Gratis", contacto="3000000000")
lid = core.crear_local(cid, "Local 1", encargado="Enc",
                       telefono="3000000000", porcentaje=0.5)
if isinstance(lid, dict):
    lid = lid.get("id")
if not lid:
    lid = (core.listar_locales(cid) or [{}])[0].get("id")

print("1. SIN PRUEBA, SE COBRA TODO")
_ticket(cid, lid, 100000, datetime.now() - timedelta(hours=2))
antes = core.comision_generada(cid)
ok(abs(antes - 500.0) < 0.01, "100.000 apostados al 0,5%% dan 500 de comision",
   "dio %.2f" % antes)

print()
print("2. CON LA PRUEBA PUESTA, ESO DEJA DE COBRARSE")
# La prueba arranca ANTES de ese ticket, para que quede dentro de la ventana.
core.neg_set(cid, "prueba_desde",
             (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"))
ok(core.prueba_activa(cid), "la prueba figura activa")
ok(abs(core.prueba_dias_restantes(cid) - (core.DIAS_PRUEBA - 0.125)) < 0.05,
   "quedan ~%.1f dias" % (core.DIAS_PRUEBA - 0.125),
   "dice %.2f" % core.prueba_dias_restantes(cid))
dur = core.comision_generada(cid)
ok(abs(dur) < 0.01, "la comision baja a cero", "dio %.2f" % dur)
ok(abs(core.calcular_deuda_cliente(cid)) < 0.01,
   "y la deuda del cliente tambien", "dio %.2f" % core.calcular_deuda_cliente(cid))

print()
print("3. PERO SE VE LO QUE PRODUJO")
info = core.produccion_en_prueba(cid)
ok(abs(info["apostado"] - 100000.0) < 0.01, "se ve lo apostado en la prueba",
   "dice %.2f" % info["apostado"])
ok(info["tickets"] == 1, "y cuantos tickets fueron", "dice %d" % info["tickets"])
ok(abs(info["comision_perdonada"] - 500.0) < 0.01,
   "y cuanta comision se le perdono", "dice %.2f" % info["comision_perdonada"])
print("     apostado %.0f · tickets %d · perdonado %.0f · quedan %.2f dias"
      % (info["apostado"], info["tickets"], info["comision_perdonada"],
         info["dias_restantes"]))

print()
print("4. LA DEUDA DEL CLIENTE SIGUE SIENDO LA SUMA DE SUS LOCALES")
# El descuento va en DOS consultas distintas. Si una descuenta y la otra no, las
# pantallas empiezan a decir cifras distintas sobre la misma plata.
cua = core.cuadre_deuda(cid)
ok(cua["cuadra"], "las dos formulas dan lo mismo",
   "cliente %.2f vs suma de locales %.2f" % (cua["mostrada"], cua["esperada"]))

print()
print("5. CUANDO SE ACABAN LOS %d DIAS, EL CONTADOR ARRANCA DE CERO" % core.DIAS_PRUEBA)
# Se mueve la prueba al pasado: ya termino. Lo de dentro sigue sin cobrarse y lo
# de despues se cobra entero.
core.neg_set(cid, "prueba_desde",
             (datetime.now() - timedelta(days=core.DIAS_PRUEBA + 2))
             .strftime("%Y-%m-%d %H:%M:%S"))
_ticket(cid, lid, 50000, datetime.now() - timedelta(days=core.DIAS_PRUEBA + 1))  # dentro
_ticket(cid, lid, 70000, datetime.now() - timedelta(hours=1))                    # despues
ok(not core.prueba_activa(cid), "la prueba ya no esta activa")
ok(abs(core.prueba_dias_restantes(cid)) < 0.01, "y no quedan dias")
desp = core.comision_generada(cid)
# Solo deberian contar los 100.000 de hoy (fuera de la ventana vieja) y los
# 70.000 nuevos: 170.000 al 0,5% = 850. Los 50.000 de dentro, nunca.
ok(abs(desp - 850.0) < 0.01,
   "se cobra lo de despues (850) y NUNCA lo de la prueba",
   "dio %.2f" % desp)

print()
print("6. LO DE LA PRUEBA NO VUELVE A COBRARSE MAS ADELANTE")
# Es la diferencia entre una prueba gratis y un aplazamiento.
info2 = core.produccion_en_prueba(cid)
ok(abs(info2["apostado"] - 50000.0) < 0.01,
   "lo de dentro de la ventana sigue identificado",
   "dice %.2f" % info2["apostado"])
ok(abs(core.comision_generada(cid) - desp) < 0.01,
   "y la comision no cambia por mirarla otra vez")

print()
print("7. NO SE PUEDE REGALAR DOS VECES")
core.neg_set(cid, "prueba_desde", None)
ok(core.iniciar_prueba(cid, "superadmin"), "se puede dar la prueba")
ok(not core.iniciar_prueba(cid, "superadmin"), "pero no dos veces al mismo")
ok(core.cancelar_prueba(cid), "se puede quitar a proposito")

print()
print("8. UN CLIENTE SIN PRUEBA NO SE ENTERA DE NADA")
cid2 = core.crear_cliente("sin_prueba_%s" % os.getpid(), "x1234",
                          nombre_negocio="Otro", porcentaje=0.5,
                          nombre="Sin", apellido="Prueba", contacto="3000000001")
lid2 = core.crear_local(cid2, "Local 1", encargado="Enc",
                        telefono="3000000001", porcentaje=0.5)
if isinstance(lid2, dict):
    lid2 = lid2.get("id")
if not lid2:
    lid2 = (core.listar_locales(cid2) or [{}])[0].get("id")
_ticket(cid2, lid2, 200000, datetime.now() - timedelta(hours=1))
ok(abs(core.comision_generada(cid2) - 1000.0) < 0.01,
   "se le cobra todo, como siempre", "dio %.2f" % core.comision_generada(cid2))
ok(core.produccion_en_prueba(cid2)["apostado"] == 0.0,
   "y no figura produccion de prueba")

shutil.rmtree(_corral, ignore_errors=True)
print()
print("=" * 72)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
sys.stdout.flush()
os._exit(1 if fallos else 0)
