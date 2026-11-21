# -*- coding: utf-8 -*-
"""EL QUE MIRA LA JORNADA DEL DÍA, MINUTO A MINUTO.

El otro vigilante —el del programa— mira cada tres horas y trae lo que va a
correr dentro de unos días. Este mira lo que está corriendo HOY, y por eso va
mucho más rápido: cada minuto.

QUÉ PROBLEMA RESUELVE
---------------------
Que los retiros de última hora y los resultados entraran porque alguien
pulsaba un botón. Lo primero falla callado: si nadie pulsa, un caballo que ya
no corre se queda en la pizarra y alguien lo juega. Lo segundo es peor,
porque la gente está esperando: termina una carrera y la tabla no cambia
hasta que al administrador le da por mirar el teléfono.

Así que no hay botón. Mientras haya una jornada abierta o cerrada del día de
hoy, esto la mira solo y hace tres cosas:

    RETIROS      marca el caballo que ya no corre, leidos de la casa de
                 apuestas, que es quien los sabe (`retirados_tvg.py`), mas
                 los que marque la pagina del programa. Nunca lo des-marca: si
                 quedó fuera, se queda fuera. Devolverlo a la carrera por un
                 dato que llegó a medias sería darle puntos a quien no los
                 tiene.
    LLEGADAS     carga el 1º, 2º y 3º en cuanto aparecen -de TVG o de la
                 pagina del programa, la primera que los tenga-, vuelve a calcular
                 los puntos de todas las pollas y manda la tabla al grupo con
                 su PDF.
    HORAS        si el hipódromo mueve una carrera, se mueve también aquí.
    EL CIERRE    en cuanto larga la 1ª de las seis, sella la jornada y manda
                 al grupo la hoja sellada con su PDF. La polla ya se cerraba
                 sola a esa hora; lo que no salía era el aviso.
    LA CUENTA    cuando las seis están resueltas Y ya se cerraron los cobros,
                 hace la cuenta final: ganadores, monto repartido, victorias,
                 y los resultados al grupo. Espera a los cobros a propósito;
                 el por qué está en `app/cuenta_final.py`.

LOS EMPATES SALEN SOLOS
-----------------------
El puesto no se lee del orden de las filas sino de lo que pagó cada caballo
(ver `traer_programa.resultados_de`). Cuando dos llegan juntos, los dos cobran
como ganador y los dos quedan en el puesto 1: el empate se carga solo, con sus
5 puntos para cada uno, que es la regla de esta polla.

CUÁNDO TRABAJA Y CUÁNDO NO
--------------------------
Solo cuando hay algo que mirar: una jornada de hoy o de ayer -una pista
americana sigue corriendo su tarjeta cuando aqui ya es manana-, abierta o
cerrada. Si no
hay ninguna, se duerme. No tiene sentido pedirle la misma página a nadie un
martes a las tres de la mañana.
"""
from __future__ import annotations

import asyncio
import json
import threading
from datetime import date, datetime, timedelta

# Cada minuto, COMO RESPALDO. Lo normal es que TVG avise en vivo (ver
# `app/escucha_tvg.py`) y la vuelta se haga en ese momento.
CADA_SEGUNDOS = 60

# Lo despierta el aviso en vivo de TVG.
despertar = asyncio.Event()
# El aviso de arranque lo puede dar la vuelta o el arranque rapido (Stake o
# NYRA): con el candado no salen dos.
_candado_arranque = threading.Lock()
# Tras una vuelta despertada, otra a los pocos segundos: la llegada oficial
# puede tardar un poco mas en salir en la pagina de TVG que en el aviso.
OTRA_VUELTA_EN = 15

ultima_vuelta: dict = {
    "cuando": None,
    "jornadas": 0,
    "retiros": 0,
    "llegadas": 0,
    "cerradas": 0,
    "cuentas": 0,
    "error": "",
}


