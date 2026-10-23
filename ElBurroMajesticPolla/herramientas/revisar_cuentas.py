# -*- coding: utf-8 -*-
"""¿POR QUÉ NO ENTRA? Mira las cuentas de esta máquina y lo dice.

    py herramientas/revisar_cuentas.py
    py herramientas/revisar_cuentas.py danny          (probar un usuario)
    py herramientas/revisar_cuentas.py danny 1234     (probar usuario y clave)

Esto no cambia nada: solo mira y cuenta lo que ve. Sirve para cuando alguien
dice «mi clave no sirve» y hay que averiguar cuál de las cosas pasó, que casi
siempre es una de estas cuatro:

    1. La base de datos de esta máquina está vacía. Pasa al mudarse a otro
       servidor y subir el programa sin subir `datos/burro.db`: el programa
       crea una base nueva, en blanco, y entonces no existe ninguna cuenta.
    2. La cuenta existe pero no tiene clave todavía. Hay que entrar con el
       CÓDIGO en lugar de la clave, no con la que se usaba antes.
    3. El nombre no está escrito igual. El usuario distingue mayúsculas:
       «Danny» y «danny» no son el mismo.
    4. La clave de verdad no es esa.

Para las cuatro, aquí abajo sale cuál es.
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import BURRO_DB  # noqa: E402
from app.db import Sesion  # noqa: E402
from app.modelos import Jornada, Polla, Usuario  # noqa: E402
from app.seguridad import clave_correcta  # noqa: E402


def _raya() -> None:
    print("-" * 68)


def todas() -> int:
    print(f"Base de datos: {BURRO_DB}")
    print(f"¿Existe el archivo?: {'sí' if BURRO_DB.exists() else 'NO'}")
    if BURRO_DB.exists():
        print(f"Tamaño: {BURRO_DB.stat().st_size / 1024:.1f} KB")
    _raya()

    with Sesion() as s:
        gente = s.query(Usuario).order_by(Usuario.usuario).all()
        if not gente:
            print("NO HAY NINGUNA CUENTA EN ESTA BASE.")
            print()
            print("Es una base nueva y vacía. Si vienes de otra máquina, lo que")
            print("falta es el archivo de la base:")
            print(f"    {BURRO_DB}")
            print("Cópialo desde la máquina de antes y vuelve a arrancar.")
            print()
            print("Si empiezas de cero, crea el administrador con:")
            print('    py herramientas/crear_admin.py danny "Tu Nombre" +58412... Venezuela')
            return 1

        print(f"{len(gente)} cuenta(s):")
        print()
        print(f"  {'USUARIO':<18} {'CLAVE':<14} {'TIPO':<9} {'ACTIVA':<7} CÓDIGO")
        for u in gente:
            tiene = "puesta" if u.clave_hash else "SIN PONER"
            quien = "admin" if u.es_admin else "jugador"
            viva = "sí" if u.activo else "NO"
            codigo = u.codigo_activacion if not u.clave_hash else "—"
            print(f"  {u.usuario:<18} {tiene:<14} {quien:<9} {viva:<7} {codigo}")

        sin_clave = [u for u in gente if not u.clave_hash]
        if sin_clave:
            print()
            print("OJO: estas cuentas todavía no tienen clave:")
            for u in sin_clave:
                print(f"  · {u.usuario} entra con su usuario y el código "
                      f"{u.codigo_activacion} EN LUGAR DE LA CLAVE,")
                print("    y ahí mismo pone la que quiera.")

        _raya()
        print(f"Jornadas: {s.query(Jornada).count()} · Pollas: {s.query(Polla).count()}")
    return 0


def uno(nombre: str, clave: str | None) -> int:
    with Sesion() as s:
        exacto = s.query(Usuario).filter(Usuario.usuario == nombre).one_or_none()
        if exacto is not None and exacto.usuario != nombre:
            exacto = None

        if exacto is None:
            print(f"No hay ninguna cuenta que se llame exactamente «{nombre}».")
            parecidos = [
                u.usuario
                for u in s.query(Usuario).all()
                if u.usuario.casefold() == nombre.casefold()
            ]
            if parecidos:
                print()
                print("PERO SÍ HAY UNA QUE SE ESCRIBE CASI IGUAL:")
                for p in parecidos:
                    print(f"    {p}")
                print()
                print("El usuario distingue mayúsculas de minúsculas. Escríbelo")
                print("tal cual sale arriba.")
            return 1

        print(f"Cuenta: {exacto.usuario}")
        print(f"  Nombre:     {exacto.nombre_real}")
        print(f"  Tipo:       {'administrador' if exacto.es_admin else 'jugador'}")
        print(f"  Habilitada: {'sí' if exacto.activo else 'NO — no puede entrar'}")
        print(f"  Clave:      {'puesta' if exacto.clave_hash else 'SIN PONER'}")

        if not exacto.clave_hash:
            print()
            print("ESTA CUENTA NO TIENE CLAVE TODAVÍA.")
            print("No entra con la de antes. Entra con su usuario y, en lugar de")
            print(f"la clave, este código:   {exacto.codigo_activacion}")
            print("Ahí mismo le va a pedir que ponga una clave nueva.")
            return 1

        if clave is None:
            print()
            print("Para probar una clave:")
            print(f"    py herramientas/revisar_cuentas.py {nombre} LA-CLAVE")
            return 0

        if clave_correcta(clave, exacto.clave_hash):
            print()
            print("ESA CLAVE SÍ ES LA SUYA. Si aun así no entra por la web, el")
            print("problema no es la clave: mira que el navegador acepte las")
            print("cookies y que la dirección sea la del servidor, no otra.")
            return 0

        print()
        print("ESA CLAVE NO ES LA SUYA.")
        print("Si se le olvidó: entra como administrador, ve a Usuarios, ábrelo")
        print("y pulsa «Reiniciar su clave». Sale un código nuevo con el que")
        print("vuelve a entrar y pone otra, sin perder su historial.")
        return 1


def main() -> int:
    argumentos = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not argumentos:
        return todas()
    return uno(argumentos[0], argumentos[1] if len(argumentos) > 1 else None)


if __name__ == "__main__":
    raise SystemExit(main())
