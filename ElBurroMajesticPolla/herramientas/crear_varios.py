# -*- coding: utf-8 -*-
"""CREA VARIOS JUGADORES DE UNA VEZ, con sus códigos.

    py herramientas/crear_varios.py gente.txt
    py herramientas/crear_varios.py gente.txt --probar

Sirve para arrancar: en vez de abrir la pantalla de Usuarios veinte veces,
se escribe la lista una vez y salen los veinte códigos juntos, listos para
repartir por WhatsApp.

CÓMO SE ESCRIBE LA LISTA
------------------------
Un jugador por línea. El usuario y el nombre, separados por coma; el teléfono
si se tiene. Las líneas en blanco y las que empiezan por # se saltan, así que
se pueden dejar notas.

    # los de siempre
    JuanPerez,   Juan Pérez,        +573001112233
    MariaG,      María González,    +573004445566
    Pedro,       Pedro Ramírez

CON --probar NO CREA NADA: lee la lista, dice qué encontraría mal y se va.
Conviene correrlo así la primera vez: es más fácil arreglar una coma que
veinte cuentas a medio hacer.

NO PISA NADA. Si un usuario ya existe, se salta y lo dice; los demás se crean
igual. Y si dos líneas se llaman casi igual —«danny» y «Danny»—, se para
antes de crear ninguna: dos cuentas que se ven iguales acaban en un cobro al
equivocado.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.db import Sesion, crear_tablas  # noqa: E402
from app.modelos import Usuario  # noqa: E402
from app.rutas.admin import FORMA_DEL_USUARIO  # noqa: E402
from app.seguridad import codigo_nuevo  # noqa: E402

PAIS = "Colombia"
ZONA = "America/Bogota"


def leer(ruta: Path) -> tuple[list[dict], list[str]]:
    """La lista, y lo que esté mal escrito."""
    filas, quejas = [], []
    for numero, cruda in enumerate(ruta.read_text(encoding="utf-8").splitlines(), start=1):
        linea = cruda.strip()
        if not linea or linea.startswith("#"):
            continue

        partes = [p.strip() for p in linea.split(",")]
        if len(partes) < 2 or not partes[0] or not partes[1]:
            quejas.append(f"línea {numero}: hace falta usuario y nombre — «{linea}»")
            continue

        usuario, nombre = partes[0], partes[1]
        telefono = partes[2] if len(partes) > 2 else ""

        if not FORMA_DEL_USUARIO.match(usuario):
            quejas.append(
                f"línea {numero}: «{usuario}» no sirve como usuario "
                "(de 3 a 40 letras o números, sin espacios ni acentos)"
            )
            continue
        if len(nombre) < 3:
            quejas.append(f"línea {numero}: el nombre «{nombre}» es muy corto")
            continue

        filas.append(
            {"usuario": usuario, "nombre": nombre, "telefono": telefono, "linea": numero}
        )

    # Dos que se ven iguales, dentro de la propia lista.
    vistos: dict[str, int] = {}
    for f in filas:
        clave = f["usuario"].casefold()
        if clave in vistos:
            quejas.append(
                f"línea {f['linea']}: «{f['usuario']}» se parece demasiado a la "
                f"de la línea {vistos[clave]} — sólo cambian las mayúsculas"
            )
        vistos[clave] = f["linea"]

    return filas, quejas


def main() -> int:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    solo_probar = "--probar" in sys.argv
    if not argumentos:
        print(__doc__)
        return 2

    ruta = Path(argumentos[0])
    if not ruta.is_absolute():
        ruta = Path.cwd() / ruta
    if not ruta.exists():
        print(f"No encuentro el archivo: {ruta}")
        return 2

    filas, quejas = leer(ruta)
    if quejas:
        print("LA LISTA TIENE COSAS MAL. No se crea nada hasta arreglarlas:")
        for q in quejas:
            print(f"  · {q}")
        return 1
    if not filas:
        print("La lista está vacía.")
        return 2

    print(f"{len(filas)} jugador(es) en la lista.")
    crear_tablas()

    with Sesion() as s:
        # Los que ya están, antes de tocar nada.
        de_antes = {u.usuario.casefold(): u.usuario for u in s.query(Usuario).all()}
        nuevos = [f for f in filas if f["usuario"].casefold() not in de_antes]
        repetidos = [f for f in filas if f["usuario"].casefold() in de_antes]

        for f in repetidos:
            print(f"  ya existe, lo salto: {de_antes[f['usuario'].casefold()]}")

        if solo_probar:
            print()
            print(f"PRUEBA: se crearían {len(nuevos)}, se saltarían {len(repetidos)}.")
            print("No se creó ninguna cuenta. Quita --probar para crearlas.")
            return 0

        if not nuevos:
            print("No hay nada que crear.")
            return 0

        usados = {u.codigo_activacion for u in s.query(Usuario).all()}
        hechos = []
        for f in nuevos:
            codigo = codigo_nuevo()
            while codigo in usados:
                codigo = codigo_nuevo()
            usados.add(codigo)

            s.add(
                Usuario(
                    usuario=f["usuario"],
                    nombre_real=f["nombre"],
                    telefono=f["telefono"],
                    pais=PAIS,
                    zona_horaria=ZONA,
                    clave_hash="",
                    codigo_activacion=codigo,
                    es_admin=False,
                    activo=True,
                )
            )
            hechos.append((f["usuario"], f["nombre"], codigo))
        s.commit()

    print()
    print("=" * 62)
    print("LISTO. Pásale a cada uno SU código:")
    print()
    for usuario, nombre, codigo in hechos:
        print(f"  {usuario:<20} {codigo:<12} {nombre}")
    print()
    print("Cada uno entra con su usuario y ese código EN LUGAR DE LA CLAVE, y")
    print("ahí mismo pone la suya. El código es de un solo uso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
