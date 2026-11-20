# -*- coding: utf-8 -*-
"""QUE SE AVISA, A QUIEN, Y CON QUE PALABRAS.

El como se manda esta en `telegram.py`. Aqui esta el QUE, que es lo que de
verdad hay que pensar, y esta separado para poder leerlo de corrido y decidir
si algo sobra o falta sin pelearse con peticiones HTTP.

LA LINEA, OTRA VEZ
------------------
  AL ADMIN van los datos de una persona: nombre real, usuario, telefono,
  y cuanto hay que cobrarle o devolverle. Es su privado, y es lo que necesita
  para perseguir un cobro.

  AL GRUPO va lo que puede leer cualquiera. Ahi NO va el telefono de nadie, ni
  quien no ha pagado, ni el nombre real: el grupo ve usuarios, igual que la
  hoja. Si alguna vez hay dudas sobre si algo va al grupo, la pregunta es:
  "esto lo puede leer alguien que no deberia?".

Los textos van en HTML de Telegram (<b>, <i>), que es poco y aguanta bien.
Todo lo que viene de la gente pasa por `_limpio`: si alguien se pone de usuario
"<b>Juan", el mensaje no se rompe.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

from app.config import PAIS_OFICIAL, PUNTOS_POR_PUESTO, ZONA_OFICIAL
from app.db import Sesion
from app.horas import texto as hora_texto
from app.modelos import POLLA_ACTIVA, Jornada, Polla, Usuario
from app import notificaciones
from app.puntos import reparto_del_pozo
from app.telegram import anunciar_grupo, avisar_admin
from app.vista import armar


# ── Por que cada aviso abre su propia sesion ────────────────────────────────
#
# Estos avisos se mandan DESPUES de responderle al jugador, en segundo plano,
# para que nadie espere a que Telegram conteste. Pero para entonces la sesion
# de la peticion ya esta cerrada: si la usaramos, el aviso reventaria al leer
# el nombre del jugador, justo cuando ya nadie esta mirando. Asi que cada uno
# abre la suya, lee lo que necesita y la cierra.
#
# Por lo mismo reciben el ID y no el objeto: un objeto de una sesion cerrada no
# sirve para nada.


def _con_sesion(trabajo):
    """Abre una sesion, hace el trabajo y la cierra. Nunca deja pasar un error."""
    db = Sesion()
    try:
        trabajo(db)
    except Exception as e:
        # Un aviso que falla no puede tumbar nada: lo que importaba (la polla,
        # el cierre, el calculo) ya paso y ya se guardo.
        print(f"[avisos] no se pudo armar el aviso: {type(e).__name__}: {e}")
    finally:
        db.close()


def _limpio(valor) -> str:
    return escape(str(valor or ""), quote=False)


def _plata(jornada: Jornada, monto) -> str:
    """La plata, escrita como en todo el resto del sistema (ver `dinero.py`)."""
    from app import dinero

    return _limpio(dinero.plata(monto, jornada.moneda))


# ── Al privado del administrador ────────────────────────────────────────────

def polla_sellada(id_polla: int) -> None:
    """Alguien jugo. El admin necesita saber a quien cobrarle."""
    _con_sesion(lambda db: _polla_sellada(db, id_polla))


def _polla_sellada(db, id_polla: int) -> None:
    polla: Polla = db.get(Polla, id_polla)
    if polla is None:
        return
    u: Usuario = polla.usuario
    j: Jornada = polla.jornada
    elegidos = " · ".join(
        f"{_limpio(s.numero_caballo)} {_limpio(s.nombre_caballo)}" for s in polla.selecciones
    )
    # Si la cargo el admin por encargo, que el aviso lo diga: asi no se
    # pregunta "y esto quien lo jugo?" dentro de dos semanas.
    quien_la_lleno = "\n<i>La llenaste tú por encargo.</i>" if polla.llenada_por else ""

    avisar_admin(
        db,
        "<b>Polla nueva — falta cobrarla</b>\n"
        f"<b>{_limpio(polla.etiqueta)}</b>{quien_la_lleno}\n\n"
        f"Nombre: {_limpio(u.nombre_real)}\n"
        f"Usuario: {_limpio(u.usuario)}\n"
        f"Teléfono: {_limpio(u.telefono) or '—'}\n\n"
        f"Jornada: {_limpio(j.hipodromo_nombre)} {_limpio(j.fecha)}\n"
        f"Cobrar: <b>{_plata(j, j.cuota)}</b>\n"
        f"Jugada: {elegidos}\n"
        f"Sellada: {hora_texto(polla.creada_utc, ZONA_OFICIAL)} ({PAIS_OFICIAL})",
        clase="polla_sellada",
    )
    notificaciones.para_el_admin(
        db,
        "pago_por_confirmar",
        f"Polla nueva de {u.usuario}: falta confirmarle el pago",
        f"{polla.etiqueta} — {u.nombre_real} — {u.telefono or 'sin teléfono'}. "
        f"Cobrar {_plata(j, j.cuota)}. Hasta que lo confirmes, no sale en la tabla.",
        f"/admin/pagos/{j.id}",
    )


def polla_cancelada(id_polla: int, motivo: str) -> None:
    """El jugador cancelo. Hay que devolverle la plata, si la habia pagado."""
    _con_sesion(lambda db: _polla_cancelada(db, id_polla, motivo))


def _polla_cancelada(db, id_polla: int, motivo: str) -> None:
    polla: Polla = db.get(Polla, id_polla)
    if polla is None:
        return
    u: Usuario = polla.usuario
    j: Jornada = polla.jornada
    devolver = (
        f"<b>Devolver {_plata(j, j.cuota)}</b>"
        if polla.pago_estado == "PAGADO"
        else "No había pagado: no hay nada que devolver."
    )
    avisar_admin(
        db,
        "<b>Cancelación — el jugador se salió</b>\n"
        f"<b>{_limpio(polla.etiqueta)}</b>\n\n"
        f"Nombre: {_limpio(u.nombre_real)}\n"
        f"Usuario: {_limpio(u.usuario)}\n"
        f"Teléfono: {_limpio(u.telefono) or '—'}\n\n"
        f"Jornada: {_limpio(j.hipodromo_nombre)} {_limpio(j.fecha)}\n"
        f"Motivo: {_limpio(motivo) or '—'}\n"
        f"{devolver}",
        clase="polla_cancelada",
    )
    notificaciones.para_el_admin(
        db,
        "cancelacion",
        f"{u.usuario} canceló {polla.etiqueta}",
        f"{u.nombre_real} — {u.telefono or 'sin teléfono'}. {motivo or 'Sin motivo anotado.'}",
        f"/admin/pagos/{j.id}",
    )


def cuenta_nueva(id_usuario: int) -> None:
    """Lo mismo que `alguien_se_registro`, con su propia sesion: para
    mandarlo despues de contestar al que se esta registrando."""
    _con_sesion(lambda db: alguien_se_registro(db, db.get(Usuario, id_usuario)))


def alguien_se_registro(db, persona) -> None:
    """Al administrador: se hizo una cuenta nueva.

    Ahora cualquiera se crea la suya, asi que el administrador deja de
    enterarse por fuerza -antes la creaba el- y conviene decirselo: es
    quien va a tener que confirmarle el pago, y quien nota si aparece una
    cuenta que no espera.
    """
    avisar_admin(
        db,
        f"<b>Cuenta nueva: {_limpio(persona.usuario)}</b>"
        + chr(10)
        + f"{_limpio(persona.nombre_real)} · {_limpio(persona.telefono)}"
        + chr(10) * 2
        + "<i>Se la creo la persona. No entra en ninguna tabla hasta que "
        "le confirmes el pago.</i>",
        clase=f"cuenta_nueva_{persona.id}",
    )


def clave_olvidada(id_usuario: int) -> None:
    """«Se me olvidó la clave». Al privado del admin, con su teléfono."""
    _con_sesion(lambda db: _clave_olvidada(db, id_usuario))


def _clave_olvidada(db, id_usuario: int) -> None:
    u: Usuario = db.get(Usuario, id_usuario)
    if u is None:
        return
    avisar_admin(
        db,
        "<b>Se le olvidó la clave</b>\n"
        f"<b>{_limpio(u.usuario)}</b> — {_limpio(u.nombre_real)}\n"
        f"Teléfono: {_limpio(u.telefono) or '—'}\n\n"
        "Entra en <b>Usuarios</b> y pulsa <b>Reiniciar su clave</b>: sale un "
        "<b>código nuevo</b>. Pásaselo: entra con su usuario y ese código en "
        "lugar de la clave, y ahí pone una nueva. No pierde nada de su "
        "historial.",
        clase="clave_olvidada",
    )
    notificaciones.para_el_admin(
        db,
        "clave_olvidada",
        f"A {u.usuario} se le olvidó la clave",
        f"{u.nombre_real} — {u.telefono or 'sin teléfono'}. Reiníciasela desde su ficha.",
        f"/admin/usuarios/{u.id}",
    )


def resumen_de_cobro(id_jornada: int) -> None:
    """Al cerrar: a quien le falta pagar, con telefono, para ir cobrando.

    Sale AHORA y no despues porque el admin tiene 10 minutos de gracia para
    confirmar pagos sin clave, y es justo el rato en que esta con el telefono
    en la mano.
    """
    _con_sesion(lambda db: _resumen_de_cobro(db, id_jornada))


def _resumen_de_cobro(db, id_jornada: int) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    sin_pagar = [
        p for p in jornada.pollas if p.estado == "activa" and p.pago_estado != "PAGADO"
    ]
    pagadas = [
        p for p in jornada.pollas if p.estado == "activa" and p.pago_estado == "PAGADO"
    ]

    if sin_pagar:
        lista = "\n".join(
            f"• <b>{_limpio(p.etiqueta)}</b> — {_limpio(p.usuario.nombre_real)}"
            f" — {_limpio(p.usuario.telefono) or 'sin teléfono'}"
            for p in sorted(sin_pagar, key=lambda p: p.usuario.usuario)
        )
        falta = (
            f"\n\n<b>Falta cobrar {len(sin_pagar)} "
            f"({_plata(jornada, len(sin_pagar) * float(jornada.cuota or 0))}):</b>\n{lista}"
            "\n\n<i>El que no quede confirmado no sale en la hoja ni cobra el monto.</i>"
        )
    else:
        falta = "\n\n<b>No falta cobrarle a nadie.</b>"

    avisar_admin(
        db,
        f"<b>Jornada cerrada — {_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}</b>\n"
        f"Pagadas: {len(pagadas)} · Sin pagar: {len(sin_pagar)}\n"
        f"Cobrado: {_plata(jornada, len(pagadas) * float(jornada.cuota or 0))}"
        f"{falta}",
        clase="resumen_cobro",
    )


# ── Al grupo ────────────────────────────────────────────────────────────────

def jornada_abierta(id_jornada: int) -> None:
    """Se abrio: a que hipodromo se juega, por cuanto y hasta que hora."""
    _con_sesion(lambda db: _jornada_abierta(db, id_jornada))


def _jornada_abierta(db, id_jornada: int) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    datos = armar(jornada, ZONA_OFICIAL, publico=True)
    carreras = "\n".join(
        f"• {c['titulo']} — Carrera {c['numero']} — <b>{c['hora_oficial']}</b>"
        for c in datos["carreras"]
    )
    anunciar_grupo(
        db,
        f"<b>¡Polla abierta!</b>\n"
        f"<b>{_limpio(jornada.hipodromo_nombre)}</b>\n"
        f"{_limpio(datos['jornada']['fecha_larga'])}\n\n"
        f"Monto: <b>{_plata(jornada, jornada.pozo)}</b>\n\n"
        f"Las 6 carreras (hora de {PAIS_OFICIAL}):\n{carreras}\n\n"
        # LA HORA, Y LO QUE ESA HORA ES. Ya no es «cuando larga»: la polla
        # se sella DIEZ MINUTOS ANTES de que largue la primera, para que
        # nadie juegue con los caballos ya en el aparato.
        + (
            "<b>Cierra al arrancar la primera carrera.</b>"
            if datos["jornada"]["al_arrancar"]
            else f"<b>Cierra a las {datos['jornada']['cierre_oficial']}</b>, "
            f"{datos['jornada']['minutos_antes']} minuto"
            f"{'' if datos['jornada']['minutos_antes'] == 1 else 's'} antes de que "
            f"largue la 1ª carrera."
        ),
        clase="jornada_abierta",
    )
    notificaciones.para_todos_los_jugadores(
        db,
        "jornada_abierta",
        f"¡Polla abierta! {jornada.hipodromo_nombre}",
        f"{datos['jornada']['fecha_larga']} · monto {_plata(jornada, jornada.pozo)}. "
        + (
            "Cierra al arrancar la primera carrera."
            if datos["jornada"]["al_arrancar"]
            else f"Cierra a las {datos['jornada']['cierre_oficial']} ({PAIS_OFICIAL})."
        ),
        f"/jornada/{jornada.id}/jugar",
    )


def jornada_cerrada(id_jornada: int) -> None:
    """Cerro: va la hoja sellada, para que nadie discuta despues que jugo."""
    _con_sesion(lambda db: _jornada_cerrada(db, id_jornada))


def _jornada_cerrada(db, id_jornada: int) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    pdf = _pdf_de(jornada)
    datos = armar(jornada, ZONA_OFICIAL, publico=True)
    anunciar_grupo(
        db,
        f"<b>Polla cerrada — {_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}</b>\n"
        f"{datos['jornada']['participantes']} participantes · "
        f"{datos['jornada']['pollas_en_juego']} pollas · "
        f"monto <b>{_plata(jornada, jornada.pozo)}</b>\n"
        f"Ya no entran más jugadas. Aquí está la hoja sellada.",
        archivo=pdf,
        clase="jornada_cerrada",
    )


def resultados(id_jornada: int) -> None:
    """Los ganadores, con el PDF final. Lo que todo el mundo esta esperando."""
    _con_sesion(lambda db: _resultados(db, id_jornada))


def _resultados(db, id_jornada: int) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    pdf = _pdf_de(jornada)
    # El reparto se vuelve a calcular aqui en vez de recibirlo hecho: asi el
    # mensaje dice lo mismo que la hoja, salga cuando salga.
    # CUANTAS POLLAS LLEVA CADA UNO. El nombre de una polla es «quien 1»,
    # «quien 2»... y ese numero solo informa cuando esa persona jugo varias.
    # Pegado al nombre del ganador, «BeatrizCru 1» se lee como un error de
    # escritura en el mensaje que lee todo el grupo.
    cuantas_lleva: dict[int, int] = {}
    for polla in jornada.pollas:
        if polla.estado == POLLA_ACTIVA:
            cuantas_lleva[polla.id_usuario] = cuantas_lleva.get(polla.id_usuario, 0) + 1

    reparto = [
        {
            "etiqueta": (
                r["polla"].etiqueta
                if cuantas_lleva.get(r["polla"].id_usuario, 1) > 1
                else r["polla"].usuario.usuario
            ),
            "puntos": r["puntos"],
            "premio": r["premio"],
        }
        for r in reparto_del_pozo(jornada, solo_pagadas=True)
        if r["puntos"] > 0
    ]
    datos = armar(jornada, ZONA_OFICIAL, publico=True)

    empates = [
        f"{c['titulo']} carrera: empate en el {e['puesto']}º "
        f"({', '.join('#' + _limpio(cab['numero']) for cab in e['caballos'])})"
        for c in datos["pizarra"]
        for e in c["empates"]
    ]
    canceladas = [c["titulo"] for c in datos["pizarra"] if c["cancelada"]]

    if not reparto:
        quien = "No hay ganador: ninguna polla con el pago confirmado."
    elif len(reparto) == 1:
        r = reparto[0]
        quien = (
            f"🏆 <b>{_limpio(r['etiqueta'])}</b> con <b>{r['puntos']} puntos</b>\n"
            f"Se lleva <b>{_plata(jornada, r['premio'])}</b>"
        )
    else:
        detalle = "\n".join(
            f"🏆 <b>{_limpio(r['etiqueta'])}</b> — {r['puntos']} pts — "
            f"{_plata(jornada, r['premio'])}"
            for r in reparto
        )
        quien = (
            f"<b>¡Empate en la punta!</b> El monto se reparte en partes iguales "
            f"y cada uno suma una victoria.\n{detalle}"
        )

    extras = ""
    # EL TOP 3, por si el dueño decide premiar tambien al 2º y al 3º.
    if len(datos.get("podio") or []) > 1:
        extras += "\n\n<b>Top 3:</b>\n" + "\n".join(
            f"{l['lugar']}º  {_limpio(' · '.join(l['quienes']))} — {l['puntos']} pts"
            for l in datos["podio"]
        )
    if empates:
        extras += "\n\n<b>Empates en la meta:</b>\n" + "\n".join("• " + e for e in empates)
    if canceladas:
        extras += f"\n\n<b>Carreras canceladas</b> (0 puntos para todos): {', '.join(canceladas)}"

    anunciar_grupo(
        db,
        f"<b>Resultados — {_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}</b>\n\n"
        f"{quien}{extras}",
        archivo=pdf,
        clase="resultados",
    )
    notificaciones.para_todos_los_jugadores(
        db,
        "resultados",
        f"Resultados: {jornada.hipodromo_nombre} {jornada.fecha}",
        (reparto[0]["etiqueta"] + " se llevó el monto.") if len(reparto) == 1
        else ("Empate en la punta: " + ", ".join(r["etiqueta"] for r in reparto))
        if reparto
        else "Sin ganador.",
        f"/jornada/{jornada.id}",
    )
    for r in reparto:
        polla_ganadora = next(
            (p for p in jornada.pollas if p.etiqueta == r["etiqueta"]), None
        )
        if polla_ganadora is not None:
            notificaciones.para(
                db,
                polla_ganadora.id_usuario,
                "ganaste",
                "🏆 ¡Ganaste!",
                f"{r['etiqueta']} con {r['puntos']} puntos. "
                f"Te llevas {_plata(jornada, r['premio'])}.",
                f"/jornada/{jornada.id}",
            )


def arranco_carrera(id_jornada: int, orden: int) -> None:
    """Al administrador: arranco una de las 6. Con sus retirados.

    Va a SU chat con el bot, no al canal de difusion: es para el que lleva
    la polla, no para el grupo.

    Sale cuando la casa de apuestas da la carrera por arrancada, una sola vez
    por carrera (ver `vigilante_jornada.py`).
    """
    _con_sesion(lambda db: _arranco_carrera(db, id_jornada, orden))


def _arranco_carrera(db, id_jornada: int, orden: int) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    carrera = next((c for c in jornada.carreras if c.orden == orden), None)
    if carrera is None:
        return
    fuera = sorted(
        (c for c in carrera.caballos if c.retirado),
        key=lambda c: (len(c.numero), c.numero),
    )
    retirados = (
        "Retirados: " + ", ".join(f"#{_limpio(c.numero)}" for c in fuera)
        if fuera
        else "Sin retirados."
    )
    avisar_admin(
        db,
        f"<b>Arrancó la {orden}ª carrera</b> — "
        f"{_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}\n"
        f"Carrera {carrera.numero} del programa.\n{retirados}",
        clase=f"arranco_{id_jornada}_{orden}",
    )


def tras_carrera(id_jornada: int, orden: int) -> None:
    """Termino una de las 6: al grupo va la tabla al dia, con su PDF.

    Es el momento en que todo el mundo quiere mirar, y es la razon por la que
    el PDF lleva en la cara la fecha y la carrera que acaba de terminar: en el
    telefono de cada uno se van a juntar seis archivos del mismo dia.
    """
    _con_sesion(lambda db: _tras_carrera(db, id_jornada, orden))


def _tras_carrera(db, id_jornada: int, orden: int) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    datos = armar(jornada, ZONA_OFICIAL, publico=True)
    corte = datos["corte"]
    pdf = _pdf_de(jornada)

    # EL RESULTADO, QUE ES LO QUE LA GENTE ESTA ESPERANDO.
    #
    # Antes este aviso decia que la carrera habia terminado y quien iba
    # arriba, pero NO decia quien gano la carrera. El que esta pendiente del
    # telefono quiere saber eso antes que ninguna otra cosa, y tenia que
    # abrir el PDF para verlo. Ahora van los tres primeros con lo que paga
    # cada puesto en esta polla.
    la_carrera = next((c for c in datos["pizarra"] if c["orden"] == orden), None)
    lineas = []
    if la_carrera and la_carrera["cancelada"]:
        lineas.append("<b>CANCELADA</b> — 0 puntos para todos")
    elif la_carrera and la_carrera["llegada"]:
        for puesto in la_carrera["llegada"]:
            cuantos = PUNTOS_POR_PUESTO.get(puesto["puesto"], 0)
            # En un empate, CADA UNO cobra los puntos de ese puesto enteros.
            # Solo el numero, con almohadilla: es lo que la gente jugo, y el
            # nombre del caballo solo alarga el mensaje en el telefono.
            caballos = " = ".join(
                f"#{_limpio(c['numero'])}" for c in puesto["caballos"]
            )
            juntos = " (empate, cada uno)" if len(puesto["caballos"]) > 1 else ""
            # «1 pts» no se dice. Es un detalle, pero este mensaje lo lee
            # el grupo entero despues de cada carrera.
            unidad = "pt" if cuantos == 1 else "pts"
            lineas.append(
                f"{puesto['puesto']}º  {caballos} — <b>{cuantos} {unidad}</b>{juntos}"
            )
    llegada = ("\n" + "\n".join(lineas)) if lineas else ""

    punta = datos["lider"]
    if punta:
        quien = " · ".join(
            f"<b>{_limpio(p['como_sale'])}</b> {p['puntos']} pts" for p in punta[:3]
        )
        encabeza = "Van arriba" if len(punta) > 1 else "Va arriba"
        cabeza = f"\n\n{encabeza}: {quien}"
    else:
        cabeza = ""

    texto = (
        f"<b>Terminó la {orden}ª carrera</b> — "
        f"{_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}\n"
        f"{_limpio(corte['texto'])}"
        f"{llegada}\n\n"
        f"Van {corte['cuantas_van']} de 6."
        f"{cabeza}"
    )

    # A LOS DOS SITIOS. El grupo es quien juega; el privado del
    # administrador es donde el mira sin tener que abrir el grupo. Antes solo
    # iba al grupo y el acababa enterandose por el mismo canal que todos.
    anunciar_grupo(db, texto, archivo=pdf, clase=f"tras_carrera_{orden}")
    # Al privado del administrador, solo el aviso: sin PDF ni tabla, que eso
    # es del canal de difusion.
    avisar_admin(
        db,
        f"<b>Terminó la {orden}ª carrera</b> — "
        f"{_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}\n"
        "Ya tiene resultados oficiales.",
        clase=f"tras_carrera_admin_{orden}",
    )


def jornada_cancelada(id_jornada: int, motivo: str) -> None:
    _con_sesion(lambda db: _jornada_cancelada(db, id_jornada, motivo))


def _jornada_cancelada(db, id_jornada: int, motivo: str) -> None:
    jornada: Jornada = db.get(Jornada, id_jornada)
    if jornada is None:
        return
    anunciar_grupo(
        db,
        f"<b>Jornada cancelada</b>\n"
        f"{_limpio(jornada.hipodromo_nombre)} {_limpio(jornada.fecha)}\n"
        f"{_limpio(motivo) or 'Sin motivo anotado.'}\n\n"
        f"<i>El administrador se encarga de las devoluciones.</i>",
        clase="jornada_cancelada",
    )


def _pdf_de(jornada: Jornada) -> Path | None:
    """El PDF de la jornada, si esta maquina puede imprimirlo.

    Si no se puede (ni WeasyPrint ni navegador), el aviso sale IGUAL, solo que
    sin el archivo adjunto. Un PDF que no salio no es razon para que el grupo
    se quede sin enterarse de los resultados.
    """
    from app.informe_pdf import NoSePudoImprimir, pdf_de

    try:
        return pdf_de(jornada)
    except NoSePudoImprimir as e:
        print(f"[avisos] el PDF no salio, mando el aviso sin el: {e}")
        return None
