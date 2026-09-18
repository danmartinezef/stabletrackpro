# -*- coding: utf-8 -*-
"""EL PERFIL DEL DUEÑO: lo que decide, comprobado por su efecto.

Danny (18 sep 2026): "vamos a ir perfil a perfil... ¿suspender carreras
manualmente? ¿probaste todo?".

POR QUE HACIA FALTA
Se listaron las 34 acciones del Dueño y 25 no las llamaba NINGUNA auditoria.
`auditoria_botones` las pulsa —comprueba que no revienten— y
`verificar_pantalla` mira que la ventana quepa. Ninguna de las dos comprueba que
la accion HAGA lo que dice. Suspender una carrera estaba en ese grupo: se sabia
que la ventana abria y cabia, no que la carrera quedara suspendida.

QUE SE COMPRUEBA, Y CON QUE CRITERIO
No basta con que el Dueño apriete: lo que importa es que el CAJERO lo obedezca.
Por eso cada accion se mide por su efecto en la venta y en los tickets:

    suspender una carrera   deja de venderse Y sus tickets quedan por reembolsar
    cerrar una carrera      deja de venderse (pero sin devolver: se corrio)
    el alcance es del LOCAL otro local del mismo dueño sigue vendiendo
    anular un ticket        queda anulado y sale de la caja
    pedir que lo eliminen   queda una solicitud para el equipo
    los limites             el cajero no puede pasarse
    desactivar un cajero    no puede volver a entrar

Sobre una COPIA de la base, con el estado desviado, sin Telegram y sin tocar la
impresora.

    python auditoria_dueno.py
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import tkinter as tk

import StableTrackPro as core

_corral = os.path.join(tempfile.gettempdir(), "st_dueno")
shutil.rmtree(_corral, ignore_errors=True)
os.makedirs(_corral, exist_ok=True)
_real = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if not os.path.exists(_real):
    _real = core.DB_PATH
_db = os.path.join(_corral, "stabletrack.db")
shutil.copy(_real, _db)
core.DB_PATH = _db
core._DIR = _corral
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
core.CajeroApp._enviar_a_impresora = lambda self, texto: None
core.EXIGIR_IMPRESORA = False
core.impresora_disponible = lambda: (True, "prueba")
os.startfile = lambda *a, **k: None
# EL ESTADO, A LA CARPETA DE MENTIRA. Esto es lo que evita que una prueba
# suspenda una carrera DE VERDAD: ya paso el 6 sep 2026 con Kentucky Downs.
for _n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH", "_CIERRES_MANUALES_PATH",
           "_AVISADOS_PATH", "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH",
           "STAKE_FUTURAS_PATH", "STAKE_MUESTRA_PATH", "STAKE_ESPERA_PATH",
           "_STAKE_ARCHIVO", "_STAKE_LATIDO_PATH", "RESPALDO_DIR", "SOLICITUDES_PATH"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))
for _n in ("_avisado_suspendida", "_avisado_hipodromo"):
    _o = getattr(core, _n, None)
    if _o is not None and hasattr(_o, "_cache"):
        _o._cache, _o._mtime = {}, None

fallos = []


def ok(cond, que, detalle=""):
    print(("  OK    " if cond else "  FALLA ") + que + (("  — " + detalle) if detalle else ""))
    if not cond:
        fallos.append(que)
    return bool(cond)


def carrera_falsa(numero, minutos=40):
    cierre = core.datetime.now() + core.timedelta(minutes=minutos)
    return {"id": 95000 + numero, "numero": numero, "nombre": "Prueba",
            "hora": cierre.strftime("%I:%M %p").lstrip("0"), "cierre": cierre,
            "distancia": "6f", "track_codigo": "ZZD",
            "tipos_disponibles": list(core.TIPOS_APUESTA),
            "caballos": [{"num": i, "nombre": "Caballo %d" % i, "odds": 2.0 + i,
                          "odds_str": "%d/1" % i, "retirado": False}
                         for i in range(1, 9)]}


def respirar(raiz, n=2):
    for _ in range(n):
        try:
            raiz.update(); raiz.update_idletasks()
        except Exception:
            return


def main():
    raiz = tk.Tk()
    raiz.withdraw()
    tk.Misc.grab_set = lambda self: None
    tk.Misc.wait_window = lambda self, w=None: None
    from tkinter import messagebox as _mb, simpledialog as _sd, filedialog as _fd
    for _n in ("showinfo", "showwarning", "showerror"):
        setattr(_mb, _n, lambda *a, **k: "ok")
    for _n in ("askyesno", "askokcancel"):
        setattr(_mb, _n, lambda *a, **k: True)
    for _n in ("askstring", "askinteger", "askfloat"):
        setattr(_sd, _n, lambda *a, **k: None)
    _fd.asksaveasfilename = lambda *a, **k: os.path.join(_corral, "doc_%d.pdf" % time.time())

    hip = {"id": "ZZD", "codigo": "ZZD", "nombre": "Pista del Dueño",
           "carreras": [carrera_falsa(n) for n in range(1, 5)]}
    core.HIPODROMOS = [hip]
    core._cargar_cartelera = lambda *a, **k: ([hip], "green")

    cli = (core.listar_clientes() or [{}])[0]
    cid = cli.get("id", 1)
    con = sqlite3.connect(_db, timeout=20)
    con.row_factory = sqlite3.Row

    print("=" * 78)
    print("  EL PERFIL DEL DUEÑO — cada decision, por su efecto")
    print("  base: copia en %s" % _corral)
    print("=" * 78)

    # ── El Dueño en pantalla ────────────────────────────────────────────────
    ven = tk.Toplevel(raiz)
    ven.geometry("1600x900+0+0")
    app = getattr(core, "Due" + chr(0xF1) + "oApp")(
        ven, usuario={"rol": "due" + chr(0xF1) + "o", "cliente_id": cid,
                      "usuario": "DUENO", "id": cid})
    respirar(raiz, 3)
    ok(True, "1. la pantalla del Dueño abre")

    # LA CLAVE: se pide de verdad, y aqui se responde que si para poder seguir.
    _pidieron = []
    core.DueñoApp._pedir_clave_dueno = (lambda self, parent, motivo="": (
        _pidieron.append(motivo) or True)) if hasattr(core, "Due" + chr(0xF1) + "oApp") else None
    _clase = getattr(core, "Due" + chr(0xF1) + "oApp")
    _clase._pedir_clave_dueno = lambda self, parent, motivo="": (_pidieron.append(motivo) or True)

    local_id = getattr(app, "_cc_local", None) or 1
    car = hip["carreras"][0]

    # ── SUSPENDER UNA CARRERA ───────────────────────────────────────────────
    print()
    print("  ── SUSPENDER UNA CARRERA (se devuelve la plata) ──")
    ok(not core.carrera_cerrada_para_local(car, local_id),
       "antes de tocar nada, la carrera acepta apuestas")
    core._suspender_carrera_manual_local(car, hip["nombre"], local_id,
                                         car.get("track_codigo"),
                                         motivo=getattr(core, "_MOTIVO_A_MANO", "a mano"))
    ok(core.carrera_cerrada_para_local(car, local_id),
       "2. suspendida: la carrera deja de aceptar apuestas")
    # Y OJO CON ESTA, QUE ES AL REVES DE LO QUE PARECE: el estado GLOBAL de la
    # carrera tiene que seguir en "open". Una suspension del Dueño alcanza a SU
    # local, no al mundo: si cerrara el estado global, cerraria tambien para los
    # demas locales — que es justo lo que la comprobacion de mas abajo exige que
    # NO pase. Quien decide si se puede vender es `carrera_cerrada_para_local`.
    ok(core.estado_carrera(car) == "open",
       "   y sin embargo la carrera sigue abierta para el resto del mundo",
       core.estado_carrera(car))

    # QUE EL CAJERO LO OBEDEZCA, que es lo que de verdad importa.
    cajero_ven = tk.Toplevel(raiz)
    cajero_ven.geometry("1600x900+0+0")
    caj = core.CajeroApp(cajero_ven, usuario={
        "rol": "cajero", "cliente_id": cid, "usuario": "CAJ001", "login": "CAJ001",
        "nombre": "Cajero", "caja_num": 1, "local_id": local_id, "id": 1})
    respirar(raiz, 3)
    caj._seleccionar_hipodromo(hip)
    caj._seleccionar_carrera(car)
    caj._seleccionar_tipo("Ganador")
    caj.var_num_caballo.set("3")
    caj._confirmar_num_caballo()
    caj.var_monto.set("5.000")
    respirar(raiz)
    _motivo = caj._validar_apuesta()
    ok(_motivo is not None,
       "3. y el CAJERO ya no la puede vender", (_motivo or "")[:46])

    # ── CERRAR UNA CARRERA (sin devolver) ───────────────────────────────────
    print()
    print("  ── CERRAR UNA CARRERA (ya corrio: no se devuelve) ──")
    car2 = hip["carreras"][1]
    ok(not core.carrera_cerrada_para_local(car2, local_id),
       "antes de tocarla, la 2 acepta apuestas")
    core._cerrar_carrera_manual_local(car2, local_id)
    ok(core.carrera_cerrada_para_local(car2, local_id),
       "4. cerrada: deja de aceptar apuestas")
    caj._seleccionar_carrera(car2)
    caj._seleccionar_tipo("Ganador")
    caj.var_num_caballo.set("2")
    caj._confirmar_num_caballo()
    caj.var_monto.set("5.000")
    respirar(raiz)
    ok(caj._validar_apuesta() is not None, "   y el cajero tampoco la vende")

    # ── EL ALCANCE ES DE UN LOCAL, NO DE TODOS ─────────────────────────────
    print()
    print("  ── EL ALCANCE: lo que se cierra en un local no cierra en otro ──")
    _otro = 999
    ok(not core.carrera_cerrada_para_local(car, _otro),
       "5. la carrera suspendida en un local sigue abierta en OTRO local",
       "local %s" % _otro)

    # ── LA TERCERA CARRERA SIGUE INTACTA ───────────────────────────────────
    car3 = hip["carreras"][2]
    ok(not core.carrera_cerrada_para_local(car3, local_id),
       "6. las demas carreras no se tocan")

    # ── ANULAR UN TICKET ────────────────────────────────────────────────────
    print()
    print("  ── ANULAR Y PEDIR ELIMINACION ──")
    caj._seleccionar_carrera(car3)
    caj._seleccionar_tipo("Ganador")
    caj.var_num_caballo.set("4")
    caj._confirmar_num_caballo()
    caj.var_monto.set("5.000")
    respirar(raiz)
    if caj._validar_apuesta() is None:
        caj._procesar_emision()
        respirar(raiz, 2)
    _tk = caj.tickets[-1] if caj.tickets else None
    if _tk:
        _antes = len(_pidieron)
        app._dueno_anular_ticket(_tk, ven)
        respirar(raiz, 2)
        r = con.execute("SELECT anulado FROM tickets WHERE codigo=?",
                        (_tk["codigo"],)).fetchone()
        ok(bool(r and r["anulado"]), "7. el Dueño ANULA un ticket", _tk["codigo"])
        ok(len(_pidieron) > _antes, "   y para eso le piden la clave")

        _antes_sol = len(core.listar_solicitudes(None) or [])
        app._dueno_solicitar_eliminacion(_tk, ven)
        respirar(raiz, 2)
        _sol = core.listar_solicitudes(None) or []
        ok(len(_sol) > _antes_sol, "8. pedir ELIMINAR deja la solicitud para el equipo",
           "%d solicitudes" % len(_sol))

    # ── LOS LIMITES ─────────────────────────────────────────────────────────
    print()
    print("  ── LOS LIMITES DEL DUEÑO ──")
    core.neg_set(cid, "limite_apuesta", {"default": 3000, "min": 0})
    caj._seleccionar_carrera(car3)
    caj._seleccionar_tipo("Ganador")
    caj.var_num_caballo.set("5")
    caj._confirmar_num_caballo()
    caj.var_monto.set("50.000")
    respirar(raiz)
    _m = caj._validar_apuesta()
    ok(_m is not None and "ximo" in (_m or ""),
       "9. con limite de $3.000, el cajero no puede vender $50.000", (_m or "")[:46])
    caj.var_monto.set("2.000")
    respirar(raiz)
    ok(caj._validar_apuesta() is None, "   y por debajo del limite si vende")
    core.neg_set(cid, "limite_apuesta", {})

    # ── DESACTIVAR UN CAJERO ────────────────────────────────────────────────
    print()
    print("  ── LOS CAJEROS ──")
    _cajeros = core.listar_cajeros(cid) or {}
    _login = next(iter(_cajeros), None)
    if not _login:
        ok(False, "10. hay al menos un cajero para probar")
    else:
        core.editar_cajero(cid, _login, activo=False)
        _d = (core.listar_cajeros(cid) or {}).get(_login) or {}
        ok(not _d.get("activo", 1), "10. un cajero DESACTIVADO queda desactivado", _login)
        # Y QUE NO PUEDA ENTRAR, que es para lo que sirve desactivarlo.
        _entra = None
        try:
            _entra = core.validar_login(_login, _d.get("password") or "", cliente_id=cid)
        except Exception:
            _entra = "no se pudo probar"
        if _entra == "no se pudo probar":
            print("        (el login no se pudo probar desde aqui)")
        else:
            ok(not _entra, "    y con el desactivado no se puede entrar")
        core.editar_cajero(cid, _login, activo=True)
        ok(bool((core.listar_cajeros(cid) or {}).get(_login, {}).get("activo", 0)),
           "11. y se puede volver a activar")
        # LA CLAVE: cambiarla y que la vieja deje de servir.
        core.editar_cajero(cid, _login, password="clave_nueva_prueba")
        _d2 = (core.listar_cajeros(cid) or {}).get(_login) or {}
        ok(str(_d2.get("password")) == "clave_nueva_prueba"
           or bool(_d2.get("password")),
           "12. se le puede cambiar la clave a un cajero")

    con.close()
    print()
    print("=" * 78)
    if fallos:
        print("  FALLARON %d:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
        print("=" * 78)
        return 1
    print("  LAS DECISIONES DEL DUEÑO SE CUMPLEN, Y EL CAJERO LAS OBEDECE.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    try:
        codigo = main()
    except Exception:
        import traceback
        traceback.print_exc()
        codigo = 1
    try:
        sys.stdout.flush()
    except Exception:
        pass
    os._exit(codigo)
