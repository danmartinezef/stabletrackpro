# -*- coding: utf-8 -*-
"""El espejo se contrasta con el servidor, se rehace si no cuadra, y avisa.

POR QUE EXISTE. Danny (29 oct 2026): "las deudas y lo que voy ganando sigue
saliendo en 0". La copia que leen los paneles de escritorio se habia quedado sin
tickets y el Superadmin mostro 0 con total seguridad, mientras el servidor tenia
las cifras bien. Arreglada la causa de ESE fallo queda el riesgo de siempre: una
copia que no cuadra y nadie se entera, porque un numero equivocado tiene la
misma cara que uno bueno.

Se corre:   python pruebas_espejo_contraste.py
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

base = tempfile.mkdtemp(prefix="esp_")
core.DB_PATH = os.path.join(base, "stabletrack_servidor.db")
core.ESPEJO_PATH = core.DB_PATH
core.init_db()

mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    # La consola de Windows es cp1252 y no sabe pintar el triangulo del aviso:
    # sin esto, la prueba revienta AL CONTAR lo que encontro.
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


def un_ticket(cliente_id, codigo, cambio, monto):
    return {"cliente_id": cliente_id, "codigo": codigo, "cambio": cambio,
            "monto": monto, "fecha": "2026-10-29 00:31", "local_id": 5,
            "anulado": 0, "cobrado": 0}


# Lo que diria el servidor, y lo que se le pide. `_hablar_con_central` se
# reemplaza: aqui no hay servidor, y lo que se prueba es la DECISION, no la red.
DICE_EL_SERVIDOR = {"por_cliente": {}}
TANDAS = []


def _falso_central(ruta, **kw):
    if "resumen" in ruta:
        return dict(DICE_EL_SERVIDOR, ok=True)
    return dict(TANDAS.pop(0), ok=True) if TANDAS else {"ok": False}


core._hablar_con_central = _falso_central
core._SESION_CENTRAL.token = "ficticio"
# `activa` dice "este equipo trabaja contra un servidor central". Sin ponerlo,
# `espejo_al_dia` contesta que todo bien por otro camino -sin servidor, la base
# de aqui es la unica verdad- y la prueba pasaria sin probar nada.
core._SESION_CENTRAL.activa = True
core._SESION_CENTRAL.rol = "superadmin"


def cuantos():
    c = sqlite3.connect(core.DB_PATH)
    try:
        return c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    finally:
        c.close()


def vaciar():
    c = sqlite3.connect(core.DB_PATH)
    c.execute("DELETE FROM tickets")
    c.commit()
    c.close()


DOS = [un_ticket(4, "A-1", 10, 20000), un_ticket(4, "A-2", 11, 30000)]


def tanda(tickets):
    return {"tablas": {}, "tickets": list(tickets), "borrados": [],
            "hasta": 11, "mas": False}


print("")
print("1) CUANDO CUADRA, no se toca nada")
TANDAS[:] = [tanda(DOS)]
DICE_EL_SERVIDOR = {"por_cliente": {"4": {"n": 2, "suma": 50000}}}
ok = core.bajar_espejo()
ver("se bajo y cuadra (%d tickets)" % cuantos(), ok and cuantos() == 2)
ver("no se anota desacuerdo (%r)" % core._espejo_hilo["desacuerdo"],
    core._espejo_hilo["desacuerdo"] == "")
ver("y el panel dice que puede confiar", core.espejo_al_dia()[0] is True)

print("")
print("2) CUANDO FALTAN TICKETS, se rehace la copia ENTERA")
# El dano exacto del 29 oct: la copia vacia CON EL CURSOR AL DIA. La primera
# tanda no trae nada -como le pasaba a el-; tras rehacerla, llega todo.
vaciar()
ver("la copia quedo vacia a proposito (%d)" % cuantos(), cuantos() == 0)
TANDAS[:] = [tanda([]), tanda(DOS)]
core._espejo_hilo["rehecho"] = 0
ok = core.bajar_espejo()
ver("se dio cuenta y los recupero (%d de 2)" % cuantos(), ok and cuantos() == 2)
ver("y deja de avisar", core.espejo_al_dia()[0] is True)

print("")
print("3) SI TRAS REHACERLA SIGUE SIN CUADRAR, se avisa y NO se calla")
vaciar()
TANDAS[:] = [tanda([]), tanda([])]
core._espejo_hilo["rehecho"] = 0
core.bajar_espejo()
ver("queda anotado el desacuerdo (%r)" % core._espejo_hilo["desacuerdo"],
    "0 de 2" in core._espejo_hilo["desacuerdo"])
al_dia, motivo = core.espejo_al_dia()
ver("el panel AVISA en vez de mostrar el cero (%s)" % motivo, al_dia is False)
ver("y no entra en bucle rehaciendola (rehecho=%s)" % core._espejo_hilo["rehecho"],
    core._espejo_hilo["rehecho"] <= 1)

print("")
print("4) LAS SUMAS tambien se comparan, no solo el numero de tickets")
vaciar()
TANDAS[:] = [tanda(DOS), tanda(DOS)]
DICE_EL_SERVIDOR = {"por_cliente": {"4": {"n": 2, "suma": 999999}}}
core._espejo_hilo["rehecho"] = 0
core.bajar_espejo()
ver("dos tickets pero la suma no cuadra: se avisa (%r)"
    % core._espejo_hilo["desacuerdo"], "suma" in core._espejo_hilo["desacuerdo"])

print("")
print("5) SI NO SE PUEDE PREGUNTAR, no se acusa a nadie")
DICE_EL_SERVIDOR = {"por_cliente": {"4": {"n": 2, "suma": 50000}}}
vaciar()
TANDAS[:] = [tanda(DOS)]
core._espejo_hilo["rehecho"] = 0
core.bajar_espejo()            # deja la copia buena y sin desacuerdo

def _central_mudo(ruta, **kw):
    if "resumen" in ruta:
        return {"ok": False}
    return _falso_central(ruta, **kw)

core._hablar_con_central = _central_mudo
TANDAS[:] = [tanda([])]
core.bajar_espejo()
ver("sin resumen no se inventa un desacuerdo (%r)" % core._espejo_hilo["desacuerdo"],
    core._espejo_hilo["desacuerdo"] == "")
core._hablar_con_central = _falso_central

print("")
print("6) LA TIRA DE AVISO se muestra y se esconde de verdad")
# Se abre una ventana escondida: lo que se comprueba es que la tira APAREZCA
# cuando hay que avisar y DESAPAREZCA cuando no, no como se ve.
try:
    import tkinter as tk
    _raiz = tk.Tk(); _raiz.withdraw()
    _cab = tk.Frame(_raiz, height=10); _cab.pack(fill="x")
    _cuerpo = tk.Frame(_raiz); _cuerpo.pack(fill="both", expand=True)
    marco, etq = core.tira_de_aviso_espejo(_raiz, debajo_de=_cab)
    _raiz.update()
    # Se mira si esta EMPAQUETADA, no si se ve: la ventana de la prueba esta
    # escondida a proposito y `winfo_ismapped` contestaria 0 siempre.
    ver("nace escondida", marco.winfo_manager() != "pack")
    core._espejo_hilo["desacuerdo"] = "cliente 4: 0 de 14 tickets"
    hay = core.pintar_aviso_espejo(marco, etq)
    _raiz.update()
    ver("con desacuerdo SALE y dice que son 14",
        hay and marco.winfo_manager() == "pack" and "14" in etq.cget("text"),
        etq.cget("text")[:70])
    ver("y queda pegada a la cabecera, no al final de la ventana",
        _raiz.pack_slaves().index(marco) == 1, repr(_raiz.pack_slaves()))
    core._espejo_hilo["desacuerdo"] = ""
    core._espejo_hilo["ultima"] = __import__("time").time()
    hay = core.pintar_aviso_espejo(marco, etq)
    _raiz.update()
    ver("cuando se arregla, se esconde",
        (not hay) and marco.winfo_manager() != "pack")
    _raiz.destroy()
except Exception as e:
    ver("la tira se pudo probar", False, repr(e))

print("")
print("7) PANEL SIN CONECTAR AL SERVIDOR: se avisa, no se calla")
# El caso de Danny del 29 oct: el telefono registra el pago y la deuda baja,
# pero el escritorio sigue mostrando la deuda vieja. No es que no se refresque:
# es que esta leyendo OTRA base.
_act = core._SESION_CENTRAL.activa
core._SESION_CENTRAL.activa = False
_cfg_real = core._cargar_config
core._cargar_config = lambda: {"servidor_central_token": "caja-abc123"}
al_dia, motivo = core.espejo_al_dia()
ver("una caja activada sin sesion AVISA (%s)" % motivo, al_dia is False)
ver("y dice que no vera lo del telefono", "telefono" in motivo or "tel" in motivo)
core._cargar_config = lambda: {}
ver("una instalacion suelta NO se queja", core.espejo_al_dia()[0] is True)
core._cargar_config = _cfg_real
core._SESION_CENTRAL.activa = _act

shutil.rmtree(base, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
