#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Eliminar un cajero y crear otro con el MISMO usuario, como lo hizo Danny.

Danny (27 oct 2026): "Cree otro usuario DEMOCAJ y le puse una clave y dice que
la clave es incorrecta". La caja (que habia perdido su llave al desinstalar)
guardaba una copia vieja del cajero, con la clave vieja, y la usaba sin
preguntarle al servidor. Y al eliminar, la pantalla del dueño seguia mostrando
al cajero: la copia que devolvia el servidor se mezclaba sin borrar nada.

Contra un servidor de prueba, en procesos separados como el programa real:

  1. la caja se activa y el cajero entra
  2. se desinstala: la llave se da de baja
  3. el dueño elimina al cajero: desaparece de SU pantalla en el momento, y
     sus tickets siguen en el historial
  4. el dueño crea otro con el mismo usuario y otra clave
  5. la caja, sin llave, ya no deja entrar con la copia vieja
  6. se activa de nuevo: el nuevo entra con SU clave, y la vieja no

Se corre:  python auditoria_cajero_borrado.py URL CODIGO_DEL_LOCAL CAJERO CLAVE DUENO CLAVE_DUENO
"""
import base64
import json
import os
import subprocess
import sys
import tempfile

_AQUI = os.path.dirname(os.path.abspath(__file__))

CAJA = r'''
import os, sys, json
raiz, carpeta, url, paso = sys.argv[1:5]
os.environ["APPDATA"] = os.path.join(carpeta, "appdata")
sys.path.insert(0, raiz); os.chdir(carpeta)
import StableTrackPro as c
c.DB_PATH = os.path.join(carpeta, "stabletrack.db")
c._SUPERADMIN_FLAGS = os.path.join(carpeta, "f.json"); c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(carpeta, "f2.json")
out = {}
if paso == "activar":
    c._guardar_config({"servidor_central": url})
    r = c.activar_contra_central(sys.argv[5]); out["ok"] = bool(r and r[0])
elif paso == "entrar":
    if len(sys.argv) < 8:
        c.refrescar_mi_cliente()                   # lo que hace el arranque
    u, p = sys.argv[5], sys.argv[6]
    out["servidor_cajero"] = c.entrar_cajero_en_servidor(u, p)[0]   # lo que hace la pantalla
    if out["servidor_cajero"] == "sin_llave":                         # equipo sin caja: la abre el cajero
        out["servidor_cajero"] = c.abrir_caja_como_cajero(u, p)[0]
    if out["servidor_cajero"] == "no":
        out["ok"] = False
        print("RES", json.dumps(out), flush=True); os._exit(0)
    out["en_la_copia_de_la_caja"] = bool(c._es_cajero_local(u))
    r = c.autenticar_cajero_db(u, p) if out["en_la_copia_de_la_caja"] else None
    out["ok"] = bool(r and r.get("rol") == "cajero")
    if not out["en_la_copia_de_la_caja"]:
        est, dat = c.entrar_en_central(u, p)          # lo que hace la pantalla de entrada
        out["servidor_dice"] = dat if isinstance(dat, str) else est
elif paso == "desinstalar":
    import urllib.request
    llave = c._cargar_config().get("servidor_central_token")
    req = urllib.request.Request(url + "/api/caja/desinstalado", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + llave})
    urllib.request.urlopen(req, timeout=20).read(); out["ok"] = True
print("RES", json.dumps(out), flush=True); os._exit(0)
'''

DUENO = r'''
import os, sys, json, tempfile, sqlite3
raiz, url, tok, cid, paso = sys.argv[1:6]
d = tempfile.mkdtemp(); os.environ["APPDATA"] = d
sys.path.insert(0, raiz); os.chdir(d)
import StableTrackPro as c
c.DB_PATH = os.path.join(d, "stabletrack.db")
c._SUPERADMIN_FLAGS = os.path.join(d, "f.json"); c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(d, "f2.json")
c.init_db(); c._guardar_config({"servidor_central": url})
c._SESION_CENTRAL.activa = True; c._SESION_CENTRAL.token = tok; c._SESION_CENTRAL.cliente_id = int(cid)
c.usar_espejo_del_servidor()
cid = int(cid); out = {}
if paso == "eliminar":
    login = [l for l, x in c.listar_cajeros(cid).items() if (x.get("usuario_login") or "").lower() == sys.argv[6].lower()]
    out["estaba"] = bool(login)
    out["ok"] = bool(login) and c.eliminar_cajero_db(cid, login[0])
    out["sigue_en_su_pantalla"] = any((x.get("usuario_login") or "").lower() == sys.argv[6].lower()
                                      for x in c.listar_cajeros(cid).values())
elif paso == "crear":
    r = c.crear_cajero(cid, "Cajero otra vez", sys.argv[7], local_id=int(sys.argv[8]), usuario_login=sys.argv[6])
    out["ok"] = bool(r and r[0]); out["motivo"] = r
print("RES", json.dumps(out), flush=True); os._exit(0)
'''


def correr(codigo, *args):
    r = subprocess.run([sys.executable, "-c", codigo, _AQUI] + [str(a) for a in args],
                       capture_output=True, text=True, timeout=240,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    for l in (r.stdout or "").splitlines():
        if l.startswith("RES "):
            return json.loads(l[4:])
    return {"error": ((r.stderr or "") + (r.stdout or ""))[-500:]}


def main():
    import urllib.request
    url, codigo, cajero, clave, dueno, clave_dueno = sys.argv[1:7]
    nueva = clave + "-Otra9"
    print("\nELIMINAR UN CAJERO Y CREAR OTRO CON EL MISMO USUARIO")
    print("=" * 62)
    fallos = 0

    def ver(que, ok, det=""):
        nonlocal fallos
        fallos += ok is not True
        print("   [%s]  %s%s" % ("ok" if ok is True else "MAL", que, "" if ok is True else "  -- %s" % det))

    def login(u, p):
        with urllib.request.urlopen(urllib.request.Request(url + "/api/auth/login",
                json.dumps({"usuario": u, "password": p}).encode(), {"Content-Type": "application/json"}),
                timeout=20) as r:
            return json.loads(r.read())

    def tickets(tok):
        with urllib.request.urlopen(urllib.request.Request(url + "/api/dueno/historial?limite=5000",
                headers={"Authorization": "Bearer " + tok}), timeout=30) as r:
            d = json.loads(r.read())
        return len(d if isinstance(d, list) else d.get("tickets") or [])

    caja = tempfile.mkdtemp(prefix="st_borrado_")
    os.makedirs(os.path.join(caja, "appdata"))
    open(os.path.join(caja, "stabletrack.db"), "wb").close()
    r = correr(CAJA, caja, url, "activar", codigo); ver("1. la caja se activa", r.get("ok") is True, r)
    r = correr(CAJA, caja, url, "entrar", cajero, clave); ver("1. el cajero entra", r.get("ok") is True, r)
    lid = None
    import sqlite3
    with sqlite3.connect(os.path.join(caja, "stabletrack.db")) as con:
        f = con.execute("SELECT local_id FROM cajeros WHERE usuario_login=? COLLATE NOCASE", (cajero,)).fetchone()
        lid = f[0] if f else None
    r = correr(CAJA, caja, url, "desinstalar"); ver("2. se desinstala (la llave se da de baja)", r.get("ok") is True, r)

    tok = login(dueno, clave_dueno)["token"]
    cuerpo = tok.split(".")[1]; cuerpo += "=" * (-len(cuerpo) % 4)
    cid = json.loads(base64.urlsafe_b64decode(cuerpo))["cliente_id"]
    antes = tickets(tok)
    r = correr(DUENO, url, tok, cid, "eliminar", cajero)
    ver("3. el dueño elimina al cajero", r.get("ok") is True, r)
    ver("3. y desaparece de su pantalla EN EL MOMENTO", r.get("sigue_en_su_pantalla") is False, r)
    ver("3. sus tickets siguen en el historial", tickets(tok) == antes, "antes %d, despues %d" % (antes, tickets(tok)))
    r = correr(DUENO, url, tok, cid, "crear", cajero, nueva, lid)
    ver("4. el dueño crea otro con el mismo usuario y otra clave", r.get("ok") is True, r)

    r = correr(CAJA, caja, url, "entrar", cajero, clave)
    ver("5. la caja sin llave ya NO deja entrar con la clave vieja", r.get("ok") is False, r)
    r = correr(CAJA, caja, url, "entrar", cajero, nueva)
    ver("5. con la clave nueva el cajero vuelve a abrir la caja, sin codigo", r.get("ok") is True, r)
    r = correr(CAJA, caja, url, "activar", codigo); ver("6. se activa de nuevo", r.get("ok") is True, r)
    r = correr(CAJA, caja, url, "entrar", cajero, nueva); ver("6. el cajero nuevo entra con SU clave", r.get("ok") is True, r)
    r = correr(CAJA, caja, url, "entrar", cajero, clave); ver("6. con la clave vieja ya no", r.get("ok") is False, r)
    # 7. Con la caja ACTIVADA y su copia sin refrescar, el dueño vuelve a recrear al
    #    cajero con otra clave: decide el servidor, no la copia.
    tercera = clave + "-Tres3"
    correr(DUENO, url, tok, cid, "eliminar", cajero)
    r = correr(DUENO, url, tok, cid, "crear", cajero, tercera, lid)
    ver("7. el dueño lo recrea otra vez, con la caja activada", r.get("ok") is True, r)
    r = correr(CAJA, caja, url, "entrar", cajero, tercera, "sin-refrescar")
    ver("7. sin refrescar la copia, entra con la clave NUEVA (decide el servidor)", r.get("ok") is True, r)
    r = correr(CAJA, caja, url, "entrar", cajero, nueva, "sin-refrescar")
    ver("7. y con la anterior ya no, aunque la copia la tuviera", r.get("ok") is False, r)
    print("=" * 62)
    print("Todo bien." if not fallos else "%d MAL." % fallos)
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
