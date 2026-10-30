# -*- coding: utf-8 -*-
"""La pagina de Fuentes: solo entra el Superadmin, con SU clave.

POR QUE EXISTE. Danny (30 oct 2026): "el usuario y clave para entrar a arreglar
ahi debe ser la misma de SUPERADMIN". Detras de esa pagina esta la pantalla del
navegador del servidor -o sea la sesion de las fuentes-, asi que la puerta tiene
que aguantar.

Se corre:   python pruebas_pagina_fuentes.py
"""
import importlib.util as iu
import os
import shutil
import sys
import tempfile

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)
sys.path.insert(0, os.path.join(_AQUI, "mobile"))

spec = iu.spec_from_file_location("STP", os.path.join(_AQUI, "StableTrackPro.py"))
core = iu.module_from_spec(spec)
sys.modules["StableTrackPro"] = core
spec.loader.exec_module(core)

_DIR = tempfile.mkdtemp(prefix="fue_")
core.DB_PATH = os.path.join(_DIR, "stabletrack.db")
core.init_db()
# LAS CLAVES DE LA PRUEBA LAS PONE LA PRUEBA. La del superadmin no vive en la
# base sino en un archivo de banderas, en dos copias: se desvian las dos ANTES
# de escribir, para no leer ni tocar la de verdad.
core._SUPERADMIN_FLAGS = os.path.join(_DIR, "flags.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_DIR, "flags_espejo.json")
CLAVE = "clave_de_la_prueba_0001"
core._set_superadmin_password(CLAVE)
USUARIO = core.usuario_superadmin()

import server as srv                                        # noqa: E402
srv.core.DB_PATH = core.DB_PATH
from fastapi.testclient import TestClient                   # noqa: E402

mal = 0


def cliente():
    """Un cliente que habla HTTPS, como el servidor de verdad.

    La cookie de la puerta es `Secure`, asi que por http NO viaja: con
    TestClient(app) a secas la prueba decia que el programa no reconocia su
    propia cookie, cuando lo que pasaba es que nunca la recibia.
    """
    return TestClient(srv.app, base_url="https://testserver")


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


print("")
print("1) SIN ENTRAR, no se ve nada")
CL = cliente()
r = CL.get("/fuentes")
ver("la pagina pide entrar (%s)" % r.status_code, r.status_code == 401)
ver("y muestra el formulario, no un error feo",
    "SUPERADMIN" in r.text and "Contrase" in r.text)
ver("el estado NO se da sin entrar (%s)" % CL.get("/fuentes/estado").status_code,
    CL.get("/fuentes/estado").status_code == 401)
ver("y la pantalla tampoco se autoriza (%s)" % CL.get("/fuentes/autorizado").status_code,
    CL.get("/fuentes/autorizado").status_code == 401)

print("")
print("2) CON LA CLAVE EQUIVOCADA, tampoco")
for usr, cl, que in ((USUARIO, "otra_cosa", "clave mala"),
                     ("OTRO", CLAVE, "usuario que no es el superadmin"),
                     ("", "", "los dos vacios")):
    c = cliente()
    r = c.post("/fuentes/entrar", data={"usuario": usr, "clave": cl})
    entro = c.get("/fuentes").status_code == 200
    ver("%-34s -> rechazado" % que, r.status_code == 401 and not entro)
r = cliente().post("/fuentes/entrar", data={"usuario": USUARIO, "clave": "x"})
_t = r.text.lower()
ver("no dice CUAL de los dos esta mal",
    "incorrectos" in _t and "usuario incorrecto" not in _t
    and "contrase&ntilde;a incorrecta" not in _t and "clave incorrecta" not in _t,
    "decirlo regala la mitad: habla de los dos a la vez")

print("")
print("3) CON EL USUARIO Y LA CLAVE DEL SUPERADMIN, entra")
CL = cliente()
r = CL.post("/fuentes/entrar", data={"usuario": USUARIO, "clave": CLAVE},
            follow_redirects=False)
ver("acepta y redirige (%s)" % r.status_code, r.status_code == 303)
ver("deja la cookie firmada", bool(CL.cookies.get("fuentes")))
ver("la cookie es HttpOnly y Secure",
    "httponly" in str(r.headers.get("set-cookie", "")).lower()
    and "secure" in str(r.headers.get("set-cookie", "")).lower())
ver("y solo vale para /fuentes, no para todo el sitio",
    "path=/fuentes" in str(r.headers.get("set-cookie", "")).lower())
r = CL.get("/fuentes")
ver("ahora si ve la pagina (%s)" % r.status_code, r.status_code == 200)
ver("y es la de las fuentes, no el formulario",
    "Fuentes del servidor" in r.text and "Entrar</button>" not in r.text)

print("")
print("4) YA DENTRO, el estado y la pantalla")
r = CL.get("/fuentes/estado")
ver("el estado responde (%s)" % r.status_code, r.status_code == 200)
d = r.json()
fs = d.get("fuentes") or []
ver("trae varias fuentes (%d)" % len(fs), len(fs) >= 4, repr([f.get("clave") for f in fs]))
ver("cada una dice su estado", all(f.get("estado") for f in fs))
ver("y solo se ofrece pantalla a la que lee con navegador y esta caida",
    all((not f.get("pantalla")) or (f.get("clave") == "stake"
        and f.get("estado") == "caido") for f in fs),
    repr([(f.get("clave"), f.get("estado"), f.get("pantalla")) for f in fs]))
ver("la pantalla queda autorizada (%s)" % CL.get("/fuentes/autorizado").status_code,
    CL.get("/fuentes/autorizado").status_code == 200)

print("")
print("5) AL SALIR, se cierra de verdad")
CL.get("/fuentes/salir", follow_redirects=False)
ver("la pagina vuelve a pedir entrar (%s)" % CL.get("/fuentes").status_code,
    CL.get("/fuentes").status_code == 401)
ver("y la pantalla deja de estar autorizada (%s)" % CL.get("/fuentes/autorizado").status_code,
    CL.get("/fuentes/autorizado").status_code == 401)

print("")
print("6) UNA COOKIE INVENTADA no sirve")
c = cliente()
c.cookies.set("fuentes", "esto.no.es.un.token", path="/fuentes")
ver("cookie falsa -> sigue pidiendo entrar (%s)" % c.get("/fuentes").status_code,
    c.get("/fuentes").status_code == 401)
# Y una firmada con OTRA clave tampoco: es lo que intentaria alguien de fuera.
from jose import jwt as _jwt                                  # noqa: E402
otro = _jwt.encode({"para": "fuentes", "rol": "superadmin"}, "clave-que-no-es",
                   algorithm=srv.ALGORITHM)
c2 = cliente()
c2.cookies.set("fuentes", otro, path="/fuentes")
ver("firmada con otra clave -> rechazada (%s)" % c2.get("/fuentes").status_code,
    c2.get("/fuentes").status_code == 401)
# Y una bien firmada pero de OTRO proposito: que no valga un token del programa.
otro2 = _jwt.encode({"para": "otra_cosa", "rol": "superadmin"}, srv.SECRET_KEY,
                    algorithm=srv.ALGORITHM)
c3 = cliente()
c3.cookies.set("fuentes", otro2, path="/fuentes")
ver("bien firmada pero de otro proposito -> rechazada (%s)" % c3.get("/fuentes").status_code,
    c3.get("/fuentes").status_code == 401)

print("")
print("7) LAS RUTAS DE LA PAGINA SON COMPLETAS, no relativas")
# EL FALLO QUE SE ESCAPO. La pagina vive en /fuentes SIN barra final, asi que
# para el navegador la carpeta actual es la RAIZ: action="entrar" apuntaba a
# /entrar, donde solo esta el servidor de archivos, y Danny vio
# {"detail":"Method Not Allowed"}. Las 22 comprobaciones de arriba no lo cazaron
# porque TestClient resuelve lo relativo contra la ruta de la peticion y un
# navegador no: hay que mirar el HTML.
_login = cliente().get("/fuentes").text
ver("el formulario manda a /fuentes/entrar",
    'action="/fuentes/entrar"' in _login,
    "si fuera relativo iria a /entrar y daria 405")
CL2 = cliente()
CL2.post("/fuentes/entrar", data={"usuario": USUARIO, "clave": CLAVE})
_panel = CL2.get("/fuentes").text
for trozo, que in (("/fuentes/estado", "el estado"),
                   ("/fuentes/salir", "cerrar sesion"),
                   ("/fuentes/pantalla/vnc.html", "la pantalla")):
    ver("%-16s apunta a %s" % (que, trozo), trozo in _panel)
# EL `path` DE noVNC ES DESDE LA RAIZ. Su ui.js hace `url += '/' + path`
# sobre wss://host, sin mirar en que carpeta esta vnc.html. Con "websockify" a
# secas pedia /websockify -que no existe- y la pantalla decia "Failed to
# connect to server". Tiene que llevar el prefijo entero, que Caddy quita.
ver("el WebSocket lleva el prefijo completo",
    "path=fuentes/pantalla/websockify" in _panel,
    "noVNC lo pone desde la raiz, no relativo a vnc.html")
ver("y NO el relativo, que es el que fallaba",
    "path=websockify\"" not in _panel and "path=websockify&" not in _panel)

shutil.rmtree(_DIR, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