def _una_vuelta() -> None:
    """Mira las jornadas de hoy y de ayer. En un hilo: las peticiones esperan."""
    from app import avisos, calendario
    from app.db import Sesion
    from app.horas import ahora_utc
    from app.modelos import (
        CARRERA_CORRIDA,
        JORNADA_ABIERTA,
        JORNADA_CERRADA,
        Aviso,
        Caballo,
        Jornada,
        Resultado,
    )
    from app.jugadas import minutos_antes, reabierta
    from app.puntos import hay_empate, recalcular_polla
    from app.retirados_tvg import cuotas_de as cuotas_tvg
    from app.retirados_tvg import estados_de as estados_tvg
    from app.retirados_tvg import resultados_de as resultados_tvg
    from app.retirados_tvg import retirados_de
    from app.traspaso import pasar_los_retirados
    from app.traer_programa import carreras_de, resultados_de

    # HOY Y AYER, por la misma razon que la cuenta final: el dia del servidor
    # cambia a medianoche en Londres, que es media tarde en America. Mirando
    # solo hoy, una jornada que empieza de noche se quedaba sin vigilante a
    # mitad de camino: ni retiros ni llegadas de las ultimas carreras.
    ayer = date.today() - timedelta(days=1)
    dias = [date.today().isoformat(), ayer.isoformat()]
    retiros = llegadas = 0
    cuantas = 0

    with Sesion() as db:
        jornadas = (
            db.query(Jornada)
            .filter(
                Jornada.fecha.in_(dias),
                Jornada.estado.in_([JORNADA_ABIERTA, JORNADA_CERRADA]),
            )
            .all()
        )
        cuantas = len(jornadas)
        from app import escucha_tvg, salida_real

        escucha_tvg.pistas = {(j.hipodromo_codigo or "").upper() for j in jornadas}
        salida_real.pistas = {salida_real.normalizar(j.hipodromo_nombre) for j in jornadas}

        for jornada in jornadas:
            ficha = calendario.pista(jornada.fecha, jornada.hipodromo_codigo)
            slug = ficha.get("slug") if ficha else ""

            # LO DE AFUERA, PRIMERO, Y LA BASE DESPUES. Antes estas preguntas
            # a TVG y a la pagina iban mezcladas con los cambios en la base, y
            # la base quedaba ocupada para escribir los ~10 s que tardaban: el
            # 20 nov el arranque rapido de la 5a (Stake la marco a las 4:11:10)
            # no pudo guardar su aviso y salio 14 s tarde. Y un jugador que
            # sellara su polla en ese rato tambien esperaba. Ahora se pregunta
            # todo antes de tocar nada.
            de_la_casa = retirados_de(jornada.hipodromo_codigo, jornada.fecha)
            del_programa = (
                carreras_de(slug, jornada.fecha, jornada.hipodromo_codigo) if slug else []
            )
            cuotas = cuotas_tvg(jornada.hipodromo_codigo, jornada.fecha)
            estados_de_tvg = estados_tvg(jornada.hipodromo_codigo, jornada.fecha)
            de_tvg = resultados_tvg(jornada.hipodromo_codigo, jornada.fecha)
            de_la_pagina = resultados_de(slug, jornada.fecha) if slug else {}

            # ── Retiros y horas, LEÍDOS AHORA MISMO ────────────────────────
            #
            # Esto se leía del archivo que deja el vigilante lento, y el
            # archivo tiene hasta tres horas. Un caballo se retira veinte
            # minutos antes de largar: para cuando el archivo se rehacía, la
            # carrera ya había corrido. Pasó de verdad —en la 3ª de Lone Star
            # retiraron al 2 y al 11 y en la tabla sólo salió el 11— y es el
            # tipo de error que no se nota hasta que alguien reclama sus
            # puntos.
            #
            # Así que aquí se le pide la página a la fuente, cada vuelta. Son
            # seis carreras de UNA pista: una petición, no sesenta.
            # Los retirados, de quien de verdad los sabe (ver
            # `app/retirados_tvg.py`). Si no contesta vuelve vacio y se sigue
            # con lo que haya: un retiro que no llega es malo, pero dar por
            # bueno que no hay ninguno seria peor. (Se leyeron arriba.)

            leidas = {}
            if slug:
                for c in del_programa:
                    leidas[c["numero"]] = c
            for carrera in jornada.carreras:
                leida = leidas.get(carrera.numero)
                if leida is None:
                    continue
                # La fuente da la hora como texto; en la base va como fecha.
                # Sin esta conversion se guardaria una cadena en una columna
                # de fechas y la comparacion del cierre reventaria despues.
                nueva_hora = None
                if leida.get("hora_utc"):
                    try:
                        nueva_hora = datetime.fromisoformat(leida["hora_utc"])
                    except ValueError:
                        nueva_hora = None
                if nueva_hora and carrera.hora_utc != nueva_hora:
                    carrera.hora_utc = nueva_hora
                    # Si se movio la PRIMERA de las 6, se mueve el cierre con
                    # ella: la polla cierra cuando larga esa carrera, no
                    # cuando iba a largar.
                    if carrera.orden == 1 and not reabierta(jornada):
                        jornada.cierre_utc = nueva_hora - timedelta(
                            minutes=minutos_antes(jornada)
                        )
                # Los de la casa de apuestas MANDAN, y los de la pagina del
                # programa se suman. La pagina casi nunca marca un retiro
                # -el dia de Lone Star no marco ninguno y habia seis
                # carreras con retirados- pero cuando marca, acierta. Se
                # juntan los dos: un retiro de mas no existe aqui, porque
                # ninguna de las dos lo inventa.
                fuera = set(de_la_casa.get(carrera.numero) or set())
                fuera |= {
                    h["numero"].strip().upper()
                    for h in leida["caballos"]
                    if h["retirado"]
                }
                for caballo in carrera.caballos:
                    if caballo.numero.strip().upper() in fuera and not caballo.retirado:
                        caballo.retirado = True
                        caballo.retirado_utc = ahora_utc()
                        retiros += 1

            # LAS APUESTAS QUE SE QUEDARON SIN CABALLO, AL SIGUIENTE NUMERO.
            # Va AQUI y no mas abajo a proposito: primero se mueve la
            # apuesta y despues se cargan las llegadas, para que el caballo
            # nuevo puntue en esa misma carrera. Al reves, la apuesta se
            # movia a toro pasado y el punto ya no lo cogia nadie.
            # LAS CUOTAS de cada caballo, para la informacion de la carrera.
            # Las acopladas («1» y «1A») son una sola apuesta: llevan la misma.
            for carrera in jornada.carreras:
                de_esta = cuotas.get(carrera.numero) or {}
                for caballo in carrera.caballos:
                    cifras = "".join(ch for ch in caballo.numero if ch.isdigit()).lstrip("0")
                    nueva = de_esta.get(cifras)
                    if nueva and caballo.cuota != nueva:
                        caballo.cuota = nueva

            # Con el arranque DE VERDAD de cada carrera, no el del programa.
            # El arranque lo dicen Stake o NYRA (como en StableTrack); TVG
            # solo si ninguno de los dos cubre la pista o estan caidos.
            estados = salida_real.estados_con_salida_real(
                estados_de_tvg,
                jornada.hipodromo_nombre,
                jornada.fecha,
                {c.numero: c.hora_utc for c in jornada.carreras},
            )
            movidas = pasar_los_retirados(db, jornada, estados)
            # Las que acaban de arrancar, para avisar al admin (mas abajo,
            # despues de guardar). Solo con «SK»: si ya es oficial, el aviso
            # que toca es el de la llegada, no el de la salida.
            arrancaron = [
                c.orden
                for c in jornada.carreras
                if estados.get(c.numero) == "SK" and c.resultado is None
            ]
            if movidas:
                db.flush()
                print(f"[vigilante] {len(movidas)} apuesta(s) pasadas al siguiente")

            # ── Llegadas ────────────────────────────────────────────────────
            #
            # DE QUIEN LA PUBLIQUE PRIMERO: la casa de apuestas (TVG) o la
            # pagina del programa. TVG la da en cuanto la carrera es oficial;
            # la pagina tardaba varios minutos mas. Se mira primero TVG y, si
            # todavia no la tiene, la pagina.
            nuevas = []
            for carrera in jornada.carreras:
                if carrera.resultado is not None:
                    continue  # ya la tiene: no se pisa lo que ya se cargó
                # Una llegada «oficial» de una carrera que por su hora todavia
                # no corrio es un error de la fuente, no un resultado.
                if carrera.hora_utc and carrera.hora_utc > ahora_utc() + timedelta(minutes=2):
                    continue

                conocidos = {c.numero.strip().upper() for c in carrera.caballos}
                # LAS ACOPLADAS («1» y «1A») son una sola apuesta para TVG, que
                # les da el mismo numero: no dice cual de las dos llego. En esa
                # carrera se espera a la pagina, que si las distingue.
                acopladas = any(not n.isdigit() for n in conocidos)
                puestos, fuente = {}, ""
                for fuente, crudos in (
                    ("TVG", None if acopladas else de_tvg.get(carrera.numero)),
                    ("scraping", de_la_pagina.get(carrera.numero)),
                ):
                    puestos = {
                        n.strip().upper(): p
                        for n, p in (crudos or {}).items()
                        if n.strip().upper() in conocidos
                    }
                    if puestos:
                        break
                if not puestos:
                    # Ninguna la tiene, o los números no casan con los de esta
                    # carrera: antes que cargar una llegada inventada, se espera.
                    continue

                carrera.estado = CARRERA_CORRIDA
                carrera.resultado = Resultado(id_carrera=carrera.id)
                carrera.resultado.puestos_json = json.dumps(puestos)
                carrera.resultado.hubo_empate = hay_empate(puestos)
                carrera.resultado.fuente = fuente
                carrera.resultado.cargado_utc = ahora_utc()
                nuevas.append(carrera.orden)
                llegadas += 1

            if nuevas:
                db.flush()
                for polla in jornada.pollas:
                    recalcular_polla(polla)

            db.commit()

            # El aviso al grupo va DESPUÉS de guardar: si algo falla al
            # guardar, no se manda una tabla que no existe.
            # Arranco una: se avisa UNA vez. El aviso queda guardado con su
            # clase, y eso es lo que dice si ya salio.
            with _candado_arranque:
                for orden in arrancaron:
                    clase = f"arranco_{jornada.id}_{orden}"
                    if db.query(Aviso).filter(Aviso.clase == clase).first() is None:
                        avisos.arranco_carrera(jornada.id, orden)
            if nuevas:
                avisos.tras_carrera(jornada.id, max(nuevas))

    cerradas = _cerrar_las_que_ya_largaron()
    cuentas = _hacer_las_cuentas_que_tocan()

    # A LOS 30 DIAS, el detalle fuera del servidor y quedan los numeros (ver
    # `app/limpieza.py`). Casi siempre no hay nada que hacer: es una consulta.
    try:
        from app import limpieza

        with Sesion() as db:
            limpias = limpieza.limpiar_lo_viejo(db)
        if limpias:
            print(f"[vigilante] limpiadas {len(limpias)} jornada(s) de hace mas de 30 dias")
    except Exception as e:
        print(f"[vigilante] la limpieza fallo: {type(e).__name__}: {e}")

    ultima_vuelta.update(
        cuando=datetime.now().isoformat(timespec="seconds"),
        jornadas=cuantas,
        retiros=retiros,
        llegadas=llegadas,
        cerradas=cerradas,
        cuentas=cuentas,
    )


