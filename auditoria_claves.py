#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Las claves de cada persona, en la computadora Y en el telefono, contra un
servidor de prueba. Que una clave sea UNA sola en todas partes.

Danny (27 oct 2026): "el programa no esta entendiendo a quien pertenecen las
claves y no se comunica bien con esa clave en todo lo que lo pide". Casos:

  · el dueño cambia su clave en la computadora: entra con ella en el telefono
    (el servidor), y la vieja ya no
  · con la sesion abierta, "confirma tu clave" (eliminar un cajero, cobrar,
    anular) acepta la clave con la que entro
  · una clave con un espacio de mas al final (autocompletar del telefono) entra
  · una caja con su llave dada de baja la olvida y pide activarse

Se corre:   python auditoria_claves.py URL DUENO CLAVE_DUENO
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

_AQUI = os.path.dirname(os.path.abspath(__file__))


def login(url, u, p):
    try:
        with urllib.request.urlopen(urllib.request.Request(
                url + "/api/auth/login", json.dumps({"usuario": u, "password": p}).encode(),
                {"Content-Type": "application/json"}), timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


ESCRITORIO = r'''
import os, sys, json, tempfile
raiz, url, paso = sys.argv[1:4]
os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, raiz); os.chdir(tempfile.mkdtemp())
import StableTrackPro as c
# NADA EN LA CARPETA DEL CODIGO: la base y las claves de esta prueba van a una
# carpeta temporal (antes se escribian junto a StableTrackPro.py y ensuciaban
# la base con la que se miden las pantallas).
c.DB_PATH = os.path.join(os.getcwd(), "stabletrack.db")
c._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags.json")
c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_espejo.json")
c.init_db()
c._guardar_config({"servidor_central": url})
if paso == "dueno":
    u, vieja, nueva = sys.argv[4:7]
    est, dat = c.entrar_en_central(u, vieja)
    c.preparar_entrada_desde_central(u, vieja, dat); c.fijar_sesion_central({"rol": "dueño"})
    c.usar_espejo_del_servidor()
    # "confirma tu clave" con la sesion abierta
    conf = c.es_la_clave_de_quien_entro(vieja, lambda: False)
    conf_mala = c.es_la_clave_de_quien_entro("otra-cosa", lambda: True)
    ok, motivo = c.actualizar_cliente(c._SESION_CENTRAL.cliente_id, password=nueva)
    conf_nueva = c.es_la_clave_de_quien_entro(nueva, lambda: False)
    print("RES", json.dumps({"entro": est, "confirma": conf, "confirma_mala": conf_mala,
                             "cambio": ok, "motivo": motivo, "confirma_nueva": conf_nueva}), flush=True)
elif paso == "llave":
    c._guardar_config({"servidor_central_token": "caja-esta-llave-no-existe"})
    c.refrescar_mi_cliente()
    print("RES", json.dumps({"llave_queda": c._cargar_config().get("servidor_central_token")}), flush=True)
os._exit(0)
'''


def escritorio(url, *args):
    r = subprocess.run([sys.executable, "-c", ESCRITORIO, _AQUI, url] + list(args),
                       capture_output=True, text=True, timeout=180,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    for l in (r.stdout or "").splitlines():
        if l.startswith("RES "):
            return json.loads(l[4:])
    return {"error": (r.stderr or r.stdout or "")[-500:]}


def main():
    url, dueno, clave = sys.argv[1:4]
    nueva = clave + "-Nueva7"
    print("\nLAS CLAVES, EN LA COMPUTADORA Y EN EL TELEFONO")
    print("=" * 62)
    fallos = 0

    def ver(que, ok, det=""):
        nonlocal fallos
        fallos += not ok
        print("   [%s]  %s%s" % ("ok" if ok else "MAL", que, "" if ok else "  -- %s" % det))

    r = escritorio(url, "dueno", dueno, clave, nueva)
    ver("el dueño entra en la computadora", r.get("entro") == "ok", r)
    ver("con la sesion abierta, «confirma tu clave» acepta la de entrar", r.get("confirma") is True, r)
    ver("y rechaza otra", r.get("confirma_mala") is False, r)
    ver("el dueño cambia su clave en la computadora", r.get("cambio") is True, r)
    ver("despues del cambio, «confirma tu clave» acepta la nueva", r.get("confirma_nueva") is True, r)
    ver("en el TELEFONO entra con la clave nueva", login(url, dueno, nueva) == 200)
    ver("en el telefono la vieja ya NO entra", login(url, dueno, clave) == 401)
    ver("con un espacio de mas al final, entra", login(url, dueno, nueva + " ") == 200)
    ver("con el usuario en mayusculas, entra", login(url, dueno.upper(), nueva) == 200)
    # se deja como estaba
    r2 = escritorio(url, "dueno", dueno, nueva, clave)
    ver("y se devuelve la clave original", r2.get("cambio") is True, r2)
    r3 = escritorio(url, "llave")
    ver("una caja con la llave dada de baja la olvida (pide activarse)",
        r3.get("llave_queda") == "", r3)
    print("=" * 62)
    print("Todo bien." if not fallos else "%d MAL." % fallos)
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
