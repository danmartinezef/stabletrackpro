# -*- coding: utf-8 -*-
"""Cuando retiran un caballo, la apuesta pasa al siguiente de la lista.

LA REGLA, EN UNA FRASE
----------------------
Si retiran tu caballo ANTES de que corra esa carrera, tu apuesta no se
pierde: pasa al SIGUIENTE NUMERO de la lista. Si ese tambien esta
retirado, al siguiente, y asi hasta encontrar uno que corra.

POR QUE ESTO Y NO UN CERO
-------------------------
El que juega no retira el caballo: lo retira el hipodromo, muchas veces
horas despues de que el pago ya esta hecho. Cobrarle una carrera en cero
por algo que no decidio es castigarlo por tener mala suerte. Pasandolo al
siguiente, sigue jugando las seis.

AQUI HUBO UNA REGLA MAS, Y SE FUE
---------------------------------
Mientras no se podian repetir combinaciones, al pasar la apuesta habia
que saltarse los numeros que dejarian esa polla identica a otra. Ya se
pueden repetir, asi que no hay nada que esquivar: se coge el siguiente
que corra y punto.

DOS COSAS QUE NO SON ESTO
-------------------------
- Si SUSPENDEN la carrera, no hay a quien pasar la apuesta: esa carrera
  vale CERO PARA TODOS, no solo para uno. Nadie sale perjudicado respecto
  a los demas, que es lo que importa.
- Si la carrera YA ARRANCO, no hay traspaso: un retiro cantado con el
  caballo en el aparato, o despues, vale cero y ya. El corte es el
  ARRANQUE DE VERDAD, que lo dice la casa de apuestas (TVG), no la hora
  del programa: las carreras salen casi siempre unos minutos tarde. Si
  TVG no contesta, vale la hora del programa.

CUANDO SE HACE
--------------
En cuanto se sabe del retiro: cuando el vigilante lo lee de la casa de
apuestas, o cuando el administrador lo marca a mano. Nunca despues de que
la carrera haya corrido.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.horas import ahora_utc
from app.retirados_tvg import ARRANCADA, ESPERANDO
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


def _se_puede_tocar(carrera: Carrera, estado_real: str = "") -> bool:
    """Solo ANTES de que esa carrera arranque.

    EL ARRANQUE DE VERDAD, si se sabe. `estado_real` es lo que dice la casa
    de apuestas de esa carrera (ver `retirados_tvg.estados_de`): si todavia
    no salio, se traspasa aunque ya haya pasado la hora del programa -casi
    siempre salen unos minutos tarde, y un retiro en ese rato no puede dejar
    al jugador sin caballo-; si ya salio, no. Sin ese dato, vale la hora del
    programa, como antes.

    EL CORTE ES LA HORA DE SALIDA, no la de los resultados. Parece lo
    mismo y no lo es: entre que larga una carrera y que se cargan sus
    llegadas pasan varios minutos, y en ese rato puede aparecer un retiro
    de los de ultima hora -los que se cantan con el caballo ya en el
    aparato. Mirando solo los resultados, esos se habrian traspasado, que
    es justo lo que no debe pasar: retirado durante o despues de correr,
    la carrera vale cero y ya.
    """
    if carrera.estado == CARRERA_CANCELADA:
        return False  # suspendida: cero para todos, no hay a donde pasar
    if carrera.resultado is not None or carrera.estado == "corrida":
        return False  # ya llego: lo que paso, paso
    if estado_real in ARRANCADA:
        return False  # la casa de apuestas dice que ya salio
    if estado_real in ESPERANDO:
        return True  # todavia no sale, aunque el programa diga que si
    if carrera.hora_utc is not None and carrera.hora_utc <= ahora_utc():
        return False  # ya arranco, aunque todavia no se sepa como quedo
    return True


def _retirados_de(carrera: Carrera) -> set[str]:
    return {c.numero.strip().upper() for c in carrera.caballos if c.retirado}


def pasar_los_retirados(
    db: Session, jornada: Jornada, estados: dict[int, str] | None = None
) -> list[dict]:
    """Mueve cada apuesta que se quedo sin caballo. Devuelve lo que movio.

    `estados`: {numero de carrera: estado en la casa de apuestas}, para
    cortar en el arranque de verdad. Sin el, la hora del programa.
    """
    estados = estados or {}
    movidas: list[dict] = []

    activas = sorted(
        (p for p in jornada.pollas if p.estado == POLLA_ACTIVA),
        key=lambda p: p.id or 0,
    )

    for polla in activas:
        cambio = False
        for sel in polla.selecciones:
            carrera = sel.carrera
            if carrera is None or not _se_puede_tocar(
                carrera, estados.get(carrera.numero, "")
            ):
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
            elegido = next((n for n in vueltas if n not in fuera), None)
            if elegido is None:
                # No corre NI UNO. No pasa en la practica; si pasara, la
                # jugada se queda como estaba. Mejor eso que inventarse un
                # caballo que no existe.
                continue

            caballo = next(
                (c for c in lista if c.numero.strip().upper() == elegido), None
            )
            # De donde venia, para poder ensenarlo y para poder explicarlo si
            # alguien reclama. Solo la primera vez: si lo mueven dos veces, el
            # origen sigue siendo el caballo que el eligio.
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
            sel.numero_caballo = elegido
            sel.nombre_caballo = caballo.nombre if caballo else ""
            cambio = True

        if cambio:
            db.flush()

    return movidas
