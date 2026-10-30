# -*- coding: utf-8 -*-
"""Borra todo lo jugado y deja el sistema como recién instalado.

    py herramientas/empezar_de_cero.py            (pregunta antes)
    py herramientas/empezar_de_cero.py --si       (sin preguntar)

QUÉ SE BORRA
------------
Jornadas con sus carreras y caballos, pollas, resultados, ganadores, el rastro
de los pagos, las solicitudes, las notificaciones y los avisos. Todo el
historial, que es lo que se quiere dejar en cero.

QUÉ NO SE BORRA
---------------
Los USUARIOS. Las cuentas cuestan de crear —hay que pasarle a cada uno su
código y que ponga su clave— y no tienen nada que ver con lo jugado. Lo que sí
se les pone a cero son las victorias, porque eso sí es historial.

Si de verdad hace falta borrar también las cuentas, se añade `--usuarios`, y
entonces se van todas MENOS los administradores: un sistema sin administrador
no se puede ni abrir.

ESTO NO SE DESHACE. Antes de borrar se guarda una copia de la base al lado,
con la fecha en el nombre, por si acaso.
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import BURRO_DB  # noqa: E402
from app.db import Sesion, crear_tablas  # noqa: E402
from app.modelos import (  # noqa: E402
    Aviso,
    Caballo,
    Carrera,
    Ganador,
    Jornada,
    MovimientoPago,
    Notificacion,
    Polla,
    Resultado,
    Seleccion,
    SesionWeb,
    SolicitudCancelacion,
    SolicitudClave,
    Usuario,
)

# En este orden: primero lo que cuelga de otra cosa, después lo que la
# sostiene. Al revés, las claves ajenas se quejan (y con razón).
A_BORRAR = [
    ("notificaciones", Notificacion),
    ("avisos", Aviso),
    ("movimientos de pago", MovimientoPago),
    ("solicitudes de cancelación", SolicitudCancelacion),
    ("solicitudes de clave", SolicitudClave),
    ("ganadores", Ganador),
    ("selecciones", Seleccion),
    ("pollas", Polla),
    ("resultados", Resultado),
    ("caballos", Caballo),
    ("carreras", Carrera),
    ("jornadas", Jornada),
]


def guardar_copia(origen: Path, destino: Path) -> None:
    """Una copia de la base que de verdad se pueda abrir.

    ESTO ESTABA MAL Y NO SE NOTABA. Se hacia con una copia de archivo
    normal, y esta base trabaja en modo WAL: lo escrito ultimamente no esta
    todavia en el archivo principal sino en otro, al lado, que la copia no
    se llevaba. El resultado era un archivo con buena pinta y buen tamaño
    que al abrirlo no tenia ni una tabla.

    Se descubrio el dia que se borro todo para empezar de cero: la copia de
    seguridad que se acababa de guardar estaba vacia. Si hubiera hecho falta
    recuperar algo, no habria estado.

    SQLite sabe hacerlo bien: `backup` copia la base entera -lo del archivo
    principal y lo del de al lado- y deja algo que se abre.
    """
    o = sqlite3.connect(str(origen))
    try:
        d = sqlite3.connect(str(destino))
        try:
            o.backup(d)
        finally:
            d.close()
    finally:
        o.close()


def main() -> int:
    sin_preguntar = "--si" in sys.argv
    tambien_usuarios = "--usuarios" in sys.argv

    crear_tablas()
    db = Sesion()
    try:
        cuenta = {nombre: db.query(modelo).count() for nombre, modelo in A_BORRAR}
        jugadores = db.query(Usuario).filter(Usuario.es_admin.is_(False)).count()

        print("Esto hay ahora mismo:")
        for nombre, _ in A_BORRAR:
            if cuenta[nombre]:
                print(f"  {cuenta[nombre]:>5}  {nombre}")
        if not any(cuenta.values()):
            print("  (nada: ya está en cero)")
        print(f"  {jugadores:>5}  jugadores" + (" — SE VAN A BORRAR" if tambien_usuarios else " — se quedan"))
        print()

        if not sin_preguntar:
            print("Esto NO se deshace. Escribe BORRAR para seguir:")
            if input("> ").strip().upper() != "BORRAR":
                print("No se borró nada.")
                return 1

        if BURRO_DB.exists():
            sello = datetime.now().strftime("%Y%m%d_%H%M%S")
            copia = BURRO_DB.with_name(f"{BURRO_DB.stem}_antes_de_borrar_{sello}.db")
            guardar_copia(BURRO_DB, copia)
            print(f"Copia de seguridad: {copia.name}")

        for nombre, modelo in A_BORRAR:
            borradas = db.query(modelo).delete()
            if borradas:
                print(f"  borradas {borradas} {nombre}")

        # Las victorias son historial: se van con lo demás.
        db.query(Usuario).update({Usuario.victorias: 0})

        if tambien_usuarios:
            fuera = db.query(Usuario).filter(Usuario.es_admin.is_(False)).all()
            for u in fuera:
                db.query(SesionWeb).filter(SesionWeb.id_usuario == u.id).delete()
                db.delete(u)
            print(f"  borrados {len(fuera)} jugadores")

        db.commit()
    finally:
        db.close()

    print()
    print("Listo: el sistema está en cero.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
