# -*- coding: utf-8 -*-
"""
StableTrack Pro — Servidor móvil (API)
=======================================
API que le da servicio a la app web para teléfono (carpeta mobile/static).
NO reemplaza al programa de escritorio: lee y escribe la MISMA base de datos
(stabletrack.db), reusando directamente las funciones de negocio que ya están
en StableTrackPro.py (cálculo de deuda, listados, autenticación, etc.) — así
no se duplica ni se reinventa ninguna lógica ya probada.

Perfiles con acceso: Dueño, Superadmin, Vendedor.
El perfil Cajero NO tiene acceso — a propósito, nunca se intenta autenticar
un cajero acá (ver /api/auth/login).

Por ahora corre en esta misma PC (no hay VPS todavía). Para probarlo desde el
celular, ambos deben estar en la misma red WiFi, y hay que usar la IP local
de esta PC en vez de "localhost" (ver el mensaje que imprime al arrancar).
"""
import os
import re
import sys
import json
from datetime import datetime, timedelta, timezone
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import StableTrackPro as core  # noqa: E402  — reusa TODA la lógica de negocio ya existente

from fastapi import FastAPI, HTTPException, Depends, Header, Response, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from jose import jwt, JWTError

# ── Config del servidor ──────────────────────────────────────────────────────
def _clave_firma() -> str:
    """La clave con la que se firman los pases de sesión.

    Antes venía escrita en el código con un valor por defecto. En una red de casa
    da igual, pero en un servidor expuesto a internet esa clave ES la seguridad:
    quien la conozca puede fabricarse un pase de Superadmin y entrar a todo. Y
    estando en el código, la conoce cualquiera que vea el archivo.

    Ahora se genera sola la primera vez, al azar, y se guarda junto a los demás
    datos de la app (fuera del proyecto, para que no viaje en el historial ni en
    una copia de la carpeta). Se puede forzar otra con la variable de entorno
    STABLETRACK_MOBILE_SECRET, que es lo habitual en un servidor.
    """
    de_entorno = os.environ.get("STABLETRACK_MOBILE_SECRET")
    if de_entorno:
        return de_entorno
    ruta = core._ruta_datos("clave_movil.txt")
    try:
        with open(ruta, encoding="utf-8") as f:
            guardada = f.read().strip()
        if len(guardada) >= 40:
            return guardada
    except Exception:
        pass
    import secrets
    nueva = secrets.token_urlsafe(48)
    try:
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(nueva)
        if os.name == "nt":
            import subprocess
            subprocess.call(["attrib", "+H", ruta],
                            stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        # Si no se puede guardar, igual se usa: peor es una clave conocida. Lo
        # único que pasa es que las sesiones se cierran al reiniciar el servidor.
        pass
    return nueva


SECRET_KEY = _clave_firma()
ALGORITHM = "HS256"

# Cuánto dura la sesión antes de tener que volver a escribir la clave. Los perfiles
# que manejan plata duran menos: si a alguien le roban el teléfono, la ventana en
# que puede tocar dinero ajeno es corta. El Dueño dura más porque entra todos los
# días desde su propio teléfono y obligarlo a loguearse seguido no suma seguridad,
# solo molestia (y termina poniendo una clave más fácil).
TOKEN_HORAS_POR_ROL = {
    "superadmin": 48,        # 2 días
    "admin": 48,             # 2 días
    "dueño": 24 * 7,         # 1 semana
}
TOKEN_HORAS_DEFECTO = 24

app = FastAPI(title="StableTrack Pro — Móvil")

# ── De dónde se acepta que llamen (CORS) ─────────────────────────────────────
# La pantalla del teléfono la sirve ESTE mismo servidor, así que las llamadas son
# del mismo origen y no necesitan permiso especial. Antes estaba abierto a
# cualquiera ("*"), o sea que una página cualquiera de internet podía hacerle
# pedidos al servidor con la sesión del usuario. Ahora, por defecto, nadie de
# afuera. Si algún día hace falta (otro dominio, una app aparte), se listan los
# permitidos en la variable de entorno STABLETRACK_ORIGENES, separados por coma.
ORIGENES_PERMITIDOS = [o.strip() for o in
                       os.environ.get("STABLETRACK_ORIGENES", "").split(",") if o.strip()]
if ORIGENES_PERMITIDOS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ORIGENES_PERMITIDOS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


TRAS_PROXY = os.environ.get("STABLETRACK_TRAS_PROXY", "").strip().lower() in ("1", "si", "sí", "true")


@app.middleware("http")
async def _sin_cache(request, call_next):
    """El navegador del celular (sobre todo Safari/Chrome iOS) cachea agresivo
    los .html/.css/.js estáticos — si no se apaga eso, cada vez que se actualiza
    la app el celular puede seguir mostrando una versión vieja hasta que el
    usuario borre caché a mano. Con esto, siempre pide la versión más nueva.

    De paso van las cabeceras de seguridad, que son instrucciones para el
    navegador del usuario:
      · nosniff        — no adivines el tipo de archivo, hacé caso al que digo.
      · DENY           — nadie puede meter esta app dentro de otra página (eso se
                         usa para hacerle clickear al usuario cosas que no ve).
      · Referrer       — al salir a otro sitio no le cuentes de qué página venías.
      · Permissions    — esta app no usa cámara, micrófono ni ubicación: apagalas.
      · HSTS           — una vez que entraste por HTTPS, no vuelvas a entrar sin
                         cifrar aunque alguien te empuje. Solo cuando hay HTTPS
                         de verdad; ponerla sin él dejaría la app inaccesible.
    """
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if TRAS_PROXY:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

core.init_db()  # asegura que la base tenga todas las migraciones al día


# ── Autenticación ────────────────────────────────────────────────────────────
class LoginIn(BaseModel):
    usuario: str
    password: str


def _crear_token(payload: dict) -> str:
    data = payload.copy()
    horas = TOKEN_HORAS_POR_ROL.get(data.get("rol"), TOKEN_HORAS_DEFECTO)
    data["exp"] = datetime.now(timezone.utc) + timedelta(hours=horas)
    return jwt.encode(data, SECRET_KEY, algorithm=ALGORITHM)


def _leer_token(authorization: Optional[str]) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sin sesión — iniciá sesión de nuevo.")
    token = authorization.split(" ", 1)[1]
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(401, "Sesión vencida o inválida — iniciá sesión de nuevo.")


def usuario_actual(authorization: Optional[str] = Header(None)) -> dict:
    return _leer_token(authorization)


def solo_dueno(u: dict = Depends(usuario_actual)) -> dict:
    if u.get("rol") != "dueño":
        raise HTTPException(403, "Esta sección es solo para el perfil Dueño.")
    return u


def solo_superadmin(u: dict = Depends(usuario_actual)) -> dict:
    if u.get("rol") != "superadmin":
        raise HTTPException(403, "Esta sección es solo para el Superadmin.")
    return u


def solo_vendedor(u: dict = Depends(usuario_actual)) -> dict:
    """El rol Vendedor se eliminó. Las rutas /api/vendedor/ siguen definidas pero
    ya no las puede alcanzar nadie: no hay forma de obtener un pase con ese rol.
    Se quitan del archivo en una limpieza aparte, sin prisa."""
    raise HTTPException(403, "El perfil Vendedor ya no existe.")


def solo_admin(u: dict = Depends(usuario_actual)) -> dict:
    if u.get("rol") != "admin":
        raise HTTPException(403, "Esta sección es solo para el perfil Admin.")
    return u


@app.get("/api/config/dias")
def config_dias():
    """Los días de la semana, en el mismo orden y con los mismos números que usa la
    computadora (0=lunes … 6=domingo). Así el teléfono no los lleva escritos aparte
    y no hay forma de que se desfasen."""
    return {"dias": core.DIAS_SEMANA}


@app.get("/api/config/comision")
def config_comision():
    """La comisión fija de StableTrack, para que el teléfono no la lleve escrita a
    mano. Si algún día cambia, cambia en un solo lugar y las dos versiones la leen
    de ahí."""
    return {"pct_stabletrack": core.pct_stabletrack()}


# ── Freno a los intentos de clave ────────────────────────────────────────────
# Sin esto, cualquiera puede probar miles de claves por minuto hasta acertar. Con
# esto, después de 5 fallos hay que esperar, y la espera crece: 1, 5, 15 y 60
# minutos. Un usuario que se equivocó tres veces no lo nota; el que está probando
# a ciegas pasa de miles de intentos por hora a un puñado.
#
# Se cuenta por usuario + dirección de internet, no solo por usuario: si no, con
# fallar adrede el login de alguien se lo podría dejar afuera a propósito.
_INTENTOS: dict = {}
_FALLOS_LIBRES = 5
_ESPERAS_MINUTOS = [1, 5, 15, 60]
_OLVIDO_MINUTOS = 60 * 3      # tres horas sin fallar y se borra el historial


def _ip_cliente(request) -> str:
    """De dónde viene el pedido. Detrás del proxy que pone el HTTPS, la dirección
    real viene en una cabecera; solo se le hace caso si se avisó que hay proxy
    (si no, cualquiera la escribiría a mano para saltarse el freno)."""
    if TRAS_PROXY:
        reenviada = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if reenviada:
            return reenviada
    return getattr(getattr(request, "client", None), "host", "?") or "?"


def _espera_pendiente(clave: str) -> int:
    """Segundos que faltan para poder volver a intentar. 0 = puede intentar."""
    reg = _INTENTOS.get(clave)
    if not reg:
        return 0
    fallos, ultimo = reg
    if (datetime.now(timezone.utc) - ultimo).total_seconds() > _OLVIDO_MINUTOS * 60:
        _INTENTOS.pop(clave, None)
        return 0
    if fallos < _FALLOS_LIBRES:
        return 0
    paso = min(fallos - _FALLOS_LIBRES, len(_ESPERAS_MINUTOS) - 1)
    listo = ultimo + timedelta(minutes=_ESPERAS_MINUTOS[paso])
    faltan = (listo - datetime.now(timezone.utc)).total_seconds()
    return max(0, int(faltan) + 1)


def _anotar_fallo(clave: str):
    fallos, _ = _INTENTOS.get(clave, (0, None))
    _INTENTOS[clave] = (fallos + 1, datetime.now(timezone.utc))
    if len(_INTENTOS) > 5000:      # que no crezca sin límite si alguien insiste
        viejo = min(_INTENTOS, key=lambda k: _INTENTOS[k][1])
        _INTENTOS.pop(viejo, None)


def _texto_espera(seg: int) -> str:
    if seg < 90:
        return f"{seg} segundos"
    return f"{round(seg / 60)} minutos"


@app.post("/api/auth/login")
def login(datos: LoginIn, request: Request):
    u, p = datos.usuario.strip(), datos.password
    if not u:
        raise HTTPException(400, "Falta el usuario.")

    intentos = f"{u.lower()}|{_ip_cliente(request)}"
    espera = _espera_pendiente(intentos)
    if espera:
        raise HTTPException(429, "Demasiados intentos fallidos. Probá de nuevo en "
                                 f"{_texto_espera(espera)}.")

    # 1) Superadmin — comparación de usuario SIN distinguir mayúsculas: en el
    #    teclado del celular es fácil escribir "superadmin" en vez de
    #    "SUPERADMIN" (el campo usa autocapitalize="none" a propósito para no
    #    estorbar a los demás usuarios). El escritorio exige mayúsculas exactas
    #    porque ahí es costumbre del usuario, pero acá conviene ser tolerante.
    if u.upper() == core.SUPER_ADMIN["usuario"].upper():
        if core._verificar_password_superadmin(p):
            _INTENTOS.pop(intentos, None)
            token = _crear_token({"sub": core.SUPER_ADMIN["usuario"], "rol": "superadmin",
                                  "nombre": "Super Administrador"})
            return {"token": token, "rol": "superadmin", "nombre": "Super Administrador"}
        _anotar_fallo(intentos)
        raise HTTPException(401, "Contraseña incorrecta.")

    # 2) Dueño
    cli = core.autenticar_cliente(u, p)
    if cli is not None:
        if cli.get("_deshabilitado"):
            raise HTTPException(403, "Esta cuenta está deshabilitada. Contactá al administrador.")
        _INTENTOS.pop(intentos, None)
        token = _crear_token({"sub": u, "rol": "dueño", "cliente_id": cli["cliente_id"],
                              "nombre": cli.get("nombre") or "Propietario"})
        return {"token": token, "rol": "dueño", "nombre": cli.get("nombre") or "Propietario",
                "nombre_negocio": cli.get("nombre_negocio") or ""}

    # 3) Admin (ve su cartera). El perfil Vendedor ya no existe y el Cajero nunca
    #    se intenta acá — a propósito, el celular no es para cajeros.
    adm = core.autenticar_admin(u, p)
    if adm is not None:
        if adm.get("_deshabilitado"):
            raise HTTPException(403, "Esta cuenta está deshabilitada. Contactá al administrador.")
        _INTENTOS.pop(intentos, None)
        token = _crear_token({"sub": u, "rol": "admin", "admin_id": adm["admin_id"],
                              "nombre": adm.get("nombre") or u})
        return {"token": token, "rol": "admin", "nombre": adm.get("nombre") or u}

    _anotar_fallo(intentos)
    raise HTTPException(401, "Usuario o contraseña incorrectos.")


# ── Helpers compartidos ───────────────────────────────────────────────────────
def _verificar_clave_dueno(cliente_id: int, password: str) -> bool:
    """Mismo chequeo que el escritorio (_pedir_clave_dueno): valida la clave del
    dueño contra la DB y migra una clave vieja sin hashear si corresponde."""
    import sqlite3
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        row = conn.execute("SELECT password FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        conn.close()
    except Exception:
        row = None
    real = row[0] if row else None
    if real is None or not password:
        return False
    if core._verificar_password(password, real):
        if core._password_necesita_migrar(real):
            core.actualizar_cliente(cliente_id, password=password)
        return True
    return False


def _soporte_tg_cfg(cliente_id: int = 0) -> tuple:
    """(token, chat_id) del bot de soporte. El chat es el del ENCARGADO DIRECTO
    del cliente, igual que en la computadora — se delega al núcleo para que las
    dos versiones no puedan separarse."""
    tok = core.neg_get(0, "soporte_tg_token", None) or core._cargar_config().get("soporte_tg_token")
    chat = (core.chat_encargado(cliente_id) if cliente_id else None) or core._chat_acciones()
    return (str(tok).strip() if tok else ""), (str(chat).strip() if chat else "")


def _soporte_tg_push(cliente_id: int, texto: str):
    """Igual que DueñoApp._soporte_tg_push, sin GUI. Best-effort (nunca lanza)."""
    tok, chat = _soporte_tg_cfg(cliente_id)
    if not tok or not chat:
        return
    try:
        import urllib.request, urllib.parse
        cli = next((c for c in core.listar_clientes() if c["id"] == cliente_id), {}) or {}
        negocio = cli.get("nombre_negocio") or cli.get("usuario") or "Dueño"
        prefijo = f"💬 {negocio} (cliente {cliente_id}):\n"
        data = urllib.parse.urlencode({"chat_id": chat, "text": prefijo + texto}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=data)
        urllib.request.urlopen(req, timeout=15)
    except Exception:
        pass


def _alerta_tg_push(cliente_id: int, texto: str):
    """Alerta al Telegram DEL DUEÑO. Si no lo conectó, no se manda a ningún lado:
    se queda en su app. Antes caía al chat del equipo como respaldo y eso volcaba
    la operación diaria del cliente en el chat del proveedor. Reusa el ruteo del
    escritorio para que las dos versiones decidan exactamente igual."""
    core._alerta_tg_push(cliente_id, texto)


def _log_accion_dueno(cliente_id: int, accion: str, ticket=None, monto=None):
    """Igual que DueñoApp._log_accion_dueno, sin GUI (auditoría + Telegram).

    `ticket` puede ser el dict de un ticket (acciones sobre tickets/carreras) o un
    texto suelto: las acciones de configuración —cajeros, locales, topes, alertas—
    no tienen ticket que referenciar y solo necesitan describirse.
    """
    if isinstance(ticket, dict):
        detalle = f"{accion} · {ticket.get('codigo', '')} (id {ticket.get('id', '')})"
    elif ticket:
        detalle = f"{accion} · {ticket}"
    else:
        detalle = accion
    if monto is not None:
        detalle += f" · {core.formato_monto(monto)}"
    try:
        with open(os.path.join(core._DIR, "acciones_dueno.log"), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] cliente={cliente_id} · MÓVIL · {detalle}\n")
    except Exception:
        pass
    import threading
    threading.Thread(target=_alerta_tg_push, args=(cliente_id, f"📱 {detalle}"), daemon=True).start()


def _estado_ticket(t: dict) -> str:
    """Mismo vocabulario de 8 estados que _estado_ticket_display en el escritorio."""
    if t.get("anulado"):
        return "Anulado"
    if t.get("cobrado"):
        return "Cobrado"
    r = t.get("resultado", "pendiente")
    return {"reembolso": "Reembolso", "suspendida": "Suspendida", "vencido": "Vencido",
            "ganador": "Pendiente", "perdedor": "Perdedor"}.get(r, "Abierto")


def _fmt(v) -> str:
    return core.formato_monto(v or 0)


# ── DUEÑO ─────────────────────────────────────────────────────────────────────
@app.get("/api/dueno/resumen")
def dueno_resumen(local_id: Optional[int] = None, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    tickets = core.load_tickets(cid)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    hoy = datetime.now().strftime("%Y-%m-%d")
    hoy_t = [t for t in tickets if t.get("fecha", "").startswith(hoy)]
    activos = [t for t in hoy_t if not t.get("anulado")]
    apostado = sum(t.get("monto", 0) for t in activos)
    pagado = sum(t.get("premio", 0) for t in activos if t.get("cobrado"))
    deuda = core.calcular_deuda_cliente(cid)
    vencidos_hoy = sum(1 for t in hoy_t if not t.get("anulado") and t.get("resultado") == "vencido")
    reembolso_hoy = sum(1 for t in hoy_t if not t.get("anulado") and t.get("resultado") == "reembolso")
    monto_reembolso_hoy = sum(t.get("monto", 0) for t in hoy_t
                              if not t.get("anulado") and t.get("resultado") == "reembolso")
    return {
        "emitidos_hoy": len(hoy_t),
        "anulados_hoy": sum(1 for t in hoy_t if t.get("anulado")),
        "vencidos_hoy": vencidos_hoy,
        "reembolso_hoy": reembolso_hoy, "reembolso_hoy_fmt": _fmt(monto_reembolso_hoy),
        "apostado_hoy": apostado, "apostado_hoy_fmt": _fmt(apostado),
        "pagado_hoy": pagado, "pagado_hoy_fmt": _fmt(pagado),
        "utilidad_hoy": apostado - pagado, "utilidad_hoy_fmt": _fmt(apostado - pagado),
        "deuda": deuda, "deuda_fmt": _fmt(deuda),
    }


@app.get("/api/dueno/locales")
def dueno_locales(u: dict = Depends(solo_dueno)):
    return core.listar_locales(u["cliente_id"])


@app.get("/api/dueno/cajeros")
def dueno_cajeros(local_id: Optional[int] = None, u: dict = Depends(solo_dueno)):
    cajeros = core.listar_cajeros(u["cliente_id"])
    out = []
    for login, d in cajeros.items():
        if not isinstance(d, dict):
            d = {"nombre": str(d)}
        if local_id and d.get("local_id") not in (local_id, None):
            continue
        out.append({"login": login, "nombre": d.get("nombre", login),
                    "activo": bool(d.get("activo", True)), "caja_num": d.get("caja_num", 0),
                    "local_id": d.get("local_id"),
                    "usuario_login": d.get("usuario_login", "") or ""})
    return out


@app.get("/api/dueno/historial_filtros")
def dueno_historial_filtros(u: dict = Depends(solo_dueno)):
    """Opciones para llenar los desplegables de filtro del Historial (igual que
    en el escritorio): hipódromos con tickets, cajeros y tipos de apuesta.

    El listado de hipódromos combina dos fuentes: los que YA tienen algún
    ticket (para poder filtrar historial viejo) y los que están ACTIVOS
    AHORA MISMO o pronto (mismo criterio que "Cerrar carrera" en escritorio:
    solo los permitidos, nunca los que el dueño tiene desactivados) — así no
    faltan hipódromos con carreras hoy aunque todavía no se les haya emitido
    ningún ticket, pero tampoco aparecen hipódromos que ya terminaron de
    correr hace rato (ej. una pista con carreras solo en la mañana no debe
    seguir apareciendo en la noche)."""
    cid = u["cliente_id"]
    tickets = core.load_tickets(cid)
    hip_historial = {t.get("hipodromo", "") for t in tickets if t.get("hipodromo")}
    permitidos = core._cargar_config().get("hipodromos_permitidos")
    try:
        import sqlite3
        # OJO: NO usar date('now') de SQLite — es la fecha en UTC, y la columna
        # `fecha` de carreras se llena con la fecha LOCAL de esta PC (mismo criterio
        # que el resto del programa, ver _hay_datos_hoy). A la medianoche UTC
        # (que NO es medianoche acá) esas dos fechas quedan desfasadas un día y la
        # consulta dejaba de encontrar las carreras de "hoy" — o traía otro día.
        hoy_local = datetime.now().strftime("%Y-%m-%d")
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        filas_hoy = conn.execute(
            "SELECT DISTINCT h.codigo, h.nombre, c.hora_utc FROM carreras c "
            "JOIN hipodromos h ON h.id = c.id_hipodromo WHERE c.fecha = ?", (hoy_local,)
        ).fetchall()
        conn.close()
    except Exception:
        filas_hoy = []
    ahora_utc = datetime.now(timezone.utc)
    hip_hoy = set()
    for codigo, nombre, hora_utc in filas_hoy:
        if permitidos is not None and codigo not in permitidos:
            continue
        if hora_utc:
            try:
                hu = datetime.fromisoformat(hora_utc.replace("Z", "+00:00"))
                if hu.tzinfo is None:
                    hu = hu.replace(tzinfo=timezone.utc)
                # Misma ventana que "Cerrar carrera": de 1h atrás a 8h adelante.
                # Fuera de ahí, la pista ya terminó de correr por hoy (o falta
                # demasiado) y no tiene sentido mostrarla como "activa".
                delta_h = (hu - ahora_utc).total_seconds() / 3600
                if delta_h < -1 or delta_h > 8:
                    continue
            except Exception:
                pass
        hip_hoy.add(nombre)
    hipodromos = sorted(hip_historial | hip_hoy)
    cajeros_map = core.listar_cajeros(cid)
    cajeros = [{"login": login, "nombre": (d.get("nombre", login) if isinstance(d, dict) else login)}
               for login, d in cajeros_map.items()]
    cajeros.sort(key=lambda c: c["nombre"].lower())
    return {"hipodromos": hipodromos, "cajeros": cajeros, "tipos": core.TIPOS_APUESTA,
            "estados": ["Abierto", "Pendiente", "Cobrado", "Perdedor", "Reembolso",
                        "Suspendida", "Vencido", "Anulado"]}


@app.get("/api/dueno/historial")
def dueno_historial(local_id: Optional[int] = None, estado: Optional[str] = None,
                     tipo: Optional[str] = None, cajero: Optional[str] = None,
                     hipodromo: Optional[str] = None,
                     desde: Optional[str] = None, hasta: Optional[str] = None,
                     buscar: Optional[str] = None, limite: int = 100,
                     u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    tickets = [t for t in core.load_tickets(cid)]
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if cajero:
        tickets = [t for t in tickets if t.get("caja_id") == cajero]
    if tipo:
        tickets = [t for t in tickets if t.get("tipo") == tipo]
    if hipodromo:
        tickets = [t for t in tickets if t.get("hipodromo") == hipodromo]
    if desde:
        tickets = [t for t in tickets if t.get("fecha", "") >= desde]
    if hasta:
        tickets = [t for t in tickets if t.get("fecha", "") <= hasta + " 23:59:59"]
    if buscar:
        q = buscar.strip().lower()
        tickets = [t for t in tickets if q in str(t.get("codigo", "")).lower()
                  or q in str(t.get("hipodromo", "")).lower()]
    if estado and estado != "Todos":
        tickets = [t for t in tickets if _estado_ticket(t) == estado]
    tickets = sorted(tickets, key=lambda x: x.get("fecha", ""), reverse=True)[:limite]

    cajeros_map = core.listar_cajeros(cid)
    def nombre_caja(login):
        d = cajeros_map.get(login)
        return (d.get("nombre", login) if isinstance(d, dict) else login) or login

    return [{
        "id": t.get("id"), "codigo": t.get("codigo", ""), "fecha": t.get("fecha", ""),
        "cajero": nombre_caja(t.get("caja_id", "")), "id_caja": t.get("caja_num", 0),
        "hipodromo": t.get("hipodromo", ""), "tipo": t.get("tipo", ""),
        "carrera_num": core._num_carrera_ticket(t),
        "monto": t.get("monto", 0), "monto_fmt": _fmt(t.get("monto", 0)),
        "premio": t.get("premio", 0), "premio_fmt": _fmt(t.get("premio", 0)),
        "cobrado": bool(t.get("cobrado")), "anulado": bool(t.get("anulado")),
        "estado": _estado_ticket(t),
    } for t in tickets]


# ── Acciones sobre un ticket (cobrar / anular / solicitar eliminación) ────────
# Mismas reglas y mismo requisito de clave que el escritorio (_dueno_cobrar_ticket
# / _dueno_anular_ticket / _dueno_solicitar_eliminacion). Se identifica el ticket
# por su código (único) en vez de por posición en memoria, porque acá no hay una
# lista "cargada" persistente como en la ventana de escritorio.
class TicketAccionIn(BaseModel):
    codigo: str
    password: str


def _buscar_ticket(cid: int, codigo: str) -> dict:
    t = next((t for t in core.load_tickets(cid) if t.get("codigo") == codigo), None)
    if t is None:
        raise HTTPException(404, "No se encontró ese ticket.")
    return t


@app.post("/api/dueno/ticket/cobrar")
def dueno_cobrar_ticket(datos: TicketAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    t = _buscar_ticket(cid, datos.codigo)
    if t.get("anulado"):
        raise HTTPException(400, "Este ticket está anulado; no se puede cobrar.")
    if t.get("cobrado"):
        raise HTTPException(400, "Este ticket ya fue cobrado.")
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")

    resultado = t.get("resultado", "pendiente")
    if resultado == "perdedor":
        raise HTTPException(400, "Este ticket es perdedor; no hay premio que pagar.")

    if resultado == "reembolso":
        # Carrera suspendida o caballo retirado: se paga el monto de reembolso.
        premio_final = (t.get("reembolso_monto") or t.get("premio")
                        or t.get("total_apuesta") or t.get("monto", 0))
    else:
        # PAGO CON DIVIDENDO OFICIAL + incentivo — IDÉNTICO al escritorio
        # (_buscar_cobro): NUNCA se paga con el estimado guardado al emitir. Si TVG
        # todavía no publicó el dividendo, no se paga (el dueño reintenta en unos min).
        premio_real, hay = core._resultado_ticket(t)
        if not hay or premio_real is None:
            raise HTTPException(400, "La carrera aún no tiene dividendos oficiales "
                                     "publicados. Intenta de nuevo en unos minutos.")
        if premio_real <= 0:
            raise HTTPException(400, "Este ticket no resultó ganador; no hay premio.")
        incentivo    = core.incentivo_pago(t.get("total_apuesta", t.get("monto", 0)))
        premio_final = premio_real + incentivo

    core.update_ticket_premio(t["id"], premio_final)
    core.update_ticket_status(t["id"], cobrado=True)
    _log_accion_dueno(cid, "COBRO (móvil)", t, premio_final)
    return {"ok": True,
            "mensaje": f"Ticket {t['codigo']} cobrado. "
                       f"Pagar al apostador: {core.formato_monto(premio_final)}."}


@app.post("/api/dueno/ticket/anular")
def dueno_anular_ticket(datos: TicketAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    t = _buscar_ticket(cid, datos.codigo)
    if t.get("anulado"):
        raise HTTPException(400, "Este ticket ya está anulado.")
    era_cobrado = bool(t.get("cobrado"))
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    if era_cobrado:
        core.update_ticket_status(t["id"], anulado=True, cobrado=False)
    else:
        core.update_ticket_status(t["id"], anulado=True)
    _log_accion_dueno(cid, "ANULACION (móvil)", t, 0)
    return {"ok": True, "mensaje": f"Ticket {t['codigo']} anulado."}


@app.post("/api/dueno/ticket/solicitar_eliminacion")
def dueno_solicitar_eliminacion(datos: TicketAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    t = _buscar_ticket(cid, datos.codigo)
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    cli = next((c for c in core.listar_clientes() if c["id"] == cid), {}) or {}
    negocio = cli.get("nombre_negocio") or cli.get("usuario") or "Dueño"
    detalle = (f"{negocio} (cliente {cid}) · Ticket {t.get('codigo','')} · "
               f"Carrera {t.get('carrera','')} · {core.formato_monto(t.get('monto',0))} · "
               f"Estado {_estado_ticket(t)} · [enviado desde el móvil]")
    core.crear_solicitud("eliminar_ticket", cid, t.get("codigo", ""), detalle)
    # Va por el MISMO ruteo que el escritorio: al ENCARGADO DIRECTO del cliente,
    # no a un chat compartido donde lo ve todo el equipo.
    core.notificar_evento_async("solicitud_eliminar", "🗑 SOLICITUD DE ELIMINACIÓN DE TICKET",
                                cid, detalle)
    _log_accion_dueno(cid, "SOLICITUD ELIMINACION (móvil)", t, 0)
    return {"ok": True,
            "mensaje": "Ya enviamos tu solicitud al equipo de StableTrack y será solucionada en breve."}


# ── Cerrar / suspender carrera manualmente ─────────────────────────────────────
# El escritorio arma esta lista desde HIPODROMOS (memoria viva, poblada por el
# scraper de TVG dentro del proceso de escritorio). El servidor móvil es OTRO
# proceso — no comparte esa memoria — así que acá se arma la lista leyendo
# directamente la tabla `carreras` de la DB (misma fuente de la que TVG termina
# enlazando el db_carrera_id), filtrando por hipódromos permitidos y por una
# ventana de horario razonable. La acción de cerrar/suspender en sí escribe a
# los mismos archivos compartidos que usa el escritorio, así que el cajero (otro
# proceso también) lo respeta igual sin importar desde dónde se cerró.
def _ts_off_mobile(nombre: str, numero) -> Optional[bool]:
    """Igual que core._ts_esta_off(), pero sin depender de la lista HIPODROMOS en
    memoria (vacía en este proceso — el mobile server nunca corre el scraper de
    TVG). Recibe el nombre directo desde nuestra propia consulta a la DB y lo
    cruza contra los MISMOS archivos compartidos que escriben los daemons de
    TwinSpires y multi-fuente. None = sin dato (ni abierta ni cerrada, según esta fuente)."""
    import json as _json
    estados: dict = {}
    try:
        with open(core.TS_OFF_PATH, encoding="utf-8") as f:
            d = _json.load(f)
        if __import__("time").time() - float(d.get("ts", 0)) <= 30:
            estados = d.get("pistas", {}) or {}
    except Exception:
        pass
    try:
        with open(core.MULTI_FUENTE_OFF_PATH, encoding="utf-8") as f:
            dm = _json.load(f)
        if __import__("time").time() - float(dm.get("ts", 0)) <= 30:
            for nn2, carreras in (dm.get("pistas", {}) or {}).items():
                bucket = estados.setdefault(nn2, {})
                for num, est in carreras.items():
                    if est and num not in bucket:
                        bucket[num] = est
    except Exception:
        pass
    if not estados:
        return None
    nn = core._norm_pista(nombre)
    if not nn:
        return None
    match = None
    if nn in estados:
        match = nn
    elif core._TS_ALIAS.get(nn) in estados:
        match = core._TS_ALIAS[nn]
    else:
        for k in estados:
            if len(k) >= 8 and (k in nn or nn in k) and (match is None or len(k) > len(match)):
                match = k
    if not match:
        return None
    st = estados[match].get(str(numero))
    return None if st is None else st in ("Off", "Closed")


def _stake_cerrada_mobile(nombre: str, numero) -> bool:
    """Igual que core._stake_esta_cerrada(), sin depender de HIPODROMOS."""
    nn = core._norm_pista(nombre)
    if not nn:
        return False
    try:
        numero = int(numero)
    except Exception:
        return False
    ahora_s = __import__("time").time()
    for (sn, num), ts in core._leer_stake_cerradas().items():
        if num == numero and (ahora_s - ts) < core._STAKE_TTL and (nn in sn or sn in nn):
            return True
    return False


def _carrera_sigue_abierta(codigo, nombre, numero, db_id, hora_utc_str) -> bool:
    """True si la carrera TODAVÍA acepta apuestas, usando las mismas señales
    compartidas por archivo que el escritorio (manual, Stake, TwinSpires/multi-
    fuente, suspendida) más un respaldo por reloj (25 min tras la hora programada)."""
    clave = f"db:{db_id}"
    if clave in core._cargar_cierres_manuales():
        return False
    if _stake_cerrada_mobile(nombre, numero):
        return False
    # Suspendida (Abandoned / manual) — mismo archivo que _carrera_suspendida(),
    # reimplementado acá porque esa función también depende de HIPODROMOS.
    nn = core._norm_pista(nombre)
    if nn:
        ahora_s = __import__("time").time()
        for (sn, num), ts in core._leer_suspendidas().items():
            if num == numero and (ahora_s - ts) < core._STAKE_TTL and (nn in sn or sn in nn):
                return False
    ts_off = _ts_off_mobile(nombre, numero)
    if ts_off:
        return False
    if hora_utc_str:
        try:
            hu = datetime.fromisoformat(hora_utc_str.replace("Z", "+00:00"))
            if hu.tzinfo is None:
                hu = hu.replace(tzinfo=timezone.utc)
            espera_min = 25
            if datetime.now(timezone.utc) >= hu + timedelta(minutes=espera_min):
                return False
        except Exception:
            pass
    return True


@app.get("/api/dueno/carreras_cerrables")
def dueno_carreras_cerrables(local_id: Optional[int] = None, u: dict = Depends(solo_dueno)):
    import sqlite3
    permitidos = core._cargar_config().get("hipodromos_permitidos") or None
    ahora_utc = datetime.now(timezone.utc)
    # Fecha LOCAL, no la date('now') de SQLite (UTC) — ver nota igual en
    # dueno_historial_filtros más arriba.
    hoy_local = datetime.now().strftime("%Y-%m-%d")
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    filas = conn.execute(
        "SELECT c.id, h.codigo, h.nombre, c.numero, c.hora, c.hora_utc "
        "FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo "
        "WHERE c.fecha = ? ORDER BY h.nombre, c.numero", (hoy_local,)
    ).fetchall()
    conn.close()
    por_hip = {}
    for f in filas:
        if permitidos is not None and f["codigo"] not in permitidos:
            continue
        # Ventana razonable: no mostrar carreras de hace más de 1h ni de más de 8h en el futuro
        # (evita cargar cientos de carreras del día; la más fina es _carrera_sigue_abierta abajo).
        if f["hora_utc"]:
            try:
                hu = datetime.fromisoformat(f["hora_utc"].replace("Z", "+00:00"))
                if hu.tzinfo is None:
                    hu = hu.replace(tzinfo=timezone.utc)
                delta_h = (hu - ahora_utc).total_seconds() / 3600
                if delta_h < -1 or delta_h > 8:
                    continue
            except Exception:
                pass
        if not _carrera_sigue_abierta(f["codigo"], f["nombre"], f["numero"], f["id"], f["hora_utc"]):
            continue
        d = por_hip.setdefault(f["codigo"], {"codigo": f["codigo"], "nombre": f["nombre"], "carreras": []})
        d["carreras"].append({"db_id": f["id"], "numero": f["numero"], "hora": f["hora"] or ""})
    return sorted(por_hip.values(), key=lambda h: h["nombre"])


class CarreraAccionIn(BaseModel):
    db_id: int
    track_codigo: str
    numero: int
    hipodromo_nombre: str = ""
    local_id: Optional[int] = None
    password: str


@app.post("/api/dueno/cerrar_carrera")
def dueno_cerrar_carrera(datos: CarreraAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = {"db_carrera_id": datos.db_id, "track_codigo": datos.track_codigo, "numero": datos.numero}
    core._cerrar_carrera_manual_local(carrera, datos.local_id)
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "CIERRE CARRERA (móvil)",
                       {"codigo": f"{datos.hipodromo_nombre} #{datos.numero} [{donde}]", "id": datos.db_id}, 0)
    return {"ok": True, "mensaje": f"Carrera #{datos.numero} cerrada en {donde}."}


@app.post("/api/dueno/suspender_carrera")
def dueno_suspender_carrera(datos: CarreraAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = {"db_carrera_id": datos.db_id, "track_codigo": datos.track_codigo, "numero": datos.numero}
    core._suspender_carrera_manual_local(carrera, datos.hipodromo_nombre, datos.local_id)
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "SUSPENSION CARRERA (móvil)",
                       {"codigo": f"{datos.hipodromo_nombre} #{datos.numero} [{donde}]", "id": datos.db_id}, 0)
    return {"ok": True, "mensaje": f"Carrera #{datos.numero} suspendida (reembolso) en {donde}."}


@app.get("/api/dueno/cierres")
def dueno_cierres(local_id: Optional[int] = None, dias: int = 1,
                   desde: Optional[str] = None, hasta: Optional[str] = None,
                   u: dict = Depends(solo_dueno)):
    """dias=0 con desde/hasta usa el rango exacto (igual que "Personalizado" del
    escritorio); dias=-1 significa "Todo" (sin filtro de fecha)."""
    cid = u["cliente_id"]
    tickets = core.load_tickets(cid)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if desde or hasta:
        if desde:
            tickets = [t for t in tickets if t.get("fecha", "") >= desde]
        if hasta:
            tickets = [t for t in tickets if t.get("fecha", "") <= hasta + " 23:59:59"]
    elif dias > 0:
        desde_calc = (datetime.now() - timedelta(days=dias - 1)).strftime("%Y-%m-%d")
        tickets = [t for t in tickets if t.get("fecha", "") >= desde_calc]
    # dias <= 0 sin desde/hasta explícitos ("Todo"): no se filtra por fecha.
    cajeros_map = core.listar_cajeros(cid)
    _ESTADOS = ["Abierto", "Pendiente", "Cobrado", "Perdedor", "Reembolso",
                "Suspendida", "Vencido", "Anulado"]
    out = {}
    for t in tickets:
        login = t.get("caja_id", "")
        if login not in cajeros_map:
            continue
        d = out.setdefault(login, {
            "login": login,
            "nombre": (cajeros_map[login].get("nombre", login)
                      if isinstance(cajeros_map[login], dict) else login),
            "tickets": 0, "apostado": 0, "pagado": 0,
            "estados": {e: 0 for e in _ESTADOS}})
        d["tickets"] += 1
        d["estados"][_estado_ticket(t)] += 1
        if not t.get("anulado"):
            d["apostado"] += t.get("monto", 0)
            if t.get("cobrado"):
                d["pagado"] += t.get("premio", 0)
    filas = list(out.values())
    for f in filas:
        f["utilidad"] = f["apostado"] - f["pagado"]
        f["apostado_fmt"] = _fmt(f["apostado"]); f["pagado_fmt"] = _fmt(f["pagado"])
        f["utilidad_fmt"] = _fmt(f["utilidad"])
        # Solo los estados con algún ticket, para no saturar la tarjeta de la app.
        f["estados_resumen"] = [{"estado": e, "n": n} for e, n in f["estados"].items() if n]
    return sorted(filas, key=lambda x: x["apostado"], reverse=True)


@app.get("/api/dueno/cierres/notas")
def dueno_cierres_notas(local_id: Optional[int] = None, dias: int = 1,
                        desde: Optional[str] = None, hasta: Optional[str] = None,
                        u: dict = Depends(solo_dueno)):
    """Eventos que NO se ven en los números del cierre — hoy solo tickets
    eliminados definitivamente (ya no aparecen en ningún lado del historial,
    así que sin esto desaparecerían sin dejar rastro)."""
    cid = u["cliente_id"]
    if desde or hasta:
        d0, h0 = desde or "0000-01-01", (hasta + " 23:59:59") if hasta else "9999-12-31"
    elif dias > 0:
        d0 = (datetime.now() - timedelta(days=dias - 1)).strftime("%Y-%m-%d")
        h0 = "9999-12-31"
    else:
        d0, h0 = "0000-01-01", "9999-12-31"
    notas = []
    for s in core.listar_solicitudes("resuelta"):
        if s.get("cliente_id") != cid or s.get("tipo") != "eliminar_ticket":
            continue
        fecha = s.get("resuelto_fecha") or s.get("fecha") or ""
        if not (d0 <= fecha <= h0):
            continue
        notas.append({"fecha": fecha, "texto": f"Ticket {s.get('referencia','')} eliminado — {s.get('detalle','')}"})
    return sorted(notas, key=lambda x: x["fecha"], reverse=True)


@app.get("/api/dueno/cierres/pdf")
def dueno_cierres_pdf(local_id: Optional[int] = None, dias: int = 1,
                       desde: Optional[str] = None, hasta: Optional[str] = None,
                       u: dict = Depends(solo_dueno)):
    """PDF descargable del cierre por caja (mismo período/local que la pantalla),
    reusando el mismo escritor de PDF y la misma paleta que el escritorio."""
    import tempfile
    cid = u["cliente_id"]
    tickets = core.load_tickets(cid)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if desde or hasta:
        if desde:
            tickets = [t for t in tickets if t.get("fecha", "") >= desde]
        if hasta:
            tickets = [t for t in tickets if t.get("fecha", "") <= hasta + " 23:59:59"]
    elif dias > 0:
        desde_calc = (datetime.now() - timedelta(days=dias - 1)).strftime("%Y-%m-%d")
        tickets = [t for t in tickets if t.get("fecha", "") >= desde_calc]

    cajeros_map = core.listar_cajeros(cid)
    por_caja = {}
    for t in tickets:
        login = t.get("caja_id", "")
        if login not in cajeros_map:
            continue
        d = por_caja.setdefault(login, {
            "nombre": (cajeros_map[login].get("nombre", login)
                      if isinstance(cajeros_map[login], dict) else login),
            "tickets": 0, "apostado": 0, "pagado": 0})
        d["tickets"] += 1
        if not t.get("anulado"):
            d["apostado"] += t.get("monto", 0)
            if t.get("cobrado"):
                d["pagado"] += t.get("premio", 0)
    filas_caja = sorted(por_caja.values(), key=lambda x: x["apostado"], reverse=True)

    emitidos = len(tickets)
    conteo_estado = {}
    for t in tickets:
        e = _estado_ticket(t)
        conteo_estado[e] = conteo_estado.get(e, 0) + 1
    cobrados = conteo_estado.get("Cobrado", 0)
    anulados = conteo_estado.get("Anulado", 0)
    apostado_tot = sum(t.get("monto", 0) for t in tickets if not t.get("anulado"))
    pagado_tot = sum(t.get("premio", 0) for t in tickets if t.get("cobrado"))
    utilidad_tot = apostado_tot - pagado_tot

    cli = next((c for c in core.listar_clientes() if c["id"] == cid), {})
    negocio = cli.get("nombre_negocio") or cli.get("usuario") or "StableTrack"
    nombre_local = ""
    if local_id:
        loc = next((l for l in core.listar_locales(cid) if l["id"] == local_id), None)
        nombre_local = loc.get("nombre", "") if loc else ""
    periodo_txt = (f"{desde or '…'} a {hasta or '…'}" if (desde or hasta)
                  else ("Todo" if dias <= 0 else f"Últimos {dias} día(s)"))

    AZL = (30, 58, 138); VRD = (5, 150, 105); RJO = (185, 28, 28)
    BLC = (255, 255, 255); GRS = (110, 110, 110); HDR = (219, 234, 254); HDRT = AZL
    p = core._PDFWriter()
    MG, W = p.MARGIN, p.PAGE_W - 2 * p.MARGIN

    band_h = 52
    p.rect(MG, p.y - band_h, W, band_h, fill_rgb=AZL)
    p.text(MG + 10, p.y - 14, "StableTrack Pro", size=16, bold=True, rgb=BLC)
    p.text(MG + 10, p.y - 33, "CIERRE DE CAJA" + (f" — {nombre_local}" if nombre_local else ""),
           size=11, rgb=(180, 210, 255))
    p.y -= band_h + 8

    p.text(MG, p.y, "Negocio:", size=9, rgb=GRS)
    p.text(MG + 70, p.y, negocio, size=9, bold=True)
    p.text(MG + 300, p.y, "Período:", size=9, rgb=GRS)
    p.text(MG + 355, p.y, periodo_txt, size=9, bold=True)
    p.y -= 13
    p.text(MG, p.y, "Generado:", size=9, rgb=GRS)
    p.text(MG + 70, p.y, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), size=9, bold=True)
    p.y -= 10
    p.gap(4)
    p.hline(rgb=AZL, w=1.5)

    p.gap(4)
    sec_h = 14
    p.rect(MG, p.y - sec_h, W, sec_h, fill_rgb=AZL)
    p.text(MG + 6, p.y - 11, "RESUMEN", size=10, bold=True, rgb=BLC)
    p.y -= sec_h + 8
    u_rgb = VRD if utilidad_tot >= 0 else RJO
    # Todos los estados posibles, no solo Cobrado/Anulado (pedido de Danny — antes
    # el cierre no mostraba Pendiente/Perdedor/Reembolso/Suspendida/Vencido/Abierto).
    kv = [("Tickets emitidos", str(emitidos))]
    for _est in ("Abierto", "Pendiente", "Cobrado", "Perdedor", "Reembolso", "Suspendida", "Vencido", "Anulado"):
        if conteo_estado.get(_est):
            kv.append((_est, str(conteo_estado[_est])))
    kv += [("Total apostado", core.formato_monto(apostado_tot)),
           ("Total pagado", core.formato_monto(pagado_tot))]
    for etq, val in kv:
        p.check(14)
        p.text(MG, p.y, f"{etq}:", size=9, rgb=GRS)
        p.text(MG + 140, p.y, val, size=9, bold=True)
        p.y -= 14
    p.text(MG, p.y, "Utilidad del período:", size=9, rgb=GRS)
    p.text(MG + 140, p.y, core.formato_monto(utilidad_tot), size=9, bold=True, rgb=u_rgb)
    p.y -= 14
    p.gap(6)
    p.hline(rgb=AZL, w=1)

    p.gap(2)
    p.rect(MG, p.y - sec_h, W, sec_h, fill_rgb=AZL)
    p.text(MG + 6, p.y - 11, "DETALLE POR CAJA", size=10, bold=True, rgb=BLC)
    p.y -= sec_h + 6
    C = [MG, MG + 220, MG + 330, MG + 420]
    p.rect(MG, p.y - 14, W, 14, fill_rgb=HDR)
    p.cols(list(zip(C, ["CAJA", "TICKETS", "APOSTADO", "UTILIDAD"])), size=8, bold=True, fg_rgb=HDRT)
    p.y -= 2
    for i, f in enumerate(filas_caja):
        p.check(14)
        if i % 2 == 0:
            p.rect(MG, p.y - 12, W, 13, fill_rgb=(245, 247, 252))
        util_f = f["apostado"] - f["pagado"]
        p.cols(list(zip(C, [f["nombre"][:28], str(f["tickets"]), core.formato_monto(f["apostado"]),
                            core.formato_monto(util_f)])), size=8,
               fg_rgb=VRD if util_f >= 0 else RJO)
    if not filas_caja:
        p.text(MG, p.y, "Sin tickets en este período.", size=9, rgb=GRS)
        p.y -= 13

    # ── NOTAS: eventos que no se ven en los números (hoy: tickets eliminados) ──
    if desde or hasta:
        _d0, _h0 = desde or "0000-01-01", (hasta + " 23:59:59") if hasta else "9999-12-31"
    elif dias > 0:
        _d0 = (datetime.now() - timedelta(days=dias - 1)).strftime("%Y-%m-%d"); _h0 = "9999-12-31"
    else:
        _d0, _h0 = "0000-01-01", "9999-12-31"
    notas = []
    for s in core.listar_solicitudes("resuelta"):
        if s.get("cliente_id") != cid or s.get("tipo") != "eliminar_ticket":
            continue
        fecha_s = s.get("resuelto_fecha") or s.get("fecha") or ""
        if _d0 <= fecha_s <= _h0:
            notas.append(f"{fecha_s} — Ticket {s.get('referencia','')} eliminado")
    if notas:
        p.gap(6)
        p.hline(rgb=AZL, w=1)
        p.gap(2)
        p.check(sec_h + 20)
        p.rect(MG, p.y - sec_h, W, sec_h, fill_rgb=AZL)
        p.text(MG + 6, p.y - 11, "NOTAS", size=10, bold=True, rgb=BLC)
        p.y -= sec_h + 6
        for nota in notas:
            p.check(13)
            p.text(MG, p.y, nota[:110], size=8, rgb=(60, 60, 60))
            p.y -= 13

    tmp_path = os.path.join(tempfile.gettempdir(), f"cierre_movil_{cid}_{int(datetime.now().timestamp())}.pdf")
    p.save(tmp_path)
    try:
        with open(tmp_path, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass
    slug_local = re.sub(r"[^\w]+", "_", nombre_local).strip("_") if nombre_local else ""
    fname = "cierre_" + (f"{slug_local}_" if slug_local else "") + datetime.now().strftime("%Y-%m-%d") + ".pdf"
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.get("/api/dueno/cuenta")
def dueno_cuenta(u: dict = Depends(solo_dueno)):
    cli = next((c for c in core.listar_clientes() if c["id"] == u["cliente_id"]), {})
    return {"nombre_negocio": cli.get("nombre_negocio", ""), "usuario": cli.get("usuario", ""),
            "nombre": cli.get("nombre", ""), "apellido": cli.get("apellido", ""),
            "pais": cli.get("pais", ""), "porcentaje": cli.get("porcentaje", 0),
            "dia_cobro": cli.get("dia_cobro", -1),
            "dia_cobro_txt": core.nombre_dia_cobro(cli.get("dia_cobro", -1)),
            "deuda_fmt": _fmt(core.calcular_deuda_cliente(u["cliente_id"]))}


class ClaveIn(BaseModel):
    """Cambio de contraseña. La clave nueva se escribe DOS veces en la pantalla; acá
    llega ya validada, pero se vuelve a comprobar por si alguien llama la API directo."""
    actual: str
    nueva: str


class LocalEditarIn(BaseModel):
    """Datos editables de un local. La usan el Dueño (sus propios locales) y el
    Vendedor (los de sus clientes)."""
    nombre: str = ""
    encargado: str = ""
    direccion: str = ""
    ciudad: str = ""
    pais: str = ""
    telefono: str = ""
    email: str = ""
    limite_cajeros: int = 0


@app.post("/api/dueno/clave")
def dueno_cambiar_clave(datos: ClaveIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    cli = next((c for c in core.listar_clientes() if c["id"] == cid), None)
    if not cli:
        raise HTTPException(404, "No se encontró tu cuenta.")
    if not core._verificar_password(datos.actual, cli.get("password") or ""):
        raise HTTPException(400, "La contraseña actual no es correcta.")
    if len(datos.nueva) < 4:
        raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
    ok, motivo = core.actualizar_cliente(cid, password=datos.nueva)
    if not ok:
        raise HTTPException(400, motivo or "No se pudo cambiar la contraseña.")
    return {"ok": True}


# ── Dueño · locales ───────────────────────────────────────────────────────────
# El dueño NO puede CREAR locales (eso lo define el superadmin al vender el plan),
# pero sí corregir los datos de los que ya tiene.
def _local_del_dueno(cid: int, lid: int):
    l = next((x for x in core.listar_locales(cid) if x["id"] == lid), None)
    if not l:
        raise HTTPException(403, "Ese local no le pertenece.")
    return l


@app.put("/api/dueno/locales/{lid}")
def dueno_editar_local(lid: int, datos: LocalEditarIn, u: dict = Depends(solo_dueno)):
    _local_del_dueno(u["cliente_id"], lid)
    if not datos.nombre.strip():
        raise HTTPException(400, "El nombre del local no puede quedar vacío.")
    campos = datos.model_dump()
    # El límite de cajeros lo fija el superadmin al vender el plan: el dueño no lo
    # toca desde acá, venga lo que venga en el formulario.
    campos.pop("limite_cajeros", None)
    core.actualizar_local(lid, **campos)
    _log_accion_dueno(u["cliente_id"], "EDITAR LOCAL (móvil)", f"local {lid}")
    return {"ok": True}


class ClaveIn(BaseModel):
    password: str


@app.get("/api/dueno/locales/{lid}/codigo")
def dueno_codigo_local(lid: int, u: dict = Depends(solo_dueno)):
    """Código de activación de UN local (DISTINTO por local). Con él se activan los
    dispositivos de cajero de ESE local en particular. Idéntico al escritorio
    (DueñoApp._ver_codigo_local)."""
    cid = u["cliente_id"]
    _local_del_dueno(cid, lid)
    info = core.codigo_de_local(lid)
    if not info:
        # Local viejo sin código (creado antes de la migración): se genera al vuelo.
        core.generar_codigo_local(lid, cliente_id=cid)
        info = core.codigo_de_local(lid)
    return {"codigo": (info or {}).get("codigo"),
            "num_cajeros": (info or {}).get("num_cajeros", 3) or 3}


@app.post("/api/dueno/locales/{lid}/codigo/regenerar")
def dueno_regenerar_codigo_local(lid: int, datos: ClaveIn,
                                 u: dict = Depends(solo_dueno)):
    """Genera un código NUEVO para el local (el anterior deja de servir). Pide la
    clave del dueño, como toda acción sensible."""
    cid = u["cliente_id"]
    _local_del_dueno(cid, lid)
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    codigo = core.generar_codigo_local(lid, cliente_id=cid)
    _log_accion_dueno(cid, "REGENERAR CÓDIGO LOCAL (móvil)", f"local {lid}")
    return {"ok": True, "codigo": codigo}


# ── Dueño · cajeros ───────────────────────────────────────────────────────────
class CajeroCrearIn(BaseModel):
    nombre: str
    password: str
    local_id: Optional[int] = None
    usuario_login: str = ""


class CajeroEditarIn(BaseModel):
    nombre: str = ""
    usuario_login: str = ""
    activo: Optional[bool] = None


@app.post("/api/dueno/cajeros")
def dueno_crear_cajero(datos: CajeroCrearIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not datos.nombre.strip():
        raise HTTPException(400, "El cajero necesita un nombre.")
    if len(datos.password) < 4:
        raise HTTPException(400, "La contraseña debe tener al menos 4 caracteres.")
    # Mismo tope que en escritorio: no se pueden crear más cajas de las contratadas.
    locales = core.listar_locales(cid)
    lid = datos.local_id if datos.local_id else (locales[0]["id"] if locales else None)
    limite = next((l.get("limite_cajeros", 3) for l in locales if l["id"] == lid), 3) or 3
    ya = sum(1 for _lg, d in core.listar_cajeros(cid).items()
             if isinstance(d, dict) and d.get("local_id") == lid)
    if ya >= limite:
        raise HTTPException(400, f"Ese local ya tiene sus {limite} cajeros. "
                                 "Pida más al superadmin o desactive uno.")
    login = core.crear_cajero(cid, datos.nombre.strip(), datos.password,
                              local_id=lid, usuario_login=datos.usuario_login.strip() or None)
    if not login:
        raise HTTPException(400, "Ese usuario de acceso ya está tomado. Pruebe con otro.")
    _log_accion_dueno(cid, "CREAR CAJERO (móvil)", f"[{login}] {datos.nombre}")
    return {"ok": True, "login": login}


@app.put("/api/dueno/cajeros/{login}")
def dueno_editar_cajero(login: str, datos: CajeroEditarIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if login not in core.listar_cajeros(cid):
        raise HTTPException(404, "Ese cajero no existe.")
    core.editar_cajero(cid, login,
                       nombre=(datos.nombre.strip() or None),
                       usuario_login=(datos.usuario_login.strip() or None),
                       activo=datos.activo)
    _log_accion_dueno(cid, "EDITAR CAJERO (móvil)", f"[{login}]")
    return {"ok": True}


@app.post("/api/dueno/cajeros/{login}/clave")
def dueno_clave_cajero(login: str, datos: ClaveIn, u: dict = Depends(solo_dueno)):
    """Cambia la clave de un cajero. `actual` es la clave DEL DUEÑO: él es la
    autoridad sobre sus cajeros (igual que el «olvidó su clave» del escritorio)."""
    cid = u["cliente_id"]
    if login not in core.listar_cajeros(cid):
        raise HTTPException(404, "Ese cajero no existe.")
    if not _verificar_clave_dueno(cid, datos.actual):
        raise HTTPException(400, "Tu contraseña de dueño no es correcta.")
    if len(datos.nueva) < 4:
        raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
    core.editar_cajero(cid, login, password=datos.nueva)
    _log_accion_dueno(cid, "CAMBIO CLAVE CAJERO (móvil)", f"[{login}]")
    return {"ok": True}


class ClaveDuenoIn(BaseModel):
    clave: str


@app.post("/api/dueno/cajeros/{login}/eliminar")
def dueno_eliminar_cajero(login: str, datos: ClaveDuenoIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.clave):
        raise HTTPException(400, "Tu contraseña de dueño no es correcta.")
    if not core.eliminar_cajero_db(cid, login):
        raise HTTPException(400, "No se pudo eliminar ese cajero.")
    _log_accion_dueno(cid, "ELIMINAR CAJERO (móvil)", f"[{login}]")
    return {"ok": True}


# ── Dueño · hipódromos permitidos ─────────────────────────────────────────────
@app.get("/api/dueno/hipodromos")
def dueno_hipodromos(u: dict = Depends(solo_dueno)):
    """Todas las pistas de la tabla local + si están permitidas. permitidos=None en
    la config significa SIN restricción (todas activas)."""
    import sqlite3
    permitidos = core._cargar_config().get("hipodromos_permitidos")
    sin_restriccion = not permitidos
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        rows = conn.execute("SELECT codigo, nombre, pais FROM hipodromos ORDER BY pais, nombre").fetchall()
        conn.close()
    except Exception:
        rows = []
    return {"sin_restriccion": sin_restriccion,
            "hipodromos": [{"codigo": r[0], "nombre": r[1], "pais": r[2] or "—",
                            "activo": sin_restriccion or r[0] in set(permitidos)} for r in rows]}


class HipodromosIn(BaseModel):
    codigos: list[str]


@app.post("/api/dueno/hipodromos")
def dueno_guardar_hipodromos(datos: HipodromosIn, u: dict = Depends(solo_dueno)):
    """Mismo criterio que el escritorio: si están TODOS (o ninguno) marcados se guarda
    None = sin restricción, para que también entren pistas del feed en vivo que no
    estén en la tabla local. Solo se guarda una lista cuando es un subconjunto real."""
    import sqlite3
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        total = conn.execute("SELECT COUNT(*) FROM hipodromos").fetchone()[0]
        conn.close()
    except Exception:
        total = 0
    elegidos = [c for c in datos.codigos if c]
    cfg = core._cargar_config()
    cfg["hipodromos_permitidos"] = elegidos if (elegidos and len(elegidos) < total) else None
    core._guardar_config(cfg)
    _log_accion_dueno(u["cliente_id"], "HIPODROMOS PERMITIDOS (móvil)",
                      "sin restricción" if cfg["hipodromos_permitidos"] is None
                      else f"{len(elegidos)} pistas")
    return {"ok": True}


# ── Dueño · configuración del negocio ─────────────────────────────────────────
@app.get("/api/dueno/config")
def dueno_config(u: dict = Depends(solo_dueno)):
    """Todo lo de la pantalla «Configuración» del escritorio MENOS el nombre de la
    impresora: eso depende de la PC donde está la caja, no tiene sentido tocarlo
    desde el teléfono."""
    cid = u["cliente_id"]
    cfg = core._cargar_config()
    lim = core.neg_get(cid, "limite_apuesta", {}) or {}
    alertas = core.alertas_config(cid)
    return {
        "incentivo": cfg.get("incentivo", 0) or 0,
        "incentivo_tipo": cfg.get("incentivo_tipo", "fijo"),
        "horas_cobro": cfg.get("horas_cobro", 24),
        "offline_cierre_minutos": cfg.get("offline_cierre_minutos", 5),
        "limite_min": lim.get("min", 0) or 0,
        "limite_max": lim.get("default", 0) or 0,
        "min_caballos_suspender": core.neg_get(cid, "min_caballos_suspender", 0) or 0,
        # Los topes de pool NO se editan desde el teléfono (ver más abajo), pero se
        # informan para que el dueño sepa que están puestos y no crea que se perdieron.
        "topes_puestos": len(core.neg_get(cid, "pool_limite", {}) or {})
                         + len(core.neg_get(cid, "pool_limite_carrera", {}) or {}),
        "alertas": [{"tipo": t, "etiqueta": etq, "umbral_label": ul,
                     "on": alertas[t]["on"], "umbral": alertas[t]["umbral"]}
                    for t, etq, _tu, ul, _ud in core.ALERTAS_CATALOGO],
    }


class ConfigIn(BaseModel):
    incentivo: float = 0
    incentivo_tipo: str = "fijo"
    horas_cobro: int = 24
    offline_cierre_minutos: int = 5
    limite_min: float = 0
    limite_max: float = 0
    min_caballos_suspender: int = 0
    alertas: list[dict] = []


@app.post("/api/dueno/config")
def dueno_guardar_config(datos: ConfigIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if datos.limite_min and datos.limite_max and datos.limite_min > datos.limite_max:
        raise HTTPException(400, "El mínimo por ticket no puede ser mayor que el máximo.")
    if datos.min_caballos_suspender < 0:
        raise HTTPException(400, "La suspensión automática no puede ser un número negativo.")
    # Config global de la app (misma que lee el escritorio: son el MISMO programa).
    cfg = core._cargar_config()
    cfg["incentivo"] = datos.incentivo
    cfg["incentivo_tipo"] = datos.incentivo_tipo if datos.incentivo_tipo in ("fijo", "pct") else "fijo"
    cfg["horas_cobro"] = max(1, int(datos.horas_cobro or 24))
    cfg["offline_cierre_minutos"] = max(1, min(30, int(datos.offline_cierre_minutos or 5)))
    # El nombre de la impresora NO se toca acá a propósito (ver dueno_config).
    core._guardar_config(cfg)
    # Config por cliente (en la DB).
    core.neg_set(cid, "limite_apuesta", {"min": datos.limite_min, "default": datos.limite_max})
    core.neg_set(cid, "min_caballos_suspender", int(datos.min_caballos_suspender))
    if datos.alertas:
        core.neg_set(cid, "alertas_config",
                     {a["tipo"]: {"on": bool(a.get("on")), "umbral": float(a.get("umbral") or 0)}
                      for a in datos.alertas if a.get("tipo")})
    _log_accion_dueno(cid, "CONFIGURACION (móvil)", "guardada desde el teléfono")
    return {"ok": True}


# Los TOPES DE POOL se manejan solo desde la computadora: son por hipódromo y por
# carrera, y en una pantalla de teléfono resultaban demasiado enredados de usar.
# Los que ya estén puestos siguen aplicándose igual; simplemente no se editan acá.


# ── Soporte (chat con el equipo) ──────────────────────────────────────────────
class MensajeIn(BaseModel):
    texto: str


@app.get("/api/dueno/soporte")
def dueno_soporte(u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    return {"escalado": core.soporte_escalado(cid),
            "mensajes": [{"de": m.get("de", ""), "texto": m.get("texto", ""),
                          "fecha": m.get("fecha", "")}
                         for m in core.listar_mensajes_soporte(cid)]}


@app.post("/api/dueno/soporte")
def dueno_enviar_soporte(datos: MensajeIn, u: dict = Depends(solo_dueno)):
    """Mismo flujo que el escritorio: si la charla NO está escalada responde Marce
    (el asistente); si ya está con una persona, se confirma y se avisa por Telegram."""
    cid = u["cliente_id"]
    texto = datos.texto.strip()
    if not texto:
        raise HTTPException(400, "Escriba un mensaje.")
    escalado = core.soporte_escalado(cid)
    core.crear_mensaje_soporte(cid, "dueno", texto)
    if escalado:
        core.crear_mensaje_soporte(cid, "soporte",
            "Su mensaje ya está con nuestro equipo. En breve le responden aquí mismo, "
            "gracias por su paciencia.")
        core.notificar_evento_async("soporte_escalado", "💬 Mensaje de soporte (desde el teléfono)",
                                    cid, texto)
    else:
        resp = core._marce_responder(texto, core._marce_tema(texto) or "")
        core.crear_mensaje_soporte(cid, "marce", resp or
            "No tengo una respuesta para eso. Toque «Hablar con una persona» para que el "
            "equipo te ayude directamente.")
    return {"ok": True}


@app.post("/api/dueno/soporte/escalar")
def dueno_escalar_soporte(u: dict = Depends(solo_dueno)):
    """El dueño pide hablar con una persona: la conversación pasa al superadmin."""
    cid = u["cliente_id"]
    if core.soporte_escalado(cid):
        return {"ok": True, "ya_estaba": True}
    core.escalar_soporte(cid)
    core.crear_mensaje_soporte(cid, "marce",
        "¡Listo! Te conecté con el equipo 👤. Escríbanos su consulta por aquí y le responden "
        "lo antes posible.")
    core.notificar_evento_async("soporte_escalado",
                                "🙋 El cliente pidió hablar con una PERSONA",
                                cid, "Revise el chat de soporte.")
    return {"ok": True}


@app.get("/api/superadmin/soporte")
def sa_soporte_conversaciones(u: dict = Depends(solo_superadmin)):
    """Lista de dueños con mensajes (los mismos que ve el escritorio)."""
    try:
        convs = core.soporte_conversaciones()
    except Exception:
        convs = []
    return [{"cliente_id": c[0], "nombre": c[1], "total": c[2],
             "no_leidos": c[3], "ultimo": c[4]} for c in convs]


@app.get("/api/superadmin/soporte/{cid}")
def sa_soporte_chat(cid: int, u: dict = Depends(solo_superadmin)):
    return [{"de": m.get("de", ""), "texto": m.get("texto", ""), "fecha": m.get("fecha", "")}
            for m in core.listar_mensajes_soporte(cid)]


@app.post("/api/superadmin/soporte/{cid}")
def sa_soporte_responder(cid: int, datos: MensajeIn, u: dict = Depends(solo_superadmin)):
    texto = datos.texto.strip()
    if not texto:
        raise HTTPException(400, "Escriba un mensaje.")
    core.crear_mensaje_soporte(cid, "soporte", texto)
    return {"ok": True}


@app.post("/api/superadmin/soporte/{cid}/cerrar")
def sa_soporte_cerrar(cid: int, u: dict = Depends(solo_superadmin)):
    """Da por resuelta la conversación: vuelve a modo automático (Marce) y limpia
    el hilo.

    Sin esto, un cliente que alguna vez pidió hablar con una persona quedaba
    escalado PARA SIEMPRE: Marce no volvía a contestarle nunca y cada mensaje suyo
    caía directo en el chat del equipo, aunque fuera una pregunta de las que el
    asistente resuelve solo.
    """
    core.desescalar_soporte(cid)
    core.borrar_mensajes_soporte(cid)
    core.crear_mensaje_soporte(cid, "marce",
        "Damos por resuelta la consulta anterior. Si necesita algo más, escribime "
        "por aquí y te ayudo.")
    return {"ok": True}


# ── SUPERADMIN ────────────────────────────────────────────────────────────────
@app.get("/api/superadmin/resumen")
def sa_resumen(periodo: str = "total", u: dict = Depends(solo_superadmin)):
    """Mismos KPIs que el panel principal de escritorio (n° de clientes, tickets,
    apostado, tu comisión, deuda total que te deben, y lo que le debemos a los
    vendedores) — antes el móvil no tenía ningún resumen general, iba directo a
    la lista de clientes."""
    clientes = core.listar_clientes()
    n_cli = len(clientes)
    n_act = sum(1 for c in clientes if c.get("habilitado", 1))
    total_tk = total_ap = total_com = 0.0
    for c in clientes:
        # Recortado por período, igual que el panel de la computadora: sin esto el
        # teléfono siempre mostraba el acumulado total y no se podía comparar.
        tickets = core.tickets_en_periodo(c["id"], periodo)
        apostado = sum(t.get("monto", 0) for t in tickets)
        total_tk += len(tickets)
        total_ap += apostado
        # La comisión de StableTrack es su porcentaje fijo, no el total que el
        # vendedor le cobra al cliente (eso incluye el margen del vendedor).
        total_com += apostado * core.pct_stabletrack() / 100.0
    deuda_total = sum(core.calcular_deuda_cliente(c["id"]) for c in clientes)
    # Lo que falta que los vendedores liquiden (modelo nuevo: ellos cobran y liquidan).
    deuda_vendedores = sum(core.cuenta_vendedor(v["id"])["debe_entregar"]
                           for v in core.listar_vendedores())
    n_pend = len(core.listar_solicitudes("pendiente"))
    return {
        "clientes": n_cli, "clientes_activos": n_act, "tickets": int(total_tk),
        "apostado_fmt": _fmt(total_ap), "comision_fmt": _fmt(total_com),
        "deuda_total": deuda_total, "deuda_total_fmt": _fmt(deuda_total),
        "deuda_vendedores": deuda_vendedores, "deuda_vendedores_fmt": _fmt(deuda_vendedores),
        "notificaciones_pendientes": n_pend,
    }


@app.get("/api/superadmin/pagos")
def sa_historial_pagos(cliente_id: Optional[int] = None, limite: int = 200,
                       desde: str = "", hasta: str = "", buscar: str = "",
                       u: dict = Depends(solo_superadmin)):
    """Historial de pagos, con búsqueda por FECHA y por QUIÉN pagó.

    Un historial sin filtros es una lista larga en la que no se encuentra nada:
    para cuadrar con alguien hay que poder aislar sus pagos de un período.
    `buscar` mira el cliente, su vendedor y su admin, para poder escribir el
    nombre de cualquiera de los tres.
    """
    por_id = {c["id"]: c for c in core.listar_clientes()}

    def quienes(cid):
        """Todos los nombres bajo los que se puede buscar ese pago."""
        c = por_id.get(cid, {})
        nom = c.get("nombre_negocio") or c.get("usuario") or "—"
        vend = core._nombre_vendedor(c["vendedor_id"]) if c.get("vendedor_id") else ""
        adm = core._nombre_vendedor(c["admin_id"]) if c.get("admin_id") else ""
        return nom, vend, adm

    q = (buscar or "").strip().lower()
    salida = []
    for p in core.listar_pagos(cliente_id):
        fecha = str(p.get("fecha_pago", ""))[:10]
        if desde and fecha < desde:
            continue
        if hasta and fecha > hasta:
            continue
        nom, vend, adm = quienes(p.get("cliente_id"))
        if q and q not in " ".join((nom, vend, adm, p.get("medio_pago", "") or "")).lower():
            continue
        salida.append({
            "fecha": p.get("fecha_pago", ""), "cliente": nom,
            "cliente_id": p.get("cliente_id"), "monto_fmt": _fmt(p.get("monto", 0)),
            "medio_pago": p.get("medio_pago", "") or "—", "nota": p.get("nota", ""),
            "vendedor": vend or "—", "admin": adm or "—",
        })
        if len(salida) >= limite:
            break
    return salida


@app.get("/api/superadmin/clientes")
def sa_clientes(u: dict = Depends(solo_superadmin)):
    """Los clientes CON su cadena de mando, no una lista de nombres suelta.

    Cada uno dice de qué Admin y de qué Vendedor es, para poder agruparlos en
    pantalla. Antes salían todos mezclados y no había forma de saber quién era
    quién ni de quién dependía.
    """
    out = []
    for c in core.listar_clientes():
        tipo, _eid, quien = core.encargado_de_cliente(c["id"], c)
        aid = c.get("admin_id")
        out.append({
            "id": c["id"], "usuario": c["usuario"],
            "nombre_negocio": c.get("nombre_negocio", ""),
            "habilitado": bool(c.get("habilitado", 1)),
            "porcentaje": c.get("porcentaje", 0),
            "dia_cobro": c.get("dia_cobro", -1),
            "dia_cobro_txt": core.nombre_dia_cobro(c.get("dia_cobro", -1)),
            "deuda_fmt": _fmt(core.calcular_deuda_cliente(c["id"])),
            # La cadena: de quién es y bajo qué Admin cuenta.
            "encargado": quien,
            "encargado_tipo": tipo,
            "admin_id": aid,
            "admin": core._nombre_vendedor(aid) if aid else "",
            "vendedor_id": c.get("vendedor_id") or None,
            "vendedor": core._nombre_vendedor(c["vendedor_id"]) if c.get("vendedor_id") else "",
        })
    return out


@app.get("/api/superadmin/deuda_vendedores")
def sa_deuda_vendedores(u: dict = Depends(solo_superadmin)):
    """Cuánto le tiene que entregar cada vendedor. Solo interesa la comisión fija:
    lo que el vendedor cargue por encima es asunto suyo."""
    out = []
    for v in core.listar_vendedores():
        c = core.cuenta_vendedor(v["id"])
        out.append({
            "vendedor_id": v["id"], "nombre": c["nombre"], "clientes": c["clientes"],
            "para_stabletrack_fmt": _fmt(c["para_stabletrack"]),
            "entregado_confirmado_fmt": _fmt(c["entregado_confirmado"]),
            "entregado_pendiente": c["entregado_pendiente"],
            "entregado_pendiente_fmt": _fmt(c["entregado_pendiente"]),
            "debe_entregar": c["debe_entregar"], "debe_entregar_fmt": _fmt(c["debe_entregar"]),
        })
    return sorted(out, key=lambda x: x["debe_entregar"], reverse=True)


@app.get("/api/superadmin/cobranza")
def sa_cobranza(u: dict = Depends(solo_superadmin)):
    """Lo que deben los clientes de TODOS los vendedores, en vivo. Por cada cliente:
    su deuda total, cuánto de eso es la comisión fija de StableTrack y de quién es cliente."""
    por_id = {c["id"]: c for c in core.listar_clientes()}
    vend = {v["id"]: core._nombre_vendedor(v["id"])
            for v in core.listar_vendedores()}
    filas = []
    for d in core.desglose_clientes():
        cli = por_id.get(d["cliente_id"], {})
        f = _fila_desglose(d, cli)
        f["vendedor"] = vend.get(d["vendedor_id"], "Sin vendedor")
        f["vendedor_id"] = d["vendedor_id"]
        filas.append(f)
    filas.sort(key=lambda x: x["debe"], reverse=True)
    ds = core.desglose_clientes()
    return {
        "pct_stabletrack": core.pct_stabletrack(),
        "total_deuda_fmt": _fmt(sum(d["debe"] for d in ds)),
        "total_para_stabletrack_fmt": _fmt(sum(d["generado_stabletrack"] for d in ds)),
        "total_cobrado_fmt": _fmt(sum(d["cobrado"] for d in ds)),
        "clientes": filas,
    }


@app.get("/api/superadmin/entregas")
def sa_entregas(u: dict = Depends(solo_superadmin)):
    """Entregas declaradas por los vendedores. Las 'declaradas' son las que esperan
    tu confirmación."""
    nombres = {v["id"]: core._nombre_vendedor(v["id"])
               for v in core.listar_vendedores()}
    return [{"id": e["id"], "vendedor": nombres.get(e["vendedor_id"], "—"),
             "vendedor_id": e["vendedor_id"], "monto_fmt": _fmt(e["monto"]),
             "estado": e["estado"], "fecha": e.get("fecha_declarada", ""),
             "confirmada": e.get("fecha_confirmada", ""),
             "medio_pago": e.get("medio_pago", ""), "nota": e.get("nota", "")}
            for e in core.listar_entregas()]


class ConfirmarEntregaIn(BaseModel):
    confirmada: bool = True


@app.post("/api/superadmin/entregas/{eid}/confirmar")
def sa_confirmar_entrega(eid: int, datos: ConfirmarEntregaIn,
                         u: dict = Depends(solo_superadmin)):
    if not core.confirmar_entrega(eid, datos.confirmada):
        raise HTTPException(400, "No se pudo actualizar la entrega.")
    return {"ok": True}


# No hay endpoint para cambiar el porcentaje de StableTrack: es FIJO en 0,45% y no se
# cobra ni más ni menos a nadie. Tampoco existe una función para cambiarlo: la que
# había (set_pct_stabletrack) se quitó porque nadie la llamaba y su sola presencia
# hacía creer que el porcentaje se podía mover. Si algún día cambia la política, se
# cambia PCT_STABLETRACK_DEFAULT y se recalcula todo el programa desde ahí.


def _salud_sistema():
    """Estado de las fuentes. Es del SISTEMA, no de un rol: lo consultan tanto el
    superadmin como el admin, así que vive acá y no dentro de una ruta."""
    ahora = __import__("time").time()
    try:
        tvg_ok = not core._tvg_esta_caido()
    except Exception:
        tvg_ok = False
    try:
        ts_edad = ahora - os.path.getmtime(core.TS_OFF_PATH)
        ts_ok = ts_edad < 90
    except Exception:
        ts_ok = False; ts_edad = None
    try:
        res_edad = ahora - os.path.getmtime(core.RESULTADOS_HB_PATH)
        res_ok = res_edad < 180
    except Exception:
        res_ok = False; res_edad = None
    receptor_ok = core._stake_receptor_vivo()
    latido = core._stake_ultimo_latido_hace()
    stake_ok = latido is not None and latido < 60
    return {
        "tvg": {"ok": tvg_ok},
        "twinspires": {"ok": ts_ok, "hace_seg": ts_edad},
        "resultados": {"ok": res_ok, "hace_seg": res_edad},
        "stake": {"receptor_vivo": receptor_ok, "latido_hace_seg": latido, "ok": stake_ok},
    }


@app.get("/api/superadmin/salud")
def sa_salud(u: dict = Depends(solo_superadmin)):
    return _salud_sistema()


# ── SUPERADMIN — gestión de clientes ───────────────────────────────────────────
@app.get("/api/superadmin/clientes/{cid}")
def sa_cliente_detalle(cid: int, u: dict = Depends(solo_superadmin)):
    cli = next((c for c in core.listar_clientes() if c["id"] == cid), None)
    if not cli:
        raise HTTPException(404, "Cliente no encontrado.")
    campos = ("id", "usuario", "nombre_negocio", "nombre", "apellido", "pais", "porcentaje",
              "habilitado", "email", "contacto", "medios_pago", "notas", "referido_por",
              "num_locales", "num_cajas", "dia_cobro")
    out = {k: cli.get(k) for k in campos}
    out["deuda_fmt"] = _fmt(core.calcular_deuda_cliente(cid))
    # Se CUENTA, no se lee de la columna: el dato guardado se escribía a mano y se
    # quedaba viejo en cuanto se agregaba o quitaba un local.
    out["num_locales"] = len(core.listar_locales(cid))
    return out


class LocalCrearIn(BaseModel):
    nombre: str
    limite_cajeros: int = 3


@app.post("/api/superadmin/clientes/{cid}/local")
def sa_crear_local(cid: int, datos: LocalCrearIn, u: dict = Depends(solo_superadmin)):
    """Agrega un local a cualquier cliente. Los cajeros se definen POR LOCAL."""
    if not datos.nombre.strip():
        raise HTTPException(400, "El local necesita un nombre.")
    lid = core.crear_local(cid, datos.nombre.strip(), datos.limite_cajeros or 3)
    if not lid:
        raise HTTPException(400, "No se pudo crear el local.")
    return {"ok": True, "id": lid}


@app.get("/api/superadmin/clientes/{cid}/locales")
def sa_cliente_locales(cid: int, u: dict = Depends(solo_superadmin)):
    return core.listar_locales(cid)


class ClienteCrearIn(BaseModel):
    usuario: str
    password: str
    nombre_negocio: str = ""
    nombre: str = ""
    apellido: str = ""
    pais: str = ""
    # El porcentaje NO se pide: es el fijo de StableTrack. Un cliente que crea el
    # superadmin es directo suyo y paga el fijo; si después se le asigna un vendedor,
    # ese vendedor le suma su margen desde su propia pantalla.
    num_locales: int = 1
    num_cajas: int = 1
    dia_cobro: int = -1          # 0=lunes … 6=domingo, -1 = sin día fijo
    email: str = ""
    contacto: str = ""
    medios_pago: str = ""
    notas: str = ""
    referido_por: str = ""


@app.post("/api/superadmin/clientes")
def sa_crear_cliente(datos: ClienteCrearIn, u: dict = Depends(solo_superadmin)):
    usr = datos.usuario.strip()
    if not usr or not datos.password:
        raise HTTPException(400, "Usuario y contraseña son obligatorios.")
    if usr.upper() in (core.SUPER_ADMIN["usuario"], "DUEÑO"):
        raise HTTPException(400, "Ese usuario está reservado.")
    cid = core.crear_cliente(usr, datos.password, datos.nombre_negocio.strip(),
                             core.pct_stabletrack(),
                             nombre=datos.nombre.strip(), apellido=datos.apellido.strip(),
                             pais=datos.pais.strip(), num_locales=datos.num_locales,
                             num_cajas=datos.num_cajas, contacto=datos.contacto.strip(),
                             referido_por=datos.referido_por.strip(),
                             dia_cobro=datos.dia_cobro)
    if cid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    core.actualizar_cliente(cid, email=datos.email.strip(), medios_pago=datos.medios_pago.strip(),
                            notas=datos.notas.strip())
    # Ya NO hay código por-cliente: el cliente nace con su Local Principal, y ESE local
    # trae su código de activación (por local). El dueño activa su cuenta con el código
    # del PRIMER local; después cada local que se agregue aparece con el suyo.
    lid = core.crear_local(cid, "Local Principal", datos.num_cajas)
    info = core.codigo_de_local(lid) if lid else None
    return {"ok": True, "id": cid, "codigo": (info or {}).get("codigo")}


class ClienteEditarIn(BaseModel):
    nombre_negocio: Optional[str] = None
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    pais: Optional[str] = None
    dia_cobro: Optional[int] = None
    # Sin `porcentaje`: el fijo de StableTrack no se edita desde ninguna pantalla, y
    # el margen es cosa del vendedor (va por /api/vendedor/clientes/{cid}).
    email: Optional[str] = None
    contacto: Optional[str] = None
    password: Optional[str] = None


@app.put("/api/superadmin/clientes/{cid}")
def sa_editar_cliente(cid: int, datos: ClienteEditarIn, u: dict = Depends(solo_superadmin)):
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    ok, mot = core.actualizar_cliente(cid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


class HabilitadoIn(BaseModel):
    habilitado: bool


@app.post("/api/superadmin/clientes/{cid}/habilitado")
def sa_cliente_habilitado(cid: int, datos: HabilitadoIn, u: dict = Depends(solo_superadmin)):
    core.set_cliente_habilitado(cid, datos.habilitado)
    return {"ok": True}


class ClaveIn(BaseModel):
    password: str


@app.post("/api/superadmin/clientes/{cid}/eliminar")
def sa_eliminar_cliente(cid: int, datos: ClaveIn, u: dict = Depends(solo_superadmin)):
    if not core._verificar_password_superadmin(datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    if not core.eliminar_cliente_db(cid):
        raise HTTPException(400, "No se pudo eliminar.")
    return {"ok": True}


class PagoIn(BaseModel):
    monto: float
    nota: str = ""
    periodo: str = ""     # se mantiene por compatibilidad; ya no se usa en la UI
    fecha: str = ""        # fecha REAL del pago (YYYY-MM-DD), del calendario o a mano
    medio_pago: str = ""   # efectivo, transferencia, etc.


@app.post("/api/superadmin/clientes/{cid}/pago")
def sa_pago_cliente(cid: int, datos: PagoIn, u: dict = Depends(solo_superadmin)):
    if datos.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor a 0.")
    core.registrar_pago(cid, datos.monto, periodo=datos.periodo, nota=datos.nota, fecha=datos.fecha or None, medio_pago=datos.medio_pago, registrado_por="superadmin_movil")
    return {"ok": True, "deuda_fmt": _fmt(core.calcular_deuda_cliente(cid))}


@app.post("/api/superadmin/clientes/{cid}/codigo")
def sa_generar_codigo(cid: int, u: dict = Depends(solo_superadmin)):
    """El código es SIEMPRE el mismo para un cliente que ya tiene uno — lo único
    que cambia con el tiempo es la cantidad de dispositivos permitidos (eso se
    ajusta aparte). Solo se genera uno nuevo si el cliente todavía no tiene
    ninguno (igual que en escritorio, ver SuperAdminApp._generar_codigo)."""
    cli = next((c for c in core.listar_clientes() if c["id"] == cid), None)
    if not cli:
        raise HTTPException(404, "Cliente no encontrado.")
    info = core.codigo_de_cliente(cid)
    if info and info.get("codigo"):
        return {"ok": True, "codigo": info["codigo"], "num_cajeros": info.get("num_cajeros", 1)}
    codigo = core.generar_codigo_cliente(cid, num_cajeros=cli.get("num_cajas", 1),
                                         porcentaje=cli.get("porcentaje", core.PCT_STABLETRACK_DEFAULT),
                                         num_locales=cli.get("num_locales", 1))
    return {"ok": True, "codigo": codigo, "num_cajeros": cli.get("num_cajas", 1)}


@app.get("/api/superadmin/clientes/{cid}/codigos_local")
def sa_codigos_local(cid: int, u: dict = Depends(solo_superadmin)):
    """Códigos de activación POR LOCAL del cliente (uno por local, DISTINTO entre
    locales). El superior se los entrega al cliente; el vendedor NO los ve."""
    if not any(c["id"] == cid for c in core.listar_clientes()):
        raise HTTPException(404, "Cliente no encontrado.")
    out = []
    for l in core.listar_locales(cid):
        info = core.codigo_de_local(l["id"])
        if not info:
            core.generar_codigo_local(l["id"], cliente_id=cid)
            info = core.codigo_de_local(l["id"])
        out.append({"local_id": l["id"], "local": l.get("nombre", ""),
                    "codigo": (info or {}).get("codigo"),
                    "num_cajeros": (info or {}).get("num_cajeros", 3) or 3})
    return out


@app.post("/api/superadmin/locales/{lid}/codigo/regenerar")
def sa_regenerar_codigo_local(lid: int, u: dict = Depends(solo_superadmin)):
    """Genera un código NUEVO para ese local (el anterior deja de servir)."""
    codigo = core.generar_codigo_local(lid)
    return {"ok": True, "codigo": codigo}


@app.get("/api/superadmin/clientes/{cid}/tickets")
def sa_cliente_tickets(cid: int, local_id: Optional[int] = None, estado: Optional[str] = None,
                       buscar: Optional[str] = None, limite: int = 100,
                       u: dict = Depends(solo_superadmin)):
    tickets = core.load_tickets(cid)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if buscar:
        q = buscar.strip().lower()
        tickets = [t for t in tickets if q in str(t.get("codigo", "")).lower()
                  or q in str(t.get("hipodromo", "")).lower()]
    if estado and estado != "Todos":
        tickets = [t for t in tickets if _estado_ticket(t) == estado]
    tickets = sorted(tickets, key=lambda x: x.get("fecha", ""), reverse=True)[:limite]
    return [{
        "codigo": t.get("codigo", ""), "fecha": t.get("fecha", ""),
        "hipodromo": t.get("hipodromo", ""), "tipo": t.get("tipo", ""),
        "carrera_num": core._num_carrera_ticket(t),
        "monto_fmt": _fmt(t.get("monto", 0)), "estado": _estado_ticket(t),
    } for t in tickets]


# ── SUPERADMIN — gestión de vendedores/beacons ─────────────────────────────────
@app.get("/api/superadmin/vendedores/lista")
def sa_vendedores_lista(u: dict = Depends(solo_superadmin)):
    out = []
    for v in core.listar_vendedores():
        out.append({"id": v["id"], "usuario": v.get("usuario", ""), "nombre": v.get("nombre", ""),
                    "apellido": v.get("apellido", ""), "pais": v.get("pais", ""),
                    "email": v.get("email", ""), "telefono": v.get("telefono", ""),
                    "tipo": v.get("tipo", "beacon"), "habilitado": bool(v.get("habilitado", 1)),
                    "clientes": len(core.clientes_de_vendedor(v["id"]))})
    return sorted(out, key=lambda x: x["nombre"].lower() or x["usuario"].lower())


class VendedorCrearIn(BaseModel):
    tipo: str = "beacon"   # "beacon" | "vendedor"
    usuario: str
    nombre: str = ""
    apellido: str = ""
    pais: str = ""
    email: str = ""
    telefono: str = ""
    porcentaje: float = 0.45
    password: str = ""


@app.post("/api/superadmin/vendedores")
def sa_crear_vendedor(datos: VendedorCrearIn, u: dict = Depends(solo_superadmin)):
    # SOLO el Superadmin puede crear Admin (el Admin nunca crea otros Admin).
    if datos.tipo not in ("beacon", "vendedor", "admin"):
        raise HTTPException(400, "Tipo inválido.")
    if datos.tipo in ("vendedor", "admin") and not datos.password:
        raise HTTPException(400, "Un vendedor/admin con acceso necesita una contraseña.")
    vid = core.crear_vendedor(datos.usuario.strip(), datos.password, nombre=datos.nombre.strip(),
                              apellido=datos.apellido.strip(), email=datos.email.strip(),
                              telefono=datos.telefono.strip(), pais=datos.pais.strip(),
                              porcentaje=datos.porcentaje, tipo=datos.tipo)
    if vid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    return {"ok": True, "id": vid}


@app.get("/api/superadmin/equipo")
def sa_equipo(u: dict = Depends(solo_superadmin)):
    """Equipo JERÁRQUICO: cada Admin con sus vendedores (y cuántos clientes directos
    tiene), más los vendedores DIRECTOS del superadmin (sin admin). Igual que el árbol
    del escritorio (SuperAdminApp._gestionar_vendedores)."""
    admins_out = []
    for a in core.listar_admins():
        vends = [{"id": v["id"], "nombre": v.get("nombre") or v["usuario"], "usuario": v["usuario"],
                  "habilitado": bool(v.get("habilitado", 1)), "tipo": v.get("tipo", "vendedor"),
                  "clientes": len(core.clientes_de_vendedor(v["id"]))}
                 for v in core.vendedores_de_admin(a["id"])]
        directos = [c for c in core.clientes_visibles("admin", a["id"]) if not c.get("vendedor_id")]
        admins_out.append({"id": a["id"], "nombre": a.get("nombre") or a["usuario"],
                           "usuario": a["usuario"], "habilitado": bool(a.get("habilitado", 1)),
                           "n_directos": len(directos), "vendedores": vends})
    directos_super = [{"id": v["id"], "nombre": v.get("nombre") or v["usuario"], "usuario": v["usuario"],
                       "habilitado": bool(v.get("habilitado", 1)), "tipo": v.get("tipo", "vendedor"),
                       "clientes": len(core.clientes_de_vendedor(v["id"]))}
                      for v in core.listar_vendedores()
                      if (v.get("tipo") or "") != "admin" and not v.get("admin_id")]
    return {"admins": admins_out, "vendedores_directos": directos_super}


class TransferirIn(BaseModel):
    admin_id: Optional[int] = None   # None = directo del superadmin


@app.post("/api/superadmin/vendedores/{vid}/convertir_admin")
def sa_convertir_admin(vid: int, u: dict = Depends(solo_superadmin)):
    """Asciende un VENDEDOR a ADMIN (se lleva su cartera). Solo el superadmin."""
    ok, mot = core.convertir_a_admin(vid, rol="superadmin")
    if not ok:
        raise HTTPException(400, mot or "No se pudo convertir.")
    return {"ok": True}


@app.post("/api/superadmin/vendedores/{vid}/admin")
def sa_reasignar_admin(vid: int, datos: TransferirIn, u: dict = Depends(solo_superadmin)):
    """Mueve un vendedor a otro Admin, o lo deja DIRECTO del superadmin (admin_id=None).
    Se lleva a todos sus clientes. Solo el superadmin."""
    ok, mot = core.transferir_vendedor(vid, datos.admin_id, rol="superadmin")
    if not ok:
        raise HTTPException(400, mot or "No se pudo reasignar.")
    return {"ok": True}


def _ficha_vendedor(vid):
    """Todo lo de UN vendedor en una sola llamada: sus datos, su cuenta y sus
    clientes con lo que debe cada uno. Antes al tocar un vendedor solo salía un
    cuadro con "Inhabilitar" — no había forma de ver su cartera desde el teléfono."""
    v = next((x for x in core.listar_vendedores() if x["id"] == vid), None)
    if not v:
        raise HTTPException(404, "Vendedor no encontrado.")
    cta = core.cuenta_vendedor(vid)
    por_id = {c["id"]: c for c in core.clientes_de_vendedor(vid)}
    clientes = [_fila_desglose(d, por_id.get(d["cliente_id"], {}))
                for d in core.desglose_clientes(vid)]
    clientes.sort(key=lambda x: x["debe"], reverse=True)
    return {
        "id": v["id"], "usuario": v["usuario"],
        "nombre": core._nombre_vendedor(vid),
        "apellido": v.get("apellido", ""), "pais": v.get("pais", ""),
        "email": v.get("email", ""), "telefono": v.get("telefono", ""),
        "habilitado": bool(v.get("habilitado", 1)),
        "tipo": v.get("tipo", "vendedor"),
        "n_clientes": len(clientes),
        "apostado_fmt": _fmt(cta["apostado"]),
        "gana_fmt": _fmt(cta["mi_margen"]),
        "por_cobrar_fmt": _fmt(sum(c["debe"] for c in clientes)),
        "debe_entregar_fmt": _fmt(cta["debe_entregar"]),
        "entregado_fmt": _fmt(cta["entregado_confirmado"]),
        "pendiente_fmt": _fmt(cta["entregado_pendiente"]),
        "clientes": clientes,
    }


@app.get("/api/superadmin/vendedores/{vid}")
def sa_ficha_vendedor(vid: int, u: dict = Depends(solo_superadmin)):
    return _ficha_vendedor(vid)


class VendedorEditarIn(BaseModel):
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    pais: Optional[str] = None
    email: Optional[str] = None
    telefono: Optional[str] = None
    password: Optional[str] = None


@app.put("/api/superadmin/vendedores/{vid}")
def sa_editar_vendedor(vid: int, datos: VendedorEditarIn, u: dict = Depends(solo_superadmin)):
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    ok, mot = core.actualizar_vendedor(vid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


@app.post("/api/superadmin/vendedores/{vid}/habilitado")
def sa_vendedor_habilitado(vid: int, datos: HabilitadoIn, u: dict = Depends(solo_superadmin)):
    core.set_vendedor_habilitado(vid, datos.habilitado)
    return {"ok": True}


@app.post("/api/superadmin/vendedores/{vid}/eliminar")
def sa_eliminar_vendedor(vid: int, datos: ClaveIn, u: dict = Depends(solo_superadmin)):
    if not core._verificar_password_superadmin(datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    if not core.eliminar_vendedor(vid):
        raise HTTPException(400, "No se pudo eliminar.")
    return {"ok": True}


# El endpoint de "pagarle al vendedor" se eliminó junto con el modelo viejo: hoy
# la plata va al revés — el vendedor cobra y liquida la comisión de StableTrack,
# que se confirma en /api/superadmin/entregas/{eid}/confirmar.


# ── SUPERADMIN — notificaciones (bandeja) ──────────────────────────────────────
@app.get("/api/superadmin/notificaciones")
def sa_notificaciones(u: dict = Depends(solo_superadmin)):
    out = []
    for s in core.listar_solicitudes("pendiente"):
        cli = next((c for c in core.listar_clientes() if c["id"] == s.get("cliente_id")), {})
        out.append({
            "id": s["id"], "tipo": s.get("tipo", ""), "referencia": s.get("referencia", ""),
            "detalle": s.get("detalle", ""), "fecha": s.get("fecha", ""),
            "cliente_id": s.get("cliente_id"),
            "cliente_nombre": cli.get("nombre_negocio") or cli.get("usuario") or "—",
        })
    return sorted(out, key=lambda x: x["fecha"], reverse=True)


class NotifResolverIn(BaseModel):
    password: str
    nueva_clave: str = ""   # solo para tipo "reset_clave"


@app.post("/api/superadmin/notificaciones/{sid}/aprobar")
def sa_aprobar_notificacion(sid: int, datos: NotifResolverIn, u: dict = Depends(solo_superadmin)):
    if not core._verificar_password_superadmin(datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    s = next((x for x in core.listar_solicitudes("pendiente") if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Esa solicitud ya no está pendiente.")
    if s["tipo"] == "eliminar_ticket":
        core.eliminar_ticket_db(s.get("referencia", ""), s.get("cliente_id"))
        core.resolver_solicitud(sid, "resuelta")
        return {"ok": True, "mensaje": f"Ticket {s.get('referencia','')} eliminado."}
    if s["tipo"] == "reset_clave":
        if not datos.nueva_clave or len(datos.nueva_clave) < 4:
            raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
        ok, mot = core.actualizar_cliente(s.get("cliente_id"), password=datos.nueva_clave)
        if not ok:
            raise HTTPException(400, mot or "No se pudo restablecer.")
        core.resolver_solicitud(sid, "resuelta")
        return {"ok": True, "mensaje": f"Nueva contraseña de {s.get('referencia','')}: {datos.nueva_clave}"}
    core.resolver_solicitud(sid, "resuelta")
    return {"ok": True, "mensaje": "Resuelta."}


@app.post("/api/superadmin/notificaciones/{sid}/rechazar")
def sa_rechazar_notificacion(sid: int, u: dict = Depends(solo_superadmin)):
    core.resolver_solicitud(sid, "rechazada")
    return {"ok": True}


class CambiarClaveIn(BaseModel):
    actual: str
    nueva: str


@app.post("/api/superadmin/clave")
def sa_cambiar_clave(datos: CambiarClaveIn, u: dict = Depends(solo_superadmin)):
    if not core._verificar_password_superadmin(datos.actual):
        raise HTTPException(400, "Contraseña actual incorrecta.")
    if len(datos.nueva) < 4:
        raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
    core._set_superadmin_password(datos.nueva)
    return {"ok": True}


# ── VENDEDOR ──────────────────────────────────────────────────────────────────
def _fila_desglose(d, cli):
    """Un cliente con toda su plata repartida, listo para pintar."""
    return {
        "id": d["cliente_id"], "usuario": cli.get("usuario", ""),
        "nombre_negocio": cli.get("nombre_negocio", ""),
        "habilitado": bool(cli.get("habilitado", 1)),
        "porcentaje": d["pct_total"],
        "pct_stabletrack": d["pct_stabletrack"], "pct_vendedor": d["pct_vendedor"],
        "apostado_fmt": _fmt(d["apostado"]),
        "generado": d["generado"], "generado_fmt": _fmt(d["generado"]),
        "para_stabletrack_fmt": _fmt(d["generado_stabletrack"]),
        "para_vendedor_fmt": _fmt(d["generado_vendedor"]),
        "cobrado_fmt": _fmt(d["cobrado"]),
        "debe": d["debe"], "debe_fmt": _fmt(d["debe"]),
        "dia_cobro": cli.get("dia_cobro", -1),
        "dia_cobro_txt": core.nombre_dia_cobro(cli.get("dia_cobro", -1)),
    }


@app.get("/api/vendedor/clientes")
def vend_clientes(u: dict = Depends(solo_vendedor)):
    vid = u["vendedor_id"]
    por_id = {c["id"]: c for c in core.clientes_de_vendedor(vid)}
    return [_fila_desglose(d, por_id.get(d["cliente_id"], {}))
            for d in core.desglose_clientes(vid)]


@app.get("/api/vendedor/resumen")
def vend_resumen(periodo: str = "total", u: dict = Depends(solo_vendedor)):
    """Estado de cuenta del vendedor: qué le deben sus clientes, cuánto le queda a
    él y cuánto tiene que entregarle a StableTrack.

    `apostado` y `n_tickets` se recortan por período (como el panel del
    escritorio). Las deudas y lo que hay que entregar NO se recortan: son saldos
    acumulados, no movimiento del día — mostrarlos por período haría creer que se
    debe menos de lo que se debe.
    """
    c = core.cuenta_vendedor(u["vendedor_id"])
    tk = [t for cl in core.clientes_de_vendedor(u["vendedor_id"])
          for t in core.tickets_en_periodo(cl["id"], periodo)]
    ap_periodo = sum(t.get("monto", 0) for t in tk)
    return {
        "clientes": c["clientes"],
        "periodo": periodo,
        "n_tickets": len(tk),
        "apostado_periodo_fmt": _fmt(ap_periodo),
        "pct_stabletrack": core.pct_stabletrack(),
        "apostado_fmt": _fmt(c["apostado"]),
        "generado_total_fmt": _fmt(c["generado_total"]),
        "mi_margen_fmt": _fmt(c["mi_margen"]),
        "cobrado_a_clientes_fmt": _fmt(c["cobrado_a_clientes"]),
        "deuda_clientes": c["deuda_clientes"], "deuda_clientes_fmt": _fmt(c["deuda_clientes"]),
        "para_stabletrack_fmt": _fmt(c["para_stabletrack"]),
        "entregado_confirmado_fmt": _fmt(c["entregado_confirmado"]),
        "entregado_pendiente": c["entregado_pendiente"],
        "entregado_pendiente_fmt": _fmt(c["entregado_pendiente"]),
        "debe_entregar": c["debe_entregar"], "debe_entregar_fmt": _fmt(c["debe_entregar"]),
    }


class EntregaIn(BaseModel):
    monto: float
    medio_pago: str = ""
    nota: str = ""


@app.post("/api/vendedor/entregas")
def vend_declarar_entrega(datos: EntregaIn, u: dict = Depends(solo_vendedor)):
    """El vendedor avisa que ya le entregó su parte a StableTrack. Queda pendiente
    hasta que el superadmin lo confirme."""
    if datos.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor que cero.")
    eid = core.declarar_entrega(u["vendedor_id"], datos.monto,
                                datos.medio_pago.strip(), datos.nota.strip())
    if not eid:
        raise HTTPException(400, "No se pudo registrar la entrega.")
    return {"ok": True, "id": eid}


@app.get("/api/vendedor/entregas")
def vend_listar_entregas(u: dict = Depends(solo_vendedor)):
    return [{"id": e["id"], "monto_fmt": _fmt(e["monto"]), "estado": e["estado"],
             "fecha": e.get("fecha_declarada", ""), "confirmada": e.get("fecha_confirmada", ""),
             "medio_pago": e.get("medio_pago", ""), "nota": e.get("nota", "")}
            for e in core.listar_entregas(u["vendedor_id"])]


@app.get("/api/vendedor/cuenta")
def vend_cuenta(u: dict = Depends(solo_vendedor)):
    import sqlite3
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM vendedores WHERE id=?", (u["vendedor_id"],)).fetchone()
        conn.close()
    except Exception:
        r = None
    if not r:
        raise HTTPException(404, "No se encontró tu cuenta.")
    d = dict(r)
    return {k: (d.get(k) or "") for k in ("usuario", "nombre", "apellido", "email", "telefono", "pais")}


class VendCuentaIn(BaseModel):
    usuario: str = ""
    nombre: str = ""
    apellido: str = ""
    email: str = ""
    telefono: str = ""
    pais: str = ""


@app.put("/api/vendedor/cuenta")
def vend_editar_cuenta(datos: VendCuentaIn, u: dict = Depends(solo_vendedor)):
    """El vendedor corrige su usuario de acceso y sus datos de contacto. La clave NO
    se toca acá: tiene su propia sección con el formato de siempre."""
    campos = datos.model_dump()
    usuario = (campos.get("usuario") or "").strip()
    if not usuario:
        raise HTTPException(400, "El usuario no puede quedar vacío.")
    if usuario.upper() in (core.SUPER_ADMIN["usuario"], "DUEÑO"):
        raise HTTPException(400, "Ese usuario está reservado. Elija otro.")
    ok, motivo = core.actualizar_vendedor(u["vendedor_id"], **campos)
    if not ok:
        raise HTTPException(400, motivo or "No se pudo guardar.")
    return {"ok": True}


def _cliente_es_del_vendedor(vid: int, cid: int) -> bool:
    return any(c["id"] == cid for c in core.clientes_de_vendedor(vid))


@app.get("/api/vendedor/pagos")
def vend_historial_pagos(cliente_id: Optional[int] = None, limite: int = 200,
                         u: dict = Depends(solo_vendedor)):
    """Historial de pagos, pero SOLO de los clientes de este vendedor."""
    vid = u["vendedor_id"]
    mis_clientes = {c["id"]: (c.get("nombre_negocio") or c.get("usuario") or "—")
                    for c in core.clientes_de_vendedor(vid)}
    if cliente_id and cliente_id not in mis_clientes:
        raise HTTPException(403, "Ese cliente no le pertenece.")
    out = []
    ids = [cliente_id] if cliente_id else list(mis_clientes.keys())
    for cid in ids:
        for p in core.listar_pagos(cid):
            out.append({
                "fecha": p.get("fecha_pago", ""), "cliente": mis_clientes.get(cid, "—"),
                "cliente_id": cid, "monto_fmt": _fmt(p.get("monto", 0)),
                "medio_pago": p.get("medio_pago", "") or "—", "nota": p.get("nota", ""),
            })
    out.sort(key=lambda x: x["fecha"], reverse=True)
    return out[:limite]


class VendClienteCrearIn(BaseModel):
    usuario: str
    password: str
    nombre_negocio: str = ""
    nombre: str = ""
    apellido: str = ""
    pais: str = ""
    num_locales: int = 1
    num_cajas: int = 3
    dia_cobro: int = -1          # 0=lunes … 6=domingo, -1 = sin día fijo
    # El vendedor SOLO decide su margen. El total que paga el cliente es la comisión
    # fija de StableTrack MÁS ese margen. Antes acá llegaba el total y se guardaba tal
    # cual: si el vendedor escribía 0,15 pensando "cobro 0,15 por encima", el cliente
    # quedaba pagando 0,15% en total y la comisión fija de StableTrack desaparecía.
    margen: float = 0.0


@app.post("/api/vendedor/clientes")
def vend_crear_cliente(datos: VendClienteCrearIn, u: dict = Depends(solo_vendedor)):
    usr = datos.usuario.strip()
    if not usr or not datos.password:
        raise HTTPException(400, "Usuario y contraseña son obligatorios.")
    if usr.upper() in (core.SUPER_ADMIN["usuario"], "DUEÑO"):
        raise HTTPException(400, "Ese usuario está reservado.")
    cid = core.crear_cliente(usr, datos.password, datos.nombre_negocio.strip(),
                             core.pct_total_desde_margen(datos.margen),
                             nombre=datos.nombre.strip(), apellido=datos.apellido.strip(),
                             pais=datos.pais.strip(), num_locales=datos.num_locales,
                             num_cajas=datos.num_cajas, limite_locales=datos.num_locales,
                             limite_cajeros_local=datos.num_cajas, vendedor_id=u["vendedor_id"],
                             dia_cobro=datos.dia_cobro)
    if cid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    core.crear_local(cid, "Local Principal", datos.num_cajas)
    return {"ok": True, "id": cid}


@app.post("/api/vendedor/clientes/{cid}/local")
def vend_crear_local(cid: int, datos: LocalCrearIn, u: dict = Depends(solo_vendedor)):
    """Agrega un local a un cliente del vendedor. Los cajeros se definen POR LOCAL aquí."""
    if not _cliente_es_del_vendedor(u["vendedor_id"], cid):
        raise HTTPException(403, "Ese cliente no le pertenece.")
    if not datos.nombre.strip():
        raise HTTPException(400, "El local necesita un nombre.")
    lid = core.crear_local(cid, datos.nombre.strip(), datos.limite_cajeros or 3)
    if not lid:
        raise HTTPException(400, "No se pudo crear el local.")
    return {"ok": True, "id": lid}


@app.get("/api/vendedor/clientes/{cid}/locales")
def vend_cliente_locales(cid: int, u: dict = Depends(solo_vendedor)):
    """Locales del cliente CON sus propios números (apostado, tickets, comisión),
    igual que el desplegable del escritorio — así el vendedor ve el negocio local
    por local y no solo el total del cliente."""
    if not _cliente_es_del_vendedor(u["vendedor_id"], cid):
        raise HTTPException(403, "Ese cliente no le pertenece.")
    cli = next((c for c in core.clientes_de_vendedor(u["vendedor_id"]) if c["id"] == cid), None)
    pct = float((cli or {}).get("porcentaje", 0) or 0)
    import sqlite3
    salida = []
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        for l in core.listar_locales(cid):
            r = conn.execute(
                "SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
                "WHERE cliente_id=? AND local_id=? AND anulado=0", (cid, l["id"])).fetchone()
            apostado, ntk = (r[0] or 0), (r[1] or 0)
            comision = apostado * pct / 100.0
            salida.append({**l, "apostado": apostado, "apostado_fmt": _fmt(apostado),
                           "tickets": ntk, "comision": comision,
                           "comision_fmt": _fmt(comision), "porcentaje": pct})
        conn.close()
    except Exception:
        salida = [dict(l) for l in core.listar_locales(cid)]
    return salida


def _local_del_vendedor(vid: int, lid: int):
    """Devuelve (cliente_id, local) si ese local pertenece a un cliente de este
    vendedor. Si no, corta con 403 — un vendedor no toca locales ajenos."""
    for c in core.clientes_de_vendedor(vid):
        for l in core.listar_locales(c["id"]):
            if l["id"] == lid:
                return c["id"], l
    raise HTTPException(403, "Ese local no pertenece a un cliente suyo.")


@app.put("/api/vendedor/locales/{lid}")
def vend_editar_local(lid: int, datos: LocalEditarIn, u: dict = Depends(solo_vendedor)):
    _local_del_vendedor(u["vendedor_id"], lid)
    if not datos.nombre.strip():
        raise HTTPException(400, "El nombre del local no puede quedar vacío.")
    campos = datos.model_dump()
    if not campos.get("limite_cajeros"):
        campos.pop("limite_cajeros", None)
    core.actualizar_local(lid, **campos)
    return {"ok": True}


class ActivoIn(BaseModel):
    activo: bool


@app.post("/api/vendedor/locales/{lid}/activo")
def vend_local_activo(lid: int, datos: ActivoIn, u: dict = Depends(solo_vendedor)):
    _local_del_vendedor(u["vendedor_id"], lid)
    core.set_local_activo(lid, datos.activo)
    return {"ok": True}


@app.post("/api/vendedor/clientes/{cid}/codigo")
def vend_generar_codigo(cid: int, u: dict = Depends(solo_vendedor)):
    """DESHABILITADO: el Vendedor ya NO genera códigos de activación (regla de Danny).
    Los códigos los emite el Superadmin (o el Admin). Se deja la ruta para devolver un
    mensaje claro en vez de un 404 si alguna versión vieja de la app lo llama."""
    raise HTTPException(403, "El vendedor no genera códigos de activación.")


@app.post("/api/vendedor/clientes/{cid}/pago")
def vend_pago_cliente(cid: int, datos: PagoIn, u: dict = Depends(solo_vendedor)):
    if not _cliente_es_del_vendedor(u["vendedor_id"], cid):
        raise HTTPException(403, "Ese cliente no le pertenece.")
    if datos.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor a 0.")
    core.registrar_pago(cid, datos.monto, periodo=datos.periodo, nota=datos.nota, fecha=datos.fecha or None, medio_pago=datos.medio_pago, registrado_por="vendedor_movil")
    return {"ok": True}


@app.get("/api/vendedor/clientes/{cid}/comisiones")
def vend_comisiones(cid: int, u: dict = Depends(solo_vendedor)):
    if not _cliente_es_del_vendedor(u["vendedor_id"], cid):
        raise HTTPException(403, "Ese cliente no le pertenece.")
    cli = next(c for c in core.clientes_de_vendedor(u["vendedor_id"]) if c["id"] == cid)
    tickets = [t for t in core.load_tickets(cid) if not t.get("anulado")]
    apostado = sum(t.get("monto", 0) for t in tickets)
    pct = cli.get("porcentaje", 0) or 0
    generado = apostado * pct / 100.0
    pagos = core.listar_pagos(cid)
    return {
        "apostado_fmt": _fmt(apostado), "porcentaje": pct, "generado_fmt": _fmt(generado),
        "pagos": [{"fecha": p.get("fecha_pago", "")[:10], "medio_pago": p.get("medio_pago", "") or "—",
                   "monto_fmt": _fmt(p.get("monto", 0)), "nota": p.get("nota", "")} for p in pagos],
    }


class VendClienteEditarIn(BaseModel):
    nombre_negocio: Optional[str] = None
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    pais: Optional[str] = None
    dia_cobro: Optional[int] = None
    margen: Optional[float] = None      # su parte POR ENCIMA del fijo, no el total
    contacto: Optional[str] = None
    limite_locales: Optional[int] = None
    limite_cajeros_local: Optional[int] = None


@app.put("/api/vendedor/clientes/{cid}")
def vend_editar_cliente(cid: int, datos: VendClienteEditarIn, u: dict = Depends(solo_vendedor)):
    if not _cliente_es_del_vendedor(u["vendedor_id"], cid):
        raise HTTPException(403, "Ese cliente no le pertenece.")
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    # El margen se traduce al total ANTES de guardar: en la base vive el porcentaje
    # que paga el cliente, nunca el margen suelto.
    if "margen" in campos:
        campos["porcentaje"] = core.pct_total_desde_margen(campos.pop("margen"))
    ok, mot = core.actualizar_cliente(cid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


# A PROPÓSITO no existe un endpoint para que el vendedor (ni el superadmin) le
# cambie la clave a un cliente ya entregado — es un riesgo de seguridad (pedido
# explícito de Danny). Para eso está el flujo de "olvidé mi clave" → solicitud →
# el cliente la recibe.


@app.post("/api/vendedor/clientes/{cid}/habilitado")
def vend_cliente_habilitado(cid: int, datos: HabilitadoIn, u: dict = Depends(solo_vendedor)):
    if not _cliente_es_del_vendedor(u["vendedor_id"], cid):
        raise HTTPException(403, "Ese cliente no le pertenece.")
    core.set_cliente_habilitado(cid, datos.habilitado)
    return {"ok": True}


@app.post("/api/vendedor/clave")
def vend_cambiar_clave(datos: CambiarClaveIn, u: dict = Depends(solo_vendedor)):
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    row = conn.execute("SELECT password FROM vendedores WHERE id=?", (u["vendedor_id"],)).fetchone()
    conn.close()
    if not row or not core._verificar_password(datos.actual, row[0]):
        raise HTTPException(400, "Contraseña actual incorrecta.")
    if len(datos.nueva) < 4:
        raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
    core.actualizar_vendedor(u["vendedor_id"], password=datos.nueva)
    return {"ok": True}


# ── ADMIN (jerarquía: ve su cartera = sus clientes + los de sus vendedores) ────
@app.get("/api/admin/resumen")
def admin_resumen(periodo: str = "total", u: dict = Depends(solo_admin)):
    aid = u["admin_id"]
    vends = core.vendedores_de_admin(aid)
    clientes = core.clientes_visibles("admin", aid)
    deuda = apostado = comision = 0.0
    n_tk = 0
    for c in clientes:
        try:
            deuda += core.calcular_deuda_cliente(c["id"])
        except Exception:
            pass
        tk = core.tickets_en_periodo(c["id"], periodo)
        n_tk += len(tk)
        ap_c = sum(t.get("monto", 0) for t in tk)
        apostado += ap_c
        # La comisión también sigue al período: se calcula sobre lo apostado EN ESE
        # tramo, con el reparto que le toca a este cliente. Antes salía siempre el
        # acumulado total y no cambiaba al tocar "Hoy" o "Semana".
        rep = core.reparto_cliente(c)
        base = ap_c * core.pct_stabletrack() / 100.0
        pct_sa = rep.get("pct_superadmin", 100.0)
        comision += base * (100.0 - pct_sa) / 100.0
    cta = core.cuenta_de("admin", aid)
    return {
        "periodo": periodo,
        "n_vendedores": len(vends),
        "n_clientes": len(clientes),
        "n_tickets": n_tk,
        "apostado": apostado, "apostado_fmt": _fmt(apostado),
        "mi_comision_fmt": _fmt(comision),
        "deuda_cartera": deuda,
        "deuda_cartera_fmt": _fmt(deuda),
        "debo_superadmin_fmt": _fmt(cta["debo"]),
    }


@app.get("/api/admin/cartera")
def admin_cartera(u: dict = Depends(solo_admin)):
    """Lo mismo que ve el Admin en la computadora: sus vendedores (con cuántos
    clientes tiene cada uno) y todos los clientes de su cartera con su deuda en vivo."""
    aid = u["admin_id"]
    vends = core.vendedores_de_admin(aid)
    clientes = core.clientes_visibles("admin", aid)
    vend_out = []
    for v in vends:
        nc = len([c for c in clientes if c.get("vendedor_id") == v["id"]])
        vend_out.append({"id": v["id"], "nombre": v.get("nombre") or v["usuario"],
                         "usuario": v["usuario"], "n_clientes": nc})
    cli_out = []
    for c in sorted(clientes, key=lambda x: (x.get("nombre_negocio") or x.get("usuario") or "").lower()):
        try: deuda = core.calcular_deuda_cliente(c["id"])
        except Exception: deuda = 0
        cli_out.append({
            "id": c["id"],
            "nombre": c.get("nombre_negocio") or c.get("usuario") or "—",
            "deuda": deuda, "deuda_fmt": _fmt(deuda),
            "vendedor_id": c.get("vendedor_id"),
            "directo": not c.get("vendedor_id"),   # cliente directo del admin (sin vendedor)
        })
    return {"vendedores": vend_out, "clientes": cli_out}


@app.post("/api/admin/clave")
def admin_cambiar_clave(datos: CambiarClaveIn, u: dict = Depends(solo_admin)):
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    row = conn.execute("SELECT password FROM vendedores WHERE id=?", (u["admin_id"],)).fetchone()
    conn.close()
    if not row or not core._verificar_password(datos.actual, row[0]):
        raise HTTPException(400, "Contraseña actual incorrecta.")
    if len(datos.nueva) < 4:
        raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
    core.actualizar_vendedor(u["admin_id"], password=datos.nueva)
    return {"ok": True}


# ── DINERO del Admin (mismo flujo que en la computadora) ──────────────────────
# El Admin confirma los pagos que le reportan SUS vendedores y le declara su propio
# pago al Superadmin. La regla del reparto (66,66% de los 10 primeros directos, 15% del
# resto, 50% del 0,45% por vendedor) vive en core (cuenta_de) — acá solo se expone.

@app.get("/api/admin/cuenta")
def admin_cuenta(u: dict = Depends(solo_admin)):
    aid = u["admin_id"]
    ca = core.cuenta_de("admin", aid)
    me_deben = sum(core.cuenta_vendedor(v["id"])["debe_entregar"]
                   for v in core.vendedores_de_admin(aid))
    return {
        "gano_fmt": _fmt(ca["gano"]),
        "debo_superadmin": ca["debo"],
        "debo_superadmin_fmt": _fmt(ca["debo"]),
        "debo_total_fmt": _fmt(ca["debo_total"]),
        "entregado_fmt": _fmt(ca["entregado"]),
        "pendiente_confirmar_fmt": _fmt(ca["pendiente_confirmar"]),
        "por_cobrar_fmt": _fmt(ca["por_cobrar"]),
        "me_deben_vendedores_fmt": _fmt(me_deben),
    }


@app.get("/api/admin/entregas")
def admin_entregas(u: dict = Depends(solo_admin)):
    """Entregas de MIS vendedores (las 'declaradas' esperan mi confirmación) y MIS
    propios pagos al Superadmin, con su estado."""
    aid = u["admin_id"]
    mis_vends = {v["id"] for v in core.vendedores_de_admin(aid)}
    nombres = {v["id"]: core._nombre_vendedor(v["id"]) for v in core.listar_vendedores()}
    por_confirmar, historial_vendedores, mis_pagos = [], [], []
    for e in core.listar_entregas():
        vid = e["vendedor_id"]
        base = {"id": e["id"], "monto_fmt": _fmt(e["monto"]), "estado": e["estado"],
                "fecha": e.get("fecha_declarada", ""), "medio_pago": e.get("medio_pago", ""),
                "nota": e.get("nota", "")}
        if vid in mis_vends:
            base["vendedor"] = nombres.get(vid, "—")
            (por_confirmar if e["estado"] == "declarada" else historial_vendedores).append(base)
        elif vid == aid:
            mis_pagos.append(base)
    return {"por_confirmar": por_confirmar, "historial_vendedores": historial_vendedores,
            "mis_pagos": mis_pagos}


@app.post("/api/admin/entregas/{eid}/confirmar")
def admin_confirmar_entrega(eid: int, datos: ConfirmarEntregaIn, u: dict = Depends(solo_admin)):
    """El Admin confirma (o rechaza) el pago que le reportó UNO DE SUS vendedores."""
    aid = u["admin_id"]
    mis_vends = {v["id"] for v in core.vendedores_de_admin(aid)}
    e = next((x for x in core.listar_entregas() if x["id"] == eid), None)
    if not e or e["vendedor_id"] not in mis_vends:
        raise HTTPException(403, "Esa entrega no es de tu equipo.")
    if not core.confirmar_entrega(eid, datos.confirmada):
        raise HTTPException(400, "No se pudo actualizar la entrega.")
    return {"ok": True}


@app.post("/api/admin/entregas_declarar")
def admin_declarar_entrega(datos: EntregaIn, u: dict = Depends(solo_admin)):
    """El Admin declara que ya le pagó su parte al Superadmin. Queda pendiente hasta
    que el Superadmin la confirme."""
    if datos.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor que cero.")
    eid = core.declarar_entrega(u["admin_id"], datos.monto,
                                datos.medio_pago.strip(), datos.nota.strip())
    if not eid:
        raise HTTPException(400, "No se pudo registrar el pago.")
    return {"ok": True, "id": eid}


# ── ADMIN · gestión de su cartera (clientes + vendedores) ─────────────────────
# Mismos poderes que el Superadmin pero SOLO sobre su cartera. BLOQUEADO (igual que
# el escritorio con es_admin): eliminar cliente permanente y crear otros Admin.

def _cliente_en_cartera_admin(aid: int, cid: int) -> dict:
    cli = next((c for c in core.clientes_visibles("admin", aid) if c["id"] == cid), None)
    if not cli:
        raise HTTPException(403, "Ese cliente no está en tu cartera.")
    return cli


def _local_en_cartera_admin(aid: int, lid: int) -> int:
    for c in core.clientes_visibles("admin", aid):
        if any(l["id"] == lid for l in core.listar_locales(c["id"])):
            return c["id"]
    raise HTTPException(403, "Ese local no está en tu cartera.")


@app.post("/api/admin/clientes")
def admin_crear_cliente(datos: ClienteCrearIn, u: dict = Depends(solo_admin)):
    """Crea un cliente DIRECTO del Admin (queda colgado de él y paga el fijo). El
    Local Principal nace con su código por local (que el Admin le entrega)."""
    aid = u["admin_id"]
    usr = datos.usuario.strip()
    if not usr or not datos.password:
        raise HTTPException(400, "Usuario y contraseña son obligatorios.")
    if usr.upper() in (core.SUPER_ADMIN["usuario"], "DUEÑO"):
        raise HTTPException(400, "Ese usuario está reservado.")
    cid = core.crear_cliente(usr, datos.password, datos.nombre_negocio.strip(),
                             core.pct_stabletrack(),
                             nombre=datos.nombre.strip(), apellido=datos.apellido.strip(),
                             pais=datos.pais.strip(), num_locales=datos.num_locales,
                             num_cajas=datos.num_cajas, contacto=datos.contacto.strip(),
                             dia_cobro=datos.dia_cobro)
    if cid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    core.asignar_cliente_a_admin(cid, aid)
    core.actualizar_cliente(cid, email=datos.email.strip(),
                            medios_pago=datos.medios_pago.strip(), notas=datos.notas.strip())
    core.crear_local(cid, "Local Principal", datos.num_cajas)
    return {"ok": True, "id": cid}


@app.get("/api/admin/clientes/{cid}")
def admin_cliente_detalle(cid: int, u: dict = Depends(solo_admin)):
    cli = _cliente_en_cartera_admin(u["admin_id"], cid)
    campos = ("id", "usuario", "nombre_negocio", "nombre", "apellido", "pais", "porcentaje",
              "habilitado", "email", "contacto", "medios_pago", "notas", "num_locales",
              "num_cajas", "dia_cobro")
    out = {k: cli.get(k) for k in campos}
    out["deuda_fmt"] = _fmt(core.calcular_deuda_cliente(cid))
    out["num_locales"] = len(core.listar_locales(cid))   # contado, no escrito a mano
    out["directo"] = not cli.get("vendedor_id")
    return out


@app.put("/api/admin/clientes/{cid}")
def admin_editar_cliente(cid: int, datos: ClienteEditarIn, u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    ok, mot = core.actualizar_cliente(cid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


@app.post("/api/admin/clientes/{cid}/habilitado")
def admin_cliente_habilitado(cid: int, datos: HabilitadoIn, u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    core.set_cliente_habilitado(cid, datos.habilitado)
    return {"ok": True}


@app.post("/api/admin/clientes/{cid}/pago")
def admin_pago_cliente(cid: int, datos: PagoIn, u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    if datos.monto <= 0:
        raise HTTPException(400, "El monto debe ser mayor a 0.")
    core.registrar_pago(cid, datos.monto, periodo=datos.periodo, nota=datos.nota,
                        fecha=datos.fecha or None, medio_pago=datos.medio_pago,
                        registrado_por="admin_movil")
    return {"ok": True, "deuda_fmt": _fmt(core.calcular_deuda_cliente(cid))}


@app.post("/api/admin/clientes/{cid}/eliminar")
def admin_eliminar_cliente(cid: int, datos: ClaveIn, u: dict = Depends(solo_admin)):
    """El Admin elimina PERMANENTE un cliente de SU cartera (con su propia clave).
    Igual que el Superadmin pero acotado a lo que él ve."""
    import sqlite3
    aid = u["admin_id"]
    _cliente_en_cartera_admin(aid, cid)
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    row = conn.execute("SELECT password FROM vendedores WHERE id=?", (aid,)).fetchone()
    conn.close()
    if not row or not core._verificar_password(datos.password, row[0]):
        raise HTTPException(400, "Contraseña incorrecta.")
    if not core.eliminar_cliente_db(cid):
        raise HTTPException(400, "No se pudo eliminar.")
    return {"ok": True}


@app.get("/api/admin/clientes/{cid}/tickets")
def admin_cliente_tickets(cid: int, buscar: Optional[str] = None, estado: Optional[str] = None,
                          limite: int = 100, u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    tickets = core.load_tickets(cid)
    if buscar:
        q = buscar.strip().lower()
        tickets = [t for t in tickets if q in str(t.get("codigo", "")).lower()
                  or q in str(t.get("hipodromo", "")).lower()]
    if estado and estado != "Todos":
        tickets = [t for t in tickets if _estado_ticket(t) == estado]
    tickets = sorted(tickets, key=lambda x: x.get("fecha", ""), reverse=True)[:limite]
    return [{"codigo": t.get("codigo", ""), "fecha": t.get("fecha", ""),
             "hipodromo": t.get("hipodromo", ""), "tipo": t.get("tipo", ""),
             "carrera_num": core._num_carrera_ticket(t),
             "monto_fmt": _fmt(t.get("monto", 0)), "estado": _estado_ticket(t)} for t in tickets]


@app.get("/api/admin/clientes/{cid}/codigos_local")
def admin_codigos_local(cid: int, u: dict = Depends(solo_admin)):
    """Códigos de activación POR LOCAL del cliente. El Admin (superior inmediato) se
    los entrega al cliente; el vendedor NO los ve."""
    _cliente_en_cartera_admin(u["admin_id"], cid)
    out = []
    for l in core.listar_locales(cid):
        info = core.codigo_de_local(l["id"])
        if not info:
            core.generar_codigo_local(l["id"], cliente_id=cid)
            info = core.codigo_de_local(l["id"])
        out.append({"local_id": l["id"], "local": l.get("nombre", ""),
                    "codigo": (info or {}).get("codigo"),
                    "num_cajeros": (info or {}).get("num_cajeros", 3) or 3})
    return out


@app.post("/api/admin/locales/{lid}/codigo/regenerar")
def admin_regenerar_codigo_local(lid: int, u: dict = Depends(solo_admin)):
    _local_en_cartera_admin(u["admin_id"], lid)
    return {"ok": True, "codigo": core.generar_codigo_local(lid)}


@app.post("/api/admin/vendedores")
def admin_crear_vendedor(datos: VendedorCrearIn, u: dict = Depends(solo_admin)):
    """El Admin crea vendedores de SU equipo (nunca otros Admin: se fuerza el tipo)."""
    tipo = datos.tipo if datos.tipo in ("beacon", "vendedor") else "vendedor"
    if tipo == "vendedor" and not datos.password:
        raise HTTPException(400, "Un vendedor con acceso necesita una contraseña.")
    vid = core.crear_vendedor(datos.usuario.strip(), datos.password, nombre=datos.nombre.strip(),
                              apellido=datos.apellido.strip(), email=datos.email.strip(),
                              telefono=datos.telefono.strip(), pais=datos.pais.strip(),
                              porcentaje=datos.porcentaje, tipo=tipo, admin_id=u["admin_id"])
    if vid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    return {"ok": True, "id": vid}


@app.post("/api/admin/vendedores/{vid}/habilitado")
def admin_vendedor_habilitado(vid: int, datos: HabilitadoIn, u: dict = Depends(solo_admin)):
    if not any(v["id"] == vid for v in core.vendedores_de_admin(u["admin_id"])):
        raise HTTPException(403, "Ese vendedor no es de tu equipo.")
    core.set_vendedor_habilitado(vid, datos.habilitado)
    return {"ok": True}


# ── Frontend estático (la app web en sí) ──────────────────────────────────────
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
# ══════════════════════════════════════════════════════════════════════════════
# ADMIN — las MISMAS secciones que el superadmin, acotadas a su cartera
# ══════════════════════════════════════════════════════════════════════════════
# El Admin hace todo lo que hace el superadmin salvo tres cosas: crear Admins,
# eliminar de forma permanente y mover clientes o vendedores de un responsable a
# otro. Lo demás es idéntico, así que estas rutas devuelven exactamente la misma
# forma de datos que sus gemelas de /api/superadmin/ y el teléfono puede pintar
# la MISMA pantalla para los dos roles. Duplicar las pantallas fue justo lo que
# hizo que la versión móvil se quedara atrás.


def _mis_vendedores(admin_id):
    return core.vendedores_de_admin(admin_id)


def _mis_clientes(admin_id):
    return core.clientes_visibles("admin", admin_id)


def _es_mio(admin_id, cliente_id) -> bool:
    return any(c["id"] == cliente_id for c in _mis_clientes(admin_id))


def _vendedor_es_mio(admin_id, vid) -> bool:
    return any(v["id"] == vid for v in _mis_vendedores(admin_id))


@app.get("/api/admin/equipo")
def admin_equipo(u: dict = Depends(solo_admin)):
    """Su equipo. Misma forma que /api/superadmin/equipo para que la pantalla sea
    la misma, pero sin la lista de Admins: un Admin no ve ni gestiona a otros."""
    aid = u["admin_id"]
    vends = [{"id": v["id"], "nombre": v.get("nombre") or v["usuario"], "usuario": v["usuario"],
              "habilitado": bool(v.get("habilitado", 1)), "tipo": v.get("tipo", "vendedor"),
              "clientes": len(core.clientes_de_vendedor(v["id"]))}
             for v in _mis_vendedores(aid)]
    return {"admins": [], "vendedores_directos": vends}


@app.get("/api/admin/cobranza")
def admin_cobranza(u: dict = Depends(solo_admin)):
    """Lo que le deben SUS clientes (los suyos directos y los de sus vendedores)."""
    aid = u["admin_id"]
    mios = {c["id"]: c for c in _mis_clientes(aid)}
    filas = []
    for d in core.desglose_clientes():
        if d["cliente_id"] not in mios:
            continue
        f = _fila_desglose(d, mios[d["cliente_id"]])
        f["vendedor"] = (core._nombre_vendedor(d["vendedor_id"])
                         if d["vendedor_id"] else "Cliente directo tuyo")
        f["vendedor_id"] = d["vendedor_id"]
        filas.append(f)
    filas.sort(key=lambda x: x["debe"], reverse=True)
    ds = [d for d in core.desglose_clientes() if d["cliente_id"] in mios]
    return {
        "pct_stabletrack": core.pct_stabletrack(),
        "total_deuda_fmt": _fmt(sum(d["debe"] for d in ds)),
        "total_para_stabletrack_fmt": _fmt(sum(d["generado_stabletrack"] for d in ds)),
        "total_cobrado_fmt": _fmt(sum(d["cobrado"] for d in ds)),
        "clientes": filas,
    }


@app.get("/api/admin/deuda_vendedores")
def admin_deuda_vendedores(u: dict = Depends(solo_admin)):
    """Cuánto le tiene que entregar cada uno de SUS vendedores."""
    out = []
    for v in _mis_vendedores(u["admin_id"]):
        c = core.cuenta_vendedor(v["id"])
        out.append({
            "vendedor_id": v["id"], "nombre": c["nombre"], "clientes": c["clientes"],
            "para_stabletrack_fmt": _fmt(c["para_stabletrack"]),
            "entregado_confirmado_fmt": _fmt(c["entregado_confirmado"]),
            "entregado_pendiente": c["entregado_pendiente"],
            "entregado_pendiente_fmt": _fmt(c["entregado_pendiente"]),
            "debe_entregar": c["debe_entregar"], "debe_entregar_fmt": _fmt(c["debe_entregar"]),
        })
    return sorted(out, key=lambda x: x["debe_entregar"], reverse=True)


@app.get("/api/admin/soporte")
def admin_soporte(u: dict = Depends(solo_admin)):
    """Los chats de SUS clientes y de nadie más: quien atiende a un cliente es
    quien lo tiene. Misma forma que /api/superadmin/soporte."""
    aid = u["admin_id"]
    ids = {c["id"] for c in _mis_clientes(aid)}
    try:
        convs = core.soporte_conversaciones()
    except Exception:
        convs = []
    return [{"cliente_id": c[0], "nombre": c[1], "total": c[2],
             "no_leidos": c[3], "ultimo": c[4]} for c in convs if c[0] in ids]


@app.get("/api/admin/notificaciones")
def admin_notificaciones(u: dict = Depends(solo_admin)):
    """Avisos de SUS clientes."""
    aid = u["admin_id"]
    ids = {c["id"] for c in _mis_clientes(aid)}
    out = []
    for s in core.listar_solicitudes("pendiente"):
        if s.get("cliente_id") not in ids:
            continue
        cli = next((c for c in core.listar_clientes() if c["id"] == s.get("cliente_id")), {})
        out.append({
            "id": s["id"], "tipo": s.get("tipo", ""), "referencia": s.get("referencia", ""),
            "detalle": s.get("detalle", ""), "fecha": s.get("fecha", ""),
            "cliente_id": s.get("cliente_id"),
            "cliente_nombre": cli.get("nombre_negocio") or cli.get("usuario") or "—",
        })
    return sorted(out, key=lambda x: x["fecha"], reverse=True)


@app.get("/api/admin/pagos")
def admin_historial_pagos(cliente_id: Optional[int] = None, limite: int = 200,
                          u: dict = Depends(solo_admin)):
    """Los pagos que le hicieron SUS clientes: quién pagó, cuándo, cuánto y cómo."""
    mios = {c["id"]: (c.get("nombre_negocio") or c.get("usuario") or "—")
            for c in _mis_clientes(u["admin_id"])}
    if cliente_id is not None and cliente_id not in mios:
        raise HTTPException(403, "Ese cliente no es de su cartera.")
    pagos = [p for p in core.listar_pagos(cliente_id)
             if p.get("cliente_id") in mios][:limite]
    return [{
        "fecha": p.get("fecha_pago", ""), "cliente": mios.get(p.get("cliente_id"), "—"),
        "cliente_id": p.get("cliente_id"), "monto_fmt": _fmt(p.get("monto", 0)),
        "medio_pago": p.get("medio_pago", "") or "—", "nota": p.get("nota", ""),
    } for p in pagos]


@app.get("/api/admin/salud")
def admin_salud(u: dict = Depends(solo_admin)):
    """El estado de las fuentes es del sistema entero, así que es el mismo dato que
    ve el superadmin: si TVG se cae, se le cae a todos por igual."""
    return _salud_sistema()


class AdminVendedorEditarIn(BaseModel):
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    pais: Optional[str] = None
    email: Optional[str] = None
    telefono: Optional[str] = None
    password: Optional[str] = None


@app.get("/api/admin/vendedores/{vid}")
def admin_ficha_vendedor(vid: int, u: dict = Depends(solo_admin)):
    if not _vendedor_es_mio(u["admin_id"], vid):
        raise HTTPException(403, "Ese vendedor no es de su equipo.")
    return _ficha_vendedor(vid)


@app.put("/api/admin/vendedores/{vid}")
def admin_editar_vendedor(vid: int, datos: AdminVendedorEditarIn,
                          u: dict = Depends(solo_admin)):
    if not _vendedor_es_mio(u["admin_id"], vid):
        raise HTTPException(403, "Ese vendedor no es de su equipo.")
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    ok, mot = core.actualizar_vendedor(vid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


# A PROPÓSITO no hay /api/admin/vendedores/{vid}/eliminar ni forma de mover un
# vendedor de un Admin a otro: borrar para siempre y reasignar responsables son
# potestad del superadmin. Inhabilitar sí puede (ya existe más arriba).


@app.post("/api/admin/clientes/{cid}/local")
def admin_crear_local(cid: int, datos: LocalCrearIn, u: dict = Depends(solo_admin)):
    """Agrega un local a un cliente de su cartera (suyo o de sus vendedores)."""
    _cliente_en_cartera_admin(u["admin_id"], cid)
    if not datos.nombre.strip():
        raise HTTPException(400, "El local necesita un nombre.")
    lid = core.crear_local(cid, datos.nombre.strip(), datos.limite_cajeros or 3)
    if not lid:
        raise HTTPException(400, "No se pudo crear el local.")
    return {"ok": True, "id": lid}


@app.get("/api/admin/clientes/{cid}/locales")
def admin_cliente_locales(cid: int, u: dict = Depends(solo_admin)):
    """Los locales de un cliente de su cartera. Lo usa el filtro por local dentro
    de la vista de tickets, que es la misma pantalla para los dos roles."""
    _cliente_en_cartera_admin(u["admin_id"], cid)
    return core.listar_locales(cid)


@app.get("/api/admin/soporte/{cid}")
def admin_soporte_chat(cid: int, u: dict = Depends(solo_admin)):
    if not _es_mio(u["admin_id"], cid):
        raise HTTPException(403, "Ese cliente no es de su cartera.")
    return [{"de": m.get("de", ""), "texto": m.get("texto", ""), "fecha": m.get("fecha", "")}
            for m in core.listar_mensajes_soporte(cid)]


@app.post("/api/admin/soporte/{cid}")
def admin_soporte_responder(cid: int, datos: MensajeIn, u: dict = Depends(solo_admin)):
    if not _es_mio(u["admin_id"], cid):
        raise HTTPException(403, "Ese cliente no es de su cartera.")
    texto = datos.texto.strip()
    if not texto:
        raise HTTPException(400, "Escriba un mensaje.")
    core.crear_mensaje_soporte(cid, "soporte", texto)
    return {"ok": True}


@app.post("/api/admin/soporte/{cid}/cerrar")
def admin_soporte_cerrar(cid: int, u: dict = Depends(solo_admin)):
    if not _es_mio(u["admin_id"], cid):
        raise HTTPException(403, "Ese cliente no es de su cartera.")
    core.desescalar_soporte(cid)
    return {"ok": True}


class AdminNotifResolverIn(BaseModel):
    password: str
    nueva_clave: str = ""


@app.post("/api/admin/notificaciones/{sid}/aprobar")
def admin_aprobar_notificacion(sid: int, datos: AdminNotifResolverIn,
                               u: dict = Depends(solo_admin)):
    """El Admin resuelve las solicitudes de SUS clientes, con una excepción: borrar
    un ticket es permanente y eso queda reservado al superadmin, así que esa
    solicitud se le deja a él en vez de resolverse acá."""
    s = next((x for x in core.listar_solicitudes("pendiente") if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Esa solicitud ya no está pendiente.")
    if not _es_mio(u["admin_id"], s.get("cliente_id")):
        raise HTTPException(403, "Esa solicitud no es de su cartera.")
    if not core._verificar_password_vendedor_id(u["admin_id"], datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    if s["tipo"] == "eliminar_ticket":
        raise HTTPException(
            403, "Borrar un ticket es permanente: solo lo puede aprobar el Superadmin.")
    if s["tipo"] == "reset_clave":
        if not datos.nueva_clave or len(datos.nueva_clave) < 4:
            raise HTTPException(400, "La nueva contraseña debe tener al menos 4 caracteres.")
        ok, mot = core.actualizar_cliente(s.get("cliente_id"), password=datos.nueva_clave)
        if not ok:
            raise HTTPException(400, mot or "No se pudo restablecer.")
        core.resolver_solicitud(sid, "resuelta")
        return {"ok": True,
                "mensaje": f"Nueva contraseña de {s.get('referencia','')}: {datos.nueva_clave}"}
    core.resolver_solicitud(sid, "resuelta")
    return {"ok": True, "mensaje": "Resuelta."}


@app.post("/api/admin/notificaciones/{sid}/rechazar")
def admin_rechazar_notificacion(sid: int, u: dict = Depends(solo_admin)):
    s = next((x for x in core.listar_solicitudes("pendiente") if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Esa solicitud ya no está pendiente.")
    if not _es_mio(u["admin_id"], s.get("cliente_id")):
        raise HTTPException(403, "Esa solicitud no es de su cartera.")
    core.resolver_solicitud(sid, "rechazada")
    return {"ok": True}


# OJO: todo lo que se registre DESPUÉS del app.mount("/") de abajo queda
# inalcanzable — ese mount atrapa cualquier ruta. Las rutas nuevas van ACÁ.
# ── Cierre en PDF ─────────────────────────────────────────────────────────────
# El MISMO documento que saca la computadora (core.generar_pdf_cierre). Lo pueden
# sacar el Dueño, el Admin y el Superadmin. El Vendedor NO: él no opera cajas, su
# relación con el cliente es comercial.


def _pdf_cierre_de_cliente(cliente_id: int, dia: str = "", local_id: Optional[int] = None):
    """Arma el cierre de UN cliente para un día y devuelve la respuesta descargable."""
    dia = (dia or datetime.now().strftime("%Y-%m-%d")).strip()
    tickets = [t for t in core.load_tickets(cliente_id)
               if str(t.get("fecha", ""))[:10] == dia and not t.get("anulado")]
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if not tickets:
        raise HTTPException(404, f"No hay tickets del {dia} para ese cliente.")
    apostado = sum(t.get("monto", 0) for t in tickets)
    pagado = sum(t.get("premio", 0) for t in tickets if t.get("cobrado"))
    cli = next((c for c in core.listar_clientes() if c["id"] == cliente_id), {}) or {}
    negocio = cli.get("nombre_negocio") or cli.get("usuario") or f"Cliente {cliente_id}"
    resumen = {
        "Negocio": negocio,
        "Tickets": str(len(tickets)),
        "Apostado": core.formato_monto(apostado),
        "Pagado": core.formato_monto(pagado),
        "Utilidad": core.formato_monto(apostado - pagado),
    }
    datos = core.generar_pdf_cierre(tickets, dia, None,
                                    "CIERRE CONSOLIDADO — TODAS LAS CAJAS", resumen)
    nombre = f"cierre_{negocio.replace(' ', '_')}_{dia}.pdf"
    return Response(content=datos, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


# El Dueño ya tenía su cierre en /api/dueno/cierres/pdf (por período), así que
# no se le agrega otra ruta: se deja la que ya usa su pantalla.

@app.get("/api/superadmin/clientes/{cid}/cierre.pdf")
def sa_cierre_pdf(cid: int, dia: str = "", u: dict = Depends(solo_superadmin)):
    return _pdf_cierre_de_cliente(cid, dia)


@app.get("/api/admin/clientes/{cid}/cierre.pdf")
def admin_cierre_pdf(cid: int, dia: str = "", u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    return _pdf_cierre_de_cliente(cid, dia)


# A PROPÓSITO no hay /api/vendedor/.../cierre.pdf: el cierre de caja es de la
# operación del negocio y el vendedor no la maneja.


# ── Conectar Telegram ─────────────────────────────────────────────────────────
# Mismo auto-servicio que en la computadora: se abre el bot, se pulsa START y el
# programa captura el chat. Sirve para el Vendedor, el Admin y el Dueño — antes
# solo se podía desde el escritorio, así que un vendedor que trabaja con el
# teléfono no tenía forma de recibir los avisos de sus clientes.


def _marca_telegram(u: dict) -> str:
    rol = u.get("rol")
    if rol in ("vendedor", "admin"):
        return f"vend{u.get('vendedor_id') or u.get('admin_id')}"
    return f"cli{u.get('cliente_id')}"


@app.get("/api/telegram/enlace")
def tg_enlace(u: dict = Depends(usuario_actual)):
    enlace, usuario = core.enlace_conectar_telegram(_marca_telegram(u))
    if not enlace:
        raise HTTPException(400, "Todavía no hay un bot de Telegram activo. "
                                 "El superadmin lo activa una sola vez.")
    return {"enlace": enlace, "bot": usuario, "conectado": bool(_chat_actual(u))}


def _chat_actual(u: dict):
    rol = u.get("rol")
    if rol in ("vendedor", "admin"):
        return core.vendedor_tg_chat(u.get("vendedor_id") or u.get("admin_id"))
    return core.neg_get(u.get("cliente_id"), "alertas_tg_chat_id", None)


@app.post("/api/telegram/capturar")
def tg_capturar(u: dict = Depends(usuario_actual)):
    """Se llama DESPUÉS de pulsar START en el bot."""
    chat_id = core.capturar_chat_telegram(_marca_telegram(u))
    if not chat_id:
        raise HTTPException(404, "Todavía no llega tu mensaje. Pulsa START en el bot "
                                 "y vuelve a intentar.")
    rol = u.get("rol")
    if rol in ("vendedor", "admin"):
        core.set_vendedor_tg_chat(u.get("vendedor_id") or u.get("admin_id"), chat_id)
        aviso = "✅ Telegram conectado. Vas a recibir avisos de TUS clientes."
    else:
        core.neg_set(u.get("cliente_id"), "alertas_tg_chat_id", str(chat_id))
        aviso = "✅ Telegram conectado. Vas a recibir las alertas de tu negocio."
    import threading
    threading.Thread(target=core._tg_enviar, args=(chat_id, aviso), daemon=True).start()
    return {"ok": True, "mensaje": "Conectado. Te enviamos un mensaje de prueba."}


class TransferirClienteIn(BaseModel):
    admin_id: Optional[int] = None       # None = directo del superadmin
    vendedor_id: Optional[int] = None    # None = sin vendedor


@app.get("/api/superadmin/destinos")
def sa_destinos(u: dict = Depends(solo_superadmin)):
    """A dónde se puede mover un cliente: la lista de Admins y la de Vendedores.
    La arma el servidor para que la pantalla no tenga que cruzar datos por su
    cuenta y quedarse desactualizada."""
    return {
        "admins": [{"id": a["id"], "nombre": core._nombre_vendedor(a["id"])}
                   for a in core.listar_admins()],
        "vendedores": [{"id": v["id"], "nombre": core._nombre_vendedor(v["id"]),
                        "admin": (core._nombre_vendedor(v["admin_id"])
                                  if v.get("admin_id") else "directo del superadmin")}
                       for v in core.listar_vendedores()
                       if (v.get("tipo") or "") != "admin"],
    }


@app.post("/api/superadmin/clientes/{cid}/transferir")
def sa_transferir_cliente(cid: int, datos: TransferirClienteIn,
                          u: dict = Depends(solo_superadmin)):
    """Mueve un cliente de responsable. SOLO el superadmin — el candado real está
    en el núcleo (`_exigir_superadmin`), no acá.

    Se manda `vendedor_id` para cambiarlo de vendedor, o `admin_id` para moverlo
    entre Admins. Un cliente con vendedor no se mueve de Admin por su cuenta: va
    donde vaya su vendedor, y el núcleo lo explica si se intenta.
    """
    try:
        if datos.vendedor_id is not None or datos.admin_id is None:
            ok, mot = core.transferir_cliente_a_vendedor(
                cid, datos.vendedor_id, rol="superadmin")
        else:
            ok, mot = core.transferir_cliente(cid, datos.admin_id, rol="superadmin")
    except core.PermisoDenegado as e:
        raise HTTPException(403, str(e))
    if not ok:
        raise HTTPException(400, mot or "No se pudo transferir.")
    d = core.condiciones_de_cliente(cid)
    return {"ok": True,
            "mensaje": f"{d['nombre']} ahora lo lleva {d['encargado']}"
                       f" · cuenta como {d['origen']} en {d['admin']}"}


app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")


_MDNS_NOMBRE = "stabletrack"   # da http://stabletrack.local:8100 — no cambia aunque cambie la IP


def _anunciar_mdns(ip_local: str):
    """Publica esta PC en la red como 'stabletrack.local' (protocolo mDNS/Bonjour,
    el mismo que usan las impresoras/Chromecasts para que los dispositivos se
    encuentren sin memorizar una IP). Así el celular entra SIEMPRE a
    http://stabletrack.local:8100, sin importar que la IP de la PC cambie cada
    vez que se reinicia el router — no hace falta avisar una IP nueva nunca más.
    Requiere que el celular esté en la MISMA red WiFi (funciona en iPhone de
    fábrica; en Android normalmente también, algunos routers viejos lo bloquean).
    Se corre en un hilo aparte y si falla (paquete no instalado, red rara) el
    servidor sigue funcionando igual por IP, sin romper nada."""
    try:
        from zeroconf import Zeroconf, ServiceInfo
        import socket as _socket
        info = ServiceInfo(
            "_http._tcp.local.",
            f"StableTrack Pro._http._tcp.local.",
            addresses=[_socket.inet_aton(ip_local)],
            port=8100,
            server=f"{_MDNS_NOMBRE}.local.",
        )
        zc = Zeroconf()
        zc.register_service(info)
        print(f"  (también accesible como: http://{_MDNS_NOMBRE}.local:8100 — no cambia aunque cambie la IP)")
    except Exception as e:
        print(f"  (aviso: no se pudo anunciar {_MDNS_NOMBRE}.local — {e}. Usá la IP de arriba.)")


def _liberar_puerto(puerto: int) -> bool:
    """Cierra el servidor anterior si quedó tomando el puerto.

    Si no se hace, arrancar de nuevo no sirve de nada: el proceso viejo se queda
    con el puerto, el nuevo no puede escuchar y el teléfono sigue hablando con la
    version anterior — las pantallas nuevas responden "Not Found" y parece un
    error del programa cuando no lo es.

    Se hace ACÁ, dentro del programa, y no en un archivo aparte que haya que
    recordar: arrancar el servidor tiene que seguir siendo abrirlo y ya.
    """
    import subprocess
    try:
        salida = subprocess.check_output(["netstat", "-ano"], encoding="utf-8",
                                         errors="ignore",
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        return False
    mio = str(os.getpid())
    cerrados = 0
    for linea in salida.splitlines():
        if f":{puerto} " not in linea or "LISTENING" not in linea:
            continue
        pid = linea.split()[-1].strip()
        if not pid.isdigit() or pid == mio:
            continue
        try:
            subprocess.call(["taskkill", "/PID", pid, "/F"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            cerrados += 1
        except Exception:
            pass
    if cerrados:
        import time as _t
        _t.sleep(1.5)          # darle tiempo a soltar el puerto
    return bool(cerrados)


if __name__ == "__main__":
    import socket
    import threading
    import uvicorn

    # ── En el VPS ────────────────────────────────────────────────────────────
    # Ahí adelante hay un proxy (Caddy) que pone el HTTPS. El servidor escucha
    # SOLO en 127.0.0.1, o sea que desde internet no se lo puede tocar directo:
    # todo tiene que pasar por el proxy, y por lo tanto va cifrado. Si escuchara
    # en 0.0.0.0 cualquiera podría entrar por el puerto 8100 sin cifrar y las
    # claves viajarían a la vista. Tampoco se recarga solo: en producción eso
    # solo agrega una forma de que el servidor se caiga.
    if TRAS_PROXY:
        print("Modo VPS: escuchando solo en 127.0.0.1:8100, detrás del proxy con HTTPS.")
        uvicorn.run(app, host="127.0.0.1", port=8100)
        sys.exit(0)

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip_local = s.getsockname()[0]
        s.close()
    except Exception:
        ip_local = "127.0.0.1"
    if _liberar_puerto(8100):
        print("Se cerró el servidor anterior que había quedado abierto.")
    print("=" * 60)
    print("StableTrack Pro — Servidor móvil")
    print(f"  En esta PC:        http://localhost:8100")
    print(f"  Desde el celular:  http://{ip_local}:8100   (misma red WiFi)")
    threading.Thread(target=_anunciar_mdns, args=(ip_local,), daemon=True).start()
    print("=" * 60)
    # `reload=True`: al guardar un cambio en el código, el servidor se reinicia
    # solo. Sin esto había que acordarse de cerrarlo y volver a abrirlo a mano, y
    # mientras tanto el teléfono pedía rutas que el proceso viejo no conocía y
    # respondía "Not Found" — parecía un error del programa y no lo era.
    # Se pasa la app por ruta ("server:app") porque recargar exige poder volver a
    # importar el módulo; con el objeto ya construido uvicorn no puede.
    uvicorn.run("server:app", host="0.0.0.0", port=8100, reload=True,
                reload_dirs=[os.path.dirname(os.path.abspath(__file__))])
