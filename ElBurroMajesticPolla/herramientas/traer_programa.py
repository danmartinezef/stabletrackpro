# -*- coding: utf-8 -*-
"""MIRAR EL PROGRAMA AHORA MISMO, a mano.

    py herramientas/traer_programa.py              (hoy y los 3 dias siguientes)
    py herramientas/traer_programa.py 2026-10-24   (un dia concreto)

Normalmente no hace falta: el servidor lo mira solo cada pocas horas. Esto es
para cuando uno quiere verlo con sus ojos sin esperar la siguiente ronda.

El motor esta en `app/traer_programa.py`; aqui solo se escoge el dia.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.traer_programa import traer  # noqa: E402


def main() -> int:
    dias = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not dias:
        # Hoy y los tres siguientes: con el del mismo dia no da tiempo a
        # cobrar, y mas alla del tercero casi nunca hay nada publicado.
        dias = [(date.today() + timedelta(days=n)).isoformat() for n in range(4)]
    for dia in dias:
        traer(dia)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
