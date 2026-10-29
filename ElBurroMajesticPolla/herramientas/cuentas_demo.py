# -*- coding: utf-8 -*-
"""CUENTAS DE DEMOSTRACIÓN, con una clave puesta a mano.

    py herramientas/cuentas_demo.py
    py herramientas/cuentas_demo.py --clave 1234
    py herramientas/cuentas_demo.py --borrar

Crea dos cuentas para enseñar el sistema o probarlo sin dar vueltas:

    demoadmin   administrador
    demo        jugador

POR QUÉ ESTO NO ES COMO SE CREAN LAS CUENTAS DE VERDAD
-------------------------------------------------------
Porque de verdad NADIE le pone la clave a nadie, ni el administrador. Se crea
la cuenta, sale un código de un solo uso, y su dueño entra con ese código y
escribe su clave. Así nadie conoce la clave de otro, y cuando alguien la
olvida no hay a quién pedírsela: se reinicia y punto.

Esta herramienta se salta ese camino a propósito, y por eso vive aparte y se
llama como se llama. Para una cuenta de demostración tiene sentido —se quiere
entrar ya, con una clave conocida, para enseñar la pantalla— y para una cuenta
de verdad no lo tiene nunca.

QUÉ NO HACE
-----------
No toca ninguna otra cuenta, ni las jornadas, ni las pollas, ni el historial.
Si las de demostración ya existen, les pone la clave otra vez y nada más.

CUANDO SE ACABE LA PRUEBA
-------------------------
    py herramientas/cuentas_demo.py --borrar

Se van las dos y lo demás se queda. Conviene hacerlo: una cuenta con la clave
escrita en un archivo del proyecto es una puerta abierta, y el día que esto
esté en internet de verdad, «demo/1234» es lo primero que alguien va a probar.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.db import Sesion, crear_tablas  # noqa: E402
from app.modelos import Polla, SesionWeb, Usuario  # noqa: E402
from app.seguridad import cifrar_clave, codigo_nuevo  # noqa: E402

# Los dos nombres NO se diferencian sólo en mayúsculas a propósito: el
# sistema no deja crear «demo» y «DEMO» a la vez, porque en la pantalla de
# cobros nadie sabría a cuál de las dos le está cobrando.
CUENTAS = (
    {
        "usuario": "demoadmin",
        "nombre_real": "Administrador de demostración",
        "es_admin": True,
    },
    {
        "usuario": "demo",
        "nombre_real": "Jugador de demostración",
        "es_admin": False,
    },
)


def borrar() -> int:
    with Sesion() as s:
        quitadas = []
        for ficha in CUENTAS:
            u = s.query(Usuario).filter(Usuario.usuario == ficha["usuario"]).one_or_none()
            if u is None:
                continue
            # Si llegó a jugar, se avisa en vez de llevarse las pollas por
            # delante sin decir nada.
            jugadas = s.query(Polla).filter(Polla.id_usuario == u.id).count()
            if jugadas:
                print(
                    f"  OJO: {u.usuario} tiene {jugadas} polla(s). Se van con la cuenta."
                )
            s.query(SesionWeb).filter(SesionWeb.id_usuario == u.id).delete()
            s.delete(u)
            quitadas.append(u.usuario)
        s.commit()

    if not quitadas:
        print("No había cuentas de demostración.")
        return 0
    print("Borradas: " + ", ".join(quitadas))
    print("Lo demás se queda como estaba.")
    return 0


def crear(clave: str) -> int:
    crear_tablas()
    hechas = []
    with Sesion() as s:
        for ficha in CUENTAS:
            u = s.query(Usuario).filter(Usuario.usuario == ficha["usuario"]).one_or_none()
            nueva = u is None
            if nueva:
                u = Usuario(usuario=ficha["usuario"])
                s.add(u)

            u.nombre_real = ficha["nombre_real"]
            u.telefono = ""
            u.pais = "Colombia"
            u.zona_horaria = "America/Bogota"
            u.es_admin = ficha["es_admin"]
            u.activo = True
            # La clave va puesta: es lo único que distingue a esta
            # herramienta de la forma normal de crear una cuenta.
            u.clave_hash = cifrar_clave(clave)
            if not u.codigo_activacion:
                u.codigo_activacion = codigo_nuevo()
            hechas.append((u.usuario, "creada" if nueva else "ya estaba", ficha["es_admin"]))
        s.commit()

    print()
    print("=" * 60)
    print("CUENTAS DE DEMOSTRACIÓN LISTAS")
    print()
    for usuario, que_paso, es_admin in hechas:
        quien = "administrador" if es_admin else "jugador"
        print(f"  {usuario:<12} {quien:<14} clave: {clave}   ({que_paso})")
    print()
    print("  El administrador NO juega: para llenar una polla, entra con la")
    print("  de jugador, o desde la de administrador usa «Llenarle una polla».")
    print()
    print("  Al terminar la prueba:  py herramientas/cuentas_demo.py --borrar")
    print("=" * 60)
    return 0


def main() -> int:
    if "--borrar" in sys.argv:
        return borrar()

    clave = "1234"
    if "--clave" in sys.argv:
        donde = sys.argv.index("--clave")
        if donde + 1 >= len(sys.argv):
            print("Falta la clave después de --clave.")
            return 2
        clave = sys.argv[donde + 1]
    return crear(clave)


if __name__ == "__main__":
    raise SystemExit(main())
