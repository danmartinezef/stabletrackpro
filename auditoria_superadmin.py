# -*- coding: utf-8 -*-
"""EL PERFIL DEL SUPERADMIN: lo que solo puede hacer el de arriba.

Danny (18 sep 2026): "Continua con superadmin".

QUE TIENE DE PROPIO
Comparte pantalla con el Admin, asi que todo lo del recorte ya quedo medido en
`auditoria_admin.py` —desde el otro lado: que el Admin NO vea ni pueda—. Aqui se
mide lo contrario, que es lo que nadie mas puede hacer:

    VE TODO          ningun cliente le queda fuera, de la cartera de quien sea
    CIERRA PARA TODOS su cierre de carrera no es de un local: es del mundo
    MANDA EN LOS ADMIN los crea, los desactiva, los borra y les mueve clientes
    PACTA EL REPARTO  y no puede cambiarlo con una deuda a medias
    CONFIRMA EL DINERO lo que un Admin le entrega no baja hasta que el lo diga

Cada una por su EFECTO, no por que el boton no reviente. La diferencia importa:
"cerrar una carrera" abria bien la ventana desde siempre, y lo que hacia falta
saber es si la carrera quedaba cerrada TAMBIEN para el local de otro cliente.

Sobre una COPIA de la base, con dos Admin de mentira, sin Telegram, sin tocar la
impresora y —importante— con el archivo de la clave del superadmin desviado.

    python auditoria_superadmin.py
"""
import inspect
import os
import shutil
import sqlite3
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import tkinter as tk

import StableTrackPro as core

_corral = os.path.join(tempfile.gettempdir(), "st_superadmin")
shutil.rmtree(_corral, ignore_errors=True)
os.makedirs(_corral, exist_ok=True)
_real = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if not os.path.exists(_real):
    _real = core.DB_PATH
_db = os.path.join(_corral, "stabletrack.db")
shutil.copy(_real, _db)
core.DB_PATH = _db
core._DIR = _corral

# LA CLAVE DEL SUPERADMIN, LO PRIMERO DE TODO. No esta en la base: vive en un
# archivo de banderas aparte y en DOS copias, asi que copiar la base no la
# protege. Esta prueba la cambia —es parte de lo que hay que comprobar—, de modo
# que sin esto le estaria cambiando la clave al equipo de verdad. Ya paso.
core._SUPERADMIN_FLAGS = os.path.join(_corral, "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_corral, "flags_de_mentira_espejo.json")

core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
core.CajeroApp._enviar_a_impresora = lambda self, texto: None
core.EXIGIR_IMPRESORA = False
core.impresora_disponible = lambda: (True, "prueba")
os.startfile = lambda *a, **k: None
# EL ESTADO, A LA CARPETA DE MENTIRA. Esto es lo que evita que la prueba del
# cierre GLOBAL cierre una carrera de verdad — y global es global.
for _n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH", "_CIERRES_MANUALES_PATH",
           "_AVISADOS_PATH", "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH",
           "STAKE_FUTURAS_PATH", "STAKE_MUESTRA_PATH", "STAKE_ESPERA_PATH",
           "_STAKE_ARCHIVO", "_STAKE_LATIDO_PATH", "RESPALDO_DIR", "SOLICITUDES_PATH"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))
core._cierres_manuales_cache["mtime"] = None
core._cierres_locales_cache["mtime"] = None
core._susp_locales_cache["mtime"] = None

fallos = []


def ok(cond, que, detalle=""):
    print(("  OK    " if cond else "  FALLA ") + que + (("  — " + detalle) if detalle else ""))
    if not cond:
        fallos.append(que)
    return bool(cond)


def respirar(raiz, n=2):
    for _ in range(n):
        try:
            raiz.update(); raiz.update_idletasks()
        except Exception:
            return


CLAVE_SUPER, CLAVE_A, CLAVE_B = "claveDelJefe_0001", "claveDeA_0001", "claveDeB_0001"


