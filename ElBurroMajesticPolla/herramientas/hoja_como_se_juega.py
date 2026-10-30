# -*- coding: utf-8 -*-
"""LA HOJA DE «COMO SE JUEGA», EN PDF DE UNA PAGINA.

    py herramientas/hoja_como_se_juega.py

Sale en `salidas/` y se manda por WhatsApp o se imprime. Es para el que
entra nuevo: como entra, como paga, cuanto vale cada cosa, y que pasa cuando
le retiran el caballo o suspenden una carrera.

NO SE INVENTA LOS NUMEROS. Cuantas carreras lleva una polla y cuantos puntos
da cada puesto salen de la configuracion del sistema, no escritos a mano
aqui: el dia que cambie la regla, la hoja cambia con ella en vez de quedarse
mintiendo en el telefono de veinte personas.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import (  # noqa: E402
    CARRERAS_POR_JORNADA,
    PAIS_OFICIAL,
    PUNTOS_POR_PUESTO,
)
from app.informe_pdf import (  # noqa: E402
    SALIDAS,
    NoSePudoImprimir,
    _con_navegador,
    _con_weasyprint,
    _entorno,
)

SITIO = "elburromajestic.com"


def main() -> int:
    datos = {
        "carreras": CARRERAS_POR_JORNADA,
        "puntos": sorted(PUNTOS_POR_PUESTO.items()),
        "pais": PAIS_OFICIAL,
        "sitio": SITIO,
    }
    html = _entorno.get_template("como_se_juega.html").render(**datos)

    SALIDAS.mkdir(parents=True, exist_ok=True)
    destino = SALIDAS / "El Burro Majestic - Como se juega.pdf"

    if not _con_weasyprint(html, destino) and not _con_navegador(html, destino):
        raise NoSePudoImprimir(
            "No hay con que imprimir en esta maquina: ni WeasyPrint ni "
            "Edge/Chrome. Ver README_PRUEBAS.md."
        )

    print(f"Listo: {destino}")
    print("Esa es la hoja que se le pasa al que entra nuevo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
