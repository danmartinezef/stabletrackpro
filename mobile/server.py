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
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import threading  # noqa: E402  — el candado de la cache de la cartelera
import StableTrackPro as core  # noqa: E402  — reusa TODA la lógica de negocio ya existente
core.ES_EL_SERVIDOR_CENTRAL = True   # ver estado_fuentes: el renglon del servidor

from fastapi import (FastAPI, HTTPException, Depends, Header, Response, Request,
                     Form, WebSocket)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from jose import jwt, JWTError

# ── Registro del servidor móvil ────────────────────────────────────────────────
# El servidor corre con pythonw.exe (sin ventana) y con stdout/stderr redirigidos
# a _srv_out.txt/_srv_err.txt: la consola no es un canal de confianza. Todo lo
# importante se escribe a movil_api.log (junto a este script) desde el bloque
# __main__, que es quien le agrega el FileHandler a este logger.
_log_movil = logging.getLogger("movil_api")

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


# ── COMPRIMIR LO QUE PIDEN LAS CAJAS ──────────────────────────────────────────
# Danny (28 oct 2026): "3,2 GB de 15 cuando ni siquiera ha arrancado ningun
# cliente es bastante". La salida que se cobra era casi toda las señales de
# cierre: ~30 KB cada 2 s por caja abierta, texto repetido que con gzip baja a
# una decima. SOLO en las rutas de las cajas y del escritorio: el instalador y el
# zip de actualizacion se bajan por partes (Range) y comprimirlos los romperia.
from starlette.middleware.gzip import GZipMiddleware as _GZip


class _ComprimirCajas:
    _PREFIJOS = ("/api/caja/", "/api/escritorio/", "/api/cartelera")

    def __init__(self, app_):
        self.app = app_
        self.gz = _GZip(app_, minimum_size=1000)

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and str(scope.get("path", "")).startswith(self._PREFIJOS):
            return await self.gz(scope, receive, send)
        return await self.app(scope, receive, send)


app.add_middleware(_ComprimirCajas)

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


# ══════════════════════════════════════════════════════════════════════════════
# DESDE EL TELEFONO NO SE CREA NADA
# ══════════════════════════════════════════════════════════════════════════════
# Danny lo dijo el 16 de agosto de 2026, con estas palabras: "el resto de cosas
# eliminalas, lo hacen muy complicado y al final nunca pudimos hacerlo funcionar
# bien. PARA CREAR UN NUEVO CLIENTE U OTRA COSA TODO TIENE QUE SER POR LA VERSION
# DE ESCRITORIO". Y lo repitio el 22: "lo que no se puede es crear nada, en el
# superadmin tampoco".
#
# Aquel dia se aplico a MEDIAS —solo a la ficha del cliente— y despues yo mismo
# agregue cosas que lo contradicen (editar locales, editar el % del cliente) sin
# volver a mirar lo que ya estaba dicho. Por eso seguia el boton de "agregar
# cliente" en Mi Cartera.
#
# Se cierra ACA, en el servidor, y no quitando botones: un boton que no se pinta
# no impide que alguien llame a la ruta. Si la ruta existe, la puerta esta
# abierta.
#
# LO QUE SI SE QUEDA, porque se necesita estando FUERA del computador y Danny lo
# confirmo: registrar y confirmar pagos, ver y eliminar tickets, cerrar carreras,
# los codigos de activacion, habilitar/inhabilitar, y la configuracion de avisos.
# Nada de eso CREA un cliente, un local ni un admin.
SOLO_DESDE_LA_COMPUTADORA = [
    # (metodo, patron de la ruta)
    ("POST",   r"^/api/(superadmin|admin)/clientes$"),
    ("PUT",    r"^/api/(superadmin|admin)/clientes/[^/]+$"),
    ("POST",   r"^/api/(superadmin|admin)/clientes/[^/]+/eliminar$"),
    ("POST",   r"^/api/(superadmin|admin)/clientes/[^/]+/local$"),
    ("PUT",    r"^/api/(superadmin|admin|dueno)/locales/[^/]+$"),
    ("POST",   r"^/api/superadmin/vendedores$"),
    ("PUT",    r"^/api/superadmin/vendedores/[^/]+$"),
    ("POST",   r"^/api/superadmin/vendedores/[^/]+/eliminar$"),
]
_CERRADAS = [(m, re.compile(rx)) for m, rx in SOLO_DESDE_LA_COMPUTADORA]


@app.middleware("http")
async def _solo_mirar(request: Request, call_next):
    ruta = request.url.path.rstrip("/") or "/"
    for metodo, patron in _CERRADAS:
        if request.method == metodo and patron.match(ruta):
            return JSONResponse(
                status_code=403,
                content={"detail": "Eso se hace desde la computadora. Aquí solo "
                                   "se consulta."})
    return await call_next(request)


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


# ── LA CUENTA DEMO VIVE APARTE (ver core._MUNDO) ─────────────────────────────
# Cada pedido del Superadmin o de un Admin trae su mundo en la sesion: el de
# verdad ve solo lo real; el SUPERADMINDEMO y el ADMINDEMO, solo lo demo. Las
# listas del nucleo filtran con eso, y aqui se cierran las rutas que nombran un
# cliente, local, factura, Admin... por numero: si no es de su mundo, no existe.
_RUTAS_CON_NUMERO = [
    (re.compile(r"^/api/superadmin/clientes/(\d+)(/|$)"), "cliente"),
    (re.compile(r"^/api/superadmin/locales/(\d+)(/|$)"), "local"),
    (re.compile(r"^/api/superadmin/facturas/(\d+)"), "factura"),
    (re.compile(r"^/api/superadmin/vendedores/(\d+)(/|$)"), "vendedor"),
    (re.compile(r"^/api/superadmin/notificaciones/(\d+)(/|$)"), "solicitud"),
    (re.compile(r"^/api/superadmin/entregas/(\d+)(/|$)"), "entrega"),
]
# Lo que es del sistema entero, no de un cliente: la cuenta demo no lo toca.
_NO_PARA_DEMO = [("POST", "/api/superadmin/clave"), ("PUT", "/api/superadmin/config")]


def _numero_de_su_mundo(tipo: str, n: int) -> bool:
    import sqlite3
    if tipo == "vendedor":
        return any(v["id"] == n for v in core.listar_vendedores())
    if tipo == "entrega":
        return any(e["id"] == n for e in core.listar_entregas())
    ids = {c["id"] for c in core.listar_clientes()}
    if tipo == "cliente":
        return n in ids
    tabla = {"local": "locales", "factura": "facturas", "solicitud": "solicitudes"}[tipo]
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        r = conn.execute("SELECT cliente_id FROM %s WHERE id=?" % tabla, (n,)).fetchone()
        conn.close()
    except Exception:
        return False
    return bool(r) and r[0] in ids


@app.middleware("http")
async def _mundo_de_quien_entro(request: Request, call_next):
    u = None
    auth = request.headers.get("authorization")
    if auth and request.url.path.startswith("/api/"):
        try:
            u = _leer_token(auth)
        except Exception:
            u = None
    mundo = None
    if u and u.get("rol") in ("superadmin", "admin"):
        mundo = "demo" if u.get("demo") else "real"
    marca = core._MUNDO.set(mundo)
    try:
        if mundo and u.get("rol") == "superadmin":
            ruta = request.url.path.rstrip("/")
            if mundo == "demo" and (request.method, ruta) in _NO_PARA_DEMO:
                return JSONResponse(status_code=403, content={
                    "detail": "La cuenta de demostración no puede cambiar eso."})
            for rx, tipo in _RUTAS_CON_NUMERO:
                m = rx.match(ruta)
                if m and not _numero_de_su_mundo(tipo, int(m.group(1))):
                    return JSONResponse(status_code=404, content={"detail": "No existe."})
        return await call_next(request)
    finally:
        core._MUNDO.reset(marca)


# LA MONEDA DE LO QUE SE MUESTRA (ver core._VISTA). El telefono manda
# "X-Moneda: VES" cuando se pidio ver en bolivares. Un dueño de Venezuela ve
# sus cuentas en dolares (o en Bs); en la ficha de un cliente, la moneda de ese
# cliente; en las listas, cada fila la suya y los totales partidos por moneda.
import contextvars as _cv
# En que moneda se pidio mirar: 'COP', 'USD', 'VES' o None (la de cada cliente).
# El Superadmin y el Admin miran en PESOS si no dicen otra cosa (Danny, 14 nov
# 2026: "como yo estoy en colombia, las deudas se deben reflejar en COP
# principalmente... pero debe existir la posibilidad de verlo en USD y en VES
# al cambio del dia"). El dueño de Venezuela, en dolares o en Bs.
_PIDE_BS = _cv.ContextVar("moneda_que_se_mira", default=None)
_RUTAS_DE_UN_CLIENTE = [
    (re.compile(r"^/api/(?:superadmin|admin)/clientes/(\d+)(/|$|\.)"), "cliente"),
    (re.compile(r"^/api/(?:superadmin|admin)/locales/(\d+)(/|$)"), "local"),
    (re.compile(r"^/api/(?:superadmin|admin)/facturas/(\d+)"), "factura"),
]


def _cliente_de(tipo: str, n: int):
    import sqlite3
    if tipo == "cliente":
        return n
    tabla = {"local": "locales", "factura": "facturas"}[tipo]
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        r = conn.execute("SELECT cliente_id FROM %s WHERE id=?" % tabla, (n,)).fetchone()
        conn.close()
        return r[0] if r else None
    except Exception:
        return None


@app.middleware("http")
async def _vista_de_quien_mira(request: Request, call_next):
    vista, u = None, None
    pedida = (request.headers.get("x-moneda") or "").upper()
    pedida = pedida if pedida in ("COP", "USD", "VES") else None
    ver = None
    auth = request.headers.get("authorization")
    if auth and request.url.path.startswith("/api/") and not request.url.path.startswith("/api/caja/"):
        try:
            u = _leer_token(auth)
        except Exception:
            u = None
    try:
        if u and u.get("rol") == "dueño" and u.get("cliente_id"):
            # El dueño: en su moneda, o en Bs si es de Venezuela y lo pidio.
            ver = "VES" if pedida == "VES" else None
            vista = core.vista_para(int(u["cliente_id"]), ver)
        elif u and u.get("rol") in ("superadmin", "admin"):
            ver = pedida or "COP"
            # Lo que se pinta sin cliente (sumas de pesos de siempre): convertido.
            vista = None if ver == "COP" else core.vista_para(moneda="COP", ver=ver)
            ruta = request.url.path
            for rx, tipo in _RUTAS_DE_UN_CLIENTE:
                m = rx.match(ruta)
                if m:
                    cid = _cliente_de(tipo, int(m.group(1)))
                    if cid:
                        vista = core.vista_para(cid, ver)
                    break
    except Exception:
        vista = None
    m1 = core._VISTA.set(vista)
    m2 = _PIDE_BS.set(ver)
    try:
        return await call_next(request)
    finally:
        core._VISTA.reset(m1)
        _PIDE_BS.reset(m2)


def _fmt_de(cid, v) -> str:
    """Un monto de ESE cliente, en su moneda."""
    with core.con_vista(core.vista_para(cid, _PIDE_BS.get())):
        return core.formato_monto(v or 0)


def _hay_otra_moneda() -> bool:
    return core.monedas_en_uso() != ["COP"]


def _total_txt(calcular, cartera=None) -> str:
    """Un total de varios clientes: partido por moneda, nunca pesos + dolares.
    `cartera`: los clientes de quien mira (un Admin), para no ponerle una moneda
    en la que no tiene a nadie."""
    mon = ({core.moneda_de_cliente(c["id"]) for c in cartera} if cartera is not None else None)
    return core.totales_por_moneda(calcular, ver=_PIDE_BS.get(), monedas=mon)[0]


def _clave_sa_ok(u: dict, password: str) -> bool:
    """La clave del Superadmin que esta usando el panel: la del de verdad, o la
    del SUPERADMINDEMO si es ese."""
    if not password:
        return False
    if u.get("demo"):
        h = core.neg_get(0, "clave_superadmin_demo", "") or ""
        return bool(h) and bool(core._verificar_password(password, h))
    return bool(core._verificar_password_superadmin(password))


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


def solo_admin(u: dict = Depends(usuario_actual)) -> dict:
    if u.get("rol") != "admin":
        raise HTTPException(403, "Esta sección es solo para el perfil Admin.")
    return u


def solo_staff(u: dict = Depends(usuario_actual)) -> dict:
    """Superadmin o Admin. Para lo que los dos pueden hacer igual, como el cierre
    de carreras de respaldo: no tiene sentido escribir el mismo endpoint dos
    veces cambiando solo quien entra."""
    if u.get("rol") not in ("superadmin", "admin"):
        raise HTTPException(403, "Esta sección es solo para el Superadmin o un Admin.")
    return u


def _verificar_clave_staff(u: dict, password: str) -> bool:
    """La clave del que esta usando el panel: la del superadmin o la del Admin."""
    if not password:
        return False
    if u.get("rol") == "superadmin":
        return _clave_sa_ok(u, password)
    return bool(core._verificar_password_vendedor_id(u.get("id") or u.get("sub"), password))


# ── ACTUALIZACION DE LOS EQUIPOS ─────────────────────────────────────────────
# Danny (21 ago 2026): "los cambios futuros que yo haga se le van a actualizar a
# los clientes directamente o tienen que instalar un parche o algo? lo ideal es
# que no tengan que hacer ellos mas nada".
#
# Esta es esa mitad: el programa de escritorio le pregunta al servidor central si
# hay version nueva y, si la hay, se baja el paquete solo. La otra mitad —el
# servidor movil y los daemons— se actualiza sola al actualizar el VPS, porque
# corre ahi.
#
# SIN AUTENTICACION a proposito: saber que version hay no es un dato sensible, y
# un equipo que todavia no se activo tiene que poder actualizarse igual.
_DIR_ACTUALIZACIONES = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "actualizaciones")


def _version_publicada():
    """(version, nombre_del_archivo, tamaño) de lo que hay para bajar, o None.

    Se lee de la carpeta `actualizaciones/`, que contiene los paquetes con el
    nombre `StableTrackPro-<version>.zip`. Se elige el de version MAS ALTA, no el
    mas reciente por fecha: copiar un archivo viejo no puede hacer retroceder a
    todos los equipos.
    """
    try:
        mejor = None
        for nom in os.listdir(_DIR_ACTUALIZACIONES):
            if not (nom.startswith("StableTrackPro-") and nom.endswith(".zip")):
                continue
            ver = nom[len("StableTrackPro-"):-len(".zip")]
            try:
                clave = tuple(int(x) for x in ver.split("."))
            except ValueError:
                continue
            if mejor is None or clave > mejor[0]:
                mejor = (clave, ver, nom)
        if not mejor:
            return None
        ruta = os.path.join(_DIR_ACTUALIZACIONES, mejor[2])
        return mejor[1], mejor[2], os.path.getsize(ruta)
    except Exception:
        return None



# ── La jornada, UNA VEZ para todas las cajas ─────────────────────────────────
#
# Danny (5 sep 2026): "ese servidor central es el que envia la informacion a
# TODOS los clientes".
#
# Hasta ahora el servidor recogia los datos pero no los repartia: cada caja abria
# su propia conexion a TVG al arrancar un perfil. Con cinco cajas son cinco
# consultas identicas de ~4,6 s cada una. El lado del cliente ya estaba escrito
# —`_cargar_cartelera()` en la app pide esto desde hace tiempo— pero el endpoint
# no existia, asi que caia siempre a TVG y nadie lo notaba.
_CARTELERA = {"t": 0.0, "hips": None, "estado": ""}
_CARTELERA_TTL = 90          # s que vale una jornada ya traida
#                            (mas que los 60 s del refresco de fondo: si
#                             fueran iguales, cada refresco llegaria justo
#                             cuando acaba de vencer y habria momentos con
#                             la cache fria)
_CARTELERA_LOCK = threading.Lock()

# LAS HORAS SON OBJETOS datetime, NO TEXTO, y en JSON no caben.
#
# `cierre` es con lo que se decide si una carrera sigue abierta. Si viajara como
# texto y llegara como texto, la comparacion `ahora >= carrera["cierre"]` no
# fallaria a gritos: reventaria dentro de un `except` de los que hay por todos
# lados, y el resultado seria que ninguna carrera se cierra. Justo el tipo de
# fallo silencioso que costo doce dias con tzdata.
#
# Por eso viajan en ISO y el nombre de los campos VIAJA CON ELLAS: asi el que
# recibe sabe cuales revivir sin tener que adivinarlo, y el dia que se agregue
# otra hora basta con nombrarla aca.
CAMPOS_HORA = ("cierre", "apertura", "_cierre_original")


def _cartelera_al_dia():
    """(hipodromos, estado) de hoy, recien traidos o de la cache."""
    import time as _t
    with _CARTELERA_LOCK:
        if _CARTELERA["hips"] is not None and (_t.time() - _CARTELERA["t"]) < _CARTELERA_TTL:
            return _CARTELERA["hips"], _CARTELERA["estado"]
        try:
            hips, estado = core._cargar_desde_tvg()
        except Exception as e:
            _log_movil.warning("No se pudo traer la jornada: %r", e)
            return None, "red"
        # Solo se cachea lo que sirve. Una jornada vacia no se guarda: si TVG
        # todavia no la publico, la proxima caja que pregunte vuelve a probar en
        # vez de comerse un minuto de nada.
        if hips:
            _CARTELERA["hips"], _CARTELERA["estado"], _CARTELERA["t"] = hips, estado, _t.time()
        return hips, estado


def _cartelera_serializable(hips):
    """La jornada con las horas pasadas a texto ISO, lista para el JSON."""
    from datetime import datetime as _dt
    salida = []
    for h in hips or []:
        hh = dict(h)
        carreras = []
        for c in h.get("carreras") or []:
            cc = dict(c)
            for k in CAMPOS_HORA:
                v = cc.get(k)
                if isinstance(v, _dt):
                    cc[k] = v.isoformat()
            carreras.append(cc)
        hh["carreras"] = carreras
        salida.append(hh)
    return salida


def _token_central_ok(cabecera: str) -> bool:
    """¿Trae el permiso para pedir la jornada?

    Si no hay token configurado, se deja pasar: en una red local esto es la
    cartelera publica de TVG, y exigir un secreto que nadie puso solo conseguiria
    que las cajas no arrancaran. Si SI lo hay, se exige — y se compara en tiempo
    constante, que es lo que corresponde con un secreto.
    """
    import hmac
    try:
        esperado = (core._cargar_config().get("servidor_central_token") or "").strip()
    except Exception:
        esperado = ""
    if not esperado:
        return True
    dado = _llave_de(cabecera)
    # La llave PROPIA de una caja tambien abre lo de todos (cartelera, señales).
    if core.cliente_de_llave(dado) is not None:
        return True
    return hmac.compare_digest(dado, esperado)


def _llave_de(cabecera: str) -> str:
    dado = (cabecera or "").strip()
    if dado.lower().startswith("bearer "):
        dado = dado[7:].strip()
    return dado


def _caja_de(cabecera: str) -> int:
    """El negocio de la caja que llama. Para TODO lo que es de un negocio: exige
    la llave propia de la caja (ver "LA LLAVE DE CADA CAJA" en StableTrackPro.py).
    La compartida no alcanza: con ella cualquier caja podia hablar por cualquiera."""
    if not _token_central_ok(cabecera):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    cid = core.cliente_de_llave(_llave_de(cabecera))
    if cid is None:
        raise HTTPException(403, "Esta caja tiene que activarse con su código: la llave "
                                 "compartida ya no sirve para lo de un negocio.")
    return cid


def _exigir_caja_de(cabecera: str, cliente_id) -> int:
    """Como _caja_de, y ademas que el negocio sea el que dice."""
    cid = _caja_de(cabecera)
    if cliente_id in (None, "") or int(cliente_id) != cid:
        raise HTTPException(403, "Esa llave no es de ese negocio.")
    return cid


@app.get("/api/cartelera")
def api_cartelera(authorization: str = Header(default="")):
    """La jornada de hoy: hipodromos, carreras y caballos.

    Lo que NO va aca es el estado de cada carrera. Esa regla ya estaba definida y
    este endpoint no la cambia: si el hipodromo esta en Stake cierra por Stake, y
    si no, por el metodo de los 3 minutos + 4. Cada caja lo resuelve con lo que
    ve, porque una suspension puede ser solo de un local.
    """
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    hips, estado = _cartelera_al_dia()
    return {"hipodromos": _cartelera_serializable(hips),
            "estado": estado,
            "campos_hora": list(CAMPOS_HORA)}


# ── Activar una caja nueva, contra ESTE servidor ────────────────────────────
#
# POR QUE EXISTE. Hasta el 23 oct 2026 activar una caja era una operacion
# puramente LOCAL: `validar_codigo_activacion()` buscaba el codigo en la base
# de la propia caja y `usuario_dueno_por_id()` buscaba el cliente en la base de
# la propia caja. Eso funcionaba cuando el programa corria en la maquina de
# Danny, donde esa base YA tenia los clientes y los codigos.
#
# Pero el instalador crea la base vacia -"la base de datos se crea sola la
# primera vez", dice EMPAQUETADO_NOTAS.md-, asi que en el computador de un
# cliente no hay ningun codigo ni ningun cliente que encontrar: cualquier
# codigo, incluido el bueno, contestaba "Codigo invalido o ya no disponible".
# El programa se habria podido instalar y no se habria podido usar.
#
# Aca el codigo se comprueba contra la base de VERDAD, la del servidor, y se le
# devuelve a la caja todo lo que necesita para trabajar: quien es el cliente,
# sus locales, sus cajeros, y la llave del servidor central. Asi el que instala
# escribe UNA cosa -su codigo- y no tiene que pegar ningun secreto a mano.
#
# NO LLEVA LLAVE, A PROPOSITO: una caja recien instalada todavia no la tiene, y
# es justo lo que viene a buscar. La credencial aqui es el codigo de activacion.
# Por eso se le pone el mismo freno que al login (_espera_pendiente /
# _anotar_fallo): sin el, un codigo de pocos caracteres se adivina probando.


class ActivarIn(BaseModel):
    codigo: str
    device_id: Optional[str] = None
    equipo: Optional[str] = None


@app.post("/api/activar")
def activar_caja(datos: ActivarIn, request: Request):
    """Valida un codigo de activacion y devuelve con que arrancar la caja."""
    import sqlite3
    ip = _ip_cliente(request)
    clave_freno = "activar:%s" % ip
    espera = _espera_pendiente(clave_freno)
    if espera:
        raise HTTPException(429, "Demasiados intentos. Probá de nuevo en %s."
                                 % _texto_espera(espera))

    codigo = (datos.codigo or "").strip().upper()
    if not codigo:
        raise HTTPException(400, "Escribí tu código.")

    info = core.validar_codigo_activacion(codigo)
    if not info or not info.get("cliente_id"):
        _anotar_fallo(clave_freno)
        raise HTTPException(404, "Código inválido o ya no disponible.")

    cid = info["cliente_id"]
    cli = core.usuario_dueno_por_id(cid)
    if not cli or cli.get("_deshabilitado"):
        # NO se cuenta como fallo: el codigo era bueno. Es la cuenta la que esta
        # cerrada, y castigar a este cliente por eso seria dejarlo sin poder
        # reintentar cuando se la vuelvan a abrir.
        raise HTTPException(403, "No se pudo activar (cuenta no disponible).")

    # EL LIMITE DE EQUIPOS SE CUENTA AQUI, no en cada caja. Antes vivia en la
    # base local de cada computador, o sea que cada PC nueva se creia la unica y
    # el limite no frenaba nada.
    if datos.device_id:
        try:
            core.registrar_dispositivo(cid, core._LOGIN_EQUIPO,
                                       str(datos.device_id)[:120],
                                       (datos.equipo or "")[:80])
        except Exception:
            pass    # que no se pueda anotar el equipo no es razon para no activar

    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        cliente = dict(conn.execute("SELECT * FROM clientes WHERE id=?", (cid,)).fetchone())
        locales = [dict(r) for r in conn.execute(
            "SELECT * FROM locales WHERE cliente_id=?", (cid,))]
        try:
            cajeros = [dict(r) for r in conn.execute(
                "SELECT * FROM cajeros WHERE cliente_id=?", (cid,))]
        except Exception:
            cajeros = []
    finally:
        conn.close()

    # La clave del dueño NO viaja. La caja no la necesita para nada: entra por
    # el codigo, y despues el dueño pone la suya.
    cliente.pop("password", None)

    # SU PROPIA LLAVE, no la compartida (ver _caja_de).
    token = core.emitir_llave_caja(cid, (datos.equipo or datos.device_id or "")[:120],
                                   local_id=info.get("local_id"),
                                   device_id=(datos.device_id or "")[:120])

    return {
        "ok": True,
        "cliente": cliente,
        "locales": locales,
        "cajeros": cajeros,
        "codigo": {k: info.get(k) for k in
                   ("codigo", "vendedor_id", "porcentaje", "num_locales",
                    "num_cajeros", "cliente_id", "local_id")},
        "servidor_central_token": token,
        # Una sesion del dueño en el servidor, para que lo que haga en su
        # computador -su clave nueva, un cajero nuevo- llegue aca. El codigo
        # ya demostro quien es: es la misma credencial que el login.
        "sesion": _crear_token({"sub": cliente.get("usuario"), "rol": "dueño",
                                "cliente_id": cid,
                                "nombre": cliente.get("nombre") or "Propietario"}),
    }


# ── Los tickets SUBEN: de cada caja a este servidor ──────────────────────────
#
# POR QUE ESTO EXISTE. Hasta el 23 oct 2026 el flujo iba en un solo sentido: el
# servidor le bajaba la jornada a las cajas, pero lo que la caja producia no
# volvia nunca. `_enviar_ticket_central()` en StableTrackPro.py era un stub con
# `return False` y un comentario que lo admitia: "todavia NO hay endpoint
# configurado". Cada ticket entraba en `cola_sincronizacion`, reintentaba cinco
# veces y quedaba 'fallido'. Medido ese dia en la base del VPS: 403 filas
# 'fallido', y los 277 tickets que el central mostraba eran los que habian
# viajado en la mudanza desde la PC de Danny, no los que mando ningun local.
#
# Consecuencia: de un local remoto no se veia produccion, ni comision, ni
# historial. Y la comision es lo que se cobra.
#
# LA IDENTIDAD DE UN TICKET es (cliente_id, codigo). No es una eleccion nueva:
# el codigo se arma como "{caja_id}-{num_caja:04d}", unico dentro de un cliente,
# y el resto del programa ya lo trata asi (ver el DELETE por codigo+cliente_id
# en StableTrackPro.py). El `id` local NO sirve: es un autoincrement de cada
# caja y dos cajas distintas repiten el mismo numero.
#
# SE ACEPTA EL MISMO TICKET MUCHAS VECES. La caja lo reenvia cada vez que algo
# suyo cambia -se cobra, se anula, entra el resultado, se calcula el premio-,
# asi que esto tiene que poder repetirse sin hacer dano: se actualiza la fila
# que ya estaba en vez de crear otra.

_CAMPOS_TICKET = (
    "codigo", "pin", "fecha", "hipodromo", "carrera_id", "carrera_nombre",
    "tipo", "caballos", "monto", "premio", "anulado", "cobrado", "cajero_id",
    "caja_id", "cajero_nombre", "num_caja", "resultado", "caballos_por_puesto",
    "total_apuesta", "reembolso_monto", "db_carrera_id", "cliente_id",
    "caja_num", "local_id", "pick_legs", "prueba_resultado",
    # Venezuela: en que moneda se hizo, la tasa y lo que se pago en esa moneda.
    "moneda", "tasa", "monto_moneda",
    # Ganador + Place + Show en un solo papel: el codigo de la jugada (ver
    # core.agrupar_jugadas).
    "jugada",
)


@app.get("/api/caja/tasa")
def tasa_para_la_caja(authorization: str = Header(default="")):
    """La tasa en bolivares con que vende la caja de un local de Venezuela: la
    que puso su dueño, o la oficial del BCV (ver core.tasa_bs)."""
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    return core.tasa_bs(_caja_de(authorization))


@app.post("/api/caja/tickets")
def recibir_tickets(lote: dict, authorization: str = Header(default="")):
    """Recibe un paquete de tickets de una caja y los guarda.

    Va protegido con la MISMA llave que la cartelera (`servidor_central_token`),
    que es la que ya tiene configurada cada caja: una sola llave que repartir, no
    dos. Y aca la llave importa de verdad, porque esto ESCRIBE en la base,
    mientras que la cartelera solo entregaba datos publicos de TVG.

    Se contesta cuantos se guardaron para que la caja sepa que puede dejar de
    reintentarlos. Si algo falla a mitad no se guarda nada del paquete: la caja
    lo manda entero otra vez en el proximo barrido, que es lo correcto
    justamente porque reenviar es inofensivo.
    """
    import sqlite3
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    caja_cid = _caja_de(authorization)

    filas = lote.get("tickets")
    if not isinstance(filas, list):
        raise HTTPException(status_code=400, detail="falta la lista 'tickets'")
    if len(filas) > 500:
        raise HTTPException(status_code=413, detail="maximo 500 tickets por paquete")

    guardados = nuevos = 0
    choques = []
    conn = sqlite3.connect(core.DB_PATH, timeout=30)
    try:
        conn.execute("BEGIN")
        for t in filas:
            if not isinstance(t, dict):
                continue
            codigo = str(t.get("codigo") or "").strip()
            cid    = t.get("cliente_id")
            # Sin estos dos no hay forma de saber de quien es el ticket ni de
            # reconocerlo la proxima vez. Se descarta en vez de inventarle una
            # identidad: un ticket mal identificado ensucia la plata de alguien.
            if not codigo or cid in (None, ""):
                continue
            # SOLO LOS DE SU NEGOCIO. Antes se creia el cliente_id que trajera.
            if int(cid) != caja_cid:
                continue
            datos = {k: t.get(k) for k in _CAMPOS_TICKET}
            datos["codigo"], datos["cliente_id"] = codigo, cid
            # Listas y diccionarios viajan como JSON; en la base son texto.
            for k in ("caballos", "caballos_por_puesto", "pick_legs"):
                if isinstance(datos.get(k), (list, dict)):
                    datos[k] = json.dumps(datos[k], ensure_ascii=False)

            # LO QUE SE ORDENO DESDE ACA GANA. Si el Superadmin lo borro, no
            # vuelve. Si el dueño lo cobro o lo anulo y la caja todavia no se
            # entero, su copia es la vieja y no puede deshacerlo.
            borrado, mandan = _ordenes_que_mandan(conn, cid, codigo, datos.get("fecha"))
            if borrado:
                guardados += 1     # se "guardo": la caja puede dejar de mandarlo
                continue
            datos.update(mandan)

            ya = conn.execute(
                "SELECT id, fecha, pin FROM tickets WHERE cliente_id=? AND codigo=?",
                (cid, codigo)).fetchone()
            # UN CODIGO REPETIDO NO ES EL MISMO TICKET. Danny (28 oct 2026): "Se
            # borraron los tickets de hoy de DEMOCAJ". La caja volvio a numerar
            # desde CAJ001-0001 y aca se tomo como "el mismo ticket, actualizado":
            # los 4 tickets de las 20:14 quedaron PISADOS por los de las 22:33. El
            # mismo ticket tiene la misma hora de venta y el mismo PIN; si no, es
            # OTRO, y no se toca el que hay. Se le devuelve a la caja el numero
            # libre para que lo renumere y lo vuelva a mandar.
            if ya and (str(ya[1] or "") != str(datos.get("fecha") or "")
                       or str(ya[2] or "") != str(datos.get("pin") or "")):
                _caja = str(datos.get("caja_id") or "")
                _max = conn.execute(
                    "SELECT MAX(num_caja) FROM tickets WHERE cliente_id=? AND caja_id=?",
                    (cid, _caja)).fetchone()[0] or 0
                choques.append({"codigo": codigo, "fecha": datos.get("fecha"),
                                "pin": datos.get("pin"),
                                "siguiente": int(_max) + 1 + len(choques)})
                continue
            if ya:
                sets = ", ".join("%s=?" % k for k in _CAMPOS_TICKET)
                conn.execute("UPDATE tickets SET %s WHERE id=?" % sets,
                             [datos[k] for k in _CAMPOS_TICKET] + [ya[0]])
            else:
                cols = ", ".join(_CAMPOS_TICKET)
                hue  = ", ".join("?" * len(_CAMPOS_TICKET))
                conn.execute("INSERT INTO tickets (%s) VALUES (%s)" % (cols, hue),
                             [datos[k] for k in _CAMPOS_TICKET])
                nuevos += 1
            guardados += 1
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500,
                            detail="no se pudo guardar el paquete: %r" % (e,))
    finally:
        conn.close()

    return {"ok": True, "guardados": guardados, "nuevos": nuevos, "choques": choques}


# LOS TICKETS TAMBIEN BAJAN A LA CAJA.
#
# Danny (3 nov 2026): "en la caja tampoco aparece el historial completo de
# tickets, las cajas no se estan conectando bien al servidor central en ningun
# aspecto cuando estan en un computador nuevo". La caja solo SUBIA sus tickets:
# en otro computador su base empezaba vacia y el historial tambien. Aqui se dan
# los de la caja (de su local), y solo si cambiaron desde la ultima vez (firma).
@app.get("/api/caja/tickets")
def tickets_para_la_caja(local_id: int = 0, caja_id: str = "", firma: str = "",
                         authorization: str = Header(default="")):
    import hashlib
    import sqlite3
    cid = _caja_de(authorization)
    sql = "SELECT %s FROM tickets WHERE cliente_id=?" % ", ".join(_CAMPOS_TICKET)
    args = [cid]
    if local_id:
        sql += " AND local_id=?"
        args.append(int(local_id))
    # Los de ESA caja: su historial y su cobro solo miran los suyos.
    if caja_id:
        sql += " AND caja_id=?"
        args.append(str(caja_id))
    conn = sqlite3.connect(core.DB_PATH, timeout=30)
    try:
        filas = [list(f) for f in conn.execute(sql + " ORDER BY id", args)]
    finally:
        conn.close()
    huella = hashlib.sha256(json.dumps(filas, ensure_ascii=False, default=str)
                            .encode("utf-8")).hexdigest()[:32]
    if firma and firma == huella:
        return {"ok": True, "igual": True, "firma": huella}
    return {"ok": True, "firma": huella, "campos": list(_CAMPOS_TICKET), "filas": filas}


@app.get("/api/caja/ultimo_numero")
def ultimo_numero_de_la_caja(caja_id: str, authorization: str = Header(default="")):
    """El ultimo numero de ticket que el SERVIDOR tiene de esa caja. La caja no
    numera con lo que haya en su computador: si se reinstala, o vendio en otra
    base, volveria a empezar y repetiria codigos (ver "UN CODIGO REPETIDO")."""
    import sqlite3
    cid = _caja_de(authorization)
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        n = conn.execute("SELECT MAX(num_caja) FROM tickets WHERE cliente_id=? AND caja_id=?",
                         (cid, str(caja_id))).fetchone()[0] or 0
    finally:
        conn.close()
    return {"ok": True, "ultimo": int(n)}


# ── ¿Este cliente sigue habilitado? ─────────────────────────────────────────
#
# POR QUE EXISTE. Danny (23 oct 2026): "es obvio que yo debo poder bloquear el
# programa si una persona no me paga, para eso existen los botones de
# deshabilitar o eliminar en superadmin y admin".
#
# Los botones existian y funcionaban... en la base del servidor. La caja leia
# `habilitado` de SU PROPIA base y no volvia a preguntar nunca mas despues de
# activarse. Comprobado ese dia: no habia ningun mecanismo de licencia,
# vencimiento ni comprobacion periodica en todo el programa. O sea que
# deshabilitar a alguien no le apagaba nada: su copia seguia trabajando igual.
#
# Esto NO inventa una forma nueva de bloquear. El programa ya sabe que hacer con
# un cliente deshabilitado -al entrar dice "Sistema deshabilitado. Contacte al
# administrador."-; lo que faltaba era que la caja supiera la verdad. Aca se le
# dice, y ella copia el dato en su base.
#
# Es barato a proposito (dos enteros y un nombre) porque lo va a pedir cada caja
# cada 30 segundos.


@app.get("/api/caja/estado")
def estado_de_la_caja(cliente_id: int, authorization: str = Header(default="")):
    """Si el cliente sigue habilitado, y si esta bloqueado por deuda."""
    import sqlite3
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    _exigir_caja_de(authorization, cliente_id)

    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        fila = conn.execute(
            "SELECT habilitado, bloqueado, nombre_negocio FROM clientes WHERE id=?",
            (cliente_id,)).fetchone()
    finally:
        conn.close()

    if not fila:
        # BORRADO es mas fuerte que deshabilitado: el boton "eliminar" del
        # superadmin tambien tiene que apagar la caja, y si se contestara 404 a
        # secas la caja no sabria distinguir "no existe" de "no hay servidor".
        return {"ok": True, "existe": False, "habilitado": 0, "bloqueado": 1,
                "nombre": "", "motivo": "La cuenta ya no existe."}

    hab, blo, nombre = fila[0], fila[1], fila[2]
    return {"ok": True, "existe": True,
            "habilitado": 1 if hab else 0,
            "bloqueado": 1 if blo else 0,
            "nombre": nombre or "",
            "motivo": "" if hab else "La cuenta esta deshabilitada."}


# ── Lo que se decide aca BAJA a la caja ─────────────────────────────────────
#
# Danny (26 oct 2026): "si yo borro un ticket, se borra en esa persona y ya, si
# cierro una carrera, se cierra donde pongo".
#
# Hasta hoy lo que se hacia desde el telefono se quedaba en este servidor: la
# carrera cerrada se seguia vendiendo en la caja y el ticket anulado se seguia
# pudiendo pagar. Ver el comentario largo en StableTrackPro.py ("Lo que se
# decide en el servidor BAJA a la caja"); aca estan los dos extremos del tubo.

_ORDENES_DIAS = 15       # una orden que nadie recogio en dos semanas ya no importa


def _init_ordenes(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ordenes_caja (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        cliente_id INTEGER NOT NULL,
        codigo     TEXT    NOT NULL,
        accion     TEXT    NOT NULL,      -- cobrar | anular | eliminar
        datos      TEXT    NOT NULL,      -- JSON con los campos que cambian
        creado     TEXT    NOT NULL,
        aplicado   TEXT                   -- cuando la caja dijo que ya esta
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_ordenes_ticket "
                 "ON ordenes_caja (cliente_id, codigo)")


def _orden_para_la_caja(cliente_id, codigo, accion, datos):
    """Deja anotado lo que se le hizo a un ticket, para que su caja lo aplique."""
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        _init_ordenes(conn)
        conn.execute("INSERT INTO ordenes_caja (cliente_id, codigo, accion, datos, creado) "
                     "VALUES (?,?,?,?,?)",
                     (int(cliente_id), str(codigo), accion, json.dumps(datos),
                      datetime.now().isoformat(timespec="seconds")))
        conn.commit()
    finally:
        conn.close()


def _ordenes_que_mandan(conn, cliente_id, codigo, fecha):
    """(borrado, campos) para un ticket que sube una caja.

    `borrado`: el Superadmin lo elimino. No se vuelve a guardar aunque la caja
    lo mande; si la orden ya se aplico, la caja tampoco lo tiene.
    `campos`: lo que ordenaron cobrar o anular y la caja todavia no aplico. Eso
    gana sobre lo que trae la caja: su copia es la vieja.
    """
    _init_ordenes(conn)
    borrado, campos = False, {}
    for accion, datos, aplicado in conn.execute(
            "SELECT accion, datos, aplicado FROM ordenes_caja "
            "WHERE cliente_id=? AND codigo=? ORDER BY id", (cliente_id, codigo)):
        try:
            d = json.loads(datos or "{}")
        except Exception:
            d = {}
        if accion == "eliminar":
            # Solo el ticket de ESE dia: el codigo se repite si la numeracion
            # de la caja vuelve a empezar.
            if str(fecha or "")[:10] == str(d.get("fecha") or "")[:10]:
                borrado = True
        elif not aplicado:
            campos.update({k: d[k] for k in ("premio", "cobrado", "anulado",
                                             "resultado", "reembolso_monto") if k in d})
    return borrado, campos


# ── Las SEÑALES DE CIERRE en vivo, para las cajas ──────────────────────────────
#
# Danny (26 oct 2026): "TODO debe salir de este computador... las cajas y dueño
# deben funcionar desde el servidor".
#
# Los lectores de Stake y de TwinSpires corren AQUI (st-stake, st-twinspires) y
# escriben lo que ven en archivos de este disco: que carrera marco "Closed" Stake,
# que pistas cubre, cual paso a "Off" en TwinSpires. La caja decide si una carrera
# sigue abierta leyendo esos MISMOS archivos... de SU disco, donde en otro
# computador no existen. Asi que una caja fuera de aqui cerraba solo con TVG y el
# reloj, que llegan mas tarde: el riesgo era vender una carrera ya largada.
#
# Esto le entrega a cada caja una copia, tal cual, con la edad de cada archivo.
# La caja la escribe en su disco y el codigo que ya decide los cierres no cambia.
# Se pregunta cada 2 s: se guarda la respuesta 1 s para que muchas cajas a la vez
# no lean el disco cada una.

_SENALES = ("stake_cerradas.json", "stake_pistas.json", "twinspires_off.json",
            "multi_fuente_off.json", "carreras_suspendidas.json", "veredictos.json",
            "stake_provisional.json")
_senales_cache = {"ts": 0.0, "respuesta": None}
_senales_lock = threading.Lock()


@app.get("/api/caja/senales")
def senales_para_la_caja(authorization: str = Header(default="")):
    import time as _t
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    with _senales_lock:
        ahora = _t.time()
        if _senales_cache["respuesta"] and ahora - _senales_cache["ts"] < 1.0:
            return _senales_cache["respuesta"]
        archivos = {}
        base = os.path.dirname(core.DB_PATH)
        for nombre in _SENALES:
            ruta = os.path.join(base, nombre)
            try:
                with open(ruta, encoding="utf-8") as f:
                    datos = json.load(f)
                archivos[nombre] = {"edad": max(0.0, ahora - os.path.getmtime(ruta)),
                                    "datos": datos}
            except Exception:
                continue          # no existe todavia, o se esta escribiendo
        respuesta = {"ok": True, "ahora": ahora, "archivos": archivos}
        _senales_cache.update(ts=ahora, respuesta=respuesta)
        return respuesta


# EL ESTADO DE LAS CARRERAS EN VIVO BAJA A LA CAJA.
#
# Danny (3 nov 2026): en otro computador la caja abria con "Datos sin
# actualizar". La caja leia ese estado directo de la fuente, que solo contesta
# desde Estados Unidos. Este servidor ya lo lee cada 12 s (ver el arranque):
# aqui se da su ultima lectura, y la caja la procesa igual que antes.
# Pesa: el dia entero son ~840 KB (38 KB comprimidos), y cada 10 s por caja
# serian ~160 MB al dia por caja. Asi que solo viajan las carreras que
# CAMBIARON desde lo que la caja ya tiene (una terminada no cambia mas), mas la
# lista de cuales existen, para que la caja quite las que ya no estan.
_vivo = {"t": None, "ver": 0, "carreras": {}, "epoca": "%d" % __import__("time").time()}
_vivo_lock = threading.Lock()


def _vivo_al_dia():
    lect = core._tvg_ultima_lectura
    if lect.get("t") == _vivo["t"]:
        return
    _vivo["ver"] += 1
    v = _vivo["ver"]
    nuevas = {}
    for rc in lect.get("races") or []:
        k = "%s|%s" % ((rc.get("track") or {}).get("code", ""), rc.get("number"))
        txt = json.dumps(rc, sort_keys=True, ensure_ascii=False)
        antes = _vivo["carreras"].get(k)
        nuevas[k] = (antes[0], txt, rc) if antes and antes[1] == txt else (v, txt, rc)
    _vivo["carreras"] = nuevas
    _vivo["t"] = lect.get("t")


@app.get("/api/caja/carreras_en_vivo")
def carreras_en_vivo_para_la_caja(desde: int = 0, epoca: str = "",
                                  authorization: str = Header(default="")):
    import time as _t
    if not _token_central_ok(authorization):
        try:
            _leer_token(authorization)          # o la sesion de una persona
        except HTTPException:
            raise HTTPException(status_code=401, detail="token del servidor central invalido")
    with _vivo_lock:
        if not core._tvg_ultima_lectura.get("races"):
            return {"ok": False}
        _vivo_al_dia()
        if epoca != _vivo["epoca"]:
            desde = 0
        return {"ok": True, "edad": max(0.0, _t.time() - float(_vivo["t"] or 0)),
                "epoca": _vivo["epoca"], "ver": _vivo["ver"],
                "claves": list(_vivo["carreras"]),
                "cambios": {k: rc for k, (v, _txt, rc) in _vivo["carreras"].items()
                            if v > desde}}


# LA CAJA DEJA DE PREGUNTAR CADA DOS SEGUNDOS: EL SERVIDOR LE AVISA.
#
# Danny (29 oct 2026): "la idea es que no exista ese bombardeo por parte del
# programa a las paginas que de paso nos hace perder al menos 1 o 2 segundos".
#
# Tenia razon en lo que importa. Hasta ahora cada caja pedia /api/caja/senales
# cada 2 s: treinta peticiones por minuto, casi todas para que le contesten "no
# hay nada nuevo", y un cierre que llegaba justo despues de una vuelta se
# quedaba esperando hasta 2 s. Con veinte locales eso son 600 peticiones por
# minuto para nada.
#
# Aqui la caja pide UNA vez y la peticion SE QUEDA ESPERANDO hasta que algo
# cambie, y entonces contesta. Un cierre llega en ~0,2 s y, mientras no pasa
# nada, no hay trafico.
#
# `async def` a proposito: una peticion sync bloqueada se come un hilo del pool
# (son 40), asi que veinte cajas esperando lo agotarian y el telefono dejaria de
# responder. Esperando con `asyncio.sleep` no se ocupa ninguno.
#
# LA VERSION MIRA *QUE* DICEN LAS SEÑALES, NO A QUE HORA LO DIJERON.
#
# El primer intento uso los mtime, y medido en el servidor resulto inservible:
# los cuatro archivos se reescriben CADA SEGUNDO aunque las carreras cerradas
# sean las mismas, porque guardan la hora en que se vio cada cierre y esa hora
# se refresca en cada vuelta del lector. Con los mtime -y tambien con un hash
# del contenido- la version cambiaba cada segundo y la caja habria recibido
# sesenta respuestas por minuto con los archivos enteros: peor que antes.
#
# Asi que se compara el SENTIDO: que claves hay, no el numero que llevan
# pegado. Una carrera que cierra AÑADE una clave; una que caduca la QUITA; y
# volver a ver la misma cerrada no cambia nada, que es justo lo que se queria.
_ESPERA_MAX = 25.0          # luego se contesta igual, para que no caduque la conexion
_ESPERA_PASO = 0.1          # lo que se tarda en notar un cambio (antes 0,2 s)
# La version se calcula UNA vez por tic y la comparten todas las cajas que estan
# esperando: si cada una leyera los cinco archivos cada 0,2 s, con veinte
# locales serian quinientas lecturas por segundo para no enterarse de nada.
_version_cache = {"ts": 0.0, "v": ""}


def _sentido_de(dato):
    """Lo que un archivo de señales SIGNIFICA, sin sus horas.

    · la clave `ts` se tira: es cuando se escribio el archivo, no que dice.
    · un valor numerico se sustituye por 1: en estos archivos los numeros son
      siempre la hora en que se vio algo, y lo que importa es que la clave este.
    · las listas se ordenan: el orden en que el lector recogio las pistas no es
      informacion, y si cambiara se veria como un cambio que no lo es.
    """
    if isinstance(dato, dict):
        fuera = {}
        for k, v in dato.items():
            if k == "ts":
                continue
            fuera[k] = 1 if isinstance(v, (int, float)) and not isinstance(v, bool) \
                else _sentido_de(v)
        return {k: fuera[k] for k in sorted(fuera, key=str)}
    if isinstance(dato, list):
        simples = [x for x in dato if not isinstance(x, (dict, list))]
        if len(simples) == len(dato):
            return sorted(simples, key=str)
        return [_sentido_de(x) for x in dato]
    return dato


def _version_de_senales() -> str:
    import hashlib
    import time as _t
    ahora = _t.time()
    if _version_cache["v"] and ahora - _version_cache["ts"] < _ESPERA_PASO:
        return _version_cache["v"]
    partes = []
    base = os.path.dirname(core.DB_PATH)
    for nombre in _SENALES:
        try:
            with open(os.path.join(base, nombre), encoding="utf-8") as f:
                partes.append("%s:%s" % (nombre, json.dumps(
                    _sentido_de(json.load(f)), sort_keys=True, ensure_ascii=False)))
        except Exception:
            partes.append("%s:-" % nombre)
    v = hashlib.md5("|".join(partes).encode("utf-8")).hexdigest()
    _version_cache.update(ts=ahora, v=v)
    return v


def _ts_de_veredictos() -> float:
    try:
        with open(os.path.join(os.path.dirname(core.DB_PATH), "veredictos.json"),
                  encoding="utf-8") as f:
            return float((json.load(f) or {}).get("ts") or 0)
    except Exception:
        return 0.0


@app.get("/api/caja/senales/esperar")
async def senales_esperando(desde: str = "", authorization: str = Header(default="")):
    """Contesta en cuanto cambie alguna señal, o a los 25 s si no cambia nada.

    `desde` es la version que la caja ya tiene. Si manda una distinta a la de
    ahora -o no manda ninguna-, se le contesta de una: puede que se haya
    perdido un cambio mientras no estaba conectada.
    """
    import asyncio
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    ahora_v = _version_de_senales()
    espera = 0.0
    while desde and desde == ahora_v and espera < _ESPERA_MAX:
        await asyncio.sleep(_ESPERA_PASO)
        espera += _ESPERA_PASO
        ahora_v = _version_de_senales()
    cambio = (not desde) or desde != ahora_v
    if cambio and desde and espera > 0:
        # LA DECISION VA EN EL MISMO PAQUETE. Cuando cambia el archivo de Stake,
        # el servidor tarda unas centesimas en escribir su decision de cierre; si
        # se contesta antes, la caja recibe el "Closed" sin la decision y tiene
        # que esperar otra vuelta (Finger Lakes 5, 18 nov 2026: medio segundo).
        await asyncio.sleep(0.15)
        ahora_v = _version_de_senales()
    if not cambio:
        # Nada nuevo en 25 s: se contesta sin los archivos, que es una respuesta
        # de nada en vez de medio mega. La caja vuelve a esperar. Va igual la
        # hora de la ultima decision publicada: sin cambios no baja el archivo, y
        # la caja tiene que saber que lo que ya tiene sigue siendo lo de ahora.
        return {"ok": True, "version": ahora_v, "cambio": False,
                "ahora": __import__("time").time(),
                "veredictos_ts": _ts_de_veredictos()}
    respuesta = dict(senales_para_la_caja(authorization))
    respuesta["version"] = ahora_v
    respuesta["cambio"] = True
    return respuesta


# LA PAGINA DE LAS FUENTES: verlas todas, y arreglar la que necesite una persona.
#
# Danny (30 oct 2026): "creo deberia existir un controlador fisico que me permita
# solucionar ese problema"... "no le pongas arreglar stake, es decir no incluyas
# el nombre stake sino fuentes y debe servir para arreglar todas las fuentes, no
# solo stake".
#
# QUE PROBLEMA RESUELVE. Una de las fuentes lee con un navegador de verdad en el
# servidor, y cuando la pagina le pone un Cloudflare o le pide entrar, el lector
# NO puede pasarlo: se queda esperando a una persona y lo reintenta cada media
# hora. El servidor no tiene monitor, asi que hasta hoy la unica forma de tocar
# ese navegador era montar un tunel y un visor VNC a mano -Danny, con razon: "no
# entiendo nada"-. Esta pagina es ese monitor, en el navegador.
#
# SIRVE PARA TODAS, no solo para la que se cayo hoy: pinta `estado_fuentes()`
# entero -las que leen, la cartelera, los respaldos, el disco- y ofrece la
# pantalla solo cuando alguna la necesita de verdad.
#
# QUIEN PUEDE ENTRAR. Nada de esto comprueba claves: la puerta la guarda Caddy
# con su propia contraseña antes de llegar aqui. Se hace asi a proposito, porque
# quien necesita esta pagina es justo quien NO puede entrar al programa -si una
# fuente esta caida puede que el programa tampoco responda-, y porque una
# contraseña inventada por mi seria una contraseña que Danny no eligio.
_FUENTES_HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fuentes</title>
<style>
 :root{--fondo:#0F172A;--panel:#1E293B;--borde:#334155;--txt:#E2E8F0;
       --txt2:#94A3B8;--ok:#4ADE80;--aviso:#FBBF24;--mal:#F87171}
 *{box-sizing:border-box}
 body{margin:0;background:var(--fondo);color:var(--txt);
      font:15px/1.5 "Segoe UI",system-ui,sans-serif}
 header{background:#1E3A8A;padding:14px 16px;font-size:18px;font-weight:600}
 main{padding:16px;max-width:860px;margin:0 auto}
 .f{background:var(--panel);border:1px solid var(--borde);border-radius:12px;
    padding:12px 14px;margin-bottom:10px}
 .f h2{margin:0 0 2px;font-size:16px;display:flex;align-items:center;gap:8px}
 .p{width:10px;height:10px;border-radius:50%;flex:0 0 auto}
 .ok .p{background:var(--ok)} .aviso .p{background:var(--aviso)}
 .caido .p{background:var(--mal)} .na .p{background:var(--txt2)}
 .ok h2{color:var(--ok)} .aviso h2{color:var(--aviso)} .caido h2{color:var(--mal)}
 .q{color:var(--txt2);font-size:13px;margin:0}
 .d{margin:6px 0 0}
 .x{margin:8px 0 0;color:var(--aviso);font-size:14px}
 a.btn{display:inline-block;margin-top:10px;background:#0D9488;color:#fff;
       text-decoration:none;padding:10px 16px;border-radius:10px;font-weight:600}
 .nota{color:var(--txt2);font-size:13px;margin-top:18px}
 .recarga{float:right;font-size:13px;font-weight:400;opacity:.8}
</style></head><body>
<header>Fuentes del servidor<span class="recarga">se actualiza sola</span></header>
<main id="m">Cargando…</main>
<script>
const M = document.getElementById("m");
function pinta(d){
  const fs = d.fuentes || [];
  let h = "";
  for (const f of fs){
    const e = f.estado || "na";
    h += '<div class="f '+e+'"><h2><span class="p"></span>'+esc(f.nombre||f.clave)+'</h2>'
       + '<p class="q">'+esc(f.que_hace||"")+'</p>'
       + '<p class="d">'+esc(f.detalle||"")+'</p>'
       + (f.extra ? '<p class="x">'+esc(f.extra)+'</p>' : "")
       + (f.pantalla ? '<a class="btn" href="/fuentes/pantalla/vnc.html'
                       // EL `path` DE noVNC ES DESDE LA RAIZ, no relativo a
                       // vnc.html: su ui.js hace `url += '/' + path` sobre
                       // wss://host. Con "websockify" a secas pedia
                       // /websockify, que no existe -y el puente registraba
                       // "404, File not found"-. Con el prefijo completo,
                       // Caddy lo quita (handle_path) y llega como /websockify.
                       + '?autoconnect=1&resize=scale'
                       + '&path=fuentes/pantalla/websockify">'
                       + 'Abrir la pantalla de esta fuente</a>' : "")
       + '</div>';
  }
  h += '<p class="nota">Si una fuente pide entrar o pasar una verificación, abre su '
     + 'pantalla y hazlo ahí mismo: el lector lo nota solo y sigue por su cuenta. '
     + 'Las demás fuentes siguen trabajando mientras tanto.</p>'
     + '<p class="nota"><a href="/fuentes/salir" style="color:#94A3B8">Cerrar sesión</a></p>';
  M.innerHTML = h;
}
function esc(t){const d=document.createElement("div");d.textContent=t==null?"":t;
  return d.innerHTML}
async function cargar(){
  try{
    const r = await fetch("/fuentes/estado", {cache:"no-store"});
    pinta(await r.json());
  }catch(e){ M.textContent = "No se pudo leer el estado: " + e.message; }
}
cargar(); setInterval(cargar, 5000);
</script></body></html>"""


# LA PUERTA: EL MISMO USUARIO Y CLAVE DEL SUPERADMIN.
#
# Danny (30 oct 2026): "el usuario y clave para entrar a arreglar ahi debe ser la
# misma de SUPERADMIN".
#
# Antes esto iba a ir con una contraseña aparte en Caddy. Esta es mejor y no solo
# por comodidad: una credencial mas es una credencial mas que olvidar, que anotar
# en un papel, y que nadie cambia cuando hace falta. Con la del Superadmin, el
# dia que la cambie cambia tambien esta puerta, sin acordarse de nada.
#
# COMO SE GUARDA QUE YA ENTRO: un JWT firmado con la misma SECRET_KEY del resto
# del servidor, en una cookie. No se guarda la clave en ningun sitio, y la cookie
# se puede caducar sola. `Secure` y `HttpOnly` porque viaja por HTTPS y ningun
# JavaScript tiene nada que hacer con ella; `SameSite=Lax` para que el enlace de
# Telegram funcione al abrirlo.
#
# LA PANTALLA (el VNC) la guarda Caddy con `forward_auth` contra
# /fuentes/autorizado: un WebSocket no pasa por este codigo, asi que la puerta
# tiene que estar delante. Sin eso, la direccion de la pantalla seria publica.
_FUENTES_COOKIE = "fuentes"
_FUENTES_HORAS = 8


def _fuentes_vale(request) -> bool:
    """True si esta peticion ya entro como Superadmin y no ha caducado."""
    tk = request.cookies.get(_FUENTES_COOKIE) or ""
    if not tk:
        return False
    try:
        d = jwt.decode(tk, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return False
    return d.get("para") == "fuentes" and d.get("rol") == "superadmin"


_FUENTES_LOGIN = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fuentes</title>
<style>
 body{margin:0;background:#0F172A;color:#E2E8F0;display:flex;min-height:100vh;
      align-items:center;justify-content:center;
      font:15px/1.5 "Segoe UI",system-ui,sans-serif}
 form{background:#1E293B;border:1px solid #334155;border-radius:14px;
      padding:26px;width:min(380px,92vw)}
 h1{margin:0 0 4px;font-size:20px} p{color:#94A3B8;font-size:13px;margin:0 0 18px}
 label{display:block;margin:12px 0 4px;font-size:13px;color:#CBD5E1}
 input{width:100%;padding:11px;border-radius:9px;border:1px solid #334155;
       background:#0F172A;color:#E2E8F0;font-size:15px}
 button{width:100%;margin-top:18px;padding:12px;border:0;border-radius:10px;
        background:#1E3A8A;color:#fff;font-size:15px;font-weight:600;cursor:pointer}
 .mal{color:#F87171;margin-top:12px;font-size:14px;min-height:20px}
</style></head><body>
<form method="post" action="/fuentes/entrar">
  <h1>Fuentes del servidor</h1>
  <p>Entra con tu usuario y contrase&ntilde;a de SUPERADMIN, los mismos del programa.</p>
  <label>Usuario</label>
  <input name="usuario" autocomplete="username" autocapitalize="characters" autofocus>
  <label>Contrase&ntilde;a</label>
  <input name="clave" type="password" autocomplete="current-password">
  <button type="submit">Entrar</button>
  <div class="mal">__ERROR__</div>
</form></body></html>"""


@app.get("/fuentes", include_in_schema=False)
def pagina_fuentes(request: Request):
    from fastapi.responses import HTMLResponse
    if not _fuentes_vale(request):
        return HTMLResponse(_FUENTES_LOGIN.replace("__ERROR__", ""), status_code=401)
    return HTMLResponse(_FUENTES_HTML)


@app.post("/fuentes/entrar", include_in_schema=False)
def pagina_fuentes_entrar(request: Request, usuario: str = Form(""),
                          clave: str = Form("")):
    from fastapi.responses import HTMLResponse, RedirectResponse
    bien = False
    try:
        bien = ((usuario or "").strip().upper() == str(core.usuario_superadmin()).upper()
                and bool(core._verificar_password_superadmin(clave)))
    except Exception:
        bien = False
    if not bien:
        # NO se dice cual de los dos esta mal: decirlo regala la mitad.
        return HTMLResponse(
            _FUENTES_LOGIN.replace("__ERROR__", "Usuario o contrase&ntilde;a incorrectos."),
            status_code=401)
    tk = jwt.encode({"para": "fuentes", "rol": "superadmin",
                     "exp": datetime.now(timezone.utc) + timedelta(hours=_FUENTES_HORAS)},
                    SECRET_KEY, algorithm=ALGORITHM)
    r = RedirectResponse(url="/fuentes", status_code=303)
    r.set_cookie(_FUENTES_COOKIE, tk, max_age=_FUENTES_HORAS * 3600,
                 httponly=True, secure=True, samesite="lax", path="/fuentes")
    return r


@app.get("/fuentes/salir", include_in_schema=False)
def pagina_fuentes_salir():
    from fastapi.responses import RedirectResponse
    r = RedirectResponse(url="/fuentes", status_code=303)
    r.delete_cookie(_FUENTES_COOKIE, path="/fuentes")
    return r


# EL WEBSOCKET DE LA PANTALLA LO ATIENDE ESTE PROGRAMA, NO CADDY.
#
# Danny (30 oct 2026): "Dice failed to connect the server" y, tras arreglar la
# direccion, "Sale exactamente lo mismo que antes".
#
# MEDIDO, no supuesto. En el log del puente:
#     mi prueba directa a 127.0.0.1:6080  -> Path: '/websockify', conectando a 5900
#     la misma peticion por Caddy          -> code 404, message File not found
# O sea que al pasar por Caddy el puente YA NO VE un WebSocket: lo trata como una
# peticion de archivo. El `forward_auth` se come las cabeceras del upgrade.
#
# Se podia pelear con la configuracion de Caddy a ciegas. Es mejor esto: el
# WebSocket entra por el programa, que ya sabe si quien llama entro como
# Superadmin, y el programa habla con el VNC por TCP. Asi el candado vive en UN
# solo sitio -la misma cookie que guarda la pagina- y no depende de como trate
# Caddy un upgrade. Los archivos de noVNC siguen saliendo del puente: son
# javascript publico, no hay nada que proteger ahi.
_PANTALLA_VNC = ("127.0.0.1", 5900)


@app.websocket("/fuentes/pantalla/websockify")
async def pantalla_websocket(ws: WebSocket):
    import asyncio
    # LA MISMA PUERTA QUE LA PAGINA. `ws` trae sus cookies, asi que se reusa la
    # comprobacion tal cual: si no entro como Superadmin, se cierra con 1008
    # (violacion de politica) y no se abre ningun socket al VNC.
    if not _fuentes_vale(ws):
        await ws.close(code=1008)
        return
    # noVNC pide el subprotocolo "binary"; si no se le contesta con el mismo,
    # algunos navegadores cortan la conexion al instante.
    pedidos = (ws.headers.get("sec-websocket-protocol") or "")
    sub = "binary" if "binary" in pedidos else None
    await ws.accept(subprotocol=sub)
    try:
        lector, escritor = await asyncio.open_connection(*_PANTALLA_VNC)
    except Exception:
        await ws.close(code=1011)       # el VNC no esta: no es culpa de quien mira
        return

    async def del_navegador_al_vnc():
        while True:
            dato = await ws.receive_bytes()
            escritor.write(dato)
            await escritor.drain()

    async def del_vnc_al_navegador():
        while True:
            dato = await lector.read(65536)
            if not dato:
                break                   # el VNC cerro
            await ws.send_bytes(dato)

    # Las dos direcciones a la vez; cuando una termina -o falla- se corta todo.
    tareas = [asyncio.create_task(del_navegador_al_vnc()),
              asyncio.create_task(del_vnc_al_navegador())]
    try:
        await asyncio.wait(tareas, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tareas:
            t.cancel()
        try:
            escritor.close()
        except Exception:
            pass
        try:
            await ws.close()
        except Exception:
            pass


@app.get("/fuentes/autorizado", include_in_schema=False)
def pagina_fuentes_autorizado(request: Request):
    """Para el `forward_auth` de Caddy: 200 si puede ver la pantalla, 401 si no.

    Caddy pregunta aqui ANTES de dejar pasar el WebSocket del VNC, que no pasa
    por este programa. Devuelve un cuerpo vacio a proposito: lo unico que Caddy
    mira es el codigo.
    """
    from fastapi.responses import Response
    return Response(status_code=200 if _fuentes_vale(request) else 401)


@app.get("/fuentes/estado", include_in_schema=False)
def pagina_fuentes_estado(request: Request):
    """El estado de TODAS las fuentes, mas si alguna necesita una pantalla.

    `pantalla` se marca solo cuando de verdad hace falta una persona: una fuente
    que lee con navegador y esta caida. En las demas el boton no sale, porque
    abrir una pantalla no arregla un disco lleno ni una cartelera vacia.
    """
    if not _fuentes_vale(request):
        # El estado del servidor no es publico: dice que fuentes lee y como va.
        raise HTTPException(status_code=401, detail="hay que entrar")
    try:
        fuentes = core.estado_fuentes() or []
    except Exception as e:
        return {"ok": False, "fuentes": [], "error": repr(e)}
    # CUALES LEEN CON NAVEGADOR. Las demas son Python puro: no pueden quedarse
    # esperando a nadie, asi que ofrecerles una pantalla seria ofrecer humo.
    con_navegador = {"stake"}
    salida = []
    for f in fuentes:
        f = dict(f)
        f["pantalla"] = bool(f.get("clave") in con_navegador
                             and f.get("estado") == "caido")
        salida.append(f)
    return {"ok": True, "fuentes": salida}


# ── LOS RESULTADOS BAJAN A LA CAJA ──────────────────────────────────────────
#
# Danny (27 oct 2026): "siguen saliendo carreras como cerradas y no con el
# resultado por ejemplo en northfield park".
#
# El servidor TENIA los resultados (las 13 de Northfield, con su ganador) y la
# caja no: la caja los buscaba en SU base, con el id de carrera del servidor, y
# su base no tiene esa tabla llena -la llena el lector de resultados, que corre
# aca-. Su otra via era preguntarle a la fuente desde Colombia, que solo
# contesta desde Estados Unidos. Y no es solo el letrero: con la misma tabla se
# calcula el premio de un ticket al cobrarlo.
#
# Asi que la caja se copia la tabla tal cual (hoy y ayer, en hora de Colombia) y
# todo lo que ya la leia sigue igual. `firma` evita mandar lo mismo cada vez.
_resultados_cache = {"ts": 0.0, "respuesta": None}
_resultados_lock = threading.Lock()


@app.get("/api/caja/resultados")
def resultados_para_la_caja(firma: str = "", authorization: str = Header(default="")):
    import hashlib
    import sqlite3
    import time as _t
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    with _resultados_lock:
        ahora = _t.time()
        r = _resultados_cache["respuesta"]
        if not r or ahora - _resultados_cache["ts"] >= 5.0:
            hoy = core.ahora_colombia()
            dias = (hoy.strftime("%Y-%m-%d"), (hoy - timedelta(days=1)).strftime("%Y-%m-%d"))
            conn = sqlite3.connect(core.DB_PATH, timeout=15)
            try:
                crear = (conn.execute("SELECT sql FROM sqlite_master WHERE type='table' "
                                      "AND name='pagos_carrera'").fetchone() or [""])[0]
                cur = conn.execute(
                    "SELECT p.* FROM pagos_carrera p JOIN carreras c ON c.id = p.id_carrera "
                    "WHERE c.fecha IN (?, ?) ORDER BY p.id_carrera", dias)
                columnas = [d[0] for d in cur.description]
                filas = [list(f) for f in cur.fetchall()]
            finally:
                conn.close()
            f = hashlib.sha1(json.dumps(filas, default=str).encode("utf-8")).hexdigest()
            r = {"ok": True, "firma": f, "crear": crear, "columnas": columnas, "filas": filas}
            _resultados_cache.update(ts=ahora, respuesta=r)
        if firma and firma == r["firma"]:
            return {"ok": True, "firma": r["firma"], "igual": True}
        return r


@app.get("/api/caja/hipodromos")
def hipodromos_para_la_caja(authorization: str = Header(default="")):
    """El CATALOGO de hipodromos, todos, no solo los de hoy: con el se eligen en
    el escritorio cuales se activan en el año."""
    import sqlite3
    if not _token_central_ok(authorization):
        try:
            _leer_token(authorization)          # o la sesion de una persona
        except HTTPException:
            raise HTTPException(status_code=401, detail="token del servidor central invalido")
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        filas = conn.execute("SELECT codigo, nombre, pais FROM hipodromos "
                             "WHERE codigo IS NOT NULL AND codigo <> '' ORDER BY nombre").fetchall()
    finally:
        conn.close()
    tipos = core.tipos_de_hipodromo()      # galope / trote / mixto (ver ahi)
    return {"ok": True, "hipodromos": [{"codigo": c, "nombre": n, "pais": p,
                                        "tipo": tipos.get(c, "")} for c, n, p in filas]}


@app.get("/api/caja/salud")
def salud_para_la_caja(authorization: str = Header(default="")):
    """El estado de las fuentes VISTO DESDE AQUI, que es donde corren. La
    computadora lo pide para su ventana de salud (ver core.estado_fuentes)."""
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    return {"ok": True, "fuentes": core.estado_fuentes()}


@app.get("/api/caja/copia")
def copia_para_la_caja(cliente_id: Optional[int] = None, authorization: str = Header(default="")):
    """El cliente, sus locales, sus cajeros y sus codigos, para que la caja los
    tenga al dia. Antes solo se copiaban al activarla: un cajero creado despues
    -desde el telefono, o desde otro computador- no podia entrar a vender."""
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    # Sin cliente_id se toma el de la llave de la caja (la caja que recien abre
    # todavia no sabe de quien es: lo sabe el servidor).
    cliente_id = (_caja_de(authorization) if cliente_id is None
                  else _exigir_caja_de(authorization, cliente_id))
    copia = _copia_del_cliente(cliente_id)
    # La caja no necesita pagos ni solicitudes; los cajeros SI con su clave
    # (cifrada), que es con lo que entran a vender.
    copia.pop("pagos", None)
    copia.pop("solicitudes", None)
    return {"ok": True, "copia": copia}


@app.get("/api/caja/ordenes")
def ordenes_de_la_caja(cliente_id: int, authorization: str = Header(default="")):
    """Lo que la caja tiene que aplicar a sus tickets."""
    import sqlite3
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    _exigir_caja_de(authorization, cliente_id)
    desde = (datetime.now() - timedelta(days=_ORDENES_DIAS)).isoformat(timespec="seconds")
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        _init_ordenes(conn)
        filas = conn.execute(
            "SELECT id, codigo, accion, datos FROM ordenes_caja "
            "WHERE cliente_id=? AND aplicado IS NULL AND creado >= ? ORDER BY id",
            (cliente_id, desde)).fetchall()
    finally:
        conn.close()
    return {"ok": True, "ordenes": [
        {"id": i, "codigo": c, "accion": a, "datos": json.loads(d or "{}")}
        for i, c, a, d in filas]}


@app.post("/api/caja/ordenes/aplicadas")
def ordenes_aplicadas(datos: dict, authorization: str = Header(default="")):
    """La caja avisa que ya aplico esas ordenes."""
    import sqlite3
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    _exigir_caja_de(authorization, datos.get("cliente_id"))
    ids = [int(i) for i in (datos.get("ids") or []) if str(i).isdigit()]
    cid = datos.get("cliente_id")
    if not ids or cid in (None, ""):
        return {"ok": True, "n": 0}
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        _init_ordenes(conn)
        cur = conn.execute(
            "UPDATE ordenes_caja SET aplicado=? WHERE cliente_id=? AND aplicado IS NULL "
            "AND id IN (%s)" % ",".join("?" * len(ids)),
            [datetime.now().isoformat(timespec="seconds"), int(cid)] + ids)
        conn.commit()
        return {"ok": True, "n": cur.rowcount}
    finally:
        conn.close()


def _alcance_del_cliente(cliente_id):
    """Los sufijos de clave que son de este cliente: sus locales y el "c<id>"."""
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        locales = [r[0] for r in conn.execute(
            "SELECT id FROM locales WHERE cliente_id=?", (int(cliente_id),))]
    finally:
        conn.close()
    return {"|%d" % int(l) for l in locales} | {"|c%d" % int(cliente_id)}


def _es_del_cliente(clave, sufijos) -> bool:
    return "|" in clave and ("|" + clave.rsplit("|", 1)[1]) in sufijos


@app.get("/api/caja/cierres")
def cierres_para_la_caja(cliente_id: Optional[int] = None,
                         authorization: str = Header(default="")):
    """Los cierres y suspensiones que le tocan a las cajas de este cliente.

    Los globales (Admin/Superadmin, y las suspensiones que mandan las fuentes)
    van a todos. Los de un local o de "todos mis locales" van solo a ese cliente:
    es justo lo que separa una decision del dueño de la de otro.
    """
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    # EL NEGOCIO SALE DE LA LLAVE, no de lo que diga quien llama.
    #
    # Antes era obligatorio mandarlo y tenia que coincidir con la llave, o 403.
    # En el PC de Danny eso fallaba de verdad: cada vez que entra un cajero de
    # OTRO negocio, el PC recibe una llave nueva de ese negocio y la anterior
    # queda anulada (ver la tabla llaves_caja). Si el barrido seguia diciendo el
    # cliente de la sesion anterior, el servidor contestaba «Esa llave no es de
    # ese negocio» y la caja se quedaba sin bajar los cierres: por eso lo que
    # suspendia desde el telefono no le llegaba a sus cajeros. En errores.log,
    # 29 oct 2026 00:39: 403 Forbidden subiendo Y bajando.
    #
    # Es el mismo patron que ya usa /api/caja/copia unas lineas arriba. Si lo
    # mandan, se sigue exigiendo que cuadre.
    cliente_id = (_caja_de(authorization) if cliente_id is None
                  else _exigir_caja_de(authorization, cliente_id))
    sufijos = _alcance_del_cliente(cliente_id)
    rec = core._cierre_reciente
    leer = core._leer_json_dict
    return {
        "ok": True,
        "cierres": {k: v for k, v in leer(core._CIERRES_MANUALES_PATH).items() if rec(v)},
        "suspendidas": {k: v for k, v in leer(core._SUSP_ARCHIVO).items()
                        if rec(v, core._STAKE_TTL / 86400.0)},
        "cierres_locales": {k: v for k, v in leer(core._CIERRES_LOCALES_PATH).items()
                            if rec(v) and _es_del_cliente(k, sufijos)},
        "suspendidas_locales": {k: v for k, v in leer(core._SUSPENDIDAS_LOCALES_PATH).items()
                                if rec(v) and _es_del_cliente(k, sufijos)},
        # LAS REAPERTURAS VAN CON LA MISMA REGLA QUE LOS CIERRES: las globales a
        # todos, las de un local o de "todos mis locales" solo a ese cliente. Si
        # una reapertura global no llegara, la carrera seguiria cerrada en las
        # cajas aunque el Superadmin la hubiera vuelto a abrir.
        "reaperturas": {k: v for k, v in leer(core._REAPERTURAS_PATH).items()
                        if rec(v) and (_es_del_cliente(k, sufijos)
                                       or "|" not in k)},
    }


class AlertaDeCajaIn(BaseModel):
    tipo: str
    titulo: str
    detalle: str = ""
    referencia: str = ""


# EL AVISO QUE MANDA UNA CAJA: abrir el turno, cerrar la caja.
#
# Esos dos avisos los produce la CAJA, que no tiene sesion de usuario sino su
# llave propia, asi que no puede usar /api/escritorio/*. Y hasta ahora no
# guardaba nada: iban solo a Telegram, asi que en la bandeja del dueño no habia
# ni rastro de ellos (Danny, 29 oct 2026).
#
# EL NEGOCIO LO DICE LA LLAVE, no el pedido: con `_caja_de` una caja solo puede
# dejarle avisos a SU dueño. Si lo dijera el cuerpo del mensaje, cualquier caja
# podria llenarle la bandeja a otro negocio.
@app.post("/api/caja/alerta")
def alerta_desde_la_caja(datos: AlertaDeCajaIn, authorization: str = Header(default="")):
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    cid = _caja_de(authorization)
    if not cid:
        raise HTTPException(status_code=403, detail="esa llave no es de ninguna caja")
    aid = core.crear_alerta(cid, datos.tipo, datos.titulo, datos.detalle,
                            datos.referencia)
    return {"ok": True, "id": aid}


@app.post("/api/caja/cierres")
def cierres_desde_la_caja(datos: dict, authorization: str = Header(default="")):
    """Los cierres que hizo el dueño en un computador, para el resto de sus cajas
    y para el telefono.

    Solo se aceptan los de SU cliente. Los globales no: la llave es la misma en
    todas las cajas, y con ella cualquiera podria cerrarle las carreras a todo el
    sistema. Un cierre global se hace desde el telefono del Admin o el Superadmin.
    """
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    # Igual que el GET: sin cliente_id, el de la llave.
    cid = datos.get("cliente_id")
    cid = (_caja_de(authorization) if cid in (None, "")
           else _exigir_caja_de(authorization, cid))
    sufijos = _alcance_del_cliente(cid)
    n = 0
    for campo, ruta, cache in (
            ("cierres_locales", core._CIERRES_LOCALES_PATH, core._cierres_locales_cache),
            ("suspendidas_locales", core._SUSPENDIDAS_LOCALES_PATH, core._susp_locales_cache),
            # Las reaperturas de SU cliente. Las globales no se aceptan por aqui,
            # por lo mismo que los cierres: la llave es la misma en todas las
            # cajas y con ella cualquiera reabriria carreras de todo el sistema.
            # Una reapertura global se hace desde el telefono del Admin o el
            # Superadmin, con su sesion.
            ("reaperturas", core._REAPERTURAS_PATH, core._reaperturas_cache)):
        entradas = {k: v for k, v in (datos.get(campo) or {}).items()
                    if isinstance(k, str) and _es_del_cliente(k, sufijos)
                    and core._cierre_reciente(v)}
        agregadas = core._fundir_en_archivo(ruta, entradas)
        if agregadas:
            cache["mtime"] = None
        n += agregadas
    return {"ok": True, "n": n}


# ── El ESCRITORIO trabaja contra este servidor ─────────────────────────────────
#
# Danny (26 oct 2026): "Los tickets deben guardarse en el servidor para poder
# verlos en todos lados no? Ese es todo el punto de tenerlo ahi".
#
# QUE ESTABA ROTO. Crear clientes, locales y cajeros solo se puede desde la
# computadora (el telefono lo tiene cerrado a proposito, ver
# SOLO_DESDE_LA_COMPUTADORA), y la computadora lo escribia en SU PROPIA BASE.
# Un cliente creado por el Superadmin en su PC no existia en el servidor: su
# codigo de activacion decia "invalido" en cualquier otro computador. Y un local
# que el dueño creaba en su caja no lo conocia el servidor, que suma la deuda
# local por local: los tickets de ese local no se le habrian cobrado nunca.
#
# COMO VA AHORA. La computadora le pide al servidor que lo haga, con las MISMAS
# funciones del nucleo, y guarda la copia que el servidor le devuelve, con los
# mismos numeros. Una sola numeracion y una sola verdad.
#
# El telefono sigue sin poder crear: eso es una decision de PANTALLAS (que el
# telefono sea para mirar), no de seguridad, porque quien entra aca es la misma
# persona con los mismos permisos. Los permisos SI se comprueban aca: el
# Superadmin todo; un Admin, solo los clientes de su cartera; un dueño, solo lo
# suyo y solo sus datos de contacto y su clave.

_RESERVADOS = ("SUPERADMIN", "DUEÑO")
_CAMPOS_DEL_DUENO = {"usuario", "password", "contacto", "telefono", "email"}


class EscritorioIn(BaseModel):
    args: list = []
    kwargs: dict = {}


def _puede_tocar_cliente(u: dict, cid) -> None:
    rol = u.get("rol")
    if rol == "superadmin":
        if core._mundo() and int(cid) not in {c["id"] for c in core.listar_clientes()}:
            raise HTTPException(403, "Ese cliente no es tuyo.")
        return
    if rol == "admin":
        _cliente_en_cartera_admin(u["admin_id"], int(cid))
        return
    if rol == "dueño" and int(u.get("cliente_id") or 0) == int(cid):
        return
    raise HTTPException(403, "Ese cliente no es tuyo.")


def _copia_del_cliente(cid) -> dict:
    """Todo lo que la computadora necesita guardar de ese cliente, tal cual."""
    import sqlite3
    # `solicitudes` nace la primera vez que alguien pide algo: en una base nueva
    # no existe todavia, y sin esto la copia reventaba (error 500) al crear el
    # primer cliente.
    core._init_solicitudes_tabla()
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        cli = [dict(r) for r in conn.execute("SELECT * FROM clientes WHERE id=?", (cid,))]
        for c in cli:
            c.pop("password", None)     # la clave no viaja (ver _guardar_lo_que_mando_el_central)
        return {
            "clientes": cli,
            "locales": [dict(r) for r in conn.execute(
                "SELECT * FROM locales WHERE cliente_id=?", (cid,))],
            "cajeros": [dict(r) for r in conn.execute(
                "SELECT * FROM cajeros WHERE cliente_id=?", (cid,))],
            "codigos_activacion": [dict(r) for r in conn.execute(
                "SELECT * FROM codigos_activacion WHERE cliente_id=?", (cid,))],
            "pagos": [dict(r) for r in conn.execute(
                "SELECT * FROM pagos WHERE cliente_id=?", (cid,))],
            "solicitudes": [dict(r) for r in conn.execute(
                "SELECT * FROM solicitudes WHERE cliente_id=?", (cid,))],
            # Sus ajustes: los de cada local (L<id>|...) y los generales. La caja
            # los necesita para vender como dijo el dueño.
            "negocio_config": [dict(r) for r in conn.execute(
                "SELECT * FROM negocio_config WHERE cliente_id=?", (cid,))
                if not _clave_secreta(r["clave"])],
        }
    finally:
        conn.close()


@app.post("/api/escritorio/crear_cliente")
def esc_crear_cliente(d: EscritorioIn, u: dict = Depends(solo_staff)):
    usuario = str((d.args[0] if d.args else d.kwargs.get("usuario")) or "").strip()
    if usuario.upper() in _RESERVADOS:
        raise HTTPException(400, "Ese usuario está reservado.")
    try:
        cid = core.crear_cliente(*d.args, **d.kwargs)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    if cid and u.get("rol") == "admin":
        # Igual que /api/admin/clientes: el cliente de un Admin queda en su
        # cartera y con el % ya pactado.
        core.asignar_cliente_a_admin(cid, u["admin_id"])
        core.actualizar_cliente(cid, pct_fijado=1)
    return {"ok": True, "resultado": cid, "copia": _copia_del_cliente(cid) if cid else None}


@app.post("/api/escritorio/crear_local")
def esc_crear_local(d: EscritorioIn, u: dict = Depends(usuario_actual)):
    cid = d.args[0] if d.args else d.kwargs.get("cliente_id")
    _puede_tocar_cliente(u, cid)
    try:
        lid = core.crear_local(*d.args, **d.kwargs)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "resultado": lid, "copia": _copia_del_cliente(cid)}


# LOS AVISOS DEL DUEÑO SE GUARDAN EN EL SERVIDOR.
#
# Danny (29 oct 2026): "el cierre o el aviso de abrir una caja llega
# correctamente a Telegram pero en los avisos en la version de escritorio del
# dueño no llega nada, no llega ninguno".
#
# El motor de alertas del panel del dueño (_chequear_alertas) escribia con
# `core.crear_alerta` en la base que ese panel esta leyendo -y cuando hay
# servidor, esa base es el ESPEJO-. El espejo se vacia y se rellena con lo del
# servidor cada 15 segundos (`DELETE FROM alertas` y a rellenar), asi que todo
# aviso que naciera ahi se evaporaba antes de que nadie lo viera. Por eso no
# llegaba NINGUNO, no solo los de caja.
#
# Naciendo aqui, el aviso es de todos los dispositivos de ese dueño y sobrevive
# a cualquier vuelta del espejo.
@app.post("/api/escritorio/crear_alerta")
def esc_crear_alerta(d: EscritorioIn, u: dict = Depends(usuario_actual)):
    cid = d.args[0] if d.args else d.kwargs.get("cliente_id")
    _puede_tocar_cliente(u, cid)
    aid = core.crear_alerta(*d.args, **d.kwargs)
    return {"ok": True, "resultado": aid}


@app.post("/api/escritorio/crear_cajero")
def esc_crear_cajero(d: EscritorioIn, u: dict = Depends(usuario_actual)):
    cid = d.args[0] if d.args else d.kwargs.get("cliente_id")
    _puede_tocar_cliente(u, cid)
    login, motivo = core.crear_cajero(*d.args, **d.kwargs)
    return {"ok": True, "resultado": [login, motivo], "copia": _copia_del_cliente(cid)}


@app.post("/api/escritorio/asignar_cliente_a_admin")
def esc_asignar_cliente(d: EscritorioIn, u: dict = Depends(solo_staff)):
    cid, aid = (list(d.args) + [None, None])[:2]
    if u.get("rol") == "admin" and int(aid or 0) != int(u["admin_id"]):
        raise HTTPException(403, "Un Admin solo puede quedarse él con un cliente.")
    _puede_tocar_cliente(u, cid)
    return {"ok": True, "resultado": core.asignar_cliente_a_admin(cid, aid),
            "copia": _copia_del_cliente(cid)}


@app.post("/api/escritorio/actualizar_cliente")
def esc_actualizar_cliente(d: EscritorioIn, u: dict = Depends(usuario_actual)):
    cid = d.args[0] if d.args else d.kwargs.pop("cliente_id", None)
    campos = dict(d.kwargs)
    _puede_tocar_cliente(u, cid)
    rol = u.get("rol")
    if rol == "dueño" and set(campos) - _CAMPOS_DEL_DUENO:
        raise HTTPException(403, "Eso lo cambia tu proveedor, no tú.")
    if rol == "admin" and "porcentaje" in campos:
        cli = next((c for c in core.listar_clientes() if c["id"] == int(cid)), {}) or {}
        if cli.get("pct_fijado"):
            raise HTTPException(403, "El % de este cliente ya quedó pactado.")
    if str(campos.get("usuario") or "").strip().upper() in _RESERVADOS:
        raise HTTPException(400, "Ese usuario está reservado.")
    ok, motivo = core.actualizar_cliente(cid, **campos)
    return {"ok": True, "resultado": [ok, motivo], "copia": _copia_del_cliente(cid)}


@app.post("/api/escritorio/crear_vendedor")
def esc_crear_vendedor(d: EscritorioIn, u: dict = Depends(solo_superadmin)):
    """Un Admin nuevo. Solo el Superadmin los crea, igual que en su pantalla."""
    import sqlite3
    usuario = str((d.args[0] if d.args else "") or "").strip()
    if usuario.upper() in _RESERVADOS:
        raise HTTPException(400, "Ese usuario está reservado.")
    vid = core.crear_vendedor(*d.args, **d.kwargs)
    copia = None
    if vid:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            fila = conn.execute("SELECT * FROM vendedores WHERE id=?", (vid,)).fetchone()
        finally:
            conn.close()
        copia = {"vendedores": [{k: fila[k] for k in fila.keys() if k != "password"}]}
    return {"ok": True, "resultado": vid, "copia": copia}


@app.get("/api/escritorio/equipo_cajero")
def esc_equipo_cajero(cliente_id: int, login: str, u: dict = Depends(usuario_actual)):
    """En que equipo esta abierta AHORA la caja de ese cajero: sus llaves
    vigentes (ver emitir_llave_caja: un cajero, un equipo). La ficha del cajero
    decia "En N equipo(s)" con un registro viejo de todos los equipos donde
    alguna vez entro (Danny, 3 nov 2026)."""
    import sqlite3
    _puede_tocar_cliente(u, cliente_id)
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        core._init_llaves_caja(conn)
        filas = conn.execute(
            "SELECT equipo, creada, ultimo_uso FROM llaves_caja WHERE cliente_id=? "
            "AND cajero=? AND COALESCE(anulada,'')='' ORDER BY creada DESC",
            (int(cliente_id), str(login))).fetchall()
    finally:
        conn.close()
    return {"ok": True, "equipos": [{"equipo": e or "", "desde": c or "", "ultimo_uso": x or ""}
                                    for e, c, x in filas]}


@app.get("/api/escritorio/copia")
def esc_copia(cliente_id: int, u: dict = Depends(usuario_actual)):
    _puede_tocar_cliente(u, cliente_id)
    return {"ok": True, "copia": _copia_del_cliente(cliente_id)}


# ── El ESPEJO: lo que los paneles de escritorio muestran, sale de aqui ────────
#
# Danny (26 oct 2026): "Los tickets deben guardarse en el servidor para poder
# verlos en todos lados". Los paneles del Dueño, el Admin y el Superadmin leen
# una base; hasta hoy era la del computador donde se abrian, que en un PC que no
# es caja no tiene ni un ticket. Aqui se les entrega una copia de lo que cada
# uno puede ver: las tablas chicas enteras, y de los tickets solo lo que cambio
# desde la ultima vez (cada cambio lleva numero, ver `tickets.cambio`).

# De a cuantos tickets. Las pruebas la achican para ver que las tandas empalman.
_TANDA_ESPEJO = int(os.environ.get("STABLETRACK_TANDA_ESPEJO") or 5000)


def _clientes_que_ve(u) -> Optional[list]:
    """Los ids de cliente que esta persona ve. None = todos (el Superadmin)."""
    rol = u.get("rol")
    if rol == "superadmin":
        if core._mundo() is None:
            return None
        return [c["id"] for c in core.listar_clientes()]
    if rol == "admin":
        return [c["id"] for c in core.clientes_visibles("admin", u["admin_id"])]
    if rol == "dueño":
        return [int(u["cliente_id"])]
    raise HTTPException(403, "Ese perfil no tiene panel.")


# EL CONTRASTE DEL ESPEJO: cuantos tickets hay de verdad y cuanto suman.
#
# Danny (29 oct 2026): "las deudas y lo que voy ganando sigue saliendo en 0".
# El espejo del escritorio se habia quedado sin tickets y el panel mostraba 0
# con total seguridad -el servidor los tenia bien-. Arreglada la causa de ESE
# fallo, queda el riesgo de siempre: una copia que no cuadra y nadie se entera.
#
# Con esto el escritorio puede preguntar "¿cuantos deberia tener?" y comparar
# con lo que tiene. Si no cuadra, se rehace la copia entera en vez de pintar un
# numero que no es.
#
# Es BARATO a proposito -dos COUNT/SUM por cliente, sin traer filas-, porque se
# pregunta cada vez que se baja el espejo.
@app.get("/api/escritorio/espejo/resumen")
def esc_espejo_resumen(u: dict = Depends(usuario_actual)):
    import sqlite3
    cids = _clientes_que_ve(u)
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        sql = ("SELECT cliente_id, COUNT(*) AS n, COALESCE(SUM(monto), 0) AS suma "
               "FROM tickets")
        args = []
        if cids is not None:
            if not cids:
                return {"ok": True, "por_cliente": {}}
            sql += " WHERE cliente_id IN (%s)" % ",".join("?" * len(cids))
            args = cids
        sql += " GROUP BY cliente_id"
        por = {str(r["cliente_id"]): {"n": r["n"], "suma": r["suma"]}
               for r in conn.execute(sql, args)}
    finally:
        conn.close()
    return {"ok": True, "por_cliente": por}


@app.get("/api/escritorio/espejo")
def esc_espejo(desde: int = 0, u: dict = Depends(usuario_actual)):
    import sqlite3
    cids = _clientes_que_ve(u)
    for _init in (core._init_solicitudes_tabla, core._init_alertas_tabla,
                  core._init_mensajes_soporte, core._init_entregas_tabla):
        try:
            _init()
        except Exception:
            pass
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    core._init_pct_historial(conn)
    conn.commit()

    def filas(sql, args=()):
        return [dict(r) for r in conn.execute(sql, args)]

    def del_cliente(tabla, col="cliente_id"):
        if cids is None:
            return filas("SELECT * FROM %s" % tabla)
        if not cids:
            return []
        return filas("SELECT * FROM %s WHERE %s IN (%s)" % (tabla, col, ",".join("?" * len(cids))),
                     cids)

    try:
        # UNA SOLA FOTO de la base para todo lo que sigue: si entre la consulta
        # de tickets y la de borrados entrara un cambio, el cursor podria pasar
        # por encima de el y el escritorio no lo bajaria nunca.
        conn.execute("BEGIN")
        tablas = {t: del_cliente(t) for t in
                  ("locales", "cajeros", "codigos_activacion", "pagos", "solicitudes",
                   "alertas", "mensajes_soporte", "cuadres_caja",
                   # desde cuando rige cada porcentaje (ver _anotar_cambio_pct):
                   # sin esto el escritorio cobraria todo con el de hoy
                   "porcentajes_historial")}
        tablas["clientes"] = del_cliente("clientes", "id")
        tablas["negocio_config"] = [f for f in del_cliente("negocio_config")
                                    if not _clave_secreta(f["clave"])]
        if u.get("rol") in ("superadmin", "admin"):
            # Las TASAS del dia (BCV y TRM), para ver en pesos, dolares o Bs.
            tablas["negocio_config"] += filas(
                "SELECT * FROM negocio_config WHERE cliente_id=0 AND clave IN "
                "('tasa_bcv', 'tasa_trm')") if (u.get("demo") or u.get("rol") == "admin") else []
        if u.get("rol") == "superadmin" and not u.get("demo"):
            # Lo del SISTEMA (cliente 0): el bot del equipo y sus chats. Solo el
            # Superadmin: su escritorio es el que avisa al equipo. (El demo no:
            # avisaria al equipo de verdad.)
            tablas["negocio_config"] += [f for f in filas(
                "SELECT * FROM negocio_config WHERE cliente_id=0")
                if not _clave_secreta(f["clave"])]
        if u.get("rol") == "superadmin":
            tablas["vendedores"] = filas("SELECT * FROM vendedores WHERE 1=1"
                                         + core._filtro_mundo())
            _ids_v = {v["id"] for v in tablas["vendedores"]}
            tablas["entregas_vendedor"] = [e for e in filas("SELECT * FROM entregas_vendedor")
                                           if e.get("vendedor_id") in _ids_v]
        elif u.get("rol") == "admin":
            aid = int(u["admin_id"])
            tablas["vendedores"] = filas("SELECT * FROM vendedores WHERE id=? OR admin_id=?",
                                         (aid, aid))
            ids_v = [v["id"] for v in tablas["vendedores"]]
            tablas["entregas_vendedor"] = (filas(
                "SELECT * FROM entregas_vendedor WHERE vendedor_id IN (%s)"
                % ",".join("?" * len(ids_v)), ids_v) if ids_v else [])
        # Las claves no viajan, ni las de los cajeros: el panel no las usa.
        for t in ("clientes", "vendedores", "cajeros"):
            for f in tablas.get(t) or []:
                f.pop("password", None)

        filtro, args = "", [int(desde)]
        if cids is not None:
            if not cids:
                filtro = " AND 0"
            else:
                filtro = " AND cliente_id IN (%s)" % ",".join("?" * len(cids))
                args += cids
        tickets = filas("SELECT * FROM tickets WHERE cambio > ?%s ORDER BY cambio LIMIT %d"
                        % (filtro, _TANDA_ESPEJO), args)
        hasta = tickets[-1]["cambio"] if tickets else int(desde)
        if u.get("rol") not in ("superadmin", "admin"):
            # Con que se decidio el resultado nombra la fuente, y un dueño no ve
            # de donde salen los datos. Su pantalla no la usa.
            for t in tickets:
                t.pop("prueba_resultado", None)
        mas = len(tickets) == _TANDA_ESPEJO
        # Los borrados hasta donde llega esta tanda, ni uno mas: si no, uno que
        # se borro DESPUES de la tanda se aplicaria antes de que llegue su alta.
        borrados = filas("SELECT cliente_id, codigo, cambio FROM tickets_borrados "
                         "WHERE cambio > ? AND cambio <= ?%s ORDER BY cambio" % filtro,
                         [int(desde), hasta if mas else 2 ** 62] + args[1:])
        if not mas:
            hasta = max([hasta] + [b["cambio"] for b in borrados])
        conn.rollback()             # era solo lectura
    finally:
        conn.close()
    return {"ok": True, "tablas": tablas, "tickets": tickets, "borrados": borrados,
            "hasta": hasta, "mas": mas}


@app.get("/api/escritorio/yo")
def esc_yo(u: dict = Depends(usuario_actual)):
    """Quien es el que entro, para que la computadora lo tenga en su base."""
    import sqlite3
    salida = {"ok": True, "rol": u.get("rol"), "cliente_id": u.get("cliente_id"),
              "admin_id": u.get("admin_id"), "admin": None}
    if u.get("rol") == "admin":
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            fila = conn.execute("SELECT * FROM vendedores WHERE id=?",
                                (u["admin_id"],)).fetchone()
        finally:
            conn.close()
        if fila:
            salida["admin"] = {k: fila[k] for k in fila.keys() if k != "password"}
    return salida


# ── Lo que mueve dinero o corta el servicio, desde el escritorio ──────────────
#
# Danny (26 oct 2026): "este computador no es una caja... las cajas y dueño
# deben funcionar desde el servidor".
#
# Deshabilitar a un cliente desde el escritorio solo cambiaba la base de ese
# computador: su caja seguia vendiendo. Y los pagos de comision -registrar,
# reportar, confirmar, rechazar- quedaban en el PC donde se hacian, asi que cada
# computador tenia su propia deuda para el mismo cliente.
#
# Una sola puerta para todas, porque es el mismo tubo: la funcion del nucleo, la
# regla de quien puede, y de que cliente hay que devolver la copia.

def _cliente_de_solicitud(sid):
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        r = conn.execute("SELECT cliente_id FROM solicitudes WHERE id=?", (int(sid),)).fetchone()
    finally:
        conn.close()
    if not r:
        raise HTTPException(404, "Esa solicitud ya no existe.")
    return r[0]


def _solo_staff_sobre(u, cid):
    if u.get("rol") not in ("superadmin", "admin"):
        raise HTTPException(403, "Eso lo hace tu proveedor, no tú.")
    _puede_tocar_cliente(u, cid)


def _copia_de_vendedor(vid):
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        filas = [dict(r) for r in conn.execute("SELECT * FROM vendedores WHERE id=?",
                                                (int(vid),))]
    finally:
        conn.close()
    for f in filas:
        f.pop("password", None)
    return {"vendedores": filas}


def _copia_de_entrega(entrega_id):
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        return {"entregas_vendedor": [dict(r) for r in conn.execute(
            "SELECT * FROM entregas_vendedor WHERE id=?", (int(entrega_id),))]}
    finally:
        conn.close()


def _staff_del_cliente_arg0(u, a):
    """Superadmin, o el Admin de su cartera, sobre el cliente que va primero."""
    _solo_staff_sobre(u, a[0])
    return a[0]


def _el_cliente_arg0(u, a):
    """Cualquiera a quien le toque ese cliente, incluido su dueño."""
    _puede_tocar_cliente(u, a[0])
    return a[0]


def _staff_de_la_solicitud(u, a):
    """La solicitud va primero; el permiso es sobre el cliente que la hizo."""
    cid = _cliente_de_solicitud(a[0])
    _solo_staff_sobre(u, cid)
    return cid


def _crear_solicitud_permiso(u, a):
    # crear_solicitud(tipo, cliente_id, referencia, detalle)
    _puede_tocar_cliente(u, a[1])
    return a[1]


def _solo_superadmin_permiso(u, a):
    if u.get("rol") != "superadmin":
        raise HTTPException(403, "Solo el Superadmin confirma una entrega.")
    return None


def _solo_staff_permiso(u, a):
    if u.get("rol") not in ("superadmin", "admin"):
        raise HTTPException(403, "Eso lo hace un Admin o el Superadmin.")
    return None


def _solo_superadmin_borra(u, a):
    # eliminar_ticket(codigo, cliente_id): exclusivo del Superadmin, igual que
    # en el telefono y en su pantalla.
    if u.get("rol") != "superadmin":
        raise HTTPException(403, "Eliminar un ticket es solo del Superadmin.")
    return a[1]


def _cerrar_global(carrera):
    """Cierre de respaldo para TODOS los clientes, como /api/staff/carrera."""
    core._cerrar_carrera_manual_local(carrera, None)
    return True


def _reabrir_global(carrera):
    """Deshace el cierre global de TODOS los clientes. Solo Admin/Superadmin.

    Danny (28 oct 2026): cerrar es reversible y tiene que poder volver a abrir
    una carrera que no ha arrancado. Esta es la contraparte de `_cerrar_global`.
    """
    core.reabrir_carrera(carrera)
    return True


def _suspender_pista_global(codigo, nombre, carreras):
    return core.suspender_pista_global(codigo, nombre, carreras)


def _cerrar_pista_global(codigo, nombre, carreras):
    return core.cerrar_pista_global(codigo, nombre, carreras)


def _suspender_global(carrera, hip_nombre, codigo):
    core._suspender_carrera_manual_local(carrera, hip_nombre, None, codigo or None)
    return True


def _marcar_ticket(cliente_id, codigo, campos):
    """Cobrar o anular desde el escritorio del dueño: lo mismo que hace su
    pantalla -marcarlo- y la orden para la caja que tiene el ticket.

    La orden se deja AUNQUE el ticket todavia no haya llegado aqui: cuando la
    caja lo suba, recibir_tickets le aplica lo ordenado (ver _ordenes_que_mandan).
    """
    campos = {k: (1 if v else 0) for k, v in (campos or {}).items()
              if k in ("cobrado", "anulado")}
    if not campos:
        raise core.DatosIncompletos("No dice qué hacer con el ticket.")
    t = next(iter(core.load_tickets(cliente_id, codigo=codigo)), None)
    if t:
        core.update_ticket_status(t["id"], anulado=campos.get("anulado"),
                                  cobrado=campos.get("cobrado"))
    # CON EL DIA DEL TICKET: una caja que todavia guarde un ticket VIEJO con el
    # mismo numero no lo confunde con este (ver _aplicar_ordenes_del_servidor).
    _orden_para_la_caja(cliente_id, codigo, "anular" if campos.get("anulado") else "cobrar",
                        dict(campos, fecha=(t or {}).get("fecha", "")))
    return bool(t)


def _eliminar_ticket(codigo, cliente_id):
    # SIN CLIENTE NO. El codigo se repite entre negocios, y eliminar_ticket_db
    # sin cliente_id borra ese codigo en TODOS.
    if cliente_id in (None, ""):
        raise core.DatosIncompletos("Falta de qué cliente es el ticket.")
    t = next(iter(core.load_tickets(cliente_id, codigo=codigo)), None)
    borrado = core.eliminar_ticket_db(codigo, cliente_id)
    # La orden va igual: si la caja todavia lo tiene, que lo borre; si lo vuelve
    # a mandar, no se guarda (ver _ordenes_que_mandan).
    _orden_para_la_caja(cliente_id, codigo, "eliminar", {"fecha": (t or {}).get("fecha", "")})
    return borrado


def _cliente_del_local(lid):
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        r = conn.execute("SELECT cliente_id FROM locales WHERE id=?", (int(lid),)).fetchone()
    finally:
        conn.close()
    if not r:
        raise HTTPException(404, "Ese local ya no existe.")
    return r[0]


def _staff_del_cliente_arg1(u, a):
    """eliminar_local_db(local_id, cliente_id): el cliente va segundo, y tiene
    que ser de verdad el dueño de ese local -si no, se borraria el de otro-."""
    if int(_cliente_del_local(a[0])) != int(a[1]):
        raise HTTPException(400, "Ese local no es de ese cliente.")
    _solo_staff_sobre(u, a[1])
    return a[1]


def _staff_del_local_arg0(u, a):
    cid = _cliente_del_local(a[0])
    _solo_staff_sobre(u, cid)
    return cid


# Lo que un dueño puede corregir de su local: lo mismo que su pantalla del
# telefono (LocalEditarIn). El porcentaje, el dia de cobro y si esta activo son
# de su proveedor.
_CAMPOS_LOCAL_DEL_DUENO = {"nombre", "encargado", "direccion", "ciudad", "pais", "telefono",
                           "email", "limite_cajeros"}


def _editar_local_permiso(u, a, k=None):
    cid = _cliente_del_local(a[0])
    _puede_tocar_cliente(u, cid)
    if u.get("rol") == "dueño" and set(k or {}) - _CAMPOS_LOCAL_DEL_DUENO:
        raise HTTPException(403, "Eso de tu local lo cambia tu proveedor.")
    return cid


_CAMPOS_ADMIN_DE_SI_MISMO = {"password", "nombre", "apellido", "email", "telefono", "pais"}


def _editar_admin_permiso(u, a, k=None):
    """El Superadmin edita a cualquiera; un Admin, solo sus propios datos."""
    if u.get("rol") == "superadmin":
        return None
    if (u.get("rol") == "admin" and int(a[0]) == int(u["admin_id"])
            and not set(k or {}) - _CAMPOS_ADMIN_DE_SI_MISMO):
        return None
    raise HTTPException(403, "Eso lo hace el Superadmin.")


def _solo_superadmin_admins(u, a):
    if u.get("rol") != "superadmin":
        raise HTTPException(403, "Eso lo hace el Superadmin.")
    return None


def _staff_borra_cliente(u, a):
    # Borrar PARA SIEMPRE: el Superadmin, o el Admin sobre su cartera (igual que
    # en su pantalla). No hay copia que devolver: ya no existe.
    _solo_staff_sobre(u, a[0])
    return None


def _clave_secreta(clave) -> bool:
    """Lo que nunca sale del servidor: el codigo para cambiar una clave y los
    vales para enlazar Telegram. Son llaves, no ajustes."""
    clave = str(clave or "")
    return (clave in ("reset_codigo", "clave_superadmin_demo")
            or clave.startswith("tg_pend_"))


# Los ajustes que un dueño cambia de su negocio y de sus locales -los mismos de
# su panel-. Lista de lo PERMITIDO a proposito: una clave nueva que alguien
# agregue queda cerrada hasta que se decida. Fuera quedan, por ejemplo, la
# ventana de la prueba gratis y el porcentaje de StableTrack: deciden si se le
# cobra.
_AJUSTES_DEL_DUENO = {
    # `comision_cajeros` y `comision_default` salieron de aqui el 28 oct 2026:
    # los cajeros ya no cobran comision por ticket, asi que el telefono tampoco
    # puede ponerla. `incentivo` SI se queda: es el extra al PREMIO del
    # apostador, otra cosa (ver `incentivo_pago`).
    "alertas_config", "alertas_tg_chat_id", "avisar_cuadre",
    "pool_limite", "pool_limite_carrera", "hipodromos",
    "horas_cobro", "incentivo", "incentivo_tipo", "limite_apuesta",
    "min_caballos_suspender",
    # Danny (9 nov 2026): "al darle guardar toda la configuracion lo que puse en
    # topes se borra". El tope de pago lo decide el dueño para su local y no
    # estaba en esta lista: el servidor lo rechazaba y el panel decia "Guardado".
    "tope_pago",
    # Venezuela: la tasa propia del dueño (vacia = la del BCV). Ver core.tasa_bs.
    "tasa_bs_manual",
}


def _neg_set_permiso(u, a):
    """neg_set(cliente_id, clave, valor)."""
    cid, clave = a[0], str(a[1] or "")
    if _clave_secreta(clave):
        raise HTTPException(403, "Eso no se cambia desde aqui.")
    if int(cid or 0) == 0:
        if u.get("rol") != "superadmin":
            raise HTTPException(403, "Eso es del sistema: lo cambia el Superadmin.")
        return None
    _puede_tocar_cliente(u, cid)
    if u.get("rol") == "dueño":
        base = clave
        if clave.startswith("L") and "|" in clave:
            # De un local: tiene que ser SUYO.
            lid, base = clave[1:].split("|", 1)
            if not lid.isdigit() or int(_cliente_del_local(lid)) != int(cid):
                raise HTTPException(403, "Ese local no es tuyo.")
        elif clave.startswith("tg_chat_local_"):
            base = "alertas_tg_chat_id"
        if base not in _AJUSTES_DEL_DUENO:
            raise HTTPException(403, "Ese ajuste lo cambia tu proveedor.")
    return cid


def _soporte_permiso(u, a):
    """crear_mensaje_soporte(cliente_id, de, texto): el dueño escribe como
    'dueno'; su proveedor, como 'soporte'. Nadie firma por el otro."""
    _puede_tocar_cliente(u, a[0])
    de = str(a[1] or "")
    if (u.get("rol") == "dueño") != (de == "dueno"):
        raise HTTPException(403, "Ese mensaje no lo puedes firmar tú.")
    return a[0]


def _aviso_permiso(u, a):
    """notificar_evento(evento, texto, cliente_id, detalle) desde el escritorio
    de quien entro. El dueño solo habla por SU negocio (se fuerza, no se le
    cree); un aviso sin cliente es del equipo y solo lo manda el staff."""
    while len(a) < 4:
        a.append(None if len(a) == 2 else "")
    if u.get("rol") == "dueño":
        a[2] = u.get("cliente_id")
    elif a[2] not in (None, ""):
        _puede_tocar_cliente(u, a[2])
    elif u.get("rol") not in ("superadmin", "admin"):
        raise HTTPException(403, "Ese aviso no lo puedes mandar tú.")
    return a[2]


def _codigo_local_permiso(u, a):
    """generar_codigo_local(local_id, ...): su proveedor, o el dueño de ese local
    (igual que en su telefono: puede regenerar el codigo de un local suyo)."""
    cid = _cliente_del_local(a[0])
    _puede_tocar_cliente(u, cid)
    return cid


# accion -> (funcion, quien puede: (u, args) -> cliente_id, que copia)
# La funcion es el NOMBRE de una del nucleo, o una de las de arriba.
_ACCIONES_ESCRITORIO = {
    # Los avisos del panel del escritorio, con la sesion de quien entro (no con
    # la llave de la caja de ese PC, que es de OTRO negocio si en el mismo
    # computador hay una caja): Danny, 28 oct 2026.
    "notificar_evento":          ("notificar_evento", _aviso_permiso, None),
    # El chat de soporte del dueño con su proveedor.
    "crear_mensaje_soporte":     ("crear_mensaje_soporte", _soporte_permiso, None),
    "borrar_mensajes_soporte":   ("borrar_mensajes_soporte", _el_cliente_arg0, None),
    # Los codigos de activacion y el limite de equipos.
    "generar_codigo_local":      ("generar_codigo_local", _codigo_local_permiso, "cliente"),
    "generar_codigo_cliente":    ("generar_codigo_cliente", _staff_del_cliente_arg0, "cliente"),
    "set_dispositivos_codigo":   ("set_dispositivos_codigo", _staff_del_cliente_arg0, "cliente"),
    # Los ajustes de cada negocio y de cada local.
    "neg_set":                   ("neg_set", _neg_set_permiso, "cliente"),
    # Borrar y editar: clientes, locales, cajeros y Admins.
    "eliminar_cliente_db":       ("eliminar_cliente_db", _staff_borra_cliente, None),
    "eliminar_local_db":         ("eliminar_local_db", _staff_del_cliente_arg1, "cliente"),
    "set_local_activo":          ("set_local_activo", _staff_del_local_arg0, "cliente"),
    "actualizar_local":          ("actualizar_local", _editar_local_permiso, "cliente"),
    "editar_cajero":             ("editar_cajero", _el_cliente_arg0, "cliente"),
    "eliminar_cajero_db":        ("eliminar_cajero_db", _el_cliente_arg0, "cliente"),
    "actualizar_vendedor":       ("actualizar_vendedor", _editar_admin_permiso, "vendedor"),
    "set_vendedor_habilitado":   ("set_vendedor_habilitado", _solo_superadmin_admins, "vendedor"),
    "eliminar_vendedor":         ("eliminar_vendedor", _solo_superadmin_admins, None),
    # Cerrar o suspender una carrera para todos: el respaldo de Admin y Superadmin.
    "cerrar_carrera_global":     (_cerrar_global, _solo_staff_permiso, None),
    # Cerrar es reversible: volver a abrir va por el mismo camino y con el
    # mismo permiso. Suspender no tiene contraparte a proposito.
    "reabrir_carrera_global":    (_reabrir_global, _solo_staff_permiso, None),
    "suspender_carrera_global":  (_suspender_global, _solo_staff_permiso, None),
    # Toda la pista de una vez, con UN aviso (con el rango de carreras).
    "suspender_pista_global":    (_suspender_pista_global, _solo_staff_permiso, None),
    "cerrar_pista_global":       (_cerrar_pista_global, _solo_staff_permiso, None),
    # Los tickets, desde el escritorio del dueño y del Superadmin.
    "marcar_ticket":             (_marcar_ticket, _el_cliente_arg0, None),
    "eliminar_ticket":           (_eliminar_ticket, _solo_superadmin_borra, None),
    # Apagar o prender a un cliente.
    "set_cliente_habilitado":    ("set_cliente_habilitado", _staff_del_cliente_arg0, "cliente"),
    "registrar_pago":            ("registrar_pago", _staff_del_cliente_arg0, "cliente"),
    # El dueño reporta lo que pago; tambien lo puede cargar su proveedor.
    "reportar_pago_stabletrack": ("reportar_pago_stabletrack", _el_cliente_arg0, "cliente"),
    "confirmar_pago_reportado":  ("confirmar_pago_reportado", _staff_de_la_solicitud, "cliente"),
    "rechazar_pago_reportado":   ("rechazar_pago_reportado", _staff_de_la_solicitud, "cliente"),
    # Solicitudes del dueño (borrar un ticket, una clave nueva...) y su respuesta.
    "crear_solicitud":           ("crear_solicitud", _crear_solicitud_permiso, "cliente"),
    "resolver_solicitud":        ("resolver_solicitud", _staff_de_la_solicitud, "cliente"),
    # Lo que un Admin le entrega al Superadmin.
    "confirmar_entrega":         ("confirmar_entrega", _solo_superadmin_permiso, "entrega"),
}


@app.post("/api/escritorio/{accion}")
def esc_accion(accion: str, d: EscritorioIn, u: dict = Depends(usuario_actual)):
    if accion not in _ACCIONES_ESCRITORIO:
        raise HTTPException(404, "No existe.")
    nombre_fn, permiso, copia = _ACCIONES_ESCRITORIO[accion]
    fn = getattr(core, nombre_fn) if isinstance(nombre_fn, str) else nombre_fn
    args = list(d.args)
    try:
        if permiso in (_editar_local_permiso, _editar_admin_permiso):
            cid = permiso(u, args, d.kwargs)
        else:
            cid = permiso(u, args)
    except IndexError:
        raise HTTPException(400, "Faltan datos.")
    try:
        resultado = fn(*args, **d.kwargs)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    if copia == "entrega":
        salida_copia = _copia_de_entrega(args[0])
    elif copia == "vendedor":
        salida_copia = _copia_de_vendedor(args[0])
    elif copia == "cliente":
        salida_copia = _copia_del_cliente(cid) if cid else None
    else:
        salida_copia = None
    if isinstance(resultado, tuple):
        resultado = list(resultado)
    return {"ok": True, "resultado": resultado, "copia": salida_copia}


# ── Antes de entrar: recuperar la clave y pedir ayuda ─────────────────────────
#
# La pantalla de entrada tiene "¿Olvidaste tu contraseña?" con cuatro caminos, y
# tres eran del computador: el codigo por Telegram se generaba y se validaba en
# la base local -pero la clave que vale es la del SERVIDOR, asi que la nueva no
# servia para entrar-, y el aviso del cajero a su dueño y el pedido de ayuda al
# proveedor quedaban en esa base, donde nadie los ve.
#
# No hay sesion todavia: la credencial del cambio de clave es el codigo que llego
# al Telegram del dueño. Por eso el mismo freno que el login: es de 6 digitos.

class ResetPedirIn(BaseModel):
    usuario: str


class ResetCambiarIn(BaseModel):
    usuario: str
    codigo: str
    nueva: str = ""


def _freno(request, que, usuario):
    clave = "%s:%s:%s" % (que, _ip_cliente(request), (usuario or "").strip().lower())
    espera = _espera_pendiente(clave)
    if espera:
        raise HTTPException(429, "Demasiados intentos. Probá de nuevo en %s."
                                 % _texto_espera(espera))
    return clave


@app.post("/api/auth/reset/pedir")
def reset_pedir(datos: ResetPedirIn, request: Request):
    freno = _freno(request, "reset", datos.usuario)
    cli = core.cliente_por_usuario((datos.usuario or "").strip())
    # LA MISMA RESPUESTA EXISTA O NO EL USUARIO, y tenga o no Telegram: si no,
    # probando nombres se sabria quienes son clientes. El codigo le llega a
    # quien tiene que llegarle; nadie mas se entera de nada.
    if not cli:
        _anotar_fallo(freno)
    else:
        core.crear_codigo_reset(cli["id"])
    return {"ok": True, "mensaje": "Si ese usuario existe y tiene Telegram conectado, le "
                                   "llegó un código. Vence en %d minutos."
                                   % core._RESET_VIGENCIA_MIN}


class OlvideIn(BaseModel):
    usuario: str


@app.post("/api/auth/olvide")
def olvide_mi_clave(datos: OlvideIn, request: Request):
    """«Olvidé mi clave», el mismo para la computadora y el telefono: el servidor
    ve de quien es el usuario y le avisa a quien corresponde."""
    freno = _freno(request, "reset", datos.usuario)
    r = core.olvide_mi_clave(datos.usuario)
    if not r.get("rol"):
        _anotar_fallo(freno)
    return r


@app.post("/api/auth/reset/validar")
def reset_validar(datos: ResetCambiarIn, request: Request):
    freno = _freno(request, "reset", datos.usuario)
    if (datos.usuario or "").strip().upper() == core.SUPER_ADMIN["usuario"].upper():
        if not core._codigo_reset_sa_valido(datos.codigo):
            _anotar_fallo(freno)
            raise HTTPException(400, "El código no es correcto o ya venció. Pide uno nuevo.")
        return {"ok": True}
    cli = core.cliente_por_usuario((datos.usuario or "").strip())
    if not cli or not core.validar_codigo_reset(cli["id"], datos.codigo):
        _anotar_fallo(freno)
        raise HTTPException(400, "El código no es correcto o ya venció. Pide uno nuevo.")
    return {"ok": True}


@app.post("/api/auth/reset/cambiar")
def reset_cambiar(datos: ResetCambiarIn, request: Request):
    freno = _freno(request, "reset", datos.usuario)
    if (datos.usuario or "").strip().upper() == core.SUPER_ADMIN["usuario"].upper():
        ok, motivo = core.consumir_codigo_reset_sa(datos.codigo, datos.nueva)
        if not ok:
            _anotar_fallo(freno)
            raise HTTPException(400, motivo)
        return {"ok": True}
    cli = core.cliente_por_usuario((datos.usuario or "").strip())
    if not cli:
        _anotar_fallo(freno)
        raise HTTPException(400, "El código no es correcto o ya venció. Pide uno nuevo.")
    ok, motivo = core.consumir_codigo_reset(cli["id"], datos.codigo, datos.nueva)
    if not ok:
        _anotar_fallo(freno)
        raise HTTPException(400, motivo)
    return {"ok": True}


class AvisoCajaIn(BaseModel):
    tipo: str            # cajero_olvido_clave | reset_clave
    cliente_id: Optional[int] = None
    referencia: str = ""
    detalle: str = ""


# ── Lo que la caja no puede hacer sola: cierres, Telegram ─────────────────────
#
# Danny (26 oct 2026): "sigue con que los cierres de caja y el chat de soporte
# suban al servidor, y que los avisos de Telegram de las cajas salgan por el
# servidor".
#
# · CIERRES DE CAJA. Se guardaban solo en la caja: el dueño no los veia desde
#   otro computador ni desde el telefono.
# · TELEGRAM. El bot del equipo y los chats del equipo viven aqui (cliente 0).
#   Una caja de otro computador nunca los tuvo, asi que sus avisos -"lleva una
#   hora sin subir tickets", "carrera suspendida por pocos caballos"- no salian.
#   Ahora los entrega aqui y el servidor los manda. A un chat SOLO si es de ese
#   negocio: con la llave de las cajas, que es la misma para todas, cualquiera
#   podria si no mandarle mensajes a quien quisiera con el bot.

class CuadresIn(BaseModel):
    cuadres: list


_CAMPOS_CUADRE = ("cliente_id", "local_id", "caja_id", "caja_num", "cajero_nombre", "fecha",
                  "esperado", "contado", "diferencia", "tickets", "nota", "texto",
                  "impresiones")


@app.post("/api/caja/cuadres")
def recibir_cuadres(lote: CuadresIn, authorization: str = Header(default="")):
    import sqlite3
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    caja_cid = _caja_de(authorization)
    conn = sqlite3.connect(core.DB_PATH, timeout=30)
    nuevos = 0
    try:
        conn.execute("BEGIN")
        for c in lote.cuadres[:500]:
            if not isinstance(c, dict) or not c.get("cliente_id") or not c.get("fecha"):
                continue
            if int(c["cliente_id"]) != caja_cid:       # solo los de SU negocio
                continue
            # LA IDENTIDAD de un cierre: de que negocio, que caja y cuando. El id
            # de la caja no sirve: cada una numera desde 1.
            ya = conn.execute("SELECT id FROM cuadres_caja WHERE cliente_id=? AND "
                              "COALESCE(caja_id,'')=? AND fecha=?",
                              (c["cliente_id"], c.get("caja_id") or "", c["fecha"])).fetchone()
            datos = [c.get(k) for k in _CAMPOS_CUADRE]
            if ya:
                conn.execute("UPDATE cuadres_caja SET %s WHERE id=?"
                             % ", ".join("%s=?" % k for k in _CAMPOS_CUADRE), datos + [ya[0]])
            else:
                conn.execute("INSERT INTO cuadres_caja (%s) VALUES (%s)"
                             % (", ".join(_CAMPOS_CUADRE), ",".join("?" * len(_CAMPOS_CUADRE))),
                             datos)
                nuevos += 1
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise HTTPException(500, "no se pudieron guardar los cierres: %r" % (e,))
    finally:
        conn.close()
    return {"ok": True, "nuevos": nuevos}


class EventoIn(BaseModel):
    evento: str
    texto: str = ""
    cliente_id: Optional[int] = None
    detalle: str = ""


@app.post("/api/caja/evento")
def evento_de_la_caja(datos: EventoIn, authorization: str = Header(default="")):
    """Un aviso de la caja; el RUTEO lo hace el servidor (RUTEO_NOTIFICACIONES),
    que es quien tiene los chats del equipo y los de cada dueño."""
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    datos.cliente_id = _caja_de(authorization)       # habla por SU negocio
    core.notificar_evento_async(datos.evento[:60], (datos.texto or "")[:500],
                                datos.cliente_id, (datos.detalle or "")[:1500])
    return {"ok": True}


class TelegramIn(BaseModel):
    cliente_id: Optional[int] = None
    chat: str = ""
    texto: str
    equipo: bool = False
    # al_local: a los chats que le tocan a ESE local (el del dueño y el del
    # grupo del local), calculados aca, que es donde estan.
    al_local: bool = False
    local_id: Optional[int] = None
    # turno_de: es el aviso de "abrio su turno" de ESA caja (ver _turno_nuevo).
    turno_de: str = ""
    cuando: str = ""


def _chats_del_negocio(cid) -> set:
    """Los chats de Telegram que son de ese negocio: el del dueño y los de sus
    locales. A ningun otro se le manda nada desde una caja."""
    import sqlite3
    if not cid:
        return set()
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        filas = conn.execute("SELECT clave, valor FROM negocio_config WHERE cliente_id=? AND "
                             "(clave='alertas_tg_chat_id' OR clave LIKE 'tg_chat_local_%')",
                             (int(cid),)).fetchall()
    finally:
        conn.close()
    chats = set()
    for _k, v in filas:
        try:
            v = json.loads(v)
        except Exception:
            pass
        if v not in (None, ""):
            chats.add(str(v).strip())
    return chats


def _turno_nuevo(cid, caja_id, cuando) -> bool:
    """¿Es un turno NUEVO de esa caja? El turno dura desde que se avisa que abrio
    hasta su cierre de caja.

    Danny (3 nov 2026): "cada vez que cierro la sesion y la abro vuelve a enviar
    el aviso de que el cajero abrio su turno... el turno solo se puede abrir una
    vez y dura hasta que se saque el cierre de caja". La caja lo decidia con una
    marca de "una vez al dia" guardada en SU base, que se perdia al recibir la
    copia del servidor o al entrar en otro computador. Lo decide el servidor: se
    apunta cuando se aviso, y solo hay turno nuevo si DESPUES de eso esa caja
    saco un cierre de caja."""
    import sqlite3
    clave = "turno_abierto_%s" % caja_id
    desde = str(core.neg_get(cid, clave, "") or "")
    if desde:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        try:
            cerro = conn.execute("SELECT 1 FROM cuadres_caja WHERE cliente_id=? AND "
                                 "COALESCE(caja_id,'')=? AND fecha > ? LIMIT 1",
                                 (cid, str(caja_id), desde)).fetchone()
        finally:
            conn.close()
        # Tambien cuenta el aviso de cierre de caja: llega antes que la copia
        # del cuadre, y si el cajero reabre enseguida el turno ya es nuevo.
        _aviso = str(core.neg_get(cid, "turno_cerrado_%s" % caja_id, "") or "")
        if not cerro and not (_aviso and _aviso > desde):
            return False
    core.neg_set(cid, clave, cuando or core.ahora_colombia().strftime("%Y-%m-%d %H:%M:%S"))
    return True


def _fecha_turno(desde) -> str:
    """"2026-11-18 11:37:52" -> "18/11 a las 11:37"."""
    d = str(desde or "")
    return "%s/%s a las %s" % (d[8:10], d[5:7], d[11:16]) if len(d) >= 16 else d


def _turno_abierto(cid, caja_id) -> str:
    """Desde cuando esta abierto el turno de esa caja ("" si no hay turno
    abierto: nunca abrio, o ya saco su cierre de caja)."""
    import sqlite3
    desde = str(core.neg_get(cid, "turno_abierto_%s" % caja_id, "") or "")
    if not desde:
        return ""
    _aviso = str(core.neg_get(cid, "turno_cerrado_%s" % caja_id, "") or "")
    if _aviso and _aviso > desde:
        return ""
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        cerro = conn.execute("SELECT 1 FROM cuadres_caja WHERE cliente_id=? AND "
                             "COALESCE(caja_id,'')=? AND fecha > ? LIMIT 1",
                             (cid, str(caja_id), desde)).fetchone()
    finally:
        conn.close()
    return "" if cerro else desde


# ── LA CAJA QUE SE CIERRA SIN CIERRE DE CAJA ────────────────────────────────
# Danny (18 nov 2026): "yo tengo que saber siempre cuando la abre y tambien si
# cierra y no hizo cierre de caja aun, es la misma sesion". Lo decide el
# servidor y no la caja: si la caja se apaga o se va la luz, ella no alcanza a
# avisar. Cada caja le habla al servidor cada pocos segundos (ver
# core.CAJA_VISTA); si una deja de hablar 5 minutos con su turno abierto, se
# avisa una vez. Despues de reiniciar el servidor solo cuentan las cajas que se
# vean de nuevo: ninguna sale "cerrada" por el reinicio.
_SILENCIO_CAJA = 300
_CAJAS_AVISADAS = set()


def _vigilar_cajas_cerradas():
    import time as _t

    def _ciclo():
        while True:
            _t.sleep(60)
            try:
                ahora = _t.time()
                for huella, (visto, cid, caja, lid) in list(core.CAJA_VISTA.items()):
                    if ahora - visto < _SILENCIO_CAJA:
                        _CAJAS_AVISADAS.discard(huella)
                        continue
                    if huella in _CAJAS_AVISADAS or not caja:
                        continue
                    _CAJAS_AVISADAS.add(huella)
                    desde = _turno_abierto(cid, caja)
                    if not desde or not core._dueno_quiere(cid, "apertura_cajero"):
                        continue
                    nombre = ""
                    try:
                        nombre = (core.listar_cajeros(cid).get(caja) or {}).get("nombre", "")
                    except Exception:
                        pass
                    texto, _loc, _num = core._texto_apertura(cid, lid, nombre, caja)
                    lineas = texto.split(chr(10))
                    lineas[0] = "🔔 🔒 La caja se cerró SIN sacar el cierre de caja"
                    lineas[-1] = ("El turno del %s sigue abierto · última conexión %s"
                                  % (_fecha_turno(desde),
                                     core.datetime.fromtimestamp(
                                         visto, core.ZONA_COLOMBIA).strftime("%H:%M")))
                    for chat in core._destinos_del_local(cid, lid):
                        core._tg_enviar(chat, chr(10).join(lineas))
            except Exception:
                pass
    threading.Thread(target=_ciclo, daemon=True, name="cajas_cerradas").start()


@app.post("/api/caja/telegram")
def telegram_de_la_caja(datos: TelegramIn, authorization: str = Header(default="")):
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    datos.cliente_id = _caja_de(authorization)       # solo a los chats de SU negocio
    texto = (datos.texto or "")[:3500]
    if datos.equipo:
        core._equipo_tg_push(texto)
        return {"ok": True}
    turno_ya_abierto = False
    if datos.turno_de:
        # EL AVISO DE APERTURA VA SIEMPRE. Danny (18 nov 2026): "tengo que saber
        # siempre cuando la abre". El turno sigue existiendo -dice de que dia es
        # cada cierre de caja- pero ya no calla el aviso: solo cambia lo que dice.
        desde_antes = _turno_abierto(datos.cliente_id, datos.turno_de)
        turno_ya_abierto = not _turno_nuevo(datos.cliente_id, datos.turno_de, datos.cuando)
        lineas = texto.split(chr(10))
        if turno_ya_abierto and desde_antes:
            lineas[0] = "🔔 🔁 Volvió a entrar"
            lineas.append("Sigue el turno que abrió el %s (todavía sin cierre de caja)"
                          % _fecha_turno(desde_antes))
        else:
            lineas[0] = "🔔 🔓 Abrió un turno nuevo"
        texto = chr(10).join(lineas)
    elif "🧾 Cierre de caja" in texto:
        # EL CIERRE DICE DE QUE TURNO ES: sacado pasada la medianoche, es del
        # dia anterior y no de un turno nuevo.
        _cj = core.caja_de_llave(_llave_de(authorization))
        if _cj and _cj[0] == datos.cliente_id and _cj[1]:
            desde = _turno_abierto(datos.cliente_id, _cj[1])
            if desde:
                texto += chr(10) + "Turno que abrió el %s" % _fecha_turno(desde)
            core.neg_set(datos.cliente_id, "turno_cerrado_%s" % _cj[1],
                         core.ahora_colombia().strftime("%Y-%m-%d %H:%M:%S"))
    if datos.al_local:
        enviados = 0
        for chat in core._destinos_del_local(datos.cliente_id, datos.local_id):
            if core._tg_enviar(chat, texto):
                enviados += 1
        return {"ok": enviados > 0, "enviados": enviados,
                "turno_ya_abierto": turno_ya_abierto}
    chat = str(datos.chat or "").strip()
    if chat not in _chats_del_negocio(datos.cliente_id):
        raise HTTPException(403, "Ese chat no es de ese negocio.")
    return {"ok": bool(core._tg_enviar(chat, texto))}


@app.post("/api/caja/aviso")
def aviso_de_la_caja(datos: AvisoCajaIn, authorization: str = Header(default="")):
    """El cajero que olvido su clave le avisa a SU dueño, o alguien le pide ayuda
    a su proveedor, desde la pantalla de entrada de una caja."""
    if not _token_central_ok(authorization):
        raise HTTPException(status_code=401, detail="token del servidor central invalido")
    if datos.cliente_id not in (None, ""):
        _exigir_caja_de(authorization, datos.cliente_id)
    else:
        datos.cliente_id = _caja_de(authorization)
    detalle = (datos.detalle or "")[:500]
    if datos.tipo == "cajero_olvido_clave" and datos.cliente_id:
        core.crear_alerta(datos.cliente_id, "cajero_olvido_clave",
                          "🔑 Un cajero olvidó su contraseña", detalle,
                          referencia=(datos.referencia or "")[:60])
        core.notificar_evento_async("accion_dueno", "Un cajero olvidó su contraseña.",
                                    datos.cliente_id, detalle)
    elif datos.tipo == "reset_clave":
        core.crear_solicitud("reset_clave", datos.cliente_id,
                             (datos.referencia or "")[:60], detalle)
        core.notificar_evento_async("solicitud_reset", "Pide que le restablezcan la clave.",
                                    datos.cliente_id, detalle)
    else:
        raise HTTPException(400, "No se entiende el aviso.")
    return {"ok": True}


# ── LA ACEPTACION DE LA POLITICA DE DATOS ─────────────────────────────────────
#
# La ley (Ley 1581 de 2012, Decreto 1377 de 2013) pide poder PROBAR que cada
# persona autorizo el tratamiento de sus datos: quien, cuando y que version leyo.
# El programa la pide antes de entrar (pedir_aceptacion_de_datos) y la registra
# aqui, con la sesion de la persona o, en una caja, con su llave.

class AceptacionIn(BaseModel):
    quien: str
    rol: str = ""
    cliente_id: Optional[int] = None
    version: str
    fecha: str = ""
    equipo: str = ""


@app.post("/api/aceptacion_datos")
def registrar_aceptacion(datos: AceptacionIn, request: Request,
                         authorization: str = Header(default="")):
    import sqlite3
    cid = None
    try:
        u = _leer_token(authorization)          # una persona con sesion
        cid = u.get("cliente_id")
    except HTTPException:
        cid = _caja_de(authorization)           # o una caja, con su llave propia
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS aceptaciones_datos (
            id INTEGER PRIMARY KEY AUTOINCREMENT, quien TEXT, rol TEXT,
            cliente_id INTEGER, version TEXT, fecha_equipo TEXT, fecha TEXT,
            ip TEXT, equipo TEXT)""")
        conn.execute("INSERT INTO aceptaciones_datos (quien, rol, cliente_id, version, "
                     "fecha_equipo, fecha, ip, equipo) VALUES (?,?,?,?,?,?,?,?)",
                     (datos.quien[:120], datos.rol[:20], cid, datos.version[:20],
                      (datos.fecha or "")[:20], datetime.now().isoformat(timespec="seconds"),
                      _ip_cliente(request), (datos.equipo or "")[:120]))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@app.get("/api/version")
def version_disponible():
    """Que version hay publicada para los equipos de escritorio."""
    pub = _version_publicada()
    if not pub:
        return {"version": None, "archivo": None, "bytes": 0,
                "mensaje": "No hay ninguna version publicada."}
    ver, nom, tam = pub
    out = {"version": ver, "archivo": nom, "bytes": tam,
           "url": "/api/descargar/%s" % nom}
    # EL INSTALADOR de esa misma version, si esta: es lo que ofrece la pagina.
    # El .zip se queda porque es lo que baja la actualizacion automatica.
    inst = "StableTrackPro-%s-Instalador.exe" % ver
    ruta = os.path.join(_DIR_ACTUALIZACIONES, inst)
    if os.path.isfile(ruta):
        out["instalador_url"] = "/api/instalador/%s" % inst
        out["instalador_bytes"] = os.path.getsize(ruta)
    return out


@app.post("/api/caja/desinstalado")
def caja_desinstalada(authorization: str = Header(default="")):
    """El desinstalador avisa que esta caja se va (ver DESINSTALAR Y LOS 30 DIAS
    en StableTrackPro.py). Su llave queda anulada; si era el ultimo equipo del
    negocio, su informacion se borra en 30 dias si no vuelve."""
    _caja_de(authorization)
    return core.desinstalar_caja(_llave_de(authorization))


def _revisar_bajas_cada_dia():
    """Una vez al dia: borra los negocios que cumplieron 30 dias desde que
    desinstalaron su ultimo equipo (core.revisar_bajas)."""
    import threading, time as _t

    def _ciclo():
        _t.sleep(120)
        while True:
            try:
                for que, cid, nombre in core.revisar_bajas():
                    _log_movil.info("Bajas: %s %s (%s)", que, nombre, cid)
            except Exception as e:
                _log_movil.warning("Bajas: no se pudo revisar: %r", e)
            _t.sleep(24 * 3600)
    threading.Thread(target=_ciclo, daemon=True, name="bajas").start()


@app.get("/api/instalador/{nombre}")
def descargar_instalador(nombre: str):
    """«Instalar StableTrack Pro.exe»: lo que baja la persona. Directo, sin zip:
    un zip pregunta "ejecutar o extraer" y el instalador tiene que abrir al
    primer clic (Danny, 27 oct 2026). La guia va dentro del instalador.

    Danny (27 oct 2026): que se instale "como cualquier otro software", con los
    terminos y un boton Instalar, y no copiando una carpeta. Ver instalador.py."""
    seguro = os.path.basename(nombre or "")
    if not re.fullmatch(r"StableTrackPro-\d+(?:\.\d+)*-Instalador\.exe", seguro):
        raise HTTPException(404, "No existe.")
    ruta = os.path.join(_DIR_ACTUALIZACIONES, seguro)
    if not os.path.isfile(ruta):
        raise HTTPException(404, "No existe.")
    return FileResponse(ruta, media_type="application/octet-stream",
                        filename="Instalar StableTrack Pro.exe")


@app.get("/api/descargar/{nombre}")
def descargar_actualizacion(nombre: str):
    """Entrega el paquete. Solo de la carpeta de actualizaciones y solo .zip."""
    # El nombre se limpia a proposito: sin esto, un "../../algo" bajaria
    # cualquier archivo del servidor.
    seguro = os.path.basename(nombre or "")
    if not (seguro.startswith("StableTrackPro-") and seguro.endswith(".zip")):
        raise HTTPException(404, "No existe.")
    ruta = os.path.join(_DIR_ACTUALIZACIONES, seguro)
    if not os.path.isfile(ruta):
        raise HTTPException(404, "No existe.")
    # El archivo de aqui lleva la version (asi se sabe cual es la mas nueva);
    # el que se baja el cliente se llama solo "StableTrackPro.zip".
    return FileResponse(ruta, media_type="application/zip", filename="StableTrackPro.zip")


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
# La espera se detiene en 15 minutos. Antes llegaba a una hora, y eso castiga más
# al dueño que se equivocó cuatro veces que al que está probando a ciegas: con 15
# minutos, quien adivina pasa de miles de intentos por hora a veinte, que para
# acertar una clave sigue siendo imposible. La cuenta vive en memoria, así que
# cerrar y volver a abrir el servidor la borra: esa es la salida de emergencia.
_ESPERAS_MINUTOS = [1, 5, 15]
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
        raise HTTPException(429, "Demasiados intentos fallidos. Prueba de nuevo en "
                                 f"{_texto_espera(espera)}.")

    # 1) Superadmin — comparación de usuario SIN distinguir mayúsculas: en el
    #    teclado del celular es fácil escribir "superadmin" en vez de
    #    "SUPERADMIN" (el campo usa autocapitalize="none" a propósito para no
    #    estorbar a los demás usuarios). El escritorio exige mayúsculas exactas
    #    porque ahí es costumbre del usuario, pero acá conviene ser tolerante.
    if u.upper() == core.SUPER_ADMIN["usuario"].upper():
        if any(core._verificar_password_superadmin(v) for v in _variantes_de_clave(p)):
            _INTENTOS.pop(intentos, None)
            token = _crear_token({"sub": core.SUPER_ADMIN["usuario"], "rol": "superadmin",
                                  "nombre": "Super Administrador"})
            return {"token": token, "rol": "superadmin", "nombre": "Super Administrador"}
        _anotar_fallo(intentos)
        _por_que_no_entro(u, p, lambda v: core._verificar_password_superadmin(v))
        raise HTTPException(401, "Contraseña incorrecta.")

    # 1b) SUPERADMINDEMO: el Superadmin de la cuenta de demostracion. Ve y
    #     maneja solo lo demo (ver _mundo_de_quien_entro).
    if u.upper() == "SUPERADMINDEMO":
        h = core.neg_get(0, "clave_superadmin_demo", "") or ""
        if h and any(core._verificar_password(v, h) for v in _variantes_de_clave(p)):
            _INTENTOS.pop(intentos, None)
            token = _crear_token({"sub": "SUPERADMINDEMO", "rol": "superadmin", "demo": True,
                                  "nombre": "Superadmin DEMO"})
            return {"token": token, "rol": "superadmin", "nombre": "Superadmin DEMO",
                    "demo": True}
        _anotar_fallo(intentos)
        raise HTTPException(401, "Contraseña incorrecta.")

    # 2) Dueño
    cli = next((r for r in (core.autenticar_cliente(u, v) for v in _variantes_de_clave(p))
                if r is not None), None)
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
    adm = next((r for r in (core.autenticar_admin(u, v) for v in _variantes_de_clave(p))
                if r is not None), None)
    if adm is not None:
        if adm.get("_deshabilitado"):
            raise HTTPException(403, "Esta cuenta está deshabilitada. Contactá al administrador.")
        _INTENTOS.pop(intentos, None)
        _demo = any(v["id"] == adm["admin_id"] and v.get("demo")
                    for v in core.listar_vendedores())
        token = _crear_token({"sub": u, "rol": "admin", "admin_id": adm["admin_id"],
                              "demo": bool(_demo), "nombre": adm.get("nombre") or u})
        return {"token": token, "rol": "admin", "nombre": adm.get("nombre") or u}

    # UN CAJERO CON SU CLAVE BIEN no es "clave incorrecta": es que entra en la
    # caja de su local, no aqui (Danny, 27 oct 2026: "cree un cajero y dice que
    # la contraseña que le puse es incorrecta" -lo probaba en su PC-). Solo se
    # mira la clave: autenticar_cajero_db registraria este equipo como suyo.
    if _es_clave_de_cajero(u, p):
        _INTENTOS.pop(intentos, None)
        raise HTTPException(403, "Ese usuario es de un cajero: los cajeros entran desde el "
                                 "programa StableTrack Pro del computador de su local.")
    _anotar_fallo(intentos)
    _por_que_no_entro(u, p, lambda v: core.autenticar_cliente(u, v) is not None
                      or core.autenticar_admin(u, v) is not None)
    raise HTTPException(401, "Usuario o contraseña incorrectos.")


def _variantes_de_clave(p: str):
    """La clave tal cual y, si son distintas, sin espacios a los lados y en su
    forma Unicode normal. Un mismo caracter puede llegar escrito de dos maneras
    (el teclado del iPhone, el autocompletar) y verse igual."""
    import unicodedata
    vistas = []
    for v in (p, (p or "").strip(), unicodedata.normalize("NFKC", (p or "").strip())):
        if v not in vistas:
            vistas.append(v)
            yield v


def _por_que_no_entro(usuario: str, p: str, entra) -> None:
    """Danny (27 oct 2026): la misma clave entra en la computadora y en el
    telefono dice incorrecta. Para saber QUE cambia el telefono sin ver la clave:
    se prueban los cambios tipicos de un teclado y se anota CUAL habria entrado.
    Nunca se escribe la clave ni su largo."""
    p = p or ""
    rectas = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                            "\u2013": "-", "\u2014": "-", "\u00a0": " "})
    pruebas = (("primera letra cambiada de mayuscula/minuscula", p[:1].swapcase() + p[1:]),
               ("todo en minusculas", p.lower()),
               ("comillas o guiones 'inteligentes' del teclado", p.translate(rectas)),
               ("primera letra cambiada y sin espacios", p.strip()[:1].swapcase() + p.strip()[1:]))
    try:
        for que, v in pruebas:
            if v != p and entra(v):
                print("[LOGIN] %s no entro desde el telefono/web, pero habria entrado con: %s"
                      % (usuario, que), flush=True)
                return
        print("[LOGIN] %s no entro: ninguna variante tipica del teclado coincide "
              "(la clave es otra)" % usuario, flush=True)
    except Exception:
        pass


class CajeroEntrarIn(BaseModel):
    usuario: str
    password: str


@app.post("/api/caja/cajero/entrar")
def caja_cajero_entrar(datos: CajeroEntrarIn, request: Request,
                       authorization: str = Header(default="")):
    """EL SERVIDOR DICE SI LA CLAVE DEL CAJERO ES LA SUYA. La caja guarda una
    copia de sus cajeros solo para vender SIN internet; con internet, decide
    esto. Danny (27 oct 2026): "si nada de esto deberia pasar por mi PC, todo es
    con el servidor". La caja se identifica con su llave: solo ve SUS cajeros.

    404 = ese usuario no es cajero de este negocio (puede ser el dueño, que
    entra por su lado); 401 = es cajero, pero la clave no es."""
    import sqlite3
    cid = _caja_de(authorization)
    u, p = datos.usuario.strip(), datos.password
    intentos = f"cajero|{u.lower()}|{_ip_cliente(request)}"
    espera = _espera_pendiente(intentos)
    if espera:
        raise HTTPException(429, "Demasiados intentos fallidos. Prueba de nuevo en "
                                 f"{_texto_espera(espera)}.")
    conn = sqlite3.connect(core.DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
    try:
        # POR SU USUARIO, NO POR EL CODIGO DE LA CAJA. Danny (28 oct 2026) le
        # puso a Valentina (Grupo Majestic) el usuario «CAJ001»; en una caja del
        # demo eso encontraba al CAJ001 DEL DEMO -el codigo interno de su primera
        # caja- y entraba como el. El codigo solo vale para cajeros viejos que no
        # tienen usuario propio.
        filas = conn.execute("SELECT * FROM cajeros WHERE cliente_id=? AND "
                             "usuario_login=? COLLATE NOCASE", (cid, u)).fetchall()
        if not filas:
            filas = conn.execute("SELECT * FROM cajeros WHERE cliente_id=? AND "
                                 "login=? COLLATE NOCASE AND COALESCE(usuario_login,'')=''",
                                 (cid, u)).fetchall()
    finally:
        conn.close()
    if not filas:
        raise HTTPException(404, "Ese usuario no es cajero de este negocio.")
    for f in filas:
        if any(core._verificar_password(v, f["password"]) for v in _variantes_de_clave(p)):
            _INTENTOS.pop(intentos, None)
            if not f["activo"]:
                raise HTTPException(403, "Este cajero está desactivado.")
            return {"ok": True, "cajero": dict(f)}
    _anotar_fallo(intentos)
    raise HTTPException(401, "Usuario o contraseña incorrectos.")


class CajeroAbrirIn(BaseModel):
    usuario: str
    password: str
    device_id: Optional[str] = ""
    equipo: Optional[str] = ""


@app.post("/api/caja/cajero/abrir")
def caja_cajero_abrir(datos: CajeroAbrirIn, request: Request):
    """Un cajero abre una caja nueva con SU usuario y SU clave, sin codigo.

    El codigo de activacion es solo del dueño (Danny, 27 oct 2026). Lo que
    controla cuantos equipos tiene un local es su «Límite de cajeros»: si ya
    tiene esos equipos abiertos, no se abre otro. El mismo equipo que vuelve a
    entrar no cuenta dos veces. 404 = no es cajero (puede ser una persona)."""
    import sqlite3
    u, p = datos.usuario.strip(), datos.password
    dev = (datos.device_id or "").strip()[:120]
    intentos = f"cajero|{u.lower()}|{_ip_cliente(request)}"
    espera = _espera_pendiente(intentos)
    if espera:
        raise HTTPException(429, "Demasiados intentos fallidos. Prueba de nuevo en "
                                 f"{_texto_espera(espera)}.")
    conn = sqlite3.connect(core.DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
    try:
        filas = conn.execute("SELECT * FROM cajeros WHERE usuario_login=? COLLATE NOCASE",
                             (u,)).fetchall()
    finally:
        conn.close()
    if not filas:
        raise HTTPException(404, "Ese usuario no es cajero.")
    caj = next((f for f in filas if any(core._verificar_password(v, f["password"])
                                        for v in _variantes_de_clave(p))), None)
    if caj is None:
        _anotar_fallo(intentos)
        raise HTTPException(401, "Usuario o contraseña incorrectos.")
    _INTENTOS.pop(intentos, None)
    if not caj["activo"]:
        raise HTTPException(403, "Este cajero está desactivado.")
    cid, lid = int(caj["cliente_id"]), caj["local_id"]
    cli = core.usuario_dueno_por_id(cid)
    if not cli or cli.get("_deshabilitado"):
        raise HTTPException(403, "⛔ Sistema deshabilitado. Contacte al administrador.")
    if not lid:
        raise HTTPException(403, "Este cajero no tiene local. El dueño tiene que asignárselo.")
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        f = conn.execute("SELECT limite_cajeros, nombre FROM locales WHERE id=? AND cliente_id=?",
                         (lid, cid)).fetchone()
    finally:
        conn.close()
    limite = int((f[0] if f else 0) or 0)
    abiertos = core.equipos_abiertos_del_local(cid, lid, salvo_device=dev,
                                               salvo_cajero=caj["login"])
    if limite > 0 and abiertos >= limite:
        raise HTTPException(403, "El local «%s» ya tiene abiertos sus %d equipos permitidos. "
                                 "Para usar este, primero desinstala el programa en uno de los "
                                 "otros, o pide que le suban el límite." % ((f[1] if f else ""), limite))
    llave = core.emitir_llave_caja(cid, (datos.equipo or dev or "")[:120], local_id=lid,
                                   device_id=dev, cajero=caj["login"])
    return {"ok": True, "llave": llave, "local_id": lid,
            "equipos": abiertos + 1, "limite": limite}


def _es_clave_de_cajero(usuario: str, password: str) -> bool:
    import sqlite3
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        filas = conn.execute("SELECT password FROM cajeros WHERE usuario_login=? COLLATE NOCASE "
                             "OR login=? COLLATE NOCASE", (usuario, usuario)).fetchall()
        conn.close()
    except Exception:
        return False
    return any(f[0] and core._verificar_password(password, f[0]) for f in filas)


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
        _loc = core.nombre_de_local(ticket.get("local_id"))
        if _loc:
            detalle += f" · Local: {_loc}"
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
    """El estado del ticket, tal cual lo define el núcleo.

    Antes esta función tenía su PROPIA tabla, copiada del escritorio. Se
    desincronizaron: al partir el reembolso en POR REEMBOLSAR / REEMBOLSADO y
    renombrar VENCIDO a NO RECLAMADO, el teléfono se quedó con los nombres viejos
    y además metía los reembolsos ya devueltos dentro de "Cobrado". El mismo
    ticket decía una cosa en la computadora y otra en el teléfono.

    Ahora las dos versiones llaman a `core.estado_ticket`: una sola verdad."""
    return core.estado_ticket(t)


def _fmt(v) -> str:
    return core.formato_monto(v or 0)


# ── DUEÑO ─────────────────────────────────────────────────────────────────────
@app.get("/api/dueno/resumen")
def dueno_resumen(local_id: Optional[int] = None, periodo: str = "hoy",
                 desde: Optional[str] = None, hasta: Optional[str] = None,
                 u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    # SOLO LOS DEL PERIODO, y se piden asi a la base. Todo lo que hay debajo mira
    # `hoy_t`; traer el historial entero para quedarse con el dia era cargar 2,5
    # KB por ticket de toda la vida del cliente en cada refresco del telefono.
    # EL PERIODO, como en la computadora (Danny, 19 nov 2026: "en el resumen
    # general deberia tener unos filtros para yo poder ver el resumen general
    # ayer, esta semana, este mes"). Los mismos cortes que el panel del Dueño
    # de escritorio (_tickets_periodo): semana = 7 dias, mes = 30 dias.
    # Los nombres *_hoy se quedan: ahora son "del periodo elegido".
    _hoy = core.ahora_colombia().date()
    _desde = {"hoy": _hoy, "ayer": _hoy - core.timedelta(days=1),
              "semana": _hoy - core.timedelta(days=6),
              "mes": _hoy - core.timedelta(days=29)}.get(periodo)
    _hasta = (_hoy - core.timedelta(days=1)) if periodo == "ayer" else _hoy
    # ENTRE DOS FECHAS que elija el dueño (Danny, 19 nov 2026): mandan sobre el
    # periodo. Con una sola, es ese dia; al reves, se ordenan solas.
    _d1 = (desde or "")[:10]; _d2 = (hasta or "")[:10]
    if _d1 or _d2:
        _d1, _d2 = (_d1 or _d2), (_d2 or _d1)
        desde, hasta = min(_d1, _d2), max(_d1, _d2)
    else:
        desde = _desde.isoformat() if _desde else None
        hasta = _hasta.isoformat() if _desde else None
    tickets = core.load_tickets(cid, desde=desde, hasta=hasta)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    hoy_t = [t for t in tickets
             if not desde or desde <= (t.get("fecha") or "")[:10] <= hasta]
    # La MISMA cuenta del historial y del cierre (ver core.cuentas_de_tickets).
    apostado, pagado, _utilidad_hoy = core.cuentas_de_tickets(hoy_t)
    deuda = core.calcular_deuda_cliente(cid)
    _vencido = core.vencido_cliente(cid)
    # LAS CANTIDADES CUENTAN TICKETS: una jugada Ganador + Place + Show es uno
    # (core.agrupar_jugadas). El dinero se sigue sumando parte por parte.
    _g = core.agrupar_jugadas(hoy_t)
    vencidos_hoy = sum(1 for t in _g if not t.get("anulado") and t.get("resultado") == "vencido")
    reembolso_hoy = sum(1 for t in _g if not t.get("anulado") and t.get("resultado") == "reembolso")
    # COBRADOS: premios ya pagados (un reembolso devuelto no es un cobro).
    # Danny (19 nov 2026): "no te dice los tickets cobrados, agrega eso".
    cobrados_hoy = sum(1 for t in _g if not t.get("anulado") and t.get("cobrado")
                       and t.get("resultado") not in ("reembolso", "suspendida"))
    monto_reembolso_hoy = sum(t.get("total_apuesta") or t.get("monto", 0) for t in hoy_t
                              if not t.get("anulado") and t.get("resultado") == "reembolso")
    return {
        "emitidos_hoy": len(_g),
        "anulados_hoy": sum(1 for t in _g if t.get("anulado")),
        "cobrados_hoy": cobrados_hoy,
        "vencidos_hoy": vencidos_hoy,
        "reembolso_hoy": reembolso_hoy, "reembolso_hoy_fmt": _fmt(monto_reembolso_hoy),
        "apostado_hoy": apostado, "apostado_hoy_fmt": _fmt(apostado),
        "pagado_hoy": pagado, "pagado_hoy_fmt": _fmt(pagado),
        "utilidad_hoy": _utilidad_hoy, "utilidad_hoy_fmt": _fmt(_utilidad_hoy),
        "deuda": deuda, "deuda_fmt": _fmt(deuda),
        # La parte de la deuda que ya debia cobrarse en el ultimo dia de cobro.
        "vencido": _vencido, "vencido_fmt": _fmt(_vencido),
        "dia_cobro_txt": core.nombre_dia_cobro(core._dia_cobro_efectivo(cid)).lower(),
    }


@app.get("/api/dueno/locales")
def dueno_locales(u: dict = Depends(solo_dueno)):
    """Los locales del dueño, cada uno CON SU DEUDA.

    La deuda viaja acá para que la pantalla de reportar un pago pueda proponer
    lo que debe cada local sin pedir un detalle por local: son N consultas menos
    en un teléfono, y evita que el dueño tenga que teclear cifras — teclear
    cifras es por donde entran los errores de plata.
    """
    salida = []
    for l in core.listar_locales(u["cliente_id"]):
        d = core.deuda_de_local(u["cliente_id"], l["id"])
        l = dict(l)
        l["deuda"] = d
        l["deuda_fmt"] = _fmt(d)
        salida.append(l)
    return salida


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
    # Los NOMBRES, no los tickets: es una lista para un desplegable. Traer el
    # historial entero para sacar veinte nombres distintos era el caso mas claro
    # de todos.
    hip_historial = core.hipodromos_con_tickets(cid)
    # LOS DE ESTE DUEÑO, no los del archivo del servidor (que son de nadie).
    permitidos = core.hipodromos_del_negocio(cid)["permitidos"]
    try:
        import sqlite3
        # OJO: NO usar date('now') de SQLite — es la fecha en UTC, y la columna
        # `fecha` de carreras se llena con la fecha LOCAL de esta PC (mismo criterio
        # que el resto del programa, ver _hay_datos_hoy). A la medianoche UTC
        # (que NO es medianoche acá) esas dos fechas quedan desfasadas un día y la
        # consulta dejaba de encontrar las carreras de "hoy" — o traía otro día.
        hoy_local = core.ahora_colombia().strftime("%Y-%m-%d")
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
            "estados": list(core.ESTADOS_RESUMEN)}


@app.get("/api/dueno/historial")
def dueno_historial(local_id: Optional[int] = None, estado: Optional[str] = None,
                     tipo: Optional[str] = None, cajero: Optional[str] = None,
                     hipodromo: Optional[str] = None,
                     desde: Optional[str] = None, hasta: Optional[str] = None,
                     buscar: Optional[str] = None, limite: int = 100,
                     u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    # El recorte por fecha va a la BASE; el resto sigue igual. Y si no hay mas
    # filtros que acoten, tambien el limite: pedir cien mil para mostrar cien es
    # lo que hacia que esta pantalla creciera sin techo. Con cualquier otro
    # filtro NO se limita en SQL —el recorte se hace despues y cortaria filas que
    # ese filtro habria conservado.
    _acotan = bool(cajero or tipo or hipodromo or buscar or local_id
                   or (estado and estado != "Todos"))
    tickets = _historial_filtrado(cid, local_id, estado, tipo, cajero, hipodromo,
                                  desde, hasta, buscar,
                                  limite=(None if _acotan else limite))
    tickets = sorted(tickets, key=lambda x: x.get("fecha", ""), reverse=True)[:limite]

    cajeros_map = core.listar_cajeros(cid)
    def nombre_caja(login):
        d = cajeros_map.get(login)
        return (d.get("nombre", login) if isinstance(d, dict) else login) or login

    # Por _ficha_ticket, la MISMA que usan Admin y Superadmin: así el Dueño abre
    # la ficha completa con el PIN, los caballos y el detalle. Antes acá se armaba
    # un diccionario recortado y su historial era el único que no abría la ficha.
    # (El cajero sigue sin ver el PIN: su pantalla es otra y nunca lo muestra.)
    # Los crudos van ADEMÁS de la ficha: los botones de Cobrar y Anular de la
    # pantalla del Dueño miran `cobrado` y `anulado`, y `premio` decide si se
    # muestra el premio. Con solo los *_fmt esos botones desaparecían.
    # UNA FILA POR JUGADA (Ganador + Place + Show): ver core.agrupar_jugadas.
    tickets = core.agrupar_jugadas(tickets)
    return [dict(_ficha_ticket(t),
                 id=t.get("id"),
                 cajero=nombre_caja(t.get("caja_id", "")),
                 id_caja=t.get("caja_num", 0),
                 monto=t.get("monto", 0),
                 premio=t.get("premio", 0),
                 cobrado=bool(t.get("cobrado")),
                 anulado=bool(t.get("anulado"))) for t in tickets]


@app.get("/api/dueno/historial_resumen")
def dueno_historial_resumen(local_id: Optional[int] = None, estado: Optional[str] = None,
                            tipo: Optional[str] = None, cajero: Optional[str] = None,
                            hipodromo: Optional[str] = None,
                            desde: Optional[str] = None, hasta: Optional[str] = None,
                            buscar: Optional[str] = None,
                            u: dict = Depends(solo_dueno)):
    """El resumen del pie del historial, con los MISMOS filtros que la lista.

    Danny (19 nov 2026): "el historial en Dueño de telefono no tiene el resumen
    final, solo puedes verlo si te metes en mis locales y buscas el cierre de un
    dia especifico". Es el mismo de la computadora (core.datos_resumen): las dos
    suman igual. Va con TODOS los tickets del filtro, no con los 100 que se
    listan: un total de solo lo que cabe en pantalla mentiria."""
    tickets = _historial_filtrado(u["cliente_id"], local_id, estado, tipo, cajero,
                                  hipodromo, desde, hasta, buscar, limite=None)
    filas = core.filas_resumen(tickets, lambda t: (_estado_ticket(t),))
    cuenta, estados, r = core.datos_resumen(filas)
    utilidad = r["apostado"] - r["pagado"] - r["devuelto"]
    return {"n": r["n"],
            "cuenta": [{"etiqueta": e, "valor": v, "color": c} for e, v, c in cuenta],
            "estados": [{"estado": e, "n": n, "monto": m, "color": c}
                        for e, n, m, c in estados],
            "utilidad": utilidad, "utilidad_fmt": _fmt(utilidad)}


def _historial_filtrado(cid, local_id, estado, tipo, cajero, hipodromo,
                        desde, hasta, buscar, limite=None):
    """Los tickets del historial del Dueño con sus filtros (lista y resumen)."""
    tickets = core.load_tickets(cid, desde=desde, hasta=hasta, limite=limite)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if cajero:
        tickets = [t for t in tickets if t.get("caja_id") == cajero]
    if tipo:
        tickets = [t for t in tickets if t.get("tipo") == tipo]
    if hipodromo:
        tickets = [t for t in tickets if t.get("hipodromo") == hipodromo]
    if buscar:
        q = buscar.strip().lower()
        tickets = [t for t in tickets if q in str(t.get("codigo", "")).lower()
                  or q in str(t.get("hipodromo", "")).lower()]
    if estado and estado != "Todos":
        tickets = [t for t in tickets if _estado_ticket(t) == estado]
    return tickets


# ── Acciones sobre un ticket (cobrar / anular / solicitar eliminación) ────────
# Mismas reglas y mismo requisito de clave que el escritorio (_dueno_cobrar_ticket
# / _dueno_anular_ticket / _dueno_solicitar_eliminacion). Se identifica el ticket
# por su código (único) en vez de por posición en memoria, porque acá no hay una
# lista "cargada" persistente como en la ventana de escritorio.
class TicketAccionIn(BaseModel):
    codigo: str
    password: str


def _buscar_ticket(cid: int, codigo: str) -> dict:
    # Por codigo, en la base. Antes se traian todos para quedarse con uno.
    t = next(iter(core.load_tickets(cid, codigo=codigo)), None)
    if t is None:
        raise HTTPException(404, "No se encontró ese ticket.")
    return t


def _partes_jugada(cid: int, t: dict) -> list:
    """Las partes de la jugada de ese ticket (Ganador + Place + Show en un papel,
    ver core.agrupar_jugadas), o [t] si es un ticket suelto."""
    j = t.get("jugada") or ""
    if not j:
        return [t]
    import sqlite3
    conn = sqlite3.connect(core.DB_PATH, timeout=15)
    try:
        cods = [r[0] for r in conn.execute(
            "SELECT codigo FROM tickets WHERE cliente_id=? AND jugada=? ORDER BY id", (cid, j))]
    finally:
        conn.close()
    partes = []
    for c in cods:
        partes.extend(x for x in core.load_tickets(cid, codigo=c)
                      if (x.get("jugada") or "") == j)
    return partes or [t]


def _cobrar_jugada_movil(cid: int, partes: list) -> dict:
    """Cobra TODAS las partes de una jugada con las reglas de un ticket suelto."""
    vivas = [p for p in partes if not p.get("anulado") and not p.get("cobrado")]
    if not vivas:
        raise HTTPException(400, "Esta jugada ya está cobrada o anulada.")
    pagos = []
    for p in vivas:
        res = p.get("resultado", "pendiente")
        if res == "perdedor":
            continue
        if res in ("reembolso", "suspendida"):
            pagos.append((p, p.get("reembolso_monto") or p.get("premio")
                          or p.get("total_apuesta") or p.get("monto", 0)))
            continue
        premio_real = p.get("premio") or 0
        if premio_real <= 0:
            premio_real, hay = core._resultado_ticket(p)
            if not hay:
                raise HTTPException(400, "La carrera aún no tiene dividendos oficiales "
                                         "publicados. Intenta de nuevo en unos minutos.")
        if premio_real <= 0:
            continue
        pagos.append((p, premio_real + core.incentivo_pago(
            p.get("total_apuesta", p.get("monto", 0)), cliente_id=cid,
            local_id=p.get("local_id"), tipo=p.get("tipo"))))
    if not pagos:
        raise HTTPException(400, "Esta jugada no resultó ganadora; no hay premio.")
    total, lineas = 0, []
    for p, monto in pagos:
        core.update_ticket_premio(p["id"], monto)
        core.update_ticket_status(p["id"], cobrado=True)
        _orden_para_la_caja(cid, p["codigo"], "cobrar", {"premio": monto, "cobrado": 1,
                                                        "fecha": p.get("fecha", "")})
        _log_accion_dueno(cid, "COBRO (móvil)", p, monto)
        total += monto
        lineas.append("%s %s" % (p.get("tipo"), core.formato_monto(monto)))
    return {"ok": True,
            "mensaje": "Jugada %s cobrada (%s). Pagar al apostador: %s."
                       % (partes[0].get("jugada"), " · ".join(lineas), core.formato_monto(total))}


@app.post("/api/dueno/ticket/cobrar")
def dueno_cobrar_ticket(datos: TicketAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    t = _buscar_ticket(cid, datos.codigo)
    # LA JUGADA (Ganador + Place + Show) SE COBRA ENTERA.
    _pj = _partes_jugada(cid, t)
    if len(_pj) > 1:
        if not _verificar_clave_dueno(cid, datos.password):
            raise HTTPException(400, "Contraseña incorrecta.")
        return _cobrar_jugada_movil(cid, _pj)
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
        # PAGO CON EL DIVIDENDO OFICIAL YA GUARDADO — IDÉNTICO al escritorio
        # (_buscar_cobro). El ticket llega acá como "ganador" solo si la carrera ya
        # se resolvió, y en ese momento se le escribió el dividendo OFICIAL en
        # `premio`. Volver a preguntarlo en vivo hacía que un problema de conexión
        # de ese segundo le negara el pago a un ticket ya premiado.
        premio_real = t.get("premio") or 0
        if premio_real <= 0:
            premio_real, hay = core._resultado_ticket(t)
            if not hay:
                premio_real = None
        if premio_real is None:
            raise HTTPException(400, "La carrera aún no tiene dividendos oficiales "
                                     "publicados. Intenta de nuevo en unos minutos.")
        if premio_real <= 0:
            raise HTTPException(400, "Este ticket no resultó ganador; no hay premio.")
        # CON EL LOCAL DEL TICKET: el incentivo es de cada local, y sin pasarlo
        # el telefono pagaba el general mientras la caja pagaba el del local.
        incentivo    = core.incentivo_pago(t.get("total_apuesta", t.get("monto", 0)),
                                           cliente_id=cid, local_id=t.get("local_id"),
                                           tipo=t.get("tipo"))
        premio_final = premio_real + incentivo

    core.update_ticket_premio(t["id"], premio_final)
    core.update_ticket_status(t["id"], cobrado=True)
    _orden_para_la_caja(cid, t["codigo"], "cobrar", {"premio": premio_final, "cobrado": 1,
                                                    "fecha": t.get("fecha", "")})
    _log_accion_dueno(cid, "COBRO (móvil)", t, premio_final)
    return {"ok": True,
            "mensaje": f"Ticket {t['codigo']} cobrado. "
                       f"Pagar al apostador: {core.formato_monto(premio_final)}."}


@app.post("/api/dueno/ticket/anular")
def dueno_anular_ticket(datos: TicketAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    t = _buscar_ticket(cid, datos.codigo)
    # LA JUGADA (Ganador + Place + Show) SE ANULA ENTERA.
    _pj = _partes_jugada(cid, t)
    if len(_pj) > 1:
        if not _verificar_clave_dueno(cid, datos.password):
            raise HTTPException(400, "Contraseña incorrecta.")
        _vivas = [p for p in _pj if not p.get("anulado")]
        if not _vivas:
            raise HTTPException(400, "Esta jugada ya está anulada.")
        for p in _vivas:
            core.update_ticket_status(p["id"], anulado=True, cobrado=False)
            _orden_para_la_caja(cid, p["codigo"], "anular", {"anulado": 1, "cobrado": 0,
                                                            "fecha": p.get("fecha", "")})
            _log_accion_dueno(cid, "ANULACION (móvil)", p, 0)
        return {"ok": True, "mensaje": "Jugada %s anulada." % t.get("jugada")}
    if t.get("anulado"):
        raise HTTPException(400, "Este ticket ya está anulado.")
    era_cobrado = bool(t.get("cobrado"))
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    if era_cobrado:
        core.update_ticket_status(t["id"], anulado=True, cobrado=False)
        _orden_para_la_caja(cid, t["codigo"], "anular", {"anulado": 1, "cobrado": 0,
                                                        "fecha": t.get("fecha", "")})
    else:
        core.update_ticket_status(t["id"], anulado=True)
        _orden_para_la_caja(cid, t["codigo"], "anular", {"anulado": 1,
                                                        "fecha": t.get("fecha", "")})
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
    core.notificar_evento_async("solicitud_eliminar",
                                "El dueño pide borrar un ticket (desde el teléfono).",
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


_CARTELERA_SEGUNDOS = 30      # cada cuánto se refresca la jornada
_CARTELERA_ARRANCADA = False  # el hilo arranca UNA sola vez por proceso


def _sin_perder_pistas(viejos, nuevos):
    """La jornada nueva, SIN perder una pista que ya estaba y que todavia tiene
    carreras por correr.

    Danny (20 nov 2026): en la caja DEMO no salian Churchill ni Woodbine, con las
    dos corriendo. "Eso no deberia pasar de ninguna forma y es un error GRAVE".
    Cada 30 s se reemplazaba la jornada ENTERA con lo que trajera TVG: si en esa
    vuelta TVG contestaba a medias, la pista que faltaba desaparecia del servidor
    y la caja que cargara en ese momento se quedaba sin ella. Una pista solo se va
    cuando ya no le queda ninguna carrera de hoy por correr (su ultima hora, mas 3
    horas de margen para resultados)."""
    if not viejos:
        return nuevos
    # LAS CARRERAS QUE YA TIENEN RESULTADO OFICIAL NO SE TOCAN. Danny (20 nov
    # 2026): "el servidor NO DEBE reemplazar la cartelera de las carreras que YA
    # TIENEN RESULTADOS, solo las que vienen, las carreras que ya pasaron y tienen
    # resultados oficiales no van a tener nuevas actualizaciones". Se queda la
    # que ya estaba, con todo lo que se le sumo (suspension, cierre, resultado).
    try:
        def _dia(c):
            x = c.get("_cierre_original") or c.get("cierre")
            return x.strftime("%Y-%m-%d") if isinstance(x, datetime) else ""

        viejas_por = {}
        for h in viejos:
            for c in h.get("carreras") or []:
                # El DIA va en la clave: la Woodbine 3 de mañana no es la de hoy.
                viejas_por[(h.get("codigo"), c.get("numero"), _dia(c))] = c

        def _terminada(c):
            if c.get("_resultado") or c.get("_posiciones"):
                return True
            dbid = c.get("db_carrera_id")
            try:
                return bool(dbid) and core._hay_resultado_oficial(dbid)
            except Exception:
                return False

        for h in nuevos:
            cars = h.get("carreras") or []
            for i, c in enumerate(cars):
                vieja = viejas_por.get((h.get("codigo"), c.get("numero"), _dia(c)))
                if vieja is not None and _terminada(vieja):
                    cars[i] = vieja
    except Exception:
        pass
    try:
        ya = {h.get("codigo") for h in nuevos}
        ahora = core.ahora_colombia()
        hoy = ahora.strftime("%Y-%m-%d")
        conservadas = []
        for h in viejos:
            cod = h.get("codigo")
            if not cod or cod in ya:
                continue
            horas = [c.get("_cierre_original") or c.get("cierre") for c in h.get("carreras") or []]
            horas = [x for x in horas if isinstance(x, datetime)]
            if horas and max(horas).strftime("%Y-%m-%d") == hoy \
                    and max(horas) + timedelta(hours=3) > ahora:
                conservadas.append(h)
        if conservadas:
            print("[CARTELERA] TVG no trajo %s en esta vuelta: se conservan (les quedan carreras hoy)"
                  % ", ".join(sorted(h.get("codigo") for h in conservadas)), flush=True)
            return list(nuevos) + conservadas
    except Exception:
        pass
    return nuevos


def _refrescar_cartelera_siempre():
    """Mantiene la jornada cargada EN EL SERVIDOR, refrescándola sola.

    Sin esto, /api/cartelera devolvía lo que hubiera en memoria — y en el proceso
    del servidor eso es nada, porque quien llama a `_cargar_desde_tvg()` es la app
    de escritorio, no él. O sea: el endpoint existía pero contestaba vacío.

    Ahora el servidor es de verdad la fuente central: pide la jornada UNA vez cada
    medio minuto y todas las cajas leen de ahí. Es exactamente al revés de como
    está hoy, donde cada caja pregunta por su cuenta.
    """
    global _CARTELERA_ARRANCADA
    # El bucle de supervivencia de __main__ puede arrancar el servidor VARIAS
    # veces en el mismo proceso (cada uvicorn.run vuelve a disparar el evento de
    # startup). Sin este candado, cada reintento lanzaría otro hilo pidiéndole la
    # jornada a TVG y se acumularían.
    if _CARTELERA_ARRANCADA:
        return
    _CARTELERA_ARRANCADA = True
    import threading as _th
    import time as _tm

    # LA CARTELERA SE PIDE CUANDO ALGO CAMBIA, NO A CIEGAS CADA 30 s. Danny (20 nov
    # 2026): "¿para que sirve eso de cada 30 segundos si se supone que ahora todas
    # las fuentes tienen un vigilante...?". La lectura en vivo de TVG (cada pocos
    # segundos, ya la hace el servidor) hace de vigilante: si aparece una carrera o
    # una pista nueva (o el dia nuevo), o a una carrera ABIERTA le cambian los
    # caballos o los tipos de apuesta, se pide la jornada completa. Los estados,
    # retiros y horas ya llegan por la lectura en vivo y no esperan a esto.
    # Respaldos: si la lectura en vivo no anda, como antes (cada 5 min), y una carga
    # de seguridad cada 30 min por si algo se escapara.
    def _firma_en_vivo(races):
        f = {}
        for rc in races or []:
            try:
                st = ((rc.get("status") or {}).get("code") or "")
                cod = ((rc.get("track") or {}).get("code") or "")
                k = (cod, int(rc.get("number") or 0), str(rc.get("postTime") or "")[:10])
                if st not in ("O", "IC"):
                    f[k] = None          # cerrada o corrida: solo cuenta que existe
                    continue
                bis = tuple(sorted(str(b.get("biNumber")) for b in (rc.get("bettingInterests") or [])))
                wts = tuple(sorted(str(((w.get("type") or {}).get("code")) or "")
                                   for w in (rc.get("wagerTypes") or [])))
                f[k] = (bis, wts)
            except Exception:
                continue
        return f

    def _ciclo():
        ultima, firma_cargada = 0.0, None
        while True:
            try:
                ahora = _tm.time()
                races = core._tvg_ultima_lectura.get("races") or []
                edad = ahora - float(core._tvg_ultima_lectura.get("t") or 0)
                en_vivo = bool(races) and edad < 120
                firma = _firma_en_vivo(races) if en_vivo else None
                motivo = None
                if not core.HIPODROMOS:
                    motivo = "arranque"
                elif not en_vivo:
                    if ahora - ultima >= 300:
                        motivo = "sin lectura en vivo"
                elif firma_cargada is None:
                    motivo = "primera lectura en vivo"
                elif firma != firma_cargada:
                    # Que una carrera arranque o termine NO es motivo (eso ya llega
                    # en vivo): solo una carrera nueva, o una que sigue ABIERTA y le
                    # cambiaron los caballos o los tipos de apuesta.
                    nuevas = [k for k in firma if k not in firma_cargada]
                    cambiadas = [k for k in firma if k in firma_cargada and firma[k] is not None
                                 and firma_cargada[k] is not None and firma[k] != firma_cargada[k]]
                    if nuevas:
                        motivo = "carreras nuevas: %d" % len(nuevas)
                    elif cambiadas:
                        motivo = "cambiaron caballos o apuestas en %d carrera(s)" % len(cambiadas)
                    else:
                        firma_cargada = firma      # solo cambios de estado: nada que pedir
                elif ahora - ultima >= 1800:
                    motivo = "carga de seguridad (30 min)"
                if motivo and ahora - ultima >= 20:
                    hips, _ = core._cargar_desde_tvg()
                    if hips:
                        core.HIPODROMOS = _sin_perder_pistas(core.HIPODROMOS, hips)
                        ultima = ahora
                        firma_cargada = firma
                        if motivo not in ("primera lectura en vivo",):
                            print("[CARTELERA] recargada (%s)" % motivo, flush=True)
            except Exception:
                pass      # si falla, se conserva la última que sí llegó
            _tm.sleep(5)

    _th.Thread(target=_ciclo, daemon=True).start()


# EL SERVIDOR DECIDE SI CADA CARRERA ESTA ABIERTA O CERRADA, Y LAS CAJAS OBEDECEN.
#
# Danny (13 nov 2026): "se supone que tenemos un sistema central a donde llega la
# informacion y ese sistema la reparte a las cajas todas por igual ¿Como es
# posible que dos cajas tengan informacion distinta?". La informacion SI bajaba
# igual a todas, pero cada caja decidia por su cuenta con el programa que tuviera
# instalado: esa noche la caja de Valentina (con una version vieja) siguio
# vendiendo Evangeline 5 con el cierre de Stake ya en su disco, y mostraba la
# carrera a las 8:17 cuando era a las 8:21.
#
# Aca se decide UNA vez para todas, con el mismo calculo de siempre, y se publica
# en veredictos.json, que baja a las cajas por el mismo canal que los cierres (ver
# /api/caja/senales/esperar): "a" abierta con su hora de salida, "c" cerrada. Los
# instantes van como numeros para que la caja los pase a su reloj; la hora va
# ademas como texto para que un cambio de hora cuente como cambio y se empuje.
_VEREDICTOS_ARRANCADO = False

# EL REGISTRO DE CIERRES: cuando el servidor cierra una carrera, anota a que hora,
# con que fuente y cuanto despues de su hora pautada. Para poder comprobar con el
# dato exacto cuando alguien dice que una carrera cerro tarde (Danny, 13 nov 2026:
# Charles Town 1, Delta 4, Evangeline 5). Un archivo por dia, se guardan 30.
_REGISTRO_CIERRES_DIR = os.path.join(os.path.dirname(core.DB_PATH), "registro_cierres")


def _fuente_del_cierre(c, cod, n) -> str:
    try:
        key = core._clave_carrera(c)
        if key in core._cargar_cierres_manuales():
            return "a mano"
        info = core._cierre_log.get(key)
        if info and info.get("fuente"):
            return str(info["fuente"])
        if c.get("_posiciones") or c.get("_resultado"):
            return "ya tenia resultado"
        if core._carrera_suspendida(cod, n):
            return "suspendida"
        if c.get("_cerrada_por_tope"):
            return "tope de cierre"
        if c.get("_cerrada_sin_red"):
            return "sin fuentes (a su hora)"
    except Exception:
        pass
    return "?"


def _anotar_cierre(h, c, cod, n, hora_pautada, cerro):
    import time as _tm
    try:
        os.makedirs(_REGISTRO_CIERRES_DIR, exist_ok=True)
        dia = core.ahora_colombia().strftime("%Y-%m-%d")
        f_hora = lambda t: (datetime.fromtimestamp(t, core.ZONA_COLOMBIA).strftime("%H:%M:%S")
                            if t else "")
        fila = {"pista": h.get("nombre") or cod, "codigo": cod, "carrera": n,
                "hora_pautada": f_hora(hora_pautada), "cerro": f_hora(cerro),
                "segundos_despues": (int(cerro - hora_pautada) if hora_pautada else None),
                "fuente": _fuente_del_cierre(c, cod, n)}
        with open(os.path.join(_REGISTRO_CIERRES_DIR, dia + ".jsonl"), "a",
                  encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
        # Lo de mas de 30 dias, fuera.
        viejo = _tm.time() - 30 * 86400
        for nom in os.listdir(_REGISTRO_CIERRES_DIR):
            ruta = os.path.join(_REGISTRO_CIERRES_DIR, nom)
            if os.path.getmtime(ruta) < viejo:
                os.remove(ruta)
    except Exception:
        pass


def _publicar_veredictos_siempre():
    global _VEREDICTOS_ARRANCADO
    if _VEREDICTOS_ARRANCADO:
        return
    _VEREDICTOS_ARRANCADO = True
    import threading as _th
    import time as _tm
    ruta = os.path.join(os.path.dirname(core.DB_PATH), "veredictos.json")

    # SE DECIDE EN CUANTO LLEGA LA SEÑAL, no una vez por segundo. Danny (18 nov
    # 2026): "si se supone que el punto es que el siempre tiene que estar
    # observando ... menos de un segundo entre que sale en la pagina y lo pone en
    # el programa". Parx 2 cerro 1 s despues del aviso de NYRA esperando la vuelta
    # siguiente. Ahora se mira cada 0,1 s si cambio el archivo de Stake o el de
    # NYRA (las dos que avisan primero) y, si cambio, se decide YA. Igual se hace
    # la vuelta completa cada segundo, por las horas y las demas fuentes.
    _disparan = [os.path.join(os.path.dirname(core.DB_PATH), n)
                 for n in ("stake_cerradas.json", "nyra_off.json", "carreras_suspendidas.json",
                           "stake_provisional.json")]

    def _firma_senales():
        out = []
        for p in _disparan:
            try:
                out.append(os.path.getmtime(p))
            except OSError:
                out.append(0)
        # Y cada aviso en vivo de TVG (ver core._tvg_aviso_en_vivo).
        out.append(core._tvg_cambio_n[0])
        return tuple(out)

    def _ciclo():
        cerradas = {}          # clave -> (dato, cuando se miro): no se recalcula cada segundo
        abiertas_vistas = {}   # clave -> hora pautada, de las que se vieron ABIERTAS
        ultimo, ultimo_esc = None, 0.0
        firma = _firma_senales()
        while True:
            t0 = _tm.time()
            out = {}
            try:
                for h in list(core.HIPODROMOS or []):
                    cod = h.get("codigo") or ""
                    for c in list(h.get("carreras") or []):
                        n = c.get("numero")
                        if not cod or n is None:
                            continue
                        k = "%s|%s" % (cod, n)
                        prev = cerradas.get(k)
                        if prev and t0 - prev[1] < 30:
                            # La cerrada no se recalcula, pero su "provisional" si:
                            # aparece y se quita en cuanto Stake lo dice.
                            _d = dict(prev[0])
                            _d.pop("prov", None)
                            if (not c.get("_resultado") and not c.get("_posiciones")
                                    and core._stake_provisional(cod, n)):
                                _d["prov"] = 1
                            out[k] = _d
                            continue
                        try:
                            # El calculo, sin el aviso de "retrasada": ese ya lo
                            # manda quien corresponde, y aca se mira cada segundo.
                            est = core._estado_carrera_calculo(c)
                        except Exception:
                            continue
                        try:
                            # La hora de la cartelera esta en hora de Colombia y este
                            # servidor corre en UTC: se le dice de que zona es.
                            tci = (c.get("cierre").replace(tzinfo=core.ZONA_COLOMBIA).timestamp()
                                   if c.get("cierre") else None)
                        except Exception:
                            tci = None
                        if est == "finished":
                            d = {"e": "c"}
                            if tci:
                                d["t"] = tci
                            # Llegada de Stake aun no oficial (ver core._stake_provisional).
                            if (not c.get("_resultado") and not c.get("_posiciones")
                                    and core._stake_provisional(cod, n)):
                                d["prov"] = 1
                            cerradas[k] = (d, t0)
                            # Se anota solo la que se VIO abrir: las que ya estaban
                            # cerradas al arrancar el servidor no son un cierre nuevo.
                            if k in abiertas_vistas:
                                _anotar_cierre(h, c, cod, n, abiertas_vistas.pop(k), t0)
                        else:
                            d = {"e": "a"}
                            if tci and not c.get("_hora_dudosa"):
                                d["h"] = tci
                                d["hs"] = str(int(tci))
                            cerradas.pop(k, None)
                            abiertas_vistas[k] = d.get("h")
                        out[k] = d
            except Exception:
                pass
            if out and (out != ultimo or t0 - ultimo_esc >= 2):
                try:
                    tmp = ruta + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump({"ts": t0, "carreras": out}, f)
                    os.replace(tmp, ruta)
                    ultimo, ultimo_esc = out, t0
                except Exception:
                    pass
            # Hasta el proximo segundo, mirando cada 0,1 s si llego una señal.
            while _tm.time() - t0 < 1.0:
                _tm.sleep(0.1)
                _f = _firma_senales()
                if _f != firma:
                    firma = _f
                    break

    _th.Thread(target=_ciclo, daemon=True, name="veredictos").start()


# LAS FACTURAS SE HACEN SOLAS: cada minuto se mira si es la vispera de un dia de
# cobro despues de las 11:59 pm (ver core.crear_facturas_de_hoy).
_FACTURAS_ARRANCADO = False


def _facturas_siempre():
    global _FACTURAS_ARRANCADO
    if _FACTURAS_ARRANCADO:
        return
    _FACTURAS_ARRANCADO = True
    import threading as _th
    import time as _tm

    def _ciclo():
        _ult_aviso = 0.0
        while True:
            try:
                core.crear_facturas_de_hoy()
            except Exception:
                pass
            # Los avisos al dueño de sus facturas sin pagar (Telegram): cada 30
            # min alcanza, la funcion ya lleva la cuenta de lo enviado hoy.
            if _tm.time() - _ult_aviso >= 1800:
                _ult_aviso = _tm.time()
                try:
                    core.avisar_facturas_sin_pagar()
                except Exception as e:
                    core._log_error("avisar_facturas_sin_pagar: %r" % (e,))
            _tm.sleep(60)

    _th.Thread(target=_ciclo, daemon=True, name="facturas").start()


# LA TASA DEL BCV SE LEE SOLA. Cada 30 minutos se intenta; el BCV la cambia una
# vez al dia (de tarde, con fecha valor del dia habil siguiente).
_TASA_ARRANCADA = False


def _tasa_bcv_siempre():
    global _TASA_ARRANCADA
    if _TASA_ARRANCADA:
        return
    _TASA_ARRANCADA = True
    import threading as _th
    import time as _tm

    def _ciclo():
        while True:
            for _leer in (core.actualizar_tasa_bcv, core.actualizar_tasa_trm):
                try:
                    _leer()
                except Exception:
                    pass
            _tm.sleep(1800)

    _th.Thread(target=_ciclo, daemon=True, name="tasa_bcv").start()


@app.get("/api/monedas")
def monedas_de_quien_mira(u: dict = Depends(usuario_actual)):
    """Si a esta persona le toca el interruptor Bs/US$: un dueño de Venezuela, o
    un Superadmin/Admin con algun cliente de alla."""
    if u.get("rol") == "dueño":
        cid = int(u.get("cliente_id") or 0)
        ve, t = core.es_de_venezuela(cid), core.tasa_bs(cid)
        opciones = ["USD", "VES"] if ve else []
    else:
        ve, t = "USD" in core.monedas_en_uso(), core.tasa_bs(0)
        # El Superadmin y el Admin: pesos, dolares o bolivares, siempre.
        opciones = ["COP", "USD", "VES"]
    return {"venezuela": bool(ve), "opciones": opciones, "tasa": t.get("valor") or 0,
            "tasa_txt": core._formato_con_decimales(t.get("valor") or 0),
            "trm_txt": core._formato_con_decimales(core.tasa_trm())}


@app.get("/api/dueno/tasa")
def dueno_tasa(u: dict = Depends(solo_dueno)):
    cid = int(u["cliente_id"])
    t = core.tasa_bs(cid)
    b = core.tasa_bcv()
    return {"venezuela": core.es_de_venezuela(cid), "valor": t["valor"],
            "origen": t["origen"], "fecha": t["fecha"],
            "bcv": b.get("valor") or 0, "bcv_fecha": b.get("fecha_valor", "")}


class TasaIn(BaseModel):
    valor: str = ""          # vacio o 0 = volver a la del BCV


@app.put("/api/dueno/tasa")
def dueno_fijar_tasa(datos: TasaIn, u: dict = Depends(solo_dueno)):
    cid = int(u["cliente_id"])
    if not core.es_de_venezuela(cid):
        raise HTTPException(400, "La tasa en bolívares es solo para Venezuela.")
    try:
        core.fijar_tasa_bs_manual(cid, datos.valor)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    return dueno_tasa(u)


@app.on_event("startup")
def _arrancar_cartelera():
    # El arranque de FastAPI terminó bien: este es el momento exacto en que el
    # servidor móvil queda operativo. (El log va a movil_api.log, que se configura
    # en __main__ antes de que uvicorn arranque la app.)
    try:
        _log_movil.info("Servidor móvil iniciado")
    except Exception:
        pass
    _refrescar_cartelera_siempre()
    _publicar_veredictos_siempre()
    _facturas_siempre()
    _tasa_bcv_siempre()
    _vigilar_cajas_cerradas()


@app.get("/api/cartelera")
def cartelera(u: dict = Depends(usuario_actual)):
    """LA JORNADA COMPLETA, CON LOS ESTADOS YA RESUELTOS.

    Este es el servidor central de información. Hoy cada caja sale por su cuenta a
    preguntarle lo mismo a TVG —4,6 s de espera al abrir, y con cinco cajas son
    cinco consultas idénticas— y encima cada una recalcula por su lado si cada
    carrera está abierta, corriendo o terminada: eso costaba ~360 ms cada vez y era
    lo que trababa el buscador y el cuadro de montos.

    Acá se resuelve UNA sola vez, del lado del servidor, y las cajas solo leen.
    Como el estado sale de las mismas fuentes para todas, además desaparece que dos
    cajas vean cosas distintas en el mismo instante.
    """
    salida = []
    for h in (core.HIPODROMOS or []):
        codigo = h.get("codigo", "")
        carreras = []
        for c in h.get("carreras", []):
            try:
                estado = core.estado_carrera(c)
            except Exception:
                estado = "open"
            try:
                susp = bool(core._carrera_suspendida(codigo, c.get("numero")))
            except Exception:
                susp = False
            carreras.append({
                "id":            c.get("id"),
                "numero":        c.get("numero"),
                "nombre":        c.get("nombre"),
                "hora":          c.get("hora"),
                "db_carrera_id": c.get("db_carrera_id"),
                "estado":        estado,      # RESUELTO: la caja no lo recalcula
                "suspendida":    susp,
                "caballos":      c.get("caballos", []),
                "tipos":         list(c.get("tipos_disponibles") or []),
            })
        salida.append({
            "id":       h.get("id"),
            "codigo":   codigo,
            "nombre":   h.get("nombre"),
            # Si tiene alguna carrera abierta: es lo que el buscador del cajero
            # necesita saber y hoy calcula a mano en cada tecla.
            "abierto":  any(c["estado"] == "open" for c in carreras),
            "carreras": carreras,
        })
    return {"ts": datetime.now(timezone.utc).isoformat(),
            "hipodromos": salida,
            "total_carreras": sum(len(x["carreras"]) for x in salida)}


@app.get("/api/dueno/carreras_cerrables")
def dueno_carreras_cerrables(local_id: Optional[int] = None, u: dict = Depends(solo_dueno)):
    """Las carreras que se pueden cerrar o suspender a mano.

    La logica vive en core.carreras_cerrables_hoy: es la MISMA que usa el
    escritorio y la que usan el Admin y el Superadmin para su cierre de
    respaldo. Aca solo se le dice como saber si una carrera sigue abierta,
    porque eso el servidor movil lo averigua distinto que el escritorio (no
    comparte la memoria viva de HIPODROMOS, lee los archivos compartidos).
    """
    cid = u["cliente_id"]
    # LOS DE ESTE DUEÑO. Los del archivo del servidor son de nadie: valen para
    # todos los negocios a la vez.
    permitidos = core.hipodromos_del_negocio(cid)["permitidos"] or None

    # Lo que el dueño cerro en su local o en todos sus locales no es un cierre
    # global, asi que _carrera_sigue_abierta no lo ve: sin esto, la carrera le
    # seguia saliendo abierta despues de cerrarla.
    def _sigue_abierta_para_el(codigo, nombre, numero, db_id, hora_utc):
        claves = core._claves_de_alcance({"db_carrera_id": db_id}, local_id, cid)
        if any(k in core._cargar_cierres_locales() or k in core._cargar_suspendidas_locales()
               for k in claves):
            return False
        return _carrera_sigue_abierta(codigo, nombre, numero, db_id, hora_utc)

    hips = core.carreras_cerrables_hoy(permitidos=permitidos,
                                       sigue_abierta=_sigue_abierta_para_el)
    # Y SE DICE CUAL ESTA CERRADA A MANO POR EL, para poder ofrecer «Reabrir».
    #
    # `ya_corrio` no sirve para eso: vale `not abierta`, asi que una carrera que
    # el dueño cerro sale con esa marca aunque no haya corrido. Sin distinguirlo,
    # el telefono ofreceria reabrir una que de verdad ya corrio.
    #
    # Se marca aqui y no en `carreras_cerrables_hoy` porque esa funcion la
    # comparten el escritorio, el Admin y el Superadmin, y esto solo tiene
    # sentido con el alcance de ESTE dueño.
    cerradas = core._cargar_cierres_locales()
    suspendidas = core._cargar_suspendidas_locales()
    for h in hips:
        for c in h.get("carreras") or []:
            claves = core._claves_de_alcance({"db_carrera_id": c.get("db_id")},
                                             local_id, cid)
            c["suspendida_aqui"] = any(k in suspendidas for k in claves)
            c["cerrada_aqui"] = (not c["suspendida_aqui"]
                                 and any(k in cerradas for k in claves))
    return hips


class CarreraAccionIn(BaseModel):
    db_id: int
    track_codigo: str
    numero: int
    hipodromo_nombre: str = ""
    local_id: Optional[int] = None
    password: str


# ── Cierre de RESPALDO: Admin y Superadmin ───────────────────────────────────
# Danny (20 ago 2026): "en Admin y Superadmin debe existir la opcion tambien de
# suspender o cerrar una carrera manualmente, esto es solo para tenerlo de
# respaldo por si alguna razon el programa llegara a fallar".
#
# El alcance es GLOBAL, y esa es LA diferencia con el del Dueño: el Dueño cierra
# para SUS locales porque puede ser una decision comercial suya; aca se cierra
# porque la carrera realmente no corrio, y eso vale para todo el mundo.
@app.get("/api/staff/carreras_cerrables")
def staff_carreras_cerrables(u: dict = Depends(solo_staff)):
    hips = core.carreras_cerrables_hoy(sigue_abierta=_carrera_sigue_abierta)
    # CUAL ESTA CERRADA A MANO, para poder ofrecer «Reabrir». Igual que en el
    # del dueño: `ya_corrio` vale `not abierta` y no distingue una cerrada a
    # mano de una que de verdad corrio.
    cerradas = core._cargar_cierres_manuales()
    if u.get("demo"):
        # Su "para todos" es para todos los clientes demo (ver core._MUNDO).
        _loc = core._cargar_cierres_locales()
        _cids = [c["id"] for c in core.listar_clientes()]
    for h in hips:
        for c in h.get("carreras") or []:
            if u.get("demo"):
                _car = {"db_carrera_id": c.get("db_id"), "numero": c.get("numero")}
                c["cerrada_global"] = bool(_cids) and all(
                    core._clave_de_cliente(_car, cid) in _loc for cid in _cids)
            else:
                c["cerrada_global"] = ("db:%s" % c.get("db_id")) in cerradas
    return hips


class CarreraStaffIn(BaseModel):
    db_id: int
    numero: int
    hipodromo_nombre: str = ""
    # El CODIGO de la pista. Sin el, la suspension no surte efecto: la marca se
    # guarda solo con el nombre, y quien despues pregunta "esta suspendida?"
    # pregunta por codigo y tiene que traducirlo con la lista de hipodromos en
    # vivo — que en el proceso del servidor esta vacia. Con el codigo se guarda
    # ademas una marca exacta que no necesita traduccion.
    track_codigo: str = ""
    suspender: bool = False
    password: str


class PistaStaffIn(BaseModel):
    track_codigo: str
    hipodromo_nombre: str = ""
    carreras: List[dict]
    suspender: bool = False
    password: str


@app.post("/api/staff/pista")
def staff_pista_accion(datos: PistaStaffIn, u: dict = Depends(solo_staff)):
    """Toda una pista de una vez, desde el telefono del Superadmin o el Admin
    (Danny, 27 oct 2026: "la version de telefono tambien debe tener lo de
    suspender todas"). Un solo aviso, con el rango de carreras."""
    if not _verificar_clave_staff(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    cars = [{"db_carrera_id": int(c.get("db_id")), "numero": c.get("numero")}
            for c in datos.carreras if c.get("db_id")]
    if not cars:
        raise HTTPException(400, "No hay carreras que tocar en esa pista.")
    if datos.suspender:
        n = core.suspender_pista_global(datos.track_codigo, datos.hipodromo_nombre, cars)
    else:
        n = core.cerrar_pista_global(datos.track_codigo, datos.hipodromo_nombre, cars)
    return {"ok": True, "mensaje": "%s: %d carreras %s para todos los clientes."
                                   % (datos.hipodromo_nombre, n,
                                      "suspendidas" if datos.suspender else "cerradas")}


@app.post("/api/staff/carrera")
def staff_carrera_accion(datos: CarreraStaffIn, u: dict = Depends(solo_staff)):
    if not _verificar_clave_staff(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = {"db_carrera_id": datos.db_id, "numero": datos.numero}
    if datos.suspender:
        core._suspender_carrera_manual_local(carrera, datos.hipodromo_nombre, None,
                                             datos.track_codigo or None)
        que, hecho = "SUSPENDIDA", "suspendida"
    else:
        core._cerrar_carrera_manual_local(carrera, None)
        que, hecho = "CERRADA", "cerrada"
    # Sin decir quien: «suspendida» y ya (Danny, 27 oct 2026).
    if not u.get("demo"):       # la cuenta demo no le avisa al equipo de verdad
        core.notificar_evento_async(
            "carrera_suspendida" if datos.suspender else "accion_dueno",
            "%s #%s: carrera %s" % (datos.hipodromo_nombre, datos.numero, que),
            None, "Para todos los clientes.")
    return {"ok": True, "mensaje": "%s #%s: %s para todos los clientes."
                                   % (datos.hipodromo_nombre, datos.numero, hecho)}


@app.post("/api/staff/carrera/reabrir")
def staff_reabrir_carrera(datos: CarreraStaffIn, u: dict = Depends(solo_staff)):
    """Vuelve a abrir, para TODOS los clientes, una carrera cerrada a mano.

    Danny (28 oct 2026): cerrar es reversible mientras no arranque. Va aparte de
    `/api/staff/carrera` -que usa `suspender` como interruptor- porque reabrir no
    es "lo contrario" de ninguna de las dos: suspender NO tiene vuelta atras, y
    mezclarlo en el mismo sitio invitaria a ofrecerla.
    """
    if not _verificar_clave_staff(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = _carrera_con_su_hora(datos)
    se_puede, motivo = core.carrera_reabrible(carrera)
    if not se_puede:
        raise HTTPException(400, motivo)
    core.reabrir_carrera(carrera)
    if not u.get("demo"):
        core.notificar_evento_async(
            "accion_dueno",
            "%s #%s: carrera ABIERTA otra vez" % (datos.hipodromo_nombre, datos.numero),
            None, "Para todos los clientes.")
    return {"ok": True, "mensaje": "%s #%s: vuelve a estar abierta para todos."
                                   % (datos.hipodromo_nombre, datos.numero)}


class PistaReabrirIn(BaseModel):
    track_codigo: str
    hipodromo_nombre: str = ""
    password: str


# REABRIR TODA LA PISTA DE UN GOLPE.
#
# Danny (29 oct 2026): "cuando yo CIERRO todas las carreras de un hipodromo,
# para reabrirlas solo me deja reabrirlas una a una... el boton de «Cerrar
# todas» debe suplantarse por uno que diga «Reabrir todas»".
#
# Hacia falta porque al cerrarlas todas el boton de cerrar se queda sin nada que
# hacer: `ya_corrio` vale `not abierta`, asi que una cerrada a mano cuenta como
# corrida. La unica salida era carrera por carrera, con una clave cada vez.
#
# CUALES SE REABREN LO DECIDE EL SERVIDOR, no el telefono: se vuelve a pedir la
# lista con `staff_carreras_cerrables` y se toman las que ella marca
# `cerrada_global`. Mandar la lista desde el cliente -como hace `/api/staff/pista`-
# dejaria que el pedido nombrara carreras que el que llama no esta viendo.
@app.post("/api/staff/pista/reabrir")
def staff_pista_reabrir(datos: PistaReabrirIn, u: dict = Depends(solo_staff)):
    if not _verificar_clave_staff(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    hips = staff_carreras_cerrables(u)
    h = next((x for x in hips
              if str(x.get("codigo") or "") == str(datos.track_codigo)), None)
    cerradas = [c for c in ((h or {}).get("carreras") or []) if c.get("cerrada_global")]
    _nom = datos.hipodromo_nombre or (h or {}).get("nombre") or datos.track_codigo
    if not cerradas:
        return {"ok": True, "n": 0,
                "mensaje": "%s no tiene carreras cerradas a mano." % _nom}
    n, saltadas = 0, 0
    for c in cerradas:
        carrera = {"db_carrera_id": c.get("db_id"), "numero": c.get("numero"),
                   "track_codigo": datos.track_codigo,
                   "hora_utc": c.get("hora_utc") or ""}
        se_puede, _motivo = core.carrera_reabrible(carrera)
        if not se_puede:
            saltadas += 1
            continue
        try:
            core.reabrir_carrera(carrera)
            n += 1
        except Exception:
            saltadas += 1
    if n:
        core.notificar_evento_async(
            "accion_dueno",
            "%s: %d carrera(s) ABIERTAS otra vez" % (_nom, n),
            None, "Para todos los clientes.")
    _cola = ("" if not saltadas
             else " %d no se pudieron y siguen cerradas." % saltadas)
    return {"ok": True, "n": n,
            "mensaje": "%s: %d carrera(s) vuelven a estar abiertas para todos.%s"
                       % (_nom, n, _cola)}


@app.post("/api/dueno/cerrar_carrera")
def dueno_cerrar_carrera(datos: CarreraAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = {"db_carrera_id": datos.db_id, "track_codigo": datos.track_codigo, "numero": datos.numero}
    core._cerrar_carrera_manual_local(carrera, datos.local_id, cid)
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "CIERRE CARRERA (móvil)",
                       {"codigo": f"{datos.hipodromo_nombre} #{datos.numero} [{donde}]", "id": datos.db_id}, 0)
    return {"ok": True, "mensaje": f"Carrera #{datos.numero} cerrada en {donde}."}


def _carrera_con_su_hora(datos) -> dict:
    """La carrera del pedido, con su `hora_utc` sacada de la BASE.

    `carrera_reabrible` necesita saber si ya arrancó, y el teléfono no manda la
    hora. Se busca aquí en vez de pedírsela al cliente: la hora es justo el dato
    con el que no se puede confiar en quien llama -mandando una futura se
    reabriría una carrera ya corrida-.
    """
    import sqlite3
    carrera = {"db_carrera_id": datos.db_id, "track_codigo": datos.track_codigo,
               "numero": datos.numero, "hora_utc": ""}
    try:
        conn = sqlite3.connect(core.DB_PATH, timeout=15)
        fila = conn.execute("SELECT hora_utc FROM carreras WHERE id=?",
                            (datos.db_id,)).fetchone()
        conn.close()
        if fila:
            carrera["hora_utc"] = fila[0] or ""
    except Exception:
        pass
    return carrera


@app.post("/api/dueno/reabrir_carrera")
def dueno_reabrir_carrera(datos: CarreraAccionIn, u: dict = Depends(solo_dueno)):
    """Vuelve a abrir una carrera que el dueño habia cerrado.

    Danny (28 oct 2026): cerrar es reversible mientras la carrera no arranque.
    Solo deshace CIERRES: una suspendida no se reabre -ya se devolvio el dinero-.
    """
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = _carrera_con_su_hora(datos)
    se_puede, motivo = core.carrera_reabrible(carrera)
    if not se_puede:
        raise HTTPException(400, motivo)
    core.reabrir_carrera(carrera, datos.local_id, cid)
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "REABRIR CARRERA (móvil)",
                       {"codigo": f"{datos.hipodromo_nombre} #{datos.numero} [{donde}]",
                        "id": datos.db_id}, 0)
    return {"ok": True, "mensaje": f"Carrera #{datos.numero} vuelve a estar abierta en {donde}."}


@app.post("/api/dueno/suspender_carrera")
def dueno_suspender_carrera(datos: CarreraAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    carrera = {"db_carrera_id": datos.db_id, "track_codigo": datos.track_codigo, "numero": datos.numero}
    core._suspender_carrera_manual_local(carrera, datos.hipodromo_nombre, datos.local_id,
                                        motivo=core._MOTIVO_A_MANO, cliente_id=cid)
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "SUSPENSION CARRERA (móvil)",
                       {"codigo": f"{datos.hipodromo_nombre} #{datos.numero} [{donde}]", "id": datos.db_id}, 0)
    return {"ok": True, "mensaje": f"Carrera #{datos.numero} suspendida (reembolso) en {donde}."}


class HipodromoAccionIn(BaseModel):
    track_codigo: str
    hipodromo_nombre: str = ""
    local_id: Optional[int] = None
    password: str


def _carreras_abiertas_de(track_codigo: str):
    """Las carreras ABIERTAS de una pista. El mismo criterio que el escritorio.

    Se filtra por estado_carrera(c) == "open", igual que _suspender_hipodromo en
    StableTrackPro.py: una carrera que ya arranco o que tiene resultados no se
    puede cerrar ni suspender otra vez.
    """
    for h in (core.HIPODROMOS or []):
        if str(h.get("codigo", "")) == str(track_codigo):
            return h, [c for c in h.get("carreras", [])
                       if core.estado_carrera(c) == "open"]
    return None, []


# CERRAR TODAS / SUSPENDER TODAS DE UN HIPODROMO, DESDE EL TELEFONO.
#
# En el escritorio existen desde hace tiempo; en el telefono habia que ir carrera
# por carrera. Estaba anotado como pendiente en el LEEME desde la mudanza: "Faltan
# los botones de Cerrar todas y Suspender todas por hipodromo en la version del
# TELEFONO. En el escritorio ya estan."
#
# Y es justo lo que hace falta fuera del local: si hay que cerrar una pista entera
# —se cayo la fuente, o el hipodromo suspendio la jornada— nadie quiere pulsar
# quince veces desde el celular, y cada pulsacion de mas es una carrera que sigue
# aceptando apuestas.
#
# Reusa las MISMAS funciones del nucleo que el boton de una sola carrera, en un
# bucle. Nada de logica nueva para el dinero.
@app.post("/api/dueno/cerrar_hipodromo")
def dueno_cerrar_hipodromo(datos: HipodromoAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    h, abiertas = _carreras_abiertas_de(datos.track_codigo)
    if not abiertas:
        return {"ok": True, "n": 0, "mensaje": "No hay carreras abiertas en esa pista."}
    _nom = datos.hipodromo_nombre or (h or {}).get("nombre", datos.track_codigo)
    n = 0
    for c in abiertas:
        try:
            core._cerrar_carrera_manual_local(c, datos.local_id, cid)
            n += 1
        except Exception:
            continue
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "CIERRE HIPODROMO COMPLETO (móvil)",
                       {"codigo": f"{_nom} · {n} carreras [{donde}]", "id": 0}, 0)
    return {"ok": True, "n": n,
            "mensaje": f"{n} carrera(s) de {_nom} cerradas en {donde}."}


@app.post("/api/dueno/reabrir_hipodromo")
def dueno_reabrir_hipodromo(datos: HipodromoAccionIn, u: dict = Depends(solo_dueno)):
    """Vuelve a abrir TODAS las que el dueño habia cerrado en esa pista.

    El espejo de `dueno_cerrar_hipodromo`, y por lo mismo que el de una sola
    carrera va aparte: solo deshace CIERRES. Una suspendida no se reabre, que ya
    se devolvio el dinero.

    Cuales se reabren lo decide el servidor: se vuelve a pedir la lista con
    `dueno_carreras_cerrables` -con el alcance de ESTE dueño y ESTE local- y se
    toman las que ella marca `cerrada_aqui`.
    """
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    hips = dueno_carreras_cerrables(datos.local_id, u)
    h = next((x for x in hips
              if str(x.get("codigo") or "") == str(datos.track_codigo)), None)
    cerradas = [c for c in ((h or {}).get("carreras") or []) if c.get("cerrada_aqui")]
    _nom = datos.hipodromo_nombre or (h or {}).get("nombre") or datos.track_codigo
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    if not cerradas:
        return {"ok": True, "n": 0,
                "mensaje": "No hay carreras cerradas por ti en %s." % _nom}
    n, saltadas = 0, 0
    for c in cerradas:
        carrera = {"db_carrera_id": c.get("db_id"), "numero": c.get("numero"),
                   "track_codigo": datos.track_codigo,
                   "hora_utc": c.get("hora_utc") or ""}
        se_puede, _motivo = core.carrera_reabrible(carrera)
        if not se_puede:
            saltadas += 1
            continue
        try:
            core.reabrir_carrera(carrera, datos.local_id, cid)
            n += 1
        except Exception:
            saltadas += 1
    _log_accion_dueno(cid, "REAPERTURA HIPODROMO COMPLETO (móvil)",
                       {"codigo": f"{_nom} · {n} carreras [{donde}]", "id": 0}, 0)
    _cola = ("" if not saltadas
             else " %d no se pudieron y siguen cerradas." % saltadas)
    return {"ok": True, "n": n,
            "mensaje": f"{n} carrera(s) de {_nom} vuelven a estar abiertas en {donde}.{_cola}"}


@app.post("/api/dueno/suspender_hipodromo")
def dueno_suspender_hipodromo(datos: HipodromoAccionIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    if not _verificar_clave_dueno(cid, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    h, abiertas = _carreras_abiertas_de(datos.track_codigo)
    if not abiertas:
        return {"ok": True, "n": 0, "mensaje": "No hay carreras abiertas en esa pista."}
    _nom = datos.hipodromo_nombre or (h or {}).get("nombre", datos.track_codigo)
    # UN SOLO AVISO, igual que en el escritorio. Se marcan ANTES de tocarlas: en
    # cuanto la suspension esta escrita, el primer repintado que pase por
    # estado_carrera hace que cada carrera mande el suyo.
    _nums = [c.get("numero") for c in abiertas]
    try:
        core._marcar_pista_avisada(datos.track_codigo, _nums)
    except Exception:
        pass
    n = 0
    for c in abiertas:
        try:
            core._suspender_carrera_manual_local(c, _nom, datos.local_id,
                                                 datos.track_codigo,
                                                 motivo=core._MOTIVO_A_MANO,
                                                 cliente_id=cid)
            n += 1
        except Exception:
            continue
    try:
        core._avisar_pista_suspendida(datos.track_codigo, _nom, _nums)
    except Exception:
        pass
    donde = f"local {datos.local_id}" if datos.local_id else "TODOS los locales"
    _log_accion_dueno(cid, "SUSPENSION HIPODROMO COMPLETO (móvil)",
                       {"codigo": f"{_nom} · {n} carreras [{donde}]", "id": 0}, 0)
    return {"ok": True, "n": n,
            "mensaje": f"{n} carrera(s) de {_nom} suspendidas (reembolso) en {donde}."}


@app.get("/api/dueno/cierres")
def dueno_cierres(local_id: Optional[int] = None, dias: int = 1,
                   desde: Optional[str] = None, hasta: Optional[str] = None,
                   u: dict = Depends(solo_dueno)):
    """dias=0 con desde/hasta usa el rango exacto (igual que "Personalizado" del
    escritorio); dias=-1 significa "Todo" (sin filtro de fecha)."""
    cid = u["cliente_id"]
    # El periodo se resuelve ANTES de pedir nada, y se pide ya recortado. "Todo"
    # (dias <= 0 y sin fechas) sigue trayendo todo, que es lo que significa.
    _desde, _hasta = desde, hasta
    if not (desde or hasta) and dias > 0:
        _desde = (datetime.now() - timedelta(days=dias - 1)).strftime("%Y-%m-%d")
    tickets = core.load_tickets(cid, desde=_desde, hasta=_hasta)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    cajeros_map = core.listar_cajeros(cid)
    _ESTADOS = list(core.ESTADOS_RESUMEN)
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
        _ap, _pg, _res = core.cuentas_de_tickets([t])
        d["apostado"] += _ap
        d["pagado"] += _pg
        d["resultado"] = d.get("resultado", 0) + _res
    # LO QUE EL CAJERO CONTO DE VERDAD, no solo la cuenta del sistema. Danny (13
    # ago 2026): "el cierre consolidado del Dueño usa los montos confirmados por
    # los cajeros, no los teoricos". Ya estaba en la computadora; faltaba aca.
    _cuadres = {}
    try:
        for _c in core.listar_cuadres(cid, local_id, limite=2000):
            _cuadres[(_c.get("caja_id") or "", str(_c.get("fecha") or "")[:10])] = _c
    except Exception:
        pass

    filas = list(out.values())
    for f in filas:
        f["utilidad"] = f.get("resultado", 0)
        f["apostado_fmt"] = _fmt(f["apostado"]); f["pagado_fmt"] = _fmt(f["pagado"])
        f["utilidad_fmt"] = _fmt(f["utilidad"])
        # Se busca el cuadre mas reciente de esa caja dentro del periodo pedido.
        _mio = [c for (cj, _d), c in _cuadres.items() if cj == f["login"]]
        _mio.sort(key=lambda c: str(c.get("fecha") or ""), reverse=True)
        if _mio:
            _c = _mio[0]
            _dif = float(_c.get("diferencia") or 0)
            f["cerro"] = True
            f["contado"] = float(_c.get("contado") or 0)
            f["contado_fmt"] = _fmt(f["contado"])
            f["diferencia"] = _dif
            f["diferencia_fmt"] = ("cuadró" if abs(_dif) < 0.005
                                   else ("+" if _dif > 0 else "") + _fmt(_dif))
        else:
            # Caja SIN cerrar: no se inventa un cero. Un cero diria que conto y le
            # falto todo, que es lo contrario de "todavia no conto".
            f["cerro"] = False
            f["contado"] = None
            f["contado_fmt"] = "—"
            f["diferencia"] = None
            f["diferencia_fmt"] = "—"
        # Solo los estados con algún ticket, para no saturar la tarjeta de la app.
        f["estados_resumen"] = [{"estado": e, "n": n} for e, n in f["estados"].items() if n]
    return sorted(filas, key=lambda x: x["apostado"], reverse=True)


@app.get("/api/dueno/cierres/patron")
def dueno_patron_descuadres(local_id: Optional[int] = None, dias: int = 30,
                            u: dict = Depends(solo_dueno)):
    """Como cierra cada cajero en los ultimos dias. Lo que importa es el PATRON:
    un descuadre suelto le pasa a cualquiera, el mismo error repetido para el
    mismo lado no."""
    filas = core.patron_descuadres(u["cliente_id"], local_id, dias=dias)
    for f in filas:
        f["total_fmt"] = _fmt(f["total"])
        f["peor_fmt"] = _fmt(f["peor"])
    return filas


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
    # El mismo periodo que la pantalla de cierres, pedido ya recortado.
    _desde, _hasta = desde, hasta
    if not (desde or hasta) and dias > 0:
        _desde = (datetime.now() - timedelta(days=dias - 1)).strftime("%Y-%m-%d")
    tickets = core.load_tickets(cid, desde=_desde, hasta=_hasta)
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]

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
        _ap, _pg, _res = core.cuentas_de_tickets([t])
        d["apostado"] += _ap
        d["pagado"] += _pg
        d["resultado"] = d.get("resultado", 0) + _res
    filas_caja = sorted(por_caja.values(), key=lambda x: x["apostado"], reverse=True)

    emitidos = len(tickets)
    conteo_estado = {}
    for t in tickets:
        e = _estado_ticket(t)
        conteo_estado[e] = conteo_estado.get(e, 0) + 1
    apostado_tot, pagado_tot, utilidad_tot = core.cuentas_de_tickets(tickets)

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
    for _est in core.ESTADOS_RESUMEN:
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
        util_f = f.get("resultado", 0)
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
    fname = "cierre_" + (f"{slug_local}_" if slug_local else "") + core.ahora_colombia().strftime("%Y-%m-%d") + ".pdf"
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
            # `deuda` en crudo además del formateado: la pantalla la sugiere como
            # monto a reportar, y para eso necesita el número, no "$100.000".
            "deuda": core.calcular_deuda_cliente(u["cliente_id"]),
            "deuda_fmt": _fmt(core.calcular_deuda_cliente(u["cliente_id"])),
            # Si pagó de más, el sobrante le queda para el próximo cobro.
            "saldo_favor": core.saldo_a_favor_cliente(u["cliente_id"]),
            "saldo_favor_fmt": _fmt(core.saldo_a_favor_cliente(u["cliente_id"])),
            # El teléfono se guarda en `contacto` (ver CAMPOS_CLIENTE).
            "telefono": cli.get("contacto") or cli.get("telefono") or "",
            # SU código de activación: uno por cliente, no por local.
            "codigo_activacion": (core.codigo_del_dueno(u["cliente_id"]) or {}).get("codigo") or ""}


class PagoReportarIn(BaseModel):
    monto: float
    medio_pago: str = ""
    fecha: str = ""
    nota: str = ""
    # De QUE LOCAL es el pago: cada local tiene su propia deuda.
    local_id: Optional[int] = None
    # O el pago que cubre VARIOS locales de una vez, cada uno con SU forma de
    # pago. Danny (21 ago 2026): "permitirte poner la forma de pago POR LOCAL
    # porque puede ser que sean distintas". Va como UN SOLO reporte para que una
    # confirmacion baje todas las deudas.
    repartos: Optional[List[dict]] = None


@app.post("/api/dueno/pago/reportar")
def dueno_reportar_pago(datos: PagoReportarIn, u: dict = Depends(solo_dueno)):
    """El dueño avisa que ya le pagó a StableTrack.

    NO le baja la deuda: eso lo hace su encargado al confirmarlo con su clave. Si
    bajara acá, cualquiera se borraría su propia deuda diciendo que pagó.
    """
    cid = u["cliente_id"]
    sid = core.reportar_pago_stabletrack(
        cid, datos.monto, medio_pago=(datos.medio_pago or "").strip(),
        fecha=(datos.fecha or "").strip() or None,
        nota=(datos.nota or "").strip(), origen="movil",
        local_id=datos.local_id, repartos=datos.repartos)
    if not sid:
        raise HTTPException(400, "El monto debe ser un número mayor que 0.")
    # Lo que se reporta en un pago repartido es la SUMA de las partes, no el
    # `monto` que vino en el cuerpo (que en ese caso llega en 0).
    _total = datos.monto
    if datos.repartos:
        _total = round(sum(float(r.get("monto") or 0) for r in datos.repartos), 2)
    _log_accion_dueno(cid, "REPORTA PAGO A STABLETRACK", None, _total)
    return {"ok": True,
            "mensaje": f"Le avisamos a tu encargado que pagaste {_fmt(_total)}. "
                       f"Tu deuda baja cuando él lo confirme."}


@app.get("/api/dueno/pagos/reportados")
def dueno_pagos_reportados(u: dict = Depends(solo_dueno)):
    """Lo que el dueño reportó y todavía nadie le confirmó."""
    return [{"id": p["id"], "monto_fmt": _fmt(p["monto"]),
             "medio_pago": p["medio_pago"], "fecha_pago": p["fecha_pago"],
             "nota": p["nota"], "reportado": p.get("fecha", "")}
            for p in core.pagos_reportados(u["cliente_id"], "pendiente")]


class ClaveCambioIn(BaseModel):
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
def dueno_cambiar_clave(datos: ClaveCambioIn, u: dict = Depends(solo_dueno)):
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


@app.get("/api/dueno/locales/{lid}")
def dueno_local(lid: int, u: dict = Depends(solo_dueno)):
    """TODO lo de un local: sus datos, su encargado y SUS NUMEROS.

    Faltaba. La pantalla del telefono lo pedia y el servidor contestaba
    "Not Found", asi que tocar un local no mostraba nada (Danny, 20 ago 2026).

    Los numeros son de HOY y del MES, que es lo que se mira desde el telefono;
    el detalle por periodo esta en el historial y en los cierres de ese local.
    """
    cid = u["cliente_id"]
    loc = _local_del_dueno(cid, lid)
    # De ESE local y del mes en curso, que es lo unico que se pinta aca.
    hoy = core.ahora_colombia().strftime("%Y-%m-%d")
    tickets = core.load_tickets(cid, local_id=lid, desde=hoy[:8] + "01")
    mes = datetime.now().strftime("%Y-%m")

    def _numeros(lista):
        activos = [t for t in lista if not t.get("anulado")]
        apostado, pagado, utilidad = core.cuentas_de_tickets(lista)
        return {"tickets": len(lista), "anulados": len(lista) - len(activos),
                "apostado": apostado, "apostado_fmt": _fmt(apostado),
                "pagado": pagado, "pagado_fmt": _fmt(pagado),
                "utilidad": utilidad, "utilidad_fmt": _fmt(utilidad)}

    cajeros = [d for d in core.listar_cajeros(cid).values()
               if isinstance(d, dict) and d.get("local_id") == lid]
    _cuenta = core.cuenta_de_local(cid, lid)
    return {
        "id": lid,
        "nombre": loc.get("nombre") or "",
        "encargado": loc.get("encargado") or "",
        "direccion": loc.get("direccion") or "",
        "ciudad": loc.get("ciudad") or "",
        "pais": loc.get("pais") or "",
        "telefono": loc.get("telefono") or "",
        "email": loc.get("email") or "",
        "activo": bool(loc.get("activo", 1)),
        "limite_cajeros": loc.get("limite_cajeros") or 0,
        "cajeros": len(cajeros),
        "cajeros_activos": sum(1 for d in cajeros if d.get("activo", True)),
        "telegram_conectado": bool(core.chat_local(cid, lid)),
        # La deuda es DE ESTE LOCAL. La del cliente es la suma de las de todos.
        "deuda": _cuenta["debe"], "deuda_fmt": _fmt(_cuenta["debe"]),
        "saldo_favor": _cuenta["saldo_favor"],
        "saldo_favor_fmt": _fmt(_cuenta["saldo_favor"]),
        "hoy": _numeros([t for t in tickets if (t.get("fecha") or "").startswith(hoy)]),
        "mes": _numeros([t for t in tickets if (t.get("fecha") or "").startswith(mes)]),
    }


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


class ClaveConfirmIn(BaseModel):
    """Solo la clave, para confirmar quien eres antes de algo que no se deshace."""
    password: str


# ── Configuracion POR LOCAL ──────────────────────────────────────────────────
# Danny: dos locales del mismo dueño no tienen por que tener las mismas
# condiciones ni querer los mismos avisos. La configuracion salio del perfil
# general y vive en cada local.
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
def dueno_regenerar_codigo_local(lid: int, datos: ClaveConfirmIn,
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




class ClaveDuenoIn(BaseModel):
    clave: str




# ── Dueño · hipódromos permitidos ─────────────────────────────────────────────


class HipodromosIn(BaseModel):
    codigos: list[str]




# No hay "configuracion del negocio": TODO es por local. La pantalla general y
# su endpoint /api/dueno/config se borraron — hasta el incentivo, que era lo
# ultimo que quedaba ahi, vive ahora en cada local (Danny, 20 ago 2026:
# "TODO ES POR LOCAL, no hay nada que sea de todo el negocio").


# ── Avisos del chat UNIFICADO del dueño ──────────────────────────────────────
# Los del CHAT DE CADA LOCAL van por /api/dueno/locales/{lid}/config. Estos son
# los del chat que recibe todos los locales juntos, el de "Mi cuenta". Tienen su
# propia puerta a proposito: antes colgaban de /api/dueno/config, y al recortar
# esa pantalla a solo el incentivo el boton de avisos se quedaba sin nada que
# leer ni donde guardar.
@app.get("/api/dueno/avisos")
def dueno_avisos(u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    alertas = core.alertas_config(cid)
    return {"alertas": [{"tipo": t, "etiqueta": etq, "umbral_label": ul,
                         "on": alertas[t]["on"], "umbral": alertas[t]["umbral"]}
                        for t, etq, _tu, ul, _ud in core.ALERTAS_CATALOGO]}


class AvisosIn(BaseModel):
    alertas: list[dict] = []


@app.post("/api/dueno/avisos")
def dueno_guardar_avisos(datos: AvisosIn, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    cfg = {}
    for a in datos.alertas:
        t = (a or {}).get("tipo")
        if t:
            cfg[t] = {"on": bool(a.get("on")), "umbral": float(a.get("umbral") or 0)}
    core.neg_set(cid, "alertas_config", cfg)
    _log_accion_dueno(cid, "AVISOS (móvil)", "cambiados desde el teléfono")
    return {"ok": True}


# Los TOPES DE POOL se manejan solo desde la computadora: son por hipódromo y por
# carrera, y en una pantalla de teléfono resultaban demasiado enredados de usar.
# Los que ya estén puestos siguen aplicándose igual; simplemente no se editan acá.


# ── Soporte (chat con el equipo) ──────────────────────────────────────────────
class MensajeIn(BaseModel):
    texto: str


@app.get("/api/dueno/ayuda")
def dueno_ayuda(u: dict = Depends(solo_dueno)):
    """Preguntas frecuentes + a quien llamar. El chat de soporte se elimino.

    Las preguntas salen de core.PREGUNTAS_FRECUENTES, el MISMO catalogo que usa
    la computadora: escrito dos veces, tarde o temprano una version contesta una
    cosa y la otra, otra.
    """
    cid = u["cliente_id"]
    return {
        "contacto": core.contacto_del_cliente(cid),
        "categorias": [{"nombre": cat,
                        "preguntas": [{"q": q, "r": r} for q, r in preguntas]}
                       for cat, preguntas in core.PREGUNTAS_FRECUENTES],
    }


# ── SUPERADMIN ────────────────────────────────────────────────────────────────
@app.get("/api/superadmin/resumen")
def sa_resumen(u: dict = Depends(solo_superadmin)):
    """KPIs del panel principal: n° de clientes, tickets, apostado, deuda de clientes
    de administradores, deuda de clientes directos del superadmin, deuda total, y
    lo que le debemos a los vendedores."""
    clientes = core.listar_clientes()
    n_cli = len(clientes)
    n_act = sum(1 for c in clientes if c.get("habilitado", 1))
    total_tk = total_ap = 0.0
    for c in clientes:
        # SIN TRAER LOS TICKETS. Esto es un contador y una suma, y la base las
        # hace sola. Antes era cargar el historial COMPLETO de cada cliente, uno
        # tras otro, para pintar dos numeros.
        n_tickets_cli = core.contar_tickets(c["id"])
        apostado = core.apostado_de_cliente(c["id"])
        total_tk += n_tickets_cli
        total_ap += apostado
    deuda_total = sum(core.calcular_deuda_cliente(c["id"]) for c in clientes)
    # (Habia aqui un `deuda_vendedores` que sumaba lo que cada Admin debe hacia
    # arriba: se calculaba —una consulta por Admin, en cada carga— y no se
    # devolvia en ningun campo. Nadie lo echaba de menos porque no se veia.)
    n_pend = len(core.listar_solicitudes("pendiente"))
    deuda_directos = core.deuda_clientes_superadmin()
    deuda_admins = core.deuda_clientes_admin()
    # CUANTO VA GANANDO ESTA SEMANA. Danny (21 ago 2026): es OTRA pregunta que la
    # deuda — "aunque reporten un pago, el cuanto vas ganando no baja porque
    # representa solo la semana actual". Lunes 00:00 a domingo 23:59.
    _gano = core.ganancia_semana("superadmin")
    _l, _d = core.semana_actual()
    #
    # SIN "por cobrar a los admins": el reparto interno salio del programa, asi
    # que el Superadmin NO le cobra nada a un Admin. Danny: "lo de reportar pago
    # y confirmar pago es solo entre admin/superadmin y cliente".
    _r = {
        "clientes": n_cli, "clientes_activos": n_act, "tickets": int(total_tk),
        "apostado_fmt": _fmt(total_ap),
        "gano_semana": _gano, "gano_semana_fmt": _fmt(_gano),
        "semana_desde": _l.strftime("%d/%m"), "semana_hasta": _d.strftime("%d/%m"),
        "deuda_directos": deuda_directos, "deuda_directos_fmt": _fmt(deuda_directos),
        "deuda_admins": deuda_admins, "deuda_admins_fmt": _fmt(deuda_admins),
        "deuda_total": deuda_total, "deuda_total_fmt": _fmt(deuda_total),
        "notificaciones_pendientes": n_pend,
    }
    if _hay_otra_moneda():
        # Con clientes en pesos y en dolares, cada total por moneda.
        _r["apostado_fmt"] = _total_txt(lambda: sum(core.apostado_de_cliente(c["id"])
                                                   for c in core.listar_clientes()))
        _r["gano_semana_fmt"] = _total_txt(lambda: core.ganancia_semana("superadmin"))
        _r["deuda_directos_fmt"] = _total_txt(core.deuda_clientes_superadmin)
        _r["deuda_admins_fmt"] = _total_txt(core.deuda_clientes_admin)
        _r["deuda_total_fmt"] = _total_txt(lambda: sum(core.calcular_deuda_cliente(c["id"])
                                                      for c in core.listar_clientes()))
    return _r


# NADIE LA LLAMA (revisado el 31 ago 2026). La pantalla "Pagos" del telefono se
# rehizo el 21 ago y ahora usa /historial_cobros; esta quedo suelta. NO se borra
# porque filtra mas fino que su reemplazo (por fecha, por cliente y por nombre de
# quien lo trajo) y esa capacidad puede hacer falta. Pero OJO si algun dia se
# vuelve a enganchar: seria la segunda pantalla contando los mismos pagos de otra
# manera, que es justo lo que se quito.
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
            "cliente_id": p.get("cliente_id"),
            "monto_fmt": _fmt_de(p.get("cliente_id"), p.get("monto", 0)),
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
            "pais": core.pais_normalizado(c.get("pais")),
            "deuda_fmt": _fmt_de(c["id"], core.calcular_deuda_cliente(c["id"])),
            "saldo_favor": core.saldo_a_favor_cliente(c["id"]),
            "saldo_favor_fmt": _fmt_de(c["id"], core.saldo_a_favor_cliente(c["id"])),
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
    """Cuánto le tiene que entregar cada Admin, y cuánto ya entregó.

    Con `cuenta_vendedor` salía todo en cero: esa cuenta la cartera por
    `clientes_de_vendedor`, y los clientes de un Admin no cuelgan de ningún
    vendedor. La cuenta buena de un Admin es `cuenta_de("admin", …)`."""
    out = []
    for a in core.listar_admins():
        c = core.cuenta_de("admin", a["id"])
        if _hay_otra_moneda():
            for k in ("debo_total", "entregado", "pendiente_confirmar", "debo"):
                c[k + "_txt"] = _total_txt(lambda k=k, i=a["id"]: core.cuenta_de("admin", i)[k],
                                           core.clientes_visibles("admin", a["id"]))
        out.append({
            "vendedor_id": a["id"], "nombre": core._nombre_vendedor(a["id"]),
            "clientes": c["clientes"],
            "para_stabletrack_fmt": c.get("debo_total_txt") or _fmt(c["debo_total"]),
            "entregado_confirmado_fmt": c.get("entregado_txt") or _fmt(c["entregado"]),
            "entregado_pendiente": c["pendiente_confirmar"],
            "entregado_pendiente_fmt": c.get("pendiente_confirmar_txt") or _fmt(c["pendiente_confirmar"]),
            "debe_entregar": c["debo"], "debe_entregar_fmt": c.get("debo_txt") or _fmt(c["debo"]),
        })
    return sorted(out, key=lambda x: x["debe_entregar"], reverse=True)


@app.get("/api/superadmin/cobranza")
def sa_cobranza(u: dict = Depends(solo_superadmin)):
    """Lo que deben TODOS los clientes, en vivo. Por cada cliente: su deuda total,
    cuánto de eso es la comisión fija de StableTrack y quién lo lleva."""
    por_id = {c["id"]: c for c in core.listar_clientes()}
    filas = []
    for d in core.desglose_clientes():
        cli = por_id.get(d["cliente_id"], {})
        f = _fila_desglose(d, cli)
        # La clave se sigue llamando "vendedor" porque la lee la pantalla, pero lo
        # que trae es quién lo lleva: un Admin, o el propio superadmin.
        f["vendedor"] = core.encargado_de_cliente(d["cliente_id"], cli)[2]
        filas.append(f)
    filas.sort(key=lambda x: x["debe"], reverse=True)
    ds = core.desglose_clientes()
    _r = {
        "pct_stabletrack": core.pct_stabletrack(),
        "total_deuda_fmt": _fmt(sum(d["debe"] for d in ds)),
        "total_para_stabletrack_fmt": _fmt(sum(d["generado_stabletrack"] for d in ds)),
        "total_cobrado_fmt": _fmt(sum(d["cobrado"] for d in ds)),
        "clientes": filas,
    }
    if _hay_otra_moneda():
        for k, campo in (("total_deuda_fmt", "debe"),
                         ("total_para_stabletrack_fmt", "generado_stabletrack"),
                         ("total_cobrado_fmt", "cobrado")):
            _r[k] = _total_txt(lambda c=campo: sum(d[c] for d in core.desglose_clientes()))
    return _r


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
    # LEER, no respirar. El latido sigue vivo mientras el daemon espera el login,
    # asi que preguntarselo a el daba "Stake bien" con Stake parado. Ver
    # core._stake_salud.
    stake_ok, stake_motivo = core._stake_salud()
    # Cartelera de MAÑANA: llega con anticipación y se guarda, pero no se publica
    # hasta las 7 am del día que corre. Acá se muestra lo precargado —sin ese
    # filtro— porque es justamente el diagnóstico: saber si ya llegó o no.
    from datetime import datetime as _dt, timedelta as _td
    _man = (_dt.now() + _td(days=1)).strftime("%Y-%m-%d")
    try:
        _pistas_man = core.cartelera_futura(_man)
        _cars_man = core.carreras_futuras(_man)
    except Exception:
        _pistas_man, _cars_man = [], {}
    try:
        _publicada = bool(core.cartelera_publicable())
        _lentas = core.pistas_sin_cierre_rapido()
    except Exception:
        _publicada, _lentas = False, []
    # LAS MISMAS PALABRAS QUE EL ESCRITORIO Y QUE TELEGRAM.
    #
    # Los campos sueltos de abajo (tvg, twinspires, ...) se dejan porque hay
    # pantallas que ya los leen, pero la lista de fuentes es la que se pinta: sale
    # de core.estado_fuentes(), el único sitio que decide el veredicto y escribe
    # las frases. Antes el JavaScript se inventaba las suyas y no coincidían.
    try:
        _fuentes = core.estado_fuentes()
    except Exception:
        _fuentes = []
    return {
        "fuentes": _fuentes,
        "tvg": {"ok": tvg_ok},
        "twinspires": {"ok": ts_ok, "hace_seg": ts_edad},
        "resultados": {"ok": res_ok, "hace_seg": res_edad},
        "stake": {"receptor_vivo": receptor_ok, "latido_hace_seg": latido,
                  "ok": stake_ok, "motivo": stake_motivo},
        "manana": {
            "fecha": _man,
            "pistas": _pistas_man,
            "n_pistas": len(_pistas_man),
            "carreras": {k: len(v) for k, v in _cars_man.items()},
            "n_carreras": sum(len(v) for v in _cars_man.values()),
        },
        # Si la de HOY ya se puede mostrar (7 am) o todavía está esperando.
        "hoy_publicada": _publicada,
        "hora_publicar": core.HORA_PUBLICAR_CARTELERA,
        # Pistas de hoy que van a cerrar TARDE. Estaba calculado y no lo mostraba
        # ninguna pantalla; es como Danny se entero de lo de Delta Downs.
        "pistas_lentas": _lentas,
    }


@app.get("/api/superadmin/salud")
def sa_salud(u: dict = Depends(solo_superadmin)):
    return _salud_sistema()


# ── SUPERADMIN — gestión de clientes ───────────────────────────────────────────
def _referidos_de(cid, cli) -> dict:
    """Quien lo refirio, sus afiliados (los que el trajo) con su cupon y el
    descuento de hoy. Ver core.cupones_de."""
    ref = None
    try:
        rid = int(cli.get("referido_de") or 0)
        if rid:
            r_ = next((c for c in core.listar_clientes() if c["id"] == rid), None)
            ref = (r_.get("nombre_negocio") or r_.get("usuario")) if r_ else None
    except Exception:
        ref = None
    return {"referido_de_nombre": ref, "afiliados": core.cupones_de(cid),
            "descuento_referidos": core.descuento_referidos(cid)}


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
    # Si pago de mas, el sobrante le queda para el proximo cobro. Sin esto la
    # ficha decia "deuda $0" igual que un cliente al dia.
    out["saldo_favor"] = core.saldo_a_favor_cliente(cid)
    out["saldo_favor_fmt"] = _fmt(out["saldo_favor"])
    # Se CUENTA, no se lee de la columna: el dato guardado se escribía a mano y se
    # quedaba viejo en cuanto se agregaba o quitaba un local.
    out["num_locales"] = len(core.listar_locales(cid))
    # Cuantos PUEDE tener (lo que se edita en «Locales permitidos»).
    out["locales_permitidos"] = core.locales_permitidos(cli)
    # Quién lo lleva hoy. Faltaba, y por eso la pantalla de transferir decía
    # "Hoy lo lleva —" en vez del nombre: el dato nunca llegaba.
    out["encargado"] = core.encargado_de_cliente(cid, cli)[2]
    out["pct_editable"] = core.puede_cambiar_pct("superadmin", cli)
    out["pct_motivo"] = core.motivo_deuda_pct(cli)
    out["pct_min"] = core.PCT_CLIENTE_MIN
    out["pct_max"] = core.PCT_CLIENTE_MAX
    out.update(_referidos_de(cid, cli))
    return out


class LocalCrearIn(BaseModel):
    nombre: str
    limite_cajeros: int = 3
    encargado: str = ""
    telefono: str = ""
    porcentaje: Optional[float] = None


@app.post("/api/superadmin/clientes/{cid}/local")
def sa_crear_local(cid: int, datos: LocalCrearIn, u: dict = Depends(solo_superadmin)):
    """Agrega un local a cualquier cliente. Los cajeros se definen POR LOCAL."""
    if not datos.nombre.strip():
        raise HTTPException(400, "El local necesita un nombre.")
    try:
        lid = core.crear_local(cid, datos.nombre.strip(), datos.limite_cajeros or 3,
                               telefono=datos.telefono, encargado=datos.encargado,
                               porcentaje=datos.porcentaje)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    if not lid:
        raise HTTPException(400, "No se pudo crear el local.")
    return {"ok": True, "id": lid}


@app.get("/api/superadmin/clientes/{cid}/locales")
def sa_cliente_locales(cid: int, u: dict = Depends(solo_superadmin)):
    return core.listar_locales(cid)


# ── Editar un local desde el teléfono (Superadmin y Admin) ────────────────────
# Existía en la computadora y no acá. El campo que importa es `porcentaje`: el %
# por ticket de ESE local, que puede no ser el del cliente. NULL = hereda el del
# cliente. El Admin lo VE pero no lo escribe: la regla es que solo el Superadmin
# mueve porcentajes.
class LocalEditarSAIn(BaseModel):
    nombre: str = ""
    encargado: str = ""
    direccion: str = ""
    ciudad: str = ""
    pais: str = ""
    telefono: str = ""
    email: str = ""
    limite_cajeros: int = 0
    # None = vaciarlo para que herede el del cliente. No es "no lo mandaron":
    # el formulario manda siempre el campo.
    porcentaje: Optional[float] = None
    dia_cobro: Optional[int] = None     # -1 = el del cliente; None = no se toca


def _campos_local(datos: "LocalEditarSAIn", con_porcentaje: bool) -> dict:
    """Convierte el formulario en los campos que espera `core.actualizar_local`."""
    if not datos.nombre.strip():
        raise HTTPException(400, "El nombre del local no puede quedar vacío.")
    campos = datos.model_dump()
    pct = campos.pop("porcentaje", None)
    if con_porcentaje:
        # LA BANDA PACTADA, no "entre 0 y 100". El comentario de abajo decia que
        # corria "la MISMA regla que al del cliente" y era mentira: pasaba
        # cualquier numero. Ahora es literalmente la misma funcion que usa la
        # computadora, asi que las dos versiones no pueden aceptar cosas distintas.
        if pct is None:
            campos["porcentaje"] = None
        else:
            ok, valor, motivo = core.pct_cliente_valido(pct)
            if not ok:
                raise HTTPException(400, motivo)
            campos["porcentaje"] = valor
    if not campos.get("limite_cajeros"):
        campos.pop("limite_cajeros", None)
    if campos.get("dia_cobro") is None:
        campos.pop("dia_cobro", None)
    return campos


@app.get("/api/superadmin/locales/{lid}")
def sa_ver_local(lid: int, u: dict = Depends(solo_superadmin)):
    for c in core.listar_clientes():
        for l in core.listar_locales(c["id"]):
            if l["id"] == lid:
                l["pct_cliente"] = c.get("porcentaje", 0) or 0
                l["pct_editable"] = True
                l["dia_cobro_txt"] = (core.nombre_dia_cobro(l.get("dia_cobro"))
                                      if l.get("dia_cobro") is not None and int(l["dia_cobro"]) >= 0 else
                                      "como el cliente (%s)" % core.nombre_dia_cobro(c.get("dia_cobro")))
                # La banda viaja con el local para que el telefono la muestre y la
                # exija igual que la computadora, sin repetir los numeros aca.
                l["pct_min"] = core.PCT_CLIENTE_MIN
                l["pct_max"] = core.PCT_CLIENTE_MAX
                return l
    raise HTTPException(404, "No existe ese local.")


@app.put("/api/superadmin/locales/{lid}")
def sa_editar_local(lid: int, datos: LocalEditarSAIn, u: dict = Depends(solo_superadmin)):
    # El % del local es el que se le cobra al cliente: le corre la MISMA regla que
    # al del cliente. Solo se revisa si de verdad lo están cambiando, para no
    # bloquear la corrección de un teléfono o una dirección.
    campos = _campos_local(datos, con_porcentaje=True)
    _actual = next((l for c in core.listar_clientes()
                    for l in core.listar_locales(c["id"]) if l["id"] == lid), None)
    if _actual and campos.get("porcentaje") != _actual.get("porcentaje"):
        _cli = next((c for c in core.listar_clientes()
                     if c["id"] == _actual.get("cliente_id")), None)
        _mot = core.motivo_deuda_pct(_cli)
        if _mot:
            raise HTTPException(409, _mot)
    core.actualizar_local(lid, **campos)
    return {"ok": True}


class LocalActivoIn(BaseModel):
    activo: bool
    password: str = ""


@app.post("/api/superadmin/locales/{lid}/activo")
def sa_local_activo(lid: int, datos: LocalActivoIn, u: dict = Depends(solo_superadmin)):
    if not _clave_sa_ok(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    try:
        core.set_local_activo(lid, datos.activo)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))   # el motivo, no un 500
    return {"ok": True}


@app.post("/api/admin/locales/{lid}/activo")
def admin_local_activo(lid: int, datos: LocalActivoIn, u: dict = Depends(solo_admin)):
    # El Admin SI puede cortar un local de su cartera —es la urgencia del dia a
    # dia— pero NO puede eliminar nada: eso es del Superadmin.
    _local_en_cartera_admin(u["admin_id"], lid)
    if not core._verificar_password_vendedor_id(u["admin_id"], datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    try:
        core.set_local_activo(lid, datos.activo)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))   # el motivo, no un 500
    return {"ok": True}


# ── FACTURAS Y PERIODO EN CURSO ───────────────────────────────────────────────
# El Superadmin y el Admin (de su cartera) las ven y las DESCARGAN en PDF; el
# dueño las VE, sin descargar. Danny (13 nov 2026): "el dueño no puede
# descargarla, solo puede verla, admin y superadmin son quienes pueden
# descargarla".

def _cliente_del_local(lid: int):
    for c in core.listar_clientes():
        for l in core.listar_locales(c["id"]):
            if l["id"] == lid:
                return c["id"]
    raise HTTPException(404, "No existe ese local.")


def _con_textos(n: dict) -> dict:
    n = dict(n)
    for k in ("vendido", "premios", "reembolsos", "comision", "total_a_pagar",
              "saldo_anterior", "favor_anterior", "saldo_favor"):
        if k in n:
            n[k + "_fmt"] = core.formato_monto(n.get(k) or 0)
    r = float(n.get("resultado") or 0)
    n["resultado_fmt"] = core.formato_monto(abs(r))
    n["positivo"] = r >= 0
    try:
        _d = datetime.strptime(n["desde"], "%Y-%m-%d %H:%M:%S")
        _h = datetime.strptime(n["hasta"], "%Y-%m-%d %H:%M:%S")
        n["desde_txt"] = _d.strftime("%d/%m/%Y")
        # El periodo llega hasta las 11:59 pm del dia anterior al de cobro.
        n["hasta_txt"] = (_h - timedelta(seconds=1)).strftime("%d/%m/%Y")
        n["cobro_txt"] = "%s %s" % (core.nombre_dia_cobro(_h.weekday()), _h.strftime("%d/%m/%Y"))
        if n.get("creada"):
            n["creada_txt"] = datetime.strptime(n["creada"], "%Y-%m-%d %H:%M:%S").strftime(
                "%d/%m/%Y %I:%M %p")
    except Exception:
        pass
    return n


def _pdf_factura_respuesta(f):
    from fastapi.responses import Response
    return Response(content=core.generar_pdf_factura(f), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="factura_%s.pdf"'
                             % f["numero"]})


@app.get("/api/superadmin/locales/{lid}/periodo")
def sa_periodo_local(lid: int, u: dict = Depends(solo_superadmin)):
    return _con_textos(core.periodo_en_curso(_cliente_del_local(lid), lid))


@app.get("/api/admin/locales/{lid}/periodo")
def admin_periodo_local(lid: int, u: dict = Depends(solo_admin)):
    _local_en_cartera_admin(u["admin_id"], lid)
    return _con_textos(core.periodo_en_curso(_cliente_del_local(lid), lid))


@app.get("/api/superadmin/locales/{lid}/facturas")
def sa_facturas_local(lid: int, u: dict = Depends(solo_superadmin)):
    return {"facturas": [_con_textos(f) for f in core.facturas_de(local_id=lid)]}


@app.get("/api/admin/locales/{lid}/facturas")
def admin_facturas_local(lid: int, u: dict = Depends(solo_admin)):
    _local_en_cartera_admin(u["admin_id"], lid)
    return {"facturas": [_con_textos(f) for f in core.facturas_de(local_id=lid)]}


@app.get("/api/superadmin/facturas/{fid}.pdf")
def sa_factura_pdf(fid: int, u: dict = Depends(solo_superadmin)):
    f = core.leer_factura(fid)
    if not f:
        raise HTTPException(404, "No existe esa factura.")
    return _pdf_factura_respuesta(f)


@app.get("/api/admin/facturas/{fid}.pdf")
def admin_factura_pdf(fid: int, u: dict = Depends(solo_admin)):
    f = core.leer_factura(fid)
    if not f:
        raise HTTPException(404, "No existe esa factura.")
    _local_en_cartera_admin(u["admin_id"], int(f["local_id"]))
    return _pdf_factura_respuesta(f)


@app.get("/api/dueno/facturas/{fid}.pdf")
def dueno_factura_pdf(fid: int, u: dict = Depends(solo_dueno)):
    """El PDF de UNA factura suya, para que lleve su control (Danny, 19 nov
    2026). Es el mismo papel que se le entrega al cliente: no dice si el local
    gano o perdio. Solo las de SU negocio: la de otro cliente no existe para el."""
    f = core.leer_factura(fid)
    if not f or int(f.get("cliente_id") or 0) != int(u["cliente_id"]):
        raise HTTPException(404, "No existe esa factura.")
    return _pdf_factura_respuesta(f)


@app.get("/api/dueno/facturas")
def dueno_facturas(u: dict = Depends(solo_dueno)):
    """Las facturas de sus locales, para verlas y bajarlas en PDF.

    `pagada`: lo que el local lleva pagado HOY cubre todo lo que debia al cierre
    de esa factura. Lo que debia sale de la propia factura (lo pagado hasta
    entonces + lo que le faltaba - lo que tenia a favor), sin recalcular los
    tickets: la lista se repinta cada pocos segundos. Una de $0 (periodo de
    prueba) no debia nada, asi que sale pagada. `mas_nueva`: la ultima de cada
    local. Danny (19 nov 2026): pagadas en gris, la mas nueva en verde y las
    sin pagar en rojo."""
    cid = u["cliente_id"]
    fs = []
    _pagado = {}
    _vista_local = set()
    for f in core.facturas_de(cliente_id=cid):      # de la mas nueva a la mas vieja
        lid = f.get("local_id")
        if lid not in _pagado:
            _pagado[lid] = core.cobrado_de_local(cid, lid)
        pagada = core.factura_pagada(f, _pagado[lid])
        mas_nueva = lid not in _vista_local
        _vista_local.add(lid)
        f = _con_textos(f)
        for k in ("resultado", "resultado_fmt", "positivo"):
            f.pop(k, None)            # la factura del cliente no dice si gano o perdio
        f["pagada"] = bool(pagada)
        f["mas_nueva"] = bool(mas_nueva)
        fs.append(f)
    return {"facturas": fs}


@app.get("/api/admin/locales/{lid}")
def admin_ver_local(lid: int, u: dict = Depends(solo_admin)):
    _local_en_cartera_admin(u["admin_id"], lid)
    for c in core.listar_clientes():
        for l in core.listar_locales(c["id"]):
            if l["id"] == lid:
                l["pct_cliente"] = c.get("porcentaje", 0) or 0
                l["pct_editable"] = False     # el Admin lo lee, no lo cambia
                l["dia_cobro_txt"] = (core.nombre_dia_cobro(l.get("dia_cobro"))
                                      if l.get("dia_cobro") is not None and int(l["dia_cobro"]) >= 0 else
                                      "como el cliente (%s)" % core.nombre_dia_cobro(c.get("dia_cobro")))
                l["pct_min"] = core.PCT_CLIENTE_MIN
                l["pct_max"] = core.PCT_CLIENTE_MAX
                return l
    raise HTTPException(404, "No existe ese local.")


@app.put("/api/admin/locales/{lid}")
def admin_editar_local(lid: int, datos: LocalEditarSAIn, u: dict = Depends(solo_admin)):
    _local_en_cartera_admin(u["admin_id"], lid)
    # con_porcentaje=False: aunque el formulario lo mande, acá se descarta.
    core.actualizar_local(lid, **_campos_local(datos, con_porcentaje=False))
    return {"ok": True}


# (Esta ruta estaba escrita DOS VECES, identica: misma comprobacion y mismo
#  retorno. La otra —la que lleva su explicacion— se queda; esta se quita. No
#  cambiaba nada porque hacian lo mismo, pero dos definiciones de la misma ruta son
#  una trampa: el dia que alguien corrija una, la otra sigue ahi y no se entera.)


class ClienteCrearIn(BaseModel):
    usuario: str
    password: str
    nombre_negocio: str = ""
    nombre: str = ""
    apellido: str = ""
    pais: str = ""
    # El % que paga se pacta con el cliente, dentro de la banda del nucleo. Si no
    # viene, se usa el de siempre.
    porcentaje: Optional[float] = None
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
    _ok, _pct, _mot = core.pct_cliente_valido(
        datos.porcentaje if datos.porcentaje is not None else core.pct_stabletrack())
    if not _ok:
        raise HTTPException(400, _mot)
    try:
        cid = core.crear_cliente(usr, datos.password, datos.nombre_negocio.strip(), _pct,
                                 nombre=datos.nombre.strip(), apellido=datos.apellido.strip(),
                                 pais=datos.pais.strip(), num_locales=datos.num_locales,
                                 num_cajas=datos.num_cajas, contacto=datos.contacto.strip(),
                                 referido_por=datos.referido_por.strip(),
                                 dia_cobro=datos.dia_cobro)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    if cid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    core.actualizar_cliente(cid, email=datos.email.strip(), medios_pago=datos.medios_pago.strip(),
                            notas=datos.notas.strip())
    # Ya NO hay código por-cliente: el cliente nace con su Local Principal, y ESE local
    # trae su código de activación (por local). El dueño activa su cuenta con el código
    # del PRIMER local; después cada local que se agregue aparece con el suyo.
    # El Local Principal nace con el % pactado y el contacto del cliente: el
    # porcentaje ya no se hereda, tiene que quedar escrito en el local.
    lid = core.crear_local(cid, "Local Principal", datos.num_cajas,
                           pais=datos.pais.strip(), telefono=datos.contacto.strip(),
                           encargado=(datos.nombre.strip() or "Encargado"),
                           porcentaje=_pct)
    info = core.codigo_de_local(lid) if lid else None
    return {"ok": True, "id": cid, "codigo": (info or {}).get("codigo")}


class ClienteEditarIn(BaseModel):
    nombre_negocio: Optional[str] = None
    # Cuantos locales puede tener (core.locales_permitidos). Lo pone el Admin o
    # el Superadmin.
    num_locales: Optional[int] = None
    nombre: Optional[str] = None
    apellido: Optional[str] = None
    pais: Optional[str] = None
    dia_cobro: Optional[int] = None
    # El % pactado con el cliente. Solo se toca si viene: si la pantalla no lo
    # manda, el valor guardado queda intacto. Mandar un valor por defecto es lo que
    # antes le pisaba el porcentaje al cliente al editarle cualquier otra cosa.
    porcentaje: Optional[float] = None
    email: Optional[str] = None
    contacto: Optional[str] = None
    password: Optional[str] = None


def _aplicar_pct(cid, campos, rol):
    # El PORCENTAJE ya no se edita en el cliente: se cobra POR LOCAL, porque dos
    # locales del mismo cliente pueden pagar distinto. Se descarta venga de quien
    # venga —Admin o Superadmin— para que el formulario del cliente no pise el
    # trato de los locales.
    campos.pop("porcentaje", None)
    return campos


@app.put("/api/superadmin/clientes/{cid}")
def sa_editar_cliente(cid: int, datos: ClienteEditarIn, u: dict = Depends(solo_superadmin)):
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    campos = _aplicar_pct(cid, campos, "superadmin")
    ok, mot = core.actualizar_cliente(cid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


class HabilitadoIn(BaseModel):
    habilitado: bool
    # Para INHABILITAR hace falta la clave, igual que en la computadora
    # (SuperAdminApp._cambiar_estado). Habilitar es directo.
    password: str = ""


def _clave_para_inhabilitar(u: dict, datos: "HabilitadoIn"):
    """Inhabilitar apaga TODAS las cajas de un negocio, o deja a un Admin sin
    entrar: en la pagina se hacia con un toque, sin preguntar nada, y en la
    computadora siempre pide la clave. Encontrado recorriendo la pagina el
    26 oct 2026 -el recorrido apago al Negocio A y al Admin de un toque-."""
    if datos.habilitado:
        return
    if u.get("rol") == "admin":
        ok = core._verificar_password_vendedor_id(u["admin_id"], datos.password)
    else:
        ok = _clave_sa_ok(u, datos.password)
    if not ok:
        raise HTTPException(400, "Para inhabilitar hay que poner tu contraseña, y esa no es.")


@app.post("/api/superadmin/clientes/{cid}/habilitado")
def sa_cliente_habilitado(cid: int, datos: HabilitadoIn, u: dict = Depends(solo_superadmin)):
    _clave_para_inhabilitar(u, datos)
    core.set_cliente_habilitado(cid, datos.habilitado)
    return {"ok": True}


@app.post("/api/superadmin/clientes/{cid}/eliminar")
def sa_eliminar_cliente(cid: int, datos: ClaveConfirmIn, u: dict = Depends(solo_superadmin)):
    if not _clave_sa_ok(u, datos.password):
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


@app.get("/api/superadmin/clientes/{cid}/codigo_dueno")
def sa_codigo_dueno(cid: int, u: dict = Depends(solo_superadmin)):
    """EL código de activación del cliente: uno solo, el del dueño (los locales no
    tienen código; los cajeros entran con su clave)."""
    if not any(c["id"] == cid for c in core.listar_clientes()):
        raise HTTPException(404, "Cliente no encontrado.")
    return {"codigo": (core.codigo_del_dueno(cid) or {}).get("codigo") or ""}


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


def _nombre_local(cliente_id, local_id) -> str:
    """Nombre del local de un ticket. Los tickets viejos tienen local_id en None
    (se creaban sin local); ahí no hay nada que mostrar."""
    if not local_id:
        return ""
    try:
        for l in core.listar_locales(cliente_id):
            if l.get("id") == local_id:
                return l.get("nombre", "") or ""
    except Exception:
        pass
    return ""


def _ficha_ticket(t: dict) -> dict:
    """TODO lo que se sabe de un ticket, para la ficha que se abre al tocarlo.

    Incluye el PIN: en el teléfono lo ven el Superadmin y el Admin, igual que en
    la computadora. El cajero NO — su pantalla nunca muestra el PIN.
    """
    estado = _estado_ticket(t)
    return {
        "codigo":      t.get("codigo", ""),
        "pin":         t.get("pin", ""),
        # Para MOSTRAR, en la hora del pais del cliente (Venezuela: +1 h).
        "fecha":       core.fecha_de_cliente(t.get("cliente_id"), t.get("fecha", "")),
        "hipodromo":   t.get("hipodromo", ""),
        "tipo":        t.get("tipo", ""),
        "carrera_num": core.texto_carrera_ticket(t),   # el TRAMO en los picks
        # Los números, como texto. En crudo esto es una lista de objetos y en la
        # pantalla del teléfono salía ilegible.
        "caballos":    core._caballos_nums(t) or "",
        # El TOTAL apostado: en una exacta, un box o un pick `monto` es lo de
        # UNA jugada (igual que en el escritorio, ver cuentas_de_tickets).
        # En la moneda en que SE HIZO (Venezuela: Bs con su tasa, o US$).
        "monto_fmt":   core.monto_del_ticket(t, t.get("total_apuesta") or t.get("monto", 0)),
        # El premio solo mientras falta pagarlo o es un estimado: ya pagado va en
        # "movimiento" (Pago), y uno perdedor o anulado no tiene premio.
        "premio_fmt":  (core.monto_del_ticket(t, t.get("premio", 0))
                        if estado in ("PENDIENTE", "ABIERTO") and t.get("premio") else ""),
        # Lo que se le entrego al apostador, igual que en el escritorio (ver
        # pagado_al_apostador).
        "movimiento":  (core.monto_del_ticket(t, core.pagado_al_apostador(estado, t.get("premio", 0)))
                        if core.pagado_al_apostador(estado, t.get("premio", 0)) else ""),
        "cajero":      t.get("cajero_nombre", ""),
        "id_caja":     t.get("caja_num", "") or t.get("num_caja", ""),
        "local":       _nombre_local(t.get("cliente_id"), t.get("local_id")),
        "estado":      estado,
    }


class TicketEliminarIn(BaseModel):
    cliente_id: int
    codigo: str
    password: str


@app.post("/api/superadmin/ticket/eliminar")
def sa_eliminar_ticket(datos: TicketEliminarIn, u: dict = Depends(solo_superadmin)):
    """Borra un ticket a mano, sin esperar a que un cliente lo pida.

    Antes solo se podía borrar aprobando la solicitud que mandaba el dueño; si
    el dueño no la mandaba, no había forma. Sigue siendo EXCLUSIVO del
    Superadmin —igual que aprobar la solicitud— y pide la clave, porque es
    permanente y no se puede deshacer.
    """
    if not _clave_sa_ok(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    _puede_tocar_cliente(u, datos.cliente_id)
    codigo = (datos.codigo or "").strip()
    if not codigo:
        raise HTTPException(400, "Falta el código del ticket.")
    _t = next(iter(core.load_tickets(datos.cliente_id, codigo=codigo)), None)
    if not core.eliminar_ticket_db(codigo, datos.cliente_id):
        raise HTTPException(404, "Ese ticket ya no existe.")
    _orden_para_la_caja(datos.cliente_id, codigo, "eliminar",
                        {"fecha": (_t or {}).get("fecha", "")})
    return {"ok": True, "mensaje": f"Ticket {codigo} eliminado."}


_TANDA_BUSQUEDA = 2000


def _buscar_por_tandas(cid, sirve, limite):
    """Los `limite` tickets mas nuevos del cliente que cumplan `sirve(t)`.

    Antes se traia el historial ENTERO del cliente a memoria para filtrarlo.
    Medido el 26 oct 2026 (medir_memoria_tickets.py): con 20.000 tickets por
    cliente, buscar uno subia el servidor de 90 a 142 MB, y eso crece con cada
    dia de historial. Aca se recorre de lo mas nuevo a lo mas viejo, de a 2.000,
    y se para en cuanto hay suficientes: la memoria ya no depende de los años.
    """
    hallados, cursor = [], None
    while len(hallados) < limite:
        tanda = core.load_tickets(cid, limite=_TANDA_BUSQUEDA, antes_de_id=cursor)
        if not tanda:
            break
        hallados.extend(t for t in reversed(tanda) if sirve(t))
        if len(tanda) < _TANDA_BUSQUEDA:
            break
        cursor = tanda[0]["id"]
    return hallados[:limite]


@app.get("/api/superadmin/clientes/{cid}/tickets")
def sa_cliente_tickets(cid: int, local_id: Optional[int] = None, estado: Optional[str] = None,
                       buscar: Optional[str] = None, limite: int = 100,
                       u: dict = Depends(solo_superadmin)):
    q = (buscar or "").strip().lower()

    def sirve(t):
        if local_id and t.get("local_id") not in (local_id, None):
            return False
        if q and not (q in str(t.get("codigo", "")).lower()
                      or q in str(t.get("hipodromo", "")).lower()):
            return False
        return not (estado and estado != "Todos" and _estado_ticket(t) != estado)

    tickets = _buscar_por_tandas(cid, sirve, limite)
    tickets = sorted(tickets, key=lambda x: x.get("fecha", ""), reverse=True)[:limite]
    # UNA FILA POR JUGADA (Ganador + Place + Show): ver core.agrupar_jugadas.
    return [_ficha_ticket(t) for t in core.agrupar_jugadas(tickets)]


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
    """Alta de un ADMIN. Solo el Superadmin: un Admin nunca crea otro Admin.

    El campo `tipo` sobrevive porque la pantalla lo sigue mandando, pero cualquier
    valor que no sea "admin" se rechaza — el rol Vendedor ya no existe."""
    if datos.tipo != "admin":
        raise HTTPException(400, "Solo se pueden crear Admins: el rol Vendedor ya no existe.")
    if not datos.password:
        raise HTTPException(400, "Un Admin necesita una contraseña.")
    vid = core.crear_vendedor(datos.usuario.strip(), datos.password, nombre=datos.nombre.strip(),
                              apellido=datos.apellido.strip(), email=datos.email.strip(),
                              telefono=datos.telefono.strip(), pais=datos.pais.strip(),
                              porcentaje=core.pct_stabletrack(), tipo="admin")
    if vid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    return {"ok": True, "id": vid}


@app.get("/api/superadmin/equipo")
def sa_equipo(u: dict = Depends(solo_superadmin)):
    """Los Admins, con cuántos clientes lleva cada uno.

    Antes esto devolvía un árbol de dos niveles (cada Admin con SUS vendedores
    colgando). Sin ese rol la jerarquía es de un solo nivel, así que la lista es
    plana. `vendedores_directos` se mantiene en la respuesta, siempre vacía, para
    no romper una pantalla vieja que todavía la lea."""
    admins_out = []
    for a in core.listar_admins():
        admins_out.append({"id": a["id"], "nombre": a.get("nombre") or a["usuario"],
                           "usuario": a["usuario"], "habilitado": bool(a.get("habilitado", 1)),
                           "n_directos": len(core.clientes_visibles("admin", a["id"])),
                           "vendedores": []})
    return {"admins": admins_out, "vendedores_directos": []}


class TransferirIn(BaseModel):
    admin_id: Optional[int] = None   # None = directo del superadmin


def _ficha_vendedor(vid):
    """Todo lo de UN Admin en una sola llamada: sus datos, su cuenta y sus clientes
    con lo que debe cada uno.

    Los números salen de `cuenta_de("admin", …)`, no de `cuenta_vendedor`. Esa
    otra cuenta la cartera por `clientes_de_vendedor`, y los clientes de un Admin
    no cuelgan de ningún vendedor: la ficha salía con "0 cliente(s)", apostado $0
    y ganancia $0 aunque el Admin tuviera tres locales facturando."""
    v = next((x for x in core.listar_vendedores() if x["id"] == vid), None)
    if not v:
        raise HTTPException(404, "Admin no encontrado.")
    cta = core.cuenta_de("admin", vid)
    por_id = {c["id"]: c for c in core.clientes_visibles("admin", vid)}
    clientes = [_fila_desglose(d, por_id[d["cliente_id"]])
                for d in cta["detalle"] if d["cliente_id"] in por_id]
    clientes.sort(key=lambda x: x["debe"], reverse=True)
    return {
        "id": v["id"], "usuario": v["usuario"],
        "nombre": core._nombre_vendedor(vid),
        "apellido": v.get("apellido", ""), "pais": v.get("pais", ""),
        "email": v.get("email", ""), "telefono": v.get("telefono", ""),
        "habilitado": bool(v.get("habilitado", 1)),
        "tipo": v.get("tipo", "admin"),
        "n_clientes": len(clientes),
        "apostado_fmt": _fmt(cta["apostado"]),
        "gana_fmt": _fmt(cta["gano"]),
        "por_cobrar_fmt": _fmt(cta["por_cobrar"]),
        "debe_entregar_fmt": _fmt(cta["debo"]),
        "entregado_fmt": _fmt(cta["entregado"]),
        "pendiente_fmt": _fmt(cta["pendiente_confirmar"]),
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


# Los endpoints de REPARTO se eliminaron: el 66,66/33,34 salio del programa. Lo
# que se lleva son las relaciones cliente-admin y cliente-superadmin; las
# divisiones internas se manejan fuera.
@app.post("/api/superadmin/vendedores/{vid}/habilitado")
def sa_vendedor_habilitado(vid: int, datos: HabilitadoIn, u: dict = Depends(solo_superadmin)):
    _clave_para_inhabilitar(u, datos)
    core.set_vendedor_habilitado(vid, datos.habilitado)
    return {"ok": True}


@app.post("/api/superadmin/vendedores/{vid}/eliminar")
def sa_eliminar_vendedor(vid: int, datos: ClaveConfirmIn, u: dict = Depends(solo_superadmin)):
    if not _clave_sa_ok(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    if not core.eliminar_vendedor(vid):
        raise HTTPException(400, "No se pudo eliminar.")
    return {"ok": True}


# El endpoint de "pagarle al vendedor" se eliminó junto con el modelo viejo: hoy
# la plata va al revés — el vendedor cobra y liquida la comisión de StableTrack,
# que se confirma en /api/superadmin/entregas/{eid}/confirmar.


def _monto_reportado(s) -> float:
    """El monto de un 'pago_reportado', para pre-llenar la casilla de confirmación.

    0 en los demás tipos: su `referencia` es un código de ticket o un usuario, no
    una cifra.
    """
    if s.get("tipo") != "pago_reportado":
        return 0.0
    try:
        return float(json.loads(s.get("referencia") or "{}").get("monto") or 0)
    except Exception:
        return 0.0


def _fila_notificacion(s) -> dict:
    """Una solicitud como la ve la bandeja del móvil (superadmin y admin)."""
    cli = next((c for c in core.listar_clientes() if c["id"] == s.get("cliente_id")), {})
    return {
        "id": s["id"], "tipo": s.get("tipo", ""), "referencia": s.get("referencia", ""),
        "detalle": s.get("detalle", ""), "fecha": s.get("fecha", ""),
        "cliente_id": s.get("cliente_id"),
        "cliente_nombre": cli.get("nombre_negocio") or cli.get("usuario") or "—",
        "monto": _monto_reportado(s),
    }


# ── SUPERADMIN — notificaciones (bandeja) ──────────────────────────────────────
@app.get("/api/superadmin/notificaciones")
def sa_notificaciones(u: dict = Depends(solo_superadmin)):
    out = [_fila_notificacion(s) for s in core.listar_solicitudes("pendiente")]
    return sorted(out, key=lambda x: x["fecha"], reverse=True)


class NotifResolverIn(BaseModel):
    password: str
    nueva_clave: str = ""   # solo para tipo "reset_clave"
    # Solo para "pago_reportado": lo que se RECIBIÓ de verdad, que puede no ser lo
    # que el dueño reportó. Si no viene, se toma el monto reportado.
    monto_real: Optional[float] = None
    medio_real: str = ""


@app.post("/api/superadmin/notificaciones/{sid}/aprobar")
def sa_aprobar_notificacion(sid: int, datos: NotifResolverIn, u: dict = Depends(solo_superadmin)):
    if not _clave_sa_ok(u, datos.password):
        raise HTTPException(400, "Contraseña incorrecta.")
    s = next((x for x in core.listar_solicitudes("pendiente") if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Esa solicitud ya no está pendiente.")
    if s["tipo"] == "eliminar_ticket":
        _cod, _cid = s.get("referencia", ""), s.get("cliente_id")
        _t = next(iter(core.load_tickets(_cid, codigo=_cod)), None) if _cid else None
        if core.eliminar_ticket_db(_cod, _cid) and _cid:
            _orden_para_la_caja(_cid, _cod, "eliminar", {"fecha": (_t or {}).get("fecha", "")})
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
    if s["tipo"] == "pago_reportado":
        # Sin esta rama caía al `resolver_solicitud` de abajo: el pago quedaba
        # "resuelto" y la deuda NO bajaba nunca. El dueño creyendo que pagó, el
        # admin creyendo que lo aprobó, y la plata sin descontarse de ningún lado.
        ok, msg = core.confirmar_pago_reportado(sid, registrado_por="superadmin",
                                                monto_real=datos.monto_real,
                                                medio_real=datos.medio_real)
        if not ok:
            raise HTTPException(400, msg)
        return {"ok": True, "mensaje": msg}
    core.resolver_solicitud(sid, "resuelta")
    return {"ok": True, "mensaje": "Resuelta."}


@app.post("/api/superadmin/notificaciones/{sid}/rechazar")
def sa_rechazar_notificacion(sid: int, u: dict = Depends(solo_superadmin)):
    # Un pago no reconocido se le avisa al dueño (él cree que ya pagó); las demás
    # solicitudes se rechazan sin más.
    s = next((x for x in core.listar_solicitudes("pendiente") if x["id"] == sid), None)
    if s and s.get("tipo") == "pago_reportado":
        core.rechazar_pago_reportado(sid, "No reconocido por el superadmin.")
        return {"ok": True}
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


# ── Configuración del Superadmin ─────────────────────────────────────────────
# Estaba SOLO en la computadora: desde el teléfono no se podía cambiar el usuario
# ni conectar los grupos de Telegram. Era el último hueco de paridad.
#
# El "Reparto de las ganancias" NO va acá: se pacta con cada Admin, en su ficha.
class SAConfigIn(BaseModel):
    usuario: Optional[str] = None
    password_actual: str = ""            # solo hace falta para cambiar el usuario
    chat_superadmin: Optional[str] = None
    chat_tecnico: Optional[str] = None
    # A quien ven sus clientes directos en Ayuda (Danny, 27 oct 2026).
    contacto_nombre: Optional[str] = None
    contacto_apellido: Optional[str] = None
    contacto_telefono: Optional[str] = None
    contacto_email: Optional[str] = None


@app.get("/api/superadmin/config")
def sa_config(u: dict = Depends(solo_superadmin)):
    return {
        "usuario": core.usuario_superadmin(),
        "chat_superadmin": core.neg_get(0, "acciones_tg_chat_id", "") or "",
        "chat_tecnico": core.neg_get(0, "avisos_tg_chat_id", "") or "",
        "contacto_nombre": core.neg_get(0, "contacto_nombre", "") or "",
        "contacto_apellido": core.neg_get(0, "contacto_apellido", "") or "",
        "contacto_telefono": core.neg_get(0, "contacto_telefono", "") or "",
        "contacto_email": core.neg_get(0, "contacto_email", "") or "",
    }


@app.put("/api/superadmin/config")
def sa_guardar_config(datos: SAConfigIn, u: dict = Depends(solo_superadmin)):
    cambios = []
    # Cambiar el USUARIO es cambiar la llave de entrada al sistema: se pide la
    # clave actual, igual que en la computadora. Esconder el campo no alcanza.
    # El usuario del superadmin no se cambia: siempre es SUPERADMIN.
    nuevo = (datos.usuario or "").strip().upper()
    if nuevo and nuevo != core.usuario_superadmin():
        raise HTTPException(400, "El usuario del Superadmin es siempre SUPERADMIN.")
    for campo, clave, etiqueta in (("chat_superadmin", "acciones_tg_chat_id", "grupo Superadmin"),
                                   ("chat_tecnico", "avisos_tg_chat_id", "grupo técnico")):
        val = getattr(datos, campo, None)
        if val is None:
            continue
        val = str(val).strip()
        if val and not (val.lstrip("-").isdigit()):
            raise HTTPException(400, "El ID del %s debe ser un número (puede "
                                     "empezar con -)." % etiqueta)
        core.neg_set(0, clave, val)
        cambios.append(etiqueta)
    for campo, etiqueta in (("contacto_nombre", "nombre"), ("contacto_apellido", "apellido"),
                            ("contacto_telefono", "teléfono"), ("contacto_email", "correo")):
        val = getattr(datos, campo, None)
        if val is None:
            continue
        val = str(val).strip()
        if val == (core.neg_get(0, campo, "") or ""):
            continue
        if campo == "contacto_telefono" and not val:
            raise HTTPException(400, "Hace falta un teléfono: es el que ven tus clientes "
                                     "directos en Ayuda.")
        core.neg_set(0, campo, val)
        cambios.append(etiqueta)
    return {"ok": True, "cambios": cambios, **sa_config(u)}


# ── VENDEDOR ──────────────────────────────────────────────────────────────────
def _fila_desglose(d, cli):
    """Un cliente con toda su plata repartida, listo para pintar (en su moneda)."""
    with core.con_vista(core.vista_para(d["cliente_id"], _PIDE_BS.get())):
        return _fila_desglose_en_su_moneda(d, cli)


def _fila_desglose_en_su_moneda(d, cli):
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


class EntregaIn(BaseModel):
    monto: float
    medio_pago: str = ""
    nota: str = ""


# ── ADMIN (jerarquía: ve su cartera = sus clientes + los de sus vendedores) ────
@app.get("/api/admin/resumen")
def admin_resumen(u: dict = Depends(solo_admin)):
    aid = u["admin_id"]
    clientes = core.clientes_visibles("admin", aid)
    deuda = apostado = 0.0
    n_tk = 0
    for c in clientes:
        try:
            deuda += core.calcular_deuda_cliente(c["id"])
        except Exception:
            pass
        # Contar y sumar, sin traer un solo ticket: lo hace la base.
        n_tk += core.contar_tickets(c["id"])
        apostado += core.apostado_de_cliente(c["id"])
    # Lo mismo que ve el Superadmin, pero de SU cartera: lo que va ganando esta
    # semana, que no es la deuda y no baja porque le paguen.
    _gano = core.ganancia_semana("admin", aid)
    _l, _d = core.semana_actual()
    _r = {
        "n_clientes": len(clientes),
        "n_tickets": n_tk,
        "apostado": apostado, "apostado_fmt": _fmt(apostado),
        "gano_semana": _gano, "gano_semana_fmt": _fmt(_gano),
        "semana_desde": _l.strftime("%d/%m"), "semana_hasta": _d.strftime("%d/%m"),
        "deuda_cartera": deuda,
        "deuda_cartera_fmt": _fmt(deuda),
        # Un Admin ve SOLO lo suyo. Antes se le mandaban tambien la deuda de los
        # clientes de OTROS admins, la de los directos del Superadmin y el total
        # del sistema entero. La pantalla las pintaba en tres tarjetas que no le
        # corresponden, y encima salian vacias porque los nombres no coincidian.
    }
    if _hay_otra_moneda():
        _mis = lambda: core.clientes_visibles("admin", aid)
        _car = _mis()
        _r["apostado_fmt"] = _total_txt(lambda: sum(core.apostado_de_cliente(c["id"]) for c in _mis()), _car)
        _r["gano_semana_fmt"] = _total_txt(lambda: core.ganancia_semana("admin", aid), _car)
        _r["deuda_cartera_fmt"] = _total_txt(lambda: sum(core.calcular_deuda_cliente(c["id"])
                                                        for c in _mis()), _car)
    return _r


@app.get("/api/admin/cartera")
def admin_cartera(u: dict = Depends(solo_admin)):
    """Lo mismo que ve el Admin en la computadora: los clientes de su cartera con
    su deuda en vivo.

    `vendedores` va siempre vacía: el Admin ya no tiene a nadie debajo. Se deja la
    clave para no romper una pantalla vieja que todavía la lea."""
    aid = u["admin_id"]
    clientes = core.clientes_visibles("admin", aid)
    vend_out = []
    cli_out = []
    for c in sorted(clientes, key=lambda x: (x.get("nombre_negocio") or x.get("usuario") or "").lower()):
        try:
            deuda = core.calcular_deuda_cliente(c["id"])
            favor = core.saldo_a_favor_cliente(c["id"])
        except Exception:
            deuda = favor = 0
        cli_out.append({
            "id": c["id"],
            "nombre": c.get("nombre_negocio") or c.get("usuario") or "—",
            "deuda": deuda, "deuda_fmt": _fmt_de(c["id"], deuda),
            # Con plata adelantada la fila decía "debe $0", igual que uno al día.
            "saldo_favor": favor, "saldo_favor_fmt": _fmt_de(c["id"], favor),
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
# pago al Superadmin. La regla del reparto (66,66% de los 10 primeros directos y
# 15% del resto) vive en core (cuenta_de) — acá solo se expone.

@app.get("/api/admin/cuenta")
def admin_cuenta(u: dict = Depends(solo_admin)):
    ca = core.cuenta_de("admin", u["admin_id"])
    _r = {
        "gano_fmt": _fmt(ca["gano"]),
        "debo_superadmin": ca["debo"],
        "debo_superadmin_fmt": _fmt(ca["debo"]),
        "debo_total_fmt": _fmt(ca["debo_total"]),
        "entregado_fmt": _fmt(ca["entregado"]),
        "pendiente_confirmar_fmt": _fmt(ca["pendiente_confirmar"]),
        "por_cobrar_fmt": _fmt(ca["por_cobrar"]),
    }
    if _hay_otra_moneda():
        for campo, k in (("gano_fmt", "gano"), ("debo_superadmin_fmt", "debo"),
                         ("debo_total_fmt", "debo_total"), ("entregado_fmt", "entregado"),
                         ("pendiente_confirmar_fmt", "pendiente_confirmar"),
                         ("por_cobrar_fmt", "por_cobrar")):
            _r[campo] = _total_txt(lambda k=k: core.cuenta_de("admin", u["admin_id"])[k],
                                   core.clientes_visibles("admin", u["admin_id"]))
    return _r


@app.get("/api/admin/entregas")
def admin_entregas(u: dict = Depends(solo_admin)):
    """SUS pagos al Superadmin, con su estado.

    `por_confirmar` e `historial_vendedores` van siempre vacías: eran los pagos que
    le reportaban sus vendedores, y un Admin ya no tiene a nadie debajo. Se dejan
    las claves para no romper una pantalla vieja que todavía las lea."""
    aid = u["admin_id"]
    mis_pagos = [{"id": e["id"], "monto_fmt": _fmt(e["monto"]), "estado": e["estado"],
                  "fecha": e.get("fecha_declarada", ""), "medio_pago": e.get("medio_pago", ""),
                  "nota": e.get("nota", "")}
                 for e in core.listar_entregas() if e["vendedor_id"] == aid]
    return {"por_confirmar": [], "historial_vendedores": [], "mis_pagos": mis_pagos}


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
    _ok, _pct, _mot = core.pct_cliente_valido(
        datos.porcentaje if datos.porcentaje is not None else core.pct_stabletrack())
    if not _ok:
        raise HTTPException(400, _mot)
    try:
        cid = core.crear_cliente(usr, datos.password, datos.nombre_negocio.strip(), _pct,
                                 nombre=datos.nombre.strip(), apellido=datos.apellido.strip(),
                                 pais=datos.pais.strip(), num_locales=datos.num_locales,
                                 num_cajas=datos.num_cajas, contacto=datos.contacto.strip(),
                                 dia_cobro=datos.dia_cobro)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    if cid is None:
        raise HTTPException(400, "Ese usuario ya existe.")
    core.asignar_cliente_a_admin(cid, aid)
    # Queda constancia de que el Admin ya pactó el %: de acá en adelante, para él
    # es fijo. El Superadmin lo sigue pudiendo cambiar.
    core.actualizar_cliente(cid, email=datos.email.strip(), pct_fijado=1,
                            medios_pago=datos.medios_pago.strip(), notas=datos.notas.strip())
    core.crear_local(cid, "Local Principal", datos.num_cajas,
                     pais=datos.pais.strip(), telefono=datos.contacto.strip(),
                     encargado=(datos.nombre.strip() or "Encargado"), porcentaje=_pct)
    return {"ok": True, "id": cid}


@app.get("/api/admin/clientes/{cid}")
def admin_cliente_detalle(cid: int, u: dict = Depends(solo_admin)):
    cli = _cliente_en_cartera_admin(u["admin_id"], cid)
    campos = ("id", "usuario", "nombre_negocio", "nombre", "apellido", "pais", "porcentaje",
              "habilitado", "email", "contacto", "medios_pago", "notas", "num_locales",
              "num_cajas", "dia_cobro")
    out = {k: cli.get(k) for k in campos}
    out["deuda_fmt"] = _fmt(core.calcular_deuda_cliente(cid))
    # Si pago de mas, el sobrante le queda para el proximo cobro. Sin esto la
    # ficha decia "deuda $0" igual que un cliente al dia.
    out["saldo_favor"] = core.saldo_a_favor_cliente(cid)
    out["saldo_favor_fmt"] = _fmt(out["saldo_favor"])
    out["num_locales"] = len(core.listar_locales(cid))   # contado, no escrito a mano
    out["locales_permitidos"] = core.locales_permitidos(cli)   # cuantos PUEDE tener
    out["encargado"] = core.encargado_de_cliente(cid, cli)[2]
    # Para un ADMIN: solo si todavía no lo pactó.
    out["pct_editable"] = core.puede_cambiar_pct("admin", cli)
    out["pct_min"] = core.PCT_CLIENTE_MIN
    out["pct_max"] = core.PCT_CLIENTE_MAX
    out.update(_referidos_de(cid, cli))
    return out


@app.put("/api/admin/clientes/{cid}")
def admin_editar_cliente(cid: int, datos: ClienteEditarIn, u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    campos = {k: v for k, v in datos.model_dump().items() if v not in (None, "")}
    campos = _aplicar_pct(cid, campos, "admin")
    ok, mot = core.actualizar_cliente(cid, **campos) if campos else (True, "")
    if not ok:
        raise HTTPException(400, mot or "No se pudo actualizar.")
    return {"ok": True}


@app.post("/api/admin/clientes/{cid}/habilitado")
def admin_cliente_habilitado(cid: int, datos: HabilitadoIn, u: dict = Depends(solo_admin)):
    _cliente_en_cartera_admin(u["admin_id"], cid)
    _clave_para_inhabilitar(u, datos)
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
def admin_eliminar_cliente(cid: int, datos: ClaveConfirmIn, u: dict = Depends(solo_admin)):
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
    q = (buscar or "").strip().lower()

    def sirve(t):
        if q and not (q in str(t.get("codigo", "")).lower()
                      or q in str(t.get("hipodromo", "")).lower()):
            return False
        return not (estado and estado != "Todos" and _estado_ticket(t) != estado)

    tickets = _buscar_por_tandas(cid, sirve, limite)
    tickets = sorted(tickets, key=lambda x: x.get("fecha", ""), reverse=True)[:limite]
    # UNA FILA POR JUGADA (Ganador + Place + Show): ver core.agrupar_jugadas.
    return [_ficha_ticket(t) for t in core.agrupar_jugadas(tickets)]


@app.get("/api/admin/clientes/{cid}/codigo_dueno")
def admin_codigo_dueno(cid: int, u: dict = Depends(solo_admin)):
    """El código del dueño de un cliente de SU cartera."""
    _cliente_en_cartera_admin(u["admin_id"], cid)
    return {"codigo": (core.codigo_del_dueno(cid) or {}).get("codigo") or ""}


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


def _mis_clientes(admin_id):
    return core.clientes_visibles("admin", admin_id)


def _es_mio(admin_id, cliente_id) -> bool:
    return any(c["id"] == cliente_id for c in _mis_clientes(admin_id))


@app.get("/api/admin/cobranza")
def admin_cobranza(u: dict = Depends(solo_admin)):
    """Lo que le deben SUS clientes."""
    aid = u["admin_id"]
    mios = {c["id"]: c for c in _mis_clientes(aid)}
    filas = []
    for d in core.desglose_clientes():
        if d["cliente_id"] not in mios:
            continue
        f = _fila_desglose(d, mios[d["cliente_id"]])
        f["vendedor"] = "Cliente de tu cartera"
        filas.append(f)
    filas.sort(key=lambda x: x["debe"], reverse=True)
    ds = [d for d in core.desglose_clientes() if d["cliente_id"] in mios]
    _r = {
        "pct_stabletrack": core.pct_stabletrack(),
        "total_deuda_fmt": _fmt(sum(d["debe"] for d in ds)),
        "total_para_stabletrack_fmt": _fmt(sum(d["generado_stabletrack"] for d in ds)),
        "total_cobrado_fmt": _fmt(sum(d["cobrado"] for d in ds)),
        "clientes": filas,
    }
    if _hay_otra_moneda():
        for k, campo in (("total_deuda_fmt", "debe"),
                         ("total_para_stabletrack_fmt", "generado_stabletrack"),
                         ("total_cobrado_fmt", "cobrado")):
            _r[k] = _total_txt(lambda c=campo: sum(d[c] for d in core.desglose_clientes()
                                                   if d["cliente_id"] in mios),
                               list(mios.values()))
    return _r




@app.get("/api/admin/notificaciones")
def admin_notificaciones(u: dict = Depends(solo_admin)):
    """Avisos de SUS clientes."""
    aid = u["admin_id"]
    ids = {c["id"] for c in _mis_clientes(aid)}
    out = [_fila_notificacion(s) for s in core.listar_solicitudes("pendiente")
           if s.get("cliente_id") in ids]
    return sorted(out, key=lambda x: x["fecha"], reverse=True)


# Nadie la llama tampoco: la gemela de sa_historial_pagos, misma historia.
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
        "cliente_id": p.get("cliente_id"),
        "monto_fmt": _fmt_de(p.get("cliente_id"), p.get("monto", 0)),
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


# A PROPÓSITO no hay /api/admin/vendedores/{vid}/eliminar ni forma de mover un
# vendedor de un Admin a otro: borrar para siempre y reasignar responsables son
# potestad del superadmin. Inhabilitar sí puede (ya existe más arriba).


@app.post("/api/admin/clientes/{cid}/local")
def admin_crear_local(cid: int, datos: LocalCrearIn, u: dict = Depends(solo_admin)):
    """Agrega un local a un cliente de su cartera (suyo o de sus vendedores)."""
    _cliente_en_cartera_admin(u["admin_id"], cid)
    if not datos.nombre.strip():
        raise HTTPException(400, "El local necesita un nombre.")
    try:
        lid = core.crear_local(cid, datos.nombre.strip(), datos.limite_cajeros or 3,
                               telefono=datos.telefono, encargado=datos.encargado,
                               porcentaje=datos.porcentaje)
    except core.DatosIncompletos as e:
        raise HTTPException(400, str(e))
    if not lid:
        raise HTTPException(400, "No se pudo crear el local.")
    return {"ok": True, "id": lid}


@app.get("/api/admin/clientes/{cid}/locales")
def admin_cliente_locales(cid: int, u: dict = Depends(solo_admin)):
    """Los locales de un cliente de su cartera. Lo usa el filtro por local dentro
    de la vista de tickets, que es la misma pantalla para los dos roles."""
    _cliente_en_cartera_admin(u["admin_id"], cid)
    return core.listar_locales(cid)








class AdminNotifResolverIn(BaseModel):
    password: str
    nueva_clave: str = ""
    # Solo para "pago_reportado": lo que se RECIBIÓ de verdad. Ver NotifResolverIn.
    monto_real: Optional[float] = None
    medio_real: str = ""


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
    if s["tipo"] == "pago_reportado":
        # Confirmar el pago de un cliente propio SÍ es del Admin: es él quien le
        # cobra. Sin esta rama caía abajo y la deuda quedaba sin descontar.
        ok, msg = core.confirmar_pago_reportado(sid, registrado_por=f"admin:{u['admin_id']}",
                                                monto_real=datos.monto_real,
                                                medio_real=datos.medio_real)
        if not ok:
            raise HTTPException(400, msg)
        return {"ok": True, "mensaje": msg}
    core.resolver_solicitud(sid, "resuelta")
    return {"ok": True, "mensaje": "Resuelta."}


@app.post("/api/admin/notificaciones/{sid}/rechazar")
def admin_rechazar_notificacion(sid: int, u: dict = Depends(solo_admin)):
    s = next((x for x in core.listar_solicitudes("pendiente") if x["id"] == sid), None)
    if not s:
        raise HTTPException(404, "Esa solicitud ya no está pendiente.")
    if not _es_mio(u["admin_id"], s.get("cliente_id")):
        raise HTTPException(403, "Esa solicitud no es de su cartera.")
    if s.get("tipo") == "pago_reportado":
        core.rechazar_pago_reportado(sid, "No reconocido por el encargado.")
        return {"ok": True}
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
    dia = (dia or core.ahora_colombia().strftime("%Y-%m-%d")).strip()
    tickets = [t for t in core.load_tickets(cliente_id, desde=dia, hasta=dia)
               if not t.get("anulado")]
    if local_id:
        tickets = [t for t in tickets if t.get("local_id") in (local_id, None)]
    if not tickets:
        raise HTTPException(404, f"No hay tickets del {dia} para ese cliente.")
    apostado, pagado, _utilidad = core.cuentas_de_tickets(tickets)
    cli = next((c for c in core.listar_clientes() if c["id"] == cliente_id), {}) or {}
    negocio = cli.get("nombre_negocio") or cli.get("usuario") or f"Cliente {cliente_id}"
    resumen = {
        "Negocio": negocio,
        "Tickets": str(len(tickets)),
        "Apostado": core.formato_monto(apostado),
        "Pagado": core.formato_monto(pagado),
        "Utilidad": core.formato_monto(_utilidad),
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


# ── Historial global de cobros (Admin y Superadmin) ───────────────────────────
# Cuánto lleva pagado CADA cliente, con sus locales y cuántas veces pagó, más un
# total global. Es control: NO va pago por pago —para eso está /api/*/pagos—.

def _historial_de(rol: str, actor_id=None, periodo: str = "todo") -> tuple:
    """El historial acotado al que mira, y con qué nombre firmarlo.

    El rol lo pone cada endpoint, que ya sabe a quién dejó entrar: leerlo del dict
    de sesión sería fiarse de un campo que no todas las dependencias ponen.
    """
    if rol == "admin":
        datos = core.historial_global_cobros("admin", actor_id, periodo=periodo)
        quien = f"Admin: {core._nombre_vendedor(actor_id)}"
    else:
        datos = core.historial_global_cobros("superadmin", None, periodo=periodo)
        quien = "Superadmin"
    # Las cifras se formatean ACÁ y no en el teléfono, para que el escritorio y el
    # móvil muestren el dinero exactamente igual: `formato_monto` es el único que
    # sabe hacerlo. Duplicar esa cuenta en JavaScript era garantía de que un día
    # se separaran.
    for k in ("total_pagado", "por_cobrar", "saldo_favor", "mi_parte"):
        datos[k + "_fmt"] = _fmt(datos[k])
    for f in datos["filas"]:
        for k in ("total_pagado", "debe", "saldo_favor"):
            # Cada cliente en SU moneda (Venezuela: dolares).
            f[k + "_fmt"] = _fmt_de(f.get("cliente_id"), f[k])
    # Con clientes en pesos y en dolares, cada total por moneda.
    _monedas = {core.moneda_de_cliente(f.get("cliente_id")) for f in datos["filas"]}
    if _monedas - {"COP"}:
        _rol, _act = ("admin", actor_id) if rol == "admin" else ("superadmin", None)
        for k in ("total_pagado", "por_cobrar", "saldo_favor", "mi_parte"):
            datos[k + "_fmt"] = core.totales_por_moneda(
                lambda k=k: core.historial_global_cobros(_rol, _act, periodo=periodo)[k],
                ver=_PIDE_BS.get(), monedas=_monedas)[0]
    return datos, quien


def _historial_pdf(rol: str, actor_id=None, periodo: str = "todo") -> Response:
    # EL PDF SALE CON EL MISMO FILTRO QUE SE ESTA MIRANDO. Danny (21 ago 2026):
    # "el pdf que puedes descargar tiene que ser de acuerdo a lo marcado con esos
    # filtros". Un papel que trae otras cifras que la pantalla de al lado es peor
    # que no tener papel.
    datos, quien = _historial_de(rol, actor_id, periodo)
    contenido = core.generar_pdf_historial_cobros(datos, quien=quien)
    if not contenido:
        raise HTTPException(500, "No se pudo generar el PDF.")
    nombre = f"historial_cobros_{periodo}_{datetime.now():%Y-%m-%d}.pdf"
    return Response(content=contenido, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.get("/api/superadmin/historial_cobros")
def sa_historial_cobros(periodo: str = "todo",
                        u: dict = Depends(solo_superadmin)):
    return _historial_de("superadmin", None, periodo)[0]


@app.get("/api/superadmin/historial_cobros.pdf")
def sa_historial_cobros_pdf(periodo: str = "todo",
                            u: dict = Depends(solo_superadmin)):
    return _historial_pdf("superadmin", None, periodo)


@app.get("/api/admin/historial_cobros")
def admin_historial_cobros(periodo: str = "todo",
                           u: dict = Depends(solo_admin)):
    return _historial_de("admin", u["admin_id"], periodo)[0]


@app.get("/api/admin/historial_cobros.pdf")
def admin_historial_cobros_pdf(periodo: str = "todo",
                               u: dict = Depends(solo_admin)):
    return _historial_pdf("admin", u["admin_id"], periodo)


# ── Conectar Telegram ─────────────────────────────────────────────────────────
# Mismo auto-servicio que en la computadora: se abre el bot, se pulsa START y el
# programa captura el chat. Sirve para el Vendedor, el Admin y el Dueño — antes
# solo se podía desde el escritorio, así que un vendedor que trabaja con el
# teléfono no tenía forma de recibir los avisos de sus clientes.


# El token pendiente de cada quien, mientras dura la conexión. Vive en memoria a
# propósito: si el servidor se reinicia, el token se pierde y hay que volver a
# pulsar Conectar — que es más seguro que dejarlo dando vueltas.
_TOKENS_TG: dict = {}


def _marca_telegram(u: dict) -> str:
    rol = u.get("rol")
    if rol in ("vendedor", "admin"):
        return f"vend{u.get('vendedor_id') or u.get('admin_id')}"
    return f"cli{u.get('cliente_id')}"


@app.get("/api/telegram/enlace")
def tg_enlace(u: dict = Depends(usuario_actual)):
    # Token AL AZAR y de un solo uso (antes era "cli7"/"vend3": adivinable, y con
    # eso se podía capturar el chat de otro). Se guarda para validarlo al capturar.
    _tok = core.nuevo_token_telegram(_marca_telegram(u))
    _TOKENS_TG[_marca_telegram(u)] = _tok
    enlace, usuario = core.enlace_conectar_telegram(_tok)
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
    _marca = _marca_telegram(u)
    # SI EL SERVIDOR SE REINICIO EN MEDIO, el token sigue guardado aunque este
    # indice de memoria se haya perdido. Sin esto, conectar Telegram contestaba
    # «Todavia no llega tu mensaje» para siempre: le paso a Danny con `burro` el
    # 28 oct 2026, una tarde con varias subidas de version. Ver
    # `core.token_pendiente_de`: solo devuelve tokens de ESTA marca y sin
    # caducar, y se siguen validando y quemando igual.
    # SE PRUEBAN TODOS LOS VALES VIGENTES DE ESTA MARCA, no solo uno.
    #
    # El /start llega con UN token concreto: el del enlace que la persona abrio.
    # Probar solo el de memoria fallaba cuando ese no era el del enlace -se
    # habia pulsado «Conectar» antes, o se abrieron dos enlaces, o el servidor
    # se reinicio-. Danny (29 oct 2026) pulso START y la app siguio diciendo
    # que no lo habia pulsado.
    _cands = []
    _mem = _TOKENS_TG.get(_marca)
    if _mem:
        _cands.append(_mem)
    for _t in core.tokens_vigentes_de(_marca):
        if _t not in _cands:
            _cands.append(_t)
    chat_id = None
    for _t in _cands:
        chat_id = core.capturar_chat_telegram(_marca, _t)
        if chat_id:
            break
    if not chat_id:
        raise HTTPException(404, "Todavía no llega tu mensaje. Pulsa START en el bot "
                                 "y vuelve a intentar.")
    rol = u.get("rol")
    if rol in ("vendedor", "admin"):
        core.set_vendedor_tg_chat(u.get("vendedor_id") or u.get("admin_id"), chat_id)
        aviso = "✅ Telegram conectado. Vas a recibir avisos de TUS clientes."
    else:
        core.neg_set(u.get("cliente_id"), "alertas_tg_chat_id", str(chat_id))
        aviso = ("✅ Telegram conectado. Aquí llegan los avisos de TODOS tus locales; "
                 "cada uno dice de qué local viene.")
    import threading
    threading.Thread(target=core._tg_enviar, args=(chat_id, aviso), daemon=True).start()
    return {"ok": True, "mensaje": "Conectado. Te enviamos un mensaje de prueba."}


# ── Qué avisos quiere recibir cada perfil del equipo ─────────────────────────
# Del Admin y del Superadmin. El Dueño tiene los suyos aparte (alertas_config):
# son avisos de otro rol y mezclarlos le mostraría opciones que no le sirven.
#
# Se guarda lo APAGADO, no lo encendido: si mañana se agrega un aviso nuevo,
# todos lo reciben por defecto en vez de quedarse sin él.

def _mis_avisos(u: dict) -> dict:
    es_admin = u.get("rol") == "admin" or u.get("admin_id")
    aid = u.get("admin_id") or u.get("vendedor_id")
    apagados = set(core.avisos_apagados_admin(aid) if es_admin
                   else (core.neg_get(0, "avisos_off_superadmin", []) or []))
    tiene_chat = bool(core.vendedor_tg_chat(aid) if es_admin else core._chat_avisos())
    items = []
    for tipo, etiqueta in core.AVISOS_EQUIPO_CATALOGO:
        # "entrega_confirmada" es del que ENTREGA: el superadmin no le entrega a
        # nadie, así que no se le ofrece.
        if tipo == "entrega_confirmada" and not es_admin:
            continue
        # Los que van solo al grupo compartido: apagarlos es cosa del Superadmin.
        # A un Admin no se le muestran porque no podrian hacer nada.
        if tipo in core.AVISOS_SOLO_DEL_GRUPO and es_admin:
            continue
        items.append({"tipo": tipo, "etiqueta": etiqueta, "on": tipo not in apagados})
    return {"telegram_conectado": tiene_chat, "avisos": items}


class MisAvisosIn(BaseModel):
    apagados: list = []


@app.get("/api/equipo/mis_avisos")
def equipo_mis_avisos(u: dict = Depends(usuario_actual)):
    if u.get("rol") not in ("admin", "superadmin", "vendedor"):
        raise HTTPException(403, "Solo para perfiles del equipo.")
    return _mis_avisos(u)


@app.post("/api/equipo/mis_avisos")
def equipo_guardar_avisos(datos: MisAvisosIn, u: dict = Depends(usuario_actual)):
    if u.get("rol") not in ("admin", "superadmin", "vendedor"):
        raise HTTPException(403, "Solo para perfiles del equipo.")
    validos = {t for t, _ in core.AVISOS_EQUIPO_CATALOGO}
    off = [t for t in (datos.apagados or []) if t in validos]
    if u.get("rol") == "admin" or u.get("admin_id"):
        core.fijar_avisos_admin(u.get("admin_id") or u.get("vendedor_id"), off)
    else:
        core.neg_set(0, "avisos_off_superadmin", off)
    return {"ok": True,
            "mensaje": "Vas a recibir %d de %d avisos." % (len(validos) - len(off), len(validos))}


# ── Grupo de Telegram de cada LOCAL ──────────────────────────────────────────
# No se puede usar el camino del chat del dueño: ahí se pulsa START en una
# conversación privada con el bot, y en un grupo eso no existe. Acá el dueño arma
# el grupo, mete al bot y escribe un código dentro; lo buscamos entre los mensajes
# de grupo. El grupo lo arma él con quien quiera — el encargado solo, o todos.

@app.get("/api/dueno/locales/{lid}/telegram")
def dueno_telegram_local(lid: int, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    _local_del_dueno(cid, lid)
    return {"codigo": "STLOCAL%d" % lid,
            "conectado": bool(core.chat_local(cid, lid)),
            "bot": core.enlace_conectar_telegram("x")[1] or ""}


@app.post("/api/dueno/locales/{lid}/telegram/capturar")
def dueno_telegram_local_capturar(lid: int, u: dict = Depends(solo_dueno)):
    """Busca el grupo donde se escribió el código. Solo acepta GRUPOS: si tomara
    un chat privado, el dueño podría conectar el suyo por error y recibir todo
    dos veces."""
    cid = u["cliente_id"]
    _local_del_dueno(cid, lid)
    codigo = "STLOCAL%d" % lid
    tok, _ = core._equipo_tg_cfg()
    if not tok:
        raise HTTPException(400, "Todavía no hay un bot de Telegram activo.")
    import urllib.request
    try:
        with urllib.request.urlopen(
                "https://api.telegram.org/bot%s/getUpdates?timeout=0" % tok, timeout=15) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        raise HTTPException(503, "No pude consultar Telegram. Revise su internet.")
    chat_id = None
    for upd in reversed(j.get("result", [])):
        msg = upd.get("message") or upd.get("channel_post") or {}
        ch = msg.get("chat") or {}
        if ch.get("type") not in ("group", "supergroup", "channel"):
            continue
        if codigo.lower() in str(msg.get("text", "")).lower():
            chat_id = ch.get("id")
            break
    if not chat_id:
        raise HTTPException(404, "Todavía no veo el grupo. Revise que el bot esté DENTRO "
                                 "y que haya escrito el código ahí.")
    core.fijar_chat_local(cid, lid, chat_id)
    nombre = next((l.get("nombre", "") for l in core.listar_locales(cid)
                   if l.get("id") == lid), "el local")
    import threading
    threading.Thread(target=core._tg_enviar, args=(
        chat_id, "✅ Grupo conectado SOLO al local «%s».\nAquí llegan los cierres de caja, "
                 "las aperturas de turno y los avisos de carreras de ESTE local. Los de todos "
                 "tus locales llegan al Telegram de tu perfil (Mi cuenta)." % nombre),
        daemon=True).start()
    return {"ok": True, "mensaje": "Conectado. Le enviamos un mensaje de prueba al grupo."}


@app.post("/api/dueno/locales/{lid}/telegram/desconectar")
def dueno_telegram_local_quitar(lid: int, u: dict = Depends(solo_dueno)):
    cid = u["cliente_id"]
    _local_del_dueno(cid, lid)
    core.fijar_chat_local(cid, lid, "")
    return {"ok": True, "mensaje": "Desconectado. Los avisos de ese local van solo a su chat."}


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
        "vendedores": [],   # el rol ya no existe; la clave queda para no romper nada
    }


@app.post("/api/superadmin/clientes/{cid}/transferir")
def sa_transferir_cliente(cid: int, datos: TransferirClienteIn,
                          u: dict = Depends(solo_superadmin)):
    """Mueve un cliente de responsable. SOLO el superadmin — el candado real está
    en el núcleo (`_exigir_superadmin`), no acá.

    Se manda `admin_id` con el Admin destino, o `admin_id: null` para dejarlo
    directo del superadmin.

    Antes había una segunda vía por `vendedor_id`, y con las dos claves en nulo
    la condición se iba por ahí: pedir «directo del superadmin» terminaba en
    "El cliente ya está con ese vendedor" y el cliente se quedaba donde estaba.
    Sin el rol Vendedor no hay más que un camino, así que se fue el enredo.
    """
    try:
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
            "StableTrack Pro._http._tcp.local.",
            addresses=[_socket.inet_aton(ip_local)],
            port=8100,
            server=f"{_MDNS_NOMBRE}.local.",
        )
        zc = Zeroconf()
        zc.register_service(info)
        print(f"  (también accesible como: http://{_MDNS_NOMBRE}.local:8100 — no cambia aunque cambie la IP)")
    except Exception as e:
        print(f"  (aviso: no se pudo anunciar {_MDNS_NOMBRE}.local — {e}. Usá la IP de arriba.)")


def _hay_servidor_sano(puerto=8100) -> bool:
    """¿Hay YA un servidor nuestro atendiendo en ese puerto?

    Se le pregunta de verdad —una llamada HTTP—, no solo si el puerto esta
    tomado: un puerto ocupado por un proceso colgado NO es un servidor sano, y
    en ese caso el nuevo si tiene que insistir.
    """
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/salud_publica" % puerto,
                                    timeout=2):
            return True
    except Exception:
        pass
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/" % puerto, timeout=2) as r:
            return 200 <= r.status < 500
    except Exception:
        return False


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



# ── EL ORQUESTADOR, AQUI EN EL SERVIDOR ──────────────────────────────────────
#
# Danny (2 sep 2026): "el orquestador debe estar activo en el servidor central, no
# puede tener nada que ver con abrir el cajero".
#
# Es quien ESCRIBE LAS CARRERAS en la base y les pone su id estable. Sin eso un
# ticket no se puede volver a emparejar con su carrera y no se resuelve nunca — se
# vio el 2 sep: ninguna carrera guardada desde el 22 de agosto y 113 tickets sin
# enlace.
#
# Va aca y no en la caja por dos razones: es trabajo de servidor (una vez para
# todas, no una por caja), y abrir una caja tiene que ser instantaneo.
#
# Cada 20 minutos, en su propio hilo. Si no encuentra el archivo no molesta: lo
# dice una vez y se calla, porque en una maquina sin STScrap eso es normal.
_hilo_orquestador = None
_orq_avisado = False


def _correr_orquestador_una_vez():
    """Corre orquestador.py y devuelve (ok, detalle). Nunca levanta."""
    global _orq_avisado
    import subprocess
    _base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _dir = os.path.normpath(os.path.join(_base, "STScrap", "stabletrack_scraper"))
    _arch = os.path.join(_dir, "orquestador.py")
    if not os.path.isfile(_arch):
        if not _orq_avisado:
            _orq_avisado = True
            _log_movil.info("Orquestador no encontrado en %s; no se ejecutara.", _arch)
        return False, "no esta"
    # El python del entorno del proyecto, NO el del sistema: el orquestador usa
    # las mismas librerias que el programa.
    _py = os.path.normpath(os.path.join(_base, ".venv", "Scripts", "python.exe"))
    if not os.path.isfile(_py):
        _py = os.path.normpath(os.path.join(_base, ".venv", "bin", "python"))
    if not os.path.isfile(_py):
        _py = sys.executable
    # EN SU PROPIO GRUPO DE PROCESOS.
    #
    # Sin esto el hijo comparte la consola del servidor, y cualquier Ctrl+C o
    # cierre de consola que le llegue al padre se lo lleva por delante. El
    # sintoma era exacto: el orquestador moria ~1 segundo despues de arrancar y
    # el servidor anotaba "codigo 3221225786", que es 0xC000013A =
    # STATUS_CONTROL_C_EXIT. Asi estuvo fallando cada 20 minutos desde el 15 sep
    # 2026 a las 22:18.
    #
    # Se comprobo que el orquestador NO estaba roto: lanzado a mano desde una
    # consola normal, con el mismo python y los mismos argumentos, llego sin
    # problema a la pista 35 de 46. Lo que fallaba era la forma de lanzarlo.
    #
    # CREATE_NEW_PROCESS_GROUP lo saca del grupo del padre —ya no le llegan sus
    # eventos de consola— y CREATE_NO_WINDOW evita que abra una ventana negra en
    # la cara del cajero. Las dos banderas solo existen en Windows.
    _flags = 0
    if os.name == "nt":
        _flags = (getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                  | getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        r = subprocess.run([_py, _arch], cwd=_dir, capture_output=True, text=True,
                           timeout=1800, creationflags=_flags)
        return (r.returncode == 0), ("codigo %s" % r.returncode)
    except Exception as e:
        return False, repr(e)[:120]



_hilo_colectores = None


def _iniciar_colectores():
    """Levanta y mantiene vivos los lectores de fuentes: TwinSpires, Stake y el
    daemon de resultados.

    POR QUE VIVE ACA. Danny (5 sep 2026): "los scrapers deben ir es dentro del
    servidor principal, no deben tener nada que ver con los perfiles como tal
    porque no estan atados a que alguien inicie sesion sino a que el servidor
    este prendido".

    Tiene razon, y es el mismo argumento por el que el orquestador se bajo del
    Cajero el 2 de septiembre. Estos tres se quedaron colgando de los perfiles:
    los arrancaba el Cajero al abrir (a los 25 y 30 segundos) y el vigilante del
    Dueno los mantenia vivos. O sea que sin nadie con sesion abierta, NADIE cierra
    una carrera — y con cinco cajas abiertas, cinco procesos haciendo lo mismo.

    Son PROCESOS APARTE que escriben archivos compartidos (twinspires_off.json,
    stake_cerradas.json), asi que uno solo sirve para todas las cajas. Distinto
    del sondeo de TVG, que SI es de cada caja: ese vive dentro de su proceso y
    mantiene su propia pantalla al dia.

    No duplica nada: los tres lanzadores comprueban su archivo de bloqueo y si el
    proceso sigue vivo antes de relanzar, asi que da igual que el vigilante de la
    app tambien lo intente mientras se termina de mudar.
    """
    global _hilo_colectores
    # `threading` solo queda definido cuando esto corre como programa; se importa
    # aca para que tambien valga si alguien llama a esto con el modulo importado
    # (el verificador importa server.py entero).
    import threading
    if _hilo_colectores and _hilo_colectores.is_alive():
        return

    def _bucle():
        import time as _t
        primera = True
        while True:
            try:
                # ANTES QUE NADA, EL ENTORNO. De poco sirve levantar un lector si
                # la maquina no tiene con que calcular una hora: arrancaria y
                # volveria a reventar, como estuvo haciendo doce dias por faltar
                # tzdata. Se avisa solo la primera vez para no repetir el mensaje.
                try:
                    core.reparar_entorno(avisar=primera)
                except Exception:
                    pass
                # EL SONDEO DE TVG TAMBIEN VA AQUI.
                #
                # Danny (15 sep 2026): "¿que tiene que ver que la app este cerrada?
                # ¿no se supone que eso fue lo que hicimos antes, que no necesite
                # tener eso abierto para funcionar sino con que la computadora este
                # prendida?".
                #
                # Tiene razon, y era un hueco. Las tres fuentes NO eran iguales:
                # Stake y TwinSpires tienen daemons que escriben ARCHIVOS, asi que
                # funcionan solos. TVG no — su estado de carreras vive unicamente en
                # la memoria del proceso que sondea, y ese sondeo lo arrancaba un
                # perfil. Con la app cerrada, TVG no aportaba nada.
                #
                # OJO CON EL ORDEN, que lo escribi mal la primera vez. Danny
                # (15 sep 2026): "TVG NO ES el respaldo para las pistas que stake
                # no cubre, el respaldo es twinspires... LA PRIORIDAD ES STAKE,
                # LUEGO TWINSPIRES Y DE ULTIMO TVG QUE ES SUPER LENTO".
                #
                # Y el codigo lo ordena asi (ver _estado_carrera_calculo):
                #
                #     Stake        la senal mas rapida
                #     TwinSpires   la primaria donde Stake no llega
                #     tope         cierre a los 2 min de la hora pautada
                #     TVG          lo ultimo, ~21 s tarde
                #
                # Aun asi hace falta que corra sin la app: es la ultima red antes
                # del reloj, y una red que solo existe cuando alguien abre una
                # ventana no es una red. Dejarla atada era dejar a medias lo que
                # se arreglo el 6 de septiembre.
                #
                # Es idempotente por proceso, asi que llamarlo cada minuto no
                # levanta un sondeo nuevo: el primero se queda.
                for nombre, arranca in (("TwinSpires", core._iniciar_daemon_twinspires),
                                        ("Stake", core._iniciar_daemon_stake),
                                        ("resultados", core._iniciar_daemon_resultados),
                                        ("sondeo de TVG", core._iniciar_tvg_poll)):
                    try:
                        arranca()
                    except Exception as e:
                        _log_movil.warning("No se pudo levantar el lector de %s: %r",
                                           nombre, e)
                # Y DE PASO, LA CARTELERA CALIENTE.
                #
                # Si la cache esta fria cuando pregunta una caja, la peticion se
                # queda esperando los ~4,6 s que tarda bajar la jornada de TVG — y
                # la caja espera 6 s como mucho. Demasiado justo: con el servidor
                # ocupado se pasa, y entonces la caja se cae a TVG SIN DECIR NADA
                # y hace por su cuenta justo lo que este servidor existe para
                # evitar. Refrescandola aca, la peticion siempre encuentra algo
                # hecho y contesta en dos decimas.
                try:
                    _hips_hoy, _ = _cartelera_al_dia()
                except Exception:
                    _hips_hoy = None

                # ── ¿SE CAYO UNA JORNADA? ───────────────────────────────────
                #
                # Danny (22 oct 2026): "hay unos hipodromos del dia de hoy que se
                # quedaron con todas las carreras cerradas... en caso de que
                # fuera que los cancelaron, nunca dio el aviso".
                #
                # El aviso de suspension vivia dentro del repintado de la
                # pantalla, asi que sin nadie mirando no salia. Gosford e
                # Ipswich se cayeron enteros —32 carreras— y silencio. Es la
                # tercera vez que el mismo fallo muerde: antes fue el vigilante
                # de fuentes y antes el sondeo de TVG, y los dos acabaron aqui.
                try:
                    core._vigilar_suspensiones(_hips_hoy)
                except Exception as _e:
                    _log_movil.error("El vigilante de suspensiones reventó: %r",
                                     _e, exc_info=True)

                # ── Y AVISAR SI UNA FUENTE SE CAE ───────────────────────────
                #
                # Esto vivia en el vigilante del Cajero y del Dueno. El 6 sep 2026
                # los colectores se mudaron aca para que el sistema funcione sin
                # que nadie abra un perfil — pero el que VIGILA se quedo alla.
                #
                # Resultado: TVG estuvo CUATRO DIAS devolviendo 403, sin cartelera
                # y sin poder vender, y no salio un solo aviso. El archivo de
                # alertas lo delata: `tvg` con avisado=False desde el 7 de
                # septiembre. Nadie estaba mirando, porque el que miraba era una
                # ventana que ya no se abre.
                #
                # Mover los colectores y dejar atras a su vigilante fue cambiar un
                # sistema que dependia de abrir un perfil por uno que se queda
                # ciego en silencio, que es peor. Va donde de verdad corre siempre.
                # SI ESTO REVIENTA, SE DICE. Estaba con un `except: pass` pelado,
                # asi que un fallo aqui dejaba el sistema sin avisos y sin rastro
                # de por que. Danny (20 sep 2026): "sigue sin llegar nada, no se
                # el estado actual de las fuentes porque a telegram no manda
                # nada" — y para contestarle hubo que ir probando a mano lo que
                # el programa deberia haber escrito solo.
                try:
                    core._chequear_caidas_fuentes()
                except Exception as _e:
                    _log_movil.error("El vigilante de fuentes reventó: %r", _e,
                                     exc_info=True)

                # VOLVER A MIRAR LO YA DECIDIDO.
                #
                # `_resolver_tickets` solo mira los tickets en "pendiente": una
                # vez que uno queda en ganador o perdedor, nadie lo revisa nunca
                # mas. Seis tickets ganadores estuvieron marcados perdedor
                # durante casi un mes sin que el programa se enterara.
                #
                # Se lleva su propio reloj (10 min), asi que llamarla cada minuto
                # no la corre cada minuto.
                try:
                    core._revisar_veredictos_decididos()
                except Exception:
                    pass
                # LOS TICKETS DE UNA CARRERA SUSPENDIDA SE DEVUELVEN, aunque ya
                # hubieran quedado perdedor con una llegada sin pagos (21 nov 2026).
                try:
                    core._reembolsar_tickets_de_suspendidas()
                except Exception:
                    pass

                # ¿LE CAMBIARON EL CODIGO A UNA PISTA?
                #
                # Danny (16 sep 2026): "no podemos estar corriendo auditorias
                # cada dia... ¿el sistema puede detectarlo por si solo sin ia?".
                # Puede: compara los CABALLOS, que es prueba dura y mecanica.
                # Lleva su propio reloj (6 horas) y avisa una vez por pareja.
                try:
                    core._vigilar_pistas_duplicadas()
                except Exception:
                    pass

                # ¿SE VOLVIERON A CORRER LAS HORAS?
                #
                # Vigila, no corrige: en las pistas de trote por USTA la
                # diferencia entre las dos horas es legitima, y un reparador
                # automatico les pisaria la hora buena todos los dias sin que
                # nadie se entere. Corregir lo decide una persona.
                #
                # Y SOLO DESPUES DE QUE EL ORQUESTADOR HAYA PASADO UNA VEZ.
                #
                # Danny (19 sep 2026): "¿que es eso de que la hora que se ve y la
                # que manda no es la misma? Dice que le esta pasando en 6 pistas
                # y eso es grave".
                #
                # Tenia razon en que seria grave, y por eso importa que el aviso
                # no mienta. Esta vigilancia lleva su propio reloj de 6 horas, que
                # al arrancar el servidor esta en cero: corria en el primer minuto
                # de vida del proceso, ANTES de que el orquestador refrescara la
                # jornada. Comparaba entonces la caratula de hoy contra un
                # `hora_utc` que todavia era el de la vuelta anterior, cantaba
                # pistas desfasadas, y minutos despues ya no habia ninguna —
                # medido el 19 sep: 0 de 889 carreras.
                #
                # Un aviso grave que se desmiente solo es peor que no tenerlo: la
                # proxima vez que sea de verdad, nadie lo va a mirar.
                try:
                    if _orq_paso_alguna_vez:
                        core._vigilar_horas_corridas()
                except Exception:
                    pass

                # EL RESPALDO DE LA BASE.
                #
                # Lo lanzaba SOLO la app, en dos sitios de los perfiles. Como el
                # sistema corre con la maquina y Danny no abre el Cajero, el
                # ultimo respaldo era del 6 de septiembre: DIEZ DIAS sin una sola
                # copia de la base, sin que nada lo dijera. Es el mismo fallo que
                # tenian los colectores y el sondeo de TVG, y en el sitio donde
                # mas caro sale.
                #
                # Es idempotente: no repite el del dia, asi que llamarlo cada
                # minuto no cuesta nada.
                try:
                    core._iniciar_respaldo_automatico()
                except Exception:
                    pass

                if primera:
                    _log_movil.info("Colectores al aire: TwinSpires, Stake, resultados "
                                    "y el sondeo de TVG. Vigilando las fuentes.")
                    primera = False
            except Exception:
                pass          # nunca puede tumbar el servidor
            _t.sleep(60)      # el mismo ritmo que tenia el vigilante de la app

    _hilo_colectores = threading.Thread(target=_bucle, daemon=True)
    _hilo_colectores.start()

_orq_fallos = 0            # fallos seguidos del orquestador
# ¿El orquestador ya termino una vuelta en ESTE proceso? Hasta que no, la
# cartelera de la base puede ser la de antes, y hay vigilancias que no deben
# opinar sobre datos que estan a punto de refrescarse (ver abajo).
_orq_paso_alguna_vez = False
_ORQ_AVISAR_TRAS = 3       # avisar a la tercera: una hora sin cartelera nueva


def _anotar_orquestador(ok, det):
    """Anota como fue la carga y AVISA si lleva varias fallando seguidas.

    Vive aparte del bucle —y no dentro— para que se pueda probar sin esperar los
    20 minutos que el bucle duerme entre intento e intento. Una regla sobre
    cuando avisar que no se puede probar es una regla que nadie comprueba.

    POR QUE AVISAR. Esto era una linea de `warning` y nada mas, y asi el
    orquestador estuvo fallando cada 20 minutos desde el 15 sep 2026 a las 22:18
    hasta el 16 a las 13:01 —un dia entero— sin que nadie se enterara. El
    orquestador es el que trae la cartelera y el que le pone a cada carrera su id
    ESTABLE; sin el, los tickets nacen sin enlace y no se resuelven nunca.

    POR QUE NO A LA PRIMERA. Un fallo suelto es normal: la fuente se cae un rato
    y al siguiente intento ya carga. Avisar de cada uno convierte el aviso en
    ruido, y un aviso que suena siempre se aprende a ignorar — que es la unica
    forma de que un aviso no sirva para nada. Se avisa a la TERCERA seguida (una
    hora) y UNA sola vez por racha; cuando vuelve a cargar, avisa de la mejoria.

    Devuelve True si aviso, para poder comprobarlo.
    """
    global _orq_fallos, _orq_paso_alguna_vez
    if ok:
        _log_movil.info("Orquestador: jornada actualizada.")
        _orq_paso_alguna_vez = True
        hubo = _orq_fallos >= _ORQ_AVISAR_TRAS
        _orq_fallos = 0
        if hubo:
            try:
                core.notificar_evento("La cartelera vuelve a cargarse",
                                      "El orquestador volvio a terminar bien.")
            except Exception:
                pass
        return hubo
    if det == "no esta":
        return False
    _orq_fallos += 1
    _log_movil.warning("Orquestador fallo (%d seguidas): %s", _orq_fallos, det)
    if _orq_fallos != _ORQ_AVISAR_TRAS:
        return False
    detalle = str(det)
    if "3221225786" in detalle:
        detalle += "  (0xC000013A: a ese proceso lo mataron desde fuera)"
    try:
        core.notificar_evento(
            "La cartelera no se esta actualizando",
            "El orquestador fallo %d veces seguidas (unos %d minutos).\n"
            "Ultimo: %s\n\n"
            "Sin el no llegan las carreras nuevas y los tickets nacen sin enlace "
            "a su carrera." % (_orq_fallos, _orq_fallos * 20, detalle))
    except Exception:
        pass
    return True


def _iniciar_orquestador():
    global _hilo_orquestador
    if _hilo_orquestador and _hilo_orquestador.is_alive():
        return

    def _bucle():
        import time as _t
        while True:
            try:
                # Primero los huerfanos: un ticket sin enlace no se resuelve nunca,
                # asi que se repara antes de nada y no depende de que alguien se
                # acuerde. Danny: "todos los malditos tickets hay que resolverlos".
                try:
                    core.reparar_tickets_sin_enlace()
                except Exception:
                    pass
                ok, det = _correr_orquestador_una_vez()
                _anotar_orquestador(ok, det)
            except Exception:
                pass      # nunca puede tumbar el servidor
            _t.sleep(1200)          # 20 minutos

    _hilo_orquestador = threading.Thread(target=_bucle, daemon=True)
    _hilo_orquestador.start()


if __name__ == "__main__":
    import copy
    import socket
    import threading
    import time
    import traceback as _traceback
    import uvicorn

    # ── Registro a archivo ─────────────────────────────────────────────────────
    # El servidor corre con pythonw.exe (sin ventana) y con stdout/stderr
    # redirigidos a _srv_out.txt/_srv_err.txt: nadie ve la consola. Todo lo
    # importante cae en movil_api.log, junto a este script.
    _DIR = os.path.dirname(os.path.abspath(__file__))
    _ARCHIVO_LOG = os.path.join(_DIR, "movil_api.log")
    try:
        _fh = logging.FileHandler(_ARCHIVO_LOG, encoding="utf-8")
        _fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
        _log_movil.addHandler(_fh)
        _log_movil.setLevel(logging.INFO)
        _log_movil.propagate = False   # a nuestro archivo y nada más
    except Exception:
        pass

    # uvicorn usa sus propios loggers ("uvicorn", "uvicorn.error",
    # "uvicorn.access") que NO propagan a la raíz. Para que el detalle de una
    # caída (p. ej. el bind del 8100 o el traceback de un endpoint) también
    # quede en movil_api.log, se le agrega un FileHandler a su configuración.
    _log_config = None
    try:
        from uvicorn.config import LOGGING_CONFIG as _UVICORN_LOGGING
        _log_config = copy.deepcopy(_UVICORN_LOGGING)
        _log_config["disable_existing_loggers"] = False
        _log_config["formatters"]["movil"] = {
            "format": "%(asctime)s [%(levelname)s] %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        }
        _log_config["handlers"]["movil_archivo"] = {
            "class": "logging.FileHandler",
            "filename": _ARCHIVO_LOG,
            "encoding": "utf-8",
            "formatter": "movil",
        }
        for _nom in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            _log_config["loggers"][_nom]["handlers"].append("movil_archivo")
    except Exception:
        _log_config = None

    def _ip_local() -> str:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    # mDNS se anuncia UNA vez por proceso: en los reintentos no se vuelve a
    # registrar el mismo nombre (Zeroconf no admite duplicados y solo molesta).
    ip_local = _ip_local()
    threading.Thread(target=_anunciar_mdns, args=(ip_local,), daemon=True).start()

    # RECARGA AUTOMÁTICA: APAGADA salvo que se pida a propósito.
    #
    # Estaba prendida siempre, y eso reinicia el servidor cada vez que alguien
    # guarda un archivo del proyecto. Mientras se reinicia, el teléfono queda sin
    # servicio unos segundos y responde "Not Found" — que es como se lo vio: "el
    # servidor móvil a cada rato está caído". No estaba fallando, lo estaba
    # tumbando cada edición del código. Además levanta DOS procesos (vigilante +
    # servidor) en vez de uno, y en algo de lo que dependen las cajas eso no se
    # justifica.
    #
    # Para desarrollar:  set STABLETRACK_RELOAD=1  antes de arrancarlo.
    _recargar = (os.environ.get("STABLETRACK_RELOAD") or "").strip() in ("1", "true", "si")
    if _recargar:
        print("  (recarga automática ACTIVA — solo para desarrollo)")

    # ── Espera entre reintentos ────────────────────────────────────────────────
    # Arranca en 5 s y crece exponencial (5, 10, 20, 40… hasta 300 s) si el
    # servidor se cae seguido — un bucle de reinicios apurado hace más daño que
    # la caída. Si venía funcionando bien más de un minuto, la cuenta vuelve a
    # cero: una caída puntual no debe castigar al reintento siguiente.
    _REINTENTO_BASE = 5
    _REINTENTO_MAX = 300
    _reintento = 0
    _t0 = time.time()

    def _esperar() -> float:
        global _reintento, _t0
        if time.time() - _t0 > 60:
            _reintento = 0          # venía sano → la espera vuelve a empezar
        _reintento += 1
        _t0 = time.time()
        return min(_REINTENTO_BASE * (2 ** (_reintento - 1)), _REINTENTO_MAX)
    # Bucle de supervivencia: el servidor NO termina cuando algo falla — registra
    # el traceback, espera y vuelve a intentarlo. Lo único que lo detiene es un
    # apagado pedido a mano (Ctrl+C) o que uvicorn devuelva el control tras un
    # apagado ordenado.
    while True:
        try:
            # ── En el VPS ────────────────────────────────────────────────────
            # Ahí adelante hay un proxy (Caddy) que pone el HTTPS. El servidor
            # escucha SOLO en 127.0.0.1, o sea que desde internet no se lo puede
            # tocar directo: todo tiene que pasar por el proxy, y por lo tanto va
            # cifrado. Si escuchara en 0.0.0.0 cualquiera podría entrar por el
            # puerto 8100 sin cifrar y las claves viajarían a la vista. Tampoco
            # se recarga solo: en producción eso solo agrega una forma de que el
            # servidor se caiga. (Ahí además systemd tiene Restart=always; si
            # uvicorn devuelve el control, se sale limpio y systemd decide.)
            # El orquestador arranca con el servidor: es SU trabajo, no el de
            # las cajas. Va antes de ponerse a servir, en su propio hilo.
            try:
                _iniciar_orquestador()
            except Exception:
                pass
            # Y los lectores de fuentes, por lo mismo: no dependen de que alguien
            # inicie sesion, sino de que el servidor este prendido.
            try:
                _iniciar_colectores()
            except Exception:
                pass
            try:
                _revisar_bajas_cada_dia()
            except Exception:
                pass

            if TRAS_PROXY:
                print("Modo VPS: escuchando solo en 127.0.0.1:8100, detrás del proxy con HTTPS.")
                uvicorn.run(app, host="127.0.0.1", port=8100,
                            log_config=_log_config)
                _log_movil.info("Servidor móvil detenido (apagado ordenado).")
                break

            # ── En la PC de trabajo ──────────────────────────────────────────
            # Cierra el servidor anterior si quedó tomando el puerto: sin esto,
            # arrancar de nuevo no sirve de nada (el proceso viejo se queda con
            # el puerto, el nuevo muere con el bind error y el teléfono sigue
            # hablando con la versión anterior).
            if _liberar_puerto(8100):
                print("Se cerró el servidor anterior que había quedado abierto.")
            print("=" * 60)
            print("StableTrack Pro — Servidor móvil")
            print("  En esta PC:        http://localhost:8100")
            print(f"  Desde el celular:  http://{ip_local}:8100   (misma red WiFi)")
            print("=" * 60)
            if _recargar:
                print("  (recarga automática ACTIVA — solo para desarrollo)")

            # Se pasa la app por ruta ("server:app") porque recargar exige poder
            # volver a importar el módulo; con el objeto ya construido uvicorn no
            # puede.
            uvicorn.run("server:app", host="0.0.0.0", port=8100, reload=_recargar,
                        reload_dirs=[_DIR], log_config=_log_config)
            _log_movil.info("Servidor móvil detenido (apagado ordenado).")
            break

        except OSError as exc:
            # UN SOLO SERVIDOR, NUNCA DOS.
            #
            # Si el puerto ya lo tiene OTRO servidor sano, este sobra: se va y ya.
            # Antes se quedaba en el bucle reintentando PARA SIEMPRE —vivo,
            # ocupando memoria y sin servir a nadie—, y cada arranque dejaba otro
            # igual. Se encontraron dos servidores y dos de cada daemon corriendo
            # a la vez el 22 ago 2026, contra la regla de Danny de una sola
            # instancia por proceso. (Y con Stake eso hace daño de verdad: uno
            # atascado en el login deja tirado el aviso de "pide login" mientras
            # el otro lee bien, y el semaforo no sabe a cual creerle.)
            #
            # Solo cuando el puerto esta ocupado Y quien lo tiene CONTESTA. Si
            # esta ocupado por algo muerto, se sigue reintentando como siempre.
            _ocupado = getattr(exc, "errno", None) in (48, 98, 10048)
            if _ocupado and _hay_servidor_sano(8100):
                _log_movil.info("Ya hay un servidor móvil sano en el 8100. "
                                "Este sobra y se cierra (uno solo, nunca dos).")
                break
            _espera = _esperar()
            _log_movil.error("Servidor caído (%s), reconectando en %d segundos...",
                             exc, _espera)
            time.sleep(_espera)

        except KeyboardInterrupt:
            # Única salida "a propósito": cerrar a mano. Todo lo demás se
            # reintenta.
            _log_movil.info("Servidor móvil detenido por el usuario (Ctrl+C).")
            break

        except SystemExit:
            # uvicorn sale con SystemExit(3) = STARTUP_FAILURE cuando NO pudo
            # arrancar (p. ej. el puerto 8100 sigue ocupado). No es un cierre
            # manual: se registra con el traceback completo y se reintenta.
            _espera = _esperar()
            _log_movil.error("Servidor caído, reconectando en %d segundos...",
                             _espera)
            _log_movil.error(_traceback.format_exc())
            time.sleep(_espera)

        except (ConnectionError, TimeoutError) as exc:
            # Errores de red/socket: cae el listener o se pierde una conexión
            # crítica. Mismo tratamiento: registro completo y reintento.
            _espera = _esperar()
            _log_movil.error("Servidor caído (error de red/socket: %s: %s), "
                             "reconectando en %d segundos...",
                             type(exc).__name__, exc, _espera)
            _log_movil.error(_traceback.format_exc())
            time.sleep(_espera)

        except Exception as exc:
            # Cualquier otra cosa (framework, DB, lo inesperado): jamás se cae el
            # proceso definitivamente.
            _espera = _esperar()
            _log_movil.error("Servidor caído (%s: %s), reconectando en %d segundos...",
                             type(exc).__name__, exc, _espera)
            _log_movil.error(_traceback.format_exc())
            time.sleep(_espera)
