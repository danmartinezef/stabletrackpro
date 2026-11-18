#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Lo que se crea en el ESCRITORIO, ¿existe en el servidor?

POR QUE EXISTE. Danny, 26 oct 2026: "Los tickets deben guardarse en el servidor
para poder verlos en todos lados no? Ese es todo el punto de tenerlo ahi".

Hasta ese dia crear clientes, locales, cajeros y Admins solo se podia en la
computadora, y la computadora lo guardaba en SU base. Un cliente creado por el
Superadmin en su PC no existia en el servidor: su codigo de activacion decia
"invalido" en cualquier otro computador.

COMO SE PRUEBA. El servidor en un proceso, con su carpeta y su base; el
escritorio en otro, con las suyas, conectado al primero como lo estaria el PC
de Danny. Se hace cada cosa con las MISMAS funciones que llaman las pantallas,
y despues se mira en la base DEL SERVIDOR, no en la del escritorio.

Se corre a mano:  python auditoria_escritorio_contra_servidor.py
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from auditoria_servidor_y_caja import _copiar, _entorno, _puerto_libre   # noqa: E402

_fallos = []


def check(q, cond, det=""):
    print(u"   [%s] %s%s" % ("ok " if cond else "MAL", q, ("  -- %s" % (det,)) if det else ""))
    if not cond:
        _fallos.append(q)
    return cond


LLAVE = "llave-de-la-prueba"
CLAVE_SA = "Clave-SA-de-prueba-1"

_PREPARAR_SERVIDOR = r'''
import json, os, sys, sqlite3
sys.path.insert(0, os.getcwd())
import StableTrackPro as core
core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
core.init_db()
c = sqlite3.connect(core.DB_PATH)
for t in ("tickets", "locales", "cajeros", "codigos_activacion", "clientes", "vendedores"):
    c.execute("DELETE FROM " + t)
c.commit(); c.close()
otro = core.crear_cliente("otro_negocio", "clave-otro", "Otro", nombre="O", contacto="+57")
core.crear_local(otro, "Local de otro", encargado="x", telefono="+57", porcentaje=0.5)
f = core._leer_flags(); f["password"] = core._hash_password("%(SA)s"); core._guardar_flags(f)
# Una jornada de HOY, con carreras por correr, para cerrar desde el escritorio.
import datetime as _dt
c = sqlite3.connect(core.DB_PATH)
# pagos_carrera la crea el lector de carreras, no init_db: en el servidor de
# verdad existe siempre. Sin ella la lista de cerrables sale vacia.
c.execute("CREATE TABLE IF NOT EXISTS pagos_carrera (id INTEGER PRIMARY KEY AUTOINCREMENT, "
          "id_carrera INTEGER NOT NULL UNIQUE)")
c.execute("INSERT OR IGNORE INTO hipodromos (codigo, nombre, pais) VALUES ('ZZP','Pista de Prueba','USA')")
hid = c.execute("SELECT id FROM hipodromos WHERE codigo='ZZP'").fetchone()[0]
hoy = _dt.datetime.now().strftime("%%Y-%%m-%%d")
# Ids altos a proposito: que no coincidan con nada del escritorio por casualidad.
for n in (1, 2, 3):
    hu = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=n)).isoformat()
    c.execute("INSERT INTO carreras (id, id_hipodromo, fecha, numero, hora, hora_utc, estado) "
              "VALUES (?,?,?,?,?,?,?)", (5000 + n, hid, hoy, n, "", hu, "abierta"))
c.commit(); c.close()
cfg = core._cargar_config(); cfg["servidor_central_token"] = "%(LLAVE)s"
json.dump(cfg, open(core.CONFIG_PATH, "w"))
print(json.dumps({"otro": otro}))
''' % {"SA": CLAVE_SA, "LLAVE": LLAVE}

_ARRANCAR_SERVIDOR = r'''
import os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "mobile"))
sys.path.insert(0, os.getcwd())
import uvicorn, server
server.core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
server.core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
server._refrescar_cartelera_siempre = lambda: None
# A Telegram no se manda nada de verdad: se anota, y la prueba lee de ahi el
# codigo como lo leeria el dueño en su telefono.
def _tg_de_mentira(chat, texto, *a, **k):
    open(os.path.join(os.getcwd(), "telegram_enviado.txt"), "a", encoding="utf-8").write(
        "%s|%s\n" % (chat, texto.replace("\n", " ")))
    return True
server.core._tg_enviar = _tg_de_mentira
uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
'''


