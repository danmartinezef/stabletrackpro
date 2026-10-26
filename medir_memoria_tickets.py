#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""¿Cuanta memoria y disco gasta el servidor con N tickets guardados?

Danny (26 oct 2026): "necesito que midas con un numero determinado de tickets
cuanto va a consumir de la memoria".

COMO SE MIDE. Con el servidor DE VERDAD (mobile/server.py) arrancado en otro
proceso, en una carpeta temporal, con su propia base: nada toca la base de
Danny ni el VPS. Se llena con N tickets copiados de 277 tickets reales (mismo
tamaño, mismos tipos de jugada), repartidos en 50 negocios de 3 locales y en
un año de fechas. Despues se le piden las pantallas que leen tickets, como lo
haria el telefono, y se mira la memoria del proceso cada 10 ms mientras
contesta: se anota el PICO, que es lo que de verdad puede tumbar la maquina.

Se corre:   python medir_memoria_tickets.py [N1 N2 ...]
            (por defecto 10000 100000 1000000)
"""

import json
import os
import random
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

_AQUI = os.path.dirname(os.path.abspath(__file__))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

NEGOCIOS, LOCALES = 50, 3
CLAVE_SA, CLAVE_DUENO = "Clave-SA-medicion-1", "clave-dueno-medicion"


def _molde():
    """Los tickets reales que haya, para copiar su forma."""
    for nombre in ("stabletrack.db", "ANTES_DE_CERO_20261023_232958.db"):
        for base in (_AQUI, os.path.dirname(os.path.dirname(os.path.dirname(_AQUI)))):
            ruta = os.path.join(base, nombre)
            if os.path.exists(ruta):
                c = sqlite3.connect("file:%s?mode=ro" % ruta, uri=True)
                c.row_factory = sqlite3.Row
                try:
                    filas = [dict(r) for r in c.execute("SELECT * FROM tickets")]
                except sqlite3.Error:
                    filas = []
                c.close()
                if filas:
                    return filas, ruta
    raise SystemExit("No encontre tickets reales para usar de molde.")


def memoria_de(pid):
    """Memoria residente del proceso, en bytes (Windows o Linux)."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        h = ctypes.windll.kernel32.OpenProcess(0x0410, False, pid)
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
        ctypes.windll.kernel32.CloseHandle(h)
        return pmc.WorkingSetSize
    with open("/proc/%d/status" % pid) as f:
        for linea in f:
            if linea.startswith("VmRSS:"):
                return int(linea.split()[1]) * 1024
    return 0


def _puerto_libre():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def _copiar(destino):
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


_PREPARAR = r'''
import json, os, sys
sys.path.insert(0, os.getcwd())
import StableTrackPro as core
core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
core.init_db()
import sqlite3
c = sqlite3.connect(core.DB_PATH)
for t in ("tickets", "locales", "cajeros", "codigos_activacion", "clientes"):
    c.execute("DELETE FROM " + t)
c.commit(); c.close()
negocios = []
for i in range(%(NEG)d):
    cid = core.crear_cliente("dueno%%d" %% i, "%(CD)s", "Negocio %%d" %% i, nombre="N", contacto="+57")
    locs = [core.crear_local(cid, "Local %%d" %% j, encargado="x", telefono="+57", porcentaje=0.5)
            for j in range(%(LOC)d)]
    negocios.append([cid, locs])
f = core._leer_flags(); f["password"] = core._hash_password("%(SA)s"); core._guardar_flags(f)
print(json.dumps({"negocios": negocios, "db": core.DB_PATH}))
''' % {"NEG": NEGOCIOS, "LOC": LOCALES, "CD": CLAVE_DUENO, "SA": CLAVE_SA}

_ARRANCAR = r'''
import os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "mobile"))
sys.path.insert(0, os.getcwd())
import uvicorn, server
server.core._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags_de_mentira.json")
server.core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_de_mentira_espejo.json")
server._refrescar_cartelera_siempre = lambda: None     # sin TVG: solo se mide lo de tickets
# El PID DE ESTE proceso: en Windows el python del .venv es un lanzador que
# arranca otro, y midiendo el del lanzador salian 3 MB que no son nada.
open("pid_servidor.txt", "w").write(str(os.getpid()))
uvicorn.run(server.app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
'''


