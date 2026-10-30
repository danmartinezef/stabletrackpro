# -*- coding: utf-8 -*-
"""Cuando retiran un caballo, la apuesta pasa al siguiente de la lista.

LA REGLA, EN UNA FRASE
----------------------
Si retiran tu caballo ANTES de que arranque esa carrera, tu apuesta no se
pierde: pasa al SIGUIENTE NUMERO de la lista. Si ese tambien esta retirado,
al siguiente, y asi. Si al pasarlo tu polla quedaria EXACTAMENTE IGUAL que
la de otro, se salta ese y sigue, porque dos pollas iguales no pueden
existir.

POR QUE ESTO Y NO UN CERO
-------------------------
El que juega no retira el caballo: lo retira el hipodromo, muchas veces
horas despues de que el pago ya esta hecho. Cobrarle una carrera en cero
por algo que no decidio es castigarlo por tener mala suerte. Pasandolo al
siguiente, sigue jugando las seis.

DOS COSAS QUE NO SON ESTO
-------------------------
- Si SUSPENDEN la carrera, no hay a quien pasar la apuesta: esa carrera
  vale CERO PARA TODOS, no solo para uno. Nadie sale perjudicado respecto
  a los demas, que es lo que importa.
- Si el caballo cae con la carrera YA CORRIDA, no hay traspaso: lo que
  paso, paso.

CUANDO SE HACE
--------------
En cuanto se sabe del retiro: cuando el vigilante lo lee de la casa de
apuestas, o cuando el administrador lo marca a mano. Nunca despues de que
la carrera haya corrido.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.jugadas import firma_de
from app.modelos import (
    CARRERA_CANCELADA,
    POLLA_ACTIVA,
    Carrera,
    Jornada,
)


def _orden_de_lista(numero: str) -> tuple[int, str]:
    """Para recorrer los caballos como estan en el programa: 1, 2, 3... 1A.

    Los numeros se comparan como NUMEROS -el 10 va detras del 9, no entre el
    1 y el 2- y las letras de los acoplados van detras de su numero.
    """
    limpio = (numero or "").strip().upper()
    cifras = ""
    for ch in limpio:
        if ch.isdigit():
            cifras += ch
        else:
            break
    return (int(cifras) if cifras else 9999, limpio)


def _se_puede_tocar(carrera: Carrera) -> bool:
    """Solo mientras esa carrera no haya corrido."""
    if carrera.estado == CARRERA_CANCELADA:
        return False  # suspendida: cero para todos, no hay a donde pasar
    if carrera.resultado is not None:
        return False  # ya llego: lo que paso, paso
    return carrera.estado != "corrida"


def _retirados_de(carrera: Carrera) -> set[str]:
    return {c.numero.strip().upper() for c in carrera.caballos if c.retirado}


def pasar_los_retirados(db: Session, jornada: Jornada) -> list[dict]:
    """Mueve cada apuesta que se quedo sin caballo. Devuelve lo que movio.

    Se hace polla por polla y EN ORDEN DE ID -la que se jugo antes, antes-
    para que el resultado sea siempre el mismo y no dependa de en que orden
    las lea la base. Si dos pollas se quedan sin caballo en la misma
    carrera, la primera se lleva el siguiente numero libre y la segunda el
    de despues.
    """
    movidas: list[dict] = []

    # Las firmas que ya existen. Se va actualizando sobre la marcha: si una
    # polla se mueve, su firma nueva pasa a estar ocupada para las demas.
    tomadas = {
        p.firma for p in jornada.pollas if p.estado == POLLA_ACTIVA and p.firma
    }

    activas = sorted(
        (p for p in jornada.pollas if p.estado == POLLA_ACTIVA),
        key=lambda p: p.id or 0,
    )

    for polla in activas:
        cambio = False
        for sel in polla.selecciones:
            carrera = sel.carrera
            if carrera is None or not _se_puede_tocar(carrera):
                continue

            fuera = _retirados_de(carrera)
            actual = (sel.numero_caballo or "").strip().upper()
            if actual not in fuera:
                continue  # su caballo sigue corriendo

            lista = sorted(carrera.caballos, key=lambda c: _orden_de_lista(c.numero))
            numeros = [c.numero.strip().upper() for c in lista]
            if actual not in numeros:
                continue

            # Se mira DESPUES del suyo y se da la vuelta al llegar al final:
            # asi siempre queda por donde seguir buscando.
            desde = numeros.index(actual)
            vueltas = numeros[desde + 1 :] + numeros[:desde]

            elegido = None
            firma_nueva = None
            for candidato in vueltas:
                if candidato in fuera:
                    continue  # ese tambien esta retirado
                prueba = [
                    (s.orden, candidato if s is sel else s.numero_caballo)
                    for s in polla.selecciones
                ]
                f = firma_de(prueba)
                if f in tomadas:
                    continue  # quedaria igual que otra polla: al siguiente
                elegido, firma_nueva = candidato, f
                break

            if elegido is None:
                # NO HAY NINGUNA COMBINACION LIBRE. Pasa cuando quedan pocos
                # caballos corriendo y muchas pollas: mires donde mires, la
                # suya queda igual que la de alguien.
                #
                # Entonces manda la regla principal -no perder la carrera- y
                # se le da el PRIMER numero que siga corriendo, aunque su
                # polla quede igual que otra. Es la unica excepcion a lo de
                # que no haya dos pollas iguales, y se admite porque la
                # alternativa es peor: dejarlo con un caballo que no corre y
                # cobrarle la carrera en cero por algo que el no decidio.
                #
                # Las dos pollas iguales no se estorban: si ganan, ganan las
                # dos y el monto se parte, que es lo que ya pasa con
                # cualquier empate.
                elegido = next((c for c in vueltas if c not in fuera), None)
                if elegido is None:
                    continue  # no corre NI UNO: no hay nada que hacer
                firma_nueva = firma_de(
                    [
                        (s.orden, elegido if s is sel else s.numero_caballo)
                        for s in polla.selecciones
                    ]
                )
                # Queda marcada: la igualo el sistema, no el jugador. Es lo
                # que la deja pasar por delante de la regla de la base.
                polla.forzada = True

            caballo = next(
                (c for c in lista if c.numero.strip().upper() == elegido), None
            )
            # De donde venia, para poder ensenarlo y para poder explicarlo
            # si alguien reclama. Solo la primera vez: si lo mueven dos
            # veces, el origen sigue siendo el caballo que el eligio.
            if not sel.numero_original:
                sel.numero_original = sel.numero_caballo
            movidas.append(
                {
                    "polla": polla.etiqueta,
                    "carrera": carrera.orden,
                    "de": sel.numero_caballo,
                    "a": elegido,
                }
            )
            tomadas.discard(polla.firma)
            sel.numero_caballo = elegido
            sel.nombre_caballo = caballo.nombre if caballo else ""
            polla.firma = firma_nueva
            tomadas.add(firma_nueva)
            cambio = True

        if cambio:
            db.flush()

    return movidas