def carrera_falsa(numero, minutos=40):
    cierre = core.datetime.now() + core.timedelta(minutes=minutos)
    return {"id": 96000 + numero, "db_carrera_id": 96000 + numero, "numero": numero,
            "nombre": "Prueba", "hora": cierre.strftime("%I:%M %p").lstrip("0"),
            "cierre": cierre, "distancia": "6f", "track_codigo": "ZZS",
            "tipos_disponibles": list(core.TIPOS_APUESTA),
            "caballos": [{"num": i, "nombre": "Caballo %d" % i, "odds": 2.0 + i,
                          "odds_str": "%d/1" % i, "retirado": False}
                         for i in range(1, 9)]}


def montar_el_escenario():
    core.init_db()
    core._set_superadmin_password(CLAVE_SUPER)
    a = core.crear_vendedor("sa_adm_a", CLAVE_A, nombre="Ana", tipo="admin")
    b = core.crear_vendedor("sa_adm_b", CLAVE_B, nombre="Beto", tipo="admin")
    _pct = core.pct_stabletrack()
    ids = {}
    for etq, admin in (("a", a), ("b", b), ("sa", None)):
        cid = core.crear_cliente("sa_cli_%s" % etq, "cl4ve_cliente",
                                 "Negocio %s" % etq.upper(), _pct,
                                 nombre="Duenio %s" % etq.upper(), apellido="Prueba",
                                 pais="Colombia", contacto="3000000000")
        core.crear_local(cid, "Local Principal", 2, pais="Colombia", telefono="300",
                         encargado="Encargado", porcentaje=_pct)
        if admin:
            core.asignar_cliente_a_admin(cid, admin)
        ids[etq] = cid
    return a, b, ids