def _cerrar_las_que_ya_largaron() -> int:
    """Sella la jornada en cuanto larga su primera carrera. Devuelve cuantas.

    LA POLLA YA SE CERRABA SOLA; lo que no salia era el aviso. Desde la hora
    de salida de la primera de las seis no entra ni una jugada mas -eso lo
    decide el reloj, no un boton- pero el mensaje al grupo con la hoja
    sellada salia unicamente si al administrador le daba por pulsar
    «Cerrar». Si no lo pulsaba, la polla quedaba cerrada en silencio: los
    que no se meten al sistema no se enteraban de nada, y justo para ellos
    es esa hoja.

    El boton pide la clave y seguira pidiendola: esta para cerrar ANTES de
    tiempo, y eso si es irse de la mano. Cerrar a la hora que estaba puesta
    no es una decision de nadie, es la hora.

    La hora de cierre que se guarda es la de verdad -cuando largo la
    carrera-, no el momento en que esto se dio cuenta: de ahi cuelgan los
    minutos que tiene el administrador para confirmar pagos.
    """
    from app import avisos
    from app.db import Sesion
    from app.horas import ahora_utc
    from app.jugadas import al_arrancar, limite_utc, reabierta
    from app.modelos import JORNADA_ABIERTA, JORNADA_CERRADA, Aviso, Jornada

    # Aqui NO se mira que dia es, al reves que en lo demas. Lo demas lee una
    # fuente de afuera y por eso le importa que la fuente sea de hoy; esto no
    # lee nada: compara dos horas. Una jornada que quedo abierta y cuya
    # carrera largo hace tres dias esta cerrada igual, y mejor sellarla que
    # dejarla abierta para siempre.
    cerradas = []
    with Sesion() as db:
        abiertas = (
            db.query(Jornada).filter(Jornada.estado == JORNADA_ABIERTA).all()
        )
        for jornada in abiertas:
            # REABIERTA POR EL ADMIN: se cierra sola cuando entra la llegada
            # de la siguiente carrera. `cierre_utc` guarda cuando se reabrio.
            if reabierta(jornada):
                llegadas = [
                    c.resultado.cargado_utc
                    for c in jornada.carreras
                    if c.resultado is not None
                    and c.resultado.cargado_utc is not None
                    and c.resultado.cargado_utc >= jornada.cierre_utc
                ]
                if not llegadas:
                    continue
                jornada.estado = JORNADA_CERRADA
                jornada.cerrada_utc = min(llegadas)
                jornada.gracia_min = 0
                cerradas.append(jornada.id)
                continue
            # AL ARRANCAR LA 1a: se cierra cuando TVG la marca salida (el
            # aviso de arranque) o, si TVG no dijo nada, cuando ya tiene
            # llegada.
            if al_arrancar(jornada):
                arranco = db.query(Aviso).filter(
                    Aviso.clase == f"arranco_{jornada.id}_1"
                ).first() is not None or any(
                    c.resultado is not None for c in jornada.carreras if c.orden == 1
                )
                if not arranco:
                    continue
                jornada.estado = JORNADA_CERRADA
                jornada.cerrada_utc = ahora_utc()
                cerradas.append(jornada.id)
                continue
            paro = limite_utc(jornada)
            if paro is None or ahora_utc() < paro:
                continue
            jornada.estado = JORNADA_CERRADA
            jornada.cerrada_utc = paro
            cerradas.append(jornada.id)
        db.commit()

    # Los avisos DESPUES de guardar, y cada uno aparte: al grupo la hoja
    # sellada con su PDF, al administrador lo que le falta por cobrar.
    for id_jornada in cerradas:
        avisos.jornada_cerrada(id_jornada)
        avisos.resumen_de_cobro(id_jornada)
    return len(cerradas)


