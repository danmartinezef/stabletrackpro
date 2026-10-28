"""Un servidor de prueba en http://127.0.0.1:8124 con un NEGOCIO COMPLETO, para
recorrer la pagina y el programa tocando todo. Nada real: carpeta temporal,
claves de prueba, Telegram mudo.

    dueno_a / clave-dueno-A      (Negocio A: 2 locales, cajeros, tickets)
    dueno_b / clave-dueno-B      (Negocio B, de la cartera del Admin)
    admin_prueba / Clave-Admin-1
    SUPERADMIN / Clave-SA-de-prueba-1
"""
import json, os, shutil, sqlite3, subprocess, sys
from datetime import datetime, timedelta, timezone

RAIZ = sys.argv[1]
sys.path.insert(0, RAIZ)
import auditoria_servidor_y_caja as a

corral = os.path.join(os.environ.get("TEMP", "/tmp"), "st_mundo_de_prueba")
srv = os.path.join(corral, "servidor")
NUEVO = not os.path.isdir(srv)
if NUEVO:
    a._copiar(srv)
    out = subprocess.run([sys.executable, "-c", a._PREPARAR_SERVIDOR], cwd=srv,
                         env=a._entorno(srv), capture_output=True, text=True,
                         encoding="utf-8", timeout=300)
    ids = json.loads(out.stdout.strip().splitlines()[-1])
    json.dump(ids, open(os.path.join(corral, "ids.json"), "w"))

