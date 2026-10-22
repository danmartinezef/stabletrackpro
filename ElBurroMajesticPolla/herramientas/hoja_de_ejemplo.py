# -*- coding: utf-8 -*-
"""Arma una jornada de mentira, llena, para MIRAR como queda la hoja.

    py herramientas/hoja_de_ejemplo.py

Deja `salidas/ejemplo.html` (abrir con doble clic) y `salidas/ejemplo.pdf`.
Sirve para discutir el diseno sin esperar a que haya una jornada de verdad.

Usa su propia base (`datos/ejemplo.db`) y la borra al empezar. No toca nada.
"""
from __future__ import annotations

import json
import os
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

BASE = RAIZ / "datos" / "ejemplo.db"
os.environ["BURRO_DB"] = str(BASE)
for sufijo in ("", "-wal", "-shm"):
    Path(str(BASE) + sufijo).unlink(missing_ok=True)

from app.db import Sesion, crear_tablas  # noqa: E402
from app.horas import a_utc  # noqa: E402
from app.informe_pdf import NoSePudoImprimir, html_de, pdf_de  # noqa: E402
from app.jugadas import firma_de  # noqa: E402
from app.modelos import (  # noqa: E402
    CARRERA_CANCELADA,
    CARRERA_CORRIDA,
    JORNADA_CALCULADA,
    PAGO_POR_CONFIRMAR,
    PAGO_PAGADO,
    Caballo,
    Carrera,
    Jornada,
    Polla,
    Resultado,
    Seleccion,
    Usuario,
)
from app.puntos import recalcular_polla  # noqa: E402
from app.seguridad import cifrar_clave  # noqa: E402

NOMBRES = [
    "Carlos Méndez", "Alejandro Torres", "Javier Rojas", "Diego Sánchez",
    "Andrés Silva", "Luis García", "Roberto Díaz", "Fernando Castro",
    "José Vega", "Daniel Ruiz", "Miguel Herrera", "Sergio López",
    "Jorge Martínez", "Ricardo Castillo", "Samuel Fernández", "Martín Pérez",
    "Raúl Gómez", "Víctor Molina", "Pablo Ortiz", "Matías Navarro",
    "Gabriel Flores", "Felipe Vargas", "Sebastián Castro", "Nicolás Jiménez",
    "Cristian Ríos", "Esteban Vargas", "Tomás León",
]

CABALLOS = [
    "Rayo del Sur", "Doña Pancha", "Caribe Libre", "Sol Naciente", "Mar Abierto",
    "Fuego Lento", "Luna Clara", "Viento Norte", "Tierra Firme", "Canto Alegre",
]


