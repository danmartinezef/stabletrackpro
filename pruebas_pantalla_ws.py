# -*- coding: utf-8 -*-
"""El WebSocket de la pantalla: pide la clave y mueve los bytes del VNC.

POR QUE EXISTE. Danny (30 oct 2026): "Dice failed to connect the server" y, tras
arreglar la direccion, "Sale exactamente lo mismo que antes". Medido en el log
del puente: con forward_auth delante, la peticion llegaba SIN las cabeceras del
upgrade y contestaba 404. Ahora el WebSocket lo atiende el programa.

Se corre:   python pruebas_pantalla_ws.py
"""
import importlib.util as iu
import os
import shutil
import socket
import sys
import tempfile
import threading

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)
sys.path.insert(0, os.path.join(_AQUI, "mobile"))

spec = iu.spec_from_file_location("STP", os.path.join(_AQUI, "StableTrackPro.py"))
core = iu.module_from_spec(spec)
sys.modules["StableTrackPro"] = core
spec.loader.exec_module(core)

_DIR = tempfile.mkdtemp(prefix="pws_")
core.DB_PATH = os.path.join(_DIR, "stabletrack.db")
core.init_db()
core._SUPERADMIN_FLAGS = os.path.join(_DIR, "flags.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_DIR, "flags_espejo.json")
CLAVE = "clave_de_la_prueba_0001"
core._set_superadmin_password(CLAVE)
USUARIO = core.usuario_superadmin()

import server as srv                                        # noqa: E402
srv.core.DB_PATH = core.DB_PATH
from fastapi.testclient import TestClient                   # noqa: E402

mal = 0


def ver(que, ok, detalle=""):
    global mal
    linea = ("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else "")
    print(linea.encode("ascii", "replace").decode("ascii"), flush=True)
    if not ok:
        mal += 1


def cliente():
    return TestClient(srv.app, base_url="https://testserver")


# UN VNC DE MENTIRA. Contesta como el de verdad en lo unico que importa aqui:
# manda su saludo y repite lo que le llega. Asi se comprueba que el relevo mueve
# los bytes en las DOS direcciones, que es lo que hace que la pantalla se vea.
SALUDO = b"RFB 003.008\n"
_eco = {"puerto": 0, "recibido": b""}


def _vnc_de_mentira():
    srv_sock = socket.socket()
    srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv_sock.bind(("127.0.0.1", 0))
    _eco["puerto"] = srv_sock.getsockname()[1]
    srv_sock.listen(1)

    def _atender():
        c, _ = srv_sock.accept()
        c.sendall(SALUDO)
        while True:
            d = c.recv(4096)
            if not d:
                break
            _eco["recibido"] += d
            c.sendall(b"eco:" + d)
        c.close()

    threading.Thread(target=_atender, daemon=True).start()


_vnc_de_mentira()
srv._PANTALLA_VNC = ("127.0.0.1", _eco["puerto"])

print("")
print("1) SIN ENTRAR, el WebSocket se cierra")
CL = cliente()
cerrado = False
try:
    with CL.websocket_connect("/fuentes/pantalla/websockify"):
        pass
except Exception:
    cerrado = True
ver("sin la cookie no se puede abrir", cerrado,
    "lo contrario seria la pantalla del servidor abierta a cualquiera")

print("")
print("2) CON LA CLAVE DEL SUPERADMIN, pasa y mueve los bytes")
CL = cliente()
CL.post("/fuentes/entrar", data={"usuario": USUARIO, "clave": CLAVE})
# LA COOKIE SE PASA A MANO, y no es que el programa la necesite asi: TestClient
# NO manda su tarro de cookies en un websocket_connect -se comprobo espiando lo
# que ve el candado: {} - mientras un navegador de verdad si las manda al mismo
# sitio. Sin esto la prueba acusaba al candado de rechazar una cookie que nunca
# recibia. Y en diccionario, no en lista: starlette le hace `setdefault`.
_ck = {"cookie": "fuentes=%s" % CL.cookies.get("fuentes")}
try:
    with CL.websocket_connect("/fuentes/pantalla/websockify",
                              subprotocols=["binary"], headers=_ck) as ws:
        saludo = ws.receive_bytes()
        ver("llega el saludo del VNC (%r)" % saludo[:12], saludo == SALUDO,
            "o sea que el relevo trae lo que el VNC manda")
        ws.send_bytes(b"hola")
        vuelta = ws.receive_bytes()
        ver("y lo que se escribe LLEGA al VNC (%r)" % vuelta,
            vuelta == b"eco:hola",
            "sin esto se veria la pantalla pero el mouse no haria nada")
except Exception as e:
    ver("el WebSocket se abrio", False, repr(e))

print("")
print("3) LA PAGINA apunta a esa ruta")
_panel = CL.get("/fuentes").text
ver("el enlace de la pantalla lleva path=fuentes/pantalla/websockify",
    "path=fuentes/pantalla/websockify" in _panel,
    "noVNC lo pone desde la raiz del sitio")

print("")
print("4) SI EL VNC NO ESTA, no se queda colgado")
srv._PANTALLA_VNC = ("127.0.0.1", 1)       # un puerto donde no hay nadie
CL2 = cliente()
CL2.post("/fuentes/entrar", data={"usuario": USUARIO, "clave": CLAVE})
_ck2 = {"cookie": "fuentes=%s" % CL2.cookies.get("fuentes")}
fallo_limpio = False
try:
    with CL2.websocket_connect("/fuentes/pantalla/websockify", headers=_ck2) as ws:
        ws.receive_bytes()
except Exception:
    fallo_limpio = True
ver("se cierra en vez de colgarse", fallo_limpio,
    "mejor un error claro que una pantalla en blanco para siempre")

shutil.rmtree(_DIR, ignore_errors=True)
print("")
print("%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