def _llenar(db, negocios, n, molde):
    """N tickets con la forma de los reales, en un año de fechas."""
    cols = [k for k in molde[0].keys() if k != "id"]
    hoy = datetime.now()
    rnd = random.Random(7)
    filas = []
    por_caja = {}
    for i in range(n):
        cid, locs = negocios[i % len(negocios)]
        lid = locs[(i // len(negocios)) % len(locs)]
        caja = "C%d-%d" % (cid, lid)
        por_caja[caja] = por_caja.get(caja, 0) + 1
        t = dict(rnd.choice(molde))
        # Los de HOY tambien existen: es lo que mas se mira.
        dias = 0 if i % 20 == 0 else rnd.randint(0, 364)
        t.update({"codigo": "%s-%06d" % (caja, por_caja[caja]), "cliente_id": cid,
                  "local_id": lid, "caja_id": caja, "num_caja": por_caja[caja],
                  "pin": "%04d" % rnd.randint(0, 9999),
                  "fecha": (hoy - timedelta(days=dias, seconds=rnd.randint(0, 40000)))
                  .strftime("%Y-%m-%d %H:%M:%S")})
        filas.append([t.get(k) for k in cols])
        if len(filas) == 50000:
            _volcar(db, cols, filas); filas = []
    if filas:
        _volcar(db, cols, filas)


def _volcar(db, cols, filas):
    c = sqlite3.connect(db)
    c.executemany("INSERT INTO tickets (%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),
                  filas)
    c.commit(); c.close()


def medir(n, molde):
    corral = tempfile.mkdtemp(prefix="st_memoria_")
    srv = os.path.join(corral, "servidor")
    _copiar(srv)
    proc = None
    try:
        out = subprocess.run([sys.executable, "-c", _PREPARAR], cwd=srv, env=_entorno(srv),
                             capture_output=True, text=True, encoding="utf-8", timeout=300)
        info = json.loads(out.stdout.strip().splitlines()[-1])
        negocios, db = info["negocios"], info["db"]
        t0 = time.time()
        _llenar(db, negocios, n, molde)
        llenado = time.time() - t0
        disco = os.path.getsize(db)

        puerto = _puerto_libre()
        url = "http://127.0.0.1:%d" % puerto
        proc = subprocess.Popen([sys.executable, "-c", _ARRANCAR, str(puerto)], cwd=srv,
                                env=_entorno(srv), stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        for _ in range(240):
            try:
                urllib.request.urlopen(url + "/api/version", timeout=2); break
            except Exception:
                time.sleep(0.5)
        pid = int(open(os.path.join(srv, "pid_servidor.txt")).read())

        def http(ruta, cuerpo=None, token=None):
            datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
            r = urllib.request.Request(url + ruta, data=datos,
                                       method="GET" if cuerpo is None else "POST")
            r.add_header("Content-Type", "application/json")
            if token:
                r.add_header("Authorization", "Bearer " + token)
            try:
                with urllib.request.urlopen(r, timeout=600) as resp:
                    return resp.status, resp.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()

        cid = negocios[0][0]
        tok_d = json.loads(http("/api/auth/login", {"usuario": "dueno0",
                                                    "password": CLAVE_DUENO})[1]).get("token")
        tok_sa = json.loads(http("/api/auth/login", {"usuario": "SUPERADMIN",
                                                     "password": CLAVE_SA})[1]).get("token")
        time.sleep(2)
        base = memoria_de(pid)
        hoy = datetime.now().strftime("%Y-%m-%d")
        hace30 = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        pruebas = [
            ("Dueño: resumen de hoy", "/api/dueno/resumen", None, tok_d),
            ("Dueño: historial", "/api/dueno/historial", None, tok_d),
            ("Dueño: cierres del mes", "/api/dueno/cierres?dias=0&desde=%s&hasta=%s"
             % (hace30, hoy), None, tok_d),
            ("Superadmin: resumen", "/api/superadmin/resumen", None, tok_sa),
            ("Superadmin: clientes", "/api/superadmin/clientes", None, tok_sa),
            ("Superadmin: tickets de un cliente", "/api/superadmin/clientes/%d/tickets" % cid,
             None, tok_sa),
            ("Superadmin: buscar un ticket", "/api/superadmin/clientes/%d/tickets?buscar=zz"
             % cid, None, tok_sa),
        ]
        resultados = []
        for nombre, ruta, cuerpo, tok in pruebas:
            pico = [memoria_de(pid)]
            listo = threading.Event()

            def vigilar():
                while not listo.is_set():
                    pico[0] = max(pico[0], memoria_de(pid))
                    time.sleep(0.01)
            hilo = threading.Thread(target=vigilar); hilo.start()
            t = time.time()
            st, cuerpo_resp = http(ruta, cuerpo, tok)
            seg = time.time() - t
            listo.set(); hilo.join()
            resultados.append((nombre, st, seg, pico[0], len(cuerpo_resp)))
        return {"n": n, "disco": disco, "llenado": llenado, "base": base,
                "por_negocio": n // NEGOCIOS, "resultados": resultados,
                "final": memoria_de(pid)}
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except Exception:
                proc.kill()
        shutil.rmtree(corral, ignore_errors=True)


def mb(b):
    return "%.0f MB" % (b / 1048576.0)


def main():
    ns = [int(x) for x in sys.argv[1:]] or [10000, 100000, 1000000]
    molde, de_donde = _molde()
    print(u"\nMEMORIA DEL SERVIDOR SEGUN LOS TICKETS GUARDADOS")
    print(u"Molde: %d tickets reales (%s)" % (len(molde), os.path.basename(de_donde)))
    print(u"%d negocios de %d locales; un año de fechas.\n" % (NEGOCIOS, LOCALES))
    for n in ns:
        r = medir(n, molde)
        print(u"=" * 78)
        print(u"%s tickets en total (%s por negocio)  ·  base: %s en disco"
              % (format(r["n"], ",").replace(",", "."), format(r["por_negocio"], ",")
                 .replace(",", "."), mb(r["disco"])))
        print(u"servidor en reposo: %s" % mb(r["base"]))
        for nombre, st, seg, pico, tam in r["resultados"]:
            print(u"   %-36s %5.2f s   pico %7s   (%s)%s"
                  % (nombre, seg, mb(pico), mb(tam) if tam > 1048576 else "%d KB" % (tam // 1024),
                     "" if st == 200 else "   [respondio %d]" % st))
        print(u"   al final queda en %s" % mb(r["final"]))
        sys.stdout.flush()


if __name__ == "__main__":
    main()
