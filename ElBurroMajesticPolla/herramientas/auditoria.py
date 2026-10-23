# -*- coding: utf-8 -*-
"""LA AUDITORÍA: busca lo que está mal AHORA, en esta máquina.

    py herramientas/auditoria.py

POR QUÉ NO BASTA CON LA PRUEBA DE EXTREMO A EXTREMO
---------------------------------------------------
Esa prueba comprueba que las REGLAS funcionan: que un empate paga a los dos,
que una combinación repetida rebota, que el pozo va al primero. Las corre
sobre una base que ella misma fabrica y borra al terminar.

Esto es otra cosa. Esto mira la base DE VERDAD, la que tiene los datos de la
gente, y busca cosas que no deberían estar ahí. Una regla puede estar bien
escrita y aun así haber quedado un desastre de antes: una jornada sin
carreras de cuando se cayó la conexión a mitad, una polla con cinco caballos
en vez de seis, dos jugadas idénticas de antes de que existiera el candado.

Las dos hacen falta, y no se sustituyen. Un sistema puede pasar todas las
pruebas y tener la base hecha un desastre.

NO CAMBIA NADA. Sólo mira y cuenta lo que ve.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.config import BURRO_DB, CARRERAS_POR_JORNADA  # noqa: E402
from app.db import Sesion  # noqa: E402
from app.dinero import MONEDAS  # noqa: E402
from app.horas import zona_valida  # noqa: E402
from app.modelos import (  # noqa: E402
    PAGO_PAGADO,
    POLLA_ACTIVA,
    Caballo,
    Carrera,
    Ganador,
    Jornada,
    Polla,
    Seleccion,
    Usuario,
)

hallazgos: list[tuple[str, str]] = []


def mal(que: str, detalle: str = "") -> None:
    hallazgos.append(("MAL", f"{que}{(' — ' + detalle) if detalle else ''}"))


def ojo(que: str, detalle: str = "") -> None:
    hallazgos.append(("OJO", f"{que}{(' — ' + detalle) if detalle else ''}"))


def revisar_usuarios(s) -> None:
    gente = s.query(Usuario).all()
    print(f"  {len(gente)} cuentas")

    # DOS CUENTAS QUE SE VEN IGUAL. Si existen "danny" y "Danny", en la
    # pantalla de cobros nadie sabe a quién le está cobrando.
    cuenta = Counter(u.usuario.casefold() for u in gente)
    for nombre, veces in cuenta.items():
        if veces > 1:
            iguales = [u.usuario for u in gente if u.usuario.casefold() == nombre]
            mal("dos cuentas que sólo se diferencian en mayúsculas", ", ".join(iguales))

    for u in gente:
        if u.es_admin and u.pollas:
            # El que reparte el monto no compite por él.
            mal(f"el administrador {u.usuario} tiene {len(u.pollas)} polla(s)")
        if u.es_admin and u.victorias:
            mal(f"el administrador {u.usuario} tiene {u.victorias} victoria(s)")
        if not u.clave_hash and not u.codigo_activacion:
            # Sin clave y sin código, esa persona no puede entrar nunca.
            mal(f"{u.usuario} no tiene clave NI código: no puede entrar")
        if u.zona_horaria and zona_valida(u.zona_horaria) != u.zona_horaria:
            ojo(f"{u.usuario} tiene una zona horaria que no existe", u.zona_horaria)

    # Victorias apuntadas que no casan con los ganadores guardados.
    for u in gente:
        ganadas = s.query(Ganador).filter(Ganador.id_usuario == u.id).count()
        if u.victorias != ganadas:
            mal(
                f"a {u.usuario} le cuadran mal las victorias",
                f"dice {u.victorias}, pero hay {ganadas} jornada(s) ganada(s)",
            )


def revisar_jornadas(s) -> None:
    jornadas = s.query(Jornada).all()
    print(f"  {len(jornadas)} jornadas")

    for j in jornadas:
        cuantas = len(j.carreras)
        if cuantas != CARRERAS_POR_JORNADA:
            mal(
                f"la jornada {j.id} ({j.hipodromo_codigo} {j.fecha}) tiene {cuantas} carreras",
                f"deben ser {CARRERAS_POR_JORNADA}",
            )

        ordenes = sorted(c.orden for c in j.carreras)
        if j.carreras and ordenes != list(range(1, cuantas + 1)):
            mal(f"la jornada {j.id} tiene las carreras mal numeradas", str(ordenes))

        sin_hora = [c.etiqueta for c in j.carreras if c.hora_utc is None]
        if sin_hora and j.estado != "borrador":
            mal(f"la jornada {j.id} está {j.estado} con carreras sin hora", ", ".join(sin_hora))

        sin_caballos = [c.etiqueta for c in j.carreras if not c.caballos]
        if sin_caballos and j.estado != "borrador":
            mal(
                f"la jornada {j.id} está {j.estado} con carreras sin caballos",
                ", ".join(sin_caballos),
            )

        if j.moneda not in MONEDAS:
            mal(f"la jornada {j.id} tiene una moneda rara", j.moneda)

        if j.estado != "borrador" and j.cierre_utc is None:
            mal(f"la jornada {j.id} está {j.estado} y no tiene hora de cierre")

        # El cierre tiene que ser la salida de la 1a de las 6.
        primera = next((c for c in j.carreras if c.orden == 1), None)
        if primera and primera.hora_utc and j.cierre_utc != primera.hora_utc:
            mal(
                f"la jornada {j.id} cierra a una hora que no es la de su 1ª carrera",
                f"cierre {j.cierre_utc} · 1ª {primera.hora_utc}",
            )


def revisar_pollas(s) -> None:
    pollas = s.query(Polla).all()
    activas = [p for p in pollas if p.estado == POLLA_ACTIVA]
    print(f"  {len(pollas)} pollas ({len(activas)} activas)")

    for p in pollas:
        cuantas = len(p.selecciones)
        if cuantas != CARRERAS_POR_JORNADA:
            mal(
                f"la polla {p.etiqueta} tiene {cuantas} caballos",
                f"deben ser {CARRERAS_POR_JORNADA}",
            )

        ordenes = sorted(sel.orden for sel in p.selecciones)
        if p.selecciones and ordenes != list(range(1, cuantas + 1)):
            mal(f"la polla {p.etiqueta} tiene las carreras mal numeradas", str(ordenes))

        # Un caballo elegido que no corre en esa carrera.
        por_orden = {c.orden: c for c in p.jornada.carreras}
        for sel in p.selecciones:
            carrera = por_orden.get(sel.orden)
            if carrera is None:
                mal(f"la polla {p.etiqueta} apunta a una carrera que no existe", str(sel.orden))
                continue
            numeros = {c.numero.strip().upper() for c in carrera.caballos}
            if carrera.caballos and sel.numero_caballo.strip().upper() not in numeros:
                mal(
                    f"la polla {p.etiqueta} jugó un caballo que no corre en esa carrera",
                    f"{sel.numero_caballo} en la {sel.orden}ª",
                )

        if p.pago_estado == PAGO_PAGADO and p.estado != POLLA_ACTIVA:
            ojo(f"la polla {p.etiqueta} está {p.estado} pero figura pagada")

    # DOS JUGADAS IDENTICAS EN LA MISMA JORNADA. Hay un candado en la base,
    # pero una de antes del candado seguiria ahi.
    firmas: dict[tuple, list[str]] = {}
    for p in activas:
        firmas.setdefault((p.id_jornada, p.firma), []).append(p.etiqueta)
    for (id_j, _), etiquetas in firmas.items():
        if len(etiquetas) > 1:
            mal(
                f"en la jornada {id_j} hay jugadas idénticas",
                ", ".join(etiquetas),
            )


def revisar_resultados(s) -> None:
    carreras = s.query(Carrera).all()
    con_resultado = [c for c in carreras if c.resultado is not None]
    print(f"  {len(carreras)} carreras ({len(con_resultado)} con llegada cargada)")

    for c in con_resultado:
        try:
            puestos = json.loads(c.resultado.puestos_json or "{}")
        except Exception:
            mal(f"la llegada de {c.etiqueta} no se puede leer")
            continue

        numeros = {h.numero.strip().upper() for h in c.caballos}
        for numero, puesto in puestos.items():
            if c.caballos and str(numero).strip().upper() not in numeros:
                mal(
                    f"la llegada de {c.etiqueta} nombra un caballo que no corrió",
                    str(numero),
                )
            if not isinstance(puesto, int) or puesto < 1:
                mal(f"la llegada de {c.etiqueta} tiene un puesto raro", f"{numero}: {puesto}")

        # Un caballo retirado no puede figurar en la llegada.
        fuera = {h.numero.strip().upper() for h in c.caballos if h.retirado}
        colados = [n for n in puestos if str(n).strip().upper() in fuera]
        if colados:
            mal(f"en {c.etiqueta} llegó un caballo que estaba retirado", ", ".join(colados))


def revisar_premios(s) -> None:
    for j in s.query(Jornada).all():
        ganadores = s.query(Ganador).filter(Ganador.id_jornada == j.id).all()
        if not ganadores:
            continue
        repartido = round(sum(float(g.premio or 0) for g in ganadores), 2)
        pozo = round(float(j.pozo or 0), 2)
        if repartido != pozo:
            mal(
                f"en la jornada {j.id} lo repartido no da el monto",
                f"repartido {repartido} · monto {pozo}",
            )
        puntos = {g.puntos for g in ganadores}
        if len(puntos) > 1:
            mal(f"en la jornada {j.id} los ganadores tienen puntos distintos", str(puntos))


def revisar_huerfanos(s) -> None:
    sueltas = s.query(Carrera).filter(~Carrera.id_jornada.in_(s.query(Jornada.id))).count()
    if sueltas:
        mal(f"hay {sueltas} carrera(s) sin jornada")
    caballos = s.query(Caballo).filter(~Caballo.id_carrera.in_(s.query(Carrera.id))).count()
    if caballos:
        mal(f"hay {caballos} caballo(s) sin carrera")
    selecciones = s.query(Seleccion).filter(~Seleccion.id_polla.in_(s.query(Polla.id))).count()
    if selecciones:
        mal(f"hay {selecciones} jugada(s) sin polla")


def main() -> int:
    print()
    print("AUDITORÍA DE EL BURRO MAJESTIC")
    print(f"Base: {BURRO_DB}")
    if not BURRO_DB.exists():
        print("No existe esa base. No hay nada que auditar.")
        return 2
    print("-" * 70)

    with Sesion() as s:
        print("Cuentas:")
        revisar_usuarios(s)
        print("Jornadas:")
        revisar_jornadas(s)
        print("Pollas:")
        revisar_pollas(s)
        print("Llegadas:")
        revisar_resultados(s)
        print("Premios:")
        revisar_premios(s)
        print("Sueltos:")
        revisar_huerfanos(s)

    print("-" * 70)
    if not hallazgos:
        print("NO SE ENCONTRÓ NADA. Los datos están sanos.")
        print()
        print("Ojo con lo que esto NO mira: si una pantalla se ve rara, si un")
        print("aviso no llegó o si una regla está mal escrita, eso no sale")
        print("aquí. Para las reglas está prueba_extremo_a_extremo.py.")
        return 0

    graves = [h for h in hallazgos if h[0] == "MAL"]
    avisos = [h for h in hallazgos if h[0] == "OJO"]
    print(f"{len(graves)} cosa(s) mal y {len(avisos)} para mirar:")
    print()
    for clase, texto in hallazgos:
        print(f"  {clase}  {texto}")
    return 1 if graves else 0


if __name__ == "__main__":
    raise SystemExit(main())