def _hacer_las_cuentas_que_tocan() -> int:
    """La cuenta final de las jornadas a las que ya les toca. Devuelve cuántas.

    Mira HOY Y AYER, no sólo hoy. La última carrera de una jornada puede
    largar de noche y los cobros cierran diez minutos después: si sólo mirara
    hoy, una jornada que terminó a las once y media se quedaría sin cuenta
    para siempre, esperando un botón que ya nadie piensa pulsar.

    Una jornada a la que no le toca se queda quieta, y mañana se vuelve a
    mirar. Lo que decide si le toca está en `cuenta_final.le_toca_sola`.
    """
    from app import avisos
    from app.cuenta_final import cerrar_la_cuenta, le_toca_sola
    from app.db import Sesion
    from app.modelos import JORNADA_ABIERTA, JORNADA_CERRADA, Jornada

    hoy = date.today()
    dias = [hoy.isoformat(), (hoy - timedelta(days=1)).isoformat()]

    hechas = []
    with Sesion() as db:
        candidatas = (
            db.query(Jornada)
            .filter(
                Jornada.fecha.in_(dias),
                Jornada.estado.in_([JORNADA_ABIERTA, JORNADA_CERRADA]),
            )
            .all()
        )
        for jornada in candidatas:
            if not le_toca_sola(jornada):
                continue
            try:
                cerrar_la_cuenta(db, jornada)
            except ValueError:
                # No puede pasar —le_toca_sola ya lo comprobó— pero si pasara,
                # es que falta una llegada: se deja para la vuelta siguiente.
                db.rollback()
                continue
            db.commit()
            hechas.append(jornada.id)

    # Los avisos van DESPUÉS de guardar, y cada uno aparte: si Telegram está
    # caído, la cuenta ya está hecha y guardada igual.
    for id_jornada in hechas:
        avisos.resultados(id_jornada)
    return len(hechas)


