# -*- coding: utf-8 -*-
"""Los avisos del dueño llegan a su bandeja y no se los come el espejo.

POR QUE EXISTE. Danny (29 oct 2026): "el cierre o el aviso de abrir una caja
llega correctamente a Telegram pero en los avisos en la version de escritorio
del dueño no llega nada, no llega ninguno". Eran DOS fallos: esos dos avisos
nunca guardaban nada -solo Telegram-, y los que si existian nacian en el ESPEJO,
que se vacia y se rellena cada 15 segundos.

Se corre:   python pruebas_avisos_dueno.py
"""
import importlib.util as iu
import os
import shutil
import sqlite3
import sys
import tempfile

_AQUI = os.path.dirname(os.path.abspath(__file__))
spec = iu.spec_from_file_location("STP", os.path.join(_AQUI, "StableTrackPro.py"))
core = iu.module_from_spec(spec)
sys.path.insert(0, _AQUI)
spec.loader.exec_module(core)

base = tempfile.mkdtemp(prefix="avi_")
core.DB_PATH = os.path.join(base, "stabletrack.db")
core.init_db()

mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


def cuantas(cid=1):
    core._init_alertas_tabla()
    c = sqlite3.connect(core.DB_PATH)
    try:
        return c.execute("SELECT COUNT(*) FROM alertas WHERE cliente_id=?", (cid,)).fetchone()[0]
    finally:
        c.close()


def vaciar_alertas():
    core._init_alertas_tabla()
    c = sqlite3.connect(core.DB_PATH)
    c.execute("DELETE FROM alertas")
    c.commit()
    c.close()


# Lo que se mando al servidor, para comprobar que fue por ahi y no a la base.
MANDADO = []
NO_HAY_SERVIDOR = {"falla": False}


def _falso_en_central(accion, args, kwargs):
    if NO_HAY_SERVIDOR["falla"]:
        raise core.SinConexionCentral("sin servidor")
    MANDADO.append(("escritorio", accion, list(args)))
    return 777


def _falso_hablar(ruta, cuerpo=None, **kw):
    if ruta == "/api/caja/alerta":
        if NO_HAY_SERVIDOR["falla"]:
            raise OSError("sin servidor")
        MANDADO.append(("caja", ruta, dict(cuerpo or {})))
        return {"ok": True, "id": 888}
    return {"ok": False}


core._en_central = _falso_en_central
core._hablar_con_central = _falso_hablar

print("")
print("1) SIN SERVIDOR, el aviso se guarda aqui (como siempre)")
core._SESION_CENTRAL.activa = False
core._cargar_config = lambda: {}
vaciar_alertas()
MANDADO[:] = []
aid = core.crear_alerta(1, "deuda_alta", "Deuda alta", "detalle", "ref-1")
ver("se guardo en la base de aqui (%s alertas)" % cuantas(), bool(aid) and cuantas() == 1)
ver("y no se mando a ningun servidor", MANDADO == [])

print("")
print("2) CON SESION EN EL SERVIDOR, NACE ALLA y NO en la copia")
# Esto es el fallo de fondo: naciendo en la copia, el espejo la borraba en la
# vuelta siguiente y nadie la veia nunca.
core._SESION_CENTRAL.activa = True
vaciar_alertas()
MANDADO[:] = []
aid = core.crear_alerta(1, "deuda_alta", "Deuda alta", "detalle", "ref-2")
ver("devolvio el id del servidor (%r)" % aid, aid == 777)
ver("se mando por /api/escritorio/crear_alerta",
    len(MANDADO) == 1 and MANDADO[0][0] == "escritorio" and MANDADO[0][1] == "crear_alerta",
    repr(MANDADO))
ver("y NO quedo nada en la copia (%d alertas)" % cuantas(), cuantas() == 0)

print("")
print("3) SI EL SERVIDOR NO CONTESTA, no se escribe en la copia")
# Escribirla ahi seria volver al mismo fallo: se borraria en la vuelta
# siguiente, con la diferencia de que esta vez nadie lo notaria.
vaciar_alertas()
NO_HAY_SERVIDOR["falla"] = True
aid = core.crear_alerta(1, "deuda_alta", "Deuda alta", "detalle", "ref-3")
ver("no devuelve id (%r)" % aid, aid is None)
ver("y la copia sigue vacia (%d)" % cuantas(), cuantas() == 0)
NO_HAY_SERVIDOR["falla"] = False

