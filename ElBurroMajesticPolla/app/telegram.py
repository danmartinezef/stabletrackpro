# -*- coding: utf-8 -*-
"""TELEGRAM: los avisos al privado del administrador y al grupo.

DOS DESTINOS, Y NO SE MEZCLAN NUNCA
-----------------------------------
  ADMIN (privado)  lo que lleva datos de una persona: nombre real, usuario,
                   telefono, cuanto hay que cobrarle o devolverle.
  GRUPO (difusion) lo que puede leer cualquiera: que se abrio la jornada, que
                   cerro, la tabla y los ganadores, con su PDF.

La linea entre los dos es la misma que en la hoja: en el grupo no aparece el
telefono de nadie ni quien no ha pagado. Por eso `avisar_admin` y
`anunciar_grupo` son funciones distintas y no una sola con un parametro: un
parametro se equivoca, dos funciones no.

TRES REGLAS QUE NO SE TOCAN
---------------------------
1. SE GUARDA PRIMERO, SE MANDA DESPUES. El aviso se anota en la tabla `avisos`
   y recien ahi se intenta mandar. Si Telegram esta caido, el texto no se
   pierde: queda pendiente y `reenviar_avisos.py` lo manda luego.

2. TELEGRAM NO PUEDE TUMBAR NADA. Si falla, se anota el error y la vida sigue.
   Una polla no se deja de sellar porque un servidor de Messenger tuvo un mal
   dia. Por eso todo lo de aqui atrapa cualquier excepcion.

3. EL TOKEN NO SE ESCRIBE EN NINGUN LADO. Ni en el codigo, ni en los registros,
   ni en los mensajes de error. Sale del .env y de ahi no se mueve. Si un token
   termina en el historial de git, de ahi no se saca mas.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.config import (
    BURRO_DB,
    TELEGRAM_ADMIN,
    TELEGRAM_GRUPO,
    TELEGRAM_SEGUNDOS,
    TELEGRAM_TOKEN,
)
from app.horas import ahora_utc
from app.modelos import (
    AVISO_ENVIADO,
    AVISO_FALLIDO,
    AVISO_PENDIENTE,
    AVISO_SIN_CONFIGURAR,
    Aviso,
)

ADMIN = "admin"
GRUPO = "grupo"

# CUANDO UN GRUPO PASA A SUPERGRUPO, TELEGRAM LE CAMBIA EL NUMERO. Paso el
# 31 de octubre: el canal dejo de recibir y nadie se entero hasta que falto
# la hoja sellada. Telegram dice cual es el numero nuevo en el mismo error,
# asi que se toma de ahi, se reintenta y se apunta en este archivo, que
# manda sobre el .env. El .env no se toca desde aqui: es de quien administra.
CHATS_NUEVOS = BURRO_DB.parent / "telegram_chats_nuevos.json"


def _chats_nuevos() -> dict:
    try:
        return json.loads(CHATS_NUEVOS.read_text(encoding="utf-8"))
    except Exception:
        return {}


_chats = {ADMIN: TELEGRAM_ADMIN, GRUPO: TELEGRAM_GRUPO}
_chats.update({k: str(v) for k, v in _chats_nuevos().items() if k in _chats and v})


def _apuntar_chat_nuevo(destino: str, nuevo: str) -> None:
    _chats[destino] = nuevo
    try:
        guardados = _chats_nuevos()
        guardados[destino] = nuevo
        CHATS_NUEVOS.write_text(json.dumps(guardados), encoding="utf-8")
    except Exception:
        pass  # se queda en memoria; al reiniciar se volvera a descubrir
    print(f"[telegram] el chat de «{destino}» cambio de numero: ahora {nuevo}", flush=True)


def configurado() -> bool:
    return bool(TELEGRAM_TOKEN and (_chats[ADMIN] or _chats[GRUPO]))


def como_esta() -> dict:
    """Para /api/salud. Dice si esta listo SIN decir el token."""
    return {
        "token": "puesto" if TELEGRAM_TOKEN else "falta",
        "chat_admin": _chats[ADMIN] or "falta",
        "chat_grupo": _chats[GRUPO] or "falta",
        "listo": configurado(),
    }


def _chat_de(destino: str) -> str:
    return _chats[ADMIN] if destino == ADMIN else _chats[GRUPO]


def _sin_token(texto: str) -> str:
    """Quita el token de un mensaje de error antes de guardarlo.

    Telegram devuelve la URL completa en algunos errores de red, y la URL
    LLEVA EL TOKEN DENTRO. Si eso se guarda en la base o se imprime en un
    registro, el token queda escrito en un sitio que nadie vigila.
    """
    if TELEGRAM_TOKEN and TELEGRAM_TOKEN in texto:
        texto = texto.replace(TELEGRAM_TOKEN, "«token»")
    return texto[:500]


def _mandar(destino: str, texto: str, archivo: Path | None, otra_vez: bool = True) -> str:
    """Lo manda de verdad. Devuelve "" si salio bien, o el motivo del fallo."""
    chat = _chat_de(destino)
    if not chat:
        return f"no hay chat configurado para «{destino}»"

    base = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
    try:
        with httpx.Client(timeout=TELEGRAM_SEGUNDOS) as cliente:
            if archivo is not None and archivo.exists():
                with archivo.open("rb") as f:
                    r = cliente.post(
                        f"{base}/sendDocument",
                        data={
                            "chat_id": chat,
                            "caption": texto[:1024],
                            "parse_mode": "HTML",
                        },
                        files={"document": (archivo.name, f, "application/pdf")},
                    )
            else:
                r = cliente.post(
                    f"{base}/sendMessage",
                    data={
                        "chat_id": chat,
                        "text": texto[:4096],
                        "parse_mode": "HTML",
                        "disable_web_page_preview": "true",
                    },
                )
    except Exception as e:
        return _sin_token(f"{type(e).__name__}: {e}")

    if r.status_code == 200 and r.json().get("ok"):
        return ""

    # El grupo paso a supergrupo: Telegram da el numero nuevo. Se apunta y se
    # reintenta UNA vez con el.
    try:
        nuevo = (r.json().get("parameters") or {}).get("migrate_to_chat_id")
    except Exception:
        nuevo = None
    if nuevo and otra_vez:
        _apuntar_chat_nuevo(GRUPO if destino != ADMIN else ADMIN, str(nuevo))
        return _mandar(destino, texto, archivo, otra_vez=False)

    # El motivo que da Telegram, tal cual, que suele ser claro:
    # "chat not found", "bot was blocked by the user", "Unauthorized".
    try:
        motivo = r.json().get("description", r.text)
    except Exception:
        motivo = r.text
    return _sin_token(f"Telegram dijo {r.status_code}: {motivo}")


def anotar(
    db: Session,
    destino: str,
    texto: str,
    archivo: Path | None = None,
    clase: str = "",
) -> Aviso:
    """Guarda el aviso y lo intenta mandar. Nunca revienta."""
    aviso = Aviso(
        destino=destino,
        clase=clase,
        texto=texto,
        archivo=str(archivo) if archivo else "",
        estado=AVISO_PENDIENTE,
    )
    db.add(aviso)
    db.commit()

    if not configurado():
        aviso.estado = AVISO_SIN_CONFIGURAR
        aviso.error = "Falta el token o el chat en el .env"
        db.commit()
        return aviso

    _intentar(db, aviso, archivo)
    return aviso


def _intentar(db: Session, aviso: Aviso, archivo: Path | None = None) -> None:
    if archivo is None and aviso.archivo:
        archivo = Path(aviso.archivo)

    aviso.intentos += 1
    fallo = _mandar(aviso.destino, aviso.texto, archivo)
    if fallo:
        aviso.estado = AVISO_FALLIDO
        aviso.error = fallo
    else:
        aviso.estado = AVISO_ENVIADO
        aviso.error = ""
        aviso.enviado_utc = ahora_utc()
    db.commit()


def avisar_admin(
    db: Session, texto: str, archivo: Path | None = None, clase: str = ""
) -> Aviso:
    """Al privado del administrador. Aqui SI van los datos de la persona.

    Acepta archivo porque la hoja de despues de cada carrera le llega tambien
    a el: antes solo iba al grupo y acababa enterandose por el mismo canal
    que todos, con el telefono lleno de mensajes de la gente.
    """
    return anotar(db, ADMIN, texto, archivo=archivo, clase=clase)


def anunciar_grupo(
    db: Session, texto: str, archivo: Path | None = None, clase: str = ""
) -> Aviso:
    """Al grupo. Aqui NO va el telefono de nadie ni quien no ha pagado."""
    return anotar(db, GRUPO, texto, archivo=archivo, clase=clase)


def reintentar_pendientes(db: Session, cuantos: int = 50) -> dict:
    """Vuelve a mandar lo que quedo sin salir. Lo llama `reenviar_avisos.py`.

    Sirve para dos casos que van a pasar: que Telegram estuviera caido, y que
    el token se haya puesto DESPUES de que el sistema ya empezo a trabajar.
    """
    if not configurado():
        return {"listo": False, "motivo": "Falta el token o el chat en el .env"}

    pendientes = (
        db.query(Aviso)
        .filter(Aviso.estado.in_([AVISO_PENDIENTE, AVISO_FALLIDO, AVISO_SIN_CONFIGURAR]))
        .order_by(Aviso.id)
        .limit(cuantos)
        .all()
    )
    enviados, siguen = 0, 0
    for aviso in pendientes:
        _intentar(db, aviso)
        if aviso.estado == AVISO_ENVIADO:
            enviados += 1
        else:
            siguen += 1
    return {"listo": True, "enviados": enviados, "siguen_fallando": siguen}


def reintentar_recientes(db: Session, minutos: int = 20) -> int:
    """Vuelve a mandar SOLO los avisos de los ultimos minutos que no salieron.

    Lo llama el vigilante en cada vuelta. El 20 nov 2026 Telegram no contesto
    de 3:08 a 3:15 pm y la hoja de la 3a carrera se quedo sin llegar: el
    aviso estaba guardado como fallido y nadie lo volvia a intentar.

    - Solo los de los ultimos `minutos`: uno de hace horas ya no sirve.
    - No los del ultimo minuto: pueden estar saliendo en este momento.
    - Si su PDF ya se rehizo despues (salio otra hoja mas nueva), no se manda:
      la hoja vieja con el texto viejo confundiria. Queda «descartado».
    """
    if not configurado():
        return 0
    ahora = ahora_utc()
    avisos = (
        db.query(Aviso)
        .filter(
            Aviso.estado.in_([AVISO_PENDIENTE, AVISO_FALLIDO]),
            Aviso.creado_utc >= ahora - timedelta(minutes=minutos),
            Aviso.creado_utc <= ahora - timedelta(minutes=1),
        )
        .order_by(Aviso.id)
        .all()
    )
    enviados = 0
    for aviso in avisos:
        if aviso.archivo:
            ruta = Path(aviso.archivo)
            if ruta.exists():
                hecho = datetime.fromtimestamp(ruta.stat().st_mtime, timezone.utc).replace(tzinfo=None)
                if hecho > aviso.creado_utc + timedelta(minutes=1):
                    aviso.estado = "descartado"
                    aviso.error = (aviso.error or "") + " | ya salio una hoja mas nueva"
                    db.commit()
                    continue
        _intentar(db, aviso)
        if aviso.estado == AVISO_ENVIADO:
            enviados += 1
    return enviados


def probar(db: Session) -> dict:
    """Manda un mensaje de prueba a cada destino y dice que paso en cada uno."""
    sello = datetime.now().strftime("%d/%m/%Y %I:%M %p")
    uno = avisar_admin(
        db,
        f"<b>Prueba de El Burro Majestic</b>\nSi lees esto, los avisos del "
        f"administrador funcionan.\n<i>{sello}</i>",
        clase="prueba",
    )
    dos = anunciar_grupo(
        db,
        f"<b>Prueba de El Burro Majestic</b>\nSi lees esto, los avisos del "
        f"grupo funcionan.\n<i>{sello}</i>",
        clase="prueba",
    )
    return {
        "admin": {"estado": uno.estado, "error": uno.error},
        "grupo": {"estado": dos.estado, "error": dos.error},
    }
