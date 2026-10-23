# -*- coding: utf-8 -*-
"""Crea (o re-clavea) al administrador.

    py herramientas/crear_admin.py danny "Luis Daniel Sava" +584120000000 Venezuela

Si no se pasa la clave como ultimo argumento, se genera una aleatoria y se
imprime UNA sola vez. No se guarda en ningun archivo.

El administrador NO juega: el que confirma los pagos, carga los resultados y
reparte el monto no puede competir por el. Para jugar hay que hacerse un
usuario de jugador aparte, con `crear_jugador.py`.
"""
from __future__ import annotations

import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import Sesion, crear_tablas  # noqa: E402
from app.modelos import Usuario  # noqa: E402
from app.seguridad import cifrar_clave  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2

    usuario = sys.argv[1].strip()
    nombre = sys.argv[2].strip()
    telefono = sys.argv[3] if len(sys.argv) > 3 else ""
    pais = sys.argv[4] if len(sys.argv) > 4 else "Venezuela"
    clave = sys.argv[5] if len(sys.argv) > 5 else secrets.token_urlsafe(9)

    crear_tablas()
    db = Sesion()
    try:
        fila = db.query(Usuario).filter(Usuario.usuario == usuario).one_or_none()

        # Un jugador no se asciende a administrador: sus pollas quedarian en la
        # tabla, jugadas por quien confirma los pagos y reparte el monto. Si
        # hace falta otro administrador, se crea con un usuario nuevo.
        if fila is not None and not fila.es_admin:
            if fila.pollas:
                print(f"«{usuario}» ya jugo pollas, asi que es un jugador y no")
                print("puede volverse administrador. Usa un usuario nuevo.")
                return 1
            print(f"Ojo: «{usuario}» existia como jugador y ahora sera administrador.")
            print("A partir de ahora NO podra jugar.")

        if fila is None:
            fila = Usuario(usuario=usuario, nombre_real=nombre, clave_hash="")
            db.add(fila)
            que_paso = "creado"
        else:
            que_paso = "actualizado"

        fila.nombre_real = nombre
        fila.telefono = telefono
        fila.pais = pais
        fila.zona_horaria = "America/Caracas"
        fila.es_admin = True
        fila.activo = True
        fila.clave_hash = cifrar_clave(clave)
        db.commit()
    finally:
        db.close()

    print(f"Administrador {que_paso}: {usuario}")
    print(f"Clave: {clave}")
    print("Apuntala ahora: no se vuelve a mostrar y no queda escrita en ningun archivo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