def main() -> int:
    random.seed(11)
    crear_tablas()
    db = Sesion()
    try:
        hoy = datetime.now().date()
        sabado = hoy - timedelta(days=(hoy.weekday() - 5) % 7)

        jornada = Jornada(
            fecha=str(sabado),
            hipodromo_codigo="GP",
            hipodromo_nombre="Gulfstream Park",
            pais="USA",
            zona_horaria="America/New_York",
            zona_origen="tabla",
            pozo=540,
            cuota=20,
            moneda="USD",
            estado=JORNADA_CALCULADA,
        )
        db.add(jornada)
        db.flush()

        # Las ultimas 6 de un programa de 10, cada 32 minutos.
        carreras = []
        for orden, numero in enumerate(range(5, 11), start=1):
            pared = datetime.combine(sabado, datetime.min.time()) + timedelta(
                hours=12, minutes=30 + 32 * (orden - 1)
            )
            c = Carrera(
                id_jornada=jornada.id,
                numero=numero,
                orden=orden,
                hora_utc=a_utc(pared, jornada.zona_horaria),
                distancia="6F",
                superficie="Dirt",
            )
            db.add(c)
            db.flush()
            for n in range(1, 9):
                db.add(
                    Caballo(
                        id_carrera=c.id,
                        numero=str(n),
                        nombre=CABALLOS[(n + orden) % len(CABALLOS)],
                    )
                )
            carreras.append(c)
        jornada.cierre_utc = carreras[0].hora_utc
        db.flush()

        # Un par de retirados y una carrera cancelada, que es la vida real.
        for orden, numeros in ((4, ["2", "3"]), (5, ["7", "8"]), (6, ["5", "6"])):
            for num in numeros:
                cab = next(
                    c for c in carreras[orden - 1].caballos if c.numero == num
                )
                cab.retirado = True
        carreras[2].estado = CARRERA_CANCELADA

        # Resultados: la 1a con EMPATE en la meta, la 3a cancelada.
        llegadas = {
            1: {"4": 1, "5": 1, "7": 3},   # empate en el 1o: no hay 2o puesto
            2: {"2": 1, "7": 2, "8": 3},
            4: {"5": 1, "3": 2, "1": 3},
            5: {"8": 1, "6": 2, "1": 3},
            6: {"4": 1, "7": 2, "3": 3},
        }
        for orden, puestos in llegadas.items():
            c = carreras[orden - 1]
            c.estado = CARRERA_CORRIDA
            c.resultado = Resultado(
                id_carrera=c.id,
                puestos_json=json.dumps(puestos),
                hubo_empate=len(set(puestos.values())) < len(puestos),
                fuente="ejemplo",
            )
        db.flush()

        # Los jugadores. Algunos juegan VARIAS pollas, que es lo normal, y dos
        # no tienen el pago confirmado: esos no salen en la hoja.
        #
        # {posicion en la lista: cuantas pollas juega}
        VARIAS = {0: 3, 2: 2, 5: 2, 9: 4, 12: 2, 16: 2}
        SIN_PAGAR = {7, 19}

        firmas: set[str] = set()
        for i, nombre in enumerate(NOMBRES):
            usuario = Usuario(
                usuario=nombre.split()[0] + nombre.split()[-1][:3],
                nombre_real=nombre,
                telefono=f"+5841200000{i:02d}",
                pais="Venezuela",
                clave_hash=cifrar_clave("ejemplo"),
            )
            db.add(usuario)
            db.flush()

            for indice in range(1, VARIAS.get(i, 1) + 1):
                while True:
                    elegidos = {c.orden: str(random.randint(1, 8)) for c in carreras}
                    firma = firma_de(list(elegidos.items()))
                    if firma not in firmas:
                        firmas.add(firma)
                        break

                polla = Polla(
                    id_jornada=jornada.id,
                    id_usuario=usuario.id,
                    indice=indice,
                    firma=firma,
                    pago_estado=PAGO_POR_CONFIRMAR if i in SIN_PAGAR else PAGO_PAGADO,
                )
                db.add(polla)
                db.flush()
                for c in carreras:
                    numero = elegidos[c.orden]
                    db.add(
                        Seleccion(
                            id_polla=polla.id,
                            id_carrera=c.id,
                            orden=c.orden,
                            numero_caballo=numero,
                            nombre_caballo=next(
                                h.nombre for h in c.caballos if h.numero == numero
                            ),
                        )
                    )
                db.flush()
                recalcular_polla(polla)

        db.commit()
        db.refresh(jornada)

        destino = RAIZ / "salidas" / "ejemplo.html"
        destino.write_text(html_de(jornada), encoding="utf-8")
        print(f"Hoja de ejemplo: {destino}")
        total = sum(VARIAS.get(i, 1) for i in range(len(NOMBRES)))
        print(f"  {len(NOMBRES)} jugadores y {total} pollas; varios juegan mas de una")
        print("  2 jugadores sin pago confirmado: no salen en la hoja")
        print("  1a carrera con empate en la meta, 3a cancelada, 3 carreras con retirados")

        try:
            print(f"PDF: {pdf_de(jornada)}")
        except NoSePudoImprimir as e:
            print(f"PDF: no se pudo. {e}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
