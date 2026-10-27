# -*- coding: utf-8 -*-
"""Crea el CLIENTE DEMO en el servidor, de una vez: el negocio, tres locales,
dos cajeros por local, y muestra el código de activación de cada local.

Danny (27 oct 2026): "en vez de existir una version de demo, vas a crear un
cliente falso que se llama CLIENTE DEMO... con varios locales y todo y alli vamos
a probar todo".

Lo corre Danny, no Claude: pide la clave del SUPERADMIN y las claves que se le
quieran poner al dueño y a los cajeros de prueba. Crea todo con el mismo camino
que el programa (contra el servidor, como el Superadmin en el escritorio), así
que de paso prueba que crear un cliente, sus locales y sus cajeros funciona.

    .venv\\Scripts\\python.exe crear_cliente_demo.py

No toca la configuración del programa instalado en este PC.
"""
import getpass
import json
import os
import sys
import tempfile
import urllib.request

# Una carpeta de datos aparte: esto no se mezcla con el programa instalado.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="st_cliente_demo_")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import StableTrackPro as core   # noqa: E402

# Y una base aparte: lo que el servidor devuelve se copia a la base local, y esto
# no tiene por que tocar la de este PC.
core.DB_PATH = os.path.join(os.environ["APPDATA"], "cliente_demo.db")
core.init_db()

NEGOCIO = "CLIENTE DEMO"
USUARIO = "cliente_demo"
LOCALES = ["DEMO Centro", "DEMO Norte", "DEMO Sur"]
CAJEROS_POR_LOCAL = 2


def pedir(texto, minimo=4):
    while True:
        v = getpass.getpass(texto)
        if len(v) >= minimo:
            return v
        print("   Tiene que tener al menos %d caracteres." % minimo)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    print("\nCrear el CLIENTE DEMO en el servidor (%s)\n" % core.SERVIDOR_CENTRAL_POR_DEFECTO)
    clave_sa = pedir("Clave del SUPERADMIN: ")
    clave_dueno = pedir("Clave que le quieres poner al dueño de prueba (%s): " % USUARIO)
    clave_cajeros = pedir("Clave para los cajeros de prueba (la misma para todos): ")

    core._guardar_config({"servidor_central": core.SERVIDOR_CENTRAL_POR_DEFECTO})
    est, datos = core.entrar_en_central("SUPERADMIN", clave_sa)
    if est != "ok" or (datos or {}).get("rol") != "superadmin":
        print("\nNo se pudo entrar como Superadmin: %s" % (datos or est))
        return 1
    core.preparar_entrada_desde_central("SUPERADMIN", clave_sa, datos)
    core.fijar_sesion_central({"rol": "superadmin"})

    # SE LE PREGUNTA AL SERVIDOR, no a la base de este PC.
    try:
        pedido = urllib.request.Request(core.SERVIDOR_CENTRAL_POR_DEFECTO + "/api/superadmin/clientes")
        pedido.add_header("Authorization", "Bearer " + core._SESION_CENTRAL.token)
        with urllib.request.urlopen(pedido, timeout=20) as r:
            _todos = json.loads(r.read().decode("utf-8"))
        _todos = _todos if isinstance(_todos, list) else _todos.get("clientes", [])
    except Exception as e:
        print("\nNo se pudo consultar el servidor: %s" % e)
        return 1
    ya = [c for c in _todos if (c.get("nombre_negocio") or "") == NEGOCIO
          or (c.get("usuario") or "") == USUARIO]
    if ya:
        print("\nYa existe un %s (id %s). Elimínalo primero si quieres crearlo de nuevo."
              % (NEGOCIO, ya[0]["id"]))
        return 1

    try:
        cid = core.crear_cliente(USUARIO, clave_dueno, NEGOCIO, core.PCT_STABLETRACK_DEFAULT,
                                 nombre="Dueño", apellido="Demo", pais="Colombia",
                                 contacto="+57 000 000 0000",
                                 num_locales=len(LOCALES), num_cajas=3)
    except core.DatosIncompletos as e:
        print("\nNo se pudo crear el cliente: %s" % e)
        return 1
    if not cid:
        print("\nNo se pudo crear el cliente (¿el usuario %s ya existe?)." % USUARIO)
        return 1
    print("\nOK  Cliente %s creado (usuario %s)" % (NEGOCIO, USUARIO))

    hechos = []
    for i, nombre in enumerate(LOCALES, 1):
        try:
            lid = core.crear_local(cid, nombre, limite_cajeros=3, ciudad="Bogotá",
                                   pais="Colombia", telefono="+57 000 000 0000",
                                   encargado="Encargado %s" % nombre.split()[-1],
                                   porcentaje=core.PCT_STABLETRACK_DEFAULT)
        except core.DatosIncompletos as e:
            print("   NO  No se pudo crear %s: %s" % (nombre, e))
            continue
        cajeros = []
        for n in range(1, CAJEROS_POR_LOCAL + 1):
            login = "demo_%s_%d" % (nombre.split()[-1].lower(), n)
            _r = core.crear_cajero(cid, "Cajero %d %s" % (n, nombre.split()[-1]),
                                   clave_cajeros, local_id=lid, usuario_login=login)
            res, motivo = (list(_r) + ["", ""])[:2] if isinstance(_r, (list, tuple)) else (_r, "")
            cajeros.append(login if res else "%s (no se pudo: %s)" % (login, motivo))
        hechos.append((nombre, lid, cajeros))
        print("   OK  Local %s, cajeros: %s" % (nombre, ", ".join(cajeros)))

    # Los codigos de activacion, como los ve el Superadmin
    codigos = {}
    try:
        pedido = urllib.request.Request(
            core.SERVIDOR_CENTRAL_POR_DEFECTO + "/api/superadmin/clientes/%d/codigos_local" % cid)
        pedido.add_header("Authorization", "Bearer " + core._SESION_CENTRAL.token)
        with urllib.request.urlopen(pedido, timeout=20) as r:
            _d = json.loads(r.read().decode("utf-8"))
            for c in (_d if isinstance(_d, list) else _d.get("codigos", [])) or []:
                codigos[c.get("local_id")] = c.get("codigo")
    except Exception as e:
        print("\n(No se pudieron leer los códigos: %s. Míralos en el Superadmin → "
              "Códigos por local.)" % e)

    print("\n" + "=" * 60)
    print("CLIENTE DEMO listo. Dueño: %s (con la clave que pusiste)" % USUARIO)
    for nombre, lid, cajeros in hechos:
        print("\n  %s\n    código de activación: %s\n    cajeros: %s"
              % (nombre, codigos.get(lid, "(míralo en el Superadmin)"), ", ".join(cajeros)))
    print("\nCon cada código se activa una caja de ese local. Al terminar las pruebas,")
    print("elimina el CLIENTE DEMO desde el Superadmin en la computadora.")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        input("\nPulsa Enter para cerrar…")
