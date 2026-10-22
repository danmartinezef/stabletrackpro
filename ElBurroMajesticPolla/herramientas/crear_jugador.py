# -*- coding: utf-8 -*-
"""Crea (o le cambia la clave a) un jugador.

    py herramientas/crear_jugador.py DannySava "Luis Daniel Sava" +584120000000 Venezuela

Imprime su CÓDIGO DE ACTIVACIÓN. La clave no la pones tú: se la pone su dueño
la primera vez que entra, escribiéndola dos veces.

Normalmente esto se hace desde la pantalla de Usuarios, que es más cómoda.
Esta herramienta es para crear el primero, o cuando la web no está a mano.

UN JUGADOR NO ES UN ADMINISTRADOR, Y NO SE MEZCLAN. El administrador no juega
—el que reparte el monto no compite por él—, así que esta herramienta se niega
a tocar a un administrador y `crear_admin.py` se niega a tocar a un jugador.
Si quieres jugar, te haces un usuario de jugador aparte, con otro nombre.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.db import Sesion, crear_tablas  # noqa: E402
from app.modelos import Usuario  # noqa: E402
from app.seguridad import codigo_nuevo  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2

    usuario = sys.argv[1].strip()
    nombre = sys.argv[2].strip()
    telefono = sys.argv[3] if len(sys.argv) > 3 else ""
    pais = sys.argv[4] if len(sys.argv) > 4 else "Venezuela"
    crear_tablas()
    db = Sesion()
    try:
        fila = db.query(Usuario).filter(Usuario.usuario == usuario).one_or_none()

        if fila is not None and fila.es_admin:
            print(f"«{usuario}» es el administrador, y el administrador no juega.")
            print("Haz un usuario distinto para jugar, con otro nombre.")
            return 1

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
        fila.es_admin = False
        fila.activo = True
        if not fila.codigo_activacion:
            fila.codigo_activacion = codigo_nuevo()
        # La clave la pone su dueño la primera vez que entra.
        fila.clave_hash = ""
        codigo = fila.codigo_activacion
        db.commit()
    finally:
        db.close()

    print(f"Jugador {que_paso}: {usuario}")
    print(f"Código de activación: {codigo}")
    print("Pásaselo: con él entra la primera vez y escribe su clave.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
