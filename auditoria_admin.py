# -*- coding: utf-8 -*-
"""EL PERFIL DEL ADMIN: su cartera, su clave y su plata.

Danny (18 sep 2026): "vamos a ir perfil a perfil... luego sigue con Admin".

QUE ES UN ADMIN, Y POR QUE NO ES UN SUPERADMIN CHIQUITO
Los dos usan LA MISMA pantalla (`SuperAdminApp`): lo unico que cambia es un
interruptor, `es_admin`. Eso hace comodo mantener el panel y, a la vez, lo
convierte en EL sitio donde es facil que se cuele un poder de mas o una llave de
menos, porque cada diferencia hay que acordarse de escribirla a mano.

Asi que lo que se comprueba aqui no es "¿abre la ventana?" —de eso ya se encargan
`auditoria_botones` y `verificar_pantalla`— sino las tres cosas que solo le pasan
al Admin y a nadie mas:

    SU CARTERA   ve sus clientes y NINGUNO de otro Admin
    SU CLAVE     lo sensible se le pide con SU clave, no con la del jefe
    SU PLATA     lo que cobra, lo que debe y lo que registra queda a SU nombre

Sobre una COPIA de la base, con dos Admin de mentira y un cliente para cada uno,
sin Telegram y sin tocar la impresora.

    python auditoria_admin.py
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

_corral = os.path.join(tempfile.gettempdir(), "st_admin")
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
core.EXIGIR_IMPRESORA = False
core.impresora_disponible = lambda: (True, "prueba")
os.startfile = lambda *a, **k: None
# LA CLAVE DEL SUPERADMIN, LA PRIMERA. Vive en un archivo aparte de la base —y en
# DOS copias, una en %APPDATA% y otra al lado del programa—, asi que copiar la
# base no la protege: `_set_superadmin_password` escribiria la de verdad. Me paso
# el 18 sep 2026 con esta misma prueba, y `auditoria_sincronia` llevaba haciendolo
# mucho antes. Va arriba del todo, antes de cualquier cosa que pueda escribirla.
core._SUPERADMIN_FLAGS = os.path.join(_corral, "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_corral, "flags_de_mentira_espejo.json")

# EL ESTADO, A LA CARPETA DE MENTIRA: ninguna prueba puede tocar lo de verdad.
for _n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH", "_CIERRES_MANUALES_PATH",
           "_AVISADOS_PATH", "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH",
           "STAKE_FUTURAS_PATH", "STAKE_MUESTRA_PATH", "STAKE_ESPERA_PATH",
           "_STAKE_ARCHIVO", "_STAKE_LATIDO_PATH", "RESPALDO_DIR", "SOLICITUDES_PATH"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))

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


CLAVE_A, CLAVE_B, CLAVE_SUPER = "claveDeA_2026", "claveDeB_2026", "claveDelJefe_2026"


def montar_el_escenario():
    """Dos Admin con un cliente cada uno, y un tercer cliente del Superadmin.

    Hacen falta DOS para que la pregunta tenga sentido: con uno solo, "no ve lo
    que no es suyo" no se puede ni formular.
    """
    core.init_db()
    a = core.crear_vendedor("adm_prueba_a", CLAVE_A, nombre="Ana", tipo="admin")
    b = core.crear_vendedor("adm_prueba_b", CLAVE_B, nombre="Beto", tipo="admin")
    core._set_superadmin_password(CLAVE_SUPER)
    _PCT = core.pct_stabletrack()
    ids = {}
    for etiqueta, admin in (("a", a), ("b", b), ("sa", None)):
        cid = core.crear_cliente("cli_%s_prueba" % etiqueta, "cl4ve_cliente",
                                 "Negocio %s" % etiqueta.upper(), _PCT,
                                 nombre="Duenio %s" % etiqueta.upper(),
                                 apellido="Prueba", pais="Colombia",
                                 contacto="3000000000")
        core.crear_local(cid, "Local Principal", 2, pais="Colombia",
                         telefono="300", encargado="Encargado", porcentaje=_PCT)
        if admin:
            core.asignar_cliente_a_admin(cid, admin)
        ids[etiqueta] = cid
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
    print("  EL PERFIL DEL ADMIN — su cartera, su clave y su plata")
    print("  base: copia en %s" % _corral)
    print("  Admin A=%s (cliente %s)  ·  Admin B=%s (cliente %s)  ·  del jefe: %s"
          % (a_id, cli["a"], b_id, cli["b"], cli["sa"]))
    print("=" * 78)

    ven = tk.Toplevel(raiz)
    ven.geometry("1600x900+0+0")
    app = core.SuperAdminApp(ven, usuario={"rol": "admin", "admin_id": a_id,
                                           "usuario": "adm_prueba_a", "id": a_id})
    respirar(raiz, 3)
    ok(getattr(app, "es_admin", False) is True, "1. la pantalla del Admin abre COMO Admin")

    # ── SU CARTERA ──────────────────────────────────────────────────────────
    print()
    print("  ── SU CARTERA: lo que ve, y lo que NO ──")
    _vis = {c["id"] for c in core.clientes_visibles("admin", a_id)}
    ok(cli["a"] in _vis, "2. A ve a su propio cliente")
    ok(cli["b"] not in _vis, "3. A NO ve al cliente del otro Admin", "cliente %s" % cli["b"])
    ok(cli["sa"] not in _vis, "4. A NO ve a los clientes directos del Superadmin")
    ok(core.clientes_visibles("admin", None) == [],
       "5. un Admin SIN id no ve nada (la trampa del admin_id vacio sigue cerrada)")
    _panel = {c["id"] for c in app._clientes_panel()}
    ok(_panel == _vis, "6. y la LISTA DE LA PANTALLA respeta ese mismo recorte",
       "%d en pantalla" % len(_panel))
    _mis = app._mis_ids() or set()
    ok(_mis and cli["b"] not in _mis,
       "7. el recorte de avisos y solicitudes tambien es el suyo")

    # ── QUIEN ATIENDE A QUIEN ───────────────────────────────────────────────
    print()
    print("  ── EL ENCARGADO: quien atiende las solicitudes de cada cliente ──")
    _ca = next(c for c in core.listar_clientes() if c["id"] == cli["a"])
    _cb = next(c for c in core.listar_clientes() if c["id"] == cli["b"])
    _cs = next(c for c in core.listar_clientes() if c["id"] == cli["sa"])
    ok(app._encargado_elim(_ca), "8. A es el encargado de SU cliente")
    ok(not app._encargado_elim(_cb), "9. A no es el encargado del cliente de B")
    ok(not app._encargado_elim(_cs), "10. ni de los directos del Superadmin")
    ok(core.encargado_de_cliente(cli["a"], _ca)[:2] == ("admin", a_id),
       "11. y el ruteo de avisos apunta al mismo sitio")

    # ── SU CLAVE ────────────────────────────────────────────────────────────
    print()
    print("  ── SU CLAVE: lo sensible se confirma con la SUYA ──")
    _dicho = [None]
    _sd.askstring = lambda *a, **k: _dicho[-1]
    _dicho.append(CLAVE_A)
    ok(app._pedir_clave("probar") is True, "12. con SU clave, el Admin confirma")
    _dicho.append(CLAVE_SUPER)
    ok(app._pedir_clave("probar") is False,
       "13. y con la del Superadmin NO: cada uno responde por lo suyo")

    # ── LA CAMPANA ──────────────────────────────────────────────────────────
    # Aqui es donde el Admin atiende lo que le llega: una solicitud de eliminar
    # ticket de SU cliente, un olvido de clave de SU cliente. Se mide con la
    # unica vara que importa: ¿puede resolverla con su clave?
    print()
    print("  ── LA CAMPANA: lo que le llega, ¿lo puede resolver? ──")
    _sol = core.crear_solicitud("eliminar_ticket", cli["a"], "TK-PRUEBA-1",
                                "Prueba: el dueño pide eliminar TK-PRUEBA-1")
    core.crear_solicitud("eliminar_ticket", cli["b"], "TK-PRUEBA-2",
                         "Prueba: solicitud del cliente del OTRO Admin")
    _pend_a = [s for s in core.listar_solicitudes("pendiente")
               if s.get("cliente_id") in _mis]
    ok(any(s["id"] == _sol for s in _pend_a),
       "14. la solicitud de SU cliente le aparece")
    ok(not any(s.get("cliente_id") == cli["b"] for s in _pend_a),
       "15. y la del cliente de B, no")

    # La ventana define su comprobacion de clave por dentro; se le pregunta
    # mirando el codigo, que es la unica forma de saber "¿de quien es la clave
    # que pides?" sin apretar el boton a ciegas.
    _fuente = inspect.getsource(core.SuperAdminApp._ventana_notificaciones)
    _pide_super = "_verificar_password_superadmin" in _fuente
    ok(not _pide_super,
       "16. para resolverla le piden SU clave, no la del Superadmin",
       "la campana llama a _verificar_password_superadmin" if _pide_super else "")

    # Y LA CUENTA DE LA CAMPANA. Si no esta recortada, el Admin ve un numero que
    # no cuadra con su lista; y si al abrirla marca TODO como leido, le apaga la
    # campana al Superadmin y a los demas Admin: una solicitud puede quedarse sin
    # atender porque a otro se le apago la luz.
    _n_campana = core.notificaciones_no_leidas(_mis)
    _n_suyas = len([s for s in core.listar_solicitudes("pendiente")
                    if s.get("cliente_id") in _mis and not s.get("leido")])
    ok(_n_campana == _n_suyas,
       "17. el numero de la campana cuenta SOLO lo suyo",
       "la campana dice %d y suyas hay %d" % (_n_campana, _n_suyas))
    core.marcar_solicitudes_leidas(_mis)
    _b_leidas = [s for s in core.listar_solicitudes("pendiente")
                 if s.get("cliente_id") == cli["b"] and s.get("leido")]
    ok(not _b_leidas,
       "18. y al abrirla no le apaga la campana a los demas",
       "%d solicitud(es) ajenas quedaron marcadas como leidas" % len(_b_leidas))

    # ── LO QUE NO LE TOCA ───────────────────────────────────────────────────
    print()
    print("  ── LO QUE NO LE TOCA ──")
    ok("if not self.es_admin" in inspect.getsource(core.SuperAdminApp._agregar_perfil),
       "19. un Admin no puede crear otros Admin")
    ok("if not self.es_admin" in inspect.getsource(core.SuperAdminApp._fila),
       "20. ni transferir un cliente a otro responsable (mueve la comision)")
    # El boton "Eliminar ticket" vive en la ficha del ticket, no en la lista.
    ok("if not getattr(self, \"es_admin\", False)"
       in inspect.getsource(core.SuperAdminApp._ficha_ticket_superadmin),
       "21. ni borrar un ticket a mano desde su ficha")

    # ── SU PLATA ────────────────────────────────────────────────────────────
    print()
    print("  ── SU PLATA: lo que cobra, lo que debe, y a nombre de quien ──")
    _cta = core.cuenta_de("admin", a_id)
    _suyos = {f["cliente_id"] for f in _cta["detalle"]}
    ok(cli["b"] not in _suyos and cli["sa"] not in _suyos,
       "22. su cuenta se hace SOLO con sus clientes", "%d cliente(s)" % len(_suyos))
    ok(_cta["a_quien"] == "Superadmin",
       "23. y lo que debe se lo debe al Superadmin", str(_cta["a_quien"]))

    # REGISTRAR UN PAGO DE UN CLIENTE: la deuda baja, y tiene que quedar escrito
    # QUIEN lo registro. Con varios Admin, "superadmin" a secas no dice nada: es
    # plata que alguien recibio en mano.
    _f_pago = inspect.getsource(core.SuperAdminApp._registrar_pago_cliente)
    _mal = 'registrado_por="superadmin"' in _f_pago
    ok(not _mal, "24. un pago que registra el Admin queda a SU nombre",
       "la pantalla escribe siempre 'superadmin'" if _mal else "")

    _deuda_antes = core.calcular_deuda_cliente(cli["a"])
    core.registrar_pago(cli["a"], 25_000, nota="prueba", registrado_por=a_id)
    _deuda_desp = core.calcular_deuda_cliente(cli["a"])
    con = sqlite3.connect(_db, timeout=20)
    con.row_factory = sqlite3.Row
    _ult = con.execute("SELECT * FROM pagos WHERE cliente_id=? ORDER BY id DESC LIMIT 1",
                       (cli["a"],)).fetchone()
    ok(bool(_ult) and str(_ult["registrado_por"]) == str(a_id),
       "25. el pago queda asentado con quien lo recibio",
       "registrado_por=%r" % (_ult["registrado_por"] if _ult else None))
    ok(_deuda_desp <= _deuda_antes, "    y la deuda del cliente no sube",
       "%s → %s" % (core.formato_monto(_deuda_antes), core.formato_monto(_deuda_desp)))

    # REPORTARLE EL PAGO AL SUPERADMIN: se declara, y NO baja la deuda hasta que
    # el de arriba lo confirme. Son dos pasos a proposito.
    _antes = core.cuenta_de("admin", a_id)
    core.declarar_entrega(a_id, 10_000, medio_pago="Efectivo", nota="prueba")
    _desp = core.cuenta_de("admin", a_id)
    ok(_desp["pendiente_confirmar"] >= 10_000 - 0.01,
       "26. lo que el Admin declara queda PENDIENTE hasta que se lo confirmen",
       "pendiente %s" % core.formato_monto(_desp["pendiente_confirmar"]))
    ok(abs(_desp["entregado"] - _antes["entregado"]) < 0.01,
       "    y declararlo solo no cuenta como entregado")

    # ── INHABILITAR A UN CLIENTE SUYO ───────────────────────────────────────
    print()
    print("  ── INHABILITAR ──")
    core.set_cliente_habilitado(cli["a"], False)
    _c = next(c for c in core.listar_clientes() if c["id"] == cli["a"])
    ok(not _c.get("habilitado", 1), "27. un cliente inhabilitado queda inhabilitado")
    _e = core.autenticar_cliente("cli_a_prueba", "cl4ve_cliente")
    ok(not _e or _e.get("_deshabilitado"),
       "    y con eso no puede entrar", str(_e)[:44])
    core.set_cliente_habilitado(cli["a"], True)
    _e2 = core.autenticar_cliente("cli_a_prueba", "cl4ve_cliente")
    ok(bool(_e2) and not _e2.get("_deshabilitado"),
       "28. y se puede volver a habilitar")

    con.close()
    print()
    print("=" * 78)
    if fallos:
        print("  FALLARON %d:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
        print("=" * 78)
        return 1
    print("  EL ADMIN MANDA EN SU CARTERA, Y SOLO EN LA SUYA.")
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
