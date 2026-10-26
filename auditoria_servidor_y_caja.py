#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Lo que se hace en un sitio, ¿llega al otro? ¿Y SOLO a quien le toca?

POR QUE EXISTE. Danny, 26 oct 2026: "si yo borro un ticket, se borra en esa
persona y ya, si cierro una carrera, se cierra donde pongo".

Ninguna prueba lo habia preguntado, porque todas corrian el servidor y la caja
en la misma maquina, con la misma base y los mismos archivos de cierres. Asi no
se puede ver lo que fallaba: desde la mudanza al VPS, la carrera que el dueño
cerraba en el telefono se seguia vendiendo en la caja, el ticket que anulaba se
seguia pudiendo pagar, y "todos mis locales" cerraba las carreras de TODOS LOS
NEGOCIOS del sistema.

COMO SE PRUEBA. Como en la vida real: el servidor en un proceso, con su carpeta
y su base; la caja en otro, con las suyas. Se hablan por HTTP, con la llave.
Dos negocios: A (dos locales) y B (uno). Nada toca el servidor de verdad ni la
base de Danny: todo vive en una carpeta temporal que se borra al final.

Se corre a mano:  python auditoria_servidor_y_caja.py
"""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

_AQUI = os.path.dirname(os.path.abspath(__file__))
_fallos = []
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def check(q, cond, det=""):
    print(u"   [%s] %s%s" % ("ok " if cond else "MAL", q, ("  -- %s" % (det,)) if det else ""))
    if not cond:
        _fallos.append(q)
    return cond


def _copiar(destino):
    """El programa entero, sin ninguna base ni nada de Danny."""
    os.makedirs(destino)
    for nombre in os.listdir(_AQUI):
        if nombre.endswith((".py", ".pyw")):
            shutil.copy2(os.path.join(_AQUI, nombre), destino)
    shutil.copytree(os.path.join(_AQUI, "mobile"), os.path.join(destino, "mobile"),
                    ignore=shutil.ignore_patterns("*.db", "__pycache__", "actualizaciones"))


def _entorno(carpeta):
    env = dict(os.environ)
    env["APPDATA"] = os.path.join(carpeta, "appdata")
    env["HOME"] = os.path.join(carpeta, "home")
    env["PYTHONIOENCODING"] = "utf-8"
    os.makedirs(env["APPDATA"], exist_ok=True)
    os.makedirs(env["HOME"], exist_ok=True)
    return env


def _puerto_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


LLAVE = "llave-de-la-prueba"
CLAVE_SA = "Clave-SA-de-prueba-1"
CLAVE_A, CLAVE_B = "clave-dueno-A", "clave-dueno-B"

_PREPARAR_SERVIDOR = r'''
import json, sqlite3, sys, os
sys.path.insert(0, os.getcwd())
import StableTrackPro as core
# La clave del superadmin va a archivos DE MENTIRA, dentro de esta carpeta
# temporal. El servidor de la prueba los lee desde el mismo sitio.
core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
core.init_db()
c = sqlite3.connect(core.DB_PATH)
for t in ("tickets", "locales", "cajeros", "codigos_activacion", "clientes"):
    c.execute("DELETE FROM " + t)
c.commit(); c.close()
a = core.crear_cliente("dueno_a", "%(A)s", "Negocio A", nombre="A", contacto="+57")
b = core.crear_cliente("dueno_b", "%(B)s", "Negocio B", nombre="B", contacto="+57")
la1 = core.crear_local(a, "A Centro", encargado="x", telefono="+57", porcentaje=0.5)
la2 = core.crear_local(a, "A Norte", encargado="x", telefono="+57", porcentaje=0.5)
lb1 = core.crear_local(b, "B Unico", encargado="x", telefono="+57", porcentaje=0.5)
f = core._leer_flags(); f["password"] = core._hash_password("%(SA)s"); core._guardar_flags(f)
cfg = core._cargar_config(); cfg["servidor_central_token"] = "%(LLAVE)s"
json.dump(cfg, open(core.CONFIG_PATH, "w"))
c = sqlite3.connect(core.DB_PATH)
c.execute("INSERT OR IGNORE INTO hipodromos (codigo, nombre, pais) VALUES ('ZZP','Pista de Prueba','USA')")
hid = c.execute("SELECT id FROM hipodromos WHERE codigo='ZZP'").fetchone()[0]
hoy = __import__("datetime").datetime.now().strftime("%%Y-%%m-%%d")
ids = []
for n in (1, 2, 3, 4):
    ids.append(c.execute("INSERT INTO carreras (id_hipodromo, fecha, numero, hora, hora_utc, estado) "
                         "VALUES (?,?,?,?,?,?)", (hid, hoy, n, "", "", "abierta")).lastrowid)
c.commit(); c.close()
# La llave PROPIA de la caja de cada negocio, como la entrega la activacion.
print(json.dumps({"a": a, "b": b, "la1": la1, "la2": la2, "lb1": lb1, "carreras": ids,
                  "llave_a": core.emitir_llave_caja(a, "caja A"),
                  "llave_b": core.emitir_llave_caja(b, "caja B")}))
''' % {"A": CLAVE_A, "B": CLAVE_B, "SA": CLAVE_SA, "LLAVE": LLAVE}

_ARRANCAR_SERVIDOR = r'''
import os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "mobile"))
sys.path.insert(0, os.getcwd())
import uvicorn, server
server.core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
server.core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
# A Telegram no se manda nada de verdad: se anota en un archivo.
def _anotar_tg(destino, texto):
    open(os.path.join(os.getcwd(), "telegram_enviado.txt"), "a", encoding="utf-8").write(
        "%s|%s\n" % (destino, str(texto).replace("\n", " ")))
server.core._tg_enviar = lambda chat, texto, *a, **k: (_anotar_tg(chat, texto), True)[1]
server.core._equipo_tg_push = lambda texto: _anotar_tg("EQUIPO", texto)
server.core._equipo_tg_cfg = lambda: ("token-de-mentira", "EQUIPO")
uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
'''


def main():
    corral = tempfile.mkdtemp(prefix="st_srv_caja_")
    srv, caja = os.path.join(corral, "servidor"), os.path.join(corral, "caja")
    _copiar(srv)
    _copiar(caja)
    py = sys.executable
    proc = None
    try:
        print(u"\nSERVIDOR Y CAJA SEPARADOS — ¿lo que se hace llega, y solo a quien le toca?")
        print(u"=" * 72)
        out = subprocess.run([py, "-c", _PREPARAR_SERVIDOR], cwd=srv, env=_entorno(srv),
                             capture_output=True, text=True, encoding="utf-8", timeout=180)
        ids = json.loads(out.stdout.strip().splitlines()[-1])
        A, B = ids["a"], ids["b"]
        LA1, LA2, LB1 = ids["la1"], ids["la2"], ids["lb1"]
        R1, R2, R3, R4 = ids["carreras"]
        LLAVES = {A: ids["llave_a"], B: ids["llave_b"]}

        puerto = _puerto_libre()
        url = "http://127.0.0.1:%d" % puerto
        proc = subprocess.Popen([py, "-c", _ARRANCAR_SERVIDOR, str(puerto)], cwd=srv,
                                env=_entorno(srv), stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        for _ in range(120):
            try:
                urllib.request.urlopen(url + "/api/version", timeout=2)
                break
            except Exception:
                time.sleep(0.5)

        def http(ruta, cuerpo=None, token=None, llave=False):
            datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
            r = urllib.request.Request(url + ruta, data=datos,
                                       method="GET" if cuerpo is None else "POST")
            r.add_header("Content-Type", "application/json")
            if token:
                r.add_header("Authorization", "Bearer " + token)
            if llave:
                # La de la caja del negocio del que se habla: con la compartida
                # ya no se puede hablar por un negocio.
                import re as _re
                _m = _re.search(r"cliente_id=(\d+)", ruta)
                _c = int(_m.group(1)) if _m else (cuerpo or {}).get("cliente_id", A)
                r.add_header("Authorization", "Bearer " + (llave if isinstance(llave, str)
                                                            else LLAVES.get(_c, LLAVES[A])))
            try:
                with urllib.request.urlopen(r, timeout=30) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                try:
                    return e.code, {"_error": e.read().decode("utf-8")[:300]}
                except Exception:
                    return e.code, {}

        _la = http("/api/auth/login", {"usuario": "dueno_a", "password": CLAVE_A})
        _ls = http("/api/auth/login", {"usuario": "SUPERADMIN", "password": CLAVE_SA})
        tok_a, tok_sa = _la[1].get("token"), _ls[1].get("token")
        if not (tok_a and tok_sa):
            print("   login:", _la, _ls, out.stderr[-800:])
        check("el servidor arranca y se entra como dueño y como superadmin",
              bool(tok_a and tok_sa))

        # ── La caja: otro proceso, su propia carpeta ──────────────────────────
        env = _entorno(caja)
        os.environ["APPDATA"], os.environ["HOME"] = env["APPDATA"], env["HOME"]
        sys.path.insert(0, caja)
        os.chdir(caja)
        import StableTrackPro as core
        assert os.path.dirname(core.__file__) == caja, core.__file__
        core.init_db()
        cfg = core._cargar_config()
        cfg.update({"servidor_central": url, "servidor_central_token": LLAVES[A]})
        json.dump(cfg, open(core.CONFIG_PATH, "w"))
        cn = sqlite3.connect(core.DB_PATH)
        cn.execute("DELETE FROM tickets")
        cn.commit(); cn.close()
        core.fijar_cliente_en_sesion(A)

        def car(rid):
            return {"db_carrera_id": rid, "numero": rid, "track_codigo": "ZZP"}

        def cerrada(rid, local, cliente):
            return any(k in core._cargar_cierres_locales() or
                       k in core._cargar_suspendidas_locales()
                       for k in core._claves_de_alcance(car(rid), local, cliente)) \
                or ("db:%d" % rid) in core._cargar_cierres_manuales()

        def accion(ruta, local_id, rid):
            return http(ruta, {"db_id": rid, "track_codigo": "ZZP", "numero": rid,
                               "hipodromo_nombre": "Pista de Prueba",
                               "local_id": local_id, "password": CLAVE_A}, token=tok_a)

        print(u"\n1. EL DUEÑO A CIERRA DESDE EL TELEFONO")
        check("cierra la carrera 1 en TODOS sus locales",
              accion("/api/dueno/cerrar_carrera", None, R1)[0] == 200)
        check("suspende la carrera 2 solo en su local Centro",
              accion("/api/dueno/suspender_carrera", LA1, R2)[0] == 200)
        _, para_b = http("/api/caja/cierres?cliente_id=%d" % B, llave=True)
        _, para_a = http("/api/caja/cierres?cliente_id=%d" % A, llave=True)
        check("NO es un cierre global: el negocio B no recibe nada",
              not para_b.get("cierres") and not para_b.get("cierres_locales")
              and not para_b.get("suspendidas_locales"), para_b)
        check("el negocio A si lo recibe",
              ("db:%d|c%d" % (R1, A)) in (para_a.get("cierres_locales") or {}), para_a)

        core._sincronizar_cierres()
        check("en la caja de A, la carrera 1 queda cerrada en el Centro", cerrada(R1, LA1, A))
        check("y en el Norte", cerrada(R1, LA2, A))
        check("y para un cajero sin local", cerrada(R1, None, A))
        check("la carrera 1 sigue ABIERTA para el negocio B", not cerrada(R1, LB1, B))
        check("la 2 queda suspendida en el Centro", cerrada(R2, LA1, A))
        check("pero no en el Norte", not cerrada(R2, LA2, A))
        check("un ticket del Centro se reembolsa por la suspension",
              core._carrera_suspendida_para_ticket(car(R2), "ZZP", R2, LA1, A))
        check("uno del Norte no", not core._carrera_suspendida_para_ticket(car(R2), "ZZP", R2, LA2, A))

        print(u"\n2. EL DUEÑO A CIERRA EN EL ESCRITORIO, EN EL COMPUTADOR DE LA CAJA")
        core._cerrar_carrera_manual_local(car(R3), LA2, A)
        core._sincronizar_cierres()
        _, para_a = http("/api/caja/cierres?cliente_id=%d" % A, llave=True)
        _, para_b = http("/api/caja/cierres?cliente_id=%d" % B, llave=True)
        check("sube al servidor (lo ve el telefono y las otras cajas de A)",
              ("db:%d|%d" % (R3, LA2)) in (para_a.get("cierres_locales") or {}))
        check("y no le llega al negocio B", not para_b.get("cierres_locales"))

        print(u"\n3. NADIE PUEDE CERRAR LO DE OTRO CON LA LLAVE DE LAS CAJAS")
        http("/api/caja/cierres", {"cliente_id": A,
                                   "cierres_locales": {"db:%d|%d" % (R4, LB1): "2099-01-01T00:00:00",
                                                       "db:%d|c%d" % (R4, B): "2099-01-01T00:00:00"}},
             llave=True)
        _, para_b = http("/api/caja/cierres?cliente_id=%d" % B, llave=True)
        check("una caja de A no puede cerrarle carreras a B", not para_b.get("cierres_locales"),
              para_b.get("cierres_locales"))
        check("sin llave no se entra", http("/api/caja/cierres?cliente_id=%d" % A)[0] == 401)

        print(u"\n4. EL SUPERADMIN CIERRA PARA TODOS")
        st, _ = http("/api/staff/carrera", {"db_id": R4, "numero": R4, "hipodromo_nombre":
                                            "Pista de Prueba", "track_codigo": "ZZP",
                                            "password": CLAVE_SA}, token=tok_sa)
        check("cierra la carrera 4", st == 200, st)
        core._sincronizar_cierres()
        check("y le llega a la caja de A", cerrada(R4, LA1, A))
        _, para_b = http("/api/caja/cierres?cliente_id=%d" % B, llave=True)
        check("y tambien al negocio B", ("db:%d" % R4) in (para_b.get("cierres") or {}))

        print(u"\n5. LOS TICKETS: ANULAR, COBRAR Y BORRAR DESDE EL SERVIDOR")
        ahora = time.strftime("%Y-%m-%d %H:%M:%S")
        cn = sqlite3.connect(core.DB_PATH)
        for cod, resultado, premio in (("CJ1-0001", "pendiente", 0),
                                       ("CJ1-0002", "ganador", 25000),
                                       ("CJ1-0003", "pendiente", 0)):
            cn.execute("""INSERT INTO tickets (codigo,pin,fecha,hipodromo,carrera_id,
                carrera_nombre,tipo,caballos,monto,premio,anulado,cobrado,caja_id,
                cajero_nombre,num_caja,resultado,caballos_por_puesto,total_apuesta,
                reembolso_monto,cliente_id,caja_num,local_id,db_carrera_id)
                VALUES (?,?,?,'Pista de Prueba',1,'#1','ganador','[5]',10000,?,0,0,'CJ1',
                'Ana',1,?,'{}',10000,0,?,1,?,?)""",
                       (cod, "9%03d" % int(cod[-1]), ahora, premio, resultado, A, LA1, R1))
        cn.commit(); cn.close()
        core._procesar_cola_sincronizacion()

        def en_servidor(cod):
            s = sqlite3.connect(os.path.join(srv, "stabletrack.db"))
            s.row_factory = sqlite3.Row
            r = s.execute("SELECT anulado, cobrado, premio FROM tickets WHERE cliente_id=? "
                          "AND codigo=?", (A, cod)).fetchone()
            s.close()
            return dict(r) if r else None

        def en_caja(cod):
            c = sqlite3.connect(core.DB_PATH)
            c.row_factory = sqlite3.Row
            r = c.execute("SELECT anulado, cobrado, premio FROM tickets WHERE cliente_id=? "
                          "AND codigo=?", (A, cod)).fetchone()
            c.close()
            return dict(r) if r else None

        check("los tres tickets subieron", all(en_servidor(c) for c in
                                               ("CJ1-0001", "CJ1-0002", "CJ1-0003")))
        st1 = http("/api/dueno/ticket/anular", {"codigo": "CJ1-0001", "password": CLAVE_A},
                   token=tok_a)[0]
        st2 = http("/api/dueno/ticket/cobrar", {"codigo": "CJ1-0002", "password": CLAVE_A},
                   token=tok_a)[0]
        st3 = http("/api/superadmin/ticket/eliminar", {"cliente_id": A, "codigo": "CJ1-0003",
                                                       "password": CLAVE_SA}, token=tok_sa)[0]
        check("el dueño anula uno y cobra otro, y el superadmin borra el tercero",
              (st1, st2, st3) == (200, 200, 200), (st1, st2, st3))

        # ANTES de que la caja se entere, la caja vuelve a mandar su copia vieja:
        # le entro algo nuevo a los tres tickets.
        cn = sqlite3.connect(core.DB_PATH)
        cn.execute("UPDATE tickets SET prueba_resultado='algo nuevo' WHERE cliente_id=?", (A,))
        cn.commit(); cn.close()
        core._procesar_cola_sincronizacion()
        check("la copia vieja de la caja NO deshace la anulacion en el servidor",
              (en_servidor("CJ1-0001") or {}).get("anulado") == 1, en_servidor("CJ1-0001"))
        check("ni el cobro", (en_servidor("CJ1-0002") or {}).get("cobrado") == 1)
        check("y el borrado no vuelve a aparecer", en_servidor("CJ1-0003") is None)

        version_antes = core._ordenes_version
        core._aplicar_ordenes_del_servidor()
        check("en la caja, el anulado queda anulado", (en_caja("CJ1-0001") or {}).get("anulado") == 1)
        t2 = en_caja("CJ1-0002") or {}
        check("el cobrado queda cobrado, con el mismo premio que dijo el telefono",
              t2.get("cobrado") == 1 and t2.get("premio") == (en_servidor("CJ1-0002") or {}).get("premio"),
              (t2, en_servidor("CJ1-0002")))
        check("y el borrado desaparece de la caja", en_caja("CJ1-0003") is None)
        check("la pantalla del cajero se entera (relee sus tickets)",
              core._ordenes_version > version_antes)
        _, quedan = http("/api/caja/ordenes?cliente_id=%d" % A, llave=True)
        check("y las ordenes quedan hechas", not quedan.get("ordenes"), quedan)

        core._procesar_cola_sincronizacion()
        check("despues de todo, el servidor y la caja dicen lo mismo",
              en_servidor("CJ1-0001") == en_caja("CJ1-0001")
              and en_servidor("CJ1-0002") == en_caja("CJ1-0002")
              and en_servidor("CJ1-0003") is None)

        print(u"\n6. EL NEGOCIO B NO SE ENTERA DE NADA DE A")
        _, para_b = http("/api/caja/ordenes?cliente_id=%d" % B, llave=True)
        check("ninguna orden de tickets de A le llega a B", not para_b.get("ordenes"))

        print(u"\n7. LAS SEÑALES DE CIERRE EN VIVO (Stake y TwinSpires) LLEGAN A LA CAJA")
        # Lo que escriben los lectores del servidor, en la carpeta del servidor.
        nn = core._norm_pista("Pista de Prueba")
        ya = time.time()

        def escribir_en_servidor(nombre, datos, edad=0):
            ruta = os.path.join(srv, nombre)
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(datos, f)
            if edad:
                os.utime(ruta, (ya - edad, ya - edad))

        escribir_en_servidor("twinspires_off.json",
                             {"ts": ya, "pistas": {nn: {"5": "Off"}}, "off_desde": {}})
        escribir_en_servidor("stake_cerradas.json", {"%s|6" % nn: ya})
        escribir_en_servidor("stake_pistas.json", {"ts": ya, "pistas": [nn], "vistas": {}})
        escribir_en_servidor("multi_fuente_off.json",
                             {"ts": ya - 3600, "pistas": {nn: {"7": "Off"}}}, edad=3600)
        time.sleep(1.2)       # el servidor guarda la respuesta 1 s
        core.HIPODROMOS = [{"codigo": "ZZP", "nombre": "Pista de Prueba", "id": "zzp",
                            "carreras": []}]
        check("la caja recibe las señales", core._copiar_senales_del_central())
        check("TwinSpires: la carrera 5 ya arranco, segun la caja",
              core._esta_corriendo("ZZP", 5))
        check("Stake: la carrera 6 cerro, segun la caja", core._stake_esta_cerrada("ZZP", 6))
        check("y sabe que Stake cubre esa pista", core._stake_cubre("ZZP"))
        check("lo que alla ya estaba viejo no se copia",
              "7" not in json.dumps(core._leer_json_dict(
                  os.path.join(os.path.dirname(core.DB_PATH), "multi_fuente_off.json"))))
        # Con el reloj de la caja 40 s adelantado: TwinSpires vale 30 s, asi que
        # sin corregir la hora la caja tiraria la señal por vieja.
        _reloj = time.time
        time.time = lambda: _reloj() + 40
        try:
            escribir_en_servidor("twinspires_off.json",
                                 {"ts": _reloj(), "pistas": {nn: {"8": "Off"}}, "off_desde": {}})
            time.sleep(1.2)
            core._copiar_senales_del_central()
            core._ts_ult_chk = 0
            check("con el reloj de la caja 40 s adelantado, la señal sigue valiendo",
                  core._esta_corriendo("ZZP", 8))
        finally:
            time.time = _reloj

        print(u"\n9. CADA CAJA HABLA SOLO POR SU NEGOCIO (su propia llave)")
        st, _ = http("/api/caja/copia?cliente_id=%d" % B, llave=LLAVES[A])
        check("la caja de A no puede bajar los cajeros de B", st == 403, st)
        st, _ = http("/api/caja/ordenes?cliente_id=%d" % B, llave=LLAVES[A])
        check("ni sus ordenes", st == 403, st)
        st, _ = http("/api/caja/tickets", {"tickets": [{"codigo": "INTRUSO-1", "cliente_id": B,
                                                        "fecha": "2026-10-26 10:00:00"}]},
                     llave=LLAVES[A])
        c = sqlite3.connect(os.path.join(srv, "stabletrack.db"))
        colado = c.execute("SELECT 1 FROM tickets WHERE codigo='INTRUSO-1'").fetchone()
        c.close()
        check("ni subirle tickets a nombre de B", not colado)
        st, _ = http("/api/caja/copia?cliente_id=%d" % A, llave=LLAVE)
        check("con la llave compartida no se puede hablar por un negocio", st == 403, st)
        st, _ = http("/api/caja/senales", llave=LLAVE)
        check("pero si pedir lo que es de todos (las señales)", st == 200, st)
        st, _ = http("/api/caja/copia?cliente_id=%d" % A, llave="caja-inventada")
        check("una llave inventada no entra", st == 401, st)

        print(u"\n8. LOS CIERRES DE CAJA Y LOS AVISOS DE TELEGRAM SALEN POR EL SERVIDOR")
        db_srv = os.path.join(srv, "stabletrack.db")
        core.registrar_cuadre(A, LA1, "CJ1", 1, "Ana", 50000, 49000, tickets=3, nota="faltan mil")
        check("la caja sube su cierre de caja", core.subir_cuadres() == 1)
        c = sqlite3.connect(db_srv)
        filas = c.execute("SELECT contado, diferencia, nota FROM cuadres_caja WHERE cliente_id=?",
                          (A,)).fetchall()
        c.close()
        check("y el servidor lo tiene, con la diferencia", filas == [(49000.0, -1000.0, "faltan mil")],
              filas)
        check("no se sube dos veces", core.subir_cuadres() == 0)

        # El chat del dueño de A, en el servidor (como lo deja su panel).
        c = sqlite3.connect(db_srv)
        c.execute("INSERT OR REPLACE INTO negocio_config (cliente_id, clave, valor) VALUES (?,?,?)",
                  (A, "alertas_tg_chat_id", json.dumps("777")))
        c.commit(); c.close()
        enviados = os.path.join(srv, "telegram_enviado.txt")

        def mandado(trozo):
            try:
                return trozo in open(enviados, encoding="utf-8").read()
            except OSError:
                return False

        check("la caja no tiene el bot del equipo", not core._equipo_tg_cfg()[0])
        check("un aviso al chat de su dueño sale por el servidor",
              core._tg_enviar("777", "aviso-al-duenio") and mandado("777|aviso-al-duenio"))
        check("a un chat que no es de ese negocio, NO",
              not core._tg_enviar("999", "spam") and not mandado("999|spam"))
        core._equipo_tg_push("aviso-al-equipo")
        check("un aviso al grupo del equipo sale por el servidor", mandado("EQUIPO|aviso-al-equipo"))
        core.notificar_evento("accion_dueno", "evento-de-la-caja", A, "detalle")
        time.sleep(1.5)
        check("y un evento lo rutea el servidor (le llega al dueño)",
              mandado("evento-de-la-caja"))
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
    print(u"  TODO BIEN: cada cosa llega a donde tiene que llegar, y solo ahi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