def main():
    corral = tempfile.mkdtemp(prefix="st_escritorio_")
    srv, pc = os.path.join(corral, "servidor"), os.path.join(corral, "escritorio")
    _copiar(srv)
    _copiar(pc)
    proc = None
    try:
        print(u"\nEL ESCRITORIO CREA EN EL SERVIDOR — ¿existe alla lo que se hace aca?")
        print(u"=" * 72)
        out = subprocess.run([sys.executable, "-c", _PREPARAR_SERVIDOR], cwd=srv,
                             env=_entorno(srv), capture_output=True, text=True,
                             encoding="utf-8", timeout=180)
        OTRO = json.loads(out.stdout.strip().splitlines()[-1])["otro"]
        puerto = _puerto_libre()
        url = "http://127.0.0.1:%d" % puerto
        # Tandas de 2 tickets: asi el espejo tiene que empalmar varias seguidas.
        env_srv = dict(_entorno(srv), STABLETRACK_TANDA_ESPEJO="2")
        proc = subprocess.Popen([sys.executable, "-c", _ARRANCAR_SERVIDOR, str(puerto)],
                                cwd=srv, env=env_srv, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        for _ in range(120):
            try:
                urllib.request.urlopen(url + "/api/version", timeout=2); break
            except Exception:
                time.sleep(0.5)

        _llaves = {}

        def llave_de(c):
            """La llave propia de la caja de ese negocio, como la entrega la
            activacion: con la compartida ya no se habla por un negocio."""
            c = int(c)
            if c not in _llaves:
                codigo = ("import os, sys; sys.path.insert(0, os.getcwd()); "
                          "import StableTrackPro as core; "
                          "print(core.emitir_llave_caja(%d, 'prueba'))" % c)
                o = subprocess.run([sys.executable, "-c", codigo], cwd=srv, env=_entorno(srv),
                                   capture_output=True, text=True, encoding="utf-8")
                _llaves[c] = o.stdout.strip().splitlines()[-1]
            return _llaves[c]

        def servidor(sql, args=()):
            c = sqlite3.connect(os.path.join(srv, "stabletrack.db"))
            c.row_factory = sqlite3.Row
            r = [dict(x) for x in c.execute(sql, args)]
            c.close()
            return r

        def login_servidor(usuario, clave):
            r = urllib.request.Request(url + "/api/auth/login",
                                       data=json.dumps({"usuario": usuario,
                                                        "password": clave}).encode(),
                                       method="POST")
            r.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(r, timeout=20) as resp:
                    return json.loads(resp.read().decode()).get("rol")
            except urllib.error.HTTPError:
                return None

        # ── El escritorio: otro proceso, otra carpeta ─────────────────────────
        env = _entorno(pc)
        os.environ["APPDATA"], os.environ["HOME"] = env["APPDATA"], env["HOME"]
        sys.path.insert(0, pc)
        os.chdir(pc)
        for k in [k for k in sys.modules if k == "StableTrackPro"]:
            del sys.modules[k]
        import StableTrackPro as core
        assert os.path.dirname(core.__file__) == pc, core.__file__
        core._SUPERADMIN_FLAGS = os.path.join(pc, "flags_de_mentira.json")
        core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(pc, "flags_de_mentira_espejo.json")
        core.init_db()
        cfg = core._cargar_config()
        cfg.update({"servidor_central": url, "servidor_central_token": LLAVE})
        json.dump(cfg, open(core.CONFIG_PATH, "w"))

        def entrar(usuario, clave, rol):
            core._SESION_CENTRAL.token = ""; core._SESION_CENTRAL.motivo = ""
            est, dat = core.entrar_en_central(usuario, clave)
            if est == "ok":
                core.preparar_entrada_desde_central(usuario, clave, dat)
            core.fijar_sesion_central({"rol": rol})
            return est

        print(u"\n1. EL SUPERADMIN ENTRA")
        check("con una clave mala el servidor dice que no",
              core.entrar_en_central("SUPERADMIN", "mala")[0] == "rechazado")
        check("con la buena entra", entrar("SUPERADMIN", CLAVE_SA, "superadmin") == "ok")
        check("y la clave queda tambien en este computador (para entrar sin internet)",
              core._verificar_password_superadmin(CLAVE_SA))

        print(u"\n2. EL SUPERADMIN CREA UN CLIENTE (como en su pantalla)")
        cid = core.crear_cliente("cliente_nuevo", "clave-del-dueno", "Negocio Nuevo", 0.5,
                                 nombre="Ana", contacto="+57", num_locales=2, num_cajas=3)
        lid = core.crear_local(cid, "Local Principal", 3, telefono="+57",
                               encargado="Ana", porcentaje=0.5)
        check("el cliente EXISTE EN EL SERVIDOR",
              bool(servidor("SELECT id FROM clientes WHERE id=? AND usuario='cliente_nuevo'",
                            (cid,))), cid)
        check("y su local tambien", bool(servidor("SELECT id FROM locales WHERE id=?", (lid,))))
        codigo = (core.codigo_de_local(lid) or {}).get("codigo")
        check("aca se ve el codigo de activacion, y es el mismo del servidor",
              bool(codigo) and bool(servidor("SELECT 1 FROM codigos_activacion WHERE codigo=?",
                                             (codigo,))), codigo)
        r = urllib.request.Request(url + "/api/activar", data=json.dumps(
            {"codigo": codigo, "device_id": "otra-pc", "equipo": "Caja"}).encode(), method="POST")
        r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                act = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            act = {"error": e.code}
        check("ese codigo ACTIVA una caja en otro computador",
              (act.get("cliente") or {}).get("id") == cid, act.get("error"))
        check("la activacion le da a la caja SU propia llave, no la compartida",
              str(act.get("servidor_central_token") or "").startswith("caja-")
              and act.get("servidor_central_token") != LLAVE)
        cfg = core._cargar_config()
        cfg["servidor_central_token"] = act.get("servidor_central_token") or LLAVE
        json.dump(cfg, open(core.CONFIG_PATH, "w"))
        check("el dueño entra en el servidor con la clave que le puso el Superadmin",
              login_servidor("cliente_nuevo", "clave-del-dueno") == "dueño")

        print(u"\n3. EL SUPERADMIN CREA UN ADMIN")
        vid = core.crear_vendedor("admin_nuevo", "clave-admin", "Beto", tipo="admin")
        check("el Admin existe en el servidor",
              bool(servidor("SELECT id FROM vendedores WHERE id=? AND tipo='admin'", (vid,))), vid)
        check("y puede entrar alla", login_servidor("admin_nuevo", "clave-admin") == "admin")

        print(u"\n4. EL ADMIN ENTRA Y CREA UN CLIENTE SUYO")
        check("entra", entrar("admin_nuevo", "clave-admin", "admin") == "ok")
        cid2 = core.crear_cliente("cliente_del_admin", "clave-2", "Del Admin", 0.6,
                                  nombre="Caro", contacto="+57")
        core.asignar_cliente_a_admin(cid2, vid)
        core.actualizar_cliente(cid2, pct_fijado=1)
        fila = (servidor("SELECT admin_id, pct_fijado FROM clientes WHERE id=?", (cid2,))
                or [{}])[0]
        check("queda en el servidor, en SU cartera y con el % pactado",
              fila.get("admin_id") == vid and fila.get("pct_fijado") == 1, fila)
        ok, motivo = core.actualizar_cliente(cid2, porcentaje=0.9)
        check("ya no le puede cambiar el % (igual que en su pantalla)", not ok, motivo)
        try:
            core.crear_local(OTRO, "Me meto", 3, telefono="+57", encargado="x", porcentaje=0.5)
            metido = True
        except core.DatosIncompletos:
            metido = False
        check("no puede crearle un local a un cliente que no es suyo", not metido)

        print(u"\n5. EL DUEÑO ENTRA EN SU COMPUTADOR Y CREA UN CAJERO")
        check("entra con la clave del servidor", entrar("cliente_nuevo", "clave-del-dueno",
                                                        "dueño") == "ok")
        login, motivo = core.crear_cajero(cid, "Pedro", "clave-cajero", lid,
                                          usuario_login="pedro_caja")
        check("el cajero existe en el servidor",
              bool(servidor("SELECT 1 FROM cajeros WHERE cliente_id=? AND usuario_login="
                            "'pedro_caja'", (cid,))), (login, motivo))
        check("y en este computador, para que pueda entrar a vender",
              core._es_cajero_local("pedro_caja"))
        lid2 = core.crear_local(cid, "Local Norte", 3, telefono="+57", encargado="Ana",
                                porcentaje=0.5)
        check("un local nuevo del dueño existe en el servidor (para cobrarle sus tickets)",
              bool(servidor("SELECT 1 FROM locales WHERE id=? AND cliente_id=?", (lid2, cid))))
        ok, motivo = core.actualizar_cliente(cid, porcentaje=0.1)
        check("el dueño no se puede bajar el %", not ok, motivo)
        login, motivo = core.crear_cajero(OTRO, "Intruso", "x", None, usuario_login="intruso")
        check("ni crearle cajeros a otro negocio", not login, motivo)
        # Lo mismo que hace "Cambiar contraseña" en su Mi Cuenta.
        ok, motivo = core.actualizar_cliente(cid, password="clave-nueva")
        check("cambia su clave", ok, motivo)
        check("y la nueva le sirve tambien en este computador",
              core.autenticar_cliente("cliente_nuevo", "clave-nueva") is not None)
        check("su clave nueva vale en el servidor",
              login_servidor("cliente_nuevo", "clave-nueva") == "dueño")
        check("y la vieja ya no", login_servidor("cliente_nuevo", "clave-del-dueno") is None)

        print(u"\n6. SIN CONEXION NO SE CREA NADA, Y SE DICE")
        core._SESION_CENTRAL.token = ""
        core._SESION_CENTRAL.motivo = "No hay conexión con el servidor."
        antes = sqlite3.connect(core.DB_PATH).execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        try:
            core.crear_cliente("solo_aqui", "x1234", "Solo aqui", 0.5, nombre="X", contacto="+57")
            dijo = ""
        except core.DatosIncompletos as e:
            dijo = str(e)
        despues = sqlite3.connect(core.DB_PATH).execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        check("no se crea en este computador", antes == despues)
        check("y no aparece en el servidor",
              not servidor("SELECT 1 FROM clientes WHERE usuario='solo_aqui'"))
        check("y la pantalla recibe el motivo", bool(dijo), dijo)

        print(u"\n8. APAGAR A UN CLIENTE Y LOS PAGOS, DESDE EL ESCRITORIO")

        def estado_de_la_caja(c):
            r = urllib.request.Request(url + "/api/caja/estado?cliente_id=%d" % c)
            r.add_header("Authorization", "Bearer " + llave_de(c))
            with urllib.request.urlopen(r, timeout=20) as resp:
                return json.loads(resp.read().decode())

        check("el Superadmin vuelve a entrar", entrar("SUPERADMIN", CLAVE_SA, "superadmin") == "ok")
        core.set_cliente_habilitado(cid, False)
        check("deshabilitar en el escritorio APAGA LA CAJA (lo dice el servidor)",
              estado_de_la_caja(cid).get("habilitado") == 0)
        core.set_cliente_habilitado(cid, True)
        check("y habilitarlo la prende", estado_de_la_caja(cid).get("habilitado") == 1)

        core._SESION_CENTRAL.token = ""
        core._SESION_CENTRAL.motivo = "No hay conexión con el servidor."
        try:
            core.set_cliente_habilitado(cid, False)
            avisa = False
        except core.DatosIncompletos:
            avisa = True
        check("sin conexion no se apaga y SE AVISA (no se cree que quedo apagado)",
              avisa and estado_de_la_caja(cid).get("habilitado") == 1)

        check("el Admin entra", entrar("admin_nuevo", "clave-admin", "admin") == "ok")
        try:
            core.set_cliente_habilitado(OTRO, False)
            pudo = True
        except core.DatosIncompletos:
            pudo = False
        check("el Admin no puede apagar a un cliente que no es suyo",
              not pudo and estado_de_la_caja(OTRO).get("habilitado") == 1)

        check("el dueño entra", entrar("cliente_nuevo", "clave-nueva", "dueño") == "ok")
        sid = core.reportar_pago_stabletrack(cid, 5000, "Efectivo", local_id=lid)
        check("el dueño reporta un pago y el servidor lo tiene, pendiente",
              bool(sid) and bool(servidor("SELECT 1 FROM solicitudes WHERE id=? AND "
                                          "tipo='pago_reportado' AND estado='pendiente'",
                                          (sid,))), sid)
        check("el dueño no puede registrarse un pago a si mismo",
              core.registrar_pago(cid, 99999, nota="me lo regalo", local_id=lid) is False)
        sol = core.crear_solicitud("eliminar_ticket", cid, "CJ-0001", "lo pide el dueño")
        check("su pedido de borrar un ticket llega al servidor",
              bool(servidor("SELECT 1 FROM solicitudes WHERE id=? AND tipo='eliminar_ticket'",
                            (sol,))))

        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        pagos_antes = len(servidor("SELECT id FROM pagos WHERE cliente_id=?", (cid,)))
        ok, motivo = core.confirmar_pago_reportado(sid, "Superadmin", 5000, "Efectivo")
        pagos_srv = servidor("SELECT id, monto FROM pagos WHERE cliente_id=?", (cid,))
        check("el Superadmin confirma el pago y QUEDA EN EL SERVIDOR",
              ok and len(pagos_srv) == pagos_antes + 1, (ok, motivo))
        local = sqlite3.connect(core.DB_PATH)
        pagos_aca = [r[0] for r in local.execute("SELECT id FROM pagos WHERE cliente_id=?", (cid,))]
        local.close()
        check("y aca queda la misma copia, con el mismo numero de pago",
              sorted(pagos_aca) == sorted(p["id"] for p in pagos_srv), (pagos_aca, pagos_srv))
        check("un pago registrado a mano tambien va al servidor",
              core.registrar_pago(cid, 2000, nota="a mano", registrado_por="Superadmin",
                                  local_id=lid) is True
              and len(servidor("SELECT id FROM pagos WHERE cliente_id=?", (cid,)))
              == pagos_antes + 2)
        core.resolver_solicitud(sol, "resuelta")
        check("y resolver el pedido del dueño queda en el servidor",
              bool(servidor("SELECT 1 FROM solicitudes WHERE id=? AND estado='resuelta'", (sol,))))

        print(u"\n10. CERRAR CARRERAS PARA TODOS Y LOS TICKETS, DESDE EL ESCRITORIO")

        def archivo_srv(nombre):
            try:
                return json.load(open(os.path.join(srv, nombre), encoding="utf-8"))
            except Exception:
                return {}

        def caja_sube(ticket):
            r = urllib.request.Request(url + "/api/caja/tickets",
                                       data=json.dumps({"tickets": [ticket]}).encode(),
                                       method="POST")
            r.add_header("Content-Type", "application/json")
            r.add_header("Authorization", "Bearer " + llave_de(ticket["cliente_id"]))
            with urllib.request.urlopen(r, timeout=20) as resp:
                return json.loads(resp.read().decode())

        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        pistas = core.carreras_cerrables_hoy(sigue_abierta=None)
        ids = sorted(c["db_id"] for p in pistas for c in p.get("carreras", []))
        check("la lista para cerrar es la DEL SERVIDOR, con sus numeros de carrera",
              ids == [5001, 5002, 5003], ids)
        core._cerrar_carrera_manual_local({"db_carrera_id": 5001, "numero": 1,
                                           "track_codigo": "ZZP"}, None)
        check("cerrar para todos queda en el servidor",
              "db:5001" in archivo_srv("cierres_manuales.json"))
        r = urllib.request.Request(url + "/api/caja/cierres?cliente_id=%d" % OTRO)
        r.add_header("Authorization", "Bearer " + llave_de(OTRO))
        with urllib.request.urlopen(r, timeout=20) as resp:
            para_otro = json.loads(resp.read().decode())
        check("y le llega a la caja de cualquier negocio", "db:5001" in para_otro["cierres"])
        core._suspender_carrera_manual_local({"db_carrera_id": 5002, "numero": 2,
                                              "track_codigo": "ZZP"}, "Pista de Prueba",
                                             None, "ZZP")
        check("suspender para todos queda en el servidor (se reembolsa en todas las cajas)",
              "man:cod:ZZP|2" in archivo_srv("carreras_suspendidas.json"))

        core._SESION_CENTRAL.token = ""
        core._SESION_CENTRAL.motivo = "No hay conexión con el servidor."
        try:
            core._cerrar_carrera_manual_local({"db_carrera_id": 5003, "numero": 3,
                                               "track_codigo": "ZZP"}, None)
            avisa = False
        except core.DatosIncompletos:
            avisa = True
        check("sin conexion no se cierra y SE AVISA",
              avisa and "db:5003" not in archivo_srv("cierres_manuales.json")
              and "db:5003" not in core._cargar_cierres_manuales())

        entrar("cliente_nuevo", "clave-nueva", "dueño")
        try:
            core._cerrar_carrera_manual_local({"db_carrera_id": 5003, "numero": 3,
                                               "track_codigo": "ZZP"}, None, None)
            pudo = True
        except core.DatosIncompletos:
            pudo = False
        check("un dueño no puede cerrarle una carrera a todos los negocios",
              not pudo and "db:5003" not in archivo_srv("cierres_manuales.json"))

        hoy_txt = time.strftime("%Y-%m-%d %H:%M:%S")
        base_t = {"pin": "1111", "fecha": hoy_txt, "hipodromo": "Pista de Prueba",
                  "carrera_id": 1, "carrera_nombre": "#1", "tipo": "Ganador",
                  "caballos": "[3]", "monto": 10000, "premio": 0, "anulado": 0,
                  "cobrado": 0, "caja_id": "CJX", "cajero_nombre": "Pedro", "num_caja": 1,
                  "resultado": "pendiente", "caballos_por_puesto": "{}",
                  "total_apuesta": 10000, "reembolso_monto": 0, "cliente_id": cid,
                  "caja_num": 1, "local_id": lid, "db_carrera_id": 5001}
        caja_sube(dict(base_t, codigo="CJX-0001"))
        core._en_central("marcar_ticket", [cid, "CJX-0001", {"anulado": 1}], {})
        t = (servidor("SELECT anulado FROM tickets WHERE cliente_id=? AND codigo='CJX-0001'",
                      (cid,)) or [{}])[0]
        orden = servidor("SELECT 1 FROM ordenes_caja WHERE cliente_id=? AND codigo='CJX-0001' "
                         "AND accion='anular' AND aplicado IS NULL", (cid,))
        check("el dueño anula en el escritorio: anulado en el servidor y orden para la caja",
              t.get("anulado") == 1 and bool(orden), t)
        core._en_central("marcar_ticket", [cid, "CJX-0002", {"cobrado": 1}], {})
        caja_sube(dict(base_t, codigo="CJX-0002"))
        t2 = (servidor("SELECT cobrado FROM tickets WHERE cliente_id=? AND codigo='CJX-0002'",
                       (cid,)) or [{}])[0]
        check("cobrar uno que todavia no habia llegado: al llegar, llega COBRADO",
              t2.get("cobrado") == 1, t2)
        try:
            core._en_central("marcar_ticket", [OTRO, "X-1", {"anulado": 1}], {})
            ajeno = True
        except core.DatosIncompletos:
            ajeno = False
        check("el dueño no puede tocar tickets de otro negocio", not ajeno)
        check("ni eliminar tickets (es del Superadmin)",
              core.eliminar_ticket_db("CJX-0001", cid) is False
              and bool(servidor("SELECT 1 FROM tickets WHERE codigo='CJX-0001'")))

        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        check("el Superadmin elimina desde el escritorio y dice que SI (aunque aca no estaba)",
              core.eliminar_ticket_db("CJX-0001", cid) is True)
        check("ya no esta en el servidor, y quedo la orden para la caja",
              not servidor("SELECT 1 FROM tickets WHERE cliente_id=? AND codigo='CJX-0001'",
                           (cid,))
              and bool(servidor("SELECT 1 FROM ordenes_caja WHERE codigo='CJX-0001' AND "
                                "accion='eliminar'")))
        caja_sube(dict(base_t, codigo="CJX-0001"))
        check("si la caja lo vuelve a mandar, no vuelve",
              not servidor("SELECT 1 FROM tickets WHERE cliente_id=? AND codigo='CJX-0001'",
                           (cid,)))
        check("eliminar sin decir de que cliente no se deja (borraria ese codigo en todos)",
              core.eliminar_ticket_db("CJX-0002", None) is False
              and bool(servidor("SELECT 1 FROM tickets WHERE codigo='CJX-0002'")))

        print(u"\n12. LOS PANELES LEEN LO DEL SERVIDOR (el espejo)")
        caja_db = core.DB_PATH
        db_srv = os.path.join(srv, "stabletrack.db")
        for i in range(1, 6):
            caja_sube(dict(base_t, codigo="CJY-%04d" % i, monto=1000 * i))
        caja_sube(dict(base_t, codigo="OTR-0001", cliente_id=OTRO, local_id=None))
        caja_sube(dict(base_t, codigo="ADM-0001", cliente_id=cid2, local_id=None))

        def lo_del_servidor(fn, *a):
            antes, core.DB_PATH = core.DB_PATH, db_srv
            try:
                return fn(*a)
            finally:
                core.DB_PATH = antes

        def codigos(c):
            return sorted(t["codigo"] for t in core.load_tickets(c))

        def nuevo_espejo(usuario, clave, rol):
            # Como si se abriera el programa de nuevo con esa persona.
            core.DB_PATH = caja_db
            for f in ("stabletrack_servidor.db", "stabletrack_servidor.db-wal",
                      "stabletrack_servidor.db-shm"):
                try:
                    os.remove(os.path.join(os.path.dirname(caja_db), f))
                except OSError:
                    pass
            entrar(usuario, clave, rol)
            core.usar_espejo_del_servidor()

        nuevo_espejo("SUPERADMIN", CLAVE_SA, "superadmin")
        check("el panel del Superadmin trabaja sobre la base espejo, no la de la caja",
              core.DB_PATH != caja_db and core.DB_PATH.endswith("stabletrack_servidor.db"))
        check("ve los tickets del servidor, de TODOS los negocios (en tandas de 2)",
              codigos(cid) == lo_del_servidor(codigos, cid)
              and codigos(OTRO) == ["OTR-0001"] and codigos(cid2) == ["ADM-0001"],
              (codigos(cid), lo_del_servidor(codigos, cid)))
        check("ve los mismos clientes que el servidor",
              sorted(c["id"] for c in core.listar_clientes())
              == sorted(c["id"] for c in lo_del_servidor(core.listar_clientes)))
        check("y la deuda que muestra es la misma que la del servidor",
              core.calcular_deuda_cliente(cid) == lo_del_servidor(core.calcular_deuda_cliente, cid),
              (core.calcular_deuda_cliente(cid), lo_del_servidor(core.calcular_deuda_cliente, cid)))
        check("y los pagos", len(core.listar_pagos(cid)) == len(lo_del_servidor(core.listar_pagos, cid)))

        caja_sube(dict(base_t, codigo="CJY-0006"))
        caja_sube(dict(base_t, codigo="CJY-0001", anulado=1))
        core._en_central("eliminar_ticket", ["CJY-0002", cid], {})
        check("baja lo que cambio despues", core.bajar_espejo())
        check("un ticket nuevo aparece", "CJY-0006" in codigos(cid))
        check("uno anulado en la caja sale anulado",
              next(t for t in core.load_tickets(cid) if t["codigo"] == "CJY-0001")["anulado"])
        check("y uno borrado en el servidor desaparece", "CJY-0002" not in codigos(cid))
        check("la base de la caja NO recibio nada de esto",
              not sqlite3.connect(caja_db).execute(
                  "SELECT 1 FROM tickets WHERE codigo LIKE 'CJY-%' OR codigo='OTR-0001'").fetchone())

        nuevo_espejo("cliente_nuevo", "clave-nueva", "dueño")
        check("el panel del dueño ve SOLO lo suyo",
              codigos(cid) == lo_del_servidor(codigos, cid) and not codigos(OTRO)
              and [c["id"] for c in core.listar_clientes()] == [cid])
        fila = sqlite3.connect(core.DB_PATH).execute(
            "SELECT password FROM clientes WHERE id=?", (cid,)).fetchone()
        check("y su clave sirve en el espejo (su pantalla la pide para confirmar)",
              bool(fila) and core._verificar_password("clave-nueva", fila[0]))

        nuevo_espejo("admin_nuevo", "clave-admin", "admin")
        check("el panel del Admin ve solo su cartera",
              sorted(c["id"] for c in core.listar_clientes()) == [cid2]
              and codigos(cid2) == ["ADM-0001"] and not codigos(cid),
              (sorted(c["id"] for c in core.listar_clientes()), codigos(cid2), codigos(cid)))

        # Despues del Admin entra un dueño en el MISMO computador, sin que nadie
        # borre nada: el espejo es del Admin y no puede ver lo de el.
        core.DB_PATH = caja_db
        entrar("cliente_nuevo", "clave-nueva", "dueño")
        core.usar_espejo_del_servidor()
        check("si entra otra persona en el mismo PC, no ve nada de la anterior",
              [c["id"] for c in core.listar_clientes()] == [cid] and not codigos(cid2),
              ([c["id"] for c in core.listar_clientes()], codigos(cid2)))

        print(u"\n13. LA CAJA TIENE AL DIA SUS CAJEROS")
        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        core._en_central("crear_cajero", [cid, "Lucia", "clave-lucia", lid, "lucia_caja"], {})
        core.DB_PATH = caja_db
        core.fijar_cliente_en_sesion(cid)
        check("antes de refrescar, la caja no la conoce", not core._es_cajero_local("lucia_caja"))
        check("la caja refresca su cliente del servidor", core.refrescar_mi_cliente())
        check("y la cajera creada en otro lado ya puede entrar a vender",
              core._es_cajero_local("lucia_caja"))

        print(u"\n14. BORRAR Y EDITAR, DESDE EL ESCRITORIO")

        def no_se_deja(fn, *a, **k):
            """True si el servidor no lo permitio (y la pantalla lo diria)."""
            try:
                r = fn(*a, **k)
            except core.DatosIncompletos:
                return True
            return r is False or (isinstance(r, tuple) and r and r[0] is False)

        def uno(sql, args=()):
            return (servidor(sql, args) or [{}])[0]

        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        core.actualizar_local(lid, telefono="+57 300")
        check("el Superadmin edita un local y queda en el servidor",
              uno("SELECT telefono FROM locales WHERE id=?", (lid,)).get("telefono") == "+57 300")
        core.set_local_activo(lid2, False)
        check("desactivar un local queda en el servidor",
              uno("SELECT activo FROM locales WHERE id=?", (lid2,)).get("activo") == 0)

        entrar("cliente_nuevo", "clave-nueva", "dueño")
        core.actualizar_local(lid, encargado="Ana Maria")
        check("el dueño corrige los datos de su local",
              uno("SELECT encargado FROM locales WHERE id=?", (lid,)).get("encargado") == "Ana Maria")
        check("pero no su porcentaje", no_se_deja(core.actualizar_local, lid, porcentaje=0.1)
              and uno("SELECT porcentaje FROM locales WHERE id=?", (lid,)).get("porcentaje") == 0.5)
        check("ni desactivarlo", no_se_deja(core.set_local_activo, lid, False))
        core.editar_cajero(cid, "CAJ001", nombre="Pedro Pablo")
        core.editar_cajero(cid, "CAJ001", password="clave-nueva-cajero")
        caj = uno("SELECT nombre, password FROM cajeros WHERE cliente_id=? AND login='CAJ001'", (cid,))
        check("el dueño edita a su cajero, nombre y clave, en el servidor",
              caj.get("nombre") == "Pedro Pablo"
              and core._verificar_password("clave-nueva-cajero", caj.get("password")), caj.get("nombre"))
        check("no puede editar cajeros de otro negocio",
              no_se_deja(core.editar_cajero, OTRO, "CAJ001", nombre="X"))
        login_l = uno("SELECT login FROM cajeros WHERE usuario_login='lucia_caja'").get("login")
        check("borra a una cajera", core.eliminar_cajero_db(cid, login_l) is True
              and not servidor("SELECT 1 FROM cajeros WHERE usuario_login='lucia_caja'"))
        core.DB_PATH = caja_db
        core.refrescar_mi_cliente()
        check("y la caja, al refrescar, ya no la deja entrar", not core._es_cajero_local("lucia_caja"))

        entrar("admin_nuevo", "clave-admin", "admin")
        ok, _m = core.actualizar_vendedor(vid, password="clave-admin-2")
        check("el Admin cambia su propia clave, en el servidor",
              ok and login_servidor("admin_nuevo", "clave-admin-2") == "admin")
        check("pero no se cambia otras cosas suyas que no le tocan",
              no_se_deja(core.actualizar_vendedor, vid, tipo="superadmin"))

        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        ok, _m = core.actualizar_vendedor(vid, email="beto@prueba")
        check("el Superadmin edita a un Admin",
              ok and uno("SELECT email FROM vendedores WHERE id=?", (vid,)).get("email") == "beto@prueba")
        core.set_vendedor_habilitado(vid, False)
        check("y deshabilitarlo le cierra la puerta en el servidor",
              login_servidor("admin_nuevo", "clave-admin-2") is None)
        core.set_vendedor_habilitado(vid, True)
        check("habilitarlo se la abre", login_servidor("admin_nuevo", "clave-admin-2") == "admin")
        check("borrar un local que no es de ese cliente no se deja",
              no_se_deja(core.eliminar_local_db, lid2, OTRO)
              and bool(servidor("SELECT 1 FROM locales WHERE id=?", (lid2,))))
        check("borrar un local queda en el servidor", core.eliminar_local_db(lid2, cid) is True
              and not servidor("SELECT 1 FROM locales WHERE id=?", (lid2,)))

        core._SESION_CENTRAL.token = ""
        core._SESION_CENTRAL.motivo = "No hay conexión con el servidor."
        check("sin conexion no se edita y SE AVISA",
              no_se_deja(core.actualizar_local, lid, telefono="+57 999")
              and uno("SELECT telefono FROM locales WHERE id=?", (lid,)).get("telefono") == "+57 300")

        entrar("admin_nuevo", "clave-admin-2", "admin")
        check("el Admin no puede borrar un cliente que no es suyo",
              no_se_deja(core.eliminar_cliente_db, OTRO)
              and bool(servidor("SELECT 1 FROM clientes WHERE id=?", (OTRO,))))
        check("el Admin borra uno de su cartera",
              core.eliminar_cliente_db(cid2) is True
              and not servidor("SELECT 1 FROM clientes WHERE id=?", (cid2,)))
        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        check("el Superadmin borra a un Admin",
              core.eliminar_vendedor(vid) is True
              and not servidor("SELECT 1 FROM vendedores WHERE id=?", (vid,)))

        print(u"\n15. LOS CODIGOS, DESDE EL ESCRITORIO")
        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        codigo_n = core.generar_codigo_local(lid, cliente_id=cid)
        check("el Superadmin regenera el codigo de un local y es el del servidor",
              bool(codigo_n) and bool(servidor("SELECT 1 FROM codigos_activacion WHERE codigo=?",
                                               (codigo_n,))), codigo_n)
        r = urllib.request.Request(url + "/api/activar", data=json.dumps(
            {"codigo": codigo_n, "device_id": "pc-nueva-2", "equipo": "Caja 2"}).encode(),
            method="POST")
        r.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                act2 = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            act2 = {"error": e.code}
        check("y ese codigo activa una caja", (act2.get("cliente") or {}).get("id") == cid,
              act2.get("error") or (act2.get("cliente") or {}).get("id"))
        core.set_dispositivos_codigo(cid, 7)
        check("cambiar el limite de equipos queda en el servidor",
              bool(servidor("SELECT 1 FROM codigos_activacion WHERE cliente_id=? AND "
                            "num_cajeros=7", (cid,))))
        entrar("cliente_nuevo", "clave-nueva", "dueño")
        check("el dueño regenera el de su local", bool(core.generar_codigo_local(lid, cliente_id=cid)))
        lid_otro = uno("SELECT id FROM locales WHERE cliente_id=?", (OTRO,)).get("id")
        try:
            core.generar_codigo_local(lid_otro, cliente_id=OTRO)
            ajeno = True
        except core.DatosIncompletos:
            ajeno = False
        check("pero no el de un local ajeno", not ajeno)

        print(u"\n16. LOS AJUSTES DE COMO VENDE LA CAJA")
        core.loc_set(cid, lid, "incentivo", 600)
        core.loc_set(cid, lid, "incentivo_tipo", "fijo")
        core.neg_set(cid, "hipodromos", {"permitidos": ["ZZP"], "por_cajero": {}})
        check("el dueño cambia el incentivo de su local y queda en el servidor",
              bool(servidor("SELECT 1 FROM negocio_config WHERE cliente_id=? AND clave=?",
                            (cid, "L%d|incentivo" % lid))))
        check("no puede tocar lo que decide si se le cobra (la prueba gratis)",
              core.neg_set(cid, "prueba_desde", "2020-01-01") is False
              and not servidor("SELECT 1 FROM negocio_config WHERE cliente_id=? AND "
                               "clave='prueba_desde'", (cid,)))
        check("ni ajustes de otro negocio", core.neg_set(OTRO, "incentivo", 1) is False)
        check("ni de un local que no es suyo",
              core.loc_set(cid, lid_otro, "incentivo", 1) is False)
        core.DB_PATH = caja_db
        core.fijar_cliente_en_sesion(cid)
        core._SESION_CENTRAL.activa = False        # en la caja no hay sesion de persona
        core.refrescar_mi_cliente()
        check("la caja lo recibe: paga el incentivo que puso el dueño",
              core.incentivo_pago(10000, cliente_id=cid, local_id=lid, tipo="Ganador") == 600,
              core.incentivo_pago(10000, cliente_id=cid, local_id=lid, tipo="Ganador"))
        check("y vende solo los hipodromos que eligio",
              core._cargar_config().get("hipodromos_permitidos") == ["ZZP"],
              core._cargar_config().get("hipodromos_permitidos"))
        check("el codigo para cambiar una clave NUNCA baja a la caja",
              not sqlite3.connect(caja_db).execute(
                  "SELECT 1 FROM negocio_config WHERE clave='reset_codigo'").fetchone())
        nuevo_espejo("SUPERADMIN", CLAVE_SA, "superadmin")
        check("y el panel del Superadmin lo ve en su espejo",
              core.loc_get(cid, lid, "incentivo") == 600)

        print(u"\n17. RECUPERAR LA CLAVE Y LOS AVISOS DE LA PANTALLA DE ENTRADA")
        entrar("cliente_nuevo", "clave-nueva", "dueño")
        core.neg_set(cid, "alertas_tg_chat_id", "555")

        def sin_sesion(ruta, cuerpo, llave=False):
            r = urllib.request.Request(url + ruta, data=json.dumps(cuerpo).encode(),
                                       method="POST")
            r.add_header("Content-Type", "application/json")
            if llave:
                r.add_header("Authorization", "Bearer " + llave_de(cuerpo.get("cliente_id") or cid))
            try:
                with urllib.request.urlopen(r, timeout=20) as resp:
                    return resp.status
            except urllib.error.HTTPError as e:
                return e.code

        check("el dueño pide un codigo por Telegram al servidor",
              sin_sesion("/api/auth/reset/pedir", {"usuario": "cliente_nuevo"}) == 200)
        envios = open(os.path.join(srv, "telegram_enviado.txt"), encoding="utf-8").read()
        import re as _re
        codigo_tg = (_re.findall(r"555\|.*?(\d{6})", envios) or [""])[-1]
        check("y le llega a SU Telegram", bool(codigo_tg))
        check("un codigo equivocado no sirve",
              sin_sesion("/api/auth/reset/validar",
                         {"usuario": "cliente_nuevo", "codigo": "000000"}) == 400)
        check("el bueno si, y cambia la clave EN EL SERVIDOR",
              sin_sesion("/api/auth/reset/cambiar", {"usuario": "cliente_nuevo",
                                                     "codigo": codigo_tg,
                                                     "nueva": "recuperada-1"}) == 200
              and login_servidor("cliente_nuevo", "recuperada-1") == "dueño")
        check("el mismo codigo no sirve dos veces",
              sin_sesion("/api/auth/reset/cambiar", {"usuario": "cliente_nuevo",
                                                     "codigo": codigo_tg,
                                                     "nueva": "otra-mas"}) == 400)
        check("el aviso del cajero que olvido su clave le llega al dueño (en el servidor)",
              sin_sesion("/api/caja/aviso", {"tipo": "cajero_olvido_clave", "cliente_id": cid,
                                             "referencia": "CAJ001",
                                             "detalle": "Pedro olvido su clave"},
                         llave=True) == 200
              and bool(servidor("SELECT 1 FROM alertas WHERE cliente_id=? AND "
                                "tipo='cajero_olvido_clave'", (cid,))))
        check("y el pedido de ayuda al proveedor tambien",
              sin_sesion("/api/caja/aviso", {"tipo": "reset_clave", "cliente_id": cid,
                                             "referencia": "cliente_nuevo",
                                             "detalle": "no tengo Telegram"},
                         llave=True) == 200
              and bool(servidor("SELECT 1 FROM solicitudes WHERE cliente_id=? AND "
                                "tipo='reset_clave'", (cid,))))
        check("sin la llave de las cajas no se pueden mandar avisos",
              sin_sesion("/api/caja/aviso", {"tipo": "reset_clave", "cliente_id": cid}) == 401)

        print(u"\n18. EL CHAT DE SOPORTE")
        entrar("cliente_nuevo", "recuperada-1", "dueño")
        core.crear_mensaje_soporte(cid, "dueno", "hola-soporte")
        check("lo que escribe el dueño en su escritorio llega al servidor",
              bool(servidor("SELECT 1 FROM mensajes_soporte WHERE cliente_id=? AND texto LIKE ?",
                            (cid, "%hola-soporte%"))))
        try:
            core.crear_mensaje_soporte(cid, "soporte", "me hago pasar")
            firma = True
        except core.DatosIncompletos:
            firma = False
        check("y no puede escribir como si fuera el proveedor", not firma)
        entrar("SUPERADMIN", CLAVE_SA, "superadmin")
        core.crear_mensaje_soporte(cid, "soporte", "respuesta-del-proveedor")
        check("la respuesta del Superadmin tambien",
              bool(servidor("SELECT 1 FROM mensajes_soporte WHERE cliente_id=? AND texto LIKE ?",
                            (cid, "%respuesta-del-proveedor%"))))

        print(u"\n19. LA POLITICA DE DATOS SE ACEPTA, Y QUEDA REGISTRADO")
        import tkinter as _tk
        raiz_tk = _tk.Tk()
        raiz_tk.withdraw()
        _original = core.ventana_de_texto
        veces = {"n": 0}

        def _pulsa_acepto(parent, titulo, texto, botones=None):
            # Como la persona: lee y pulsa «Acepto».
            veces["n"] += 1
            v = _tk.Toplevel(parent)
            parent.after(50, lambda: botones[0][2](v))
            return v

        core.ventana_de_texto = _pulsa_acepto
        try:
            entrar("cliente_nuevo", "recuperada-1", "dueño")
            yo = {"rol": "dueño", "id": cid, "cliente_id": cid}
            check("al entrar se le pide aceptar la politica, y acepta",
                  core.pedir_aceptacion_de_datos(raiz_tk, yo) and veces["n"] == 1)
            fila = uno("SELECT quien, version, cliente_id FROM aceptaciones_datos ORDER BY id DESC")
            check("queda en el servidor quien acepto, de que negocio y que version",
                  fila.get("quien") == "dueno:%d" % cid and fila.get("cliente_id") == cid
                  and fila.get("version") == core._textos.POLITICA_VERSION, fila)
            check("a la misma persona no se le vuelve a pedir",
                  core.pedir_aceptacion_de_datos(raiz_tk, yo) and veces["n"] == 1)
            check("a otra persona en el mismo equipo si",
                  core.pedir_aceptacion_de_datos(raiz_tk, {"rol": "superadmin"})
                  and veces["n"] == 2)
            check("la politica dice quien responde, para que y los derechos",
                  all(t in core._textos.politica_texto() for t in
                      ("RESPONSABLE", "PARA QUÉ", "SUS DERECHOS", "Superintendencia")))
        finally:
            core.ventana_de_texto = _original
            raiz_tk.destroy()

        print(u"\n11. LOS CAJEROS NO SE PRUEBAN EN EL SERVIDOR")
        check("un cajero de esta caja se reconoce sin preguntar alla",
              core._es_cajero_local("pedro_caja"))
        check("un desconocido no", not core._es_cajero_local("nadie"))
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
        os.chdir(_AQUI)
        shutil.rmtree(corral, ignore_errors=True)

    print(u"\n" + "=" * 72)
    if _fallos:
        print(u"  %d COSA(S) MAL:" % len(_fallos))
        for f in _fallos:
            print(u"    · " + f)
        return 1
    print(u"  TODO BIEN: lo que se crea en el escritorio existe en el servidor.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