def main():
    raiz = tk.Tk()
    raiz.withdraw()
    tk.Misc.grab_set = lambda self: None
    tk.Misc.wait_window = lambda self, w=None: None
    from tkinter import messagebox as _mb, simpledialog as _sd
    for _n in ("showinfo", "showwarning", "showerror"):
        setattr(_mb, _n, lambda *a, **k: "ok")
    for _n in ("askyesno", "askokcancel"):
        setattr(_mb, _n, lambda *a, **k: True)

    a_id, b_id, cli = montar_el_escenario()

    print("=" * 78)
    print("  EL PERFIL DEL SUPERADMIN — lo que solo puede hacer el de arriba")
    print("  base: copia en %s" % _corral)
    print("  Admin A=%s (cliente %s)  ·  Admin B=%s (cliente %s)  ·  suyo: %s"
          % (a_id, cli["a"], b_id, cli["b"], cli["sa"]))
    print("=" * 78)

    hip = {"id": "ZZS", "codigo": "ZZS", "nombre": "Pista del Superadmin",
           "carreras": [carrera_falsa(n) for n in range(1, 5)]}
    core.HIPODROMOS = [hip]
    core._cargar_cartelera = lambda *a, **k: ([hip], "green")

    ven = tk.Toplevel(raiz)
    ven.geometry("1600x900+0+0")
    app = core.SuperAdminApp(ven, usuario={"rol": "superadmin", "usuario": "SUPERADMIN"})
    respirar(raiz, 3)
    ok(getattr(app, "es_admin", True) is False, "1. la pantalla abre COMO Superadmin")

    # ── LO VE TODO ──────────────────────────────────────────────────────────
    print()
    print("  ── LO VE TODO: ninguna cartera le queda fuera ──")
    _todos = {c["id"] for c in core.listar_clientes()}
    _vis = {c["id"] for c in core.clientes_visibles("superadmin", None)}
    ok(_vis == _todos, "2. ve TODOS los clientes, de la cartera de quien sea",
       "%d de %d" % (len(_vis), len(_todos)))
    _panel = {c["id"] for c in app._clientes_panel()}
    ok(_panel == _todos, "3. y la lista de la pantalla no recorta nada")
    ok(app._mis_ids() is None,
       "4. sus avisos y solicitudes tampoco se recortan")

    # Y EL ENCARGADO: el Superadmin atiende a los que NO tienen Admin. Los que
    # tienen uno son de ese Admin — si no, dos personas resuelven lo mismo.
    _ca = next(c for c in core.listar_clientes() if c["id"] == cli["a"])
    _cs = next(c for c in core.listar_clientes() if c["id"] == cli["sa"])
    ok(app._encargado_elim(_cs), "5. atiende las solicitudes de SUS clientes directos")
    ok(not app._encargado_elim(_ca),
       "6. y no las del cliente de un Admin: esas son de ese Admin")

    # ── EL CIERRE GLOBAL ────────────────────────────────────────────────────
    #
    # LA diferencia con el Dueño. El Dueño cierra para SU local porque puede ser
    # una decision comercial suya; aca se cierra porque la carrera REALMENTE no
    # corrio, y eso vale para todo el mundo.
    print()
    print("  ── EL CIERRE GLOBAL: si no corrio, no corrio para nadie ──")
    car = hip["carreras"][0]
    ok(not core.carrera_cerrada_para_local(car, 1),
       "antes de tocar nada, la carrera acepta apuestas")
    core._cerrar_carrera_manual_local(car, None)          # None = para todos
    ok(core.carrera_cerrada_para_local(car, 1),
       "7. cerrada: el local 1 deja de venderla")
    ok(core.carrera_cerrada_para_local(car, 777),
       "8. Y TAMBIEN un local de otro cliente, que es lo que la hace global")
    ok(core.estado_carrera(car) == "finished",
       "9. la carrera queda cerrada de verdad, no solo marcada",
       core.estado_carrera(car))

    # QUE EL CAJERO LO OBEDEZCA, que es lo unico que importa al final.
    cajero_ven = tk.Toplevel(raiz)
    cajero_ven.geometry("1600x900+0+0")
    caj = core.CajeroApp(cajero_ven, usuario={
        "rol": "cajero", "cliente_id": cli["sa"], "usuario": "CAJ001", "login": "CAJ001",
        "nombre": "Cajero", "caja_num": 1, "local_id": 777, "id": 1})
    respirar(raiz, 3)
    caj._seleccionar_hipodromo(hip)
    caj._seleccionar_carrera(car)
    caj._seleccionar_tipo("Ganador")
    caj.var_num_caballo.set("3")
    caj._confirmar_num_caballo()
    caj.var_monto.set("5.000")
    respirar(raiz)
    _motivo = caj._validar_apuesta()
    ok(_motivo is not None, "10. y el cajero de OTRO local ya no la vende",
       (_motivo or "")[:44])

    car3 = hip["carreras"][2]
    ok(not core.carrera_cerrada_para_local(car3, 1),
       "11. las demas carreras siguen intactas")

    # ── LOS ADMIN ───────────────────────────────────────────────────────────
    print()
    print("  ── LOS ADMIN: crearlos, pararlos y borrarlos ──")
    _nuevo = core.crear_vendedor("sa_adm_c", "cl4veC_0001", nombre="Ceci", tipo="admin")
    ok(_nuevo and any(v["id"] == _nuevo for v in core.listar_admins()),
       "12. crea un Admin y aparece en la lista")
    _e = core.autenticar_admin("sa_adm_c", "cl4veC_0001")
    ok(bool(_e) and _e.get("rol") == "admin" and _e.get("admin_id") == _nuevo,
       "13. y ese Admin entra con su clave", str((_e or {}).get("rol")))
    ok(core.autenticar_vendedor("sa_adm_c", "cl4veC_0001") is None,
       "14. pero NO por la puerta del vendedor")
    _v = next(v for v in core.listar_vendedores() if v["id"] == _nuevo)
    ok(not _v.get("admin_id"),
       "15. un Admin nunca cuelga de otro Admin: cuelga del Superadmin")

    core.set_vendedor_habilitado(_nuevo, False)
    _e2 = core.autenticar_admin("sa_adm_c", "cl4veC_0001")
    ok(bool(_e2) and _e2.get("_deshabilitado"),
       "16. desactivado, ese Admin ya no entra", str(_e2)[:40])
    core.set_vendedor_habilitado(_nuevo, True)
    ok(bool(core.autenticar_admin("sa_adm_c", "cl4veC_0001") or {}).__bool__()
       and not (core.autenticar_admin("sa_adm_c", "cl4veC_0001") or {}).get("_deshabilitado"),
       "17. y se puede volver a activar")

    # BORRAR UN ADMIN: lo que importa no es que desaparezca, sino QUE PASA CON
    # SUS CLIENTES. Si quedan colgando de un Admin que ya no existe, nadie es su
    # encargado: sus solicitudes no le llegan a nadie y su deuda no la cobra
    # nadie. La pantalla, ademas, promete que "pasaran a ser directos tuyos".
    core.asignar_cliente_a_admin(cli["a"], _nuevo)
    core.eliminar_vendedor(_nuevo)
    _c = next(c for c in core.listar_clientes() if c["id"] == cli["a"])
    _colgado = bool(_c.get("admin_id"))
    ok(not _colgado, "18. al borrar un Admin, sus clientes NO quedan colgando de un fantasma",
       ("el cliente %s sigue apuntando al Admin %r, que ya no existe"
        % (cli["a"], _c.get("admin_id"))) if _colgado else "")
    _tipo, _eid, _nom = core.encargado_de_cliente(cli["a"], _c)
    ok(_tipo == "superadmin",
       "19. y pasan a ser directos del Superadmin, que es quien los atiende",
       ("" if _tipo == "superadmin"
        else "hoy los atiende: %s (%s)" % (_tipo, _nom or "sin nombre")))
    # Y lo que promete la pantalla antes de borrarlo tiene que ser verdad: si
    # cuenta 0 clientes cuando tiene una cartera, borra sin avisar de nada.
    _f_elim = inspect.getsource(core.SuperAdminApp._gestionar_vendedores)
    _mal = "clientes_de_vendedor(vid)" in _f_elim
    ok(not _mal, "20. y al avisar cuenta bien: un Admin no tiene clientes por «vendedor_id»",
       "cuenta con clientes_de_vendedor, que mira vendedor_id" if _mal else "")
    core.asignar_cliente_a_admin(cli["a"], a_id)          # se deja como estaba

    # ── TRANSFERIR UN CLIENTE ───────────────────────────────────────────────
    print()
    print("  ── TRANSFERIR: mover un cliente es mover de quien cobra ──")
    _ok, _mot = core.transferir_cliente(cli["a"], b_id, rol="superadmin")
    _c = next(c for c in core.listar_clientes() if c["id"] == cli["a"])
    ok(_ok and _c.get("admin_id") == b_id,
       "21. el Superadmin mueve un cliente de un Admin a otro", _mot or "")
    _cta_a = {f["cliente_id"] for f in core.cuenta_de("admin", a_id)["detalle"]}
    _cta_b = {f["cliente_id"] for f in core.cuenta_de("admin", b_id)["detalle"]}
    ok(cli["a"] not in _cta_a and cli["a"] in _cta_b,
       "22. y la plata se muda con el: sale de la cuenta de A y entra en la de B")
    try:
        core.transferir_cliente(cli["a"], a_id, rol="admin")
        _cerrado = False
    except core.PermisoDenegado:
        _cerrado = True
    ok(_cerrado,
       "23. un Admin no puede: el candado esta en el nucleo, no en esconder el boton")
    core.transferir_cliente(cli["a"], None, rol="superadmin")
    _c = next(c for c in core.listar_clientes() if c["id"] == cli["a"])
    ok(not _c.get("admin_id"),
       "24. y puede dejarlo directo suyo, sin Admin")
    core.transferir_cliente(cli["a"], a_id, rol="superadmin")   # se deja como estaba

    # ── EL REPARTO DE UN ADMIN ──────────────────────────────────────────────
    print()
    print("  ── EL REPARTO: no se pacta un porcentaje con una deuda a medias ──")
    core.declarar_entrega(a_id, 50_000, medio_pago="Efectivo", nota="prueba")
    try:
        core.fijar_reparto_admin(a_id, tope=70.0)
        _freno = False
    except core.DeudaPendiente:
        _freno = True
    ok(_freno,
       "25. con una entrega sin confirmar, NO deja cambiarle el reparto")
    # Se salda: lo declarado, confirmado.
    for _e in core.listar_entregas(a_id):
        if _e["estado"] == "declarada":
            core.confirmar_entrega(_e["id"], True)
    try:
        core.fijar_reparto_admin(a_id, tope=70.0)
        _paso, _mot = True, ""
    except Exception as _ex:
        _paso, _mot = False, "%s: %s" % (type(_ex).__name__, str(_ex)[:40])
    ok(_paso, "26. y con la deuda en cero, si", _mot)
    ok(bool(core._corte_reparto(a_id)),
       "27. dejando el corte, para que lo viejo siga valorado al precio viejo")

    # ── LAS ENTREGAS ────────────────────────────────────────────────────────
    print()
    print("  ── EL DINERO DE ARRIBA: lo que el Admin entrega ──")
    ok(app._confirmo_entrega_de(a_id),
       "28. al Superadmin le toca confirmar las entregas de sus Admin")
    _antes = core.cuenta_de("admin", a_id)
    _eid = core.declarar_entrega(a_id, 7_000, medio_pago="Efectivo", nota="prueba")
    _medio = core.cuenta_de("admin", a_id)
    ok(_medio["pendiente_confirmar"] >= _antes["pendiente_confirmar"] + 7_000 - 0.01,
       "29. declarada, queda pendiente")
    core.confirmar_entrega(_eid, True)
    _desp = core.cuenta_de("admin", a_id)
    ok(_desp["entregado"] >= _antes["entregado"] + 7_000 - 0.01,
       "30. y solo cuando el Superadmin la confirma cuenta como entregada",
       "entregado %s → %s" % (core.formato_monto(_antes["entregado"]),
                              core.formato_monto(_desp["entregado"])))

    # ── SU CLAVE Y SU USUARIO ───────────────────────────────────────────────
    print()
    print("  ── SU ACCESO ──")
    _dicho = [None]
    _sd.askstring = lambda *a, **k: _dicho[-1]
    _dicho.append(CLAVE_SUPER)
    ok(app._pedir_clave("probar") is True, "31. con su clave confirma")
    _dicho.append(CLAVE_A)
    ok(app._pedir_clave("probar") is False, "32. y con la de un Admin no")
    core._set_superadmin_password("clave_cambiada_0002")
    ok(core._verificar_password_superadmin("clave_cambiada_0002")
       and not core._verificar_password_superadmin(CLAVE_SUPER),
       "33. al cambiarla, la nueva sirve y la vieja deja de servir")
    core._set_superadmin_usuario("JEFE_NUEVO")
    ok(core.usuario_superadmin() == "SUPERADMIN",
       "34. su usuario NO cambia: siempre es SUPERADMIN", core.usuario_superadmin())

    # ── ELIMINAR UN CLIENTE, PARA SIEMPRE ───────────────────────────────────
    print()
    print("  ── ELIMINAR UN CLIENTE: no queda nada suyo ──")
    con = sqlite3.connect(_db, timeout=20)
    _victima = cli["sa"]
    _loc = core.listar_locales(_victima)
    con.execute("INSERT INTO tickets (cliente_id,local_id,codigo,fecha,monto,anulado,cobrado)"
                " VALUES (?,?,?,?,?,0,0)",
                (_victima, _loc[0]["id"] if _loc else 1, "SA-BORRAR-1",
                 core.ahora_colombia().strftime("%Y-%m-%d %H:%M:%S"), 10_000))
    con.commit()
    ok(core.eliminar_cliente_db(_victima), "35. lo elimina")
    ok(not any(c["id"] == _victima for c in core.listar_clientes()),
       "36. y no queda en la lista")
    _quedan = con.execute("SELECT COUNT(*) FROM tickets WHERE cliente_id=?",
                          (_victima,)).fetchone()[0]
    ok(_quedan == 0, "37. ni le quedan tickets colgando", "%d tickets" % _quedan)
    _locs = con.execute("SELECT COUNT(*) FROM locales WHERE cliente_id=?",
                        (_victima,)).fetchone()[0]
    ok(_locs == 0, "38. ni locales", "%d locales" % _locs)

    con.close()
    print()
    print("=" * 78)
    if fallos:
        print("  FALLARON %d:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
        print("=" * 78)
        return 1
    print("  EL DE ARRIBA MANDA EN TODO, Y LO QUE DECIDE SE CUMPLE.")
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