SEMBRAR = r'''
import json, os, sqlite3, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.getcwd())
import StableTrackPro as core
core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
core._tg_enviar = lambda *x, **k: True
core.notificar_evento = lambda *x, **k: None
core.notificar_evento_async = lambda *x, **k: None
ids = json.load(open(sys.argv[1]))
A, B, LA1, LA2, LB1 = ids["a"], ids["b"], ids["la1"], ids["la2"], ids["lb1"]
R = ids["carreras"]
# Las tablas que en el servidor de verdad crea el lector de carreras
_esq = sqlite3.connect(sys.argv[2])
_c = sqlite3.connect(core.DB_PATH)
for (sql,) in _esq.execute("SELECT sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"):
    try:
        _c.execute(sql.replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ", 1))
    except Exception:
        pass
_c.commit(); _c.close()
hecho = []
def paso(q, f):
    try:
        r = f(); hecho.append("OK  %s %s" % (q, "" if r is None else r))
    except Exception as e:
        hecho.append("MAL %s %r" % (q, e))

# El Admin, con el negocio B en su cartera
def _admin():
    vid = core.crear_vendedor("admin_prueba", "Clave-Admin-1", nombre="Admin", apellido="Prueba",
                              tipo="admin", porcentaje=0.5)
    c = sqlite3.connect(core.DB_PATH); c.execute("UPDATE clientes SET admin_id=? WHERE id=?", (vid, B))
    c.commit(); c.close(); return vid
paso("admin", _admin)
# Cajeros
paso("cajero A centro", lambda: core.crear_cajero(A, "Ana Centro", "Clave-Caj-1", local_id=LA1, usuario_login="ana_centro"))
paso("cajero A norte", lambda: core.crear_cajero(A, "Beto Norte", "Clave-Caj-2", local_id=LA2, usuario_login="beto_norte"))
paso("cajero B", lambda: core.crear_cajero(B, "Caro B", "Clave-Caj-3", local_id=LB1, usuario_login="caro_b"))

# Las carreras: con caballos y con hora. 1 y 2 ya corrieron (con resultado),
# 3 todavia no corre, 4 corrio sin resultado.
def _carreras():
    c = sqlite3.connect(core.DB_PATH)
    c.execute("""CREATE TABLE IF NOT EXISTS participantes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, id_carrera INTEGER NOT NULL,
        numero_caballo TEXT NOT NULL, nombre_caballo TEXT, jinete TEXT, entrenador TEXT,
        peso TEXT, retirado INTEGER NOT NULL DEFAULT 0, odds TEXT,
        UNIQUE(id_carrera, numero_caballo))""")
    ahora = datetime.now(timezone.utc)
    horas = {R[0]: ahora - timedelta(hours=3), R[1]: ahora - timedelta(hours=2),
             R[2]: ahora + timedelta(hours=2), R[3]: ahora - timedelta(minutes=40)}
    for cid, h in horas.items():
        c.execute("UPDATE carreras SET hora_utc=?, hora=? WHERE id=?",
                  (h.isoformat(), h.astimezone(core.ZONA_COLOMBIA).strftime("%I:%M %p"), cid))
        for i in range(1, 9):
            c.execute("INSERT INTO participantes (id_carrera,numero_caballo,nombre_caballo,retirado,odds) "
                      "VALUES (?,?,?,0,'5/1')", (cid, str(i), "Caballo %d" % i))
    for cid in (R[0], R[1]):
        c.execute("""INSERT OR REPLACE INTO pagos_carrera
            (id_carrera,ganador_num,ganador_nombre,segundo_num,tercero_num,cuarto_num,
             pago_win,pago_place,pago_show,exacta_nums,pago_exacta,trifecta_nums,pago_trifecta,
             superfecta_nums,pago_superfecta,fecha_resultado)
            VALUES (?,'1','Caballo 1','2','3','4',4.0,2.0,1.5,'1-2',12.0,'1-2-3',60.0,'1-2-3-4',300.0,?)""",
            (cid, ahora.isoformat()))
    c.commit(); c.close()
paso("carreras", _carreras)

# Tickets de todos los tipos y estados, en los tres locales
n = [0]
def vender(cid_cliente, lid, cajero, tipo, caballos, carrera, monto=2000, cpp=None, legs=None):
    n[0] += 1
    tid = core._max_ticket_id() + 1
    num = n[0]
    caja = "CAJ%03d" % lid
    t = {"id": tid, "codigo": "MP-%04d" % num, "pin": "%06d" % (700000 + num),
         "fecha": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
         "hipodromo": "Pista de Prueba", "carrera_id": R.index(carrera) + 1,
         "carrera_nombre": "#%d Carrera %d" % (R.index(carrera) + 1, R.index(carrera) + 1),
         "tipo": tipo, "caballos": [{"num": c, "nombre": "Caballo %s" % c} for c in caballos],
         "monto": monto, "premio": 0, "db_carrera_id": carrera, "cliente_id": cid_cliente,
         "total_apuesta": monto, "caja_id": caja, "num_caja": num, "caja_num": 1,
         "local_id": lid, "cajero_nombre": cajero, "caballos_por_puesto": cpp or {},
         "pick_legs": legs or []}
    core.save_ticket(t)
    return t["codigo"]
def _tickets():
    hechos = []
    for (cli, lid, caj) in ((A, LA1, "Ana Centro"), (A, LA2, "Beto Norte"), (B, LB1, "Caro B")):
        hechos.append(vender(cli, lid, caj, "Ganador", [1], R[0], 5000))       # gana
        hechos.append(vender(cli, lid, caj, "Ganador", [5], R[0], 3000))       # pierde
        hechos.append(vender(cli, lid, caj, "Place", [2], R[1], 2000))         # gana
        hechos.append(vender(cli, lid, caj, "Exacta", [1, 2], R[1], 2000,
                             cpp={"1": [1], "2": [2]}))                         # gana
        hechos.append(vender(cli, lid, caj, "Trifecta", [3, 1, 2], R[1], 1000,
                             cpp={"1": [3], "2": [1], "3": [2]}))               # pierde
        hechos.append(vender(cli, lid, caj, "Show", [4], R[2], 4000))          # pendiente
        hechos.append(vender(cli, lid, caj, "Ganador", [2], R[3], 1500))       # sin resultado
    return len(hechos)
paso("tickets", _tickets)
def _resolver():
    core._olvidar_resultados_cacheados(); core.HIPODROMOS = []
    core._resolver_tickets(core.load_tickets())
    c = sqlite3.connect(core.DB_PATH)
    r = dict(c.execute("SELECT resultado, COUNT(*) FROM tickets GROUP BY resultado").fetchall())
    # Uno anulado y uno cobrado por local
    for lid in (LA1, LA2, LB1):
        g = c.execute("SELECT id FROM tickets WHERE local_id=? AND resultado='ganador' ORDER BY id LIMIT 1", (lid,)).fetchone()
        p = c.execute("SELECT id FROM tickets WHERE local_id=? AND (resultado IS NULL OR resultado='' OR resultado='pendiente') ORDER BY id LIMIT 1", (lid,)).fetchone()
        if g: c.execute("UPDATE tickets SET cobrado=1 WHERE id=?", (g[0],))
        if p: c.execute("UPDATE tickets SET anulado=1 WHERE id=?", (p[0],))
    c.commit(); c.close(); return r
paso("resolver", _resolver)

# Plata, pedidos, soporte y cierres de caja
paso("pago reportado A", lambda: core.reportar_pago_stabletrack(A, 15000, medio_pago="Transferencia", local_id=LA1))
paso("pago registrado B", lambda: core.registrar_pago(B, 8000, nota="pago de prueba", medio_pago="Efectivo", local_id=LB1))
paso("pedido borrar ticket", lambda: core.crear_solicitud("borrar_ticket", A, "MP-0002", "lo vendi mal"))
paso("soporte", lambda: core.crear_mensaje_soporte(A, "dueño", "Hola, una pregunta de prueba"))
paso("cierre de caja", lambda: core.registrar_cuadre(A, LA1, "CAJ%03d" % LA1, 1, "Ana Centro",
                                                     50000, 48000, tickets=7, nota="faltaron 2000"))
print("\n".join(hecho))
'''
if NUEVO:
    r = subprocess.run([sys.executable, "-c", SEMBRAR, os.path.join(corral, "ids.json"),
                        r"C:/Users/valen05/AppData/Local/Temp/claude/C--Users-valen05-Desktop-stabletrack--claude-worktrees-stabletrakpro-schema-init-f42070/1b6fb9d6-9190-4b2d-8a14-8e0e56f5d97a/scratchpad/srvdb/servidor.db"], cwd=srv,
                       env=a._entorno(srv), capture_output=True, text=True, encoding="utf-8",
                       timeout=300)
    print("\n".join(l for l in r.stdout.splitlines() if l[:3] in ("OK ", "MAL")), flush=True)
    if r.returncode:
        print(r.stderr[-1500:], flush=True)

shutil.rmtree(os.path.join(srv, "mobile", "static"))
shutil.copytree(os.path.join(RAIZ, "mobile", "static"), os.path.join(srv, "mobile", "static"))
print("servidor de prueba en 8124", flush=True)
sys.exit(subprocess.call([sys.executable, "-c", a._ARRANCAR_SERVIDOR, "8124"], cwd=srv,
                         env=a._entorno(srv)))
