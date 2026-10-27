#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Una caja RECIEN INSTALADA, contra un servidor: activar y que el cajero entre.

Danny (27 oct 2026): "a los cajeros la contraseña se las crea es el Dueño cuando
lo crea... dice que la contraseña es incorrecta". La caja se activaba sobre una
base SIN TABLAS (init_db corria despues de entrar) y la copia del cliente, los
locales y los cajeros no se guardaba; y la funcion que trae los cajeros nuevos
no la llamaba nadie. Ninguna auditoria lo vio porque todas corrian sobre una
base que ya tenia tablas.

Cada paso en su propio proceso, como el programa de verdad (abrir, cerrar,
volver a abrir), con una base que empieza en 0 bytes:

  1. se activa con el codigo del local
  2. un cajero que ya existia entra con su usuario y su clave
  3. el dueño crea un cajero nuevo en el servidor
  4. se vuelve a abrir la caja y el cajero nuevo entra

Necesita un servidor de prueba (por defecto http://127.0.0.1:8124, el de
mundo_de_prueba) con el negocio, el codigo, el cajero y el dueño que se pasan.

Se corre:   python auditoria_caja_nueva.py URL CODIGO CAJERO CLAVE DUENO CLAVE_DUENO
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request

_AQUI = os.path.dirname(os.path.abspath(__file__))

PASO = r'''
import os, sys, json
raiz, carpeta, url, paso = sys.argv[1:5]
os.environ["APPDATA"] = os.path.join(carpeta, "appdata")
sys.path.insert(0, raiz); os.chdir(carpeta)
import StableTrackPro as c
c.DB_PATH = os.path.join(carpeta, "stabletrack.db")       # la base de ESTA caja
c._SUPERADMIN_FLAGS = os.path.join(carpeta, "flags.json")
c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(carpeta, "flags_espejo.json")
if paso == "activar":
    c._guardar_config({"servidor_central": url})
    r = c.activar_contra_central(sys.argv[5])
    print("RES", json.dumps(bool(r and r[0])), flush=True)
elif paso == "entrar":
    c.refrescar_mi_cliente()                               # lo que hace el arranque
    u = c.autenticar_cajero_db(sys.argv[5], sys.argv[6]) if c._es_cajero_local(sys.argv[5]) else None
    print("RES", json.dumps(bool(u and u.get("rol") == "cajero")), flush=True)
os._exit(0)
'''


def paso(carpeta, url, *args):
    r = subprocess.run([sys.executable, "-c", PASO, _AQUI, carpeta, url] + list(args),
                       capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    for l in (r.stdout or "").splitlines():
        if l.startswith("RES "):
            return json.loads(l[4:])
    return "error: " + (r.stderr or "")[-400:]


def _cliente_del_token(token):
    """El cliente_id va dentro de la sesion del dueño (un JWT: se lee sin firmar)."""
    import base64
    cuerpo = token.split(".")[1]
    cuerpo += "=" * (-len(cuerpo) % 4)
    return json.loads(base64.urlsafe_b64decode(cuerpo)).get("cliente_id") or 0


def main():
    url, codigo, cajero, clave, dueno, clave_dueno = sys.argv[1:7]
    print("\nUNA CAJA RECIEN INSTALADA")
    print("=" * 62)
    carpeta = tempfile.mkdtemp(prefix="st_caja_nueva_")
    os.makedirs(os.path.join(carpeta, "appdata"))
    open(os.path.join(carpeta, "stabletrack.db"), "wb").close()   # 0 bytes, como la de Danny
    fallos = 0

    def ver(que, ok, det=""):
        nonlocal fallos
        fallos += ok is not True
        print("   [%s]  %s%s" % ("ok" if ok is True else "MAL", que, "" if ok is True else "  -- %s" % (det or ok)))

    ver("se activa con el codigo del local", paso(carpeta, url, "activar", codigo))
    ver("el cajero que ya existia entra con su usuario y su clave",
        paso(carpeta, url, "entrar", cajero, clave))

    # El dueño crea un cajero nuevo, como lo haria desde su panel.
    def pedir(ruta, cuerpo, token=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["Authorization"] = "Bearer " + token
        with urllib.request.urlopen(urllib.request.Request(url + ruta, json.dumps(cuerpo).encode(), h),
                                    timeout=20) as r:
            return json.loads(r.read())
    tok = pedir("/api/auth/login", {"usuario": dueno, "password": clave_dueno})["token"]
    nuevo = "cajero_nuevo_%d" % os.getpid()
    _CREAR = r"""
import os, sys, json
sys.path.insert(0, sys.argv[1]); os.environ["APPDATA"] = sys.argv[2]
import StableTrackPro as c
c._guardar_config({"servidor_central": sys.argv[3]})
c._SESION_CENTRAL.activa = True; c._SESION_CENTRAL.token = sys.argv[4]
lid = int(sys.argv[6])
r = c.crear_cajero(int(sys.argv[5]), "Cajero Nuevo", "Clave-Nueva-1", local_id=lid, usuario_login=sys.argv[7])
print("RES", json.dumps(bool(r and r[0])), flush=True)
print("MOTIVO", r, flush=True)
os._exit(0)
"""
    yo = pedir("/api/auth/login", {"usuario": dueno, "password": clave_dueno})
    copia = json.loads(urllib.request.urlopen(urllib.request.Request(
        url + "/api/dueno/locales", headers={"Authorization": "Bearer " + tok}), timeout=20).read())
    locales = copia if isinstance(copia, list) else copia.get("locales") or []
    lid = (locales[0].get("id") if locales else 0)
    r = subprocess.run([sys.executable, "-c", _CREAR, _AQUI, tempfile.mkdtemp(), url, tok,
                        str(_cliente_del_token(tok)), str(lid), nuevo],
                       capture_output=True, text=True, timeout=120, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    creado = any(l == "RES true" for l in (r.stdout or "").splitlines())
    ver("el dueño crea un cajero nuevo", creado, ((r.stdout or "") + (r.stderr or ""))[-400:])
    ver("se vuelve a abrir la caja y el cajero NUEVO entra",
        paso(carpeta, url, "entrar", nuevo, "Clave-Nueva-1"))
    print("=" * 62)
    print("Todo bien." if not fallos else "%d MAL." % fallos)
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
