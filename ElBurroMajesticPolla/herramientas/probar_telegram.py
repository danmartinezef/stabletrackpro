# -*- coding: utf-8 -*-
"""¿Está el bot bien puesto? Esto lo dice en diez segundos.

    py herramientas/probar_telegram.py

Manda un mensaje de prueba al privado del administrador y otro al grupo, y
dice qué pasó con cada uno. Si algo falla, imprime el motivo QUE DA TELEGRAM,
que suele ser bastante claro:

    "Unauthorized"        -> el token está mal o lo revocaste
    "chat not found"      -> el número del chat está mal, o el bot no está
                             en ese grupo todavía (hay que agregarlo)
    "bot was blocked"     -> el administrador bloqueó al bot en su privado

UNA COSA QUE SIEMPRE AGARRA DESPREVENIDO: un bot NO puede escribirle primero a
una persona. Tú tienes que abrirle conversación al bot y darle a "Empezar" una
vez. Después ya te puede escribir él.

Y para el grupo: hay que meter al bot en el grupo. Si el grupo es de los
"supergrupos", el número del chat empieza por -100.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app import telegram  # noqa: E402
from app.db import Sesion, crear_tablas  # noqa: E402


def main() -> int:
    crear_tablas()

    estado = telegram.como_esta()
    print("Lo que hay en el .env:")
    print(f"  token:       {estado['token']}")
    print(f"  chat admin:  {estado['chat_admin']}")
    print(f"  chat grupo:  {estado['chat_grupo']}")
    print()

    if not estado["listo"]:
        print("Falta ponerlo en el .env. Mientras tanto, los avisos NO se pierden:")
        print("quedan guardados y salen solos cuando corras reenviar_avisos.py.")
        return 1

    db = Sesion()
    try:
        salida = telegram.probar(db)
    finally:
        db.close()

    malo = False
    for donde, que_paso in salida.items():
        if que_paso["estado"] == "enviado":
            print(f"  {donde}: LLEGÓ")
        else:
            malo = True
            print(f"  {donde}: NO llegó — {que_paso['error']}")

    if malo:
        print()
        print("Lee el comentario de arriba de este archivo: casi siempre es que")
        print("falta abrirle conversación al bot, o meterlo en el grupo.")
        return 1

    print()
    print("Los dos llegaron. El bot está listo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