def arranque_rapido() -> None:
    """Stake o NYRA acaban de marcar una salida: el arranque se da YA.

    Danny (20 nov 2026): NYRA la marco y El Burro tardo 12 s. Era la vuelta
    completa: esperaba 2 s y le pedia a TVG y a la pagina retirados, horas,
    cuotas, estados y resultados antes de llegar al arranque. Aqui no se pide
    nada a nadie: se lee el archivo de Stake y NYRA, se da el aviso de arranque
    y se cierra la polla que cierra «al arrancar». La vuelta completa sigue
    despues, como siempre.
    """
    from app import avisos, salida_real
    from app.db import Sesion
    from app.modelos import JORNADA_ABIERTA, JORNADA_CERRADA, Aviso, Jornada

    dias = [date.today().isoformat(), (date.today() - timedelta(days=1)).isoformat()]
    with _candado_arranque:
        with Sesion() as db:
            jornadas = (
                db.query(Jornada)
                .filter(
                    Jornada.fecha.in_(dias),
                    Jornada.estado.in_([JORNADA_ABIERTA, JORNADA_CERRADA]),
                )
                .all()
            )
            for jornada in jornadas:
                horas = {c.numero: c.hora_utc for c in jornada.carreras}
                reales = salida_real.salidas(jornada.hipodromo_nombre, jornada.fecha, horas) or set()
                for c in sorted(jornada.carreras, key=lambda c: c.orden):
                    if c.numero not in reales or c.resultado is not None:
                        continue
                    clase = f"arranco_{jornada.id}_{c.orden}"
                    if db.query(Aviso).filter(Aviso.clase == clase).first() is None:
                        avisos.arranco_carrera(jornada.id, c.orden)
    _cerrar_las_que_ya_largaron()


