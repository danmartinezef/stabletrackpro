#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Recorre el camino del PRIMER CLIENTE, de cero, contra el servidor de verdad.

POR QUE EXISTE. Danny, 23 oct 2026: "No entiendo como no viste ninguna de estas
fallas las 60 veces que te dije que hicieras auditorias". Tenia razon, y la
causa era que las auditorias probaban trozos de codigo en la maquina donde ya
funcionaba, nunca el camino que de verdad recorre una persona.

Esto recorre ese camino entero:

    el superadmin crea un cliente  ->  nace su codigo de activacion
    un computador NUEVO se activa con ese codigo
    la caja baja la jornada DEL SERVIDOR (y se comprueba que no cae a TVG)
    la caja emite un ticket  ->  y el ticket llega al servidor
    el superadmin lo deshabilita  ->  y la caja se apaga
    se rehabilita  ->  y revive

Al final deshace TODO lo que creo y comprueba que la base volvio a cero.

SOLO CORRE SOBRE UN SISTEMA EN CERO. Escribe en la base de verdad -no hay otra
forma de probar esto, porque la activacion pregunta al servidor-, asi que se
niega a arrancar si ya hay clientes: no se toca el negocio de nadie para
hacer una prueba.

    python auditoria_primer_cliente.py
"""
import json, os, shutil, sqlite3, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import StableTrackPro as core

# La base que use el programa en ESTA maquina. Corriendo en el VPS es la del
# servidor; corriendo en la PC de Danny es la suya. No se escribe la ruta a
# mano: un guion con la ruta del servidor dentro solo sirve en el servidor.
SERVIDOR = core.DB_PATH
fallos = 0
def check(q, cond, det=""):
    global fallos
    print("   %-54s %s %s" % (q, "BIEN" if cond else "MAL", det))
    if not cond: fallos += 1

def cuenta(tabla, db=SERVIDOR):
    c = sqlite3.connect(db); n = c.execute("SELECT COUNT(*) FROM %s" % tabla).fetchone()[0]
    c.close(); return n

# ── CANDADO ─────────────────────────────────────────────────────────────────
_c = sqlite3.connect(SERVIDOR)
_ya = _c.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
_c.close()
if _ya:
    print("\n  Hay %d cliente(s) en la base. Esta prueba CREA y BORRA un cliente,"
          " asi que solo corre sobre un sistema en cero para no tocar el negocio"
          " de nadie." % _ya)
    sys.stdout.flush()
    sys.exit(0)

print("=== 0. de donde partimos")
check("el servidor esta en cero de clientes", cuenta("clientes") == 0, cuenta("clientes"))
check("y sin codigos de activacion", cuenta("codigos_activacion") == 0)

print()
print("=== 1. el SUPERADMIN crea el primer cliente (como desde su pantalla)")
core.DB_PATH = SERVIDOR
cid = core.crear_cliente("mi_primer_local", "clave-de-prueba-del-dueno",
                         "Mi Primer Local", nombre="Prueba", contacto="+57")
check("se creo el cliente", bool(cid), cid)
lid = core.crear_local(cid, "Local Centro", encargado="Ana", telefono="+57",
                       porcentaje=0.55)
check("y su local", bool(lid), lid)

codigos = [r[0] for r in sqlite3.connect(SERVIDOR).execute(
    "SELECT codigo FROM codigos_activacion WHERE cliente_id=?", (cid,))]
check("nacio con un codigo de activacion", bool(codigos), codigos)
if not codigos:
    print("\nRESULTADO: sin codigo no hay nada que probar"); sys.exit(1)
CODIGO = codigos[0]
print("      codigo del cliente: %s" % CODIGO)

print()
print("=== 2. UN COMPUTADOR NUEVO se activa con ese codigo")
tmp = tempfile.mkdtemp(prefix="primera_caja_")
core.DB_PATH     = os.path.join(tmp, "stabletrack.db")
core.CONFIG_PATH = os.path.join(tmp, "config.json")
core._ESTADO_PATH = os.path.join(tmp, "estado.json")
core.init_db()
duenio, motivo = core.activar_contra_central(CODIGO)
check("activa a la primera", duenio is not None, motivo)
if duenio:
    check("y sabe de quien es", duenio.get("nombre_negocio") == "Mi Primer Local",
          repr(duenio.get("nombre_negocio")))
cfg = core._cargar_config()
check("quedo con la llave del servidor, sin pegarla a mano",
      len(cfg.get("servidor_central_token") or "") > 20)

print()
print("=== 3. la caja baja la jornada DEL SERVIDOR")
_tvg = core._cargar_desde_tvg
_cayo = {"si": False}
def _espia(*a, **k):
    _cayo["si"] = True
    return _tvg(*a, **k)
core._cargar_desde_tvg = _espia
hips, _ = core._cargar_cartelera()
core._cargar_desde_tvg = _tvg
check("llega la jornada", bool(hips), "%d hipodromos" % len(hips or []))
check("y viene del servidor, no de TVG a escondidas", not _cayo["si"])

print()
print("=== 4. la caja emite un ticket y SUBE al servidor")
cn = sqlite3.connect(core.DB_PATH)
cn.execute("""INSERT INTO tickets (codigo,pin,fecha,hipodromo,carrera_id,
    carrera_nombre,tipo,caballos,monto,premio,anulado,cobrado,caja_id,
    cajero_nombre,num_caja,resultado,caballos_por_puesto,total_apuesta,
    reembolso_monto,cliente_id,caja_num,local_id)
    VALUES ('CAJ001-0001','4321',?,'PRUEBA',1,'#1 x','ganador','[5]',10000,0,0,0,
    'CAJ001','Ana',1,'pendiente','{}',10000,0,?,1,?)""",
    (time.strftime("%Y-%m-%d %H:%M:%S"), cid, lid))
cn.commit(); cn.close()
core.fijar_cliente_en_sesion(cid)
core._procesar_cola_sincronizacion()
check("el ticket llego al servidor", cuenta("tickets") == 1, cuenta("tickets"))
c = sqlite3.connect(SERVIDOR)
r = c.execute("SELECT monto, local_id, cliente_id FROM tickets").fetchone()
c.close()
check("con su monto, su local y su cliente", r == (10000, lid, cid), r)

print()
print("=== 5. el SUPERADMIN lo deshabilita y la caja se apaga")
c = sqlite3.connect(SERVIDOR); c.execute("UPDATE clientes SET habilitado=0 WHERE id=?", (cid,)); c.commit(); c.close()
core._equipo_tg_push = lambda *a, **k: None
core._vigilar_habilitacion()
ap, por = core.cuenta_apagada()
check("la caja queda apagada", ap is True, por)
c = sqlite3.connect(SERVIDOR); c.execute("UPDATE clientes SET habilitado=1 WHERE id=?", (cid,)); c.commit(); c.close()
core._vigilar_habilitacion()
ap, _ = core.cuenta_apagada()
check("y revive al rehabilitarlo", ap is False)

print()
print("=== 6. se deshace TODO: la base vuelve a cero")
core.DB_PATH = SERVIDOR
c = sqlite3.connect(SERVIDOR)
c.execute("DELETE FROM tickets WHERE cliente_id=?", (cid,))
c.execute("DELETE FROM codigos_activacion WHERE cliente_id=?", (cid,))
c.execute("DELETE FROM locales WHERE cliente_id=?", (cid,))
c.execute("DELETE FROM negocio_config WHERE cliente_id=?", (cid,))
c.execute("DELETE FROM clientes WHERE id=?", (cid,))
c.commit()
for t in ("tickets", "clientes", "locales", "cajeros", "codigos_activacion"):
    n = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
    check("%s vuelve a 0" % t, n == 0, n)
print("   carreras intactas: %d" % c.execute("SELECT COUNT(*) FROM carreras").fetchone()[0])
c.close()
shutil.rmtree(tmp, ignore_errors=True)

print()
print("RESULTADO: %s" % ("TODO BIEN" if fallos == 0 else "%d FALLARON" % fallos))
sys.exit(1 if fallos else 0)