print("")
print("4) DESDE UNA CAJA, va por su LLAVE")
# Una caja no tiene sesion de usuario, asi que no puede usar la via del
# escritorio: manda por /api/caja/alerta y el negocio lo dice la llave.
core._SESION_CENTRAL.activa = False
core._cargar_config = lambda: {"servidor_central_token": "caja-abc123"}
vaciar_alertas()
MANDADO[:] = []
aid = core.crear_alerta(1, "cierre_caja", "Cierre", "detalle", "ref-4")
ver("devolvio el id del servidor (%r)" % aid, aid == 888)
ver("se mando por /api/caja/alerta",
    len(MANDADO) == 1 and MANDADO[0][1] == "/api/caja/alerta", repr(MANDADO))
ver("el pedido NO lleva cliente_id: lo dice la llave",
    "cliente_id" not in (MANDADO[0][2] if MANDADO else {}), repr(MANDADO))
ver("y no quedo nada en la base de la caja (%d)" % cuantas(), cuantas() == 0)

print("")
print("5) ABRIR TURNO Y CERRAR CAJA dejan su aviso (lo que faltaba)")
core._SESION_CENTRAL.activa = False
core._cargar_config = lambda: {}
core._dueno_quiere = lambda cid, que: True
core._tg_enviar = lambda *a, **k: True
core._destinos_del_local = lambda cid, lid: []
core._equipo_tg_cfg = lambda: ("", "")
core.listar_locales = lambda cid: [{"id": 9, "nombre": "Local Principal"}]
# La marca de "ya avise hoy" tiene que GUARDARSE de verdad: `avisar_apertura_cajero`
# escribe y vuelve a leer para comprobarlo, y si no coincide se rinde -tres
# intentos y se va-. Con un neg_get que siempre devuelve vacio, la funcion
# nunca llegaba a dejar el aviso y la prueba acusaba al programa de un fallo
# que era de la prueba.
_MARCAS = {}
core.neg_get = lambda cid, k, d="": _MARCAS.get((cid, k), d)
core.neg_set = lambda cid, k, v: _MARCAS.__setitem__((cid, k), v)
vaciar_alertas()
core._APERTURAS_AVISADAS.clear()
core.avisar_apertura_cajero(1, 9, 4089, "Valentina", "CAJ001")
hay = cuantas()
ver("abrir turno dejo su aviso (%d)" % hay, hay == 1)
c = sqlite3.connect(core.DB_PATH)
fila = c.execute("SELECT tipo, titulo, detalle FROM alertas").fetchone()
c.close()
ver("y dice el local, la caja y el cajero",
    fila and "Local Principal" in (fila[2] or "") and "001" in (fila[2] or "")
    and "Valentina" in (fila[2] or ""), repr(fila))

vaciar_alertas()
core.avisar_cierre_caja(1, 9, 4089, "Valentina", 100000, 95000, -5000, 7, "manual", "CAJ001")
hay = cuantas()
ver("cerrar caja dejo su aviso (%d)" % hay, hay == 1)
c = sqlite3.connect(core.DB_PATH)
fila = c.execute("SELECT tipo, titulo, detalle FROM alertas").fetchone()
c.close()
ver("y lleva la cifra contada", fila and ("95" in (fila[2] or "")), repr(fila))

print("")
print("6) Y RESPETAN EL INTERRUPTOR del dueño")
core._dueno_quiere = lambda cid, que: False
vaciar_alertas()
core._APERTURAS_AVISADAS.clear()
core.avisar_apertura_cajero(1, 9, 4089, "Valentina", "CAJ001")
core.avisar_cierre_caja(1, 9, 4089, "Valentina", 100000, 95000, -5000, 7, "manual", "CAJ001")
ver("apagado, no deja ningun aviso (%d)" % cuantas(), cuantas() == 0)

shutil.rmtree(base, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