def _reintentar_avisos() -> None:
    """Los avisos de Telegram de los ultimos minutos que no salieron, otra vez."""
    from app import telegram
    from app.db import Sesion

    with Sesion() as db:
        telegram.reintentar_recientes(db)


async def mirar_la_jornada() -> None:
    """El bucle. Cuando TVG avisa, o cada CADA_SEGUNDOS si no avisa."""
    pronto = False
    while True:
        try:
            await asyncio.to_thread(_una_vuelta)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            # Una vuelta que se cae no tumba al vigilante ni al servidor: se
            # anota y se vuelve a intentar en un minuto.
            ultima_vuelta["error"] = f"{type(e).__name__}: {e}"
        try:
            from app import salida_real

            salida_real.revisar_hilo()
        except Exception:  # noqa: BLE001
            pass
        try:
            await asyncio.to_thread(_reintentar_avisos)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        # Espera el aviso en vivo de TVG o, si no llega, el minuto de siempre.
        espera = OTRA_VUELTA_EN if pronto else CADA_SEGUNDOS
        pronto = False
        try:
            await asyncio.wait_for(despertar.wait(), espera)
        except asyncio.TimeoutError:
            continue
        despertar.clear()
        pronto = True
        # Dos segundos para que la pagina de TVG se ponga al dia con su aviso.
        await asyncio.sleep(2)
