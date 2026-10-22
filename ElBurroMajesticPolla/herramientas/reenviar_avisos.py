# -*- coding: utf-8 -*-
"""Vuelve a mandar los avisos que no salieron.

    py herramientas/reenviar_avisos.py

Sirve para dos casos que van a pasar de verdad:

  1. Telegram estaba caído, o se fue el internet justo en ese momento.
  2. El token se puso DESPUÉS de que el sistema ya empezó a trabajar, así que
     hay avisos guardados esperando desde antes.

Nada se pierde en el camino: el aviso se guarda ANTES de intentar mandarlo
(ver `app/telegram.py`), así que lo que esté pendiente sigue aquí.

En el VPS esto va en una tarea programada cada 5 minutos, al lado del
vigilante de StableTrackPro.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app import telegram  # noqa: E402
from app.db import Sesion, crear_tablas  # noqa: E402
from app.modelos import (  # noqa: E402
    AVISO_ENVIADO,
    AVISO_FALLIDO,
    AVISO_PENDIENTE,
    AVISO_SIN_CONFIGURAR,
    Aviso,
)


def main() -> int:
    crear_tablas()
    db = Sesion()
    try:
        cuenta = {
            estado: db.query(Aviso).filter(Aviso.estado == estado).count()
            for estado in (AVISO_ENVIADO, AVISO_PENDIENTE, AVISO_FALLIDO, AVISO_SIN_CONFIGURAR)
        }
        print("Avisos guardados: " + " · ".join(f"{k}: {v}" for k, v in cuenta.items()))

        salida = telegram.reintentar_pendientes(db)
        if not salida["listo"]:
            print(f"No se puede mandar nada todavía: {salida['motivo']}")
            return 1

        print(f"Salieron ahora: {salida['enviados']}")
        if salida["siguen_fallando"]:
            print(f"Siguen sin salir: {salida['siguen_fallando']}")
            for a in (
                db.query(Aviso)
                .filter(Aviso.estado == AVISO_FALLIDO)
                .order_by(Aviso.id.desc())
                .limit(5)
                .all()
            ):
                print(f"  #{a.id} ({a.destino}, {a.intentos} intentos): {a.error}")
            return 1
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
