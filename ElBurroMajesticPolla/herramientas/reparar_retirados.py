# -*- coding: utf-8 -*-
"""QUITA LOS RETIROS FALSOS QUE QUEDARON GUARDADOS.

    py herramientas/reparar_retirados.py            (dice qué haría)
    py herramientas/reparar_retirados.py --hacerlo  (lo hace)

QUÉ PASÓ
--------
La columna de retirados de la fuente tiene cuatro valores y el sistema daba
por retirado a cualquiera con algo escrito:

    (vacío)             corre
    (Scratched)         RETIRADO de verdad
    (Also-eligible)     lista de espera: puede correr
    (Main Track only)   corre si la carrera se sale de la grama

Los dos últimos no son retiros. Eso ya está arreglado en el código, pero
arreglar la causa no deshace lo ya hecho: los caballos que se marcaron mal
siguen marcados, y un caballo tachado que sí corrió le puede costar los
puntos a quien lo eligió.

QUÉ HACE, Y QUÉ NO
------------------
Vuelve a leer la fuente para cada jornada y compara. Sólo quita la marca
cuando la fuente dice HOY, con todas las letras, que ese caballo es
«(Also-eligible)» o «(Main Track only)» — que es la huella exacta del error.

NO toca a un caballo cuya casilla esté vacía, aunque figure retirado: eso
pudo ser un retiro de verdad cargado en su momento y que la fuente ya no
muestra. Entre dejar un retiro de más y borrar uno de verdad, se deja el de
más: un caballo tachado que corrió cuesta puntos a uno; uno sin tachar que
no corrió se los cuesta a todos los demás.

Tampoco marca retiros nuevos. Eso lo hace el vigilante, cada dos minutos.

Sin `--hacerlo` no cambia nada: sólo dice qué encontró.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.calendario import pista  # noqa: E402
from app.db import Sesion  # noqa: E402
from app.modelos import Jornada  # noqa: E402
from app.traer_programa import BASE, _pedir  # noqa: E402

# Lo que NO es un retiro, tal como lo escribe la fuente.
NO_SON_RETIROS = ("also-eligible", "main track only")


def _casillas_de(slug: str, fecha: str) -> dict[tuple[int, str], str]:
    """{(carrera, caballo): lo que dice su casilla de retirados}."""
    sopa = _pedir(f"{BASE}/{slug}/{fecha}")
    if sopa is None:
        return {}

    casillas: dict[tuple[int, str], str] = {}
    for tabla in sopa.find_all("table", class_="table-entries"):
        ancla = tabla.find_previous("a", class_="race-header")
        if ancla is None or not (ancla.get("id") or "").startswith("race-"):
            continue
        try:
            numero = int(ancla["id"].split("-")[-1])
        except ValueError:
            continue

        for fila in tabla.find_all("tr"):
            celdas = fila.find_all("td")
            if len(celdas) < 3:
                continue
            caballo = " ".join(celdas[1].get_text(" ").split())
            if not caballo or not caballo[0].isdigit():
                continue
            dice = ""
            for celda in celdas:
                if any("scratch" in c for c in (celda.get("class") or [])):
                    dice = " ".join(celda.get_text(" ").split()).lower()
                    break
            casillas[(numero, caballo.strip().upper())] = dice
    return casillas


def main() -> int:
    hacerlo = "--hacerlo" in sys.argv

    with Sesion() as s:
        jornadas = s.query(Jornada).all()
        if not jornadas:
            print("No hay jornadas que revisar.")
            return 0

        total = 0
        tocadas: set[int] = set()
        for j in jornadas:
            marcados = [
                (c, h) for c in j.carreras for h in c.caballos if h.retirado
            ]
            if not marcados:
                continue

            ficha = pista(j.fecha, j.hipodromo_codigo)
            slug = (ficha or {}).get("slug", "")
            if not slug:
                print(f"{j.hipodromo_codigo} {j.fecha}: no sé de dónde leerla, la salto.")
                continue

            print(f"{j.hipodromo_codigo} {j.fecha}: {len(marcados)} marcado(s) como retirado")
            casillas = _casillas_de(slug, j.fecha)
            if not casillas:
                print("  la fuente no contestó: la dejo como está")
                continue

            for carrera, caballo in marcados:
                dice = casillas.get((carrera.numero, caballo.numero.strip().upper()))
                if dice is None:
                    print(f"  {carrera.etiqueta} · #{caballo.numero}: ya no está en la fuente, lo dejo")
                    continue
                if "scratch" in dice:
                    print(f"  {carrera.etiqueta} · #{caballo.numero}: retiro de verdad, lo dejo")
                    continue
                if not any(falso in dice for falso in NO_SON_RETIROS):
                    print(f"  {carrera.etiqueta} · #{caballo.numero}: la casilla está vacía, lo dejo")
                    continue

                motivo = "lista de espera" if "also" in dice else "sólo pista principal"
                print(f"  {carrera.etiqueta} · #{caballo.numero}: NO estaba retirado ({motivo})")
                total += 1
                tocadas.add(j.id)
                if hacerlo:
                    caballo.retirado = False
                    caballo.retirado_utc = None

        # LOS PUNTOS SE VUELVEN A SACAR. Quitar la marca no basta: un caballo
        # retirado vale 0 para quien lo jugo, asi que mientras estuvo tachado
        # su casilla estaba en cero. Si se destacha y no se recalcula, la
        # tabla sigue enseñando el cero de un caballo que si corrio, que es
        # exactamente el daño que esto viene a deshacer.
        if hacerlo and tocadas:
            from app.puntos import recalcular_polla  # noqa: PLC0415

            s.flush()
            cuantas = 0
            for j in jornadas:
                if j.id not in tocadas:
                    continue
                for polla in j.pollas:
                    antes = polla.puntos
                    recalcular_polla(polla)
                    if polla.puntos != antes:
                        print(f"  {polla.etiqueta}: {antes} -> {polla.puntos} puntos")
                    cuantas += 1
            print(f"  recalculadas {cuantas} polla(s)")

        if hacerlo:
            s.commit()

    print()
    if not total:
        print("No hay ningún retiro falso guardado.")
        return 0
    if hacerlo:
        print(f"Quitada la marca a {total} caballo(s). Vuelve a mirar la tabla.")
    else:
        print(f"Hay {total} retiro(s) falso(s). Para quitarlos:")
        print("    py herramientas/reparar_retirados.py --hacerlo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
