#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""El cajero abre la caja con SU usuario y SU clave, sin codigo; cada cajero en
UN equipo; y el local no pasa de su cupo de cajeros.

Danny (27 oct 2026): "solo sea codigo de activacion para dueño, el crea los
perfiles de cajeros del local y ya le deberia poder abrir con la clave que les
puso" ... "Cada cajero puede abrir en un solo equipo a la vez ... si intenta
crear un 4to, el sistema le dice que ya consumio su cupo de cajeros". El cupo
lo pone el Admin o el Superadmin al crear el local.

Contra un servidor de prueba, cada computador con su base y su identidad, y
cada paso en su propio proceso:

  1. en un computador nuevo, el cajero entra con su clave: queda como caja
  2. el mismo computador vuelve a entrar
  3. el cajero se pasa a OTRO computador: entra, y el primero deja de ser su caja
  4. el dueño completa el cupo del local; uno mas se rechaza diciendo el cupo
  5. cada cajero nuevo entra en su propio computador
  6. con la clave mala no entra, y el computador no queda como caja
  7. el dueño en un computador nuevo no se toma por cajero

Se corre:  python auditoria_cajero_sin_codigo.py URL CAJERO CLAVE DUENO CLAVE_DUENO
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

_AQUI = os.path.dirname(os.path.abspath(__file__))

PC = r'''
import os, sys, json
raiz, carpeta, url, equipo, u, p = sys.argv[1:7]
os.environ["APPDATA"] = os.path.join(carpeta, "appdata")
sys.path.insert(0, raiz); os.chdir(carpeta)
import StableTrackPro as c
c.DB_PATH = os.path.join(carpeta, "stabletrack.db")
c._SUPERADMIN_FLAGS = os.path.join(carpeta, "f.json"); c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(carpeta, "f2.json")
c._device_id = lambda: equipo
c._guardar_config({"servidor_central": url})
c.refrescar_mi_cliente()                            # el arranque
out = {"era_caja": str(c._cargar_config().get("servidor_central_token") or "").startswith("caja-")}
if u:
    est, mot = c.entrar_cajero_en_servidor(u, p)    # lo mismo que la pantalla de entrada
    if est == "sin_llave":
        est, mot = c.abrir_caja_como_cajero(u, p)
    out.update(estado=est, motivo=mot)
    if est != "no":
        r = c.autenticar_cajero_db(u, p) if c._es_cajero_local(u) else None
        out["entra"] = bool(r and r.get("rol") == "cajero")
    else:
        out["entra"] = False
out["es_caja"] = str(c._cargar_config().get("servidor_central_token") or "").startswith("caja-")
print("RES", json.dumps(out), flush=True); os._exit(0)
'''

CREAR = r'''
import os, sys, json, tempfile
raiz, url, tok, cid, lid, usuario, clave = sys.argv[1:8]
d = tempfile.mkdtemp(); os.environ["APPDATA"] = d
sys.path.insert(0, raiz); os.chdir(d)
import StableTrackPro as c
c.DB_PATH = os.path.join(d, "stabletrack.db")
c._SUPERADMIN_FLAGS = os.path.join(d, "f.json"); c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(d, "f2.json")
c.init_db(); c._guardar_config({"servidor_central": url})
c._SESION_CENTRAL.activa = True; c._SESION_CENTRAL.token = tok
r = c.crear_cajero(int(cid), "Cajero " + usuario, clave, local_id=int(lid), usuario_login=usuario)
print("RES", json.dumps({"ok": bool(r and r[0]), "motivo": (r or [None, ""])[1]}), flush=True); os._exit(0)
'''


