# -*- coding: utf-8 -*-
"""MARCA LOS RETIRADOS QUE FALTAN, LEYENDOLOS DE LA CASA DE APUESTAS.

    py herramientas/traer_retirados_ahora.py            (dice que haria)
    py herramientas/traer_retirados_ahora.py --hacerlo  (lo hace)

PARA QUE SIRVE
--------------
De aqui en adelante los retirados entran solos: el vigilante los lee cada dos
minutos y medio de donde de verdad se saben. Pero una jornada que ya corrio
-o que ya se calculo- el vigilante no la vuelve a mirar, asi que se quedo sin
ellos. Esto los pone una vez.

QUE HACE, Y QUE NO
------------------
Solo marca. Nunca des-marca: si un caballo quedo fuera, se queda fuera.
Devolverlo a la carrera por un dato que llego a medias seria darle puntos a
quien no los tiene.

Solo las jornadas de HOY y de AYER, porque la lista que se lee es la de la
tarjeta que esta corriendo, y una pista americana sigue con la suya cuando
aqui ya es manana.

Despues de marcar vuelve a sacar los puntos de las pollas tocadas. Un caballo
retirado vale cero para quien lo jugo, asi que marcar sin recalcular dejaria
la tabla diciendo una cosa y la regla otra. (En la practica casi nunca
cambian: un caballo que no corrio tampoco llego, y ya valia cero.)

Sin `--hacerlo` no cambia nada: solo dice que encontro.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.db import Sesion  # noqa: E402
from app.horas import ahora_utc  # noqa: E402
from app.modelos import Jornada  # noqa: E402
from app.puntos import recalcular_polla  # noqa: E402
from app.retirados_tvg import retirados_de  # noqa: E402


def main() -> int:
    hacerlo = "--hacerlo" in sys.argv
    hoy = date.today()
    dias = [hoy.isoformat(), (hoy - timedelta(days=1)).isoformat()]

    with Sesion() as s:
        jornadas = s.query(Jornada).filter(Jornada.fecha.in_(dias)).all()
        if not jornadas:
            print(f"No hay jornadas del {dias[0]} ni del {dias[1]}. Nada que mirar.")
            return 0

        marcados = 0
        for j in jornadas:
            print(f"{j.hipodromo_codigo} {j.fecha} ({j.estado}):")
            fuera = retirados_de(j.hipodromo_codigo, j.fecha)
            if not fuera:
                print("  no dan ningun retirado para esta pista, la dejo como esta")
                continue

            tocada = False
            for carrera in j.carreras:
                dicen = fuera.get(carrera.numero) or set()
                for caballo in carrera.caballos:
                    if caballo.numero.strip().upper() not in dicen:
                        continue
                    if caballo.retirado:
                        continue
                    print(f"  {carrera.etiqueta} · #{caballo.numero}: retirado")
                    marcados += 1
                    tocada = True
                    if hacerlo:
                        caballo.retirado = True
                        caballo.retirado_utc = ahora_utc()

            if tocada and hacerlo:
                s.flush()
                for polla in j.pollas:
                    recalcular_polla(polla)

        if hacerlo:
            s.commit()

    print()
    if not marcados:
        print("No falta ningun retirado por marcar.")
        return 0
    if hacerlo:
        print(f"Marcados {marcados} caballo(s). Vuelve a mirar la tabla.")
    else:
        print(f"Faltan {marcados} retirado(s) por marcar. Para ponerlos:")
        print("    py herramientas/traer_retirados_ahora.py --hacerlo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