def correr(codigo, *args):
    r = subprocess.run([sys.executable, "-c", codigo, _AQUI] + [str(a) for a in args],
                       capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    for l in (r.stdout or "").splitlines():
        if l.startswith("RES "):
            return json.loads(l[4:])
    return {"error": ((r.stderr or "") + (r.stdout or ""))[-500:]}


def main():
    url, cajero, clave, dueno, clave_dueno = sys.argv[1:6]
    print("\nEL CAJERO ABRE LA CAJA CON SU CLAVE, SIN CODIGO")
    print("=" * 62)
    fallos = 0

    def ver(que, ok, det=""):
        nonlocal fallos
        fallos += ok is not True
        print("   [%s]  %s%s" % ("ok" if ok is True else "MAL", que, "" if ok is True else "  -- %s" % det))

    base = tempfile.mkdtemp(prefix="st_sin_codigo_")
    m = "aud-%d-" % os.getpid()

    def pc(n, u="", p=""):
        carpeta = os.path.join(base, "pc%s" % n)
        os.makedirs(os.path.join(carpeta, "appdata"), exist_ok=True)
        return correr(PC, carpeta, url, m + str(n), u, p)

    r = pc(1, cajero, clave)
    ver("1. computador nuevo: el cajero entra con su clave, sin codigo", r.get("entra") is True, r)
    ver("1. y ese computador queda como caja", r.get("es_caja") is True, r)
    ver("2. el mismo computador vuelve a entrar", pc(1, cajero, clave).get("entra") is True)
    r = pc(2, cajero, clave)
    ver("3. el cajero se pasa a otro computador y entra", r.get("entra") is True, r)
    r = pc(1)
    ver("3. el primero deja de ser su caja", r.get("era_caja") is False, r)

    # 4. el dueño completa el cupo del local
    with urllib.request.urlopen(urllib.request.Request(url + "/api/auth/login",
            json.dumps({"usuario": dueno, "password": clave_dueno}).encode(),
            {"Content-Type": "application/json"}), timeout=20) as x:
        tok = json.loads(x.read())["token"]
    cuerpo = tok.split(".")[1]; cuerpo += "=" * (-len(cuerpo) % 4)
    cid = json.loads(base64.urlsafe_b64decode(cuerpo))["cliente_id"]
    import sqlite3
    with sqlite3.connect(os.path.join(base, "pc2", "stabletrack.db")) as con:
        lid = con.execute("SELECT local_id FROM cajeros WHERE usuario_login=? COLLATE NOCASE",
                          (cajero,)).fetchone()[0]
        cupo = con.execute("SELECT limite_cajeros FROM locales WHERE id=?", (lid,)).fetchone()[0]
        ya = con.execute("SELECT COUNT(*) FROM cajeros WHERE local_id=?", (lid,)).fetchone()[0]
    nuevos = []
    for i in range(int(cupo) - int(ya)):
        u = "%scaj%d" % (m.replace("-", ""), i)
        r = correr(CREAR, url, tok, cid, lid, u, "Clave-%d" % i)
        ver("4. el dueño crea el cajero %d de %d" % (ya + i + 1, cupo), r.get("ok") is True, r)
        nuevos.append((u, "Clave-%d" % i))
    r = correr(CREAR, url, tok, cid, lid, m.replace("-", "") + "extra", "Clave-x")
    ver("4. uno mas del cupo (%d) se rechaza" % cupo, r.get("ok") is False and "cupo" in (r.get("motivo") or ""), r)
    print("        dice: %s" % r.get("motivo"))

    for i, (u, p) in enumerate(nuevos):
        r = pc(10 + i, u, p)
        ver("5. el cajero %s entra en su propio computador" % u, r.get("entra") is True, r)

    r = pc(20, cajero, clave + "-mala")
    ver("6. con la clave mala no entra", r.get("entra") is False, r)
    ver("6. y el computador no queda como caja", r.get("es_caja") is False, r)
    r = pc(21, dueno, clave_dueno)
    ver("7. el dueño en un computador nuevo no se toma por cajero",
        r.get("estado") == "no_es_cajero" and r.get("es_caja") is False, r)
    print("=" * 62)
    print("Todo bien." if not fallos else "%d MAL." % fallos)
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
