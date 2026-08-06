# -*- coding: utf-8 -*-
"""
StableTrack Pro — Cajero de Apuestas de Caballos (DEMO)
Ejecutar con: python cajero.py
"""

import tkinter as tk
from tkinter import font as tkfont
from datetime import datetime, timedelta
import random
import sqlite3
import json
import os
import re
import sys
import threading
import hashlib
import secrets   # códigos de recuperación de contraseña (aleatoriedad criptográfica)
try:
    import requests as _requests
    _REQUESTS_OK = True
except ImportError:
    _REQUESTS_OK = False


def resource_path(relative_path):
    """Devuelve la ruta correcta tanto en desarrollo como empaquetado con PyInstaller."""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


# ── Rutas de archivos ────────────────────────────────────────────────────────
# IMPORTANTE (empaquetado): cuando la app está compilada con PyInstaller, `__file__`
# apunta a una carpeta TEMPORAL que se borra al cerrar. Los datos vivos (DB, JSON,
# heartbeats) deben vivir JUNTO al .exe para que persistan. Por eso, si está
# empaquetada, anclamos todo a la carpeta del ejecutable.
if getattr(sys, "frozen", False):
    _DIR = os.path.dirname(sys.executable)
else:
    _DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH     = os.path.join(_DIR, "stabletrack.db")   # la DB NO se mueve (datos vivos)

# Interruptor de PRUEBA de modo sin internet (solo superadmin lo togglea). Cuando es
# True, _hay_internet() reporta False aunque haya conexión, para ensayar el offline.
_MODO_PRUEBA_OFFLINE = False


def _ocultar_ruta(ruta):
    """Aplica atributo oculto en Windows (sin abrir ventana de consola). En otros SO
    la ocultación es por nombre con punto, así que aquí no hace nada."""
    try:
        if os.name == "nt" and os.path.exists(ruta):
            import subprocess
            subprocess.run(["attrib", "+h", ruta], capture_output=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass


def _app_data_dir():
    """Carpeta de datos creada por la app. En Windows: %APPDATA%\\StableTrackPro
    (oculta). En Linux/Mac: ~/.stabletrackpro. Se crea si no existe."""
    if os.name == "nt":
        base = os.path.join(os.environ.get("APPDATA") or _DIR, "StableTrackPro")
    else:
        base = os.path.join(os.path.expanduser("~"), ".stabletrackpro")
    try:
        os.makedirs(base, exist_ok=True)
        _ocultar_ruta(base)
    except Exception:
        base = _DIR   # último recurso: junto al ejecutable
    return base


_APP_DATA = _app_data_dir()


def _ruta_datos(nombre: str) -> str:
    """Ruta de un archivo que crea la app, en la carpeta de datos. En Linux/Mac
    antepone un punto al nombre (oculto). En Windows se oculta con atributo."""
    if os.name == "nt":
        return os.path.join(_APP_DATA, nombre)
    return os.path.join(_APP_DATA, nombre if nombre.startswith(".") else "." + nombre)


# config.json ahora vive en la carpeta de datos (oculta). Migra el que estuviera
# junto al ejecutable para no perder la configuración de instalaciones previas.
CONFIG_PATH = _ruta_datos("config.json")
_old_config = os.path.join(_DIR, "config.json")
if os.path.exists(_old_config) and not os.path.exists(CONFIG_PATH):
    try:
        import shutil
        shutil.copy2(_old_config, CONFIG_PATH)
    except Exception:
        pass
_ocultar_ruta(CONFIG_PATH)
# Señal de CIERRE EXACTO escrita por el daemon TwinSpires (tote real, sin el
# atraso de ~21s de TVG). Ver daemon_twinspires.py en STScrap.
TS_OFF_PATH  = os.path.join(_DIR, "twinspires_off.json")
TS_LOCK_PATH = os.path.join(_DIR, "twinspires_daemon.lock")  # PID del daemon (guard sin wmic)
_ts_relaunch_ts = 0.0   # epoch del último (re)lanzamiento del daemon (gracia de arranque)
# Daemon STAKE (cierre por "Closed"/"Abandoned" desde su propio Chrome oculto; reemplaza
# al userscript). Solo se lanza si existe stake_url.txt (URL confirmada por el usuario).
STAKE_LOCK_PATH = os.path.join(_DIR, "stake_daemon.lock")
STAKE_HB_PATH   = os.path.join(_DIR, "stake_daemon.hb")     # heartbeat de salud
STAKE_URL_FILE  = os.path.join(_DIR, "stake_url.txt")
_stake_relaunch_ts = 0.0
MULTI_FUENTE_OFF_PATH = os.path.join(_DIR, "multi_fuente_off.json")
# Daemon de RESULTADOS (llena pagos_carrera desde TVG/Equibase/OTB). Heartbeat de salud:
# si queda rancio, el proceso vive pero su hilo de resultados se colgó → reiniciar.
RESULTADOS_HB_PATH  = os.path.join(_DIR, "resultados_daemon.hb")
_resultados_relaunch_ts = 0.0

# ── Usuario dueño (hardcodeado — los cajeros se gestionan en config.json) ─────
USUARIO_DUEÑO = {"password": "dueño2026", "rol": "dueño", "nombre": "Propietario"}

# Super-admin del SISTEMA (tú): monitorea a todos los clientes, cobra el % por
# ticket y puede deshabilitar a quien no paga. Login especial, separado de todo.
SUPER_ADMIN = {"usuario": "SUPERADMIN", "password": "super2026", "rol": "superadmin"}

# Comisión FIJA de StableTrack: 0,45% de lo apostado (NO 4,5%). Se aplica sobre el
# monto de cada ticket no anulado. Es el piso que le queda a StableTrack cuando un
# vendedor trajo al cliente; el vendedor le vende por encima y la diferencia es su
# margen. Si el cliente NO tiene vendedor, todo lo que paga es de StableTrack.
# Va acá arriba porque se usa como valor por defecto de crear_cliente() y esos
# defaults se evalúan al importar el archivo.
PCT_STABLETRACK_DEFAULT = 0.45

# Cajeros por defecto que se graban en config.json la primera vez
_CAJEROS_DEFAULT = {
    "CAJ001": {"nombre": "Cajero Principal", "password": "1234", "activo": True},
}

# ── Configuración de sede / cajero ────────────────────────────────────────────
def _cargar_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        cfg = {}
    cfg.setdefault("sede",           "Sede Principal")
    cfg.setdefault("monto_min",      1000)
    cfg.setdefault("monto_max",      500000)
    cfg.setdefault("min_anulacion",  30)
    # Hipódromos permitidos: None = todos (predeterminado). Lista de códigos = solo
    # esos. Override por cajero en "hipodromos_por_cajero" = {caja_id: [códigos]}.
    cfg.setdefault("hipodromos_permitidos", None)
    cfg.setdefault("hipodromos_por_cajero", {})
    # Moneda del sistema (COP/CLP/USD/EUR/VES) e incentivo al jugador (monto extra
    # a pagar por cada 'unidad' apostada — 1000 en pesos, 1 en dólar/euro/bolívar).
    cfg.setdefault("moneda",    "COP")
    cfg.setdefault("incentivo", 0)
    # Plazo máximo (en HORAS) que tiene el apostador para cobrar un ticket ganador.
    # Por defecto 24 horas desde la emisión. Pasado ese plazo el ticket vence.
    cfg.setdefault("horas_cobro", 24)
    # Minutos que espera el cierre POR RELOJ cuando NO hay internet (sin fuentes en
    # vivo). Con internet se mantienen los 20 min habituales. Configurable 1–30.
    cfg.setdefault("offline_cierre_minutos", 5)
    # Cajeros: dict {login: {nombre, password, activo}}
    # Migra formato antiguo ({login: str}) al nuevo automáticamente
    raw = cfg.get("cajeros", {})
    cajeros_norm = {}
    for login, val in raw.items():
        if isinstance(val, dict):
            cajeros_norm[login] = val
        else:                       # formato antiguo: era solo el nombre
            cajeros_norm[login] = {"nombre": str(val), "password": "1234", "activo": True}
    if not cajeros_norm:
        cajeros_norm = dict(_CAJEROS_DEFAULT)
    cfg["cajeros"] = cajeros_norm
    _aplicar_moneda(cfg)   # fija la moneda activa global
    return cfg


def _codigos_permitidos(cfg: dict, caja_id: str):
    """Set de códigos de hipódromo permitidos para un cajero, o None si no hay
    restricción (mostrar todos). Usa el override por cajero si existe; si no, el
    predeterminado (para todos)."""
    por_cajero = cfg.get("hipodromos_por_cajero") or {}
    if caja_id and caja_id in por_cajero:
        lst = por_cajero.get(caja_id)
    else:
        lst = cfg.get("hipodromos_permitidos")
    if lst is None:
        return None
    return set(lst)


def _nombre_cajero(usuario: dict, config: dict) -> str:
    """Nombre a mostrar para un cajero: lee del campo 'nombre' dentro de config['cajeros']."""
    login = usuario.get("login", "")
    dato  = config.get("cajeros", {}).get(login)
    if isinstance(dato, dict):
        return dato.get("nombre") or usuario.get("nombre", "Cajero")
    return usuario.get("nombre", "Cajero")

def _desocultar_ruta(ruta):
    """Quita el atributo oculto en Windows. Necesario ANTES de reescribir un archivo
    oculto en modo 'w': Windows rechaza abrir-para-truncar un archivo oculto
    (PermissionError). Después se vuelve a ocultar con _ocultar_ruta."""
    try:
        if os.name == "nt" and os.path.exists(ruta):
            import subprocess
            subprocess.run(["attrib", "-h", ruta], capture_output=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass


def _guardar_config(cfg: dict):
    _desocultar_ruta(CONFIG_PATH)   # Windows: no deja truncar un archivo oculto
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    _ocultar_ruta(CONFIG_PATH)


# ── Impresora ─────────────────────────────────────────────────────────────────
# La impresora es de la MÁQUINA, no del negocio: cada caja tiene la suya enchufada.
# Por eso vive en config.json (que está en %APPDATA% de cada equipo) y NO en la
# base compartida. Antes había un nombre fijo en el código ("Xprinter 58IIH"), así
# que un cliente con otra marca nunca entraba por el camino del driver de Windows.

# Palabras que aparecen en el nombre de casi cualquier térmica de tickets. Sirven
# para adivinar sola cuál es cuando nadie la eligió a mano.
_PISTAS_TERMICA = ("xprinter", "pos-58", "pos58", "pos-80", "pos80", "tm-t", "epson tm",
                   "3nstar", "termica", "térmica", "thermal", "receipt", "ticket",
                   "rp58", "rp80", "zjiang", "gprinter", "bixolon", "star tsp")


def listar_impresoras_windows():
    """Nombres de las impresoras instaladas EN ESTE equipo. [] si no es Windows o
    si no está pywin32 (ahí se imprime por USB directo o PDF)."""
    try:
        import win32print  # type: ignore
        return [p[2] for p in win32print.EnumPrinters(
            win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)]
    except Exception:
        return []


def resolver_impresora():
    """Nombre EXACTO de la impresora a usar en este equipo, o None si no hay.

    1) La que eligió el usuario en Configuración (coincidencia por texto, para que
       valga un nombre parcial).
    2) Si no eligió ninguna, se busca sola una térmica por su nombre.
    3) Si tampoco, None → el que imprime cae a USB directo y después a PDF.
    """
    instaladas = listar_impresoras_windows()
    if not instaladas:
        return None
    elegida = (_cargar_config().get("impresora_nombre") or "").strip()
    if elegida:
        for nombre in instaladas:
            if elegida.lower() in nombre.lower():
                return nombre
        # La eligió pero ya no está (la desenchufaron o cambió de nombre): se sigue
        # al auto-descubrimiento en vez de no imprimir nada.
    for nombre in instaladas:
        bajo = nombre.lower()
        if any(p in bajo for p in _PISTAS_TERMICA):
            return nombre
    return None


def imprimir_win32(texto: str) -> bool:
    """Manda el ticket por el driver de Windows a la impresora de ESTE equipo.

    Está a nivel de módulo (y no dentro del mixin del cajero) para que también la
    pueda usar la prueba de impresión desde Configuración del dueño: si no, había
    que duplicar el armado de ESC/POS y terminarían separándose con el tiempo.
    """
    try:
        import win32print  # type: ignore
        nombre = resolver_impresora()
        if nombre is None:
            return False

        ESC, GS = b'\x1b', b'\x1d'
        BOLD_ON, BOLD_OFF = ESC + b'E\x01', ESC + b'E\x00'
        # Marcas del texto del ticket: [SEDE] y [B] van en negrita, [SEP] es una
        # línea separadora, el resto sale tal cual.
        data = ESC + b'@'   # inicializar impresora
        for ln in texto.split("\n"):
            if ln.startswith("[SEDE]"):
                data += BOLD_ON + ln[6:].encode("cp1252", errors="replace") + b'\n' + BOLD_OFF
            elif ln.startswith("[SEP]"):
                data += ln[5:].encode("cp1252", errors="replace") + b'\n'
            elif ln.startswith("[B]"):
                data += BOLD_ON + ln[3:].encode("cp1252", errors="replace") + b'\n' + BOLD_OFF
            else:
                data += ln.encode("cp1252", errors="replace") + b'\n'
        data += b'\n\n\n' + GS + b'V\x41\x03'   # corte parcial

        hP = win32print.OpenPrinter(nombre)
        try:
            win32print.StartDocPrinter(hP, 1, ("Ticket StableTrack", None, "RAW"))
            win32print.StartPagePrinter(hP)
            win32print.WritePrinter(hP, data)
            win32print.EndPagePrinter(hP)
            win32print.EndDocPrinter(hP)
        finally:
            win32print.ClosePrinter(hP)
        return True
    except Exception:
        return False


# ── Conectividad ──────────────────────────────────────────────────────────────
_internet_estado = {"ok": True, "ts": 0.0}
_INTERNET_TTL = 12   # s: cachea el resultado para no bloquear la UI en cada consulta


def _hay_internet(ttl: float = _INTERNET_TTL) -> bool:
    """True si hay conexión (prueba 8.8.8.8:53, timeout 3s). Devuelve SIEMPRE al
    instante el último estado conocido y refresca en segundo plano: esta función se
    llama en caliente (estado_carrera, tick) y un socket de 3s bloqueando la UI la
    congelaría. El modo prueba del superadmin fuerza False."""
    if _MODO_PRUEBA_OFFLINE:
        return False
    import time as _t
    ahora = _t.monotonic()
    if ahora - _internet_estado["ts"] >= ttl and not _internet_estado.get("checking"):
        _internet_estado["checking"] = True

        def _chk():
            import socket
            try:
                s = socket.create_connection(("8.8.8.8", 53), timeout=3)
                s.close()
                ok = True
            except Exception:
                ok = False
            _internet_estado["ok"] = ok
            _internet_estado["ts"] = _t.monotonic()
            _internet_estado["checking"] = False

        threading.Thread(target=_chk, daemon=True).start()
    return _internet_estado["ok"]


_offline_min_cache = {"val": 5, "ts": 0.0}


def _offline_cierre_minutos() -> int:
    """Minutos de cierre por reloj cuando NO hay internet (de config, cacheado 10s,
    limitado a 1–30)."""
    import time as _t
    ahora = _t.monotonic()
    if ahora - _offline_min_cache["ts"] > 10:
        try:
            m = int(_cargar_config().get("offline_cierre_minutos", 5))
        except Exception:
            m = 5
        _offline_min_cache["val"] = max(1, min(30, m))
        _offline_min_cache["ts"] = ahora
    return _offline_min_cache["val"]


# ── Log de diagnóstico de cierres (SOLO superadmin) ───────────────────────────
_SUPERADMIN_FLAGS = os.path.join(_APP_DATA, ".superadmin_flags.json")
_CIERRES_LOG      = os.path.join(_APP_DATA, "cierres.log")
_cierres_logueados = set()   # dedup por key dentro del proceso


def _maximizar_ventana(win):
    """Abre una ventana Toplevel maximizada (todas deben abrir así)."""
    try:
        win.state("zoomed")
    except Exception:
        try:
            win.attributes("-zoomed", True)   # respaldo en algunos entornos
        except Exception:
            pass


# Medios de pago: son SUGERENCIAS, no una lista cerrada. El campo se escribe libre
# porque ninguna lista cubre todo lo que se usa de verdad (bancos locales, billeteras,
# cripto, pagos partidos), y una opción "Otro" pierde justo el dato que importa.
_MEDIOS_PAGO_SUGERIDOS = ["Efectivo", "Transferencia", "Zelle", "Pago móvil",
                          "Nequi", "Daviplata", "Binance", "PayPal"]


# ── Ficha del cliente: UNA sola definición para las 4 pantallas ───────────────
# Superadmin y Vendedor, en computadora y en teléfono, piden EXACTAMENTE lo mismo.
# Antes cada pantalla tenía su propia lista y se fueron separando: en el teléfono
# faltaban contacto, medios de pago y notas, y el día de cobro no estaba en ninguna.
# (etiqueta, clave, valor_por_defecto, tipo)  tipo: texto | numero | dia | clave
CAMPOS_CLIENTE = [
    ("Nombre del local",            "nombre_negocio", "",  "texto"),
    ("Usuario (para entrar)",       "usuario",        "",  "texto"),
    ("Contraseña",                  "password",       "",  "clave"),
    ("Nombre",                      "nombre",         "",  "texto"),
    ("Apellido",                    "apellido",       "",  "texto"),
    ("País",                        "pais",           "",  "texto"),
    ("Teléfono / contacto",         "contacto",       "",  "texto"),
    ("Email",                       "email",          "",  "texto"),
    ("N° de locales",               "num_locales",    "1", "numero"),
    ("N° de cajeros por local",     "num_cajas",      "3", "numero"),
    ("Día de cobro",                "dia_cobro",      "",  "dia"),
    ("Medios de pago preferidos",   "medios_pago",    "",  "texto"),
    ("Recomendado por",             "referido_por",   "",  "texto"),
    ("Notas / comentarios",         "notas",          "",  "texto"),
]


def campos_cliente(rol):
    """La misma ficha para los dos perfiles; solo cambia el campo de porcentaje.

    · Superadmin escribe el % TOTAL que paga el cliente (es dueño de la relación).
    · Vendedor escribe SOLO SU MARGEN: el porcentaje de StableTrack es fijo y no
      se toca desde ninguna pantalla.
    """
    pct = (("% que paga", "porcentaje", f"{PCT_STABLETRACK_DEFAULT}", "numero")
           if rol == "superadmin" else
           ("Mi comisión (%)", "margen", "0", "numero"))
    campos = list(CAMPOS_CLIENTE)
    campos.insert(8, pct)   # después de Email, antes de los números
    return campos


def _pintar_campos_cliente(frm, campos, valores=None, colores=None, columnas=2):
    """Dibuja la ficha del cliente y devuelve {clave: StringVar}.

    Compartido por Superadmin y Vendedor para que las dos pinten lo mismo. `colores`
    permite adaptarlo al tema de cada panel (oscuro / verde claro).
    """
    import tkinter as _tk
    from tkinter import ttk as _ttk
    c = colores or {"fondo": "#0F172A", "etiqueta": "#CBD5E1",
                    "campo_bg": "#1E293B", "campo_fg": "white"}
    valores = valores or {}
    vs = {}
    for i, (lbl, key, dflt, tipo) in enumerate(campos):
        col = (i % columnas) * 2
        row = i // columnas
        _tk.Label(frm, text=lbl + ":", bg=c["fondo"], fg=c["etiqueta"],
                  font=("Segoe UI", 10), anchor="e", width=24
                  ).grid(row=row, column=col, sticky="e", pady=3, padx=(0, 8))
        actual = valores.get(key)
        v = _tk.StringVar(value=(str(actual) if actual not in (None, "") else dflt))
        vs[key] = v
        if tipo == "dia":
            cb = _ttk.Combobox(frm, textvariable=v, values=["Sin día fijo"] + DIAS_SEMANA,
                               state="readonly", font=("Segoe UI", 10), width=20)
            cb.grid(row=row, column=col + 1, sticky="w", pady=3, padx=(0, 14))
            try:
                d = int(actual)
                v.set(DIAS_SEMANA[d] if 0 <= d <= 6 else "Sin día fijo")
            except Exception:
                v.set("Sin día fijo")
        else:
            _tk.Entry(frm, textvariable=v, font=("Segoe UI", 10), width=22,
                      bg=c["campo_bg"], fg=c["campo_fg"], insertbackground=c["campo_fg"],
                      relief="flat", show=("*" if tipo == "clave" else "")
                      ).grid(row=row, column=col + 1, sticky="w", pady=3,
                             padx=(0, 14), ipady=3)
    return vs


def leer_campos_cliente(vs, rol):
    """Convierte lo escrito en el formulario a los datos que espera la base.
    Devuelve (datos, error). El día se guarda como número (0=lunes … 6=domingo)."""
    d = {k: (v.get().strip() if hasattr(v, "get") else v) for k, v in vs.items()}
    if not d.get("usuario"):
        return None, "El usuario es obligatorio."
    if d["usuario"].upper() in (SUPER_ADMIN["usuario"], "DUEÑO", "DUENO"):
        return None, "Ese usuario está reservado. Elige otro."
    try:
        d["num_locales"] = int(d.get("num_locales") or 1)
        d["num_cajas"] = int(d.get("num_cajas") or 3)
    except ValueError:
        return None, "Los números de locales y cajeros deben ser números."
    try:
        if rol == "superadmin":
            d["porcentaje"] = float(d.get("porcentaje") or PCT_STABLETRACK_DEFAULT)
        else:
            # El vendedor solo escribe su margen: el fijo se suma acá.
            d["porcentaje"] = pct_total_desde_margen(d.pop("margen", 0))
    except ValueError:
        return None, "El porcentaje debe ser un número."
    _d = d.get("dia_cobro", "")
    d["dia_cobro"] = DIAS_SEMANA.index(_d) if _d in DIAS_SEMANA else -1
    return d, ""


def _dialogo_nuevo_local(parent, cliente_id, al_terminar=None):
    """Crea un local para un cliente. Compartido por Superadmin y Vendedor: antes
    NINGUNO de los dos podía hacerlo (solo el propio dueño desde su panel), así que
    dar de alta un local nuevo obligaba a entrar como el cliente.

    Respeta el límite de locales del plan del cliente.
    """
    import tkinter as _tk
    from tkinter import messagebox as _mb

    cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
    if not cli:
        return
    actuales = listar_locales(cliente_id)
    limite = int(cli.get("limite_locales", 1) or 1)
    if len(actuales) >= limite:
        _mb.showwarning("Límite de locales",
            f"«{cli.get('nombre_negocio') or cli.get('usuario')}» ya tiene sus {limite} "
            f"local(es) del plan.\n\nPara agregar más hay que subirle el límite primero "
            f"(Editar cliente → N° de locales).", parent=parent)
        return

    dlg = _tk.Toplevel(parent); dlg.title("Nuevo local")
    dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
    _tk.Label(dlg, text="NUEVO LOCAL", bg=COLOR_AZUL, fg="white",
              font=("Segoe UI", 11, "bold"), pady=9).pack(fill="x")
    _tk.Label(dlg, text=f"Para {cli.get('nombre_negocio') or cli.get('usuario')}  "
              f"({len(actuales)} de {limite} usados)",
              bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 9)).pack(pady=(8, 0))
    frm = _tk.Frame(dlg, bg="#0F172A", padx=22, pady=12); frm.pack()
    campos = [("Nombre del local", "nombre", ""), ("Encargado", "encargado", ""),
              ("Dirección", "direccion", ""), ("Ciudad", "ciudad", ""),
              ("País", "pais", cli.get("pais", "") or ""), ("Teléfono", "telefono", ""),
              ("Límite de cajeros", "limite_cajeros",
               str(cli.get("limite_cajeros_local", 3) or 3))]
    vs = {}
    for i, (lbl, key, dflt) in enumerate(campos):
        _tk.Label(frm, text=lbl + ":", bg="#0F172A", fg="#CBD5E1", font=("Segoe UI", 10),
                  anchor="e", width=17).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
        v = _tk.StringVar(value=dflt); vs[key] = v
        _tk.Entry(frm, textvariable=v, font=("Segoe UI", 10), width=26, relief="flat",
                  bg="#1E293B", fg="white", insertbackground="white"
                  ).grid(row=i, column=1, sticky="w", pady=4, ipady=3)
    lbl_e = _tk.Label(dlg, text="", bg="#0F172A", fg="#F87171", font=("Segoe UI", 9))
    lbl_e.pack()

    def _crear():
        nombre = vs["nombre"].get().strip()
        if not nombre:
            lbl_e.configure(text="El local necesita un nombre."); return
        try:
            lim = int(vs["limite_cajeros"].get() or 3)
        except ValueError:
            lbl_e.configure(text="El límite de cajeros debe ser un número."); return
        lid = crear_local(cliente_id, nombre, lim, vs["direccion"].get().strip(),
                          vs["ciudad"].get().strip(), vs["pais"].get().strip(),
                          vs["telefono"].get().strip())
        if not lid:
            lbl_e.configure(text="No se pudo crear el local."); return
        if vs["encargado"].get().strip():
            actualizar_local(lid, encargado=vs["encargado"].get().strip())
        dlg.destroy()
        _mb.showinfo("Local creado", f"Local «{nombre}» creado.", parent=parent)
        if al_terminar:
            try: al_terminar()
            except Exception: pass

    RoundedButton(dlg, text="CREAR LOCAL", bg=COLOR_VERDE, fg="white",
                  font=("Segoe UI", 10, "bold"), pady=8, cursor="hand2",
                  command=_crear).pack(fill="x", padx=22, pady=(8, 6))
    RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
                  font=("Segoe UI", 9), pady=6, cursor="hand2",
                  command=dlg.destroy).pack(fill="x", padx=22, pady=(0, 14))


def _pedir_clave_nueva(parent, titulo, mensaje, minimo=4):
    """Pide una contraseña NUEVA escribiéndola DOS VECES y verifica que coincidan.

    En todo el programa una clave nueva se escribe siempre dos veces: si se pide una
    sola vez y el usuario la tipea mal, nadie se entera hasta que ya no puede entrar.
    Devuelve la clave nueva, o None si se canceló (los errores ya se avisaron acá).
    """
    import tkinter as _tk
    from tkinter import messagebox as _mb

    dlg = _tk.Toplevel(parent); dlg.title(titulo)
    dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
    _tk.Label(dlg, text=titulo, bg=COLOR_AZUL, fg="white",
              font=("Segoe UI", 11, "bold"), pady=9).pack(fill="x")
    cuerpo = _tk.Frame(dlg, bg="#0F172A", padx=22, pady=14); cuerpo.pack(fill="both", expand=True)
    _tk.Label(cuerpo, text=mensaje, bg="#0F172A", fg="#CBD5E1", font=("Segoe UI", 9),
              justify="left", wraplength=330).grid(row=0, column=0, columnspan=2,
                                                   sticky="w", pady=(0, 10))
    v1, v2 = _tk.StringVar(), _tk.StringVar()
    for i, (etq, var) in enumerate([("Nueva contraseña:", v1), ("Repetir la nueva:", v2)], start=1):
        _tk.Label(cuerpo, text=etq, bg="#0F172A", fg="#CBD5E1", font=("Segoe UI", 10),
                  anchor="e", width=17).grid(row=i, column=0, sticky="e", pady=5, padx=(0, 8))
        _tk.Entry(cuerpo, textvariable=var, show="•", font=("Segoe UI", 10), width=24,
                  relief="flat", bg="#1E293B", fg="white", insertbackground="white"
                  ).grid(row=i, column=1, sticky="w", pady=5, ipady=3)
    lbl_err = _tk.Label(cuerpo, text="", bg="#0F172A", fg="#F87171", font=("Segoe UI", 9),
                        wraplength=330, justify="left")
    lbl_err.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    resultado = {"clave": None}

    def _aceptar():
        n1, n2 = v1.get().strip(), v2.get().strip()
        if len(n1) < minimo:
            lbl_err.configure(text=f"La contraseña debe tener al menos {minimo} caracteres."); return
        if n1 != n2:
            lbl_err.configure(text="Las dos contraseñas nuevas no coinciden."); return
        resultado["clave"] = n1
        dlg.destroy()

    RoundedButton(dlg, text="Guardar contraseña", bg=COLOR_VERDE, fg="white",
                  font=("Segoe UI", 10, "bold"), pady=8, cursor="hand2",
                  command=_aceptar).pack(fill="x", padx=22, pady=(0, 6))
    RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
                  font=("Segoe UI", 9), pady=6, cursor="hand2",
                  command=dlg.destroy).pack(fill="x", padx=22, pady=(0, 14))
    dlg.wait_window()
    return resultado["clave"]


def _popup_calendario(parent_root, var, titulo="Elegir fecha"):
    """Popup de calendario reusable, sin depender de self.T/fuentes de una clase
    en particular (para poder llamarlo desde Dueño, Superadmin y Vendedor por
    igual). Fija `var` (tk.StringVar) a 'YYYY-MM-DD'. Usado en los diálogos de
    'Registrar pago' — antes pedían un "Periodo" en texto libre en vez de una
    fecha real elegible en calendario."""
    import calendar as _cal
    win = tk.Toplevel(parent_root); win.title(titulo)
    win.configure(bg="#1E293B"); win.grab_set(); win.resizable(False, False)
    tk.Label(win, text=f"📅 {titulo}", bg=COLOR_AZUL, fg="white",
             font=("Segoe UI", 10, "bold"), pady=6).pack(fill="x")
    try:
        base = datetime.strptime((var.get() or "").strip(), "%Y-%m-%d")
    except Exception:
        base = datetime.now()
    estado = {"y": base.year, "m": base.month}
    cont = tk.Frame(win, bg="#1E293B", padx=12, pady=10); cont.pack()
    hdr = tk.Frame(cont, bg="#1E293B"); hdr.pack(fill="x")
    lbl = tk.Label(hdr, text="", bg="#1E293B", fg="white", font=("Segoe UI", 10, "bold"))
    grid = tk.Frame(cont, bg="#1E293B"); grid.pack(pady=(8, 0))
    meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
             "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

    def _sel(y, m, d):
        var.set(f"{y:04d}-{m:02d}-{d:02d}"); win.destroy()

    def _pintar():
        for w in grid.winfo_children():
            w.destroy()
        y, m = estado["y"], estado["m"]
        lbl.configure(text=f"{meses[m-1]} {y}")
        for i, d in enumerate(["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"]):
            tk.Label(grid, text=d, bg="#1E293B", fg="#94A3B8",
                     font=("Segoe UI", 8), width=3).grid(row=0, column=i, padx=1, pady=1)
        hoy = datetime.now().date()
        for r, semana in enumerate(_cal.Calendar(firstweekday=0).monthdayscalendar(y, m), start=1):
            for c, dia in enumerate(semana):
                if dia == 0:
                    continue
                es_hoy = (y == hoy.year and m == hoy.month and dia == hoy.day)
                tk.Button(grid, text=str(dia), width=3,
                          bg=(COLOR_AZUL if es_hoy else "#334155"),
                          fg="white", relief="flat", bd=0,
                          font=("Segoe UI", 9), cursor="hand2",
                          command=lambda dd=dia: _sel(y, m, dd)).grid(row=r, column=c, padx=1, pady=1)

    def _nav(delta):
        m = estado["m"] + delta; y = estado["y"]
        if m < 1: m, y = 12, y - 1
        elif m > 12: m, y = 1, y + 1
        estado["y"], estado["m"] = y, m
        _pintar()

    tk.Button(hdr, text="<", bg="#334155", fg="white", relief="flat", bd=0,
              font=("Segoe UI", 10, "bold"), padx=8, cursor="hand2",
              command=lambda: _nav(-1)).pack(side="left")
    lbl.pack(side="left", expand=True)
    tk.Button(hdr, text=">", bg="#334155", fg="white", relief="flat", bd=0,
              font=("Segoe UI", 10, "bold"), padx=8, cursor="hand2",
              command=lambda: _nav(1)).pack(side="right")
    _pintar()
    win.wait_window()


def _leer_flags():
    try:
        with open(_SUPERADMIN_FLAGS, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _guardar_flags(data: dict):
    _desocultar_ruta(_SUPERADMIN_FLAGS)
    with open(_SUPERADMIN_FLAGS, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    _ocultar_ruta(_SUPERADMIN_FLAGS)


# ── Contraseñas: hash, nunca texto plano (PBKDF2-HMAC-SHA256 + sal, sin
#    dependencias externas) ────────────────────────────────────────────────
_PWD_ALGO = "pbkdf2_sha256"
_PWD_ITERACIONES = 200_000


def _hash_password(password: str) -> str:
    """Hashea una contraseña para guardarla. Formato: 'pbkdf2_sha256$iter$sal$hash'
    (hex). Se usa en TODO punto donde se guarda una contraseña (clientes, cajeros,
    vendedores, superadmin)."""
    sal = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), sal, _PWD_ITERACIONES)
    return f"{_PWD_ALGO}${_PWD_ITERACIONES}${sal.hex()}${dk.hex()}"


def _es_hash_password(valor) -> bool:
    return isinstance(valor, str) and valor.startswith(f"{_PWD_ALGO}$")


def _verificar_password(password: str, guardado) -> bool:
    """True si `password` coincide con lo guardado. Cuentas creadas ANTES de esta
    migración tienen la contraseña en texto plano: si `guardado` no tiene formato
    de hash, compara directo (y el llamador debe re-guardar hasheada, ver
    _password_necesita_migrar)."""
    if guardado is None:
        return False
    if _es_hash_password(guardado):
        try:
            _algo, iteraciones, sal_hex, hash_hex = guardado.split("$", 3)
            dk = hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"),
                                      bytes.fromhex(sal_hex), int(iteraciones))
            return dk.hex() == hash_hex
        except Exception:
            return False
    return (password or "") == guardado   # cuenta vieja, sin migrar (texto plano)


def _password_necesita_migrar(guardado) -> bool:
    """True si la contraseña guardada sigue en texto plano y debería re-guardarse
    hasheada tras un login exitoso (migración perezosa, sin tocar cuentas que
    nunca inician sesión)."""
    return guardado is not None and not _es_hash_password(guardado)


def _set_superadmin_password(nueva: str):
    d = _leer_flags()
    d["password"] = _hash_password(nueva)
    _guardar_flags(d)


def _verificar_password_superadmin(password: str) -> bool:
    """True si `password` es la contraseña vigente del superadmin. Si nunca se
    cambió, usa la de fábrica (SUPER_ADMIN['password']); si ya se cambió, valida
    contra lo guardado (hash) y migra automáticamente una clave vieja sin hashear."""
    guardado = _leer_flags().get("password")
    if guardado is None:
        return password == SUPER_ADMIN["password"]
    if _verificar_password(password, guardado):
        if _password_necesita_migrar(guardado):
            _set_superadmin_password(password)
        return True
    return False


def _registrar_cierre(key, fuente, codigo, numero, hora_programada, ahora):
    """Registra el cierre de una carrera para diagnóstico del SUPERADMIN. NO escribe
    nada salvo que exista el flag oculto %APPDATA%\\StableTrackPro\\.superadmin_flags.json
    con debug_cierre_log=true. Solo guarda telemetría técnica (fuente, pista, retraso);
    NO toca datos de clientes ni apuestas, y NO se envía a ningún lado (archivo local).
    Los dueños/vendedores/cajeros no ven ni controlan esto."""
    try:
        if not os.path.isfile(_SUPERADMIN_FLAGS):
            return
        try:
            with open(_SUPERADMIN_FLAGS, encoding="utf-8") as f:
                flags = json.load(f)
        except Exception:
            return
        if flags.get("debug_cierre_log") is not True:
            return
        if key in _cierres_logueados:
            return
        _cierres_logueados.add(key)
        _ocultar_ruta(_APP_DATA)
        # Rotación a 5 MB.
        try:
            if os.path.getsize(_CIERRES_LOG) > 5 * 1024 * 1024:
                viejo = os.path.join(_APP_DATA, "cierres_old.log")
                if os.path.exists(viejo):
                    os.remove(viejo)
                os.replace(_CIERRES_LOG, viejo)
        except OSError:
            pass
        nuevo = not os.path.exists(_CIERRES_LOG)
        def _fmt(dt):
            return dt.strftime("%Y-%m-%d %H:%M:%S") if hasattr(dt, "strftime") else ""
        def _seg(a, b):
            try:
                return int((a - b).total_seconds())
            except Exception:
                return ""
        retraso = _seg(ahora, hora_programada) if hora_programada else ""
        # DESGLOSE (solo TwinSpires, que da la hora-fuente exacta del Off):
        #   retraso_fuente  = post → Off real de TwinSpires  (retraso de la FUENTE)
        #   retraso_programa= Off real → cuándo lo cerró la app (lo que agrega el PROGRAMA)
        r_fuente = r_programa = ""
        if fuente == "twinspires":
            try:
                src = _ts_off_desde(codigo, numero)
            except Exception:
                src = None
            if src:
                src_dt = datetime.fromtimestamp(src)
                if hora_programada:
                    r_fuente = _seg(src_dt, hora_programada)
                r_programa = _seg(ahora, src_dt)
        with open(_CIERRES_LOG, "a", encoding="utf-8") as f:
            if nuevo:
                f.write("timestamp,fuente,codigo,numero,hora_programada,retraso_seg,"
                        "retraso_fuente_seg,retraso_programa_seg\n")
            f.write(f"{_fmt(ahora)},{fuente},{codigo},{numero},{_fmt(hora_programada)},"
                    f"{retraso},{r_fuente},{r_programa}\n")
        _ocultar_ruta(_CIERRES_LOG)
    except Exception:
        pass


# ── Cola de sincronización con el servidor central ────────────────────────────
_ERROR_LOG = _ruta_datos("errores.log")


def _log_error(msg):
    try:
        with open(_ERROR_LOG, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
        _ocultar_ruta(_ERROR_LOG)
    except Exception:
        pass


def _enviar_ticket_central(ticket_id) -> bool:
    """Envía un ticket al servidor central de StableTrack Pro. STUB: todavía NO hay
    endpoint configurado, así que devuelve False y el ticket queda en cola para
    reintento. Cuando exista la URL/credenciales del servidor, implementar aquí el
    POST (con requests) y devolver True solo si el servidor confirma la recepción."""
    return False


def _init_cola_sync(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS cola_sincronizacion (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id      INTEGER,
        intentos       INTEGER DEFAULT 0,
        ultimo_intento TEXT,
        estado         TEXT DEFAULT 'pendiente'
    )""")


def _encolar_sincronizacion(ticket_id):
    """Tras guardar el ticket en 'tickets', intenta enviarlo al servidor central; si
    falla, lo deja 'pendiente' en la cola. Se llama en un HILO: la emisión nunca se
    bloquea por la red."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        _init_cola_sync(conn)
        enviado = False
        try:
            enviado = _enviar_ticket_central(ticket_id)
        except Exception:
            enviado = False
        if not enviado:
            conn.execute(
                "INSERT INTO cola_sincronizacion (ticket_id, intentos, ultimo_intento, estado) "
                "VALUES (?, 0, ?, 'pendiente')",
                (ticket_id, datetime.now().isoformat(timespec="seconds")))
        conn.commit(); conn.close()
    except Exception as e:
        _log_error(f"encolar_sincronizacion ticket {ticket_id}: {e}")


def _procesar_cola_sincronizacion():
    """Reintenta los tickets pendientes de sincronizar. 'enviado' si OK; si no,
    incrementa intentos; con >5 intentos → 'fallido' + log en errores.log. No bloquea
    (correr en un hilo)."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        _init_cola_sync(conn)
        conn.row_factory = sqlite3.Row
        filas = conn.execute(
            "SELECT * FROM cola_sincronizacion WHERE estado='pendiente' "
            "ORDER BY id LIMIT 50").fetchall()
        for r in filas:
            ok = False
            try:
                ok = _enviar_ticket_central(r["ticket_id"])
            except Exception:
                ok = False
            ahora_iso = datetime.now().isoformat(timespec="seconds")
            if ok:
                conn.execute("UPDATE cola_sincronizacion SET estado='enviado', "
                             "ultimo_intento=? WHERE id=?", (ahora_iso, r["id"]))
            else:
                intentos = (r["intentos"] or 0) + 1
                if intentos > 5:
                    conn.execute("UPDATE cola_sincronizacion SET estado='fallido', "
                                 "intentos=?, ultimo_intento=? WHERE id=?",
                                 (intentos, ahora_iso, r["id"]))
                    _log_error(f"Ticket {r['ticket_id']} FALLIDO al sincronizar "
                               f"tras {intentos} intentos.")
                else:
                    conn.execute("UPDATE cola_sincronizacion SET intentos=?, "
                                 "ultimo_intento=? WHERE id=?",
                                 (intentos, ahora_iso, r["id"]))
        conn.commit(); conn.close()
    except Exception as e:
        _log_error(f"procesar_cola_sincronizacion: {e}")

# ── Base de datos SQLite ──────────────────────────────────────────────────────
DB_PATH = os.path.join(_DIR, "stabletrack.db")


def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    # Modo WAL: varias INSTANCIAS del programa pueden leer/escribir a la vez sin
    # bloquearse (lecturas concurrentes + una escritura). Es persistente en el
    # archivo. Con esto abrir varias instancias ya NO se pone lento ni depende del
    # orden en que se cierran. busy_timeout evita "database is locked".
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        # Recupera/limpia el WAL al arrancar (por si un cierre abrupto/crash dejó
        # el WAL huérfano) → evita bloqueos residuales.
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        pass
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tickets (
            id              INTEGER PRIMARY KEY,
            codigo          TEXT UNIQUE,
            pin             TEXT,
            fecha           TEXT,
            hipodromo       TEXT,
            carrera_id      INTEGER,
            carrera_nombre  TEXT,
            tipo            TEXT,
            caballos        TEXT,
            monto           INTEGER,
            premio          INTEGER,
            anulado         BOOLEAN DEFAULT 0,
            cobrado         BOOLEAN DEFAULT 0,
            caja_id         TEXT    DEFAULT '',
            cajero_nombre   TEXT    DEFAULT '',
            num_caja        INTEGER DEFAULT 0
        )
    """)
    # Migración: agregar columnas si la tabla ya existía sin ellas
    cols = {row[1] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()}
    for col, defn in [("caja_id",       "TEXT    DEFAULT ''"),
                      ("cajero_nombre",  "TEXT    DEFAULT ''"),
                      ("num_caja",       "INTEGER DEFAULT 0"),
                      ("resultado",      "TEXT    DEFAULT 'pendiente'"),
                      # Estructura de combinaciones y stake total: necesarias para
                      # calcular el monto EXACTO de reembolso por retiro (scratch),
                      # incluso tras reiniciar la app.
                      ("caballos_por_puesto", "TEXT    DEFAULT '{}'"),
                      ("total_apuesta",       "INTEGER DEFAULT 0"),
                      ("reembolso_monto",     "INTEGER DEFAULT 0"),
                      # id REAL de la carrera en la DB → enlaza el ticket con el
                      # dividendo oficial (pagos_carrera.id_carrera) para el cobro.
                      ("db_carrera_id",       "INTEGER"),
                      # MULTI-CLIENTE: a qué cliente (dueño) pertenece el ticket.
                      ("cliente_id",          "INTEGER DEFAULT 1"),
                      # Número identificador ALEATORIO de la caja (va antes del PIN).
                      ("caja_num",            "INTEGER DEFAULT 0")]:
        if col not in cols:
            conn.execute(f"ALTER TABLE tickets ADD COLUMN {col} {defn}")

    # ── MULTI-CLIENTE (SaaS) ────────────────────────────────────────────────────
    # Cada 'cliente' es un dueño de local con sus propios cajeros y tickets,
    # aislado del resto por cliente_id. El super-admin (dueño del sistema) los
    # monitorea a todos y cobra un % por ticket, y puede deshabilitar a quien no paga.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS clientes (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario        TEXT UNIQUE NOT NULL,
            password       TEXT NOT NULL,
            nombre_negocio TEXT DEFAULT '',
            porcentaje     REAL DEFAULT 5.0,
            habilitado     INTEGER DEFAULT 1,
            fecha_registro TEXT DEFAULT ''
        )
    """)
    # Datos completos del cliente (ficha comercial). Migración aditiva.
    _cli_cols = {row[1] for row in conn.execute("PRAGMA table_info(clientes)").fetchall()}
    for col, defn in [("nombre",      "TEXT DEFAULT ''"),
                      ("apellido",    "TEXT DEFAULT ''"),
                      ("pais",        "TEXT DEFAULT ''"),
                      ("num_locales", "INTEGER DEFAULT 1"),
                      ("num_cajas",   "INTEGER DEFAULT 1"),
                      ("contacto",    "TEXT DEFAULT ''"),
                      ("referido_por","TEXT DEFAULT ''"),   # quién lo recomendó
                      ("referido_pct","REAL DEFAULT 0")]:   # comisión del que recomendó
        if col not in _cli_cols:
            conn.execute(f"ALTER TABLE clientes ADD COLUMN {col} {defn}")

    # Cajeros por cliente (antes vivían en config.json = un solo dueño). PK
    # compuesta: distintos clientes pueden reusar el mismo login de caja.
    # 'caja_num' = número identificador de la caja que va ANTES del PIN, para que
    # el número de cobro (caja_num + PIN) sea siempre distinto entre cajas.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cajeros (
            cliente_id INTEGER NOT NULL,
            login      TEXT NOT NULL,
            nombre     TEXT DEFAULT '',
            password   TEXT DEFAULT '1234',
            activo     INTEGER DEFAULT 1,
            caja_num   INTEGER DEFAULT 0,
            usuario_login TEXT,
            PRIMARY KEY (cliente_id, login)
        )
    """)
    _caj_cols = {row[1] for row in conn.execute("PRAGMA table_info(cajeros)").fetchall()}
    if "caja_num" not in _caj_cols:
        conn.execute("ALTER TABLE cajeros ADD COLUMN caja_num INTEGER DEFAULT 0")
    # `login` (CAJ001, CAJ002…) es el nombre de la CAJA: va en los tickets y PUEDE repetirse
    # entre locales/clientes. `usuario_login` es el USUARIO DE ACCESO: es ÚNICO GLOBAL, solo
    # sirve para iniciar sesión (nunca toca los tickets) y garantiza que el login identifique
    # sin ambigüedad a qué cliente pertenece cada cajero (clave para el servidor central).
    if "usuario_login" not in _caj_cols:
        conn.execute("ALTER TABLE cajeros ADD COLUMN usuario_login TEXT")
    # Migrar/rellenar: cada cajero sin usuario_login recibe uno ÚNICO (el login CAJ00x si está
    # libre globalmente; si ya está tomado por otro cliente, se le añade el cliente_id).
    _tomados = {r[0] for r in conn.execute(
        "SELECT usuario_login FROM cajeros WHERE usuario_login IS NOT NULL AND usuario_login<>''")}
    for _cid, _log in conn.execute(
            "SELECT cliente_id, login FROM cajeros "
            "WHERE usuario_login IS NULL OR usuario_login=''").fetchall():
        _cand = _log
        if _cand in _tomados:
            _cand = f"{_log}-{_cid}"
        while _cand in _tomados:
            _cand = f"{_log}-{_cid}-{random.randint(10, 99)}"
        _tomados.add(_cand)
        conn.execute("UPDATE cajeros SET usuario_login=? WHERE cliente_id=? AND login=?",
                     (_cand, _cid, _log))
    # Índice UNIQUE real (antes solo se validaba en la app con un check-then-insert,
    # que tiene una ventana de carrera entre dos altas simultáneas). La migración de
    # arriba garantiza que ya no hay duplicados antes de crear el índice.
    try:
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_cajeros_usuario_login "
            "ON cajeros(usuario_login) WHERE usuario_login IS NOT NULL AND usuario_login<>''")
    except Exception:
        pass

    # Configuración del negocio por cliente (clave/valor JSON): comisión de cajeros,
    # límites de apuesta, topes de pool por hipódromo, etc. Aislado por cliente_id,
    # vive en la DB (fuente compartida) para que el cajero también respete los límites.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS negocio_config (
            cliente_id INTEGER NOT NULL,
            clave      TEXT NOT NULL,
            valor      TEXT DEFAULT '',
            PRIMARY KEY (cliente_id, clave)
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            nombre TEXT NOT NULL,
            apellido TEXT DEFAULT '',
            email TEXT DEFAULT '',
            telefono TEXT DEFAULT '',
            rol TEXT NOT NULL CHECK(rol IN ('superadmin', 'vendedor')),
            habilitado INTEGER DEFAULT 1,
            fecha_registro TEXT DEFAULT '',
            ultimo_acceso TEXT DEFAULT ''
        )
    """)

    # Asignar caja_num ALEATORIO único a las cajas que aún no lo tienen (0/NULL).
    _sin_num = [(r[0], r[1]) for r in conn.execute(
        "SELECT cliente_id, login FROM cajeros WHERE caja_num IS NULL OR caja_num=0")]
    if _sin_num:
        _usados = {r[0] for r in conn.execute("SELECT caja_num FROM cajeros WHERE caja_num>0")}
        for cid_, login_ in _sin_num:
            cn = _caja_num_aleatorio(excluir=_usados)
            _usados.add(cn)
            conn.execute("UPDATE cajeros SET caja_num=? WHERE cliente_id=? AND login=?",
                         (cn, cid_, login_))
    # Semilla: solo se crea el cliente #1 si YA HAY datos que migrar (tickets o
    # cajeros en config) — así no se rompe la instalación actual. En una INSTALACIÓN
    # NUEVA (fresca, sin datos) NO se crea nada → el primer usuario se registra con
    # su info completa ("Crear cuenta") y esa ficha llega al super-admin.
    hay = conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
    try:
        _hay_tickets = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] > 0
    except Exception:
        _hay_tickets = False
    _hay_cfg_cajeros = False
    try:
        _hay_cfg_cajeros = bool((_cargar_config().get("cajeros") or {}))
    except Exception:
        pass
    if hay == 0 and (_hay_tickets or _hay_cfg_cajeros):
        conn.execute(
            "INSERT INTO clientes (id, usuario, password, nombre_negocio, porcentaje, habilitado, fecha_registro) "
            "VALUES (1, ?, ?, ?, 5.0, 1, ?)",
            ("DUEÑO", _hash_password(USUARIO_DUEÑO["password"]), "Local Principal",
             datetime.now().strftime("%Y-%m-%d")))
        try:
            _cfg = _cargar_config()
            for login, dato in (_cfg.get("cajeros") or {}).items():
                if isinstance(dato, dict):
                    conn.execute(
                        "INSERT OR IGNORE INTO cajeros (cliente_id, login, nombre, password, activo) "
                        "VALUES (1, ?, ?, ?, ?)",
                        (login, dato.get("nombre", login), _hash_password(dato.get("password", "1234")),
                         1 if dato.get("activo", True) else 0))
        except Exception:
            pass

    # ═══ CAPA MULTI-NIVEL: LOCALES · VENDEDORES · COMISIONES/PAGOS (aditivo) ═══
    # Columnas nuevas en clientes (revendedor, límites, contacto). No rompe datos.
    _cli_cols2 = {row[1] for row in conn.execute("PRAGMA table_info(clientes)").fetchall()}
    for col, defn in [("vendedor_id",              "INTEGER"),
                      ("limite_locales",           "INTEGER DEFAULT 1"),
                      ("limite_cajeros_por_local", "INTEGER DEFAULT 3"),
                      ("telefono",                 "TEXT DEFAULT ''"),
                      ("email",                    "TEXT DEFAULT ''")]:
        if col not in _cli_cols2:
            conn.execute(f"ALTER TABLE clientes ADD COLUMN {col} {defn}")

    # LOCALES: sede física de un cliente (entre cliente y cajero).
    conn.execute("""
        CREATE TABLE IF NOT EXISTS locales (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id     INTEGER NOT NULL,
            nombre         TEXT DEFAULT '',
            direccion      TEXT DEFAULT '',
            ciudad         TEXT DEFAULT '',
            pais           TEXT DEFAULT '',
            telefono       TEXT DEFAULT '',
            limite_cajeros INTEGER DEFAULT 3,
            activo         INTEGER DEFAULT 1,
            fecha_creacion TEXT DEFAULT ''
        )
    """)
    # Cajero → local (aditivo; la PK sigue (cliente_id, login) por compatibilidad).
    if "local_id" not in _caj_cols:
        conn.execute("ALTER TABLE cajeros ADD COLUMN local_id INTEGER")
    # Migración de columnas faltantes en locales (DBs de versiones previas).
    _loc_cols = {row[1] for row in conn.execute("PRAGMA table_info(locales)").fetchall()}
    if "limite_cajeros" not in _loc_cols:
        conn.execute("ALTER TABLE locales ADD COLUMN limite_cajeros INTEGER DEFAULT 3")
    # DBs viejas pueden no tener estas columnas (el CREATE solo corre si la tabla no existe).
    for _lc, _ldef in (("direccion", "TEXT DEFAULT ''"), ("ciudad", "TEXT DEFAULT ''"),
                       ("pais", "TEXT DEFAULT ''"), ("telefono", "TEXT DEFAULT ''"),
                       ("encargado", "TEXT DEFAULT ''"), ("email", "TEXT DEFAULT ''"),
                       ("fecha_creacion", "TEXT DEFAULT ''"),
                       ("dia_cobro", "INTEGER DEFAULT -1")):
        if _lc not in _loc_cols:
            conn.execute(f"ALTER TABLE locales ADD COLUMN {_lc} {_ldef}")
    # Tickets → local_id / cajero_id (para reportes por local y por caja).
    _tk_cols2 = {row[1] for row in conn.execute("PRAGMA table_info(tickets)").fetchall()}
    for col in ("local_id", "cajero_id"):
        if col not in _tk_cols2:
            conn.execute(f"ALTER TABLE tickets ADD COLUMN {col} INTEGER")

    # Migración: `codigo` deja de ser UNIQUE GLOBAL y pasa a único POR CLIENTE
    # (cliente_id, codigo). Antes, dos negocios sin ninguna relación no podían
    # tener cada uno un ticket "CAJ001-0004" aunque nunca se comparan entre sí
    # en ninguna pantalla (todo ya filtra por cliente_id) — forzaba a compartir
    # innecesariamente el correlativo de numeración con negocios ajenos. SQLite
    # no permite quitar un UNIQUE de una columna existente sin recrear la tabla,
    # así que se hace UNA sola vez: se detecta si ya se migró por la presencia
    # del índice compuesto nuevo, y si no, se reconstruye la tabla preservando
    # EXACTAMENTE su estructura real (columnas, tipos, defaults) leída con
    # PRAGMA — no se re-declara a mano para no arrastrar un desface si la
    # tabla real ya difiere de lo que crea este archivo en una instalación nueva.
    _idx_tickets = {r[1] for r in conn.execute("PRAGMA index_list(tickets)").fetchall()}
    if "idx_tickets_codigo_cliente" not in _idx_tickets:
        _ti = conn.execute("PRAGMA table_info(tickets)").fetchall()
        def _coldef(row):
            _cid, name, ctype, notnull, dflt, pk = row
            parts = [name, ctype or "TEXT"]
            if pk:
                parts.append("PRIMARY KEY")
            if notnull:
                parts.append("NOT NULL")
            if dflt is not None:
                parts.append(f"DEFAULT {dflt}")
            return " ".join(parts)
        _colnames = ", ".join(r[1] for r in _ti)
        _coldefs = ", ".join(_coldef(r) for r in _ti)
        conn.execute("ALTER TABLE tickets RENAME TO tickets_migracion_codigo_tmp")
        conn.execute(f"CREATE TABLE tickets ({_coldefs})")
        conn.execute(f"INSERT INTO tickets ({_colnames}) SELECT {_colnames} FROM tickets_migracion_codigo_tmp")
        conn.execute("DROP TABLE tickets_migracion_codigo_tmp")
        conn.commit()
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_tickets_codigo_cliente ON tickets(cliente_id, codigo)")

    # PAGOS: comisiones cobradas a cada cliente (el % que tú/el vendedor cobra).
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pagos (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id     INTEGER NOT NULL,
            periodo        TEXT DEFAULT '',
            monto          REAL DEFAULT 0,
            fecha_pago     TEXT DEFAULT '',
            registrado_por INTEGER,
            nota           TEXT DEFAULT ''
        )
    """)
    # PAGOS A VENDEDORES/BEACONS: dirección opuesta a `pagos` — lo que NOSOTROS le
    # pagamos a un referido por su comisión, no lo que un cliente nos paga a nosotros.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS pagos_vendedor (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            vendedor_id    INTEGER NOT NULL,
            periodo        TEXT DEFAULT '',
            monto          REAL DEFAULT 0,
            fecha_pago     TEXT DEFAULT '',
            registrado_por TEXT DEFAULT '',
            nota           TEXT DEFAULT ''
        )
    """)
    # Migración: "medio de pago" (efectivo, transferencia, etc.) en ambas tablas de pagos.
    _pag_cols = {row[1] for row in conn.execute("PRAGMA table_info(pagos)").fetchall()}
    if "medio_pago" not in _pag_cols:
        conn.execute("ALTER TABLE pagos ADD COLUMN medio_pago TEXT DEFAULT ''")
    _pagv_cols = {row[1] for row in conn.execute("PRAGMA table_info(pagos_vendedor)").fetchall()}
    if "medio_pago" not in _pagv_cols:
        conn.execute("ALTER TABLE pagos_vendedor ADD COLUMN medio_pago TEXT DEFAULT ''")
    # Migración: cada cliente sin local → "Local Principal" + asignar sus cajeros
    # y tickets a ese local (rellena local_id sin romper nada).
    for (cid,) in conn.execute("SELECT id FROM clientes").fetchall():
        _row = conn.execute("SELECT id FROM locales WHERE cliente_id=? ORDER BY id LIMIT 1", (cid,)).fetchone()
        if _row:
            lid = _row[0]
        else:
            lid = conn.execute(
                "INSERT INTO locales (cliente_id, nombre, limite_cajeros, activo, fecha_creacion) "
                "VALUES (?, 'Local Principal', 3, 1, ?)",
                (cid, datetime.now().strftime("%Y-%m-%d"))).lastrowid
        conn.execute("UPDATE cajeros SET local_id=? WHERE cliente_id=? AND (local_id IS NULL OR local_id=0)", (lid, cid))
        conn.execute("UPDATE tickets SET local_id=? WHERE cliente_id=? AND (local_id IS NULL OR local_id=0)", (lid, cid))

    # ── VENDEDORES (perfil nuevo, creado por el superadmin) ────────────────────
    conn.execute("""
        CREATE TABLE IF NOT EXISTS vendedores (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario        TEXT UNIQUE NOT NULL,
            password       TEXT NOT NULL,
            nombre         TEXT DEFAULT '',
            apellido       TEXT DEFAULT '',
            email          TEXT DEFAULT '',
            telefono       TEXT DEFAULT '',
            pais           TEXT DEFAULT '',
            habilitado     INTEGER DEFAULT 1,
            num_clientes   INTEGER DEFAULT 0,
            fecha_registro TEXT DEFAULT ''
        )
    """)
    # 'tipo': 'beacon' (referido externo puro, SIN acceso al sistema — lo que este
    # perfil fue siempre en la práctica) o 'vendedor' (persona de la empresa, CON
    # login y clave real). Comparten la misma tabla y toda la lógica de comisión
    # por cliente referido (clientes.vendedor_id) — la única diferencia real es si
    # tienen credenciales de acceso o no. Por defecto 'beacon': los registros que
    # ya existían nunca tuvieron clave real, así que son beacons por definición.
    _vend_cols = {row[1] for row in conn.execute("PRAGMA table_info(vendedores)").fetchall()}
    if "tipo" not in _vend_cols:
        conn.execute("ALTER TABLE vendedores ADD COLUMN tipo TEXT DEFAULT 'beacon'")
    # De qué Admin cuelga cada vendedor (NULL = cuelga del superadmin, como antes).
    if "admin_id" not in _vend_cols:
        conn.execute("ALTER TABLE vendedores ADD COLUMN admin_id INTEGER")
    # Los ADMIN viven en esta misma tabla con tipo='admin': tienen usuario y clave
    # igual que un vendedor, y así se reusa todo el login y la gestión que ya existe
    # en vez de crear una tabla y un flujo paralelos.
    # Códigos de activación que el vendedor genera y envía al cliente (dueño).
    conn.execute("""
        CREATE TABLE IF NOT EXISTS codigos_activacion (
            codigo         TEXT PRIMARY KEY,
            vendedor_id    INTEGER NOT NULL,
            porcentaje     REAL DEFAULT 5.0,
            num_locales    INTEGER DEFAULT 1,
            num_cajeros    INTEGER DEFAULT 3,
            usado          INTEGER DEFAULT 0,
            fecha_creacion TEXT DEFAULT '',
            cliente_id     INTEGER
        )
    """)
    # Columnas para el flujo de negocio del dueño.
    _cli_cols3 = {row[1] for row in conn.execute("PRAGMA table_info(clientes)").fetchall()}
    for col, defn in [("deuda",                "REAL DEFAULT 0"),
                      ("bloqueado",            "INTEGER DEFAULT 0"),
                      ("limite_locales",       "INTEGER DEFAULT 1"),
                      ("limite_cajeros_local", "INTEGER DEFAULT 3"),
                      ("vendedor_id",          "INTEGER"),
                      ("telefono",             "TEXT DEFAULT ''"),
                      ("email",                "TEXT DEFAULT ''"),
                      ("medios_pago",          "TEXT DEFAULT ''"),
                      # Día de la semana en que se le cobra a este cliente (0=lunes
                      # … 6=domingo, -1 = sin día fijo). Se avisa por Telegram el
                      # día ANTERIOR, a quien corresponda: su vendedor si lo tiene,
                      # o el superadmin si es cliente directo.
                      ("dia_cobro",            "INTEGER DEFAULT -1"),
                      # Jerarquía: de qué Admin cuelga el cliente (NULL = directo del
                      # superadmin, como era todo antes de que existieran los admins).
                      # `orden_admin` es su número DENTRO de ese admin: define si paga
                      # el reparto de arranque o el de excedente. Se guarda y no se
                      # deduce de la fecha, porque al transferir un cliente hay que
                      # renumerar sin tocar el histórico.
                      ("admin_id",             "INTEGER"),
                      ("orden_admin",          "INTEGER DEFAULT 0"),
                      ("notas",                "TEXT DEFAULT ''")]:
        if col not in _cli_cols3:
            conn.execute(f"ALTER TABLE clientes ADD COLUMN {col} {defn}")
    # Asegurar que todo dueño tenga al menos un local (para el flujo de activación).
    for (cid,) in conn.execute("SELECT id FROM clientes").fetchall():
        _ex = conn.execute("SELECT COUNT(*) FROM locales WHERE cliente_id=?",
                           (cid,)).fetchone()[0]
        if _ex == 0:
            conn.execute(
                "INSERT INTO locales (cliente_id, nombre, limite_cajeros, activo, fecha_creacion) "
                "VALUES (?, 'Local Principal', 3, 1, ?)",
                (cid, datetime.now().strftime("%Y-%m-%d")))

    # (La antigua "bolsa de PINs" global quedó obsoleta: ahora el PIN se genera
    #  ÚNICO POR CAJA y por día en _generar_pin_caja — sin límite global de 9999.)
    conn.commit()
    conn.close()


# ── Clientes (multi-tenant) y cajeros por cliente ─────────────────────────────
def contar_clientes() -> int:
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        n = conn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
        conn.close()
        return n
    except Exception:
        return 0


def crear_cliente(usuario, password, nombre_negocio="", porcentaje=PCT_STABLETRACK_DEFAULT, **extra):
    """Crea un cliente nuevo. Acepta datos comerciales opcionales en **extra:
    nombre, apellido, pais, num_locales, num_cajas, contacto, referido_por,
    referido_pct. Devuelve su id, o None si el usuario ya existe."""
    usuario = (usuario or "").strip()
    if not usuario or not password:
        return None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        cur = conn.execute(
            # medios_pago, notas y dia_cobro se guardaban solo al EDITAR: al crear el
            # cliente se perdían, aunque el formulario los pidiera.
            "INSERT INTO clientes (usuario, password, nombre_negocio, porcentaje, habilitado, "
            "fecha_registro, nombre, apellido, pais, num_locales, num_cajas, contacto, "
            "referido_por, referido_pct, vendedor_id, telefono, email, "
            "medios_pago, notas, dia_cobro) "
            "VALUES (?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (usuario, _hash_password(password), nombre_negocio or usuario, float(porcentaje),
             datetime.now().strftime("%Y-%m-%d"),
             extra.get("nombre", ""), extra.get("apellido", ""), extra.get("pais", ""),
             int(extra.get("num_locales", 1) or 1), int(extra.get("num_cajas", 1) or 1),
             extra.get("contacto", ""), extra.get("referido_por", ""),
             float(extra.get("referido_pct", 0) or 0),
             extra.get("vendedor_id"), extra.get("telefono", ""),
             extra.get("email", ""), extra.get("medios_pago", ""),
             extra.get("notas", ""), int(extra.get("dia_cobro", -1) or -1)))
        conn.commit()
        cid = cur.lastrowid
        conn.close()
        return cid
    except sqlite3.IntegrityError:
        return None      # usuario duplicado
    except Exception:
        return None


def _caja_num_aleatorio(excluir=None, conn=None) -> int:
    """Número identificador de caja ALEATORIO y ÚNICO en TODO el sistema (4 díg).
    Aleatorio (no 1,2,3) para que no se pueda adivinar el ID de otra caja/tienda y
    forjar un ticket cobrable ahí. Único global → dos cajas nunca comparten ID, así
    el número de cobro (caja_num + PIN) es distinto entre cajas para la misma carrera.

    `excluir`: números ya reservados en la MISMA operación (aún sin escribir en la
    DB) para no repetir dentro de un mismo guardado.
    `conn`: conexión existente a reutilizar (evita abrir otra dentro de una
    transacción en curso, que causaría bloqueo)."""
    usados = set(int(x) for x in (excluir or ()))
    _propia = conn is None
    try:
        c = conn or sqlite3.connect(DB_PATH, timeout=15)
        usados |= {r[0] for r in c.execute("SELECT caja_num FROM cajeros")}
        if _propia:
            c.close()
    except Exception:
        pass
    for _ in range(2000):
        n = random.randint(1000, 9999)
        if n not in usados:
            return n
    return random.randint(1000, 9999)   # extremo: >9000 cajas en el sistema


def _generar_pin_caja(caja_id, cliente_id=None) -> str:
    """PIN de 4 dígitos único entre los tickets COBRABLES de ESTA caja (no cobrados,
    no anulados, no perdedores, no vencidos). Así, aunque alguien cobre días después,
    su PIN nunca coincide con otro ticket que aún se pueda cobrar → sin confusión.
    Cada caja tiene sus propios 9.999 números (sin bolsa global que se agote). Al
    cobrarse/perder/vencerse un ticket, su PIN queda libre para reusarse.

    `cliente_id` acota la búsqueda al negocio dueño de la caja: el login de caja
    (CAJ001, CAJ002…) NO es único entre negocios distintos (cada cliente numera
    sus propias cajas desde CAJ001), así que sin este filtro dos negocios con una
    caja "CAJ001" compartirían sin necesidad la misma bolsa de PINs."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        if cliente_id is not None:
            usados = {r[0] for r in conn.execute(
                "SELECT pin FROM tickets WHERE caja_id=? AND cliente_id=? AND cobrado=0 AND anulado=0 "
                "AND (resultado IS NULL OR resultado NOT IN ('perdedor', 'vencido'))", (caja_id, cliente_id))}
        else:
            usados = {r[0] for r in conn.execute(
                "SELECT pin FROM tickets WHERE caja_id=? AND cobrado=0 AND anulado=0 "
                "AND (resultado IS NULL OR resultado NOT IN ('perdedor', 'vencido'))", (caja_id,))}
        conn.close()
    except Exception:
        usados = set()
    if len(usados) >= 9999:
        return f"{random.randint(1, 9999):04d}"   # caso extremo (9999 cobrables a la vez)
    while True:
        p = f"{random.randint(1, 9999):04d}"
        if p not in usados:
            return p


def autenticar_cliente(usuario, password):
    """Devuelve dict del cliente (dueño) si usuario+password son válidos y está
    HABILITADO. Si está deshabilitado devuelve {'_deshabilitado': True}."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM clientes WHERE usuario=?", (usuario,)).fetchone()
        conn.close()
    except Exception:
        return None
    if not r or not _verificar_password(password, r["password"]):
        return None
    if _password_necesita_migrar(r["password"]):
        actualizar_cliente(r["id"], password=password)
    if not r["habilitado"]:
        return {"_deshabilitado": True}
    return {"id": r["id"], "usuario": r["usuario"], "nombre_negocio": r["nombre_negocio"],
            "porcentaje": r["porcentaje"], "rol": "dueño", "login": r["usuario"],
            "nombre": r["nombre_negocio"] or "Propietario", "cliente_id": r["id"]}


def usuario_dueno_por_id(cliente_id):
    """Construye el dict de sesión del dueño por su id, SIN pedir contraseña (se usa
    tras validar el CÓDIGO de activación, que es la autorización). None si no existe o
    está deshabilitado."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM clientes WHERE id=?", (cliente_id,)).fetchone()
        conn.close()
    except Exception:
        return None
    if not r:
        return None
    if not r["habilitado"]:
        return {"_deshabilitado": True}
    return {"id": r["id"], "usuario": r["usuario"], "nombre_negocio": r["nombre_negocio"],
            "porcentaje": r["porcentaje"], "rol": "dueño", "login": r["usuario"],
            "nombre": r["nombre_negocio"] or "Propietario", "cliente_id": r["id"]}


def autenticar_cajero_db(login, password):
    """Autentica al cajero por su USUARIO DE ACCESO (usuario_login), que es ÚNICO GLOBAL:
    así el login identifica sin ambigüedad a qué cliente pertenece (no hay colisión aunque
    dos clientes tengan la misma CAJA CAJ001). Como red de seguridad, si no hay coincidencia
    por usuario_login, cae al `login` antiguo (para cajeros aún no migrados)."""
    entrada = (login or "").strip()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM cajeros WHERE usuario_login=?", (entrada,)).fetchall()
        if not rows:   # respaldo: cajeros sin usuario_login migrado
            rows = conn.execute("SELECT * FROM cajeros WHERE login=?", (entrada,)).fetchall()
        clientes = {c["id"]: c for c in conn.execute("SELECT * FROM clientes").fetchall()}
        conn.close()
    except Exception:
        return None
    for r in rows:
        if not _verificar_password(password, r["password"]):
            continue
        if _password_necesita_migrar(r["password"]):
            editar_cajero(r["cliente_id"], r["login"], password=password)
        if not r["activo"]:
            return {"_desactivado": True}
        cli = clientes.get(r["cliente_id"])
        if not cli or not cli["habilitado"]:
            return {"_deshabilitado": True}
        ok_dev, motivo_dev = verificar_dispositivo(r["cliente_id"], r["login"])
        if not ok_dev:
            return {"_limite_dispositivos": True, "motivo": motivo_dev}
        # OJO: `login` que se devuelve es el de la CAJA (r["login"] = CAJ001, va en tickets),
        # NO el usuario de acceso tecleado. Así los tickets siguen usando el nombre de caja.
        return {"login": r["login"], "rol": "cajero", "nombre": r["nombre"] or r["login"],
                "cliente_id": r["cliente_id"],
                "caja_num": (r["caja_num"] if "caja_num" in r.keys() else 0)}
    return None


def listar_clientes():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM clientes ORDER BY id")]
        conn.close()
        return rows
    except Exception:
        return []


def actualizar_cliente(cliente_id, **campos):
    """Edita datos de un cliente desde el super-admin (incluye usuario y password).
    Devuelve (True, '') si OK, o (False, motivo) — p.ej. usuario duplicado."""
    permitidos = {"usuario", "password", "nombre_negocio", "porcentaje", "nombre",
                  "apellido", "pais", "num_locales", "num_cajas", "contacto",
                  "referido_por", "referido_pct", "telefono", "email",
                  "medios_pago", "notas", "dia_cobro"}
    sets = {k: v for k, v in campos.items() if k in permitidos and v is not None}
    if not sets:
        return True, ""
    if "password" in sets:
        sets["password"] = _hash_password(sets["password"])
    cols = ", ".join(f"{k}=?" for k in sets)
    vals = list(sets.values()) + [cliente_id]
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(f"UPDATE clientes SET {cols} WHERE id=?", vals)
        conn.commit(); conn.close()
        return True, ""
    except sqlite3.IntegrityError:
        return False, "Ese usuario ya existe"
    except Exception as e:
        return False, str(e)


def set_cliente_porcentaje(cliente_id, pct):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE clientes SET porcentaje=? WHERE id=?", (float(pct), cliente_id))
        conn.commit(); conn.close()
    except Exception:
        pass


def set_cliente_habilitado(cliente_id, habilitado: bool):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE clientes SET habilitado=? WHERE id=?",
                     (1 if habilitado else 0, cliente_id))
        conn.commit(); conn.close()
    except Exception:
        pass
    notificar_evento_async("cliente_estado",
                           "✅ Cliente habilitado" if habilitado else "🚫 Cliente inhabilitado",
                           cliente_id)


def listar_cajeros(cliente_id):
    """dict {login: {nombre, password, activo, caja_num, local_id}} de un cliente."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM cajeros WHERE cliente_id=?", (cliente_id,)).fetchall()
        conn.close()
        return {r["login"]: {"nombre": r["nombre"], "password": r["password"],
                             "activo": bool(r["activo"]),
                             "caja_num": (r["caja_num"] if "caja_num" in r.keys() else 0),
                             "local_id": (r["local_id"] if "local_id" in r.keys() else None),
                             "usuario_login": ((r["usuario_login"] if "usuario_login" in r.keys()
                                                else None) or r["login"])}
                for r in rows}
    except Exception:
        return {}


def guardar_cajeros(cliente_id, cajeros: dict):
    """Reemplaza los cajeros de un cliente. Conserva el caja_num existente por login
    (el ID es FIJO, nunca cambia) y asigna uno ALEATORIO único al inscribir uno nuevo
    (vía _caja_num_aleatorio, con exclusión para no repetir en el mismo guardado)."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        prev = {r["login"]: (r["caja_num"] if "caja_num" in r.keys() else 0)
                for r in conn.execute("SELECT * FROM cajeros WHERE cliente_id=?", (cliente_id,))}
        # Reservados en esta operación (evita colisión entre varios cajeros nuevos).
        reservados = {r[0] for r in conn.execute("SELECT caja_num FROM cajeros WHERE caja_num>0")}
        conn.execute("DELETE FROM cajeros WHERE cliente_id=?", (cliente_id,))
        for login, d in (cajeros or {}).items():
            cn = prev.get(login) or d.get("caja_num") or 0
            if not cn:
                cn = _caja_num_aleatorio(excluir=reservados)
                reservados.add(cn)
            conn.execute(
                "INSERT INTO cajeros (cliente_id, login, nombre, password, activo, caja_num) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cliente_id, login, d.get("nombre", login), _hash_password(d.get("password", "1234")),
                 1 if d.get("activo", True) else 0, cn))
        conn.commit(); conn.close()
    except Exception:
        pass


# ── Configuración del negocio (comisiones, límites, pools) ───────────────────
def neg_get(cliente_id, clave, default=None):
    """Lee un valor JSON de negocio_config para un cliente. `default` si falta."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        row = conn.execute("SELECT valor FROM negocio_config WHERE cliente_id=? AND clave=?",
                            (cliente_id, clave)).fetchone()
        conn.close()
        if row and row[0]:
            return json.loads(row[0])
    except Exception:
        pass
    return default


def neg_set(cliente_id, clave, valor):
    """Guarda un valor (serializado a JSON) en negocio_config para un cliente."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "INSERT OR REPLACE INTO negocio_config (cliente_id, clave, valor) VALUES (?,?,?)",
            (cliente_id, clave, json.dumps(valor, ensure_ascii=False)))
        conn.commit(); conn.close()
        return True
    except Exception:
        return False


def comision_default(cliente_id):
    """Comisión por defecto del negocio: {'tipo': 'pct'|'mil', 'valor': float}."""
    d = neg_get(cliente_id, "comision_default", {}) or {}
    return {"tipo": d.get("tipo", "pct"), "valor": float(d.get("valor", 0) or 0)}


def comision_de_cajero(cliente_id, login):
    """(tipo, valor) resueltos: usa el ajuste del cajero si existe, si no el default."""
    porcaj = neg_get(cliente_id, "comision_cajeros", {}) or {}
    o = porcaj.get(login)
    if isinstance(o, dict) and o.get("tipo"):
        return o.get("tipo", "pct"), float(o.get("valor", 0) or 0)
    d = comision_default(cliente_id)
    return d["tipo"], d["valor"]


def comision_monto(cliente_id, login, apostado):
    """Comisión en dinero de un cajero dado su total apostado.
    tipo 'pct' = porcentaje del apostado; 'mil' = 'valor' por cada 1000 apostado."""
    tipo, valor = comision_de_cajero(cliente_id, login)
    try:
        apostado = float(apostado or 0)
    except Exception:
        return 0.0
    if tipo == "mil":
        return apostado / 1000.0 * valor
    return apostado * valor / 100.0


def limite_apuesta(cliente_id, hip=None):
    """Monto máximo de un solo ticket: override por hipódromo (nombre) o el general.
    Devuelve 0 si no hay límite."""
    d = neg_get(cliente_id, "limite_apuesta", {}) or {}
    if hip:
        h = (d.get("hip") or {}).get(hip)
        if h:
            return float(h or 0)
    return float(d.get("default", 0) or 0)


def limite_apuesta_min(cliente_id):
    """Monto mínimo general de un solo ticket. 0 = sin mínimo."""
    d = neg_get(cliente_id, "limite_apuesta", {}) or {}
    return float(d.get("min", 0) or 0)


_PAIS_INTERNAC = {"AR", "AU", "CL", "DK", "FR", "GB", "IE", "JP", "NO", "NZ", "NZH",
                  "SE", "ZA", "KR", "KOR", "HK", "AE", "PE", "UY", "BR", "DE", "IT", "ES", "IN"}
_CANADA_TRACKS = {
    "century downs", "century mile", "grand river", "hippodrome 3r", "woodbine mohawk park",
    "woodbine", "fort erie", "assiniboia downs", "hastings", "northlands", "marquis downs",
    "ajax downs", "flamboro downs", "georgian downs", "western fair", "rideau carleton",
    "fraser downs", "century casino", "grande prairie", "millarville",
}


def _pais_hipodromo(nombre, pais_db=None):
    """Devuelve el país agrupado: 'Estados Unidos', 'Canadá' o 'Resto del mundo'.
    Los que no son de EE.UU./Canadá (prefijo internacional en el nombre, p. ej.
    'GB - Newmarket', 'AU - Doomben') van a 'Resto del mundo', como en Stake."""
    n = (nombre or "").strip()
    mtch = re.match(r"^([A-Z]{2,4})\d*\s*-\s", n)
    if (mtch and mtch.group(1) in _PAIS_INTERNAC) or n.lower().startswith("korea"):
        return "Resto del mundo"
    nl = n.lower()
    if pais_db == "CA" or any(k in nl for k in _CANADA_TRACKS):
        return "Canadá"
    return "Estados Unidos"


# ── Límite de dispositivos por cajero ────────────────────────────────────────
def _device_id():
    """ID estable de esta máquina (UUID guardado una sola vez en disco)."""
    import uuid
    p = os.path.join(_DIR, "device_id.txt")
    try:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                v = f.read().strip()
                if v:
                    return v
        v = uuid.uuid4().hex
        with open(p, "w", encoding="utf-8") as f:
            f.write(v)
        return v
    except Exception:
        return uuid.uuid4().hex  # respaldo (no persiste, pero no rompe el login)


def limite_dispositivos(cliente_id, login):
    """Máximo de dispositivos donde puede estar ABIERTO UN cajero (una sola caja/login)
    al mismo tiempo: override por cajero, o el default del negocio. Por defecto 1 —
    un cajero no debería poder abrirse en dos dispositivos a la vez sin que el
    dueño lo autorice explícitamente (antes el default era 0 = sin límite, lo
    que en la práctica dejaba compartir una misma clave de cajero sin aviso).
    0 = sin límite (hay que ponerlo a propósito)."""
    d = neg_get(cliente_id, "limite_dispositivos", {}) or {}
    o = (d.get("cajero") or {}).get(login)
    if o is not None:
        return int(o or 0)
    return int(d.get("default", 1) or 0)


def dispositivos_cajero(cliente_id, login):
    """dict {device_id: {primero, ultimo, nombre}} de los dispositivos de un cajero."""
    d = neg_get(cliente_id, "dispositivos", {}) or {}
    return d.get(login, {}) or {}


def registrar_dispositivo(cliente_id, login, dev, nombre=""):
    d = neg_get(cliente_id, "dispositivos", {}) or {}
    caj = d.setdefault(login, {})
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
    if dev in caj:
        caj[dev]["ultimo"] = ahora
    else:
        caj[dev] = {"primero": ahora, "ultimo": ahora, "nombre": nombre}
    neg_set(cliente_id, "dispositivos", d)


def resetear_dispositivos(cliente_id, login):
    d = neg_get(cliente_id, "dispositivos", {}) or {}
    d.pop(login, None)
    neg_set(cliente_id, "dispositivos", d)


def marcar_desalojo(cliente_id, login, dev, motivo):
    """Deja una marca para que el dispositivo desalojado sepa POR QUÉ se le cerró
    la sesión la próxima vez que revise (en vez de cerrarse sin explicación)."""
    d = neg_get(cliente_id, "desalojos", {}) or {}
    d[f"{login}|{dev}"] = {"motivo": motivo,
                           "fecha": datetime.now().strftime("%Y-%m-%d %H:%M")}
    neg_set(cliente_id, "desalojos", d)


def consultar_desalojo(cliente_id, login, dev=None):
    """Motivo si a ESTE dispositivo lo desalojaron (y limpia la marca), o None."""
    dev = dev or _device_id()
    d = neg_get(cliente_id, "desalojos", {}) or {}
    info = d.pop(f"{login}|{dev}", None)
    if info:
        neg_set(cliente_id, "desalojos", d)
        return (info or {}).get("motivo") or "Tu sesión se cerró."
    return None


def verificar_dispositivo(cliente_id, login):
    """(True, '') si este dispositivo puede usar el cajero.

    Cuando se llega al límite NO se rechaza al equipo nuevo: se DESALOJA al más
    viejo y entra el nuevo. Es lo que pasa de verdad en el negocio — si cambian de
    computadora tienen que poder entrar con lo mismo, sin llamar a nadie. El equipo
    desalojado se entera en su próximo chequeo y se cierra explicando por qué.
    """
    lim = limite_dispositivos(cliente_id, login)
    dev = _device_id()
    import socket
    try:
        nombre = socket.gethostname()
    except Exception:
        nombre = ""
    if lim <= 0:
        registrar_dispositivo(cliente_id, login, dev, nombre)
        return True, ""   # sin límite
    actuales = dispositivos_cajero(cliente_id, login)
    if dev in actuales:
        registrar_dispositivo(cliente_id, login, dev)
        return True, ""
    # Hay que hacer sitio: se van los que llevan más tiempo sin usarse.
    if len(actuales) >= lim:
        sobran = sorted(actuales.items(),
                        key=lambda kv: (kv[1] or {}).get("ultimo", ""))[:len(actuales) - lim + 1]
        d = neg_get(cliente_id, "dispositivos", {}) or {}
        caj = d.get(login, {}) or {}
        for viejo, _info in sobran:
            caj.pop(viejo, None)
            marcar_desalojo(cliente_id, login, viejo,
                            f"Tu caja «{login}» se abrió en otro dispositivo"
                            + (f" ({nombre})" if nombre else "")
                            + f" el {datetime.now():%d/%m a las %H:%M}.\n\n"
                            "Cada caja solo puede estar abierta en un equipo a la vez. "
                            "Si no fuiste vos, avisale al dueño.")
        d[login] = caj
        neg_set(cliente_id, "dispositivos", d)
    registrar_dispositivo(cliente_id, login, dev, nombre)
    return True, ""


# Equipos (máquinas) activados con el CÓDIGO del cliente. El límite lo trae el código
# (num_cajeros). Se registran bajo un login especial "__equipo__" en la misma bodega.
_LOGIN_EQUIPO = "__equipo__"


def _activar_equipo_codigo(cliente_id, limite):
    """Registra ESTE equipo bajo el cliente respetando el límite del código.

    El código NO vence y NO se gasta: si el cliente cambia de computadora tiene que
    poder entrar con el mismo, sin llamar a nadie. Lo único que manda es CUÁNTOS
    equipos puede tener a la vez: al llegar al tope entra el nuevo y se desaloja el
    más viejo, que se entera con un mensaje. Antes se rechazaba al equipo nuevo, así
    que un cambio de PC dejaba al cliente afuera hasta que alguien liberara el cupo.
    """
    dev = _device_id()
    if not limite or limite <= 0:
        # Sin límite definido: registrar igual (para poder liberarlos luego) y dejar pasar.
        try:
            registrar_dispositivo(cliente_id, _LOGIN_EQUIPO, dev, _nombre_equipo())
        except Exception:
            pass
        return True, ""
    actuales = dispositivos_cajero(cliente_id, _LOGIN_EQUIPO)
    if dev in actuales:
        registrar_dispositivo(cliente_id, _LOGIN_EQUIPO, dev)
        return True, ""
    if len(actuales) >= limite:
        sobran = sorted(actuales.items(),
                        key=lambda kv: (kv[1] or {}).get("ultimo", ""))[:len(actuales) - limite + 1]
        d = neg_get(cliente_id, "dispositivos", {}) or {}
        eq = d.get(_LOGIN_EQUIPO, {}) or {}
        for viejo, _info in sobran:
            eq.pop(viejo, None)
            marcar_desalojo(cliente_id, _LOGIN_EQUIPO, viejo,
                            f"Tu cuenta se activó en otro equipo ({_nombre_equipo()}) "
                            f"el {datetime.now():%d/%m a las %H:%M}.\n\n"
                            f"Tu código permite {limite} equipo(s) a la vez. Si no fuiste vos, "
                            "cambia tu contraseña y avisa a soporte.")
        d[_LOGIN_EQUIPO] = eq
        neg_set(cliente_id, "dispositivos", d)
    registrar_dispositivo(cliente_id, _LOGIN_EQUIPO, dev, _nombre_equipo())
    return True, ""


def _nombre_equipo():
    import socket
    try:
        return socket.gethostname()
    except Exception:
        return ""


def equipos_activados(cliente_id):
    """dict {device_id: {...}} de los EQUIPOS (máquinas) activados con el código."""
    return dispositivos_cajero(cliente_id, _LOGIN_EQUIPO)


def liberar_equipos(cliente_id):
    """Borra los equipos activados con el código (para reactivar en otra máquina)."""
    resetear_dispositivos(cliente_id, _LOGIN_EQUIPO)


def _liberar_pin_pool(pin: str):
    """NO libera el PIN el mismo día: para garantizar que un PIN no se repita en
    la misma jornada, los PINs se liberan únicamente en el reinicio diario del
    pool (ver init_db). Se deja como no-op intencional."""
    return


def _proximo_num_caja(caja_id: str, cliente_id) -> int:
    """Devuelve el siguiente num_caja (correlativo por caja) partiendo de 1,
    aislado POR NEGOCIO: dos clientes sin ninguna relación pueden tener cada
    uno una caja "CAJ001" y cada una numera sus propios tickets desde 1, sin
    depender de lo que haya hecho el otro negocio. Esto es seguro porque
    `tickets.codigo` es único por (cliente_id, codigo) — no globalmente — desde
    la migración de init_db (ver `idx_tickets_codigo_cliente`)."""
    conn = sqlite3.connect(DB_PATH, timeout=15)
    row = conn.execute(
        "SELECT MAX(num_caja) FROM tickets WHERE caja_id=? AND cliente_id=?",
        (caja_id, cliente_id)).fetchone()
    conn.close()
    return (row[0] or 0) + 1


def save_ticket(ticket):
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("""
        INSERT INTO tickets
            (id, codigo, pin, fecha, hipodromo, carrera_id, carrera_nombre,
             tipo, caballos, monto, premio, anulado, cobrado,
             caja_id, cajero_nombre, num_caja, resultado,
             caballos_por_puesto, total_apuesta, reembolso_monto, db_carrera_id, cliente_id, caja_num)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        ticket["id"],
        ticket["codigo"],
        ticket["pin"],
        ticket["fecha"],
        ticket["hipodromo"],
        ticket["carrera_id"],
        ticket["carrera_nombre"],
        ticket["tipo"],
        json.dumps(ticket["caballos"], ensure_ascii=False),
        ticket["monto"],
        ticket["premio"],
        1 if ticket.get("anulado") else 0,
        1 if ticket.get("cobrado") else 0,
        ticket.get("caja_id",       ""),
        ticket.get("cajero_nombre", ""),
        ticket.get("num_caja",      0),
        ticket.get("resultado",     "pendiente"),
        json.dumps(ticket.get("caballos_por_puesto", {}), ensure_ascii=False),
        ticket.get("total_apuesta", ticket.get("monto", 0)),
        ticket.get("reembolso_monto", 0),
        ticket.get("db_carrera_id"),
        ticket.get("cliente_id", 1),
        ticket.get("caja_num", 0),
    ))
    conn.commit()
    conn.close()


def _max_ticket_id() -> int:
    """MAX(id) de TODA la tabla tickets, sin importar el cliente. Los ids de
    tickets son un contador global compartido (save_ticket inserta el id a
    mano, no usa AUTOINCREMENT), así que el próximo id SIEMPRE debe salir del
    máximo global — nunca del máximo de un solo cliente, o dos clientes
    podrían generar el mismo id. Consulta liviana (sin traer/parsear filas)."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        row = conn.execute("SELECT MAX(id) FROM tickets").fetchone()
        conn.close()
        return row[0] or 0
    except Exception:
        return 0


def load_tickets(cliente_id=None):
    """Todos los tickets, o solo los de `cliente_id` si se pasa (filtra en el
    propio SQL: en una DB compartida entre varios clientes, cargar y parsear
    los tickets de TODOS solo para descartar la mayoría en Python es lento e
    innecesario — se nota más cuanto más crece la tabla)."""
    init_db()
    conn = sqlite3.connect(DB_PATH, timeout=15)
    # Leer resultado de DB; columna puede no existir en DBs antiguas (por eso la migración en init_db)
    # Tras init_db() todas las columnas existen. Usamos row_factory para leer por
    # nombre y ser inmunes al orden/ausencia de columnas.
    conn.row_factory = sqlite3.Row
    if cliente_id is not None:
        rows = conn.execute("SELECT * FROM tickets WHERE cliente_id=? ORDER BY id",
                            (cliente_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM tickets ORDER BY id").fetchall()
    conn.close()
    tickets = []
    for r in rows:
        try:
            caballos = json.loads(r["caballos"])
        except (json.JSONDecodeError, TypeError):
            caballos = []
        try:
            cpp = json.loads(r["caballos_por_puesto"] or "{}")
        except (json.JSONDecodeError, TypeError):
            cpp = {}
        monto = r["monto"]
        tickets.append({
            "id":               r["id"],
            "codigo":           r["codigo"],
            "pin":              r["pin"],
            "fecha":            r["fecha"],
            "hipodromo":        r["hipodromo"],
            "carrera_id":       r["carrera_id"],
            "carrera_nombre":   r["carrera_nombre"],
            "carrera":          f"{r['hipodromo']} · {r['carrera_nombre']}",
            "tipo":             r["tipo"],
            "caballos":         caballos,
            "monto":            monto,
            "jugadas":          1,
            "apuesta_unitaria": monto,
            "total_apuesta":    (r["total_apuesta"] or monto),
            "caballos_por_puesto": cpp,
            "premio":           r["premio"],
            "anulado":          bool(r["anulado"]),
            "cobrado":          bool(r["cobrado"]),
            "resultado":        (r["resultado"] or "pendiente"),
            "reembolso_monto":  (r["reembolso_monto"] or 0),
            "db_carrera_id":    r["db_carrera_id"],
            "cliente_id":       (r["cliente_id"] if "cliente_id" in r.keys() else 1),
            "caja_num":         (r["caja_num"] if "caja_num" in r.keys() else 0),
            "caja_id":          (r["caja_id"] or ""),
            "cajero_nombre":    (r["cajero_nombre"] or ""),
            "num_caja":         (r["num_caja"] or 0),
        })
    return tickets


def update_ticket_resultado(ticket_id, resultado: str):
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("UPDATE tickets SET resultado = ? WHERE id = ?", (resultado, ticket_id))
    conn.commit()
    # Liberar PIN si el ticket ya terminó (perdedor o ganador cobrado no aplica aún,
    # pero perdedor sí queda inactivo para siempre)
    if resultado == "perdedor":
        row = conn.execute("SELECT pin FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        conn.close()
        if row:
            _liberar_pin_pool(row[0])
    else:
        conn.close()


def update_ticket_premio(ticket_id, premio: int):
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("UPDATE tickets SET premio = ? WHERE id = ?", (premio, ticket_id))
    conn.commit()
    conn.close()


def update_ticket_reembolso(ticket_id, monto: int):
    """Persiste el monto de reembolso parcial por retiro (scratch)."""
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("UPDATE tickets SET reembolso_monto = ? WHERE id = ?", (monto, ticket_id))
    conn.commit()
    conn.close()


def _leer_premio_real(ticket: dict) -> int | None:
    """
    Lee el premio real desde pagos_carrera en la DB para el tipo de apuesta del ticket.
    Devuelve el monto en COP o None si no hay datos.
    """
    # ENLACE CORRECTO: pagos_carrera.id_carrera = id REAL de la DB (carreras.id),
    # no el id en memoria (90xxx). Usamos db_carrera_id del ticket; si falta, lo
    # buscamos en la carrera viva (el orquestador lo enlaza en segundo plano).
    id_carrera = ticket.get("db_carrera_id")
    if not id_carrera:
        try:
            car = buscar_carrera(ticket.get("carrera_id"))
            if car:
                id_carrera = car.get("db_carrera_id")
        except Exception:
            id_carrera = None
    if not id_carrera:
        return None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        row = conn.execute(
            """SELECT pago_win, pago_place, pago_show,
                      pago_exacta, exacta_nums,
                      pago_trifecta, trifecta_nums,
                      pago_superfecta, superfecta_nums,
                      ganador_num, segundo_num, tercero_num
                 FROM pagos_carrera WHERE id_carrera = ?""",
            (id_carrera,),
        ).fetchone()
        conn.close()
    except Exception:
        return None
    if not row:
        return None

    (pago_win, pago_place, pago_show,
     pago_ex, ex_nums, pago_tri, tri_nums,
     pago_sup, sup_nums,
     gan_num, seg_num, ter_num) = row

    monto = ticket.get("monto", 0)
    tipo  = (ticket.get("tipo") or "").upper()
    nums  = [str(c.get("num","")) for c in ticket.get("caballos", [])]

    if tipo in ("WIN", "GANADOR", "WIN/PLACE/SHOW"):
        if gan_num and gan_num in nums:
            return int(monto * (pago_win or 0))
        if tipo == "WIN/PLACE/SHOW":
            if seg_num and seg_num in nums:
                return int(monto * (pago_place or 0))
            if ter_num and ter_num in nums:
                return int(monto * (pago_show or 0))
    elif tipo == "PLACE":
        if gan_num in nums or (seg_num and seg_num in nums):
            return int(monto * (pago_place or 0))
    elif tipo == "SHOW":
        if any(n in nums for n in [gan_num, seg_num, ter_num] if n):
            return int(monto * (pago_show or 0))
    elif tipo == "EXACTA":
        if ex_nums and _gana_exotica(ticket, ex_nums.split("-"), 2):
            return int(monto * (pago_ex or 0))
    elif tipo == "TRIFECTA":
        if tri_nums and _gana_exotica(ticket, tri_nums.split("-"), 3):
            return int(monto * (pago_tri or 0))
    elif tipo == "SUPERFECTA":
        if sup_nums and _gana_exotica(ticket, sup_nums.split("-"), 4):
            return int(monto * (pago_sup or 0))
    return None


def _gana_exotica(ticket, orden_ganador, req):
    """True si el ticket (exacta/trifecta/superfecta) cubre el orden de llegada
    ganador. Usa caballos_por_puesto: 'box' = subconjunto; posiciones fijas =
    cada puesto debe tener el caballo correcto. Cae al listado plano si no hay
    estructura de puestos guardada."""
    orden = [str(x) for x in orden_ganador[:req]]
    if len(orden) < req:
        return False
    cpp = ticket.get("caballos_por_puesto") or {}
    box = [str(x) for x in (cpp.get("box") or [])]
    if box:
        # Box: los caballos que llegaron en los primeros 'req' puestos deben estar
        # todos dentro del box (cualquier orden entre ellos).
        return set(orden).issubset(set(box))
    tiene_puestos = any(cpp.get(str(i)) for i in range(1, req + 1))
    if tiene_puestos:
        for i in range(req):
            lst = [str(x) for x in (cpp.get(str(i + 1)) or [])]
            if not lst or orden[i] not in lst:
                return False
        return True
    # Respaldo (sin estructura): straight por orden del listado plano.
    nums = [str(c.get("num", "")) for c in ticket.get("caballos", [])]
    return nums[:req] == orden


def _completar_resultado_desde_pagos(carrera) -> bool:
    """Rellena carrera['_resultado']/['_posiciones'] desde pagos_carrera (fuente
    OFICIAL que llena el daemon de resultados: TVG O Equibase, proceso aparte) cuando
    el sondeo TVG de la app AÚN no trajo el resultado (p.ej. si el WAF lo bloqueó).
    Así la PANTALLA muestra el orden de llegada apenas CUALQUIER fuente oficial lo
    tiene, sin esperar a que TVG se recupere. NO toca los nombres/números (salen de la
    tarjeta como siempre) ni toma dividendos de Stake (aquí solo hay oficiales).
    Devuelve True si rellenó algo. TVG sigue siendo autoritativo: si luego llega por el
    sondeo, _aplicar_resultados_tvg sobreescribe esto."""
    if not carrera or carrera.get("_resultado"):
        return False
    dbid = carrera.get("db_carrera_id")
    if not dbid:
        return False
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        row = conn.execute(
            """SELECT ganador_num, segundo_num, tercero_num,
                      pago_win, pago_place, pago_show
                 FROM pagos_carrera WHERE id_carrera = ?""", (dbid,)).fetchone()
        conn.close()
    except Exception:
        return False
    if not row or not row[0]:
        return False
    gan, seg, ter, pw, pp, ps = row
    # Nombre desde los caballos YA cargados (no cambiamos la fuente de nombres/números).
    nombre_por_num = {str(c.get("num", "")): (c.get("nombre") or c.get("caballo") or "")
                      for c in carrera.get("caballos", [])}
    # Dividendos de pagos_carrera son por $1; _resultado los guarda por $2 (los
    # consumidores dividen /2), así que multiplicamos por 2 para que el cobro por
    # esta vía dé EXACTAMENTE lo mismo que _leer_premio_real.
    detalle, pos = [], {}
    def _agregar(num, p, win, place, show):
        if not num:
            return
        num = str(num)
        pos[num] = f"{p}°"
        detalle.append({"pos": p, "num": num,
                        "nombre": nombre_por_num.get(num, f"#{num}"),
                        "win": float(win or 0) * 2, "place": float(place or 0) * 2,
                        "show": float(show or 0) * 2})
    _agregar(gan, 1, pw, pp, ps)
    _agregar(seg, 2, 0, pp, ps)
    _agregar(ter, 3, 0, 0, ps)
    if not detalle:
        return False
    carrera["_posiciones"] = pos
    carrera["_resultado"] = detalle
    return True


def _hay_resultado_oficial(db_carrera_id) -> bool:
    """True si la carrera ya tiene resultado OFICIAL en pagos_carrera (ganador
    definido). Se usa para resolver tickets a ganador/perdedor con certeza."""
    if not db_carrera_id:
        return False
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        row = conn.execute(
            "SELECT ganador_num FROM pagos_carrera WHERE id_carrera = ?",
            (db_carrera_id,)).fetchone()
        conn.close()
        return bool(row and row[0])
    except Exception:
        return False


def _premio_wps_poll(ticket, carrera):
    """Para Ganador/Place/Show: (premio_oficial, hay_resultado) usando el resultado
    EN VIVO de TVG (carrera['_resultado']), SIN depender del daemon. Los dividendos
    de TVG son por $2 → se dividen entre 2 para el premio por $1 apostado."""
    res = carrera.get("_resultado") if carrera else None
    if not res:
        return None, False
    tipo  = (ticket.get("tipo") or "").upper()
    monto = ticket.get("monto", 0)
    nums  = {str(c.get("num", "")) for c in ticket.get("caballos", [])}
    by_num = {d["num"]: d for d in res}
    if tipo in ("GANADOR", "WIN"):
        for n in nums:
            d = by_num.get(n)
            if d and d["pos"] == 1:
                return int(monto * (d["win"] / 2.0)), True
        return 0, True
    if tipo == "PLACE":
        for n in nums:
            d = by_num.get(n)
            if d and d["pos"] in (1, 2):
                return int(monto * (d["place"] / 2.0)), True
        return 0, True
    if tipo == "SHOW":
        for n in nums:
            d = by_num.get(n)
            if d and d["pos"] in (1, 2, 3):
                return int(monto * (d["show"] / 2.0)), True
        return 0, True
    return None, False


def _carrera_viva(ticket):
    """Devuelve el objeto carrera VIVO (con _resultado del poll) del ticket. Empareja
    por db_carrera_id (id ESTABLE de la DB) — NO por carrera_id en memoria, que es
    volátil y cambia en cada recarga de la tarjeta. Cae a carrera_id si hace falta."""
    dbid = ticket.get("db_carrera_id")
    if dbid:
        for h in HIPODROMOS:
            for c in h.get("carreras", []):
                if c.get("db_carrera_id") == dbid:
                    return c
    return buscar_carrera(ticket.get("carrera_id"))


def _caballo_del_ticket_retirado(ticket) -> bool:
    """True si algún caballo del ticket está RETIRADO (scratch) en la carrera
    CORRECTA, emparejada por db_carrera_id vía _carrera_viva. Nivel de módulo para
    que _resolver_tickets pueda distinguir un reembolso legítimo (caballo sí
    retirado) de uno falso (el caballo en realidad corrió)."""
    car = _carrera_viva(ticket)
    if not car:
        return False
    nums = {str(c.get("num", "")) for c in ticket.get("caballos", [])}
    return any(str(cab.get("num", "")) in nums and cab.get("retirado")
               for cab in car.get("caballos", []))


_PAYOFF_CODES = {
    "EXACTA":     ("EX", "EXA", "EXACTA"),
    "TRIFECTA":   ("TR", "TRI", "TRIFECTA"),
    "SUPERFECTA": ("SU", "SUP", "SUPER", "SF", "SUPERFECTA"),
}
_PICK_CODES = {
    "Daily Double": ("DB", "DD"), "Pick 3": ("P3", "PK3"), "Pick 4": ("P4", "PK4"),
    "Pick 5": ("P5", "PK5"), "Pick 6": ("P6", "PK6"),
}


def _resultado_pick(ticket):
    """Pick (Daily Double / Pick 3-6): GANA si el caballo elegido en CADA pata ganó
    su carrera. Usa el resultado EN VIVO de TVG por pata (id estable db_carrera_id).
    Solo declara resultado cuando TODAS las patas ya tienen resultado."""
    legs = ticket.get("pick_legs") or []
    if not legs:
        return None, False
    gano_todas = True
    for leg in legs:
        car = _carrera_viva({"db_carrera_id": leg.get("db_carrera_id"),
                             "carrera_id": leg.get("carrera_id")})
        res = car.get("_resultado") if car else None
        if not res:
            return None, False   # falta una pata → aún pendiente
        ganador = next((d for d in res if d["pos"] == 1), None)
        if not ganador or str(leg.get("caballo_num")) != str(ganador["num"]):
            gano_todas = False
    if not gano_todas:
        return 0, True
    # Ganó todas: dividendo del pick desde los payoffs de la última pata (si vino).
    ult = legs[-1]
    car = _carrera_viva({"db_carrera_id": ult.get("db_carrera_id"),
                         "carrera_id": ult.get("carrera_id")})
    codes = _PICK_CODES.get(ticket.get("tipo", ""), ())
    if car and car.get("_payoffs"):
        entry = next((car["_payoffs"][c] for c in codes if c in car["_payoffs"]), None)
        if entry is not None:
            return int(ticket.get("monto", 0) * entry["div"]), True
    # El dividendo OFICIAL del pick aún no llegó → NO pagar con el estimado de antes
    # de la carrera. Esperar a que TVG lo publique (igual que W/P/S y exóticas): el
    # cajero reintenta en unos minutos. Nunca se paga un número no-final.
    return None, False


def _resultado_ticket(ticket):
    """(premio_oficial, hay_resultado) del ticket. TODO sale del feed EN VIVO de
    TVG (sin depender del daemon): W/P/S por runner, exóticas y picks por payoffs.
    Si TVG aún no publicó el payoff exótico, cae a pagos_carrera (daemon)."""
    tipo = (ticket.get("tipo") or "").upper()
    if tipo in ("GANADOR", "WIN", "PLACE", "SHOW"):
        premio, hay = _premio_wps_poll(ticket, _carrera_viva(ticket))
        if hay:
            return premio, hay
        # RESPALDO: si TVG no publicó el resultado (a veces falla/tarda), usa
        # pagos_carrera, que el daemon llena desde TVG O DESDE EQUIBASE.
        dbid = ticket.get("db_carrera_id")
        if not dbid:
            car = _carrera_viva(ticket)
            dbid = car.get("db_carrera_id") if car else None
        if dbid and _hay_resultado_oficial(dbid):
            return (_leer_premio_real(ticket) or 0), True
        return None, False
    if ticket.get("pick_legs") or ticket.get("tipo") in TIPOS_PICK:
        return _resultado_pick(ticket)
    # Exóticas: dividendo EN VIVO desde _payoffs; respaldo pagos_carrera (daemon).
    car = _carrera_viva(ticket)
    req = CABALLOS_REQUERIDOS.get(ticket.get("tipo", ""), 2)
    codes = _PAYOFF_CODES.get(tipo, ())
    if car and car.get("_payoffs"):
        entry = next((car["_payoffs"][c] for c in codes if c in car["_payoffs"]), None)
        if entry is not None and entry.get("sel"):
            if _gana_exotica(ticket, entry["sel"].split("-"), req):
                return int(ticket.get("monto", 0) * entry["div"]), True
            return 0, True
    dbid = ticket.get("db_carrera_id")
    if not dbid:
        dbid = car.get("db_carrera_id") if car else None
    if not dbid or not _hay_resultado_oficial(dbid):
        return None, False
    return (_leer_premio_real(ticket) or 0), True


def _resolver_tickets(tickets):
    """Resuelve tickets pendientes a GANADOR/PERDEDOR con el resultado OFICIAL de
    TVG (W/P/S del feed en vivo; exóticas de pagos_carrera). Escribe a la DB.
    Devuelve True si hubo cambios. COMPARTIDO por cajero y dueño para que ambos
    perfiles resuelvan igual, apenas TVG publica el resultado."""
    cambios = False
    _carreras_rellenadas = set()   # evita releer pagos_carrera por cada ticket
    for t in tickets:
        if t.get("anulado") or t.get("cobrado"):
            continue
        estado = (t.get("resultado") or "pendiente")
        if estado not in ("pendiente", "reembolso"):
            continue
        # PANTALLA ASAP: si el sondeo TVG aún no trajo el resultado (p.ej. WAF), lo
        # rellenamos desde pagos_carrera (daemon Equibase/TVG, proceso aparte) para que
        # el orden de llegada se vea de una, desde la fuente que llegue PRIMERO.
        _car = _carrera_viva(t)
        _dbid = _car.get("db_carrera_id") if _car else None
        if _car and _dbid and _dbid not in _carreras_rellenadas and not _car.get("_resultado"):
            _carreras_rellenadas.add(_dbid)
            if _completar_resultado_desde_pagos(_car):
                cambios = True
        # Err 15/16: un ticket marcado "reembolso" por un falso scratch (caballo que
        # en realidad corrió) queda atrapado y no se puede cobrar. Se RESCATA solo si
        # su caballo NO está retirado en la carrera correcta; si sí lo está, es un
        # reembolso legítimo y se respeta. Los picks se dejan a su propia lógica.
        if estado == "reembolso":
            if (t.get("tipo") or "") in TIPOS_PICK or t.get("pick_legs"):
                continue
            if _caballo_del_ticket_retirado(t):
                continue
        premio, hay = _resultado_ticket(t)
        if not hay:
            continue
        # Al rescatar un reembolso, limpiar el monto de reembolso para que el cobro
        # no lo trate como devolución.
        if estado == "reembolso":
            t["reembolso_monto"] = 0
            try: update_ticket_reembolso(t["id"], 0)
            except Exception: pass
        if premio and premio > 0:
            t["resultado"] = "ganador"
            t["premio"]    = premio
            try: update_ticket_resultado(t["id"], "ganador")
            except Exception: pass
            try: update_ticket_premio(t["id"], premio)
            except Exception: pass
        else:
            t["resultado"] = "perdedor"
            try: update_ticket_resultado(t["id"], "perdedor")
            except Exception: pass
        cambios = True
    return cambios


def update_ticket_status(ticket_id, *, anulado=None, cobrado=None):
    conn = sqlite3.connect(DB_PATH, timeout=15)
    if anulado is not None:
        conn.execute("UPDATE tickets SET anulado = ? WHERE id = ?",
                     (1 if anulado else 0, ticket_id))
    if cobrado is not None:
        conn.execute("UPDATE tickets SET cobrado = ? WHERE id = ?",
                     (1 if cobrado else 0, ticket_id))
    conn.commit()
    # Liberar PIN cuando el ticket queda inactivo (anulado o cobrado)
    if anulado or cobrado:
        row = conn.execute("SELECT pin FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        conn.close()
        if row:
            _liberar_pin_pool(row[0])
    else:
        conn.close()

# ═══════════════════════════════════════════════════════════════════════════════
# CAPA DE VENDEDORES · CÓDIGOS DE ACTIVACIÓN · LOCALES · PAGOS
# ═══════════════════════════════════════════════════════════════════════════════

# ── Vendedores ──────────────────────────────────────────────────────────────────
# Misma tabla y misma lógica de comisión por cliente referido (clientes.vendedor_id)
# para ambos: 'beacon' = referido externo, sin clave real, sin acceso al sistema.
# 'vendedor' = persona de la empresa, con clave real y login. Ver migración de
# `tipo` en init_db.
def crear_vendedor(usuario, password, nombre="", apellido="", email="",
                   telefono="", pais="", porcentaje=PCT_STABLETRACK_DEFAULT, tipo="vendedor"):
    usuario = (usuario or "").strip()
    if not usuario:
        return None
    if tipo == "vendedor" and not password:
        return None   # un vendedor con acceso SÍ necesita una clave real
    pw = password if tipo == "vendedor" else "-"   # beacon: placeholder, nunca se usa para entrar
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        cur = conn.execute(
            "INSERT INTO vendedores (usuario, password, nombre, apellido, email, "
            "telefono, pais, habilitado, num_clientes, fecha_registro, tipo) "
            "VALUES (?,?,?,?,?,?,?,1,0,?,?)",
            (usuario, _hash_password(pw), nombre, apellido, email, telefono, pais,
             datetime.now().strftime("%Y-%m-%d"), tipo))
        conn.commit()
        vid = cur.lastrowid
        conn.close()
        return vid
    except sqlite3.IntegrityError:
        return None
    except Exception:
        return None


def autenticar_vendedor(usuario, password):
    """Solo los de tipo 'vendedor' pueden entrar. Un 'beacon' nunca tiene clave
    real (queda un placeholder hasheado que jamás coincide con nada que alguien
    escriba), pero se valida el tipo explícitamente como resguardo adicional."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM vendedores WHERE usuario=?", (usuario,)).fetchone()
        conn.close()
    except Exception:
        return None
    if not r or (r["tipo"] if "tipo" in r.keys() else "beacon") != "vendedor":
        return None
    if not _verificar_password(password, r["password"]):
        return None
    if _password_necesita_migrar(r["password"]):
        actualizar_vendedor(r["id"], password=password)
    if not r["habilitado"]:
        return {"_deshabilitado": True}
    return {"id": r["id"], "usuario": r["usuario"], "nombre": r["nombre"] or r["usuario"],
            "apellido": r["apellido"], "email": r["email"], "telefono": r["telefono"],
            "pais": r["pais"], "rol": "vendedor", "login": r["usuario"],
            "vendedor_id": r["id"], "cliente_id": r["id"]}


def listar_vendedores():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM vendedores ORDER BY id")]
        conn.close()
        return rows
    except Exception:
        return []


def actualizar_vendedor(vid, **campos):
    permitidos = {"usuario", "password", "nombre", "apellido", "email",
                  "telefono", "pais"}
    sets = {k: v for k, v in campos.items() if k in permitidos and v is not None}
    if not sets:
        return True, ""
    if "password" in sets:
        sets["password"] = _hash_password(sets["password"])
    cols = ", ".join(f"{k}=?" for k in sets)
    vals = list(sets.values()) + [vid]
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(f"UPDATE vendedores SET {cols} WHERE id=?", vals)
        conn.commit(); conn.close()
        return True, ""
    except sqlite3.IntegrityError:
        return False, "Ese usuario ya existe"
    except Exception as e:
        return False, str(e)


def set_vendedor_habilitado(vid, habilitado: bool):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE vendedores SET habilitado=? WHERE id=?",
                     (1 if habilitado else 0, vid))
        conn.commit(); conn.close()
    except Exception:
        pass


def eliminar_vendedor(vid):
    """Elimina un vendedor. Sus clientes quedan SIN vendedor (vendedor_id=0), lo que
    significa que el 100% de su comisión pasa a ser de StableTrack (regla #13)."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE clientes SET vendedor_id=0 WHERE vendedor_id=?", (vid,))
        conn.execute("DELETE FROM vendedores WHERE id=?", (vid,))
        conn.commit(); conn.close()
        return True
    except Exception:
        return False


def clientes_de_vendedor(vendedor_id):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM clientes WHERE vendedor_id=? ORDER BY id", (vendedor_id,))]
        conn.close()
        return rows
    except Exception:
        return []


# ── Solicitudes al superadmin (bandeja) ──────────────────────────────────────
# Todo lo que el dueño/cajero pide y que aprueba el superadmin cae aquí, además del
# aviso por Telegram. Así el superadmin lo VE y lo resuelve dentro del programa.
# tipo: "eliminar_ticket" | "reset_clave".  estado: "pendiente" | "resuelta" | "rechazada".
def _init_solicitudes_tabla():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("""CREATE TABLE IF NOT EXISTS solicitudes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL,
            cliente_id INTEGER,
            referencia TEXT,
            detalle TEXT,
            estado TEXT DEFAULT 'pendiente',
            fecha TEXT,
            resuelto_fecha TEXT,
            leido INTEGER DEFAULT 0)""")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(solicitudes)").fetchall()}
        if "leido" not in cols:
            conn.execute("ALTER TABLE solicitudes ADD COLUMN leido INTEGER DEFAULT 0")
        conn.commit(); conn.close()
    except Exception:
        pass


def marcar_solicitudes_leidas():
    """Marca como LEÍDAS las solicitudes pendientes (el superadmin abrió la campana)."""
    _init_solicitudes_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE solicitudes SET leido=1 WHERE estado='pendiente'")
        conn.commit(); conn.close()
    except Exception:
        pass


def notificaciones_no_leidas():
    """Total sin leer para la campana: solicitudes pendientes no leídas + mensajes de
    soporte no leídos."""
    _init_solicitudes_tabla()
    n = 0
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        n = conn.execute("SELECT COUNT(*) FROM solicitudes WHERE estado='pendiente' AND leido=0").fetchone()[0]
        conn.close()
    except Exception:
        n = 0
    try:
        n += soporte_no_leidos()
    except Exception:
        pass
    return n


# ── Recuperación de contraseña del dueño (sin depender del superadmin) ────────
# El código de ACTIVACIÓN no sirve para esto: es de un solo uso y muere al crear
# la cuenta. Antes la única salida era que el superadmin la restableciera a mano,
# así que un dueño que olvidaba su clave quedaba afuera hasta que hubiera alguien
# disponible. Ahora se le manda un código de un solo uso a SU PROPIO Telegram: es
# un segundo factor real (tiene que controlar esa cuenta) y no depende de nadie.
_RESET_VIGENCIA_MIN = 15


def crear_codigo_reset(cliente_id):
    """Genera un código de 6 dígitos, lo guarda con vencimiento y lo manda al
    Telegram del dueño. Devuelve True si se pudo enviar."""
    chat = neg_get(cliente_id, "alertas_tg_chat_id", None)
    if not chat:
        return False   # sin Telegram conectado no hay autoservicio posible
    codigo = f"{secrets.randbelow(1000000):06d}"
    neg_set(cliente_id, "reset_codigo", {
        "hash": _hash_password(codigo),
        "vence": (datetime.now() + timedelta(minutes=_RESET_VIGENCIA_MIN)
                  ).strftime("%Y-%m-%d %H:%M:%S"),
    })
    return _tg_enviar(chat,
        f"🔑 Tu código para restablecer la contraseña de StableTrack es:\n\n{codigo}\n\n"
        f"Vence en {_RESET_VIGENCIA_MIN} minutos. Si no lo pediste vos, ignorá este mensaje "
        "y avisale a tu proveedor.")


def validar_codigo_reset(cliente_id, codigo):
    """True si el código es correcto y no venció. No lo consume."""
    d = neg_get(cliente_id, "reset_codigo", None) or {}
    if not isinstance(d, dict) or not d.get("hash"):
        return False
    try:
        if datetime.now() > datetime.strptime(d.get("vence", ""), "%Y-%m-%d %H:%M:%S"):
            return False
    except Exception:
        return False
    return _verificar_password((codigo or "").strip(), d["hash"])


def consumir_codigo_reset(cliente_id, codigo, password_nueva):
    """Valida el código y cambia la contraseña. El código queda quemado, sirvió o
    no: así un código filtrado no se puede reintentar. (ok, motivo)."""
    if not validar_codigo_reset(cliente_id, codigo):
        neg_set(cliente_id, "reset_codigo", {})
        return False, "El código no es correcto o ya venció. Pedí uno nuevo."
    neg_set(cliente_id, "reset_codigo", {})
    if len(password_nueva or "") < 4:
        return False, "La nueva contraseña debe tener al menos 4 caracteres."
    ok, motivo = actualizar_cliente(cliente_id, password=password_nueva)
    if not ok:
        return False, motivo or "No se pudo cambiar la contraseña."
    notificar_evento_async("accion_dueno", "🔑 Tu contraseña se cambió con un código de recuperación. "
                           "Si no fuiste vos, avisale a tu proveedor ya mismo.", cliente_id)
    return True, ""


def cliente_por_usuario(usuario):
    """Busca un cliente por su usuario de acceso (para la pantalla de recuperar)."""
    u = (usuario or "").strip().lower()
    if not u:
        return None
    return next((c for c in listar_clientes()
                 if (c.get("usuario") or "").strip().lower() == u), None)


def crear_solicitud(tipo, cliente_id, referencia, detalle):
    """Registra una solicitud para el superadmin. Devuelve el id o None."""
    _init_solicitudes_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        cur = conn.execute(
            "INSERT INTO solicitudes (tipo, cliente_id, referencia, detalle, estado, fecha) "
            "VALUES (?,?,?,?,'pendiente',?)",
            (tipo, cliente_id, referencia, detalle,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit(); sid = cur.lastrowid; conn.close()
        return sid
    except Exception:
        return None


def listar_solicitudes(estado="pendiente"):
    """Solicitudes (por estado, o todas si estado=None). Más nuevas primero."""
    _init_solicitudes_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        if estado:
            rows = conn.execute("SELECT * FROM solicitudes WHERE estado=? ORDER BY id DESC",
                                (estado,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM solicitudes ORDER BY id DESC").fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def resolver_solicitud(sid, estado="resuelta"):
    """Marca una solicitud como resuelta/rechazada."""
    _init_solicitudes_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE solicitudes SET estado=?, resuelto_fecha=? WHERE id=?",
                     (estado, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), sid))
        conn.commit(); conn.close()
        return True
    except Exception:
        return False


# ── Alertas programables del DUEÑO ───────────────────────────────────────────
# El dueño elige qué alertas quiere recibir (en Configuración). El motor las evalúa
# en el tick del DueñoApp y las guarda aquí + las empuja a su Telegram. Cada alerta
# tiene una 'referencia' para no repetir la misma el mismo día.
# Catálogo: (tipo, etiqueta, tiene_umbral, etiqueta_umbral, umbral_por_defecto)
ALERTAS_CATALOGO = [
    ("ticket_grande",      "🎫 Ticket muy grande",               True,
     "Avisar si un ticket supera", 500000),
    ("volumen_carrera",    "📈 Volumen inusual en una carrera",  True,
     "Avisar si una carrera junta más de", 1000000),
    ("deuda_alta",         "⚠ Deuda por cobrar alta",            True,
     "Avisar si tu deuda supera", 500000),
    ("cajero_anulaciones", "🚫 Cajero con muchas anulaciones",   True,
     "Avisar a partir de (anulaciones/día)", 10),
    # "fuentes_caidas" (caída de TVG/daemon) se quitó de aquí: el aviso de caída de
    # fuentes va SOLO al superadmin (ver _chequear_caidas_fuentes/_equipo_tg_push),
    # nunca a un cliente — mostrarlo como opción acá contradecía esa regla.
]


def alertas_config(cliente_id) -> dict:
    """{tipo: {'on': bool, 'umbral': float}} para este cliente (con defaults del catálogo)."""
    guardado = neg_get(cliente_id, "alertas_config", {}) or {}
    out = {}
    for tipo, _lbl, _tu, _ul, umbral_def in ALERTAS_CATALOGO:
        g = guardado.get(tipo, {}) if isinstance(guardado, dict) else {}
        out[tipo] = {"on": bool(g.get("on", False)),
                     "umbral": float(g.get("umbral", umbral_def) or umbral_def)}
    return out


def _init_alertas_tabla():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("""CREATE TABLE IF NOT EXISTS alertas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER,
            tipo TEXT,
            titulo TEXT,
            detalle TEXT,
            referencia TEXT,
            fecha TEXT,
            leido INTEGER DEFAULT 0)""")
        conn.commit(); conn.close()
    except Exception:
        pass


def crear_alerta(cliente_id, tipo, titulo, detalle, referencia=""):
    """Registra una alerta para el dueño. De-dup: no repite la misma (tipo+referencia)
    el mismo día. Devuelve el id si la creó, o None si ya existía / falló."""
    _init_alertas_tabla()
    hoy = datetime.now().strftime("%Y-%m-%d")
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        if referencia:
            ya = conn.execute(
                "SELECT 1 FROM alertas WHERE cliente_id=? AND tipo=? AND referencia=? "
                "AND substr(fecha,1,10)=? LIMIT 1",
                (cliente_id, tipo, referencia, hoy)).fetchone()
            if ya:
                conn.close(); return None
        cur = conn.execute(
            "INSERT INTO alertas (cliente_id, tipo, titulo, detalle, referencia, fecha, leido) "
            "VALUES (?,?,?,?,?,?,0)",
            (cliente_id, tipo, titulo, detalle, referencia,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        conn.commit(); aid = cur.lastrowid; conn.close()
        return aid
    except Exception:
        return None


def listar_alertas(cliente_id, limite=60):
    _init_alertas_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM alertas WHERE cliente_id=? ORDER BY id DESC LIMIT ?",
                            (cliente_id, limite)).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def alertas_no_leidas_dueno(cliente_id) -> int:
    _init_alertas_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        n = conn.execute("SELECT COUNT(*) FROM alertas WHERE cliente_id=? AND leido=0",
                        (cliente_id,)).fetchone()[0]
        conn.close(); return n
    except Exception:
        return 0


def marcar_alertas_leidas(cliente_id):
    _init_alertas_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE alertas SET leido=1 WHERE cliente_id=?", (cliente_id,))
        conn.commit(); conn.close()
    except Exception:
        pass


def eliminar_ticket_db(codigo, cliente_id=None):
    """Elimina DEFINITIVAMENTE un ticket por su código. Acción EXCLUSIVA del superadmin
    (el dueño solo puede SOLICITARLO). Devuelve True si borró algo.

    `cliente_id`: desde que `codigo` es único POR NEGOCIO y no globalmente,
    dos clientes distintos podrían compartir el mismo código de ticket — hay
    que acotar SIEMPRE por cliente_id cuando se conoce (viene de la solicitud
    de eliminación) para no borrar por error el ticket de otro negocio."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        if cliente_id is not None:
            cur = conn.execute("DELETE FROM tickets WHERE codigo=? AND cliente_id=?",
                                (str(codigo), cliente_id))
        else:
            cur = conn.execute("DELETE FROM tickets WHERE codigo=?", (str(codigo),))
        conn.commit(); n = cur.rowcount; conn.close()
        return n > 0
    except Exception:
        return False


# ── Mensajes de soporte (chat dueño ↔ superadmin, respaldado en DB) ───────────
# El dueño escribe desde su chat de Soporte; el superadmin los ve y responde EN LA
# APP (sin depender de Telegram). Misma DB = mismo hilo de conversación. Telegram
# sigue como aviso extra. de = 'dueno' | 'soporte'.
def _init_mensajes_soporte():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("""CREATE TABLE IF NOT EXISTS mensajes_soporte (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER,
            de TEXT,
            texto TEXT,
            fecha TEXT,
            leido_sa INTEGER DEFAULT 0,
            escalado INTEGER DEFAULT 0)""")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(mensajes_soporte)").fetchall()}
        if "escalado" not in cols:
            conn.execute("ALTER TABLE mensajes_soporte ADD COLUMN escalado INTEGER DEFAULT 0")
        conn.commit(); conn.close()
    except Exception:
        pass


def soporte_escalado(cliente_id):
    """True si la conversación ya pasó a un humano (el dueño pidió hablar con alguien).
    Guardado como flag PROPIO (neg_get/neg_set), independiente de los mensajes:
    antes se derivaba de MAX(escalado) en mensajes_soporte, y si el dueño escalaba
    SIN haber mandado ningún mensaje todavía (no había fila que marcar), el flag
    nunca quedaba guardado — la UI ya decía 'Estás con el equipo' pero Marce
    seguía respondiendo, porque la DB decía que NO estaba escalado."""
    return bool(neg_get(cliente_id, "soporte_escalado", False))


def escalar_soporte(cliente_id):
    """Marca la conversación del cliente como escalada a humano (persistente,
    sin depender de que ya existan mensajes) y, además, marca escalado=1 en los
    mensajes ya guardados para que el superadmin vea el contexto completo."""
    neg_set(cliente_id, "soporte_escalado", True)
    _init_mensajes_soporte()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE mensajes_soporte SET escalado=1, leido_sa="
                     "CASE WHEN de='dueno' THEN 0 ELSE leido_sa END WHERE cliente_id=?",
                     (cliente_id,))
        conn.commit(); conn.close()
    except Exception:
        pass


def desescalar_soporte(cliente_id):
    """Vuelve la conversación a modo automático (Marce). Se usa al empezar una
    conversación nueva (borrar_mensajes_soporte) para que la próxima vez que el
    dueño escriba, arranque de cero con Marce y no siga 'con el equipo' de una
    charla anterior ya cerrada."""
    neg_set(cliente_id, "soporte_escalado", False)


def crear_mensaje_soporte(cliente_id, de, texto):
    _init_mensajes_soporte()
    esc = 1 if soporte_escalado(cliente_id) else 0
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("INSERT INTO mensajes_soporte (cliente_id, de, texto, fecha, leido_sa, escalado) "
                     "VALUES (?,?,?,?,?,?)",
                     (cliente_id, de, texto, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                      1 if de != "dueno" else 0, esc))
        conn.commit(); conn.close()
    except Exception:
        pass


def listar_mensajes_soporte(cliente_id):
    _init_mensajes_soporte()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM mensajes_soporte WHERE cliente_id=? ORDER BY id",
                            (cliente_id,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def soporte_conversaciones():
    """[(cliente_id, nombre, total, no_leidos, ultimo)] de dueños con mensajes, recientes primero."""
    _init_mensajes_soporte()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT cliente_id, COUNT(*) tot, "
            "SUM(CASE WHEN de='dueno' AND leido_sa=0 THEN 1 ELSE 0 END) nlei, "
            "MAX(fecha) ult FROM mensajes_soporte WHERE escalado=1 "
            "GROUP BY cliente_id ORDER BY ult DESC").fetchall()
        conn.close()
    except Exception:
        return []
    clientes = {c["id"]: c for c in listar_clientes()}
    out = []
    for r in rows:
        cid = r["cliente_id"]; c = clientes.get(cid, {})
        nombre = c.get("nombre_negocio") or c.get("usuario") or f"Cliente {cid}"
        out.append((cid, nombre, r["tot"], r["nlei"] or 0, r["ult"]))
    return out


def soporte_no_leidos():
    _init_mensajes_soporte()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        n = conn.execute("SELECT COUNT(*) FROM mensajes_soporte WHERE de='dueno' AND leido_sa=0 AND escalado=1").fetchone()[0]
        conn.close(); return n
    except Exception:
        return 0


def marcar_soporte_leido(cliente_id):
    _init_mensajes_soporte()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE mensajes_soporte SET leido_sa=1 WHERE cliente_id=? AND de='dueno'",
                     (cliente_id,))
        conn.commit(); conn.close()
    except Exception:
        pass


def borrar_mensajes_soporte(cliente_id):
    """Borra la conversación de soporte/Marce de un cliente. Se usa al CERRAR SESIÓN
    (o al volver a entrar) para no acumular un chat infinito. Si la conversación
    está escalada a una persona, NO se borra (el superadmin necesita el contexto
    completo hasta que la resuelva) — antes esto dependía de que cada llamador
    se acordara de chequearlo, ahora lo garantiza la función misma."""
    if soporte_escalado(cliente_id):
        return
    _init_mensajes_soporte()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("DELETE FROM mensajes_soporte WHERE cliente_id=?", (cliente_id,))
        conn.commit(); conn.close()
    except Exception:
        pass


# ── Marce: asistente AUTOMÁTICO de soporte (resuelve lo común; si no, escala) ──
def _norm_texto(s):
    s = (s or "").lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n"), ("ü", "u")):
        s = s.replace(a, b)
    return " " + re.sub(r"[^a-z0-9 ]", " ", s) + " "


MARCE_BIENVENIDA = ("¡Hola! Soy Marce 🤖, tu asistente de StableTrack. Cuéntame qué necesitas y te doy "
    "la solución al instante. Si no logro resolverlo, te conecto con una persona del equipo.")

# Cada intent = (raíces/stems clave, respuesta). Los stems capturan variantes y orden
# de palabras (p.ej. "cambi" cubre cambiar/cambio/cambia). El intent con MÁS stems
# presentes gana, así las palabras distintivas rompen los empates.
_MARCE_FAQ = [
    (["hola", "buenas", "buenos", "que tal", "saludos", "holi", "hey"],
     "¡Hola! 😊 ¿En qué te ayudo? Puedo resolverte cosas como: cambiar tu contraseña, agregar un "
     "cajero, comisiones, cierres de caja, resultados, hipódromos, límites o cobrar/anular tickets."),
    (["cambi", "actualiz", "modific", "contrasen", "clave", "password", "pass"],
     "Para cambiar tu contraseña: entra a «Mi Cuenta» → «Cambiar contraseña». Pones tu contraseña "
     "ACTUAL, la nueva dos veces, y confirmas. ✅"),
    (["olvid", "recuper", "perdi", "no puedo entrar", "no me deja", "no recuerdo", "restablec", "resetear",
      "contrasen", "clave", "password"],
     "Si olvidaste tu contraseña, lo más rápido es ENTRAR CON TU CÓDIGO de activación: en la pantalla "
     "de inicio toca «¿Olvidaste tu contraseña?» → «Entrar con mi código». Adentro la cambias en «Mi Cuenta». 🔑"),
    (["agreg", "anad", "sumar", "registr", "nuevo cajero", "crear cajero", "poner un cajero", "cajero"],
     "Para agregar un cajero: ve a «Cajeros» → «＋ Agregar cajero». Le pones el nombre y queda listo "
     "(su clave por defecto es 1234, que puede cambiar luego)."),
    (["elimin", "borr", "quit", "desactiv", "cerrar el cajero", "cajero"],
     "En «Cajeros», junto a cada uno tienes «Desactivar» (cerrarlo temporalmente) o «Eliminar». "
     "Si es temporal, mejor Desactivar."),
    (["comision", "incentiv", "cuanto gana", "porcentaje del cajero", "pagarle al cajero", "cajero"],
     "La comisión de cada cajero se controla en «Cajeros» → doble clic (o «Ver / editar») → sección "
     "«Comisión». Puede ser por porcentaje o por cada $1000 apostado."),
    (["no cierra", "no cierran", "no se cierra", "sigue abierta", "queda abierta", "cerrar la carrera",
      "cerrar apuestas", "cerro", "aun abierta", "no cerraron"],
     "Las carreras se cierran SOLAS por Stake/TwinSpires/TVG cuando arrancan. Si una no cierra, revisa "
     "que tu VPN y la conexión estén activos. (El cierre manual se quitó a propósito.)"),
    (["resultado", "no salen", "no aparece", "quien gano", "ganador", "dividendo", "no cargan"],
     "Los resultados y dividendos llegan de TVG automáticamente cuando termina la carrera. Si tardan "
     "unos segundos es normal; en cuanto llegan, los cajeros ya pueden pagar."),
    (["cierre de caja", "cierres", "reporte", "cuanto vendi", "cuanto se aposto", "ventas del dia",
      "cuanto lleva", "resumen del dia"],
     "Los cierres y reportes están en «Cierres». Filtras por Hoy, Ayer, Semana, Mes o un rango con "
     "calendario, y descargas el PDF."),
    (["cobrar", "cobro", "pagar el ticket", "pagar un ticket", "pagar premio", "pagar al ganador",
      "como pago"],
     "Para COBRAR (pagar) un ticket ganador: ve a «Historial», búscalo o escanéalo, ábrelo y usa "
     "«Cobrar». El sistema te dice cuánto pagar."),
    (["diferencia", "anular o eliminar", "anular y eliminar", "eliminar y anular", "no es lo mismo",
      "que es mejor anular"],
     "ANULAR ≠ ELIMINAR:\n• ANULAR = dejar el ticket sin efecto y DEVOLVER la plata; queda en el "
     "historial marcado como «anulado». Lo haces tú.\n• ELIMINAR = borrarlo por completo, como si nunca "
     "hubiera existido. Eso SOLO lo hace el soporte, y se pide para errores graves."),
    (["anul", "cancel"],
     "ANULAR un ticket = dejarlo sin efecto y DEVOLVER la plata (cuando es reciente, el jugador se "
     "arrepiente o hubo un error al emitirlo). En «Historial» abre el ticket y usa «Anular» (solo si aún "
     "no se cobró). Ojo: anular NO lo borra — queda registrado como anulado."),
    (["cerrar un ticket", "cerrar el ticket", "cierro un ticket", "cierro el ticket",
      "que hago con un ticket", "que hago con el ticket"],
     "«Cerrar» un ticket depende: si el jugador GANÓ, usa «Cobrar» (pagarlo); si fue un ERROR o se "
     "arrepiente, usa «Anular» (devuelve la plata). Ambas están en «Historial», abriendo el ticket."),
    (["elimin", "borr", "ticket"],
     "ELIMINAR un ticket por completo (como si nunca existió) SOLO lo hace el soporte. En el detalle del "
     "ticket (Historial) usa «Solicitar eliminación al superadmin». Si solo quieres devolver la plata, "
     "mejor ANÚLALO tú. Eliminar se reserva para errores graves del cajero."),
    (["imprim", "no imprime", "impresora", "reimprim", "volver a imprimir", "sacar el ticket"],
     "Si el ticket no imprime, revisa que la impresora esté encendida y con papel. Para reimprimir un "
     "ticket, ábrelo en «Historial». La impresora se configura en «Ajustes del sistema»."),
    (["buscar un ticket", "buscar el ticket", "encontrar un ticket", "donde esta el ticket",
      "busco un ticket"],
     "Para buscar un ticket: ve a «Historial» y usa el buscador (por código) o los filtros por día/fecha."),
    (["limite", "tope", "maximo", "minimo", "pool", "exposicion", "cuanto pueden apostar"],
     "Los límites por ticket (mínimo/máximo) los pones en «Configuración». Los topes por hipódromo "
     "(pool) están en «Topes de pool y exposición»."),
    (["hipodromo", "restring", "permitir", "habilitar", "pista", "quitar un hipodromo", "prender"],
     "En «Hipódromos permitidos» prendes o apagas cada uno (verde = se aceptan apuestas). También "
     "puedes restringir hipódromos por cajero desde esa ventana."),
    (["nombre del negocio", "nombre del local", "cambiar el nombre", "cambiar nombre"],
     "El nombre del negocio solo lo cambia el soporte. Pídelo aquí y te conecto con una persona para "
     "actualizarlo."),
    (["dispositivo", "otro equipo", "otra maquina", "otra computadora", "activar el equipo", "activar equipo",
      "instalar en otra"],
     "Cada equipo se activa con TU CÓDIGO de activación, hasta el número de dispositivos permitidos. "
     "Si necesitas más, pídelo por aquí."),
    (["gracias", "muchas gracias", "perfecto", "listo gracias", "vale gracias"],
     "¡Con gusto! 😊 ¿Hay algo más en lo que te ayude?"),
]


# Temas para dar CONTEXTO: si el mensaje no nombra un tema nuevo, se asume que sigue
# hablando del anterior (ej. tras "anular un ticket", "y cómo lo elimino" = del ticket).
_MARCE_TEMAS = {
    "ticket": ["ticket", "apuesta", "jugada"],
    "cajero": ["cajero", "vendedor"],
    "hipodromo": ["hipodromo", "pista"],
    "contrasena": ["contrasena", "clave", "password"],
    "carrera": ["carrera"],
    "cierre": ["cierre", "reporte", "vendi"],
    "dispositivo": ["dispositivo", "equipo", "maquina"],
    "resultado": ["resultado", "dividendo", "ganador"],
}


def _marce_tema(texto):
    """Devuelve el tema del mensaje (ticket/cajero/…) o '' si no nombra ninguno."""
    t = _norm_texto(texto)
    for tema, kws in _MARCE_TEMAS.items():
        if any(k in t for k in kws):
            return tema
    return ""


def _marce_responder(texto, contexto=""):
    """Mejor respuesta de Marce, o None. Cuenta stems del intent presentes; gana el que
    más tiene. 'contexto' = tema anterior (se añade al texto para que un mensaje sin tema
    explícito, como «y cómo lo elimino», se resuelva sobre el mismo tema)."""
    t = _norm_texto((texto or "") + " " + (contexto or ""))
    mejor = None; mejor_hits = 0
    for kws, resp in _MARCE_FAQ:
        hits = sum(1 for k in kws if k in t)
        if hits > mejor_hits:
            mejor_hits = hits; mejor = resp
    return mejor if mejor_hits > 0 else None


# ── Códigos de activación (vendedor → dueño) ──────────────────────────────────
def _generar_codigo_activacion():
    """Código único tipo ABC123XYZ (9 chars: 3 letras + 3 dígitos + 3 letras)."""
    import string as _s
    while True:
        c = (random.choice(_s.ascii_uppercase) for _ in range(3))
        d = (random.choice("0123456789") for _ in range(3))
        c2 = (random.choice(_s.ascii_uppercase) for _ in range(3))
        codigo = "".join(list(c) + list(d) + list(c2))
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            ex = conn.execute("SELECT 1 FROM codigos_activacion WHERE codigo=?",
                              (codigo,)).fetchone()
            conn.close()
            if not ex:
                return codigo
        except Exception:
            return codigo


def generar_codigo_activacion(vendedor_id, porcentaje=PCT_STABLETRACK_DEFAULT, num_locales=1, num_cajeros=3):
    codigo = _generar_codigo_activacion()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "INSERT INTO codigos_activacion (codigo, vendedor_id, porcentaje, "
            "num_locales, num_cajeros, usado, fecha_creacion) VALUES (?,?,?,?,?,0,?)",
            (codigo, vendedor_id, float(porcentaje), int(num_locales),
             int(num_cajeros), datetime.now().strftime("%Y-%m-%d")))
        conn.commit(); conn.close()
    except Exception:
        pass
    return codigo


def generar_codigo_cliente(cliente_id, num_cajeros=1, porcentaje=PCT_STABLETRACK_DEFAULT, num_locales=1,
                           vendedor_id=0):
    """Genera un código de activación LIGADO a un cliente que YA creó el superadmin.
    num_cajeros = cuántos DISPOSITIVOS de cajero puede activar ese código (además del
    dueño). El código se lo entrega el superadmin al cliente; es lo único que el
    cliente necesita para activar sus equipos."""
    codigo = _generar_codigo_activacion()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "INSERT INTO codigos_activacion (codigo, vendedor_id, porcentaje, "
            "num_locales, num_cajeros, usado, fecha_creacion, cliente_id) "
            "VALUES (?,?,?,?,?,0,?,?)",
            (codigo, int(vendedor_id or 0), float(porcentaje), int(num_locales or 1),
             int(num_cajeros or 1), datetime.now().strftime("%Y-%m-%d"), cliente_id))
        conn.commit(); conn.close()
    except Exception:
        pass
    return codigo


def codigo_de_cliente(cliente_id):
    """Último código de activación de un cliente (para mostrarlo/reenviarlo o ajustar
    el número de dispositivos). None si no tiene."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM codigos_activacion WHERE cliente_id=? "
                         "ORDER BY rowid DESC LIMIT 1", (cliente_id,)).fetchone()
        conn.close()
        return dict(r) if r else None
    except Exception:
        return None


def set_dispositivos_codigo(cliente_id, num_cajeros):
    """Ajusta el número de dispositivos (cajeros) permitidos por el código del cliente.
    Lo usa el superadmin para agregar o quitar dispositivos."""
    num_cajeros = max(0, int(num_cajeros))
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE codigos_activacion SET num_cajeros=? WHERE cliente_id=?",
                     (num_cajeros, cliente_id))
        conn.execute("UPDATE clientes SET limite_cajeros_local=? WHERE id=?",
                     (num_cajeros, cliente_id))
        conn.commit(); conn.close()
    except Exception:
        pass


def validar_codigo_activacion(codigo):
    """Devuelve dict del código si existe y NO ha sido usado, sino None."""
    codigo = (codigo or "").strip().upper()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM codigos_activacion WHERE codigo=?",
                         (codigo,)).fetchone()
        conn.close()
    except Exception:
        return None
    # Un código LIGADO a un cliente (lo generó el superadmin al dar de alta) NO se
    # "gasta": sirve para activar el equipo del dueño y hasta N dispositivos de cajero.
    # Un código viejo tipo plantilla (sin cliente) sí es de un solo uso.
    cid = r["cliente_id"] if "cliente_id" in r.keys() else None
    if not cid and r["usado"]:
        return None
    return {"codigo": r["codigo"], "vendedor_id": r["vendedor_id"],
            "porcentaje": r["porcentaje"], "num_locales": r["num_locales"],
            "num_cajeros": r["num_cajeros"], "cliente_id": cid}


def canjear_codigo_activacion(codigo, usuario, password, nombre_negocio="",
                              nombre="", apellido="", pais="", num_locales=1,
                              num_cajeros=3, contacto=""):
    """Crea la CUENTA DEL DUEÑO a partir de un código de activación y crea su
    primer local automáticamente. Devuelve cliente_id o None si falla."""
    info = validar_codigo_activacion(codigo)
    if not info:
        return None
    cid = crear_cliente(
        usuario, password, nombre_negocio or usuario, info["porcentaje"],
        nombre=nombre, apellido=apellido, pais=pais,
        num_locales=num_locales or info["num_locales"],
        num_cajas=num_cajeros or info["num_cajeros"],
        contacto=contacto, limite_locales=info["num_locales"],
        limite_cajeros_local=info["num_cajeros"],
        vendedor_id=info["vendedor_id"])
    if cid is None:
        return None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "INSERT INTO locales (cliente_id, nombre, limite_cajeros, activo, fecha_creacion) "
            "VALUES (?, 'Local Principal', ?, 1, ?)",
            (cid, int(num_cajeros or info["num_cajeros"] or 3),
             datetime.now().strftime("%Y-%m-%d")))
        conn.execute("UPDATE codigos_activacion SET usado=1, cliente_id=? WHERE codigo=?",
                     (cid, codigo))
        conn.execute("UPDATE vendedores SET num_clientes = num_clientes + 1 "
                     "WHERE id=?", (info["vendedor_id"],))
        conn.commit(); conn.close()
    except Exception:
        pass
    # Evento COMERCIAL: su vendedor y el superadmin quieren enterarse del alta.
    notificar_evento_async("cliente_nuevo", "🎉 Cliente nuevo activado", cid,
                           f"«{nombre_negocio or usuario}» activó su cuenta.")
    return cid


# ── Locales ───────────────────────────────────────────────────────────────────
def crear_local(cliente_id, nombre, limite_cajeros=3, direccion="", ciudad="",
                 pais="", telefono=""):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        lid = conn.execute(
            "INSERT INTO locales (cliente_id, nombre, direccion, ciudad, pais, "
            "telefono, limite_cajeros, activo, fecha_creacion) "
            "VALUES (?,?,?,?,?,?,?,1,?)",
            (cliente_id, nombre, direccion, ciudad, pais, telefono,
             int(limite_cajeros), datetime.now().strftime("%Y-%m-%d"))).lastrowid
        conn.commit(); conn.close()
        return lid
    except Exception:
        return None


def listar_locales(cliente_id):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM locales WHERE cliente_id=? ORDER BY id", (cliente_id,))]
        conn.close()
        return rows
    except Exception:
        return []


def actualizar_local(local_id, **campos):
    permitidos = {"nombre", "direccion", "ciudad", "pais", "telefono",
                  "limite_cajeros", "activo", "encargado", "email"}
    sets = {k: v for k, v in campos.items() if k in permitidos and v is not None}
    if not sets:
        return
    cols = ", ".join(f"{k}=?" for k in sets)
    vals = list(sets.values()) + [local_id]
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(f"UPDATE locales SET {cols} WHERE id=?", vals)
        conn.commit(); conn.close()
    except Exception:
        pass


def set_local_activo(local_id, activo: bool):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE locales SET activo=? WHERE id=?",
                     (1 if activo else 0, local_id))
        conn.commit(); conn.close()
    except Exception:
        pass


def contar_cajeros_local(local_id):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        n = conn.execute("SELECT COUNT(*) FROM cajeros WHERE local_id=?",
                         (local_id,)).fetchone()[0]
        conn.close()
        return n
    except Exception:
        return 0


# ── Cajeros del dueño (auto login/ID de solo lectura) ─────────────────────────
def proximo_login_cajero(cliente_id):
    """Login automático CAJ001, CAJ002, ... sin colisión por cliente."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        exist = {r[0] for r in conn.execute(
            "SELECT login FROM cajeros WHERE cliente_id=?", (cliente_id,))}
        conn.close()
    except Exception:
        exist = set()
    for i in range(1, 1000):
        login = f"CAJ{i:03d}"
        if login not in exist:
            return login
    return f"CAJ{random.randint(1000, 9999)}"


def usuario_login_existe(usuario_login, excepto=None):
    """True si algún cajero YA usa ese usuario de acceso (global). `excepto` = (cliente_id,
    login) del propio cajero al editar, para no chocar consigo mismo."""
    u = (usuario_login or "").strip()
    if not u:
        return False
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT cliente_id, login FROM cajeros WHERE usuario_login=?", (u,)).fetchall()
        conn.close()
    except Exception:
        return False
    for r in rows:
        if excepto and (r["cliente_id"], r["login"]) == tuple(excepto):
            continue
        return True
    return False


def _usuario_login_unico(base, cliente_id):
    """Devuelve un usuario de acceso único a partir de `base` (típicamente el login CAJ00x)."""
    cand = (base or "CAJ").strip()
    if not usuario_login_existe(cand):
        return cand
    cand2 = f"{base}-{cliente_id}"
    if not usuario_login_existe(cand2):
        return cand2
    while True:
        c = f"{base}-{cliente_id}-{random.randint(10, 99)}"
        if not usuario_login_existe(c):
            return c


def crear_cajero(cliente_id, nombre, password, local_id=None, usuario_login=None):
    """Crea un cajero. `login` (CAJ00x) es el nombre de caja (va en tickets, puede repetir).
    `usuario_login` es el usuario de ACCESO único global; si no se da, se genera uno.
    Devuelve el login (CAJ00x) creado, o None si el usuario de acceso ya está tomado."""
    login = proximo_login_cajero(cliente_id)
    u = (usuario_login or "").strip() or _usuario_login_unico(login, cliente_id)
    if usuario_login_existe(u):
        return None   # el usuario de acceso ya existe en otro cajero
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        prev = conn.execute(
            "SELECT caja_num FROM cajeros WHERE cliente_id=? AND login=?",
            (cliente_id, login)).fetchone()
        cn = (prev["caja_num"] if prev else 0) or _caja_num_aleatorio()
        conn.execute(
            "INSERT INTO cajeros (cliente_id, login, nombre, password, activo, "
            "caja_num, local_id, usuario_login) VALUES (?,?,?,?,1,?,?,?)",
            (cliente_id, login, nombre, _hash_password(password or "1234"), cn, local_id, u))
        conn.commit(); conn.close()
        return login
    except Exception:
        return None


def editar_cajero(cliente_id, login, nombre=None, password=None, activo=None, usuario_login=None):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        if nombre is not None:
            conn.execute("UPDATE cajeros SET nombre=? WHERE cliente_id=? AND login=?",
                         (nombre, cliente_id, login))
        if password is not None:
            conn.execute("UPDATE cajeros SET password=? WHERE cliente_id=? AND login=?",
                         (_hash_password(password), cliente_id, login))
        if activo is not None:
            conn.execute("UPDATE cajeros SET activo=? WHERE cliente_id=? AND login=?",
                         (1 if activo else 0, cliente_id, login))
        if usuario_login is not None:
            u = (usuario_login or "").strip()
            # Solo se aplica si NO está tomado por otro cajero (unicidad global).
            if u and not usuario_login_existe(u, excepto=(cliente_id, login)):
                conn.execute("UPDATE cajeros SET usuario_login=? WHERE cliente_id=? AND login=?",
                             (u, cliente_id, login))
        conn.commit(); conn.close()
    except Exception:
        pass


def eliminar_cajero_db(cliente_id, login) -> bool:
    """Elimina un cajero de forma PERMANENTE (a diferencia de desactivar, que es
    reversible). Los tickets que ya emitió NO se borran — quedan en el historial
    con su `caja_id`/`cajero_nombre` de siempre, como registro. Quien llama a esto
    debe pedir la clave del dueño ANTES; esta función no vuelve a preguntar nada."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        cur = conn.execute("DELETE FROM cajeros WHERE cliente_id=? AND login=?", (cliente_id, login))
        conn.commit(); n = cur.rowcount; conn.close()
        return n > 0
    except Exception:
        return False


# ── Pagos / Comisiones ────────────────────────────────────────────────────────
def registrar_pago(cliente_id, monto, periodo="", nota="", registrado_por=None,
                    fecha=None, medio_pago=""):
    """`fecha`: fecha REAL del pago (YYYY-MM-DD), elegida a mano o del calendario —
    antes quedaba fija en "hoy" sin importar cuándo pagó de verdad el cliente.
    Si no se da, cae a hoy. `medio_pago`: efectivo, transferencia, etc."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "INSERT INTO pagos (cliente_id, periodo, monto, fecha_pago, registrado_por, nota, medio_pago) "
            "VALUES (?,?,?,?,?,?,?)",
            (cliente_id, periodo, float(monto), fecha or datetime.now().strftime("%Y-%m-%d"),
             registrado_por, nota, medio_pago))
        # Reduce la deuda del cliente (dueño).
        conn.execute("UPDATE clientes SET deuda = deuda - ? WHERE id=?",
                     (float(monto), cliente_id))
        conn.commit(); conn.close()
        # Evento COMERCIAL: le interesa al vendedor de ese cliente y al superadmin,
        # no al dueño (él ya sabe que pagó).
        notificar_evento_async("pago_registrado", "💵 Pago registrado", cliente_id,
                               f"{formato_monto(monto)}"
                               + (f" · {medio_pago}" if medio_pago else "")
                               + (f" · {nota}" if nota else ""))
        return True
    except Exception:
        return False


def listar_pagos(cliente_id=None):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        if cliente_id is None:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM pagos ORDER BY id DESC")]
        else:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM pagos WHERE cliente_id=? ORDER BY id DESC",
                (cliente_id,))]
        conn.close()
        return rows
    except Exception:
        return []


def set_cliente_bloqueado(cliente_id, bloqueado: bool):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE clientes SET bloqueado=? WHERE id=?",
                     (1 if bloqueado else 0, cliente_id))
        conn.commit(); conn.close()
    except Exception:
        pass


def eliminar_cliente_db(cliente_id) -> bool:
    """Elimina un cliente y TODO lo que le pertenece, de forma PERMANENTE e
    irreversible: tickets, cajeros, locales, pagos, solicitudes, alertas,
    mensajes de soporte y configuración propia. Acción exclusiva del
    superadmin — quien la llama debe pedir su clave ANTES, esto no vuelve
    a preguntar nada. Los códigos de activación que este cliente usó quedan
    (con su cliente_id desvinculado) como registro de que el vendedor los
    generó, en vez de borrarse."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        for tabla in ("tickets", "cajeros", "locales", "pagos", "solicitudes",
                      "alertas", "mensajes_soporte", "negocio_config"):
            conn.execute(f"DELETE FROM {tabla} WHERE cliente_id=?", (cliente_id,))
        conn.execute("UPDATE codigos_activacion SET cliente_id=NULL WHERE cliente_id=?", (cliente_id,))
        conn.execute("DELETE FROM clientes WHERE id=?", (cliente_id,))
        conn.commit(); conn.close()
        return True
    except Exception:
        return False


def eliminar_local_db(local_id, cliente_id) -> bool:
    """Elimina un local de forma PERMANENTE. Los tickets ya emitidos en ese
    local NO se borran (quedan como historial, con local_id apuntando a un
    local que ya no existe — igual que ocurre con un cajero eliminado); solo
    se borra el local y se liberan sus cajeros (quedan sin local asignado,
    el dueño puede reasignarlos). Acotado por cliente_id para no poder borrar
    por error el local de otro negocio."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE cajeros SET local_id=NULL WHERE local_id=? AND cliente_id=?",
                     (local_id, cliente_id))
        cur = conn.execute("DELETE FROM locales WHERE id=? AND cliente_id=?", (local_id, cliente_id))
        conn.commit(); n = cur.rowcount; conn.close()
        return n > 0
    except Exception:
        return False


def calcular_deuda_cliente(cliente_id):
    """Deuda = comisiones GENERADAS (apostado * porcentaje) menos PAGADO.

    NUNCA devuelve un número negativo: si el cliente pagó de más, la deuda es cero
    y el excedente queda reflejado en lo cobrado. El "saldo a favor" no existe en
    este negocio — antes salían cosas como "Debe $-560.000", que no significan nada.
    """
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        cli = conn.execute("SELECT porcentaje FROM clientes WHERE id=?",
                           (cliente_id,)).fetchone()
        pct = (cli["porcentaje"] if cli else 5.0) or 0
        apostado = conn.execute(
            "SELECT COALESCE(SUM(monto),0) FROM tickets WHERE cliente_id=? AND anulado=0",
            (cliente_id,)).fetchone()[0]
        pagado = conn.execute(
            "SELECT COALESCE(SUM(monto),0) FROM pagos WHERE cliente_id=?",
            (cliente_id,)).fetchone()[0]
        conn.close()
        generado = apostado * pct / 100.0
        return max(0.0, round(generado - pagado, 2))
    except Exception:
        return 0.0


# ══════════════════════════════════════════════════════════════════════════════
# REPARTO DE COMISIONES
# ══════════════════════════════════════════════════════════════════════════════
# Cómo funciona el negocio (definido por Danny):
#
#   · StableTrack cobra un porcentaje FIJO de lo apostado: 0,45%.
#     El porcentaje se aplica sobre el MONTO DE CADA TICKET: acá se suma el monto
#     de todos los tickets no anulados y se aplica una vez, que da exactamente lo
#     mismo que aplicarlo ticket por ticket y sumar (a·p + b·p = (a+b)·p).
#   · El vendedor le vende al cliente a un porcentaje TOTAL más alto (ej. 7%) y
#     lo carga en el perfil del cliente (campo `porcentaje`).
#   · El margen del vendedor es la diferencia: 7% − 4.5% = 2.5%.
#   · COBRA EL VENDEDOR: le cobra al cliente el total, se queda con su margen y
#     le entrega a StableTrack su 4.5%.
#
# El campo viejo `referido_pct` YA NO SE USA para esto: calculaba la parte del
# vendedor como un porcentaje de lo APOSTADO, independiente de lo que pagaba el
# cliente, y quedaban clientes pagando 5% con el vendedor cobrando 10% — el doble
# de lo que entraba. Se conserva la columna para no romper datos viejos.

# (PCT_STABLETRACK_DEFAULT se define arriba de todo, junto a las demás constantes:
#  se usa como valor por defecto de crear_cliente() y esos defaults se evalúan al
#  importar el archivo, mucho antes de llegar hasta acá.)


def pct_stabletrack():
    """Porcentaje fijo que cobra StableTrack. Lo puede cambiar el superadmin."""
    try:
        v = float(neg_get(0, "pct_stabletrack", PCT_STABLETRACK_DEFAULT))
        return v if v > 0 else PCT_STABLETRACK_DEFAULT
    except Exception:
        return PCT_STABLETRACK_DEFAULT


def set_pct_stabletrack(valor):
    neg_set(0, "pct_stabletrack", float(valor or PCT_STABLETRACK_DEFAULT))


def apostado_cliente(cliente_id):
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        v = conn.execute(
            "SELECT COALESCE(SUM(monto),0) FROM tickets WHERE cliente_id=? AND anulado=0",
            (cliente_id,)).fetchone()[0] or 0
        conn.close()
        return v
    except Exception:
        return 0


def cobrado_cliente(cliente_id):
    """Todo lo que el cliente ya pagó. Nunca se resta de nada más: se acumula."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        v = conn.execute("SELECT COALESCE(SUM(monto),0) FROM pagos WHERE cliente_id=?",
                         (cliente_id,)).fetchone()[0] or 0
        conn.close()
        return v
    except Exception:
        return 0


# Las funciones del modelo viejo de comisiones se eliminaron: deuda_por_vendedor,
# total_deuda_vendedores, registrar_pago_vendedor y listar_pagos_vendedor. Calculaban
# la parte del vendedor con `referido_pct` sobre lo apostado (números equivocados) y
# asumían que StableTrack le PAGABA al vendedor. Hoy es al revés: el vendedor cobra y
# liquida la comisión de StableTrack — ver desglose_cliente / cuenta_vendedor /
# declarar_entrega. Se borraron y no se dejaron "por si acaso" justamente para que
# nadie las llame y saque cifras mal.


def desglose_cliente(cliente_id, cli=None):
    """Todo el dinero de UN cliente, ya repartido. Es la única fuente de estos
    números: antes cada pantalla los calculaba por su cuenta y no coincidían.

    Devuelve apostado, los tres porcentajes, cuánto generó cada parte, lo cobrado
    y lo que falta cobrar. `debe` NUNCA es negativo: si pagó de más, la deuda es
    cero y el excedente queda reflejado en `cobrado` (no existe el saldo a favor).
    """
    if cli is None:
        cli = next((c for c in listar_clientes() if c["id"] == cliente_id), {}) or {}
    pct_total = float(cli.get("porcentaje", 0) or 0)
    tiene_vendedor = bool(cli.get("vendedor_id"))
    if not tiene_vendedor:
        # SIN vendedor de por medio, TODO lo que paga el cliente es de StableTrack.
        # El porcentaje fijo es el piso que queda cuando un vendedor trajo al
        # cliente; si no hay vendedor, no hay margen que repartir. Antes esto no se
        # notaba porque el fijo coincidía con lo que pagaba el cliente, y al bajarlo
        # aparecía plata asignada a un vendedor inexistente.
        pct_st, pct_vend = pct_total, 0.0
    else:
        # La comisión de StableTrack es FIJA: no se cobra ni más ni menos a nadie.
        # Si el cliente quedó cargado por debajo de ese piso (dato viejo o error de
        # carga), igual se toma el fijo y el margen del vendedor da 0 — nunca se
        # recorta la comisión de StableTrack. `pct_bajo_minimo` avisa para corregirlo.
        pct_st = pct_stabletrack()
        # Se redondea: 0,60 − 0,45 da 0,14999999… en coma flotante y se veía así.
        pct_vend = max(0.0, round(pct_total - pct_st, 4))

    apostado = apostado_cliente(cliente_id)
    cobrado = cobrado_cliente(cliente_id)
    generado = apostado * pct_total / 100.0
    return {
        "cliente_id": cliente_id,
        "nombre": cli.get("nombre_negocio") or cli.get("usuario") or f"Cliente {cliente_id}",
        "vendedor_id": cli.get("vendedor_id"),
        "apostado": apostado,
        "pct_total": pct_total,
        "pct_stabletrack": pct_st,
        "pct_vendedor": pct_vend,
        "pct_bajo_minimo": bool(pct_total and pct_total < pct_st),
        "generado": generado,                                  # lo que debe pagar el cliente
        "generado_stabletrack": apostado * pct_st / 100.0,     # la parte de StableTrack
        "generado_vendedor": apostado * pct_vend / 100.0,      # el margen del vendedor
        "cobrado": cobrado,
        "debe": max(0.0, generado - cobrado),
    }


# ══════════════════════════════════════════════════════════════════════════════
# JERARQUÍA: SUPERADMIN → ADMIN → VENDEDOR → CLIENTE
# ══════════════════════════════════════════════════════════════════════════════
# Todo el dinero sale del MISMO 0,45% de lo apostado. Lo que el vendedor cobre por
# encima es suyo y no entra en ningún reparto de acá.
#
# De ese 0,45%, lo que el Admin le entrega al Superadmin depende de CUÁNTOS clientes
# lleva el Admin, contados por separado según de dónde vino el cliente:
#
#   · DIRECTOS del Admin        → los primeros 10 pagan REPARTO_DIRECTO_TOPE
#                                 del 11 en adelante, REPARTO_EXCEDENTE
#   · traídos por sus VENDEDORES→ los primeros 25 pagan REPARTO_VENDEDOR_TOPE
#                                 del 26 en adelante, REPARTO_EXCEDENTE
#
# Los porcentajes viven SOLO acá: si el trato cambia, se cambian estas cuatro
# líneas y se recalcula todo el programa (escritorio y teléfono).
LIMITE_CLIENTES_DIRECTOS = 10     # hasta acá el reparto es el de arranque
LIMITE_CLIENTES_VENDEDOR = 25     # ídem para los que traen los vendedores
REPARTO_DIRECTO_TOPE   = 66.66    # % del 0,45% que va al superadmin (directos 1-10)
REPARTO_VENDEDOR_TOPE  = 50.00    # % del 0,45% que va al superadmin (por vendedor 1-25)
REPARTO_EXCEDENTE      = 15.00    # % del 0,45% pasados los topes (derechos del programa)


def reparto_superadmin(origen, posicion):
    """Qué porcentaje DEL 0,45% le corresponde al superadmin para ese cliente.

    `origen`: 'directo' (cliente propio del admin) o 'vendedor'.
    `posicion`: su número dentro del admin, contando solo los de ese mismo origen.
    """
    if origen == "directo":
        return REPARTO_DIRECTO_TOPE if posicion <= LIMITE_CLIENTES_DIRECTOS else REPARTO_EXCEDENTE
    return REPARTO_VENDEDOR_TOPE if posicion <= LIMITE_CLIENTES_VENDEDOR else REPARTO_EXCEDENTE


def listar_admins():
    """Los Admin viven en la tabla `vendedores` con tipo='admin'."""
    return [v for v in listar_vendedores() if (v.get("tipo") or "") == "admin"]


def vendedores_de_admin(admin_id):
    return [v for v in listar_vendedores()
            if v.get("admin_id") == admin_id and (v.get("tipo") or "") != "admin"]


def _origen_cliente(cli):
    """'directo' si el cliente es del propio Admin; 'vendedor' si lo trajo uno suyo."""
    return "vendedor" if cli.get("vendedor_id") else "directo"


def renumerar_clientes_admin(admin_id):
    """Reasigna 1,2,3… a los clientes de un Admin, contando POR SEPARADO los directos
    y los que trajeron sus vendedores (cada grupo tiene su propio tope). Se llama al
    vincular, al desvincular y al transferir."""
    if not admin_id:
        return
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        filas = conn.execute(
            "SELECT id, vendedor_id FROM clientes WHERE admin_id=? ORDER BY id",
            (admin_id,)).fetchall()
        n = {"directo": 0, "vendedor": 0}
        for r in filas:
            origen = "vendedor" if r["vendedor_id"] else "directo"
            n[origen] += 1
            conn.execute("UPDATE clientes SET orden_admin=? WHERE id=?", (n[origen], r["id"]))
        conn.commit(); conn.close()
    except Exception:
        pass


def asignar_cliente_a_admin(cliente_id, admin_id):
    """Vincula un cliente a un Admin y lo numera al final de su lista."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        anterior = conn.execute("SELECT admin_id FROM clientes WHERE id=?",
                                (cliente_id,)).fetchone()
        conn.execute("UPDATE clientes SET admin_id=? WHERE id=?", (admin_id, cliente_id))
        conn.commit(); conn.close()
    except Exception:
        return False
    # Renumerar los dos lados: el que lo pierde se reordena, el que lo recibe lo agrega.
    if anterior and anterior[0] and anterior[0] != admin_id:
        renumerar_clientes_admin(anterior[0])
    renumerar_clientes_admin(admin_id)
    return True


class PermisoDenegado(Exception):
    """Se intentó una operación reservada al superadmin desde otro rol."""


def _exigir_superadmin(rol):
    """Candado único de las migraciones. Mover un cliente o un vendedor cambia a
    quién le entra la plata, así que NADIE más que el superadmin puede hacerlo:
    ni el admin dueño del cliente, ni el vendedor que lo trajo. Va como parámetro
    obligatorio y no como chequeo en la pantalla, para que ninguna pantalla nueva
    (ni el servidor del teléfono) pueda saltárselo por olvido."""
    if rol != "superadmin":
        raise PermisoDenegado(
            "Solo el superadmin puede mover clientes o vendedores de un responsable a otro.")


def _admin_de_vendedor(vendedor_id):
    v = next((x for x in listar_vendedores() if x["id"] == vendedor_id), {}) or {}
    return v.get("admin_id") or None


def _alinear_admin_de_cliente(cliente_id):
    """Un cliente con vendedor SIEMPRE cuenta para el Admin de ese vendedor.

    Si no se fuerza, se puede llegar a un cliente cuyo vendedor depende del Admin A
    pero que suma en la lista del Admin B: los dos cobrarían por él y los topes de
    10/25 quedarían mal contados. Devuelve (admin_viejo, admin_nuevo)."""
    cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
    if not cli:
        return (None, None)
    vid = cli.get("vendedor_id") or None
    if not vid:
        return (cli.get("admin_id"), cli.get("admin_id"))
    correcto = _admin_de_vendedor(vid)
    actual = cli.get("admin_id") or None
    if correcto == actual:
        return (actual, actual)
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE clientes SET admin_id=? WHERE id=?", (correcto, cliente_id))
        conn.commit(); conn.close()
    except Exception:
        return (actual, actual)
    return (actual, correcto)


def condiciones_de_cliente(cliente_id):
    """Cómo queda un cliente AHORA: quién lo cobra, en qué posición está dentro de
    su Admin y qué reparto le aplica. Sirve para mostrar el antes y el después de
    una migración sin que la pantalla tenga que calcular nada."""
    cli = next((c for c in listar_clientes() if c["id"] == cliente_id), {}) or {}
    r = reparto_cliente(cli) if cli else {}
    tipo, eid, quien = encargado_de_cliente(cliente_id, cli)
    return {
        "cliente_id": cliente_id,
        "nombre": (cli.get("nombre_negocio") or cli.get("usuario") or f"Cliente {cliente_id}"),
        "encargado_tipo": tipo, "encargado_id": eid, "encargado": quien,
        "admin_id": cli.get("admin_id"),
        "admin": (_nombre_vendedor(cli["admin_id"]) if cli.get("admin_id") else "—"),
        "origen": r.get("origen", "directo"),
        "posicion": r.get("posicion", 0),
        "pct_superadmin": r.get("pct_superadmin", 100.0),
        "pct_total": r.get("pct_total", 0.0),
    }


def transferir_cliente(cliente_id, admin_destino, rol="superadmin"):
    """Mueve un cliente de un Admin a otro (o lo deja directo del superadmin con
    admin_destino=None). SOLO el superadmin.

    El histórico NO se toca: las liquidaciones ya confirmadas guardan el porcentaje
    que se aplicó en su momento. Lo que cambia es de acá en adelante — el cliente
    entra al final de la lista del Admin destino y toma el reparto que le toque por
    esa posición.
    """
    _exigir_superadmin(rol)
    cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
    if not cli:
        return False, "No se encontró el cliente."
    if (cli.get("admin_id") or None) == (admin_destino or None):
        return False, "El cliente ya está ahí."
    # Un cliente con vendedor va donde vaya su vendedor: para moverlo de Admin hay
    # que mover al vendedor, o quitarle el vendedor primero. Si no, quedarían el
    # vendedor y el cliente contando para Admins distintos.
    if cli.get("vendedor_id"):
        return False, ("Este cliente lo trajo un vendedor. Mueve al vendedor de Admin, "
                       "o cámbiale el vendedor al cliente.")
    antes = condiciones_de_cliente(cliente_id)
    if not asignar_cliente_a_admin(cliente_id, admin_destino):
        return False, "No se pudo transferir."
    despues = condiciones_de_cliente(cliente_id)
    notificar_evento_async(
        "cliente_transferido", "🔄 Cliente transferido", cliente_id,
        f"{antes['nombre']}: {antes['admin']} → {despues['admin']} · "
        f"posición {despues['posicion']} · le corresponde al superadmin "
        f"{despues['pct_superadmin']:.2f}% de la comisión (antes {antes['pct_superadmin']:.2f}%)")
    return True, ""


def transferir_cliente_a_vendedor(cliente_id, vendedor_destino, rol="superadmin"):
    """Pasa un cliente de un vendedor a otro (vendedor_destino=None lo deja sin
    vendedor). SOLO el superadmin.

    Se readapta solo a las condiciones del destino: el cliente pasa a contar para
    el Admin del vendedor que lo recibe, se renumera en las dos listas y cambia el
    grupo del tope (los directos y los traídos por vendedor cuentan por separado).

    Lo que el cliente PAGA no se toca: su precio es un acuerdo con él y no cambia
    porque adentro cambie quién lo atiende. El vendedor que lo recibe ajusta su
    margen si quiere.
    """
    _exigir_superadmin(rol)
    cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
    if not cli:
        return False, "No se encontró el cliente."
    if (cli.get("vendedor_id") or None) == (vendedor_destino or None):
        return False, "El cliente ya está con ese vendedor."
    if vendedor_destino:
        v = next((x for x in listar_vendedores() if x["id"] == vendedor_destino), None)
        if not v:
            return False, "No se encontró el vendedor de destino."
        if not v.get("habilitado", 1):
            return False, "Ese vendedor está inhabilitado."
    antes = condiciones_de_cliente(cliente_id)
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE clientes SET vendedor_id=? WHERE id=?",
                     (vendedor_destino or 0, cliente_id))
        conn.commit(); conn.close()
    except Exception:
        return False, "No se pudo transferir."
    viejo_admin, nuevo_admin = _alinear_admin_de_cliente(cliente_id)
    for a in {antes.get("admin_id"), viejo_admin, nuevo_admin}:
        if a:
            renumerar_clientes_admin(a)
    despues = condiciones_de_cliente(cliente_id)
    notificar_evento_async(
        "cliente_transferido", "🔄 Cliente reasignado", cliente_id,
        f"{antes['nombre']}: {antes['encargado']} → {despues['encargado']} · "
        f"cuenta como {despues['origen']} en {despues['admin']} "
        f"(posición {despues['posicion']}) · paga {despues['pct_total']:.2f}% igual que antes")
    return True, ""


def transferir_vendedor(vendedor_id, admin_destino, rol="superadmin"):
    """Mueve un vendedor de un Admin a otro (o lo deja colgando del superadmin con
    admin_destino=None). SOLO el superadmin.

    Se lleva a TODOS sus clientes: dejarlos atrás partiría la cartera y los topes
    de los dos Admins quedarían mal contados. Las dos listas se renumeran, así que
    el reparto de cada cliente se recalcula solo según su nueva posición.
    """
    _exigir_superadmin(rol)
    v = next((x for x in listar_vendedores() if x["id"] == vendedor_id), None)
    if not v:
        return False, "No se encontró el vendedor."
    if v.get("tipo") == "admin":
        return False, "Eso es un Admin, no un vendedor. Los Admins dependen del superadmin."
    origen = v.get("admin_id") or None
    if origen == (admin_destino or None):
        return False, "El vendedor ya depende de ahí."
    if admin_destino:
        a = next((x for x in listar_vendedores() if x["id"] == admin_destino), None)
        if not a or a.get("tipo") != "admin":
            return False, "El destino no es un Admin válido."
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE vendedores SET admin_id=? WHERE id=?", (admin_destino, vendedor_id))
        conn.execute("UPDATE clientes SET admin_id=? WHERE vendedor_id=?",
                     (admin_destino, vendedor_id))
        conn.commit(); conn.close()
    except Exception:
        return False, "No se pudo mover el vendedor."
    for a in (origen, admin_destino):
        if a:
            renumerar_clientes_admin(a)
    n = len(clientes_de_vendedor(vendedor_id))
    notificar_evento_async(
        "cliente_transferido", "🔄 Vendedor reasignado", None,
        f"{v.get('nombre') or vendedor_id}: "
        f"{_nombre_vendedor(origen) if origen else 'directo del superadmin'} → "
        f"{_nombre_vendedor(admin_destino) if admin_destino else 'directo del superadmin'} "
        f"· se llevó {n} cliente(s)")
    return True, ""


def reparto_cliente(cli):
    """Cómo se reparte el 0,45% de ESE cliente. Devuelve los tres montos ya en plata.

    · Sin Admin de por medio: todo es del superadmin (como funcionaba antes).
    · Con Admin: el superadmin se lleva el % que le toque según la posición del
      cliente dentro de ese Admin, y el resto queda para el Admin.
    """
    d = desglose_cliente(cli["id"], cli)
    base = d["generado_stabletrack"]          # el 0,45% de lo apostado
    admin_id = cli.get("admin_id")
    origen = _origen_cliente(cli)
    if not admin_id:
        return {**d, "admin_id": None, "origen": origen, "posicion": 0,
                "pct_superadmin": 100.0, "base_reparto": base,
                "para_superadmin": base, "para_admin": 0.0}
    pos = int(cli.get("orden_admin", 0) or 0)
    pct = reparto_superadmin(origen, pos)
    para_sa = base * pct / 100.0
    return {**d, "admin_id": admin_id, "origen": origen, "posicion": pos,
            "pct_superadmin": pct, "base_reparto": base,
            "para_superadmin": para_sa, "para_admin": base - para_sa}


def cuenta_admin(admin_id):
    """Estado de cuenta de un Admin: sus clientes, cuántos son de cada origen, y
    cuánto le corresponde a él y cuánto al superadmin."""
    clientes = [c for c in listar_clientes() if c.get("admin_id") == admin_id]
    filas = [reparto_cliente(c) for c in clientes]
    directos = [f for f in filas if f["origen"] == "directo"]
    por_vend = [f for f in filas if f["origen"] == "vendedor"]
    entregas = listar_entregas(admin_id)
    confirmado = sum(e["monto"] for e in entregas if e["estado"] == "confirmada")
    para_sa = sum(f["para_superadmin"] for f in filas)
    return {
        "admin_id": admin_id, "nombre": _nombre_vendedor(admin_id),
        "clientes": len(filas),
        "directos": len(directos), "por_vendedor": len(por_vend),
        "directos_en_tope": min(len(directos), LIMITE_CLIENTES_DIRECTOS),
        "directos_excedente": max(0, len(directos) - LIMITE_CLIENTES_DIRECTOS),
        "vend_en_tope": min(len(por_vend), LIMITE_CLIENTES_VENDEDOR),
        "vend_excedente": max(0, len(por_vend) - LIMITE_CLIENTES_VENDEDOR),
        "vendedores": len(vendedores_de_admin(admin_id)),
        "base_total": sum(f["base_reparto"] for f in filas),
        "para_superadmin": para_sa,
        "para_admin": sum(f["para_admin"] for f in filas),
        "entregado_confirmado": confirmado,
        "debe_entregar": max(0.0, para_sa - confirmado),
        "detalle": filas,
    }


def pct_total_desde_margen(margen):
    """El vendedor SOLO decide su margen. El total que paga el cliente es la comisión
    fija de StableTrack más ese margen — el 0,45% no se edita desde ninguna pantalla.

    Antes el vendedor escribía el total a mano, así que podía dejarlo por debajo del
    fijo (recortando la comisión de StableTrack) o simplemente equivocarse.
    """
    try:
        m = max(0.0, float(margen or 0))
    except Exception:
        m = 0.0
    return round(pct_stabletrack() + m, 4)


def margen_desde_pct_total(pct_total):
    """Lo inverso: cuánto está cargando el vendedor por encima del fijo."""
    try:
        return max(0.0, round(float(pct_total or 0) - pct_stabletrack(), 4))
    except Exception:
        return 0.0


# ── Día de cobro ──────────────────────────────────────────────────────────────
DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def nombre_dia_cobro(dia):
    """'Lunes'… o 'Sin día fijo' si es -1/None."""
    try:
        d = int(dia)
    except Exception:
        return "Sin día fijo"
    return DIAS_SEMANA[d] if 0 <= d <= 6 else "Sin día fijo"


def clientes_a_cobrar_manana():
    """Clientes cuyo día de cobro es MAÑANA. Se avisa un día antes para dar tiempo
    a organizarse."""
    manana = (datetime.now() + timedelta(days=1)).weekday()   # 0 = lunes
    out = []
    for c in listar_clientes():
        try:
            d = int(c.get("dia_cobro", -1) if c.get("dia_cobro") is not None else -1)
        except Exception:
            continue
        if d == manana:
            out.append(c)
    return out


_AVISO_COBRO_PATH = _ruta_datos("aviso_cobro_enviado.json")


def _aviso_cobro_ya_enviado(clave):
    """Evita repetir el aviso si la app se abre varias veces el mismo día."""
    try:
        with open(_AVISO_COBRO_PATH, encoding="utf-8") as f:
            return clave in (json.load(f) or [])
    except Exception:
        return False


def _marcar_aviso_cobro(clave):
    try:
        try:
            with open(_AVISO_COBRO_PATH, encoding="utf-8") as f:
                ya = json.load(f) or []
        except Exception:
            ya = []
        hoy = datetime.now().strftime("%Y-%m-%d")
        ya = [k for k in ya if k.startswith(hoy)][-200:] + [clave]
        with open(_AVISO_COBRO_PATH, "w", encoding="utf-8") as f:
            json.dump(ya, f)
    except Exception:
        pass


def avisar_cobros_manana():
    """Avisa por Telegram que mañana toca cobrar.

    A CADA UNO LO SUYO: cada quien es responsable de cobrarle a SU cliente
    directo, así que el aviso va únicamente al encargado de ese cliente — su
    vendedor, o su admin, o el superadmin si es directo suyo. Nadie ve la cartera
    de otro. El aviso dice a quién hay que cobrarle y cuánto.
    """
    enviados = 0
    for c in clientes_a_cobrar_manana():
        cid = c["id"]
        clave = f"{datetime.now():%Y-%m-%d}|{cid}"
        if _aviso_cobro_ya_enviado(clave):
            continue
        d = desglose_cliente(cid, c)
        chat = chat_encargado(cid, c)
        if not chat:
            continue
        tipo, _eid, _quien = encargado_de_cliente(cid, c)
        dia = nombre_dia_cobro(c.get("dia_cobro"))
        propio = " (cliente directo tuyo)" if tipo == "superadmin" else ""
        cuerpo = [f"📅 Mañana ({dia}) toca cobrarle a {d['nombre']}{propio}.",
                  f"Te debe {formato_monto(d['debe'])}."]
        if d["pct_vendedor"] > 0:
            cuerpo.append(f"De eso, {formato_monto(d['generado_stabletrack'])} "
                          f"hay que entregarlos y {formato_monto(d['generado_vendedor'])} "
                          f"quedan para ti.")
        # Si el cliente tiene locales con día propio, se dice cuál paga mañana.
        try:
            manana = (datetime.now() + timedelta(days=1)).weekday()
            locs = [l for l in listar_locales(cid)
                    if int(l.get("dia_cobro", -1) or -1) == manana]
            for l in locs:
                dl = desglose_local(cid, l["id"])
                cuerpo.append(f"· Local {dl['nombre']}: {formato_monto(dl['genera'])}")
        except Exception:
            pass
        _tg_enviar(chat, chr(10).join(cuerpo))
        enviados += 1
        _marcar_aviso_cobro(clave)
    return enviados



# ══════════════════════════════════════════════════════════════════════════════
# QUIÉN VE QUÉ, Y QUIÉN LE DEBE A QUIÉN
# ══════════════════════════════════════════════════════════════════════════════
# Una sola definición del alcance de cada rol. Antes cada pantalla filtraba por su
# cuenta y era cuestión de tiempo que una se olvidara de filtrar y mostrara plata
# ajena. Todo lo que se pinte en escritorio o teléfono sale de acá.


def clientes_visibles(rol, actor_id=None):
    """Los clientes que a este rol le corresponde ver, y ninguno más.

        superadmin → todos
        admin      → los suyos directos + los de SUS vendedores
        vendedor   → solo los suyos
    """
    todos = listar_clientes()
    if rol == "superadmin":
        return todos
    if rol == "admin":
        mios = {v["id"] for v in vendedores_de_admin(actor_id)}
        return [c for c in todos
                if c.get("admin_id") == actor_id or c.get("vendedor_id") in mios]
    if rol == "vendedor":
        return [c for c in todos if c.get("vendedor_id") == actor_id]
    return []


def desglose_local(cliente_id, local_id):
    """Cuánto produce y cuánto paga UN local. El % es del cliente (el local no
    tiene el suyo), así que la parte de cada uno se calcula sobre lo que apostó
    ese local en particular."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        fila = conn.execute(
            "SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
            "WHERE cliente_id=? AND local_id=? AND anulado=0",
            (cliente_id, local_id)).fetchone()
        conn.close()
        apostado, ntk = (fila[0] or 0), (fila[1] or 0)
    except Exception:
        apostado, ntk = 0, 0
    d = desglose_cliente(cliente_id)
    loc = next((l for l in listar_locales(cliente_id) if l["id"] == local_id), {}) or {}
    return {
        "local_id": local_id,
        "nombre": loc.get("nombre") or f"Local {local_id}",
        "dia_cobro": loc.get("dia_cobro", -1),
        "tickets": ntk,
        "apostado": apostado,
        "pct_total": d["pct_total"],
        "genera": apostado * d["pct_total"] / 100.0,            # lo que paga este local
        "para_stabletrack": apostado * d["pct_stabletrack"] / 100.0,
        "para_vendedor": apostado * d["pct_vendedor"] / 100.0,
    }


def cuenta_de(rol, actor_id=None):
    """Estado de cuenta ÚNICO, sirva para el rol que sirva.

    Contesta las tres preguntas que importan y siempre en el mismo orden:

        gano        → lo que queda para mí
        debo        → lo que tengo que entregarle a quien está por encima
        por_cobrar  → lo que mis clientes DIRECTOS todavía no me pagaron

    El superadmin no le debe a nadie: su `debo` es 0 y su `a_quien` es None.
    """
    clientes = clientes_visibles(rol, actor_id)
    filas = [reparto_cliente(c) for c in clientes]

    # Solo se cobra a los clientes que uno tiene DIRECTAMENTE.
    directos = [c for c in clientes
                if encargado_de_cliente(c["id"], c)[1] == actor_id
                or (rol == "superadmin" and encargado_de_cliente(c["id"], c)[0] == "superadmin")]
    por_cobrar = sum(desglose_cliente(c["id"], c)["debe"] for c in directos)

    if rol == "vendedor":
        gano = sum(f["generado_vendedor"] for f in filas)
        # El vendedor cobra el total y entrega la base: el 0,45% no es suyo.
        debo_bruto = sum(f["generado_stabletrack"] for f in filas)
        _, sup_id, sup_nom = _superior_de_vendedor(actor_id)
    elif rol == "admin":
        gano = sum(f["para_admin"] for f in filas)
        debo_bruto = sum(f["para_superadmin"] for f in filas)
        sup_id, sup_nom = None, "Superadmin"
    else:  # superadmin
        gano = sum(f["para_superadmin"] for f in filas)
        debo_bruto, sup_id, sup_nom = 0.0, None, None

    entregas = listar_entregas(actor_id) if actor_id else []
    entregado = sum(e["monto"] for e in entregas if e["estado"] == "confirmada")
    pendiente_conf = sum(e["monto"] for e in entregas if e["estado"] == "declarada")

    return {
        "rol": rol, "actor_id": actor_id,
        "clientes": len(clientes), "clientes_directos": len(directos),
        "apostado": sum(f["apostado"] for f in filas),
        "gano": gano,
        "debo": max(0.0, debo_bruto - entregado),
        "debo_total": debo_bruto,
        "entregado": entregado,
        "pendiente_confirmar": pendiente_conf,
        "a_quien_id": sup_id, "a_quien": sup_nom,
        "por_cobrar": por_cobrar,
        "detalle": filas,
    }


def _superior_de_vendedor(vendedor_id):
    """De quién depende un vendedor: de su Admin, o del superadmin si no tiene."""
    v = next((x for x in listar_vendedores() if x["id"] == vendedor_id), {}) or {}
    aid = v.get("admin_id")
    if aid:
        return ("admin", aid, _nombre_vendedor(aid))
    return ("superadmin", None, "Superadmin")


def desglose_clientes(vendedor_id=None):
    """Desglose de TODOS los clientes, o solo los de un vendedor."""
    clientes = listar_clientes()
    if vendedor_id is not None:
        clientes = [c for c in clientes if c.get("vendedor_id") == vendedor_id]
    return [desglose_cliente(c["id"], c) for c in clientes]


# ── Entregas del vendedor a StableTrack ───────────────────────────────────────
# El vendedor DECLARA que entregó un monto y el superadmin CONFIRMA que lo recibió.
# Son dos pasos a propósito: un solo registro unilateral se presta a discusiones.

def _init_entregas_tabla():
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("""CREATE TABLE IF NOT EXISTS entregas_vendedor (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vendedor_id INTEGER NOT NULL,
            monto REAL NOT NULL,
            fecha_declarada TEXT,
            fecha_confirmada TEXT,
            estado TEXT DEFAULT 'declarada',
            medio_pago TEXT DEFAULT '',
            nota TEXT DEFAULT '')""")
        conn.commit(); conn.close()
    except Exception:
        pass


def declarar_entrega(vendedor_id, monto, medio_pago="", nota="", fecha=None):
    """El vendedor avisa que ya entregó su parte. Queda PENDIENTE hasta que el
    superadmin la confirme: recién ahí baja su deuda."""
    _init_entregas_tabla()
    if not monto or float(monto) <= 0:
        return None
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        cur = conn.execute(
            "INSERT INTO entregas_vendedor (vendedor_id, monto, fecha_declarada, estado, "
            "medio_pago, nota) VALUES (?,?,?,'declarada',?,?)",
            (vendedor_id, float(monto), fecha or datetime.now().strftime("%Y-%m-%d"),
             medio_pago, nota))
        conn.commit(); eid = cur.lastrowid; conn.close()
        notificar_evento_async("entrega_declarada", "💸 Un vendedor declaró una entrega",
                               None, f"{_nombre_vendedor(vendedor_id)}: {formato_monto(monto)}"
                                     + (f" · {medio_pago}" if medio_pago else ""))
        return eid
    except Exception:
        return None


def confirmar_entrega(entrega_id, confirmada=True):
    """El superadmin confirma (o rechaza) que recibió la entrega."""
    _init_entregas_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute("UPDATE entregas_vendedor SET estado=?, fecha_confirmada=? WHERE id=?",
                     ("confirmada" if confirmada else "rechazada",
                      datetime.now().strftime("%Y-%m-%d %H:%M"), entrega_id))
        conn.commit(); conn.close()
        return True
    except Exception:
        return False


def listar_entregas(vendedor_id=None, estado=None):
    _init_entregas_tabla()
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
        q = "SELECT * FROM entregas_vendedor WHERE 1=1"
        args = []
        if vendedor_id is not None:
            q += " AND vendedor_id=?"; args.append(vendedor_id)
        if estado:
            q += " AND estado=?"; args.append(estado)
        rows = [dict(r) for r in conn.execute(q + " ORDER BY id DESC", args)]
        conn.close()
        return rows
    except Exception:
        return []


def _nombre_vendedor(vid):
    """Nombre Y APELLIDO. Con solo el nombre de pila, dos vendedores que se llamen
    igual son indistinguibles en las listas y se termina cobrándole al equivocado."""
    v = next((x for x in listar_vendedores() if x["id"] == vid), {}) or {}
    completo = " ".join(x for x in (v.get("nombre"), v.get("apellido")) if x).strip()
    return completo or v.get("usuario") or f"Vendedor {vid}"


def cuenta_vendedor(vendedor_id):
    """Estado de cuenta de UN vendedor, con todo lo que necesitan ver él y el
    superadmin. `debe_entregar` nunca es negativo."""
    ds = desglose_clientes(vendedor_id)
    entregas = listar_entregas(vendedor_id)
    confirmado = sum(e["monto"] for e in entregas if e["estado"] == "confirmada")
    pendiente = sum(e["monto"] for e in entregas if e["estado"] == "declarada")
    para_st = sum(d["generado_stabletrack"] for d in ds)
    return {
        "vendedor_id": vendedor_id,
        "nombre": _nombre_vendedor(vendedor_id),
        "clientes": len(ds),
        "apostado": sum(d["apostado"] for d in ds),
        "generado_total": sum(d["generado"] for d in ds),      # lo que deben los clientes en total
        "mi_margen": sum(d["generado_vendedor"] for d in ds),  # lo que le queda al vendedor
        "para_stabletrack": para_st,                           # la parte de StableTrack
        "cobrado_a_clientes": sum(d["cobrado"] for d in ds),
        "deuda_clientes": sum(d["debe"] for d in ds),
        "entregado_confirmado": confirmado,
        "entregado_pendiente": pendiente,
        "debe_entregar": max(0.0, para_st - confirmado),
    }


class _PDFWriter:
    """PDF de texto simple con fuentes Type1 integradas (Helvetica).
    Soporta múltiples páginas y Latin-1 (cubre todos los caracteres españoles).
    """
    PAGE_W = 595   # A4
    PAGE_H = 842
    MARGIN = 50

    _FALLBACKS = {
        '’': "'", '‘': "'", '“': '"', '”': '"',
        '–': '-', '—': '-', '…': '...',
        '•': '*', '★': '*', '✓': 'OK',
        '✗': 'X', '●': '*', '·': '.',
    }

    def __init__(self):
        self._pages = []
        self._cmds  = []
        self.y      = self.PAGE_H - self.MARGIN

    # ── codificación ──────────────────────────────────────────────────────────
    def _esc(self, s):
        out = []
        for ch in str(s):
            ch = self._FALLBACKS.get(ch, ch)
            try:
                ch.encode("latin-1")
            except UnicodeEncodeError:
                ch = "?"
            out.append(ch)
        return ("".join(out)
                .replace("\\", "\\\\")
                .replace("(", "\\(")
                .replace(")", "\\)"))

    # ── gestión de páginas ────────────────────────────────────────────────────
    def _flush(self):
        self._pages.append("\n".join(self._cmds))
        self._cmds = []
        self.y     = self.PAGE_H - self.MARGIN

    def new_page(self):
        self._flush()

    def check(self, needed=20):
        if self.y < self.MARGIN + needed:
            self._flush()

    # ── primitivas ────────────────────────────────────────────────────────────
    def text(self, x, y, s, size=10, bold=False, rgb=(0, 0, 0)):
        font  = "F2" if bold else "F1"
        r,g,b = rgb[0]/255, rgb[1]/255, rgb[2]/255
        self._cmds.append(
            f"{r:.3f} {g:.3f} {b:.3f} rg "
            f"BT /{font} {size} Tf {x:.1f} {y:.1f} Td ({self._esc(s)}) Tj ET"
        )

    def row(self, s, size=10, bold=False, rgb=(0, 0, 0), x=None, lead=1.5):
        self.text(x if x is not None else self.MARGIN, self.y, s, size, bold, rgb)
        self.y -= size * lead

    def cols(self, pairs, size=10, bold=False, fg_rgb=(0, 0, 0)):
        """[(x, texto), ...] en la misma línea y, luego avanza."""
        for x, s in pairs:
            self.text(x, self.y, str(s), size, bold, fg_rgb)
        self.y -= size * 1.4

    def rect(self, x, y_bottom, w, h,
             fill_rgb=None, stroke_rgb=None, lw=0.5):
        """Rectángulo relleno y/o con borde. No mueve self.y."""
        cmds = []
        if fill_rgb:
            r, g, b = fill_rgb[0]/255, fill_rgb[1]/255, fill_rgb[2]/255
            cmds.append(f"{r:.3f} {g:.3f} {b:.3f} rg")
        if stroke_rgb:
            r, g, b = stroke_rgb[0]/255, stroke_rgb[1]/255, stroke_rgb[2]/255
            cmds.append(f"{r:.3f} {g:.3f} {b:.3f} RG {lw:.1f} w")
        cmds.append(f"{x:.1f} {y_bottom:.1f} {w:.1f} {h:.1f} re")
        cmds.append(
            "B" if fill_rgb and stroke_rgb else
            "f" if fill_rgb else
            "S" if stroke_rgb else "n"
        )
        self._cmds.append(" ".join(cmds))

    def hline(self, rgb=(180, 180, 180), w=0.5):
        r,g,b = rgb[0]/255, rgb[1]/255, rgb[2]/255
        m = self.MARGIN
        self._cmds.append(
            f"{r:.3f} {g:.3f} {b:.3f} RG {w:.1f} w "
            f"{m:.1f} {self.y:.1f} m {self.PAGE_W-m:.1f} {self.y:.1f} l S"
        )
        self.y -= 8

    def gap(self, pts=6):
        self.y -= pts

    # ── serialización ─────────────────────────────────────────────────────────
    def save(self, path):
        if self._cmds or not self._pages:
            self._flush()

        n      = len(self._pages)
        pg_ids = list(range(3, 3 + n))
        ct_ids = list(range(3 + n, 3 + 2*n))
        fr_id  = 3 + 2*n
        fb_id  = 3 + 2*n + 1
        total  = fb_id

        objs = {}
        objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
        kids    = " ".join(f"{i} 0 R" for i in pg_ids)
        objs[2] = f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode()

        for i in range(n):
            objs[pg_ids[i]] = (
                f"<< /Type /Page /Parent 2 0 R "
                f"/MediaBox [0 0 {self.PAGE_W} {self.PAGE_H}] "
                f"/Contents {ct_ids[i]} 0 R "
                f"/Resources << /Font << /F1 {fr_id} 0 R "
                f"/F2 {fb_id} 0 R >> >> >>"
            ).encode()
            stream = self._pages[i].encode("latin-1", errors="replace")
            objs[ct_ids[i]] = (
                f"<< /Length {len(stream)} >>".encode()
                + b"\nstream\n" + stream + b"\nendstream"
            )

        objs[fr_id] = (b"<< /Type /Font /Subtype /Type1 "
                       b"/BaseFont /Helvetica "
                       b"/Encoding /WinAnsiEncoding >>")
        objs[fb_id] = (b"<< /Type /Font /Subtype /Type1 "
                       b"/BaseFont /Helvetica-Bold "
                       b"/Encoding /WinAnsiEncoding >>")

        buf = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
        offs = {}
        for num in range(1, total + 1):
            offs[num] = len(buf)
            buf += f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n"

        xref = len(buf)
        buf += f"xref\n0 {total + 1}\n".encode()
        buf += b"0000000000 65535 f \n"
        for num in range(1, total + 1):
            buf += f"{offs[num]:010d} 00000 n \n".encode()
        buf += (
            f"trailer\n<< /Size {total + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode()

        with open(path, "wb") as f:
            f.write(buf)


# ── Paleta: EXACTAMENTE la misma del cajero (solo cambia el diseño/estructura) ──
COLOR_NARANJA        = "#EA580C"
COLOR_NARANJA_OSCURO = "#C2410C"
COLOR_AZUL           = "#1E3A8A"
COLOR_VERDE          = "#10B981"
COLOR_VERDE_OSCURO   = "#047857"
COLOR_ROJO           = "#EF4444"
COLOR_CORRIENDO      = "#FF1A1A"   # rojo VIVO para "corriendo" (distinto del ámbar)
COLOR_AMBAR          = "#B45309"
COLOR_MORADO         = "#7C3AED"

# Colores del ESTADO específicos para las TABLAS de historial (fondo naranja fijo,
# independiente del tema claro/oscuro). Pedido de Danny: identificar de un vistazo
# qué conviene al negocio — verde = plata a favor (el cliente perdió), rojo = plata
# que debemos (ganó y falta pagarle), negro = todavía no se sabe (carrera sin correr).
COLORES_ESTADO_HISTORIAL = {
    "ABIERTO":    "#111827",
    "PENDIENTE":  "#B91C1C",
    "PERDEDOR":   "#047857",
    "COBRADO":    COLOR_AZUL,
    "REEMBOLSO":  COLOR_NARANJA,
    "SUSPENDIDA": COLOR_AMBAR,
    "VENCIDO":    "#57534E",
    "ANULADO":    "#9A3412",
}


def _num_carrera_ticket(ticket) -> str:
    """Número de carrera del ticket (parseado de carrera_nombre, guardado como
    '#N Nombre...' al emitir). Cadena vacía si no se pudo determinar (tickets
    muy viejos sin ese formato)."""
    m = re.match(r"#(\d+)", str(ticket.get("carrera_nombre") or ""))
    return m.group(1) if m else ""

TEMAS = {
    "claro": {
        "app": "#F3F4F6", "panel": "#FFFFFF", "suave": "#F3F4F6",
        "texto": "#111827", "texto_sec": "#6B7280", "borde": "#D1D5DB",
        "titulo": "#1E3A8A", "odds": "#1E3A8A", "sel_fill": "#FFF7ED",
        "sel_borde": "#FED7AA", "deshab": "#9CA3AF", "premio": "#047857",
        "pool_track": "#E5E7EB",
    },
    "oscuro": {
        "app": "#0F172A", "panel": "#1E293B", "suave": "#334155",
        "texto": "#F1F5F9", "texto_sec": "#94A3B8", "borde": "#475569",
        "titulo": "#A5B4FC", "odds": "#93C5FD", "sel_fill": "#7C2D12",
        "sel_borde": "#EA580C", "deshab": "#475569", "premio": "#34D399",
        "pool_track": "#475569",
    },
}

# ── Componente de TARJETA REDONDEADA (estilo dashboard "easyticket") ──────────
# Tkinter no tiene esquinas redondeadas nativas; se dibujan en un Canvas. Los
# hijos se empaquetan en `.inner` (un Frame normal), así el resto del código no
# cambia: basta asignar el panel a `card.inner`.
TEMAS = {
    "claro": {
        "app": "#F3F4F6", "panel": "#FFFFFF", "suave": "#F3F4F6",
        "texto": "#111827", "texto_sec": "#6B7280", "borde": "#D1D5DB",
        "titulo": "#1E3A8A", "odds": "#1E3A8A", "sel_fill": "#FFF7ED",
        "sel_borde": "#FED7AA", "deshab": "#9CA3AF", "premio": "#047857",
        "pool_track": "#E5E7EB",
    },
    "oscuro": {
        "app": "#0F172A", "panel": "#1E293B", "suave": "#334155",
        "texto": "#F1F5F9", "texto_sec": "#94A3B8", "borde": "#475569",
        "titulo": "#A5B4FC", "odds": "#93C5FD", "sel_fill": "#7C2D12",
        "sel_borde": "#EA580C", "deshab": "#475569", "premio": "#34D399",
        "pool_track": "#475569",
    },
}
class RoundedFrame(tk.Canvas):
    def __init__(self, master, radius=16, bg="#FFFFFF", bordecolor="#E5E7EB",
                 app_bg="#F3F4F6", padx=12, pady=12, **kw):
        # Si te dan una altura FIJA (height=...), se respeta (tarjetas compactas tipo KPI).
        # Si NO, el canvas CRECE a la altura de su contenido (para que listas largas —
        # carreras del pool, cerrar-carrera— NO se corten ni se achiquen).
        self._autogrow = "height" not in kw
        super().__init__(master, bg=app_bg, bd=0, highlightthickness=0, **kw)
        self._radius = radius; self._bg = bg; self._bc = bordecolor
        self._padx = padx; self._pady = pady
        self.inner = tk.Frame(self, bg=bg)
        self._win = self.create_window(0, 0, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._redraw)
        if self._autogrow:
            self.inner.bind("<Configure>", self._on_inner)

    def _on_inner(self, e):
        # Hace que el canvas PIDA la altura de su contenido. Si el layout lo estira más
        # (tarjetas fill="both"/expand), _redraw forzará el inner a llenar ese alto; si es
        # una tarjeta fill="x", el canvas queda justo con la altura del contenido (no se corta).
        need = self.inner.winfo_reqheight() + 2 * self._pady
        try:
            cur = int(self["height"])
        except Exception:
            cur = 0
        if need > 1 and need != cur:
            self.configure(height=need)

    def _redraw(self, e):
        self.delete("card")
        w, h, r = e.width, e.height, self._radius
        if w < 4 or h < 4:
            return
        # rectángulo redondeado que llena el canvas
        item = self.create_polygon(
            1+r,1, w-2-r,1, w-2,1, w-2,1+r, w-2,h-2-r, w-2,h-2,
            w-2-r,h-2, 1+r,h-2, 1,h-2, 1,h-2-r, 1,1+r, 1,1,
            smooth=True, splinesteps=36, fill=self._bg, outline=self._bc, width=1,
            tags="card")
        self.tag_lower(item)
        self.coords(self._win, self._padx, self._pady)
        # El inner SIEMPRE llena el canvas (ancho y alto). Combinado con _on_inner (que hace
        # crecer el canvas al contenido), las tarjetas largas no se cortan y las que llenan
        # (cajeros, gráfico) siguen recibiendo todo el alto.
        self.itemconfig(self._win, width=max(1, w-2*self._padx),
                        height=max(1, h-2*self._pady))


class RoundedButton(tk.Canvas):
    """Botón tipo píldora (esquinas redondeadas). Soporta .configure(bg=, fg=,
    text=, command=, cursor=) para que el código existente siga funcionando igual.
    OJO: no usar el atributo `_w` (reservado por tkinter para la ruta del widget)."""
    def __init__(self, master, text="", command=None, bg="#1E3A8A", fg="white",
                 radius=13, font=("Segoe UI", 10, "bold"), padx=14, pady=7,
                 app_bg=None, outline=False, **kw):
        import tkinter.font as _tkf
        # Tragar opciones de tk.Button que un Canvas NO acepta, para que convertir
        # tk.Button(...) → RoundedButton(...) sea un cambio directo y seguro.
        for _k in ("relief", "bd", "borderwidth", "activebackground", "activeforeground",
                   "disabledforeground", "justify", "overrelief", "highlightthickness",
                   "highlightbackground", "width", "height", "wraplength"):
            kw.pop(_k, None)
        # anchor="w" → texto pegado a la izquierda (para filas de menú); si no, centrado.
        self._anchor = kw.pop("anchor", "center")
        self._init_state = kw.pop("state", "normal")
        self._appbg = app_bg if app_bg is not None else master.cget("bg")
        self._font = font; self._padx = padx
        _f = _tkf.Font(font=font)
        # Soporta texto multi-línea ("Nombre\nHora"): ancho = línea más larga,
        # alto = nº de líneas × alto de línea.
        _lines = str(text).split("\n")
        _lh = _f.metrics("linespace")
        self._cw = max((_f.measure(ln) for ln in _lines), default=0) + 2 * padx
        self._ch = _lh * len(_lines) + 2 * pady
        super().__init__(master, width=self._cw, height=self._ch, bg=self._appbg,
                         bd=0, highlightthickness=0, **kw)
        self._bg = bg; self._fg = fg; self._r = radius; self._cmd = command
        self._text = text; self._state = getattr(self, "_init_state", "normal"); self._outline = outline
        self._render()
        self.bind("<Button-1>", self._click)
        # Redibujar al tamaño real (para botones con fill="x" / sticky="ew")
        self.bind("<Configure>", self._on_cfg)
        tk.Canvas.configure(self, cursor="hand2")

    def _click(self, e=None):
        if self._cmd and self._state != "disabled":
            self._cmd()

    def _on_cfg(self, e):
        if e.width > 2 and e.height > 2 and (e.width != self._cw or e.height != self._ch):
            self._cw, self._ch = e.width, e.height
            self._render()

    def _pts(self):
        w, h, r = self._cw, self._ch, self._r
        return [r, 1, w-r, 1, w-1, 1, w-1, r, w-1, h-r, w-1, h-1, w-r, h-1,
                r, h-1, 1, h-1, 1, h-r, 1, r, 1, 1]

    def _render(self):
        self.delete("all")
        if self._anchor == "w":
            _tx, _anc = self._padx + 2, "w"
        else:
            _tx, _anc = self._cw // 2, "center"
        _just = "left" if self._anchor == "w" else "center"
        if getattr(self, "_outline", False):
            # Estilo contorno: relleno = fondo, borde y texto del color (self._bg)
            self.create_polygon(*self._pts(), smooth=True, splinesteps=24,
                                fill=self._appbg, outline=self._bg, width=2)
            self.create_text(_tx, self._ch // 2, text=self._text, anchor=_anc,
                             fill=self._bg, font=self._font, justify=_just)
        else:
            self.create_polygon(*self._pts(), smooth=True, splinesteps=24,
                                fill=self._bg, outline=self._bg)
            self.create_text(_tx, self._ch // 2, text=self._text, anchor=_anc,
                             fill=self._fg, font=self._font, justify=_just)

    def configure(self, **kw):
        redraw = False
        if "bg" in kw or "background" in kw:
            self._bg = kw.pop("bg", None) or kw.pop("background", None); redraw = True
        if "fg" in kw or "foreground" in kw:
            self._fg = kw.pop("fg", None) or kw.pop("foreground", None); redraw = True
        if "text" in kw:
            self._text = kw.pop("text"); redraw = True
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "state" in kw:
            self._state = kw.pop("state")
        # Descartar opciones de tk.Button que un Canvas no soporta
        for _k in ("relief", "bd", "borderwidth", "padx", "pady", "font",
                   "activebackground", "activeforeground", "disabledforeground",
                   "anchor", "justify", "width", "height", "overrelief"):
            kw.pop(_k, None)
        if kw:
            try:
                tk.Canvas.configure(self, **kw)
            except tk.TclError:
                pass
        if redraw:
            self._render()
    config = configure

    def cget(self, key):
        if key == "text": return self._text
        if key in ("bg", "background"): return self._bg
        if key in ("fg", "foreground"): return self._fg
        if key == "state": return self._state
        try:
            return tk.Canvas.cget(self, key)
        except tk.TclError:
            return ""
    __getitem__ = cget


POS_LABELS_SHORT = {1: "1RO", 2: "2DO", 3: "3RO", 4: "4TO"}
TIPOS_COMBINADOS = ("Exacta", "Trifecta", "Superfecta")
TIPOS_PICK       = ("Daily Double", "Pick 3", "Pick 4", "Pick 5", "Pick 6")
PICK_CARRERAS    = {"Daily Double": 2, "Pick 3": 3, "Pick 4": 4, "Pick 5": 5, "Pick 6": 6}

# ═══════════════════════════════════════════════════════════════════════════════
# THE RACING API
# ═══════════════════════════════════════════════════════════════════════════════
_API_USER     = "Ybl154b1u3pGRi63f8vEZapp"
_API_PASS     = "3LicDOeTG4j2NZYLngYblebq"
_API_BASE     = "https://api.theracingapi.com/v1"
_API_TIMEOUT  = 10   # segundos

# Estado global de la API: "grey" | "green" | "yellow" | "red"
_api_estado    = "grey"
# HIPODROMOS puede ser reemplazado en tiempo de ejecución
_hipodromos_api = None   # None = no cargado aún


def _hora_12(dt: datetime) -> str:
    """Formato 12h sin cero inicial: '1:30 PM', '10:45 AM'"""
    return dt.strftime("%I:%M %p").lstrip("0")


def _distancia_str(d):
    """Convierte distancia numérica de la API (furlongs) a metros."""
    if d is None:
        return "–"
    try:
        v = float(d)
    except (TypeError, ValueError):
        return str(d)
    if v > 500:   # ya viene en metros
        return f"{round(v / 100) * 100}m"
    return f"{round(v * 201)}m"


def _distancia_a_metros(dist_str: str) -> str:
    """
    Convierte cualquier formato de distancia al display en metros.
    Acepta: "5 furlongs", "1 milla", "1.125 millas", "5.5f", "9.0f", "1800m", "–"
    """
    if not dist_str or dist_str == "–":
        return dist_str
    s = dist_str.strip().lower()
    # Ya está en metros
    if s.endswith("m") and not s.endswith("milla") and not s.endswith("millas"):
        return dist_str
    # Formato de la API: "9.0f", "5.5f"
    if s.endswith("f") and not s.endswith("furlongs"):
        try:
            metros = round(float(s[:-1]) * 201)
            return f"{metros}m"
        except ValueError:
            return dist_str
    # Formato demo: "1 milla", "1.125 millas"
    if "milla" in s:
        try:
            num = float(s.replace("millas", "").replace("milla", "").strip())
            return f"{round(num * 1609)}m"
        except ValueError:
            return dist_str
    # Formato demo: "5 furlongs", "5.5 furlongs"
    if "furlong" in s:
        try:
            num = float(s.replace("furlongs", "").replace("furlong", "").strip())
            return f"{round(num * 201)}m"
        except ValueError:
            return dist_str
    return dist_str


_ODDS_POOL = [2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 9.0,
              10.0, 12.0, 14.0, 16.0, 20.0, 25.0]


def _fmt_odds(cab: dict) -> str:
    """Formato de odds para mostrar: usa fraccionario si está disponible ('9/5'), sino decimal."""
    if cab.get("odds_str"):
        return cab["odds_str"]
    v = cab.get("odds", 0)
    n = int(round(v))
    return f"{n}/1" if v else "—"


def _mapear_caballos_api(runners):
    """Convierte lista de runners de la API al formato interno."""
    caballos = []
    # Asignar odds aleatorias si la API no las incluye
    pool_odds = _ODDS_POOL.copy()
    random.shuffle(pool_odds)
    for i, r in enumerate(runners or [], 1):
        nombre   = r.get("horse") or r.get("name") or f"Caballo {i}"
        odds_raw = r.get("sp_dec") or r.get("win_sp_dec") or r.get("sp")
        try:
            odds = round(float(odds_raw), 1) if odds_raw else 0.0
        except (TypeError, ValueError):
            odds = 0.0
        if not odds:
            odds = pool_odds[i % len(pool_odds)]
        retirado = str(r.get("non_runner", "0")) in ("1", "True", "true")
        try:
            num = int(r.get("number", i))
        except (TypeError, ValueError):
            num = i
        cab = {"num": num, "nombre": nombre, "odds": odds, "pool": 100}
        if retirado:
            cab["retirado"] = True
        caballos.append(cab)
    return caballos


def _mapear_hipodromos_api(data):
    """
    Convierte la respuesta de /v1/racecards/free al formato de HIPODROMOS.
    Agrupa las carreras por hipódromo (course).
    """
    _TIPOS_POR_CARRERA = [
        ["Ganador", "Place", "Show"],
        ["Ganador", "Place", "Show", "Exacta", "Trifecta", "Superfecta"],
        ["Ganador", "Place", "Show", "Daily Double"],
        ["Ganador", "Place", "Show", "Pick 3"],
        ["Ganador", "Place", "Show", "Pick 4"],
        ["Ganador", "Place", "Show", "Pick 5"],
        ["Ganador", "Place", "Show", "Pick 6"],
        ["Ganador", "Place", "Show", "Daily Double", "Pick 3", "Pick 4"],
    ]

    # La API free devuelve {"racecards": [...], "total": N}
    if isinstance(data, dict):
        races = data.get("racecards") or data.get("races") or []
    else:
        races = data if isinstance(data, list) else []
    if not races:
        return None

    # Agrupar por hipódromo
    grupos = {}
    for race in races:
        curso  = race.get("course") or race.get("course_name") or "Desconocido"
        region = race.get("region") or race.get("country") or ""
        key    = curso
        if key not in grupos:
            grupos[key] = {"nombre": curso, "ciudad": f"{curso}, {region}".strip(", "), "carreras_raw": []}
        grupos[key]["carreras_raw"].append(race)

    if not grupos:
        return None

    hipodromos = []
    hip_id     = 1
    carrera_id = 10000

    for hip_key, hip_data in grupos.items():
        carreras = []
        for idx, race in enumerate(hip_data["carreras_raw"]):
            # Parsear hora de la carrera
            off_raw = race.get("off_time") or race.get("off_dt") or race.get("date")
            try:
                if off_raw and "T" in str(off_raw):
                    cierre = datetime.fromisoformat(str(off_raw).replace("Z", ""))
                elif off_raw:
                    parts = str(off_raw).split(":")
                    ahora = datetime.now()
                    cierre = ahora.replace(hour=int(parts[0]), minute=int(parts[1]), second=0, microsecond=0)
                else:
                    cierre = datetime.now() + timedelta(minutes=30 + idx * 30)
            except Exception:
                cierre = datetime.now() + timedelta(minutes=30 + idx * 30)

            apertura = cierre - timedelta(minutes=5)
            runners  = race.get("runners", [])
            dist_raw = race.get("distance_f") or race.get("distance") or race.get("dist")
            nombre_c = race.get("race_name") or race.get("name") or f"Carrera {idx+1}"

            carrera_id += 1
            _tc_api = race.get("course_id") or race.get("track_code") or ""
            carreras.append({
                "id":               carrera_id,
                "numero":           idx + 1,
                "nombre":           nombre_c,
                "distancia":        _distancia_str(dist_raw),
                "cierre":           cierre,
                "apertura":         apertura,
                "hora":             _hora_12(cierre),
                "caballos":         _mapear_caballos_api(runners),
                "track_codigo":     _tc_api,
                # API free no informa tipos → el operador habilita todos
                "tipos_disponibles": ["Ganador", "Place", "Show", "Exacta",
                                      "Trifecta", "Superfecta", "Daily Double",
                                      "Pick 3", "Pick 4", "Pick 5", "Pick 6"],
            })

        hipodromos.append({
            "id":       hip_id,
            "nombre":   hip_data["nombre"],
            "ciudad":   hip_data["ciudad"],
            "carreras": carreras,
        })
        hip_id += 1

    return hipodromos if hipodromos else None


def _cargar_desde_api():
    """
    Intenta cargar hipódromos desde The Racing API.
    Devuelve (hipodromos, estado) donde estado es 'green'|'yellow'|'red'.
    """
    if not _REQUESTS_OK:
        return None, "red"
    try:
        resp = _requests.get(
            f"{_API_BASE}/racecards/free",
            auth=(_API_USER, _API_PASS),
            timeout=_API_TIMEOUT,
        )
        if resp.status_code == 200:
            data  = resp.json()
            hips  = _mapear_hipodromos_api(data)
            if hips and len(hips) > 0:
                # Verificar si todos tienen caballos
                total_c = sum(len(h["carreras"]) for h in hips)
                con_cab = sum(
                    1 for h in hips for c in h["carreras"] if c["caballos"]
                )
                estado = "green" if con_cab == total_c else "yellow"
                return hips, estado
            return None, "yellow"
        return None, "red"
    except Exception:
        return None, "red"


def _cargar_desde_db():
    """
    Carga hipódromos, carreras y caballos desde la base de datos del scraper.
    Devuelve (hipodromos, estado) con el mismo formato que _cargar_desde_api(),
    o (None, 'red') si no hay datos utilizables.
    """
    _MERCADO_A_TIPO = {
        "win":          "Ganador",
        "place":        "Place",
        "show":         "Show",
        "exacta":       "Exacta",
        "trifecta":     "Trifecta",
        "superfecta":   "Superfecta",
        "daily_double": "Daily Double",
        "pick3":        "Pick 3",
        "pick4":        "Pick 4",
        "pick5":        "Pick 5",
        "pick6":        "Pick 6",
    }
    _BASE_TIPOS = ["Ganador", "Place", "Show", "Exacta", "Trifecta", "Superfecta"]
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.row_factory = sqlite3.Row
        hoy = datetime.now().strftime("%Y-%m-%d")

        # Verificar que existen las tablas del scraper
        tablas = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        if not {"hipodromos", "carreras", "participantes"}.issubset(tablas):
            conn.close()
            return None, "red"

        # Cargar hipódromos con carreras de hoy
        hips_rows = conn.execute(
            "SELECT id, codigo, nombre, pais FROM hipodromos ORDER BY nombre"
        ).fetchall()

        hipodromos = []
        carrera_id_global = 90000   # rango separado del demo para evitar colisiones
        hip_id_global     = 90

        # Nota: el scraper ya convierte las horas a la zona horaria local del sistema
        # antes de guardarlas en DB (formato HH:MM en 24h).
        # Si la hora en DB está en formato 12h con AM/PM (datos antiguos),
        # se aplica el offset de la pista como fallback.
        _en_verano = 3 <= datetime.now().month <= 11
        _et_h = -1 if _en_verano else 0   # Eastern vs Colombia (UTC-5)
        _ct_h = 0                          # Central = Colombia en verano
        _mt_h = +1 if _en_verano else +2  # Mountain
        _pt_h = +2 if _en_verano else +3  # Pacific
        _at_h = -1                         # AST (Puerto Rico, sin DST)
        _tz_offset_h = {
            # Eastern
            "GP":_et_h,"BEL":_et_h,"SAR":_et_h,"AQU":_et_h,"LRL":_et_h,
            "PIM":_et_h,"TIM":_et_h,"DEL":_et_h,"MTH":_et_h,"PHA":_et_h,
            "PRX":_et_h,"PEN":_et_h,"PID":_et_h,"MNR":_et_h,"TDN":_et_h,
            "MVR":_et_h,"BTP":_et_h,"CT":_et_h,"CNL":_et_h,"YON":_et_h,
            "MED":_et_h,"FL":_et_h,"BUF":_et_h,"HAZ":_et_h,"DOV":_et_h,
            "HAR":_et_h,"STP":_et_h,"WHE":_et_h,"HIA":_et_h,"TAM":_et_h,
            "AJX":_et_h,"BAT":_et_h,"FAR":_et_h,"FER":_et_h,"PBI":_et_h,
            # Eastern (KY/OH/IN)
            "CD":_et_h,"KEE":_et_h,"KD":_et_h,"TRI":_et_h,"HOL":_et_h,"HOO":_et_h,"IND":_et_h,
            # Central
            "HAW":_ct_h,"FG":_ct_h,"EVD":_ct_h,"DED":_ct_h,
            "LAD":_ct_h,"LS":_ct_h,"SH":_ct_h,"RET":_ct_h,"OAK":_ct_h,
            "FMT":_ct_h,"PM":_ct_h,"PPO":_ct_h,
            "PRM":_ct_h,"CBY":_ct_h,"RP":_ct_h,"WRO":_ct_h,"GPW":_ct_h,
            "COL":_ct_h,"FON":_ct_h,"ATC":_ct_h,"RNA":_ct_h,
            # Eastern — nuevos tracks harness (todos America/New_York)
            "MMA":_et_h, "NFL":_et_h, "MEA":_et_h, "OCD":_et_h, "TGD":_et_h,
            # Central — tracks que faltaban (USTA harness + otros)
            "OGR":_ct_h,   # Oak Grove Racing, KY (America/Chicago)
            "ASD":_ct_h,   # Assiniboia Downs, MB (America/Winnipeg = CDT en verano)
            "OP":_ct_h,    # Oaklawn Park, AR (America/Chicago)
            "BAQ":_ct_h,   # (America/Chicago según config)
            # Puerto Rico (AST UTC-4, sin DST)
            "CMR":_at_h,
            # Mountain
            "TUP":_mt_h,"SUN":_mt_h,"ELP":_mt_h,"RUI":_mt_h,"ZIA":_mt_h,
            "ALB":_mt_h,"ARP":_mt_h,"AZD":_mt_h,"SDY":_mt_h,"SUNR":_mt_h,
            "NP":_mt_h,
            # Pacific
            "SA":_pt_h,"DMR":_pt_h,"GG":_pt_h,"LRC":_pt_h,"EMD":_pt_h,
            "PLR":_pt_h,"FRE":_pt_h,"FNO":_pt_h,"CAL":_pt_h,"SAC":_pt_h,
            "SR":_pt_h,
        }

        for hip in hips_rows:
            carreras_rows = conn.execute(
                """SELECT id, numero, hora, distancia, superficie
                     FROM carreras
                    WHERE id_hipodromo = ? AND fecha = ?
                    ORDER BY numero""",
                (hip["id"], hoy),
            ).fetchall()

            if not carreras_rows:
                continue

            carreras = []
            for car in carreras_rows:
                # Participantes — leer odds de DB si existen
                _cols_p = {r[1] for r in conn.execute("PRAGMA table_info(participantes)").fetchall()}
                _sel_odds = ", odds" if "odds" in _cols_p else ""
                parts = conn.execute(
                    f"""SELECT numero_caballo, nombre_caballo, jinete, retirado{_sel_odds}
                         FROM participantes
                        WHERE id_carrera = ?
                        ORDER BY CAST(numero_caballo AS INTEGER)""",
                    (car["id"],),
                ).fetchall()

                caballos = []
                for p in parts:
                    # Odds: usar el valor de DB si existe y no está vacío
                    odds_db = (p["odds"] if "odds" in _cols_p else None) or ""
                    odds_str = ""  # formato fraccionario para mostrar
                    odds_val = None
                    try:
                        if odds_db:
                            norm = odds_db.replace("-", "/")
                            fracs = norm.split("/")
                            if len(fracs) == 2 and float(fracs[1]) != 0:
                                # Fraccionario: "9/5" → float 2.8, str "9/5"
                                odds_val = float(fracs[0]) / float(fracs[1])
                                odds_str = norm
                            else:
                                odds_val = float(fracs[0])
                                odds_str = f"{int(odds_val)}/1" if odds_val == int(odds_val) else norm
                    except Exception:
                        odds_val = None
                    if odds_val is None:
                        odds_val = round(random.uniform(2.0, 15.0), 1)
                        odds_str = f"{int(odds_val)}/1" if odds_val == int(odds_val) else str(odds_val)
                    cab = {
                        "num":      int(p["numero_caballo"]) if str(p["numero_caballo"]).isdigit() else 0,
                        "nombre":   p["nombre_caballo"] or "",
                        "odds":     odds_val,
                        "odds_str": odds_str,
                        "pool":     100,
                    }
                    if p["retirado"]:
                        cab["retirado"] = True
                    caballos.append(cab)

                # Hora → datetime
                # El scraper ya convierte a hora local del sistema (COT) usando
                # zoneinfo antes de guardar en DB. Las horas en formato HH:MM
                # (24h) ya están en hora Colombia → NO aplicar offset adicional.
                # Solo aplicar offset si la hora está en formato 12h (AM/PM),
                # lo que indica datos muy antiguos sin conversión de TZ.
                hora_str = car["hora"] or "12:00"
                import re as _re
                _ya_local = bool(_re.match(r'^\d{1,2}:\d{2}$', hora_str.strip()))
                try:
                    cierre = datetime.strptime(
                        f"{hoy} {hora_str}", "%Y-%m-%d %I:%M %p"
                    )
                except ValueError:
                    try:
                        cierre = datetime.strptime(
                            f"{hoy} {hora_str}", "%Y-%m-%d %H:%M"
                        )
                    except ValueError:
                        cierre = datetime.now() + timedelta(hours=1)
                        _ya_local = True

                # Solo aplicar offset si la hora venía en formato 12h (AM/PM).
                if not _ya_local:
                    offset_h = _tz_offset_h.get(hip["codigo"], _et_h)
                    cierre = cierre + timedelta(hours=offset_h)

                apertura = cierre - timedelta(minutes=5)

                # Tipos disponibles desde mercados
                m_row = None
                if "mercados" in tablas:
                    m_row = conn.execute(
                        """SELECT win,place,show,exacta,trifecta,superfecta,
                                  daily_double,pick3,pick4,pick5,pick6
                             FROM mercados WHERE id_carrera=?""",
                        (car["id"],),
                    ).fetchone()
                if m_row:
                    _cols_m = m_row.keys() if hasattr(m_row, "keys") else []
                    _total_carreras = len(carreras_rows)
                    _num_car = car["numero"]
                    _MULTI_MINIMO = {
                        "daily_double": 2, "pick3": 3, "pick4": 4, "pick5": 5, "pick6": 6,
                    }
                    tipos = []
                    for k in _MERCADO_A_TIPO:
                        if k not in _cols_m or not m_row[k]:
                            continue
                        min_rest = _MULTI_MINIMO.get(k, 1)
                        if (_total_carreras - _num_car + 1) < min_rest:
                            continue
                        tipos.append(_MERCADO_A_TIPO[k])
                    if not tipos:
                        tipos = _BASE_TIPOS[:]
                else:
                    tipos = _BASE_TIPOS[:]

                carrera_id_global += 1
                distancia = car["distancia"] or "–"
                superficie = car["superficie"] or ""
                nombre_carrera = f"Carrera {car['numero']}" + (
                    f" · {superficie}" if superficie else ""
                )

                carreras.append({
                    "id":               carrera_id_global,
                    "db_carrera_id":    car["id"],
                    "numero":           car["numero"],
                    "nombre":           nombre_carrera,
                    "distancia":        distancia,
                    "cierre":           cierre,
                    "apertura":         apertura,
                    "hora":             _hora_12(cierre),
                    "caballos":         caballos,
                    "tipos_disponibles": tipos,
                    "track_codigo":     hip["codigo"],
                })

            if not carreras:
                continue

            hip_id_global += 1
            hipodromos.append({
                "id":       hip_id_global,
                "codigo":   hip["codigo"],
                "nombre":   hip["nombre"],
                "ciudad":   f"{hip['nombre']}, {hip['pais']}",
                "carreras": carreras,
            })

        conn.close()

        if not hipodromos:
            return None, "red"

        # Ordenar: 1) por hora de primera carrera, 2) alfabético por nombre
        hipodromos.sort(key=lambda h: (
            h["carreras"][0]["hora"] if h.get("carreras") else "99:99",
            h["nombre"]
        ))

        total_c   = sum(len(h["carreras"]) for h in hipodromos)
        con_cab   = sum(1 for h in hipodromos for c in h["carreras"] if c["caballos"])
        estado    = "green" if con_cab == total_c else "yellow"
        return hipodromos, estado

    except Exception:
        return None, "red"


HIPODROMOS          = []   # se llena SOLO desde TVG (sin datos demo)
TIPOS_APUESTA       = ["Ganador", "Place", "Show", "Exacta", "Trifecta", "Superfecta",
                       "Daily Double", "Pick 3", "Pick 4", "Pick 5", "Pick 6"]
CABALLOS_REQUERIDOS = {"Ganador": 1, "Place": 1, "Show": 1,
                        "Exacta": 2, "Trifecta": 3, "Superfecta": 4,
                        "Daily Double": 1, "Pick 3": 1, "Pick 4": 1, "Pick 5": 1, "Pick 6": 1}
MONTO_MINIMO        = 1000

# ── Monedas soportadas ────────────────────────────────────────────────────────
# 'unidad' = base de la apuesta para el incentivo (1000 en monedas "grandes"
# tipo peso, 1 en dólar/euro/bolívar). El símbolo y separador de miles son de
# presentación. La lógica de dividendos/cobro es la MISMA en cualquier moneda
# (los dividendos son multiplicadores; la moneda solo cambia cómo se muestra).
MONEDAS = {
    "COP": {"nombre": "Peso colombiano (COP)", "simbolo": "$",   "sep": ".", "unidad": 1000},
    "CLP": {"nombre": "Peso chileno (CLP)",    "simbolo": "$",   "sep": ".", "unidad": 1000},
    "USD": {"nombre": "Dólar (USD)",           "simbolo": "US$", "sep": ",", "unidad": 1},
    "EUR": {"nombre": "Euro (EUR)",            "simbolo": "€",   "sep": ".", "unidad": 1},
    "VES": {"nombre": "Bolívar (VES)",         "simbolo": "Bs ", "sep": ".", "unidad": 1},
}
# ── MONEDA FIJA POR BUILD ──────────────────────────────────────────────────
# La moneda ya NO se elige en la app: es fija por versión/país. Para hacer una
# versión de otro país, cambia SOLO esta constante y vuelve a compilar.
# Valores válidos: "COP", "CLP", "USD", "EUR", "VES".
MONEDA_BUILD = "COP"

_MONEDA = MONEDA_BUILD if MONEDA_BUILD in MONEDAS else "COP"


def _aplicar_moneda(cfg: dict):
    """La moneda es FIJA por build (MONEDA_BUILD); la config del dueño ya NO la cambia.
    Se mantiene la firma por compatibilidad con quien la llamaba."""
    global _MONEDA
    _MONEDA = MONEDA_BUILD if MONEDA_BUILD in MONEDAS else "COP"


def moneda_actual() -> dict:
    return MONEDAS.get(_MONEDA, MONEDAS["COP"])


def _formato_miles(valor):
    sep = MONEDAS.get(_MONEDA, MONEDAS["COP"])["sep"]
    return f"{int(round(valor)):,}".replace(",", sep)

def formato_monto(valor):
    m = MONEDAS.get(_MONEDA, MONEDAS["COP"])
    return m["simbolo"] + _formato_miles(valor)

formato_mono = formato_monto   # alias usado en reportes de vendedor

def _wire_miles_vivo(var, entry):
    """Da formato de miles en vivo (ej. 50.000) a un StringVar numérico mientras se escribe."""
    def _on_change(*_a):
        txt = var.get()
        dig = "".join(c for c in txt if c.isdigit())
        formateado = _formato_miles(int(dig)) if dig else ""
        if formateado != txt:
            pos = entry.index(tk.INSERT)
            dist = len(txt) - pos
            var.set(formateado)
            entry.icursor(max(0, len(formateado) - dist))
    var.trace_add("write", _on_change)


_TVG_GQL    = "https://api.tvg.com/cosmo/v1/graphql"
_TVG_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# Headers completos de navegador real. Sin User-Agent, el WAF (CloudFront) de
# TVG detecta el request como bot y responde 403/404 → el overlay en vivo nunca
# se aplica y todo se queda con datos viejos del DB. Imitar a Chrome evita eso.
_TVG_HDR    = {
    "Content-Type":      "application/json",
    "Accept":            "application/json",
    "User-Agent":        _TVG_UA,
    "Origin":            "https://www.tvg.com",
    "Referer":           "https://www.tvg.com/",
    "Accept-Language":   "en-US,en;q=0.9",
    "sec-ch-ua":         '"Chromium";v="126", "Google Chrome";v="126", "Not.A/Brand";v="24"',
    "sec-ch-ua-mobile":  "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest":    "empty",
    "sec-fetch-mode":    "cors",
    "sec-fetch-site":    "same-site",
}
_TVG_STATUS_Q = """
query {
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number
    mtp
    postTime
    status { code }
    track { code }
    wagerTypes { type { code } }
    results {
      runners { runnerNumber runnerName finishPosition winPayoff placePayoff showPayoff }
      payoffs { wagerAmount wagerType { code } selections { payoutAmount selection } }
    }
    bettingInterests {
      biNumber
      currentOdds { numerator denominator }
      runners { scratched }
    }
  }
}
"""
# TVG usa sus propios códigos que difieren de los nuestros.
# Este mapa traduce código TVG → código nuestro (en DB/config).
_TVG_A_NUESTRO: dict[str, str] = {
    "PHI": "PRX",   # Parx Racing
    "FP":  "FMT",   # Fairmount Park
    "ASN": "ASD",   # Assiniboia Downs
    "IJN": "IND",   # Horseshoe Indianapolis (antes Indiana Grand)
    "GEO": "GEO",   # Georgian Downs
    "MR":  "MNT",   # Monticello Raceway
    "OGM": "OGR",   # Oak Grove Racing
    "PRC": "PGR",   # Plainridge Park
    "RUN": "RNA",   # Running Aces
    "SCD": "SCI",   # Scioto Downs
    "STG": "SGH",   # Saratoga Harness
    "MMA": "MMA",   # The Meadows, PA
    "NFL": "NFL",   # Northfield Park, OH
    "OCD": "OCD",   # Ocean Downs, MD
    "TGD": "TGD",   # Tioga Downs, NY
    "MEA": "MEA",   # Meadowlands, NJ
    "M":   "MEA",   # alias TVG Meadowlands
    "DED": "DED",   # Delta Downs
    "HOO": "HOO",   # Hoosier Park
    "WBS": "WBS",   # Woodbine Standardbred (Mohawk Park)
    "YON": "YON",   # Yonkers Raceway
    "CHT": "CT",    # Charles Town Races (TVG=CHT, nosotros=CT)
    "RD":  "BTP",   # Belterra Park (TVG=RD, nosotros=BTP)
    "CHS": "CHS",   # Harrah's Philadelphia
}
# track_code -> set de números de carrera que TVG marcó como cerradas (SK/RO)
_tvg_cerradas: dict[str, set] = {}
# track_code -> set de números de carrera que TVG marcó SK (gate abierto, carrera corriendo)
_tvg_corriendo: dict[str, set] = {}
# (track_code, numero) -> (mtp_segundos, timestamp_recepcion) según TVG
_tvg_mtp: dict[tuple, tuple] = {}
_tvg_lock = threading.Lock()
# Monitoreo de disponibilidad TVG
_tvg_ultimo_ok: float = 0.0          # timestamp del último poll exitoso
_tvg_inicio:    float = 0.0          # cuando arrancó el poll loop
_TVG_CAIDO_TRAS_SEG: int = 60        # si no hay respuesta en 60s, TVG se considera caído


def _tvg_esta_caido() -> bool:
    """True si TVG no ha respondido exitosamente en los últimos 60 segundos."""
    import time as _t
    ahora = _t.monotonic()
    if _tvg_ultimo_ok > 0:
        return (ahora - _tvg_ultimo_ok) > _TVG_CAIDO_TRAS_SEG
    # Nunca conectó — se considera caído después de 30s desde el inicio del loop
    if _tvg_inicio > 0:
        return (ahora - _tvg_inicio) > 30
    return False


def _prepoblar_cerradas_db():
    """Pre-pobla _tvg_cerradas con carreras que ya tienen resultado en DB."""
    try:
        _conn = sqlite3.connect(DB_PATH, timeout=15)
        rows = _conn.execute("""
            SELECT h.codigo, c.numero
              FROM pagos_carrera p
              JOIN carreras c ON c.id = p.id_carrera
              JOIN hipodromos h ON h.id = c.id_hipodromo
             WHERE p.ganador_num != '' AND c.fecha = date('now')
        """).fetchall()
        _conn.close()
        with _tvg_lock:
            for codigo, numero in rows:
                _tvg_cerradas.setdefault(codigo, set()).add(numero)
    except Exception:
        pass


def _actualizar_odds_tvg(races: list):
    """
    Actualiza los odds en vivo de los caballos en HIPODROMOS (en memoria) con datos de TVG.
    Se llama cada 8s desde _tvg_poll_loop. Solo actualiza carreras ABIERTA (no RO/SK).
    """
    if not HIPODROMOS:
        return
    idx: dict[tuple, dict] = {}
    for h in HIPODROMOS:
        codigo = h.get("codigo", "")
        for c in h.get("carreras", []):
            idx[(codigo, int(c.get("numero", 0)))] = c
    for rc in races:
        st = (rc.get("status") or {}).get("code", "")
        if st in ("RO", "SK"):
            continue
        track_raw = (rc.get("track") or {}).get("code", "")
        track = _TVG_A_NUESTRO.get(track_raw, track_raw)
        num_car = rc.get("number")
        if not track or num_car is None:
            continue
        carrera = idx.get((track, int(num_car)))
        if not carrera:
            continue
        bis = rc.get("bettingInterests") or []
        if not bis:
            continue
        odds_map: dict[int, tuple] = {}
        scratched: set = set()
        for bi in bis:
            bi_num = bi.get("biNumber")
            if not bi_num:
                continue
            rn = (bi.get("runners") or [{}])[0]
            if rn.get("scratched"):
                scratched.add(int(bi_num))
                continue  # caballo retirado: no tiene odds válidos
            cur = bi.get("currentOdds") or {}
            n = cur.get("numerator")
            d = cur.get("denominator")
            if n is not None:
                denom = d if (d and d != 0) else 1
                odds_val = round(n / denom, 2)
                odds_str = f"{n}/{denom}" if denom != 1 else f"{n}/1"
                odds_map[int(bi_num)] = (odds_val, odds_str)
        for cab in carrera.get("caballos", []):
            cab_num = cab.get("num")
            if cab_num in scratched:
                cab["retirado"] = True
            elif cab_num in odds_map:
                cab["odds"], cab["odds_str"] = odds_map[cab_num]


# ── Tipos de apuesta desde TVG ────────────────────────────────────────────────
# Orden canónico en que el programa muestra los tipos.
_TVG_TIPOS_ORDER = ["Ganador", "Place", "Show", "Exacta", "Trifecta",
                    "Superfecta", "Daily Double", "Pick 3", "Pick 4",
                    "Pick 5", "Pick 6"]


def _tvg_code_a_tipo(code: str):
    """Traduce un código de wagerType de TVG al nombre de tipo del programa.
    Devuelve None para apuestas que el programa no ofrece (Super Hi-5, combos WP/WS…)."""
    if code == "WN":
        return "Ganador"
    if code == "PL":
        return "Place"
    if code == "SH":            # SH = Show (SH5 = Super Hi-5, se ignora abajo)
        return "Show"
    if code.startswith("EX"):
        return "Exacta"
    if code.startswith("TR"):
        return "Trifecta"
    if code.startswith("SU"):
        return "Superfecta"
    if code in ("DBL", "DB"):
        return "Daily Double"
    if code in ("P3", "P4", "P5", "P6"):
        return "Pick " + code[1]
    return None


def _aplicar_wagertypes_tvg(races: list):
    """
    Fija los tipos de apuesta disponibles de cada carrera según lo que TVG
    ofrece realmente para esa carrera (antes salían de la tabla mercados de la
    DB, que era genérica/incorrecta). Cada carrera tiene sus propias exóticas.
    """
    if not HIPODROMOS:
        return
    idx: dict[tuple, dict] = {}
    for h in HIPODROMOS:
        codigo = h.get("codigo", "")
        for c in h.get("carreras", []):
            idx[(codigo, int(c.get("numero", 0)))] = c
    for rc in races:
        wts = rc.get("wagerTypes")
        if not wts:
            continue
        track_raw = (rc.get("track") or {}).get("code", "")
        track = _TVG_A_NUESTRO.get(track_raw, track_raw)
        num_car = rc.get("number")
        if not track or num_car is None:
            continue
        carrera = idx.get((track, int(num_car)))
        if not carrera:
            continue
        disponibles: set = set()
        for w in wts:
            t = _tvg_code_a_tipo((w.get("type") or {}).get("code", ""))
            if t:
                disponibles.add(t)
        if disponibles:
            carrera["tipos_disponibles"] = [t for t in _TVG_TIPOS_ORDER
                                            if t in disponibles]


def _aplicar_resultados_tvg(races: list):
    """Guarda el orden de llegada (1°, 2°, 3°, 4°…) de cada carrera terminada,
    tomándolo directo de TVG, para mostrarlo en la columna ESTADO. Funciona para
    todas las pistas del feed, sin depender de la DB."""
    if not HIPODROMOS:
        return
    idx: dict[tuple, dict] = {}
    for h in HIPODROMOS:
        codigo = h.get("codigo", "")
        for c in h.get("carreras", []):
            idx[(codigo, int(c.get("numero", 0)))] = c
    for rc in races:
        runners = (rc.get("results") or {}).get("runners") or []
        if not runners:
            continue
        track_raw = (rc.get("track") or {}).get("code", "")
        track = _TVG_A_NUESTRO.get(track_raw, track_raw)
        num_car = rc.get("number")
        if not track or num_car is None:
            continue
        carrera = idx.get((track, int(num_car)))
        if not carrera:
            continue
        pos: dict[str, str] = {}
        detalle = []
        for r in runners:
            fp = r.get("finishPosition")
            rn = r.get("runnerNumber")
            if fp and rn is not None:
                pos[str(rn)] = f"{int(fp)}°"
                detalle.append({
                    "pos":    int(fp),
                    "num":    str(rn),
                    "nombre": r.get("runnerName") or f"#{rn}",
                    "win":    float(r.get("winPayoff") or 0),
                    "place":  float(r.get("placePayoff") or 0),
                    "show":   float(r.get("showPayoff") or 0),
                })
        if pos:
            carrera["_posiciones"] = pos
            detalle.sort(key=lambda x: x["pos"])
            carrera["_resultado"] = detalle
        # Dividendos de EXÓTICAS y PICKS en vivo (para resolver sin depender del
        # daemon). payoutAmount/wagerAmount = dividendo por $1. selection = combo
        # ganador (ej. "3-5"). Guardado por código de wagerType (EX/TR/SU/DB/P3…).
        payoffs = (rc.get("results") or {}).get("payoffs") or []
        if payoffs:
            pdict = {}
            for pay in payoffs:
                code = ((pay.get("wagerType") or {}).get("code") or "").upper()
                sels = pay.get("selections") or []
                if not code or not sels:
                    continue
                base = float(pay.get("wagerAmount") or 0) or 1.0
                s0 = sels[0]
                div = float(s0.get("payoutAmount") or 0) / base
                pdict[code] = {"sel": str(s0.get("selection") or ""), "div": div}
            if pdict:
                carrera["_payoffs"] = pdict


def _tvg_posttime_local(pt: str):
    """Convierte el postTime UTC de TVG ('2026-07-09T02:55:01Z') a datetime
    naive en la hora local del sistema. TVG es la fuente autoritativa de la
    hora real de salida de cada carrera."""
    if not pt:
        return None
    from datetime import timezone as _tz
    try:
        dt = datetime.strptime(pt, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_tz.utc)
        return dt.astimezone().replace(tzinfo=None)
    except Exception:
        return None


def _aplicar_posttime_tvg(races: list):
    """
    Sobrescribe la hora de cierre de cada carrera con el postTime real de TVG.
    Esto corrige de raíz el bug de zona horaria: en vez de confiar en la hora
    guardada en la DB (que venía mal convertida), la hora de salida la fija TVG.
    Marca la carrera con _tvg_hora=True para saber que su hora es autoritativa.
    """
    if not HIPODROMOS:
        return
    idx: dict[tuple, dict] = {}
    for h in HIPODROMOS:
        codigo = h.get("codigo", "")
        for c in h.get("carreras", []):
            idx[(codigo, int(c.get("numero", 0)))] = c
    for rc in races:
        loc = _tvg_posttime_local(rc.get("postTime"))
        if not loc:
            continue
        track_raw = (rc.get("track") or {}).get("code", "")
        track = _TVG_A_NUESTRO.get(track_raw, track_raw)
        num   = rc.get("number")
        if not track or num is None:
            continue
        carrera = idx.get((track, int(num)))
        if not carrera:
            continue
        carrera["cierre"]    = loc
        carrera["hora"]      = _hora_12(loc)
        carrera["apertura"]  = loc - timedelta(minutes=5)
        carrera["_tvg_hora"] = True


def _tvg_crear_sesion():
    """Crea una sesión HTTP que imita a Chrome real (huella TLS + headers) para
    que el WAF de TVG no la bloquee. Usa curl_cffi si está disponible (imita el
    JA3 de Chrome, lo que evade CloudFront), y si no, cae a requests normal.
    Devuelve (session, es_curl)."""
    import importlib
    try:
        _cc = importlib.import_module("curl_cffi.requests")
        session = _cc.Session(impersonate="chrome")
        session.headers.update(_TVG_HDR)
        return session, True
    except Exception:
        pass
    try:
        _req = importlib.import_module("requests")
        session = _req.Session()
        session.headers.update(_TVG_HDR)
        # Verificación TLS ACTIVADA por defecto (antes se desactivaba siempre acá,
        # lo que exponía la conexión a un MITM que falsificara resultados/odds de
        # TVG). curl_cffi de arriba nunca tuvo este problema. Si esta sesión de
        # respaldo topa con un error de certificado real, _tvg_warmup reintenta
        # SIN verificar como último recurso, para no romper la conexión.
        return session, False
    except Exception:
        return None, False


def _tvg_warmup(session, es_curl):
    """Visita www.tvg.com como un navegador para obtener las cookies de CloudFront.
    Sin este paso, el WAF puede rechazar las llamadas directas al GraphQL."""
    try:
        if es_curl:
            session.get("https://www.tvg.com/", timeout=20)
            return
        try:
            session.get("https://www.tvg.com/", timeout=20)
        except Exception as e:
            # Solo si el fallo es de verificación TLS (no cualquier error de red)
            # se desactiva la verificación, y únicamente para ESTA sesión de
            # respaldo — último recurso para no dejar la app sin datos de TVG por
            # un certificado que la biblioteca 'requests' no reconoce.
            if "SSL" in type(e).__name__.upper() or "CERTIFICATE" in str(e).upper():
                session.verify = False
                try:
                    import requests as _req
                    _req.packages.urllib3.disable_warnings(
                        _req.packages.urllib3.exceptions.InsecureRequestWarning)
                except Exception:
                    pass
                session.get("https://www.tvg.com/", timeout=20)
            else:
                raise
    except Exception:
        pass


def _tvg_respuesta_ok(r):
    """True solo si la respuesta es realmente JSON de TVG (no una página de
    bloqueo 403/404 del WAF disfrazada)."""
    try:
        if r.status_code != 200:
            return False
        txt = r.text.lstrip()
        return txt.startswith("{")
    except Exception:
        return False


def _tvg_lista_pistas():
    """[(codigo_nuestro, nombre)] de TODAS las pistas de TVG (incluidas las
    internacionales: Australia, Japón, UK, etc.). Consulta ligera solo de
    trackCode+trackName. Devuelve [] si TVG no responde."""
    try:
        session, es_curl = _tvg_crear_sesion()
        if session is None:
            return []
        _tvg_warmup(session, es_curl)
        q = '{ races(profile: "PORT-Generic", filter: {allRaceClasses: true}) { trackCode trackName } }'
        r = session.post(_TVG_GQL, json={"query": q}, timeout=20)
        if not _tvg_respuesta_ok(r):
            return []
        races = (r.json().get("data") or {}).get("races") or []
        vistos = {}
        for rc in races:
            tc  = rc.get("trackCode") or ""
            cod = _TVG_A_NUESTRO.get(tc, tc)
            if cod:
                vistos[cod] = rc.get("trackName") or cod
        return sorted(vistos.items(), key=lambda x: (x[1] or "").lower())
    except Exception:
        return []


def _tvg_poll_loop():
    """Hilo daemon: consulta TVG y actualiza estado/odds/horas en vivo.
    Detecta bloqueos del WAF (respuesta no-JSON) y reintenta con backoff en vez
    de quedarse callado con datos viejos."""
    import time as _time

    session, es_curl = _tvg_crear_sesion()
    if session is None:
        return
    _tvg_warmup(session, es_curl)

    global _tvg_inicio
    _tvg_inicio = _time.monotonic()

    _fallos = 0            # bloqueos consecutivos → backoff + re-warmup
    _INTERVALO = 12        # base de sondeo (s); el navegador real va más lento que 8s

    while True:
        try:
            r = session.post(_TVG_GQL, json={"query": _TVG_STATUS_Q}, timeout=20)
            if _tvg_respuesta_ok(r):
                _fallos = 0
                global _tvg_ultimo_ok
                _tvg_ultimo_ok = _time.monotonic()
                races = (r.json().get("data") or {}).get("races") or []

                cerradas: dict[str, set] = {}
                corriendo: dict[str, set] = {}
                for rc in races:
                    st    = (rc.get("status") or {}).get("code", "")
                    mtp   = rc.get("mtp")
                    track = (rc.get("track") or {}).get("code", "")
                    track = _TVG_A_NUESTRO.get(track, track)
                    num   = rc.get("number")
                    if not track or num is None:
                        continue
                    # Cerrar SOLO por estado real de TVG:
                    #   SK = la carrera arrancó (gate abierto)
                    #   RO = resultados oficiales
                    # mtp=0 NO cierra: una carrera "O/abierta" o "IC/próxima"
                    # puede tener mtp=0 (falta <1 min) y seguir aceptando apuestas
                    # hasta que arranque (SK). Cerrar por mtp cerraba de más.
                    if st in ("RO", "SK"):
                        cerradas.setdefault(track, set()).add(int(num))
                    if st == "SK":
                        corriendo.setdefault(track, set()).add(int(num))
                    if st in ("O", "IC") and mtp is not None and mtp > 0:
                        with _tvg_lock:
                            _tvg_mtp[(track, int(num))] = (int(mtp) * 60, _time.monotonic())

                # RECONSTRUIR el estado desde el feed ACTUAL (no acumular). El feed
                # trae todas las carreras del día, incluidas las terminadas (RO),
                # así que reemplazar es seguro y evita que queden marcadas como
                # cerradas carreras de un día anterior (mismo código+número).
                with _tvg_lock:
                    _tvg_cerradas.clear()
                    _tvg_cerradas.update(cerradas)
                    _tvg_corriendo.clear()
                    _tvg_corriendo.update(corriendo)
                    for track, nums in cerradas.items():
                        for n in nums:
                            _tvg_mtp.pop((track, n), None)

                try:
                    _actualizar_odds_tvg(races)
                except Exception:
                    pass
                try:
                    _aplicar_posttime_tvg(races)
                except Exception:
                    pass
                try:
                    _aplicar_wagertypes_tvg(races)
                except Exception:
                    pass
                try:
                    _aplicar_resultados_tvg(races)
                except Exception:
                    pass
            else:
                # Respuesta no-JSON → el WAF nos bloqueó. NO tocar los datos
                # (se quedan como estaban) pero contar el fallo para backoff.
                _fallos += 1
        except Exception:
            _fallos += 1

        # Backoff ante bloqueos: espera creciente y renueva cookies/sesión.
        if _fallos == 0:
            import random as _rnd
            _time.sleep(_INTERVALO + _rnd.uniform(0, 3))   # jitter para no parecer bot
        else:
            import random as _rnd
            # Un bloqueo del WAF suele ser TRANSITORIO y una sesión NUEVA con warm-up
            # (cookies frescas) lo pasa. La renovamos YA en el 1er fallo (y luego cada
            # 2) para recuperar en ~15-30s, NO en 2 min. Renovar una sesión legítima
            # no es "martillar" la API: es re-presentarse como un navegador nuevo, que
            # es justamente lo que evita quedarse bloqueado.
            if _fallos == 1 or _fallos % 2 == 0:
                try:
                    session, es_curl = _tvg_crear_sesion()
                    if session is not None:
                        _tvg_warmup(session, es_curl)
                except Exception:
                    pass
            # Tope BAJO (30s, antes 120s): mientras TVG se recupera, el daemon de
            # resultados (proceso aparte, otra huella de red) cubre la pantalla y el
            # cobro desde pagos_carrera. Así el bloqueo nunca deja un hueco de 2 min.
            espera = min(10 + 6 * min(_fallos, 3), 30) + _rnd.uniform(0, 3)
            _time.sleep(espera)


# Query de tarjeta completa: todo lo necesario para armar el programa del día
# directamente desde TVG (pistas, carreras, caballos, odds, horas, tipos).
_TVG_CARD_Q = """
query {
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number
    postTime
    distance
    trackCode
    trackName
    surface { name }
    status { code }
    wagerTypes { type { code } }
    bettingInterests {
      biNumber
      currentOdds { numerator denominator }
      morningLineOdds { numerator denominator }
      runners { horseName scratched }
    }
  }
}
"""


def _tvg_odds_val_str(od):
    """(numerator,denominator) de TVG → (valor_decimal, texto_fraccion)."""
    if not od:
        return None, ""
    n = od.get("numerator")
    d = od.get("denominator")
    if n is None:
        return None, ""
    denom = d if (d and d != 0) else 1
    try:
        return round(n / denom, 2), (f"{n}/{denom}" if denom != 1 else f"{n}/1")
    except Exception:
        return None, ""


def _cargar_desde_tvg():
    """Arma HIPODROMOS del día LEYENDO DIRECTO DE TVG (todas las pistas del feed,
    incluidas las internacionales). Las horas salen del postTime UTC de TVG
    convertido a local — sin ambigüedad AM/PM. Enlaza cada carrera con su fila
    de la DB (db_carrera_id) cuando existe, para conservar el cobro por resultados.
    Devuelve (hipodromos, estado_led) o (None, "red") si TVG no responde."""
    session, es_curl = _tvg_crear_sesion()
    if session is None:
        return None, "red"
    _tvg_warmup(session, es_curl)
    races = None
    for _int in range(3):
        try:
            r = session.post(_TVG_GQL, json={"query": _TVG_CARD_Q}, timeout=20)
            if _tvg_respuesta_ok(r):
                races = (r.json().get("data") or {}).get("races") or []
                break
        except Exception:
            pass
        import time as _t; _t.sleep(2)
    if not races:
        return None, "red"

    # Mapa (codigo_nuestro, numero) -> db_carrera_id para enlazar cobros
    db_ids: dict[tuple, int] = {}
    try:
        _c = sqlite3.connect(DB_PATH, timeout=15)
        for row in _c.execute(
            """SELECT h.codigo, c.numero, c.id
                 FROM carreras c JOIN hipodromos h ON h.id = c.id_hipodromo
                WHERE c.fecha = date('now')"""):
            db_ids[(row[0], int(row[1]))] = row[2]
        _c.close()
    except Exception:
        pass

    from collections import OrderedDict
    grupos: "OrderedDict[str, dict]" = OrderedDict()
    for rc in races:
        tvg_code = rc.get("trackCode") or ""
        codigo   = _TVG_A_NUESTRO.get(tvg_code, tvg_code)
        nombre   = rc.get("trackName") or codigo
        num_raw  = rc.get("number")
        if not codigo or num_raw is None:
            continue
        try:
            numero = int(num_raw)
        except Exception:
            continue

        cierre = _tvg_posttime_local(rc.get("postTime"))
        if cierre is None:
            cierre = datetime.now() + timedelta(minutes=30)

        # Caballos desde bettingInterests
        caballos = []
        for bi in (rc.get("bettingInterests") or []):
            bn = bi.get("biNumber")
            if bn is None:
                continue
            rn = (bi.get("runners") or [{}])[0]
            val, txt = _tvg_odds_val_str(bi.get("currentOdds"))
            if val is None:  # sin cotización actual → usar morning line
                val, txt = _tvg_odds_val_str(bi.get("morningLineOdds"))
            cab = {
                "num":      int(bn),
                "nombre":   rn.get("horseName") or f"#{bn}",
                "odds":     val if val is not None else 0.0,
                "odds_str": txt,
                "pool":     100,
            }
            if rn.get("scratched"):
                cab["retirado"] = True
            caballos.append(cab)
        caballos.sort(key=lambda c: c["num"])

        # Tipos de apuesta desde wagerTypes de TVG
        disponibles = set()
        for w in (rc.get("wagerTypes") or []):
            t = _tvg_code_a_tipo((w.get("type") or {}).get("code", ""))
            if t:
                disponibles.add(t)
        tipos = [t for t in _TVG_TIPOS_ORDER if t in disponibles] or \
                ["Ganador", "Place", "Show"]

        superficie = ((rc.get("surface") or {}).get("name") or "").strip()
        nombre_carrera = f"Carrera {numero}" + (f" · {superficie}" if superficie else "")

        car = {
            "db_carrera_id":     db_ids.get((codigo, numero)),
            "numero":            numero,
            "nombre":            nombre_carrera,
            "distancia":         rc.get("distance") or "–",
            "cierre":            cierre,
            "apertura":          cierre - timedelta(minutes=5),
            "hora":              _hora_12(cierre),
            "caballos":          caballos,
            "tipos_disponibles": tipos,
            "track_codigo":      codigo,
            "_tvg_hora":         True,   # hora viene de TVG: no cerrar por reloj
        }
        g = grupos.get(codigo)
        if g is None:
            g = {"codigo": codigo, "nombre": nombre, "carreras": [], "_no_ro": 0}
            grupos[codigo] = g
        g["carreras"].append(car)
        # Contar carreras que aún NO tienen resultado (status != RO) para el orden
        if ((rc.get("status") or {}).get("code", "") != "RO"):
            g["_no_ro"] = g.get("_no_ro", 0) + 1

    if not grupos:
        return None, "red"

    # Ordenar hipódromos por HORARIO (datetime completo de su primera carrera, en
    # hora local del sistema) y, a igual horario, alfabéticamente. Usar el
    # datetime completo —no solo la hora— hace que una pista que arrancó ayer y
    # sigue corriendo quede en su lugar cronológico correcto, no mezclada con las
    # de hoy a la misma hora.
    def _clave_horario(item):
        _cod, g = item
        cs = [c["cierre"] for c in g["carreras"] if c.get("cierre")]
        primera = min(cs) if cs else datetime.max
        # Redondear al minuto: pistas a la misma hora quedan en orden alfabético
        primera = primera.replace(second=0, microsecond=0)
        # 1ª categoría: hipódromos con TODAS sus carreras terminadas van al fondo.
        todas_terminadas = 1 if g.get("_no_ro", 1) == 0 else 0
        return (todas_terminadas, primera, (g.get("nombre") or "").lower())

    hipodromos = []
    hid = 90
    cid = 90000
    for codigo, g in sorted(grupos.items(), key=_clave_horario):
        g["carreras"].sort(key=lambda c: c["numero"])
        for c in g["carreras"]:
            cid += 1
            c["id"] = cid
        hid += 1
        hipodromos.append({
            "id":       hid,
            "codigo":   codigo,
            "nombre":   g["nombre"],
            "ciudad":   g["nombre"],
            "carreras": g["carreras"],
        })
    return hipodromos, "green"


_tvg_poll_activo = False


def _iniciar_tvg_poll():
    # NO pre-poblar desde la DB: puede tener resultados mal fechados que marcarían
    # carreras futuras como terminadas. El estado sale solo del feed de TVG en vivo.
    # Idempotente: un solo hilo de poll por proceso (evita duplicar si cajero y
    # dueño arrancan en la misma instancia).
    global _tvg_poll_activo
    if _tvg_poll_activo:
        return
    _tvg_poll_activo = True
    t = threading.Thread(target=_tvg_poll_loop, daemon=True)
    t.start()


_PROCS_CACHE = {"t": 0.0, "txt": ""}
_PROCS_CACHE_SEG = 15      # una consulta cada 15 s alcanza para el watchdog
_PROCS_LOCK = threading.Lock()


def _listar_procesos_cmdline(max_edad=_PROCS_CACHE_SEG):
    """Devuelve líneas 'PID<TAB>CommandLine' de los procesos python(w) y cmd
    usando PowerShell. Reemplaza a wmic, que ya no existe en Windows 11 reciente.

    El resultado se CACHEA: levantar PowerShell tarda ~0,7 s en una máquina
    descansada y varios segundos en una cargada. El watchdog llamaba a esto tres
    veces seguidas (un daemon por vez) y cada llamada levantaba su propio
    PowerShell, así que el perfil del Dueño se trababa cada 20 segundos.
    Con `max_edad=0` se fuerza una consulta fresca (al matar procesos, por
    ejemplo, donde una lista vieja apuntaría a PIDs que ya no existen)."""
    import subprocess, time as _t
    with _PROCS_LOCK:
        if max_edad and _PROCS_CACHE["txt"] and (_t.time() - _PROCS_CACHE["t"]) < max_edad:
            return _PROCS_CACHE["txt"]
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' or "
          "Name='pythonw.exe' or Name='cmd.exe'\" | ForEach-Object "
          "{ \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        salida = subprocess.check_output(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            stderr=subprocess.DEVNULL, timeout=12, encoding="utf-8", errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # sin ventana
    except Exception:
        return ""
    with _PROCS_LOCK:
        _PROCS_CACHE["txt"] = salida
        _PROCS_CACHE["t"] = _t.time()
    return salida


def _matar_daemon_resultados():
    """Termina los cmd.exe de run_daemon.bat y los python de daemon_resultados.py."""
    import subprocess
    for line in _listar_procesos_cmdline(max_edad=0).splitlines():
        if "daemon_resultados" in line or "run_daemon.bat" in line:
            pid = line.split("\t", 1)[0].strip()
            if pid.isdigit():
                subprocess.call(["taskkill", "/PID", pid, "/F"],
                                stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _iniciar_daemon_resultados(forzar_reinicio: bool = False):
    """Arranca run_daemon.bat. Si forzar_reinicio=True, mata el proceso previo primero."""
    import subprocess

    bat = os.path.normpath(os.path.join(
        os.path.dirname(__file__),
        "..", "STScrap", "stabletrack_scraper", "run_daemon.bat"
    ))

    if not os.path.exists(bat):
        return

    import time as _t
    _STALE  = 90     # s sin heartbeat → el hilo de resultados se colgó
    _GRACIA = 120    # s de gracia de arranque (carga inicial de la DB puede tardar)
    if forzar_reinicio:
        _matar_daemon_resultados()
        _t.sleep(1.5)  # dar tiempo a que cierre limpio
    else:
        # Sin reinicio: verificar si ya hay un loop corriendo (sin wmic). Se busca
        # el .bat (proceso cmd PERSISTENTE del loop) además del python — el python
        # cicla cada 5s por el 'goto loop', así que detectar el .bat es lo fiable
        # y evita apilar múltiples loops que saturan la máquina.
        try:
            procs = _listar_procesos_cmdline()
            vivo = ("run_daemon.bat" in procs or "daemon_resultados.py" in procs)
        except Exception:
            vivo = False
        if vivo:
            # El proceso existe, pero ¿está PRODUCIENDO? Un hilo trabado en red sigue
            # "vivo". Si el heartbeat está rancio (y no estamos en la gracia de
            # arranque), está COLGADO → matar y relanzar limpio.
            try:
                fresco = (_t.time() - os.path.getmtime(RESULTADOS_HB_PATH)) < _STALE
            except Exception:
                fresco = False
            arrancando = (_t.time() - _resultados_relaunch_ts) < _GRACIA
            if fresco or arrancando:
                return  # sano o recién arrancado
            _matar_daemon_resultados()
            _t.sleep(1.5)   # colgado → reiniciar

    try:
        subprocess.Popen(
            ["cmd", "/c", bat],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        globals()["_resultados_relaunch_ts"] = _t.time()
    except Exception:
        pass


def _iniciar_daemon_twinspires():
    """Arranca daemon_twinspires.py (cierre exacto). Usa el pythonw del venv
    porque necesita undetected-chromedriver. La ventana de Chrome sale fuera de
    pantalla. Si ya está corriendo, no lo relanza."""
    import subprocess

    script = os.path.normpath(os.path.join(
        os.path.dirname(__file__), "..", "STScrap", "daemon_twinspires.py"))
    py = os.path.normpath(os.path.join(
        os.path.dirname(__file__), ".venv", "Scripts", "pythonw.exe"))
    if not os.path.exists(script):
        return
    if not os.path.exists(py):
        py = "pythonw"
    # Guard anti-duplicados SIN wmic (wmic ya no existe en Windows 11 reciente).
    # El daemon escribe su PID en twinspires_daemon.lock; verificamos con tasklist
    # (que sí existe) si ese PID sigue vivo. Si vive, no relanzamos.
    lock = TS_LOCK_PATH
    import time as _t
    _STALE = 90       # s sin escribir twinspires_off.json → daemon colgado (Chrome trabado)
    _GRACIA = 150     # s de gracia tras (re)lanzar (arranque de Chrome + Cloudflare + 1er scrape)
    try:
        with open(lock, encoding="utf-8") as f:
            pid = f.read().strip()
        if pid.isdigit():
            out = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                stderr=subprocess.DEVNULL, timeout=6, encoding="utf-8", errors="ignore",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if pid in out:   # el proceso vive...
                # ...pero ¿está PRODUCIENDO datos frescos? Si vive y no escribe hace
                # rato, su Chrome se colgó → matarlo y relanzar. Con gracia de arranque
                # para no entrar en bucle de reinicios mientras Chrome levanta.
                try:
                    fresco = (_t.time() - os.path.getmtime(TS_OFF_PATH)) < _STALE
                except Exception:
                    fresco = False
                arrancando = (_t.time() - _ts_relaunch_ts) < _GRACIA
                if fresco or arrancando:
                    return   # sano, o todavía arrancando: no tocar
                try:   # colgado → matar el PID para relanzar limpio
                    subprocess.call(
                        ["taskkill", "/F", "/PID", pid],
                        stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, timeout=6,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    _t.sleep(1.0)
                except Exception:
                    pass
    except Exception:
        pass
    try:
        subprocess.Popen(
            [py, script],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        globals()["_ts_relaunch_ts"] = _t.time()
    except Exception:
        pass


def _iniciar_daemon_stake():
    """Arranca daemon_stake.py (cierre por Stake desde su propio Chrome oculto, en vez
    del userscript). SOLO se lanza si existe stake_url.txt (URL confirmada). Mismo patrón
    que TwinSpires: instancia única por lock/PID + reinicio si se cuelga (heartbeat rancio,
    con gracia de arranque). El Chrome del daemon es aislado; NO toca el Chrome personal."""
    import subprocess
    # Gate: sin URL confirmada, no lanzar (evita ventanas de Chrome en la página equivocada).
    if not os.path.exists(STAKE_URL_FILE):
        return
    script = os.path.normpath(os.path.join(
        os.path.dirname(__file__), "..", "STScrap", "daemon_stake.py"))
    py = os.path.normpath(os.path.join(
        os.path.dirname(__file__), ".venv", "Scripts", "pythonw.exe"))
    if not os.path.exists(script):
        return
    if not os.path.exists(py):
        py = "pythonw"
    import time as _t
    _STALE = 90       # s sin heartbeat → daemon colgado
    _GRACIA = 180     # s de gracia (Chrome + Cloudflare + posible login del primer arranque)
    try:
        with open(STAKE_LOCK_PATH, encoding="utf-8") as f:
            pid = f.read().strip()
        if pid.isdigit():
            out = subprocess.check_output(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                stderr=subprocess.DEVNULL, timeout=6, encoding="utf-8", errors="ignore",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if pid in out:   # el proceso vive...
                try:
                    fresco = (_t.time() - os.path.getmtime(STAKE_HB_PATH)) < _STALE
                except Exception:
                    fresco = False
                arrancando = (_t.time() - _stake_relaunch_ts) < _GRACIA
                if fresco or arrancando:
                    return   # sano o arrancando
                try:   # colgado → matar para relanzar
                    subprocess.call(
                        ["taskkill", "/F", "/PID", pid],
                        stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL, timeout=6,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    _t.sleep(1.0)
                except Exception:
                    pass
    except Exception:
        pass
    try:
        subprocess.Popen(
            [py, script],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        globals()["_stake_relaunch_ts"] = _t.time()
    except Exception:
        pass


# ── Aviso de caída de fuentes AL EQUIPO (superadmin, nadie más) ──────────────
# ÚNICO mecanismo de aviso por caída de TVG/TwinSpires/Stake — va SIEMPRE al
# grupo del equipo (soporte_tg_chat_id), NUNCA a un cliente. Una sola vez por
# caída — se resetea al recuperarse para volver a avisar si se cae de nuevo.
# Cross-proceso vía archivo compartido (puede detectarlo cualquier ventana
# abierta, Dueño o Cajero).
_CAIDAS_FUENTES_PATH = os.path.join(_DIR, "alertas_fuentes_caidas.json")
_caidas_lock = threading.Lock()
_caidas_check_inicio = 0.0


def _equipo_tg_cfg():
    """(token, chat_id) del bot/grupo del EQUIPO, configurado por el superadmin
    y compartido vía DB (negocio_config del cliente 0)."""
    tok = neg_get(0, "soporte_tg_token", None) or _cargar_config().get("soporte_tg_token")
    chat = neg_get(0, "soporte_tg_chat_id", None) or _cargar_config().get("soporte_tg_chat_id")
    return (str(tok).strip() if tok else ""), (str(chat).strip() if chat else "")


def _equipo_tg_push(texto):
    """Manda un mensaje al grupo del EQUIPO. NUNCA a un cliente."""
    tok, chat = _equipo_tg_cfg()
    if not tok or not chat:
        return
    try:
        import urllib.request, urllib.parse
        data = urllib.parse.urlencode({"chat_id": chat, "text": texto}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=data)
        urllib.request.urlopen(req, timeout=10)
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════════════════
# RUTEO DE NOTIFICACIONES
# ══════════════════════════════════════════════════════════════════════════════
# Antes cada aviso decidía por su cuenta a dónde iba y todo terminaba en el mismo
# chat: soporte de los dueños, solicitudes, caídas de fuentes y hasta la operación
# diaria de cada cliente (anulaciones, cierres) mezclados. Ahora hay UN solo lugar
# que decide, con cuatro destinos posibles.
#
#   dueño     → su propio Telegram. Su operación es SUYA: si no conectó Telegram
#               el aviso se queda en su app, nunca cae en el chat del proveedor.
#   vendedor  → el vendedor de ESE cliente, y solo eventos comerciales.
#   acciones  → chat del equipo para cosas donde ALGUIEN tiene que hacer algo.
#   avisos    → chat del equipo para lo informativo (nadie tiene que actuar).

# evento: (dueño, vendedor, acciones, avisos)
# A dónde va cada evento. Los destinos se nombran para que se lea solo:
#
#   "dueno"      → el Telegram privado del cliente al que le pasó
#   "encargado"  → SOLO el responsable directo de ese cliente (su vendedor, o su
#                  admin si no tiene vendedor, o el superadmin si es directo suyo)
#   "acciones"   → chat del equipo para lo que alguien tiene que resolver
#   "avisos"     → chat del equipo para lo informativo
#
# El soporte y las solicitudes van al ENCARGADO y a nadie más: quien atiende a un
# cliente es el que lo tiene directamente, no el equipo entero.
RUTEO_NOTIFICACIONES = {
    "accion_cajero":       ("dueno",),
    "accion_dueno":        ("dueno",),
    "alerta_negocio":      ("dueno",),
    "solicitud_eliminar":  ("dueno", "encargado"),
    "solicitud_reset":     ("dueno", "encargado"),
    "soporte_escalado":    ("encargado",),
    "cobro_manana":        ("encargado",),
    "cliente_nuevo":       ("encargado", "acciones"),
    "pago_registrado":     ("encargado",),
    "entrega_declarada":   ("acciones",),
    "cliente_transferido": ("encargado", "acciones"),
    "cliente_deuda_alta":  ("encargado",),
    "cliente_estado":      ("encargado",),
    "fuente_caida":        ("avisos",),
    "sistema":             ("avisos",),
}


def _tg_enviar(chat_id, texto):
    """Envío crudo a un chat de Telegram con el bot del proveedor."""
    tok, _ = _equipo_tg_cfg()
    if not tok or not chat_id:
        return False
    try:
        import urllib.request, urllib.parse
        data = urllib.parse.urlencode({"chat_id": str(chat_id), "text": texto}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=data)
        urllib.request.urlopen(req, timeout=10)
        return True
    except Exception:
        return False


def _chat_acciones():
    """Chat del equipo para SOLICITUDES (alguien tiene que actuar). Si todavía no
    se configuró por separado, cae al chat único de siempre."""
    return (neg_get(0, "acciones_tg_chat_id", None)
            or neg_get(0, "soporte_tg_chat_id", None)
            or _cargar_config().get("soporte_tg_chat_id"))


def _chat_avisos():
    """Chat del equipo para lo INFORMATIVO (caídas de fuentes, etc.)."""
    return (neg_get(0, "avisos_tg_chat_id", None)
            or neg_get(0, "soporte_tg_chat_id", None)
            or _cargar_config().get("soporte_tg_chat_id"))


def vendedor_tg_chat(vendedor_id):
    """Telegram del vendedor, si lo conectó. Se guarda en la config global (cliente 0)
    para no tener que tocar el esquema de la tabla `vendedores`."""
    if not vendedor_id:
        return None
    return neg_get(0, f"vendedor_tg_{int(vendedor_id)}", None)


def set_vendedor_tg_chat(vendedor_id, chat_id):
    neg_set(0, f"vendedor_tg_{int(vendedor_id)}", str(chat_id) if chat_id else "")


def _vendedor_de_cliente(cliente_id):
    try:
        cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
        return (cli or {}).get("vendedor_id")
    except Exception:
        return None


def _nombre_negocio(cliente_id):
    cli = next((c for c in listar_clientes() if c["id"] == cliente_id), {}) or {}
    return cli.get("nombre_negocio") or cli.get("usuario") or f"cliente {cliente_id}"


def encargado_de_cliente(cliente_id, cli=None):
    """Quién responde por este cliente: el que se lo trajo, le cobra y lo atiende.

    La cadena es una sola y siempre termina en el superadmin:
        tiene vendedor  → ese vendedor
        si no, tiene admin → ese admin
        si no            → es cliente directo del superadmin

    Devuelve (tipo, id, nombre). El id es None para el superadmin."""
    if cli is None:
        cli = next((c for c in listar_clientes() if c["id"] == cliente_id), {}) or {}
    vid = cli.get("vendedor_id")
    if vid:
        return ("vendedor", vid, _nombre_vendedor(vid))
    aid = cli.get("admin_id")
    if aid:
        return ("admin", aid, _nombre_vendedor(aid))
    return ("superadmin", None, "Superadmin")


def chat_encargado(cliente_id, cli=None):
    """Telegram del responsable directo. Vendedores y admins viven en la misma
    tabla, así que el chat se busca igual para los dos."""
    tipo, eid, _ = encargado_de_cliente(cliente_id, cli)
    if tipo == "superadmin":
        return _chat_acciones()
    return vendedor_tg_chat(eid)


def notificar_evento(evento, texto, cliente_id=None, detalle=""):
    """Punto ÚNICO de salida de notificaciones. Decide a quién le toca según
    RUTEO_NOTIFICACIONES y manda solo a esos destinos."""
    destinos = RUTEO_NOTIFICACIONES.get(evento, ("avisos",))
    cuerpo = texto if not detalle else f"{texto}" + chr(10) + f"{detalle}"
    etiqueta = (f"{_nombre_negocio(cliente_id)} (cliente {cliente_id})" + chr(10)) if cliente_id else ""

    if "dueno" in destinos and cliente_id:
        # SIN respaldo al chat del equipo: la operación del cliente es del cliente.
        chat = neg_get(cliente_id, "alertas_tg_chat_id", None)
        if chat:
            _tg_enviar(chat, "🔔 " + cuerpo)

    if "encargado" in destinos and cliente_id:
        chat_e = chat_encargado(cliente_id)
        if chat_e:
            _tg_enviar(chat_e, "🤝 " + etiqueta + cuerpo)

    if "acciones" in destinos:
        _tg_enviar(_chat_acciones(), "📌 " + etiqueta + cuerpo)

    if "avisos" in destinos:
        _tg_enviar(_chat_avisos(), "📡 " + etiqueta + cuerpo)


def notificar_evento_async(evento, texto, cliente_id=None, detalle=""):
    """Igual que notificar_evento pero sin bloquear la interfaz."""
    threading.Thread(target=notificar_evento,
                     args=(evento, texto, cliente_id, detalle), daemon=True).start()


def _leer_estado_caidas() -> dict:
    try:
        with open(_CAIDAS_FUENTES_PATH, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _chequear_caidas_fuentes():
    """Revisa TVG/TwinSpires/Stake y avisa al grupo del EQUIPO si alguna se cae,
    una sola vez por caída. Se llama desde el watchdog de Dueño y Cajero."""
    global _caidas_check_inicio
    ahora = _time_mod.time()
    if _caidas_check_inicio == 0.0:
        _caidas_check_inicio = ahora
    en_gracia = (ahora - _caidas_check_inicio) < 180   # 3 min tras abrir esta ventana

    fuentes = {}
    try:
        fuentes["tvg"] = bool(callable(_tvg_esta_caido) and _tvg_esta_caido())
    except Exception:
        fuentes["tvg"] = False
    if not en_gracia:
        try:
            fuentes["twinspires"] = (ahora - os.path.getmtime(TS_OFF_PATH)) > 90
        except Exception:
            fuentes["twinspires"] = True
        # Stake NO tiene aviso automático por Telegram (a propósito): su señal
        # depende de que alguien tenga Stake.com abierto en el navegador con el
        # userscript — no es un daemon autónomo como TwinSpires, así que "sin
        # señal hace rato" es NORMAL casi todo el tiempo con esta arquitectura y
        # generaría avisos falsos constantes. Se resolverá cuando el VPS tenga
        # su propio daemon autónomo de Stake. Mientras tanto, el estado de Stake
        # se puede revisar manualmente en "Salud de conexión" (superadmin), que
        # sí usa la señal real (_stake_ultima_senal_hace/_stake_receptor_vivo).

    nombres = {"tvg": "TVG", "twinspires": "TwinSpires", "stake": "Stake"}
    avisos = []
    with _caidas_lock:
        estado = _leer_estado_caidas()
        cambios = False
        for k, caido in fuentes.items():
            prev = estado.get(k, {})
            if caido and not prev.get("avisado"):
                avisos.append(nombres[k])
                estado[k] = {"avisado": True}
                cambios = True
            elif not caido and prev.get("avisado"):
                estado[k] = {"avisado": False}
                cambios = True
        if cambios:
            try:
                tmp = _CAIDAS_FUENTES_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(estado, f)
                os.replace(tmp, _CAIDAS_FUENTES_PATH)
            except Exception:
                pass
    if avisos:
        # Informativo: va al chat de AVISOS, no al de solicitudes.
        notificar_evento_async("fuente_caida", "🚨 Fuente caída: " + ", ".join(avisos),
                               None, "Revisa la conexión o reinicia el daemon correspondiente.")


def _cliente_tg_push(cliente_id, texto):
    """Empuja un mensaje al chat PRIVADO de Telegram de ESE cliente.

    Versión a nivel de módulo de DueñoApp._alerta_tg_push, para poder usarla desde
    chequeos automáticos y desde el servidor móvil, que no tienen una instancia de
    la GUI. Se le deja el alias `_alerta_tg_push` abajo porque desde afuera se la
    busca con ese nombre.
    """
    # SIN respaldo al chat del equipo: si el dueño no conectó su Telegram, el aviso
    # se queda en su app. Antes caía en el chat del proveedor, y eso volcaba ahí la
    # operación diaria de cada cliente (anulaciones, cierres, cambios de ajustes):
    # ruido para el equipo y, peor, datos del cliente donde no correspondían.
    chat = neg_get(cliente_id, "alertas_tg_chat_id", None)
    if not chat:
        return
    _tg_enviar(chat, "🔔 " + texto)


# Alias: el servidor móvil la llama como core._alerta_tg_push (el mismo nombre que
# el método de DueñoApp). Sin esto, cada alerta desde el teléfono reventaba con
# AttributeError — y como los envíos van en un hilo aparte, fallaba en silencio.
_alerta_tg_push = _cliente_tg_push


def _chequear_min_caballos(cliente_id):
    """Suspende automáticamente (alcance GLOBAL: todos los locales del cliente,
    reembolso total vía el mecanismo de suspensión ya existente) cualquier
    carrera abierta cuyo número de caballos ACTIVOS (sin contar retirados) sea
    igual o menor al mínimo que fijó el dueño en Configuración. Se revisa en
    cada tick: si una carrera arranca con más caballos y va perdiendo
    corredores por retiro, se suspende apenas cruza el umbral. 0 = desactivado
    (comportamiento de siempre)."""
    try:
        minimo = int(neg_get(cliente_id, "min_caballos_suspender", 0) or 0)
    except Exception:
        minimo = 0
    if minimo <= 0 or not HIPODROMOS:
        return
    for h in HIPODROMOS:
        nombre = h.get("nombre", "")
        codigo = h.get("codigo", "")
        for c in h.get("carreras", []):
            if estado_carrera(c) != "open":
                continue
            activos = sum(1 for cab in c.get("caballos", []) if not cab.get("retirado"))
            if activos <= 0 or activos > minimo:
                continue
            numero = c.get("numero")
            if _carrera_suspendida(codigo, numero):
                continue   # ya suspendida (evita reintento/aviso repetido)
            _stake_suspender(nombre, numero)
            texto = (f"🐎 Carrera suspendida automáticamente: {nombre} #{numero} quedó con "
                     f"{activos} caballo(s) en pista (tu mínimo configurado es {minimo}). "
                     f"Se reembolsan los tickets de esa carrera.")
            threading.Thread(target=_cliente_tg_push, args=(cliente_id, texto), daemon=True).start()


def _chequear_tickets_vencidos(cliente_id):
    """Cierra automáticamente los tickets GANADORES que nadie fue a cobrar dentro
    del plazo de cobro (`horas_cobro`, Configuración → Ajustes del sistema — 24h
    por defecto). Pasan a un estado propio 'vencido' (distinto de ganador/perdedor):
    el monto apostado ya quedó como ingreso de la caja desde que se emitió el
    ticket (nunca se sumó como "pagado", porque `cobrado` se quedó en 0), así que
    no hay que mover plata — solo dejar de mostrarlo como "pendiente de cobro"
    para siempre y liberar su PIN (la consulta de PINs libres ya excluye
    'vencido', igual que 'perdedor'). Se revisa en cada tick."""
    try:
        horas = int(_cargar_config().get("horas_cobro", 24) or 24)
    except Exception:
        horas = 24
    limite = (datetime.now() - timedelta(hours=horas)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute(
            "UPDATE tickets SET resultado='vencido' WHERE cliente_id=? AND anulado=0 "
            "AND cobrado=0 AND resultado='ganador' AND fecha < ?", (cliente_id, limite))
        conn.commit()
        conn.close()
    except Exception:
        pass


def _tvg_esta_cerrada(codigo_track: str, numero_carrera: int) -> bool:
    with _tvg_lock:
        return numero_carrera in _tvg_cerradas.get(codigo_track, set())


def _tvg_esta_corriendo(codigo_track: str, numero_carrera: int) -> bool:
    """True si TVG marcó SK (gate abierto, carrera en pista) pero aún no RO (resultados)."""
    with _tvg_lock:
        return numero_carrera in _tvg_corriendo.get(codigo_track, set())


# ── CIERRE EXACTO vía TwinSpires ──────────────────────────────────────────────
# El daemon TwinSpires escribe TS_OFF_PATH con el estado real del tote por carrera
# ("Off"/"Closed" = apuestas cerradas) en el segundo exacto, sin el atraso de TVG.
# La app lo lee aquí y lo usa como señal de cierre PRIORITARIA. Si el archivo está
# viejo o no hay coincidencia de pista, se cae al estado de TVG (SK/RO).
import time as _time_mod
_ts_estados: dict[str, dict] = {}     # {nombre_norm: {"num": "Off"|"Closed"|"Open"}}
_ts_cod2norm: dict[str, str] = {}     # {codigo_pista: nombre_norm}
_ts_file_ts  = 0.0                    # epoch interno del archivo TwinSpires (frescura)
_ts_file_mt  = 0.0                    # mtime del archivo TwinSpires ya cargado
_ts_file_ts_multi = 0.0               # epoch interno del archivo multi-fuente (frescura)
_ts_file_mt_multi = 0.0               # mtime del archivo multi-fuente ya cargado
_ts_ult_chk  = 0.0                    # última vez que revisamos (throttle)
_ts_hips_sig = None                   # firma de HIPODROMOS usada para armar _ts_cod2norm
_ts_off_desde_data: dict = {}         # {"pista_norm|num": epoch del PRIMER "Off" de TwinSpires}
_cierre_log: dict[str, dict] = {}     # {key: {fuente, tiempo, codigo, numero}}

# Alias para pistas cuyo nombre en TVG no casa por subcadena con el de TwinSpires
# (clave = nombre TVG normalizado, valor = clave TwinSpires normalizada).
_TS_ALIAS = {
    "losalamitosquarterhorse": "losalamitosqh",
}

# Mapeo de nombres de pista normalizados de fuentes multi (Racing Post / Oddschecker)
# a nuestros códigos de pista. Se usa al combinar multi_fuente_off.json en _ts_cargar().
_MULTI_A_NUESTRO: dict[str, str] = {
    "themeadows": "MEADOWS",
    "evangelinedowns": "EVD",
    "fairgrounds": "FG",
    "oaklawnpark": "OAK",
    "santaanita": "SA",
    "churchilldowns": "CD",
    "gulfstreampark": "GP",
    "tampabaydowns": "TB",
    "laurelpark": "LP",
    "pimlico": "PM",
    "toledomaumeedowns": "TM",
    "walnutgrove": "WG",
    "casinobeaumont": "CB",
    "deltadowns": "DD",
    "lonestarpark": "LS",
    "remingtonpark": "RP",
    "sunlandpark": "SP",
    "ziapark": "ZP",
    "centurymile": "CM",
    "colonialdowns": "CN",
    "presqueisledowns": "PI",
    "tiogadowns": "TD",
    "rosecroftraceway": "RC",
    "pennnational": "PN",
    "plainridgeracecourse": "PR",
    "flamborodowns": "FD",
    "kentuckydowns": "KD",
    "ballysdouglas": "BD",
    "fairassociationnevada": "FAN",
    "nevada": "FAN",
}


def _norm_pista(nombre: str) -> str:
    if not nombre:
        return ""
    s = nombre.lower()
    for a, b in (("á","a"),("é","e"),("í","i"),("ó","o"),("ú","u"),("ñ","n")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", s)


def _ts_cargar():
    """Relee twinspires_off.json y multi_fuente_off.json (throttle 1s).
    Combina ambos en _ts_estados para que _ts_esta_off() cubra pistas que
    TwinSpires no tiene pero sí detectaron Racing Post / Oddschecker.
    Si los datos tienen >30s, se descartan para caer al respaldo de TVG."""
    global _ts_estados, _ts_file_ts, _ts_file_mt, _ts_ult_chk, _ts_cod2norm, _ts_hips_sig, _ts_file_ts_multi, _ts_file_mt_multi
    now = _time_mod.monotonic()
    if now - _ts_ult_chk < 0.5:   # re-lee el archivo de TwinSpires hasta 2x/seg (mínimo retraso de cierre)
        return
    _ts_ult_chk = now
    hips_sig = tuple(sorted(h.get("id", "") for h in HIPODROMOS))
    
    def _leer_twinspires():
        global _ts_file_ts, _ts_file_mt, _ts_estados, _ts_off_desde_data
        try:
            mt = os.path.getmtime(TS_OFF_PATH)
        except OSError:
            _ts_estados = {}
            return False
        if mt == _ts_file_mt:
            return False
        _ts_file_mt = mt
        try:
            with open(TS_OFF_PATH, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            return False
        _ts_file_ts = float(d.get("ts", 0))
        if _time_mod.time() - _ts_file_ts > 30:
            _ts_estados = {}
            return False
        _ts_estados = d.get("pistas", {}) or {}
        # Instante-fuente del "Off" por carrera (lo escribe el daemon actualizado).
        _ts_off_desde_data = d.get("off_desde", {}) or {}
        return True

    def _leer_multi_fuente():
        global _ts_file_ts_multi, _ts_file_mt_multi
        try:
            mt = os.path.getmtime(MULTI_FUENTE_OFF_PATH)
        except OSError:
            return False
        if mt == _ts_file_mt_multi:
            return False
        _ts_file_mt_multi = mt
        try:
            with open(MULTI_FUENTE_OFF_PATH, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            return False
        _ts_file_ts_multi = float(d.get("ts", 0))
        if _time_mod.time() - _ts_file_ts_multi > 30:
            return False
        return d.get("pistas", {}) or {}

    ts_cambiado = _leer_twinspires()
    multi_pistas = _leer_multi_fuente()
    multi_cambiado = bool(multi_pistas)
    
    if not ts_cambiado and not multi_cambiado:
        # Sin cambios en ningún archivo: solo verificar frescura
        if _time_mod.time() - _ts_file_ts > 30:
            _ts_estados = {}
        return
    
    _ts_hips_sig = hips_sig
    
    # Combinar multi-fuente en _ts_estados (sin pisar TwinSpires)
    if multi_pistas:
        for nombre_norm, carreras in multi_pistas.items():
            if nombre_norm not in _ts_estados:
                _ts_estados[nombre_norm] = {}
            for num, estado in carreras.items():
                if estado and num not in _ts_estados[nombre_norm]:
                    _ts_estados[nombre_norm][num] = estado
    
    # (re)construir mapa código→clave normalizada RESUELTA, considerando ambas fuentes
    ts_keys = list(_ts_estados.keys())
    nuevo = {}
    for h in HIPODROMOS:
        nn = _norm_pista(h.get("nombre", ""))
        if not nn:
            continue
        if nn in _ts_estados:
            nuevo[h.get("codigo", "")] = nn
            continue
        if nn in _TS_ALIAS and _TS_ALIAS[nn] in _ts_estados:
            nuevo[h.get("codigo", "")] = _TS_ALIAS[nn]
            continue
        if nn in _MULTI_A_NUESTRO:
            cod_nuestro = _MULTI_A_NUESTRO[nn]
            if any(_norm_pista(x.get("nombre", "")) == nn or _MULTI_A_NUESTRO.get(_norm_pista(x.get("nombre", ""))) == cod_nuestro for x in HIPODROMOS):
                if cod_nuestro in [hh.get("codigo") for hh in HIPODROMOS]:
                    nuevo[cod_nuestro] = nn
                    continue
        best = None
        for k in ts_keys:
            if len(k) >= 8 and (k in nn or nn in k):
                if best is None or len(k) > len(best):
                    best = k
        if best:
            nuevo[h.get("codigo", "")] = best
    _ts_cod2norm = nuevo


def _ts_esta_off(codigo_track: str, numero_carrera: int):
    """True si TwinSpires marca la carrera como Off/Closed (cierre real del tote).
    None si no hay dato de esta carrera (→ usar respaldo TVG)."""
    _ts_cargar()
    if not _ts_estados:
        return None
    norm = _ts_cod2norm.get(codigo_track)
    if not norm:
        return None
    carreras = _ts_estados.get(norm)
    if not carreras:
        return None
    st = carreras.get(str(numero_carrera))
    if st is None:
        return None
    return st in ("Off", "Closed")


def _ts_off_desde(codigo_track: str, numero_carrera: int):
    """Epoch en que TwinSpires marcó por PRIMERA vez esta carrera como 'Off' (lo
    provee el daemon). Es la hora-fuente real, para medir el retraso de la fuente
    aparte del que agrega el programa. None si no hay dato."""
    norm = _ts_cod2norm.get(codigo_track)
    if not norm:
        return None
    ts = _ts_off_desde_data.get(f"{norm}|{numero_carrera}")
    try:
        return float(ts) if ts else None
    except (TypeError, ValueError):
        return None


def _ts_estado(codigo_track: str, numero_carrera: int):
    """Estado CRUDO de TwinSpires para la carrera: 'Off' (corriendo), 'Closed'
    (cerrada/resultados), 'Open' (abierta) o None si no hay dato."""
    _ts_cargar()
    if not _ts_estados:
        return None
    norm = _ts_cod2norm.get(codigo_track)
    if not norm:
        return None
    return (_ts_estados.get(norm) or {}).get(str(numero_carrera))


def _esta_corriendo(codigo_track: str, numero_carrera: int) -> bool:
    """CORRIENDO en vivo: TwinSpires marca 'Off' cuando la carrera arranca (tote
    real, ~3s). 'Closed' = ya terminó (resultados) → NO corriendo. Si TwinSpires
    no tiene la pista, se cae al SK de TVG (respaldo, ~21s tarde)."""
    st = _ts_estado(codigo_track, numero_carrera)
    if st == "Off":
        return True
    if st == "Closed":
        return False
    return _tvg_esta_corriendo(codigo_track, numero_carrera)


_CIERRES_MANUALES_PATH = os.path.join(_DIR, "cierres_manuales.json")
_cierres_manuales_cache = {"mtime": None, "claves": set()}


def _clave_carrera(carrera) -> str:
    """Clave ESTABLE de una carrera para los registros de cierre (manual y
    multi-fuente). Prefiere db_carrera_id; cae a id en memoria o a código+número+día."""
    dbid = carrera.get("db_carrera_id")
    if dbid:
        return f"db:{dbid}"
    cid = carrera.get("id")
    if cid:
        return f"id:{cid}"
    return (f"{carrera.get('track_codigo','')}:{carrera.get('numero',0)}:"
            f"{datetime.now().strftime('%Y%m%d')}")


def _cargar_cierres_manuales() -> set:
    """Claves de carreras cerradas MANUALMENTE por el dueño. Se persisten en un JSON
    para que CUALQUIER instancia (dueño o cajero) respete el cierre, no solo la que
    lo hizo. Cache por mtime: estado_carrera se llama muchísimo y no debe leer disco
    en cada llamada."""
    try:
        m = os.path.getmtime(_CIERRES_MANUALES_PATH)
    except OSError:
        _cierres_manuales_cache["mtime"] = None
        _cierres_manuales_cache["claves"] = set()
        return _cierres_manuales_cache["claves"]
    if m != _cierres_manuales_cache["mtime"]:
        try:
            data = json.load(open(_CIERRES_MANUALES_PATH, encoding="utf-8"))
            _cierres_manuales_cache["claves"] = set(
                data.keys() if isinstance(data, dict) else data)
        except Exception:
            _cierres_manuales_cache["claves"] = set()
        _cierres_manuales_cache["mtime"] = m
    return _cierres_manuales_cache["claves"]


def _cerrar_carrera_manual(carrera):
    """Cierra una carrera manualmente (acción del dueño): registra su clave en el JSON
    y en el _cierre_log del proceso actual. A partir de aquí estado_carrera la trata
    como 'finished' y deja de aceptar apuestas."""
    clave = _clave_carrera(carrera)
    data = {}
    try:
        if os.path.exists(_CIERRES_MANUALES_PATH):
            data = json.load(open(_CIERRES_MANUALES_PATH, encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
    except Exception:
        data = {}
    data[clave] = datetime.now().isoformat(timespec="seconds")
    tmp = _CIERRES_MANUALES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, _CIERRES_MANUALES_PATH)
    _cierres_manuales_cache["mtime"] = None            # forzar recarga
    # Reflejarlo de inmediato en ESTE proceso, sin esperar la recarga por mtime.
    _cierre_log[clave] = {"fuente": "manual", "tiempo": datetime.now(),
                          "codigo": carrera.get("track_codigo", ""),
                          "numero": carrera.get("numero", 0)}
    carrera["cierre"] = datetime.now()


# ── Cierre manual POR LOCAL ──────────────────────────────────────────────────
# El dueño puede cerrar una carrera SOLO en un local suyo (los cajeros de ESE
# local dejan de aceptarla; los demás locales siguen igual). El cierre global de
# arriba (cierres_manuales.json) sigue igual y aplica a todos. Este es una capa
# ADICIONAL: se guarda por 'clave_carrera|local_id' y el cajero revisa su local.
_CIERRES_LOCALES_PATH = os.path.join(_DIR, "cierres_locales.json")
_cierres_locales_cache = {"mtime": None, "claves": set()}


def _cargar_cierres_locales() -> set:
    """Set de claves 'clave_carrera|local_id' cerradas manualmente SOLO en un local.
    Cache por mtime (se lee muy seguido, no debe pegar disco en cada llamada)."""
    try:
        m = os.path.getmtime(_CIERRES_LOCALES_PATH)
    except OSError:
        _cierres_locales_cache["mtime"] = None
        _cierres_locales_cache["claves"] = set()
        return _cierres_locales_cache["claves"]
    if m != _cierres_locales_cache["mtime"]:
        try:
            data = json.load(open(_CIERRES_LOCALES_PATH, encoding="utf-8"))
            _cierres_locales_cache["claves"] = set(
                data.keys() if isinstance(data, dict) else data)
        except Exception:
            _cierres_locales_cache["claves"] = set()
        _cierres_locales_cache["mtime"] = m
    return _cierres_locales_cache["claves"]


def _cerrar_carrera_manual_local(carrera, local_id):
    """Cierra una carrera SOLO para un local. Si local_id es falsy, cae al cierre
    GLOBAL (todos los locales)."""
    if not local_id:
        return _cerrar_carrera_manual(carrera)
    clave = f"{_clave_carrera(carrera)}|{int(local_id)}"
    data = {}
    try:
        if os.path.exists(_CIERRES_LOCALES_PATH):
            data = json.load(open(_CIERRES_LOCALES_PATH, encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
    except Exception:
        data = {}
    data[clave] = datetime.now().isoformat(timespec="seconds")
    tmp = _CIERRES_LOCALES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, _CIERRES_LOCALES_PATH)
    _cierres_locales_cache["mtime"] = None            # forzar recarga


_SUSPENDIDAS_LOCALES_PATH = os.path.join(_DIR, "suspendidas_locales.json")
_susp_locales_cache = {"mtime": None, "claves": set()}


def _cargar_suspendidas_locales() -> set:
    """Set de claves 'clave_carrera|local_id' suspendidas (reembolso total) SOLO en
    un local — el dueño la suspendió con alcance específico, no 'Todos los locales'.
    Cache por mtime, mismo patrón que _cargar_cierres_locales."""
    try:
        m = os.path.getmtime(_SUSPENDIDAS_LOCALES_PATH)
    except OSError:
        _susp_locales_cache["mtime"] = None
        _susp_locales_cache["claves"] = set()
        return _susp_locales_cache["claves"]
    if m != _susp_locales_cache["mtime"]:
        try:
            data = json.load(open(_SUSPENDIDAS_LOCALES_PATH, encoding="utf-8"))
            _susp_locales_cache["claves"] = set(
                data.keys() if isinstance(data, dict) else data)
        except Exception:
            _susp_locales_cache["claves"] = set()
        _susp_locales_cache["mtime"] = m
    return _susp_locales_cache["claves"]


def _suspender_carrera_manual_local(carrera, hip_nombre, local_id):
    """Suspende (reembolso total) una carrera SOLO para un local: los tickets de
    OTROS locales del mismo cliente NO se tocan. Si local_id es falsy, cae a la
    suspensión GLOBAL de siempre (_stake_suspender), que reembolsa a todos."""
    if not local_id:
        _stake_suspender(hip_nombre, carrera.get("numero"))
        return
    clave = f"{_clave_carrera(carrera)}|{int(local_id)}"
    data = {}
    try:
        if os.path.exists(_SUSPENDIDAS_LOCALES_PATH):
            data = json.load(open(_SUSPENDIDAS_LOCALES_PATH, encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
    except Exception:
        data = {}
    data[clave] = datetime.now().isoformat(timespec="seconds")
    tmp = _SUSPENDIDAS_LOCALES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, _SUSPENDIDAS_LOCALES_PATH)
    _susp_locales_cache["mtime"] = None            # forzar recarga


def carrera_cerrada_para_local(carrera, local_id) -> bool:
    """True si la carrera NO acepta apuestas para ESE local: por cierre global
    (dueño o fuente automática), por un cierre manual específico de su local, o
    por una suspensión manual específica de su local."""
    if estado_carrera(carrera) == "finished":
        return True
    if local_id:
        clave = f"{_clave_carrera(carrera)}|{int(local_id)}"
        if clave in _cargar_cierres_locales():
            return True
        if clave in _cargar_suspendidas_locales():
            return True
    return False


# ── CIERRE vía STAKE (userscript del navegador → POST a este receptor) ────────
# El userscript de Stake detecta "Closed" en la lista de carreras y hace POST a
# http://127.0.0.1:8080/api/carrera_off. Se usa SOLO para CERRAR (es la señal más
# rápida). Todo lo demás (caballos, números, nombres, odds, estado, resultado)
# sigue viniendo de TVG/TwinSpires igual que siempre. Se empareja por NOMBRE de
# pista normalizado (slug de Stake vs nombre mostrado), no por código.
_stake_lock = threading.Lock()
_STAKE_PUERTO = 8080
_STAKE_TTL = 4 * 3600               # s: un "Closed" solo vale unas horas (evita cruce entre días)
# COMPARTIDO entre procesos: el proceso que tomó el puerto 8080 escribe aquí y
# CUALQUIER instancia (y el cajero) lo lee. Antes era un dict en memoria por
# proceso, así que si corría más de una instancia (o se reiniciaba la app), la
# señal "Closed" de Stake no la veía la ventana con la que trabajabas → no cerraba.
_STAKE_ARCHIVO = os.path.join(_DIR, "stake_cerradas.json")
_stake_cache: dict = {}
_stake_cache_ts: float = 0.0
# LATIDO ("estoy observando") separado de las señales de cierre reales: antes
# "Stake conectado" solo se sabía cuando de verdad se cerraba una carrera, así
# que si no había ninguna corriendo (ej. faltaba media hora para la primera)
# se veía como "sin conexión" aunque el userscript estuviera perfectamente
# activo. El userscript debe mandar un POST periódico {"tipo":"heartbeat"}
# (cada ~15-20s) mientras la pestaña de Stake esté abierta, sin importar si
# hay una carrera cerrando o no — eso es lo que este archivo registra.
_STAKE_LATIDO_PATH = os.path.join(_DIR, "stake_latido.json")


def _leer_stake_cerradas():
    """{(slug_norm, numero): epoch} desde el archivo compartido (caché corta de 0.4s
    para que el cierre por Stake se note lo antes posible sin martillar el disco)."""
    global _stake_cache, _stake_cache_ts
    ahora = _time_mod.time()
    if ahora - _stake_cache_ts < 0.4:
        return _stake_cache
    d = {}
    try:
        if os.path.exists(_STAKE_ARCHIVO):
            with open(_STAKE_ARCHIVO, encoding="utf-8") as f:
                for k, ts in (json.load(f) or {}).items():
                    sn, num = k.rsplit("|", 1)
                    d[(sn, int(num))] = float(ts)
    except Exception:
        pass
    _stake_cache = d
    _stake_cache_ts = ahora
    return d


def _stake_receptor_vivo() -> bool:
    """True si el mini-servidor HTTP que recibe las señales de Stake responde
    (confirma que ESTE proceso lo tiene levantado; no confirma que el userscript
    del navegador le esté mandando algo)."""
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:8080/", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _stake_ultima_senal_hace():
    """Segundos desde la última señal REAL de Stake recibida (cualquier pista),
    o None si nunca llegó ninguna. Esta es la señal que de verdad indica si el
    userscript del navegador sigue mandando datos — el receptor puede estar
    perfectamente vivo (este proceso) y el userscript llevar horas sin mandar
    nada (Chrome cerrado, sesión de Stake caída, extensión desactivada, etc.)."""
    datos = _leer_stake_cerradas()
    if not datos:
        return None
    return _time_mod.time() - max(datos.values())


def _stake_registrar_latido():
    """Guarda 'ahora' como último latido recibido. Se llama en CADA POST que
    manda el userscript (heartbeat o cierre real) — un cierre real también
    demuestra que está vivo, así que también cuenta como latido."""
    try:
        with open(_STAKE_LATIDO_PATH, "w", encoding="utf-8") as f:
            json.dump({"ts": _time_mod.time()}, f)
    except Exception:
        pass


def _stake_ultimo_latido_hace():
    """Segundos desde el último latido (heartbeat O cierre real) de CUALQUIERA de
    las dos vías de Stake, o None si nunca llegó ninguno de ninguna:
      - el userscript del navegador, que manda POST al receptor local (guarda en
        _STAKE_LATIDO_PATH, vía _stake_registrar_latido);
      - el daemon autónomo (daemon_stake.py), que corre en su propio Chrome
        oculto y escribe DIRECTO a disco, sin pasar por el receptor HTTP — tiene
        su propio heartbeat en STAKE_HB_PATH (el mismo que usa el watchdog para
        reiniciarlo si se cuelga).
    Antes esta función solo miraba la del userscript, así que con el daemon
    activo (y sin el userscript corriendo) siempre mostraba "sin latido" aunque
    el daemon estuviera perfectamente vivo y hasta hubiera cerrado una carrera
    real hace poco — dos cosas separadas que nunca se cruzaban. Ahora toma la
    MÁS RECIENTE de las dos."""
    edades = []
    try:
        with open(_STAKE_LATIDO_PATH, encoding="utf-8") as f:
            ts = (json.load(f) or {}).get("ts")
        if ts is not None:
            edades.append(_time_mod.time() - float(ts))
    except Exception:
        pass
    try:
        edades.append(_time_mod.time() - os.path.getmtime(STAKE_HB_PATH))
    except Exception:
        pass
    return min(edades) if edades else None


def _stake_recibir(slug, numero):
    """Guarda un 'Closed' recibido de Stake en el archivo COMPARTIDO, para que lo
    vea cualquier proceso (aunque el receptor viva en otra instancia) y sobreviva a
    reinicios. Poda las señales viejas (> TTL) para no acumular."""
    try:
        sn = _norm_pista(str(slug or ""))
        if not sn or numero is None:
            return
        ahora = _time_mod.time()
        with _stake_lock:
            d = {}
            try:
                if os.path.exists(_STAKE_ARCHIVO):
                    with open(_STAKE_ARCHIVO, encoding="utf-8") as f:
                        d = json.load(f) or {}
            except Exception:
                d = {}
            d = {k: v for k, v in d.items() if (ahora - float(v)) < _STAKE_TTL}
            d[f"{sn}|{int(numero)}"] = ahora
            tmp = _STAKE_ARCHIVO + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, _STAKE_ARCHIVO)   # escritura atómica (evita lecturas parciales)
        global _stake_cache_ts
        _stake_cache_ts = 0.0   # invalidar caché para que se relea ya
    except Exception:
        pass


def _stake_esta_cerrada(codigo, numero):
    """True si Stake marcó 'Closed' esta carrera. Empareja el nombre de la pista
    mostrada (por su código) con el slug de Stake, ambos normalizados. Lee del
    archivo COMPARTIDO (cross-proceso + persistente)."""
    if not codigo or numero is None:
        return False
    nombre = next((h.get("nombre", "") for h in HIPODROMOS if h.get("codigo") == codigo), "")
    nn = _norm_pista(nombre)
    if not nn:
        return False
    try:
        numero = int(numero)
    except Exception:
        return False
    ahora_s = _time_mod.time()
    for (sn, num), ts in _leer_stake_cerradas().items():
        if num == numero and (ahora_s - ts) < _STAKE_TTL and (nn in sn or sn in nn):
            return True
    return False


# ── SUSPENDIDA / ABANDONED (misma mecánica que 'Closed', pero para reembolsar) ──
# Se persiste en un archivo COMPARTIDO para que la marca (manual del dueño, o del
# userscript de Stake) la vea también el proceso del cajero, que es quien reembolsa.
_SUSP_ARCHIVO = os.path.join(_DIR, "carreras_suspendidas.json")
_susp_cache: dict = {}
_susp_cache_ts: float = 0.0


def _leer_suspendidas():
    """{(slug_norm, numero): epoch} desde el archivo compartido (caché de 1s)."""
    global _susp_cache, _susp_cache_ts
    ahora = _time_mod.time()
    if ahora - _susp_cache_ts < 1.0:
        return _susp_cache
    d = {}
    try:
        if os.path.exists(_SUSP_ARCHIVO):
            with open(_SUSP_ARCHIVO, encoding="utf-8") as f:
                for k, ts in (json.load(f) or {}).items():
                    sn, num = k.rsplit("|", 1)
                    d[(sn, int(num))] = float(ts)
    except Exception:
        pass
    _susp_cache = d
    _susp_cache_ts = ahora
    return d


def _stake_suspender(slug, numero):
    """Marca una carrera como SUSPENDIDA (Stake 'Abandoned', o manual del dueño).
    Escribe al archivo compartido para que el cajero la reembolse."""
    try:
        sn = _norm_pista(str(slug or ""))
        if not sn or numero is None:
            return
        with _stake_lock:
            d = {}
            try:
                if os.path.exists(_SUSP_ARCHIVO):
                    with open(_SUSP_ARCHIVO, encoding="utf-8") as f:
                        d = json.load(f) or {}
            except Exception:
                d = {}
            d[f"{sn}|{int(numero)}"] = _time_mod.time()
            with open(_SUSP_ARCHIVO, "w", encoding="utf-8") as f:
                json.dump(d, f)
        global _susp_cache_ts
        _susp_cache_ts = 0.0   # invalidar caché
    except Exception:
        pass


def _carrera_suspendida(codigo, numero):
    """True si la carrera fue marcada suspendida ('Abandoned' de Stake o manual)."""
    if not codigo or numero is None:
        return False
    nombre = next((h.get("nombre", "") for h in HIPODROMOS if h.get("codigo") == codigo), "")
    nn = _norm_pista(nombre)
    if not nn:
        return False
    try:
        numero = int(numero)
    except Exception:
        return False
    ahora_s = _time_mod.time()
    for (sn, num), ts in _leer_suspendidas().items():
        if num == numero and (ahora_s - ts) < _STAKE_TTL and (nn in sn or sn in nn):
            return True
    return False


def _carrera_suspendida_para_ticket(carrera, codigo, numero, ticket_local_id) -> bool:
    """True si esta carrera está suspendida DE FORMA QUE afecta a un ticket de
    ese local: por suspensión GLOBAL (Stake 'Abandoned', o el dueño suspendió con
    alcance 'Todos los locales') — afecta a cualquier local — o por una suspensión
    manual del dueño ESPECÍFICA del local de este ticket. Un ticket sin local_id
    (cliente sin multi-local) solo lo afecta la suspensión GLOBAL."""
    if _carrera_suspendida(codigo, numero):
        return True
    if ticket_local_id:
        clave = f"{_clave_carrera(carrera)}|{int(ticket_local_id)}"
        if clave in _cargar_suspendidas_locales():
            return True
    return False


def _iniciar_receptor_stake():
    """Mini-servidor HTTP en el puerto 8080 que recibe los 'Closed' de Stake (POST del
    userscript). Escucha en IPv4 (127.0.0.1) Y IPv6 (::1): el navegador resuelve
    'localhost' a veces a ::1, y si solo escuchábamos en IPv4 el POST se rechazaba
    ('receptor no responde') aunque la app estuviera viva. GET / responde salud para
    diagnóstico. Corre en hilos; si el puerto está ocupado, avisa y sigue."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import socket

    class _H(BaseHTTPRequestHandler):
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            # Private Network Access (Chrome/Chromium): una página en un origen
            # PÚBLICO (https://stake.com) que llama a un destino PRIVADO/loopback
            # (http://127.0.0.1:8080) necesita este header además del CORS normal,
            # o el navegador bloquea la petición en el preflight SIN avisar en la
            # página — el receptor sigue "vivo" pero nunca le llega nada. Chrome
            # viene endureciendo esto progresivamente; sin este header, un Chrome
            # ya actualizado puede dejar de mandar la señal de un día para otro
            # sin que el userscript ni Stake cambien en nada.
            self.send_header("Access-Control-Allow-Private-Network", "true")

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length", 0) or 0)
                d = json.loads(self.rfile.read(n).decode("utf-8", "replace"))
                _tipo = str(d.get("tipo") or d.get("estado") or "").lower()
                # Cualquier POST demuestra que el userscript sigue activo — un
                # heartbeat lo demuestra igual que un cierre real, así que ambos
                # cuentan. El heartbeat NO trae hipódromo/número, así que no debe
                # pasar por _stake_recibir/_stake_suspender (esos son solo para
                # cierres/suspensiones reales de una carrera puntual).
                _stake_registrar_latido()
                if _tipo == "heartbeat":
                    pass
                elif _tipo in ("suspendida", "abandoned", "abandonada", "abandonado"):
                    _stake_suspender(d.get("hipodromo"), d.get("numero"))
                else:
                    _stake_recibir(d.get("hipodromo"), d.get("numero"))
            except Exception:
                pass
            self.send_response(200)
            self.send_header("Content-Type", "application/json"); self._cors()
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json"); self._cors()
            self.end_headers()
            self.wfile.write(b'{"ok":true,"receptor":"stake","stack":"ipv4+ipv6"}')

        def do_OPTIONS(self):
            self.send_response(204); self._cors(); self.end_headers()

        def log_message(self, *a):
            pass

    class _HTTPServer6(HTTPServer):
        address_family = socket.AF_INET6

    def _run(host, cls):
        try:
            cls((host, _STAKE_PUERTO), _H).serve_forever()
        except OSError as e:
            print("[STAKE] puerto %d en %s ocupado/no disponible: %s" % (_STAKE_PUERTO, host, e), flush=True)
        except Exception:
            pass

    # IPv4 (127.0.0.1) e IPv6 (::1): cubrir cualquier resolución de 'localhost'.
    threading.Thread(target=_run, args=("127.0.0.1", HTTPServer), daemon=True).start()
    threading.Thread(target=_run, args=("::1", _HTTPServer6), daemon=True).start()


def estado_carrera(carrera):
    import time as _time
    ahora = datetime.now()
    codigo = carrera.get("track_codigo", "")
    numero = carrera.get("numero", 0)

    # Clave estable, compartida con el cierre manual y el registro multi-fuente.
    key = _clave_carrera(carrera)

    # Cierre MANUAL del dueño: prioridad sobre cualquier fuente automática.
    if key in _cargar_cierres_manuales():
        carrera["cierre"] = carrera.get("cierre") or ahora
        return "finished"

    # Si ya hay un cierre registrado para esta carrera, respetar la primera fuente.
    if key in _cierre_log:
        info = _cierre_log[key]
        if info.get("codigo") == codigo and info.get("numero") == numero:
            carrera["cierre"] = info["tiempo"]
            return "finished"

    # 0. STAKE: la señal más rápida ("Closed" del userscript). SOLO cierra.
    if codigo and numero and _stake_esta_cerrada(codigo, numero):
        _cierre_log[key] = {"fuente": "stake", "tiempo": ahora, "codigo": codigo, "numero": numero}
        _registrar_cierre(key, "stake", codigo, numero, carrera.get("cierre"), ahora)
        carrera["cierre"] = ahora
        return "finished"

    # 0.5 SUSPENDIDA ('Abandoned' de Stake o manual): deja de aceptar apuestas.
    #     Los tickets de esta carrera se reembolsan solos (_auto_marcar_suspendidas).
    if codigo and numero and _carrera_suspendida(codigo, numero):
        carrera["cierre"] = carrera.get("cierre") or ahora
        return "finished"

    # 1. TwinSpires: fuente primaria. Si reporta Off/Closed, cerrar YA.
    if codigo and numero:
        ts_off = _ts_esta_off(codigo, numero)
        if ts_off:
            _cierre_log[key] = {"fuente": "twinspires", "tiempo": ahora, "codigo": codigo, "numero": numero}
            _registrar_cierre(key, "twinspires", codigo, numero, carrera.get("cierre"), ahora)
            carrera["cierre"] = ahora
            return "finished"

    # 1. TVG: fuente de respaldo (SK/RO, ~21s tarde).
    if codigo and numero and _tvg_esta_cerrada(codigo, numero):
        _cierre_log[key] = {"fuente": "tvg", "tiempo": ahora, "codigo": codigo, "numero": numero}
        _registrar_cierre(key, "tvg", codigo, numero, carrera.get("cierre"), ahora)
        carrera["cierre"] = ahora
        return "finished"

    # 2. Cierre por reloj para carreras con hora de TVG (red de seguridad).
    #    Si pasaron >20 min desde el cierre programado y ninguna fuente reportó,
    #    marcar como finished para no dejar la carrera abierta indefinidamente.
    if carrera.get("_tvg_hora") and carrera.get("cierre"):
        # Con internet: 20 min (damos margen a las fuentes en vivo). Sin internet: no
        # llegan fuentes, así que se cierra antes, según offline_cierre_minutos (1–30).
        espera = 20 if _hay_internet() else _offline_cierre_minutos()
        if ahora >= carrera["cierre"] + timedelta(minutes=espera):
            _cierre_log[key] = {"fuente": "reloj", "tiempo": ahora, "codigo": codigo, "numero": numero}
            _registrar_cierre(key, "reloj", codigo, numero, carrera.get("cierre"), ahora)
            carrera["cierre"] = ahora
            return "finished"
        return "open"

    # 3. Fallback por tiempo — SOLO para carreras SIN hora de TVG (raro). Buffer
    #    de 25 min tras la hora programada para no cerrar carreras que salen tarde.
    espera_fb = 25 if _hay_internet() else _offline_cierre_minutos()
    if ahora >= carrera["cierre"] + timedelta(minutes=espera_fb):
        _cierre_log[key] = {"fuente": "reloj", "tiempo": ahora, "codigo": codigo, "numero": numero}
        _registrar_cierre(key, "reloj", codigo, numero, carrera.get("cierre"), ahora)
        carrera["cierre"] = ahora
        return "finished"
    return "open"


def buscar_carrera(carrera_id):
    for h in HIPODROMOS:
        for c in h["carreras"]:
            if c["id"] == carrera_id:
                return c
    return None


# ═════════════════════════════════════════════════════════════════════════════
class UIManagerMixin:
    # --- _crear_fuentes ---
    def _crear_fuentes(self):
        self.f_titulo        = tkfont.Font(family="Segoe UI", size=14, weight="bold")
        self.f_subtitulo     = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_normal        = tkfont.Font(family="Segoe UI", size=10)
        self.f_normal_bold   = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self.f_pequena       = tkfont.Font(family="Segoe UI", size=9)
        self.f_mini          = tkfont.Font(family="Segoe UI", size=8)
        self.f_badge_caballo = tkfont.Font(family="Segoe UI", size=9,  weight="bold")
        self.f_monto         = tkfont.Font(family="Segoe UI", size=18, weight="bold")
        self.f_premio        = tkfont.Font(family="Segoe UI", size=13, weight="bold")
        self.f_emitir        = tkfont.Font(family="Segoe UI", size=13, weight="bold")
        self.f_lista         = tkfont.Font(family="Consolas", size=10)
        self.f_reloj         = tkfont.Font(family="Consolas", size=12, weight="bold")
        self.f_tabla_hdr     = tkfont.Font(family="Segoe UI", size=9,  weight="bold")
        self.f_tabla         = tkfont.Font(family="Segoe UI", size=10)
        self.f_tabla_tachado = tkfont.Font(family="Segoe UI", size=10, overstrike=True)
        self.f_num_grande    = tkfont.Font(family="Segoe UI", size=20, weight="bold")

    # ── Tick ─────────────────────────────────────────────────────────────────

    # --- _on_tk_error ---
    def _on_tk_error(self, exc, val, tb):
        """Captura cualquier excepción de un callback de Tkinter para que la app
        NUNCA se cierre por un error de la UI. Registra en errores.log y sigue."""
        try:
            import traceback as _tb
            _rp = _ruta_datos("errores.log")
            with open(_rp, "a", encoding="utf-8") as f:
                f.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n")
                f.write("".join(_tb.format_exception(exc, val, tb)) + "\n")
            _ocultar_ruta(_rp)
        except Exception:
            pass


    # --- _refrescar_odds_tabla ---
    def _refrescar_odds_tabla(self):
        """Actualiza los labels de odds en la tabla de caballos con los valores en vivo de TVG."""
        try:
            if not self.carrera_actual or not getattr(self, "_lbl_odds_tabla", None):
                return
            if estado_carrera(self.carrera_actual) == "finished":
                return  # carrera cerrada, odds no cambian
            for cab in self.carrera_actual.get("caballos", []):
                lbl = self._lbl_odds_tabla.get(cab.get("num"))
                if lbl:
                    try:
                        lbl.configure(text=_fmt_odds(cab))
                    except tk.TclError:
                        pass
        except Exception:
            pass


    # --- _refrescar_scratches_vivo ---
    def _refrescar_scratches_vivo(self):
        """Refleja EN VIVO los retiros que TVG marca en el poll (cab['retirado']),
        sin esperar el chequeo de DB (30s) ni refrescar a mano. Si cambió el set
        de retirados de la carrera actual, reconstruye la tabla del cajero."""
        try:
            car = self.carrera_actual
            if not car:
                return
            actual = frozenset(str(c.get("num", "")) for c in car.get("caballos", [])
                               if c.get("retirado"))
            cid = car.get("id")
            if getattr(self, "_scratch_vista_cid", None) != cid:
                # cambió la carrera seleccionada: la vista ya se construyó, solo memorizar
                self._scratch_vista_cid  = cid
                self._scratch_vista_prev = actual
                return
            if actual != getattr(self, "_scratch_vista_prev", actual):
                self._scratch_vista_prev = actual
                self._actualizar_vista_caballos(self.tipo_apuesta.get())
                self._refrescar_carreras_rapidas()
        except Exception:
            pass


    # --- _refrescar_posiciones_si_hay_resultado ---
    def _refrescar_posiciones_si_hay_resultado(self):
        """Cuando la carrera actual terminó y TVG ya entregó el orden de llegada
        (_posiciones, vía _aplicar_resultados_tvg), reconstruye la tabla para
        mostrarlo. No lee de la DB (puede tener resultados mal fechados)."""
        try:
            car = self.carrera_actual
            if not car or estado_carrera(car) != "finished":
                return
            if (car.get("_posiciones") or car.get("_resultado")) and not car.get("_pos_rendered"):
                car["_pos_rendered"] = True
                # La carrera terminó y llegó el orden de llegada: mostrar los
                # resultados sea cual sea el tipo de apuesta activo (la vista
                # simple detecta _resultado y pinta _render_resultados).
                self._crear_vista_simple()
        except Exception:
            pass


    # --- _refrescar_scratches_db ---
    def _refrescar_scratches_db(self):
        """Re-lee retirado desde la DB y actualiza los caballos en memoria."""
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            conn.row_factory = sqlite3.Row
            hubo_cambio = False
            for hip in HIPODROMOS:
                for car in hip.get("carreras", []):
                    db_id = car.get("db_carrera_id")
                    if not db_id:
                        continue
                    rows = conn.execute(
                        "SELECT numero_caballo, retirado FROM participantes WHERE id_carrera=?",
                        (db_id,),
                    ).fetchall()
                    estado_db = {str(r["numero_caballo"]): bool(r["retirado"]) for r in rows}
                    for cab in car.get("caballos", []):
                        num_str = str(cab.get("num", ""))
                        nuevo_retirado = estado_db.get(num_str, False)
                        actual_retirado = bool(cab.get("retirado"))
                        if nuevo_retirado != actual_retirado:
                            if nuevo_retirado:
                                cab["retirado"] = True
                            else:
                                cab.pop("retirado", None)
                            hubo_cambio = True
            conn.close()
            if hubo_cambio:
                self._estados_prev = None  # forzar refresco del panel
                if self.carrera_actual:
                    self._actualizar_vista_caballos(self.tipo_apuesta.get())
                    self._refrescar_carreras_rapidas()
        except Exception:
            pass


    # --- _actualizar_countdown ---
    def _actualizar_countdown(self, ahora: datetime):
        if not self.lbl_countdown or not self.lbl_badge_estado:
            return
        car = self.carrera_actual
        if not car:
            self.lbl_countdown.configure(text="")
            self.lbl_badge_estado.configure(text="")
            return
        # Estado como LUZ de color (● dot), compacta y que nunca se corta:
        #   verde = abierta · amarilla = por empezar · roja = en proceso (corriendo)
        #   azul  = resultados. Junto al dot va la palabra solo si es corta.
        est = estado_carrera(car)
        codigo = car.get("track_codigo", "")
        numero = car.get("numero", 0)
        # Solo un círculo de color (o el contador verde si aún no llega la hora):
        #   contador verde = abierta con tiempo · ● amarillo = por empezar
        #   ● rojo = corriendo (cerrada) · ● azul = resultados
        est = est  # noqa
        if est == "finished":
            # AZUL solo cuando YA hay resultados reales (orden de llegada). Si la carrera
            # apenas cerró (p.ej. Stake, más rápido que TVG/TwinSpires) y aún no hay
            # resultados, es ROJA (cerrada/en proceso), NO azul. Antes dependía de
            # _esta_corriendo, que TVG marca tarde → salía azul unos segundos y luego roja.
            tiene_resultado = bool(car.get("_posiciones") or car.get("_resultado"))
            if tiene_resultado:
                self.lbl_badge_estado.configure(text="●", fg="#2563EB")        # resultados (azul)
            else:
                self.lbl_badge_estado.configure(text="●", fg=COLOR_CORRIENDO)  # cerrada/corriendo (rojo)
            self.lbl_countdown.configure(text="")
        else:
            cierre = car.get("cierre", ahora)
            secs   = max(0, int((cierre - ahora).total_seconds()))
            import time as _time
            with _tvg_lock:
                tvg_mtp_entry = _tvg_mtp.get((codigo, numero))
            if tvg_mtp_entry:
                mtp_secs, ts = tvg_mtp_entry
                elapsed = _time.monotonic() - ts
                secs = max(0, int(mtp_secs - elapsed))
            if secs == 0:
                # Llegó la hora pero TVG aún no marca SK → por empezar (amarillo)
                self.lbl_badge_estado.configure(text="●", fg="#F59E0B")
                self.lbl_countdown.configure(text="")
            else:
                if secs > 3600:
                    hrs = secs // 3600; mins = (secs % 3600) // 60
                    txt = f"⏱ {hrs}h {mins:02d}m"
                else:
                    mins, s = divmod(secs, 60); txt = f"⏱ {mins}:{s:02d}"
                # Abierta con tiempo: SOLO el contador en verde (sin círculo)
                self.lbl_badge_estado.configure(text="")
                self.lbl_countdown.configure(text=txt, fg=COLOR_VERDE)


    # --- _toggle_tema ---
    def _toggle_tema(self):
        self.modo_oscuro = not self.modo_oscuro
        self.T = TEMAS["oscuro" if self.modo_oscuro else "claro"]

        hip   = self.hipodromo_actual
        car   = self.carrera_actual
        tipo  = self.tipo_apuesta.get()
        monto = self.var_monto.get()

        if self._tick_pendiente:
            self.root.after_cancel(self._tick_pendiente)
        if self._ventana_historial and self._ventana_historial.winfo_exists():
            self._ventana_historial.destroy()
            self._ventana_historial = None
        for w in self.root.winfo_children():
            w.destroy()

        self.botones_hipodromo    = {}
        self.frame_hip            = None
        self.frame_carreras_rapidas = None
        self.botones_tipo         = {}
        self.frame_posiciones     = None
        self.frame_caballos       = None
        self._chk_vars            = {}
        self._lbl_hdrs_pos        = {}
        self._lbl_jugadas_comb    = None
        self._lbl_total_comb      = None
        self.lbl_countdown        = None
        self.lbl_badge_estado     = None
        self.var_pin_cobrar.set("")
        self.var_pin_anular.set("")
        self._ticket_cobrar       = None
        self._ticket_anular       = None
        self.caballos_seleccionados = []
        self._caballos_por_puesto = {1: [], 2: [], 3: [], 4: [], "box": []}
        self._pos_activa          = 1
        self.caballo_simple_sel   = None
        self.entry_num_caballo    = None
        self._lbl_caballo_sel     = None
        self.var_num_caballo.set("")
        self.entry_busq_hip       = None

        self._construir_ui()
        if hip:
            self.hipodromo_actual = hip
            self._refrescar_botones_hipodromo()
        if car:
            self.carrera_actual = car
            self.lbl_carrera_titulo.configure(
                text=f"{hip['nombre']}  ·  Carrera #{car['numero']}  ·  {car['hora']}")
            self._actualizar_vista_caballos(tipo)
            self._refrescar_carreras_rapidas()
        self._seleccionar_tipo(tipo)
        self.var_monto.set(monto)
        self._actualizar_panel_derecho()
        self._actualizar_contadores()
        self._tick()

    # ═════════════════════════════════════════════════════════════════════════
    # CONSTRUCCIÓN DE LA INTERFAZ
    # ═════════════════════════════════════════════════════════════════════════

    # --- _construir_ui ---
    def _construir_ui(self):
        T = self.T
        self.root.configure(bg=T["app"])

        barra = tk.Frame(self.root, bg=COLOR_AZUL, height=50)
        barra.pack(fill="x")
        barra.pack_propagate(False)
        tk.Label(barra, text="🏇 StableTrack Pro",
                 bg=COLOR_AZUL, fg="white", font=self.f_titulo).pack(side="left", padx=(15, 4))
        sede_txt   = self.config_app.get("sede", "Sede Principal")
        cajero_txt = _nombre_cajero(self.usuario_actual, self.config_app)
        self.lbl_sede_cajero = tk.Label(
            barra,
            text=f"  {sede_txt}  ·  {cajero_txt}",
            bg=COLOR_AZUL, fg="#BFDBFE", font=self.f_normal)
        self.lbl_sede_cajero.pack(side="left", padx=4)
        # Botón ⚙ Config solo visible para el dueño
        if self.usuario_actual.get("rol") == "dueño":
            RoundedButton(
                barra, text="⚙ Config", font=self.f_pequena,
                bg="#27408F", fg="white", app_bg=COLOR_AZUL,
                padx=8, pady=2, cursor="hand2",
                command=self._abrir_config
            ).pack(side="left", padx=6)
        # Botón de PRUEBA de modo offline — SOLO visible para el superadmin.
        if self.usuario_actual.get("rol") == "superadmin":
            self._btn_offline_test = RoundedButton(
                barra, text="📴 Offline Test", font=self.f_pequena,
                bg="#7C2D12", fg="white", app_bg=COLOR_AZUL,
                padx=8, pady=2, cursor="hand2",
                command=self._toggle_modo_prueba_offline)
            self._btn_offline_test.pack(side="left", padx=6)
        self.btn_tema = tk.Button(
            barra, text="☀" if self.modo_oscuro else "🌙",
            font=self.f_subtitulo, bg=COLOR_AZUL, fg="white",
            activebackground="#27408F", relief="flat", bd=0,
            padx=10, cursor="hand2", command=self._toggle_tema)
        self.btn_tema.pack(side="right", padx=(4, 12))
        RoundedButton(
            barra, text="Cerrar sesión", font=self.f_subtitulo,
            bg="#991B1B", fg="white", app_bg=COLOR_AZUL,
            padx=10, pady=4, cursor="hand2", command=self._cerrar_sesion
        ).pack(side="right", padx=(0, 4))
        RoundedButton(
            barra, text="Refrescar", font=self.f_subtitulo,
            bg="#27408F", fg="white", app_bg=COLOR_AZUL,
            padx=10, pady=4, cursor="hand2", command=self._refrescar_todo
        ).pack(side="right", padx=(0, 2))
        RoundedButton(
            barra, text="🖨 Reimprimir", font=self.f_subtitulo,
            bg="#27408F", fg="#93C5FD", app_bg=COLOR_AZUL,
            padx=10, pady=4, cursor="hand2", command=self._reimprimir_ultimo
        ).pack(side="right", padx=(0, 2))
        # LED de estado de API — empaquetado al final para que quede visible
        # a la derecha de los botones de acción
        self._led_colores = {
            "grey":      ("#9CA3AF", "⚪", "Verificando..."),
            "green":     ("#10B981", "🟢", "Datos en línea"),
            "yellow":    ("#F59E0B", "🟡", "Datos parciales"),
            "red":       ("#EF4444", "🔴", "Modo DEMO"),
            "cargando":  ("#3B82F6", "🔵", "Descargando carreras..."),
            "tvg_caido": ("#EF4444", "🔴", "Datos sin actualizar — reconectando"),
        }
        self._orquestador_en_curso = False
        self._datos_son_reales     = False
        led_frame = tk.Frame(barra, bg=COLOR_AZUL)
        led_frame.pack(side="right", padx=(0, 8))
        self._lbl_led = tk.Label(
            led_frame, text="⚪", bg=COLOR_AZUL, fg="#9CA3AF",
            font=self.f_subtitulo, cursor="hand2")
        self._lbl_led.pack(side="left")
        self._lbl_led_txt = tk.Label(
            led_frame, text="Verificando...", bg=COLOR_AZUL, fg="#9CA3AF",
            font=self.f_normal, cursor="hand2")
        self._lbl_led_txt.pack(side="left", padx=(3, 0))
        led_frame.bind("<Button-1>", lambda e: self._reconectar_api())
        self._lbl_led.bind("<Button-1>", lambda e: self._reconectar_api())
        self._lbl_led_txt.bind("<Button-1>", lambda e: self._reconectar_api())
        # Indicador de conexión a internet (junto al LED de API).
        self._lbl_internet = tk.Label(barra, text="🌐 —", bg=COLOR_AZUL, fg="#9CA3AF",
                                      font=self.f_normal)
        self._lbl_internet.pack(side="right", padx=(0, 10))
        self._actualizar_indicador_internet(_hay_internet())
        self.lbl_hora = tk.Label(barra, text="--:--:--", bg=COLOR_AZUL, fg="white",
                                 font=self.f_reloj)
        self.lbl_hora.pack(side="right", padx=8)
        tk.Label(barra, text=datetime.now().strftime("%d/%m/%Y"),
                 bg=COLOR_AZUL, fg="white", font=self.f_normal).pack(side="right", padx=8)

        main = tk.Frame(self.root, bg=T["app"])
        main.pack(fill="both", expand=True, padx=14, pady=14)
        main.grid_columnconfigure(0, weight=0, minsize=235)
        main.grid_columnconfigure(1, weight=1)
        main.grid_columnconfigure(2, weight=0, minsize=430)
        main.grid_rowconfigure(0, weight=1)

        # Paneles como TARJETAS REDONDEADAS (los hijos van en .inner)
        _card_izq = RoundedFrame(main, radius=16, bg=T["panel"],
                                 bordecolor=T["borde"], app_bg=T["app"],
                                 padx=10, pady=10, width=235)
        _card_izq.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.panel_izq = _card_izq.inner

        _card_centro = RoundedFrame(main, radius=16, bg=T["panel"],
                                    bordecolor=T["borde"], app_bg=T["app"],
                                    padx=12, pady=12)
        _card_centro.grid(row=0, column=1, sticky="nsew", padx=7)
        self.panel_centro = _card_centro.inner

        _card_der = RoundedFrame(main, radius=16, bg=T["panel"],
                                 bordecolor=T["borde"], app_bg=T["app"],
                                 padx=12, pady=12, width=430)
        _card_der.grid(row=0, column=2, sticky="nsew", padx=(7, 0))
        self.panel_der = _card_der.inner

        self._panel_izquierdo()
        self._panel_central()
        self._panel_derecho()
        self._registrar_atajos()


    # --- _cerrar_sesion ---
    def _cerrar_sesion(self):
        from tkinter import messagebox
        if not messagebox.askyesno("Confirmar", "¿Cerrar sesión?", parent=self.root):
            return
        for widget in self.root.winfo_children():
            widget.destroy()
        self.root.withdraw()
        nuevo_usuario = _pantalla_login(self.root)
        if nuevo_usuario is None:
            self.root.destroy()
            raise SystemExit
        self.root.deiconify()
        _lanzar_por_rol(self.root, nuevo_usuario)

    # ═════════════════════════════════════════════════════════════════════════
    # PANEL IZQUIERDO
    # ═════════════════════════════════════════════════════════════════════════

    # --- _panel_izquierdo ---
    def _panel_izquierdo(self):
        T = self.T
        tk.Label(self.panel_izq, text="HIPÓDROMOS", bg=T["panel"],
                 fg=T["titulo"], font=self.f_titulo).pack(pady=(14, 6))

        f_busq = tk.Frame(self.panel_izq, bg=T["suave"],
                          highlightbackground=T["borde"], highlightthickness=1)
        f_busq.pack(fill="x", padx=10, pady=(0, 8))
        _vcmd_hip = (self.root.register(lambda s: s.isalpha()), "%S")
        self.entry_busq_hip = tk.Entry(
            f_busq, font=self.f_normal, bg=T["suave"], fg=T["texto_sec"],
            insertbackground=T["texto"], relief="flat", highlightthickness=0,
            validate="key", validatecommand=_vcmd_hip)
        self.entry_busq_hip.insert(0, self._busq_pholder)
        self.entry_busq_hip.bind("<FocusIn>",    self._on_busq_focus_in)
        self.entry_busq_hip.bind("<FocusOut>",   self._on_busq_focus_out)
        self.entry_busq_hip.bind("<KeyRelease>", self._on_busq_key_release)
        self.entry_busq_hip.bind("<Return>",     self._on_busq_enter)
        self.entry_busq_hip.pack(fill="x", expand=True, ipady=5, padx=6)

        f_scroll = tk.Frame(self.panel_izq, bg=T["panel"])
        f_scroll.pack(fill="both", expand=True)

        vsb = tk.Scrollbar(f_scroll, orient="vertical")
        vsb.pack(side="right", fill="y")

        self._canvas_hip = tk.Canvas(f_scroll, bg=T["panel"], bd=0,
                                     highlightthickness=0,
                                     yscrollcommand=vsb.set)
        self._canvas_hip.pack(side="left", fill="both", expand=True)
        vsb.config(command=self._canvas_hip.yview)

        self.frame_hip = tk.Frame(self._canvas_hip, bg=T["panel"])
        _win_id = self._canvas_hip.create_window((0, 0), window=self.frame_hip, anchor="nw")

        def _on_frame_cfg(e):
            self._canvas_hip.configure(scrollregion=self._canvas_hip.bbox("all"))
        def _on_canvas_cfg(e):
            self._canvas_hip.itemconfig(_win_id, width=e.width)
        def _scroll_hip(e):
            self._canvas_hip.yview_scroll(int(-1 * (e.delta / 120)), "units")

        self.frame_hip.bind("<Configure>", _on_frame_cfg)
        self._canvas_hip.bind("<Configure>", _on_canvas_cfg)
        self._canvas_hip.bind("<MouseWheel>", _scroll_hip)
        self.frame_hip.bind("<MouseWheel>", _scroll_hip)

        for h in HIPODROMOS:
            primera = h["carreras"][0]["hora"] if h.get("carreras") else ""
            btn = RoundedButton(
                self.frame_hip, text=f"{h['nombre']}\n{primera}",  # hora en su línea: nunca se corta
                font=("Segoe UI", 8), bg=T["suave"], fg=T["texto"],
                anchor="w", padx=6, pady=4, cursor="hand2",
                command=lambda x=h: self._seleccionar_hipodromo(x))
            btn.pack(fill="x", padx=4, pady=1)
            btn.bind("<MouseWheel>", _scroll_hip)
            self.botones_hipodromo[h["id"]] = btn


    # --- _refrescar_botones_hipodromo ---
    def _refrescar_botones_hipodromo(self):
        T      = self.T
        nav_id = (HIPODROMOS[self._hip_idx]["id"]
                  if self._en_nav_hip and 0 <= self._hip_idx < len(HIPODROMOS)
                  else None)
        for h in HIPODROMOS:
            btn = self.botones_hipodromo.get(h["id"])
            if not btn:
                continue
            sel = self.hipodromo_actual and h["id"] == self.hipodromo_actual["id"]
            nav = nav_id and h["id"] == nav_id and not sel
            activo = any(estado_carrera(c) == "open" for c in h.get("carreras", []))
            if sel:
                bg, fg = COLOR_AZUL, "white"
            elif nav:
                bg, fg = COLOR_AMBAR, "white"
            elif activo:
                bg, fg = COLOR_VERDE, "white"
            else:
                bg, fg = "#9CA3AF", "white"
            btn.configure(bg=bg, fg=fg)


    # --- _on_busq_focus_in ---
    def _on_busq_focus_in(self, event):
        if self.entry_busq_hip.get() == self._busq_pholder:
            self.entry_busq_hip.delete(0, tk.END)
            self.entry_busq_hip.configure(fg=self.T["texto"])


    # --- _on_busq_focus_out ---
    def _on_busq_focus_out(self, event):
        if not self.entry_busq_hip.get().strip():
            self.entry_busq_hip.insert(0, self._busq_pholder)
            self.entry_busq_hip.configure(fg=self.T["texto_sec"])


    # --- _on_busq_key_release ---
    def _on_busq_key_release(self, event):
        """Filtra la lista de hipódromos según el texto del entry. Sin inserción automática."""
        if getattr(self, "_skip_filtro", False):
            return
        # Ignorar teclas de navegación/control que no cambian el contenido
        skip = {"Return", "Escape", "Up", "Down", "Tab",
                "Shift_L", "Shift_R", "Control_L", "Control_R",
                "Alt_L", "Alt_R", "F1", "F2", "F3", "F4", "F5",
                "F6", "F7", "F8", "F9", "F10", "F11", "F12"}
        if event.keysym not in skip:
            self._filtrar_hipodromos()


    # --- _on_busq_enter ---
    def _on_busq_enter(self, event=None):
        hip = None
        if self._en_nav_hip and 0 <= self._hip_idx < len(HIPODROMOS):
            hip = HIPODROMOS[self._hip_idx]
        else:
            for h in HIPODROMOS:
                btn = self.botones_hipodromo.get(h["id"])
                if btn and btn.winfo_ismapped():
                    hip = h
                    break
        if hip:
            self._skip_filtro = True
            self.entry_busq_hip.configure(validate="none")
            self.entry_busq_hip.delete(0, tk.END)
            self.entry_busq_hip.configure(validate="key", fg=self.T["texto"])
            for h in HIPODROMOS:
                btn = self.botones_hipodromo.get(h["id"])
                if btn:
                    btn.pack(fill="x", padx=10, pady=3)
            self.hipodromo_actual = hip
            self._en_nav_hip = False
            self._refrescar_botones_hipodromo()
            self._seleccionar_carrera(self._primera_carrera_abierta(hip))
            self.entry_busq_hip.focus_set()
            self.root.after(200, lambda: setattr(self, '_skip_filtro', False))
        else:
            self._skip_filtro = True
            self.entry_busq_hip.configure(validate="none")
            self.entry_busq_hip.delete(0, tk.END)
            self.entry_busq_hip.configure(validate="key", fg=self.T["texto"])
            for h in HIPODROMOS:
                btn = self.botones_hipodromo.get(h["id"])
                if btn:
                    btn.pack(fill="x", padx=10, pady=3)
            self.entry_busq_hip.focus_set()
            self.root.after(200, lambda: setattr(self, '_skip_filtro', False))
        return "break"


    # --- _filtrar_hipodromos ---
    def _filtrar_hipodromos(self):
        """Filtra los botones de hipódromos según lo que hay en el entry. Sin autocompletado."""
        if getattr(self, "_skip_filtro", False):
            return
        if not self.entry_busq_hip:
            return
        raw = self.entry_busq_hip.get()
        txt = "" if raw == self._busq_pholder else raw.strip().lower()
        for h in HIPODROMOS:
            btn = self.botones_hipodromo.get(h["id"])
            if not btn:
                continue
            palabras = h["nombre"].lower().split()
            # La BÚSQUEDA solo encuentra hipódromos ABIERTOS (con carreras abiertas),
            # para filtrar rápido los que sirven para apostar. Los terminados NO
            # aparecen al buscar: se ven bajando con el scroll (van al fondo).
            abierto = any(estado_carrera(c) == "open" for c in h.get("carreras", []))
            if not txt:
                btn.pack(fill="x", padx=10, pady=3)                 # sin búsqueda: todos
            elif abierto and any(p.startswith(txt) for p in palabras):
                btn.pack(fill="x", padx=10, pady=3)                 # buscando: solo abiertos
            else:
                btn.pack_forget()


    # --- _limpiar_busqueda_hip ---
    def _limpiar_busqueda_hip(self):
        if not self.entry_busq_hip:
            return
        try:
            self._skip_filtro = True
            self.entry_busq_hip.delete(0, tk.END)
            self.entry_busq_hip.configure(fg=self.T["texto"])
            for h in HIPODROMOS:
                btn = self.botones_hipodromo.get(h["id"])
                if btn:
                    btn.pack(fill="x", padx=10, pady=3)
            self.root.after(100, lambda: setattr(self, '_skip_filtro', False))
        except tk.TclError:
            pass

    # ═════════════════════════════════════════════════════════════════════════
    # PANEL CENTRAL
    # ═════════════════════════════════════════════════════════════════════════

    # --- _panel_central ---
    def _panel_central(self):
        T = self.T

        f_titulo_row = tk.Frame(self.panel_centro, bg=T["panel"])
        f_titulo_row.pack(fill="x", padx=10, pady=(1, 0))

        self.lbl_carrera_titulo = tk.Label(
            f_titulo_row, text="Seleccione un hipódromo",
            bg=T["panel"], fg=T["titulo"], font=self.f_titulo,
            anchor="w", pady=0)
        self.lbl_carrera_titulo.pack(side="left")

        # Countdown a la derecha PRIMERO (reserva su espacio y no se corta)
        self.lbl_countdown = tk.Label(
            f_titulo_row, text="", bg=T["panel"],
            font=("Segoe UI", 12, "bold"), anchor="e")
        self.lbl_countdown.pack(side="right", anchor="center", padx=(0, 6))

        # Círculo de estado grande, pero SIN inflar el alto de la fila
        self.lbl_badge_estado = tk.Label(
            f_titulo_row, text="", bg=T["panel"],
            font=("Segoe UI", 26, "bold"), padx=4, pady=0)
        self.lbl_badge_estado.pack(side="right", padx=(8, 6), anchor="center")

        # Botones de tipo — fila 1: apuestas simples/combinadas (F1-F6)
        frame_tipos1 = tk.Frame(self.panel_centro, bg=T["panel"])
        frame_tipos1.pack(fill="x", padx=8, pady=(1, 0))
        tipos_fila1 = ["Ganador", "Place", "Show", "Exacta", "Trifecta", "Superfecta"]
        for i, tipo in enumerate(tipos_fila1, 1):
            btn = RoundedButton(frame_tipos1, text=f"F{i} {tipo}",
                                font=("Segoe UI", 9, "bold"), radius=11,
                                bg=T["suave"], fg=T["texto"], app_bg=T["panel"],
                                padx=11, pady=4,
                                command=lambda t=tipo: self._seleccionar_tipo(t, focus_entry=True))
            btn.pack(side="left", padx=3, pady=1)
            self.botones_tipo[tipo] = btn
        # Botones de tipo — fila 2: Pick N
        frame_tipos2 = tk.Frame(self.panel_centro, bg=T["panel"])
        frame_tipos2.pack(fill="x", padx=8, pady=(0, 1))
        for i, tipo in enumerate(TIPOS_PICK, 7):
            btn = RoundedButton(frame_tipos2, text=f"F{i} {tipo}",
                                font=("Segoe UI", 9, "bold"), radius=11,
                                bg=T["suave"], fg=T["texto"], app_bg=T["panel"],
                                padx=11, pady=4,
                                command=lambda t=tipo: self._seleccionar_tipo(t, focus_entry=True))
            btn.pack(side="left", padx=3, pady=1)
            self.botones_tipo[tipo] = btn

        # Línea de ayuda / aviso
        f_info = tk.Frame(self.panel_centro, bg=T["panel"], height=16)
        f_info.pack(fill="x", padx=10)
        f_info.pack_propagate(False)
        self.lbl_ayuda_tipo = tk.Label(f_info, text="",
                                       bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena)
        self.lbl_ayuda_tipo.pack(side="left", anchor="w")
        self.lbl_aviso = tk.Label(f_info, text="",
                                  bg=T["panel"], fg=COLOR_ROJO, font=self.f_pequena)
        self.lbl_aviso.pack(side="left", padx=(8, 0), anchor="w")

        # Carreras rápidas — fijado al fondo
        self.frame_carreras_rapidas = tk.Frame(self.panel_centro, bg=T["suave"],
                                               highlightbackground=T["borde"],
                                               highlightthickness=1)
        self.frame_carreras_rapidas.pack(side="bottom", fill="x", padx=2, pady=(0, 6))

        # Barra inferior (checkboxes info / número caballo) — encima de carreras
        self.frame_posiciones = tk.Frame(self.panel_centro, bg=T["panel"])
        self.frame_posiciones.pack(side="bottom", fill="x", padx=2, pady=(0, 2))

        # Área de tabla — ocupa espacio restante
        self.frame_caballos = tk.Frame(self.panel_centro, bg=T["panel"])
        self.frame_caballos.pack(fill="both", expand=True, padx=2, pady=2)


    # --- _refrescar_carreras_rapidas ---
    def _bg_carrera_rapida(self, c):
        """Color del botón de carrera rápida según su estado (verde=abierta,
        naranja=suspendida, rojo=en proceso sin resultados, gris=con resultados)."""
        est = estado_carrera(c)
        cerrada_local = (est != "open") or carrera_cerrada_para_local(c, getattr(self, "local_id", None))
        if _carrera_suspendida(c.get("track_codigo", ""), c.get("numero", 0)):
            return COLOR_NARANJA
        if not cerrada_local:
            return COLOR_VERDE
        if not (c.get("_posiciones") or c.get("_resultado")):
            return COLOR_CORRIENDO   # cerrada/en proceso, sin resultados aún
        return "#9CA3AF"             # terminada con resultados

    def _refrescar_carreras_rapidas(self):
        if not self.frame_carreras_rapidas:
            return
        if not self.hipodromo_actual:
            for w in self.frame_carreras_rapidas.winfo_children():
                w.destroy()
            self._crr_btns = {}; self._crr_sig = None
            return
        T     = self.T
        otras = [c for c in self.hipodromo_actual["carreras"]
                 if not self.carrera_actual or c["id"] != self.carrera_actual["id"]]

        n = len(otras)
        usar_scroll = n > 6
        sig = (tuple(c["id"] for c in otras), usar_scroll)

        # FAST PATH: misma lista de carreras → solo actualizar el COLOR de cada botón
        # en su sitio. Evita el parpadeo de destruir/recrear todos los botones en cada
        # cambio de estado (era el "glitch raro" al refrescar).
        if sig == getattr(self, "_crr_sig", None) and getattr(self, "_crr_btns", None):
            try:
                if all(b.winfo_exists() for b in self._crr_btns.values()):
                    for c in otras:
                        b = self._crr_btns.get(c["id"])
                        if b is not None:
                            nb = self._bg_carrera_rapida(c)
                            if b.cget("bg") != nb:
                                b.configure(bg=nb)
                    return
            except tk.TclError:
                pass

        # REBUILD completo (cambió la lista de carreras, el hipódromo, o primer render).
        for w in self.frame_carreras_rapidas.winfo_children():
            w.destroy()
        self._crr_btns = {}
        self._crr_sig  = sig
        if not otras:
            tk.Label(self.frame_carreras_rapidas, text=" No hay más carreras.",
                     bg=T["suave"], fg=T["texto_sec"], font=self.f_mini
                     ).pack(side="left", padx=8, pady=6)
            return
        # Hasta 6 botones caben cómodos sin scroll. Con más de 6, se activa el
        # scroll horizontal y los botones se hacen ligeramente más pequeños.
        if n <= 6:
            btn_font = ("Segoe UI", 9, "bold")
            btn_padx, btn_pady, lbl_size = 9, 3, 7
            usar_scroll = False
        else:
            btn_font = ("Segoe UI", 8, "bold")
            btn_padx, btn_pady, lbl_size = 6, 2, 6
            usar_scroll = True

        # Fila superior: "Carreras:" + botones EN LA MISMA LÍNEA (alineados).
        # La barra de scroll horizontal va DEBAJO (no empuja los botones).
        fila = tk.Frame(self.frame_carreras_rapidas, bg=T["suave"])
        fila.pack(side="top", fill="x")
        tk.Label(fila, text=" Carreras:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_mini).pack(side="left", padx=(6, 2))

        if usar_scroll:
            canvas = tk.Canvas(fila, bg=T["suave"], height=30, bd=0,
                               highlightthickness=0)
            hsb = tk.Scrollbar(self.frame_carreras_rapidas, orient="horizontal",
                               command=canvas.xview)
            canvas.configure(xscrollcommand=hsb.set)
            canvas.pack(side="left", fill="x", expand=True)
            hsb.pack(side="top", fill="x")
            contenedor = tk.Frame(canvas, bg=T["suave"])
            win_id = canvas.create_window((0, 0), window=contenedor, anchor="w")
            def _cfg_scroll(e):
                canvas.configure(scrollregion=canvas.bbox("all"))
                canvas.coords(win_id, 0, e.height // 2)
            canvas.bind("<Configure>", _cfg_scroll)
            contenedor.bind("<Configure>",
                            lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
            canvas.bind("<MouseWheel>",
                        lambda e: canvas.xview_scroll(int(-1*(e.delta/120)), "units"))
        else:
            contenedor = fila

        # El COLOR del botón indica el estado (verde=abierta, naranja=suspendida,
        # rojo=en proceso, gris=con resultados). Cada botón se guarda en _crr_btns
        # para poder actualizar SOLO su color luego, sin recrearlo (fast path).
        for c in otras:
            btn = RoundedButton(contenedor, text=f"#{c['numero']}  {c['hora']}",
                            font=btn_font, bg=self._bg_carrera_rapida(c), fg="white",
                            padx=btn_padx, pady=btn_pady, cursor="hand2",
                            command=lambda x=c: self._seleccionar_carrera(x))
            btn.pack(side="left", padx=2, pady=2)
            self._crr_btns[c["id"]] = btn

    # ═════════════════════════════════════════════════════════════════════════
    # PANEL DERECHO
    # ═════════════════════════════════════════════════════════════════════════

    # --- _panel_derecho ---
    def _panel_derecho(self):
        T = self.T

        # Pie siempre visible (pack side=bottom primero)
        f_pie = tk.Frame(self.panel_der, bg=T["suave"],
                         highlightbackground=T["borde"], highlightthickness=1)
        f_pie.pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        for col in range(3):
            f_pie.grid_columnconfigure(col, weight=1)

        self.lbl_emitidos = tk.Label(f_pie, text="EMITIDOS\n0",
                                     bg=T["suave"], fg=T["titulo"],
                                     font=self.f_normal_bold, justify="center")
        self.lbl_emitidos.grid(row=0, column=0, padx=8, pady=6)
        tk.Frame(f_pie, bg=T["borde"], width=1).grid(row=0, column=1, sticky="ns", pady=6)
        self.lbl_anulados = tk.Label(f_pie, text="ANULADOS\n0",
                                     bg=T["suave"], fg=COLOR_ROJO,
                                     font=self.f_normal_bold, justify="center")
        self.lbl_anulados.grid(row=0, column=1, padx=8, pady=6)
        self.lbl_pagados = tk.Label(f_pie, text="PAGADOS\n0",
                                    bg=T["suave"], fg=COLOR_VERDE,
                                    font=self.f_normal_bold, justify="center")
        self.lbl_pagados.grid(row=0, column=2, padx=8, pady=6)

        RoundedButton(self.panel_der, text="📋  VER HISTORIAL DE TICKETS",
                      font=self.f_normal_bold, radius=14, bg=COLOR_AZUL, fg="white",
                      app_bg=T["panel"], padx=12, pady=9,
                      command=self._abrir_ventana_historial
                      ).pack(side="bottom", fill="x", padx=14, pady=(0, 6))

        # Contenido principal
        content = tk.Frame(self.panel_der, bg=T["panel"])
        content.pack(fill="both", expand=True, padx=14, pady=(10, 4))

        tk.Label(content,
                 text=f"MONTO DE LA APUESTA  (mín. {formato_monto(MONTO_MINIMO)})",
                 bg=T["panel"], fg=T["titulo"], font=self.f_subtitulo).pack(anchor="w")

        fila_entry = tk.Frame(content, bg=T["borde"], padx=1, pady=1)
        fila_entry.pack(fill="x", pady=(4, 2))
        inner = tk.Frame(fila_entry, bg=T["suave"])
        inner.pack(fill="x")
        tk.Label(inner, text="$", bg=T["suave"], fg=T["titulo"],
                 font=self.f_monto).pack(side="left", padx=(10, 2))
        self.entry_monto = tk.Entry(
            inner, font=self.f_monto, textvariable=self.var_monto,
            bg=T["suave"], fg=T["texto"], insertbackground=T["texto"],
            relief="flat", justify="right", highlightthickness=0)
        self.entry_monto.pack(side="left", fill="x", expand=True, padx=(2, 10), ipady=6)
        self.entry_monto.bind("<Return>", lambda e: self._emitir_directo())

        fila_btns = tk.Frame(content, bg=T["panel"])
        fila_btns.pack(fill="x", pady=2)
        for i in range(6):
            fila_btns.grid_columnconfigure(i, weight=1)
        for i, (txt, val) in enumerate([("+2k", 2000), ("+5k", 5000), ("+10k", 10000),
                                         ("+50k", 50000), ("+100k", 100000)]):
            RoundedButton(fila_btns, text=txt, font=self.f_normal_bold, radius=12,
                          bg=COLOR_AZUL, fg="white", app_bg=T["panel"], padx=6, pady=8,
                          command=lambda v=val: self._sumar_monto(v)
                          ).grid(row=0, column=i, padx=2, sticky="ew")
        RoundedButton(fila_btns, text="CLR", font=self.f_normal_bold, radius=12,
                      bg=COLOR_ROJO, fg="white", app_bg=T["panel"], padx=6, pady=8,
                      command=self._limpiar_monto
                      ).grid(row=0, column=5, padx=2, sticky="ew")

        tk.Frame(content, bg=T["borde"], height=1).pack(fill="x", pady=3)

        tk.Label(content, text="TICKET EN CURSO", bg=T["panel"],
                 fg=T["titulo"], font=self.f_subtitulo).pack(anchor="w")
        self.lbl_resumen = tk.Label(
            content, text="", bg=T["suave"], fg=T["texto_sec"],
            font=self.f_pequena, justify="left", anchor="nw", padx=10, pady=3,
            wraplength=370, height=4)
        self.lbl_resumen.pack(fill="x", pady=(3, 2))

        fila_premio = tk.Frame(content, bg=T["panel"])
        fila_premio.pack(fill="x")
        tk.Label(fila_premio, text="PREMIO ESTIMADO:", bg=T["panel"],
                 fg=T["titulo"], font=self.f_subtitulo).pack(side="left")
        self.lbl_premio = tk.Label(fila_premio, text=formato_monto(0),
                                   bg=T["panel"], fg=T["premio"], font=self.f_premio)
        self.lbl_premio.pack(side="right")

        self.btn_emitir = RoundedButton(
            content, text="EMITIR TICKET  [Enter]", font=self.f_emitir, radius=16,
            bg=T["deshab"], fg="white", app_bg=T["panel"], padx=14, pady=10,
            command=self._emitir_directo)
        self.btn_emitir._state = "disabled"
        self.btn_emitir.pack(fill="x", pady=(6, 1))

        self.lbl_estado = tk.Label(content, text="", bg=T["panel"],
                                   fg=T["texto_sec"], font=self.f_pequena, wraplength=460)
        self.lbl_estado.pack()

        tk.Frame(content, bg=T["borde"], height=1).pack(fill="x", pady=3)
        self._construir_panel_gestion(content)
        tk.Frame(content, bg=T["borde"], height=1).pack(fill="x", pady=3)


    # --- _construir_panel_gestion ---
    def _construir_panel_gestion(self, parent):
        T  = self.T
        bg = T["suave"]
        f  = tk.Frame(parent, bg=T["panel"])
        f.pack(fill="x")
        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)

        fc = tk.Frame(f, bg=bg, padx=8, pady=6)
        fc.grid(row=0, column=0, sticky="nsew", padx=(0, 3))
        tk.Label(fc, text="COBRAR TICKET", bg=bg,
                 fg=COLOR_VERDE_OSCURO, font=self.f_normal_bold).pack(anchor="w")
        tk.Label(fc, text="Ingrese PIN (4 dígitos):", bg=bg,
                 fg=T["texto_sec"], font=self.f_mini).pack(anchor="w", pady=(4, 1))
        fila_c = tk.Frame(fc, bg=bg)
        fila_c.pack(fill="x", pady=(0, 2))
        self.entry_pin_cobrar = tk.Entry(
            fila_c, font=self.f_normal_bold, textvariable=self.var_pin_cobrar,
            bg=T["panel"], fg=T["texto"], insertbackground=T["texto"],
            width=10, justify="center", highlightthickness=2,
            highlightbackground=T["borde"], highlightcolor=COLOR_VERDE, relief="flat")
        # BUSCAR pegado a la derecha; el campo del PIN se estira y queda largo.
        RoundedButton(fila_c, text="BUSCAR", font=self.f_normal_bold, radius=11,
                      bg=COLOR_AZUL, fg="white", app_bg=bg, padx=10, pady=6,
                      command=self._buscar_cobro).pack(side="right")
        self.entry_pin_cobrar.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
        self.lbl_res_cobrar = tk.Label(
            fc, text="", bg=bg, fg=T["texto_sec"],
            font=self.f_mini, justify="left", anchor="nw", wraplength=185)
        self.lbl_res_cobrar.pack(fill="x", pady=(2, 4))
        self.btn_pagar = RoundedButton(
            fc, text="PAGAR", font=self.f_normal_bold, radius=12,
            bg=T["deshab"], fg="white", app_bg=bg, padx=10, pady=8,
            command=self._pagar_ticket)
        self.btn_pagar._state = "disabled"
        self.btn_pagar.pack(fill="x")

        fa = tk.Frame(f, bg=bg, padx=8, pady=6)
        fa.grid(row=0, column=1, sticky="nsew", padx=(3, 0))
        tk.Label(fa, text="ANULAR TICKET", bg=bg,
                 fg=COLOR_ROJO, font=self.f_normal_bold).pack(anchor="w")
        tk.Label(fa, text="Ingrese PIN (4 dígitos):", bg=bg,
                 fg=T["texto_sec"], font=self.f_mini).pack(anchor="w", pady=(4, 1))
        fila_a = tk.Frame(fa, bg=bg)
        fila_a.pack(fill="x", pady=(0, 2))
        self.entry_pin_anular = tk.Entry(
            fila_a, font=self.f_normal_bold, textvariable=self.var_pin_anular,
            bg=T["panel"], fg=T["texto"], insertbackground=T["texto"],
            width=10, justify="center", highlightthickness=2,
            highlightbackground=T["borde"], highlightcolor=COLOR_ROJO, relief="flat")
        # BUSCAR pegado a la derecha; el campo del PIN se estira y queda largo.
        RoundedButton(fila_a, text="BUSCAR", font=self.f_normal_bold, radius=11,
                      bg=COLOR_AZUL, fg="white", app_bg=bg, padx=10, pady=6,
                      command=self._buscar_anulacion).pack(side="right")
        self.entry_pin_anular.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
        self.lbl_res_anular = tk.Label(
            fa, text="", bg=bg, fg=T["texto_sec"],
            font=self.f_mini, justify="left", anchor="nw", wraplength=185)
        self.lbl_res_anular.pack(fill="x", pady=(2, 4))
        self.btn_anular_gestion = RoundedButton(
            fa, text="ANULAR", font=self.f_normal_bold, radius=12,
            bg=T["deshab"], fg="white", app_bg=bg, padx=10, pady=8,
            command=self._anular_ticket_gestion)
        self.btn_anular_gestion._state = "disabled"
        self.btn_anular_gestion.pack(fill="x")

    # ═════════════════════════════════════════════════════════════════════════
    # COBRAR / ANULAR
    # ═════════════════════════════════════════════════════════════════════════

    # --- _modal_resultado ---
    def _modal_resultado(self, mensaje: str, color: str):
        """Modal informativo. Enlaza <Return> con delay para que el Enter que lo abrió no lo cierre."""
        T   = self.T
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Resultado")
        dlg.configure(bg=T["fondo"])
        dlg.resizable(False, False)
        tk.Label(dlg, text=mensaje, bg=T["fondo"], fg=color,
                 font=self.f_subtitulo, wraplength=360,
                 justify="center", pady=20).pack(padx=32)
        btn = RoundedButton(dlg, text="ACEPTAR", font=self.f_normal_bold,
                        bg=COLOR_AZUL, fg="white",
                        padx=24, pady=8, cursor="hand2",
                        command=dlg.destroy)
        btn.pack(pady=(0, 20))
        dlg.bind("<Return>", lambda e: dlg.destroy())
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        x = self.root.winfo_x() + (self.root.winfo_width()  - w) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")
        dlg.deiconify()
        dlg.grab_set()
        btn.focus_set()


    # --- _modal_anulacion_confirmar ---
    def _modal_anulacion_confirmar(self, ticket, monto: str):
        T   = self.T
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Confirmar anulación")
        dlg.configure(bg=T["fondo"])
        dlg.resizable(False, False)
        tk.Label(dlg, text=f"¿Anular ticket {ticket['codigo']} por {monto}?",
                 bg=T["fondo"], fg=T["texto"], font=self.f_subtitulo,
                 wraplength=360, justify="center", pady=20).pack(padx=32)
        btns = tk.Frame(dlg, bg=T["fondo"])
        btns.pack(pady=(0, 20))
        def confirmar():
            dlg.destroy()
            self._anular_ticket_gestion()
        btn_anular = RoundedButton(btns, text="ANULAR", font=self.f_normal_bold,
                               bg=COLOR_ROJO, fg="white", app_bg=T["fondo"],
                               padx=20, pady=8, cursor="hand2",
                               command=confirmar)
        btn_anular.pack(side="left", padx=(0, 10))
        RoundedButton(btns, text="CANCELAR  [Esc]", font=self.f_normal_bold,
                  bg=T["deshab"], fg="white", app_bg=T["fondo"],
                  padx=14, pady=8, cursor="hand2",
                  command=dlg.destroy).pack(side="left")
        dlg.bind("<Return>", lambda e: confirmar())
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.update_idletasks()
        w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        x = self.root.winfo_x() + (self.root.winfo_width()  - w) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")
        dlg.deiconify()
        dlg.grab_set()
        btn_anular.focus_set()


    # --- _abrir_modal_detalle ---
    def _abrir_modal_detalle(self, ticket):
        T = self.T
        # El detalle se abre DESDE el historial, así que debe ser transient del
        # HISTORIAL (no de la ventana principal). Si fuera transient de la principal,
        # al cerrar el detalle el foco volvía a la principal y el historial quedaba
        # detrás / parecía cerrarse. Con el padre correcto, solo se cierra el detalle.
        parent = self.root
        hv = getattr(self, "_ventana_historial", None)
        if hv is not None and hv.winfo_exists():
            parent = hv
        modal = tk.Toplevel(parent)
        modal.title(f"Detalle — {ticket['codigo']}")
        modal.configure(bg=T["app"])
        modal.resizable(False, False)
        modal.transient(parent)
        modal.grab_set()
        ancho, alto = 480, 480
        x = parent.winfo_x() + (parent.winfo_width()  - ancho) // 2
        y = parent.winfo_y() + (parent.winfo_height() - alto)  // 2
        modal.geometry(f"{ancho}x{alto}+{x}+{y}")
        tk.Label(modal, text="🎫 Detalle del ticket", bg=COLOR_AZUL, fg="white",
                 font=self.f_titulo, pady=10).pack(fill="x")
        _dcard = RoundedFrame(modal, radius=12, bg=T["panel"], bordecolor=T["borde"],
                              app_bg=T["app"], padx=16, pady=12)
        _dcard.pack(fill="both", expand=True, padx=16, pady=(12, 6))
        frame = _dcard.inner
        estado_txt, estado_color = self._estado_ticket_display(ticket)
        jugadas   = ticket.get("jugadas", 1)
        monto_lbl = (f"{formato_monto(ticket['apuesta_unitaria'])} × {jugadas} jugadas"
                     f" = {formato_monto(ticket['total_apuesta'])}"
                     if jugadas > 1 else formato_monto(ticket["monto"]))
        for etq, val, col in [
            ("Ticket #:",  ticket["codigo"],  T["titulo"]),
            ("Fecha:",     ticket["fecha"],   T["texto"]),
            ("Carrera:",   ticket["carrera"], T["texto"]),
            ("Tipo:",      ticket["tipo"],    T["texto"]),
            ("Caballos:", "\n".join(
                f"#{c['num']} {c['nombre']} ({_fmt_odds(c)})"
                for c in ticket["caballos"]), T["texto"]),
            ("Apuesta:",   monto_lbl,         T["texto"]),
            ("Premio est.", formato_monto(ticket["premio"]), T["premio"]),
            ("Estado:",    estado_txt,        estado_color),
        ]:
            row = tk.Frame(frame, bg=T["panel"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text=etq, bg=T["panel"], fg=T["texto_sec"],
                     font=self.f_pequena, width=12, anchor="nw").pack(side="left")
            tk.Label(row, text=val, bg=T["panel"], fg=col,
                     font=self.f_normal, anchor="w", justify="left",
                     wraplength=320).pack(side="left")
        tk.Frame(frame, bg=T["borde"], height=1).pack(fill="x", pady=6)
        tk.Label(frame, text="Use COBRAR o ANULAR con el PIN del cliente.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena).pack()
        RoundedButton(modal, text="Cerrar", font=self.f_subtitulo,
                  bg=T["suave"], fg=T["texto"],
                  pady=10, cursor="hand2",
                  command=modal.destroy).pack(fill="x", padx=20, pady=(0, 14))

    # ═════════════════════════════════════════════════════════════════════════
    # SELECCIÓN HIPÓDROMO / CARRERA / TIPO
    # ═════════════════════════════════════════════════════════════════════════

    # --- _seleccionar_tipo ---
    def _seleccionar_tipo(self, tipo, focus_entry=False):
        T   = self.T
        # Verificar disponibilidad para la carrera actual
        disponibles = set(
            self.carrera_actual.get("tipos_disponibles", TIPOS_APUESTA)
            if self.carrera_actual else TIPOS_APUESTA
        )
        if tipo not in disponibles:
            self._mostrar_aviso("Este tipo de apuesta no está disponible para esta carrera")
            return
        self.tipo_apuesta.set(tipo)
        self._refrescar_botones_tipo()

        if tipo in TIPOS_COMBINADOS:
            self._caballos_por_puesto   = {1: [], 2: [], 3: [], 4: [], "box": []}
            self._chk_vars              = {}
            self.caballos_seleccionados = []
            self.lbl_ayuda_tipo.configure(
                text="Mouse → marcar posición · TAB → monto · Enter → emitir")
        elif tipo in TIPOS_PICK:
            self._pick_selecciones = {}
            self._pick_entries     = []
            self.caballos_seleccionados = []
            self.caballo_simple_sel     = None
            n = PICK_CARRERAS[tipo]
            self.lbl_ayuda_tipo.configure(
                text=f"Seleccione {n} carreras consecutivas · 1 caballo por carrera · Enter → siguiente")
        else:
            self.caballos_seleccionados = []
            self.caballo_simple_sel     = None
            self.var_num_caballo.set("")
            self.lbl_ayuda_tipo.configure(
                text="Escriba el N° del caballo y pulse Enter → monto → Enter")

        self._actualizar_vista_caballos(tipo)
        self._actualizar_panel_derecho()

        if focus_entry and tipo not in TIPOS_COMBINADOS:
            self.root.after(10, self._focus_num_caballo)


    # --- _refrescar_botones_tipo ---
    def _refrescar_botones_tipo(self):
        """Marca en verde los tipos disponibles para la carrera actual y en gris los demás."""
        T = self.T
        disponibles = set(
            self.carrera_actual.get("tipos_disponibles", TIPOS_APUESTA)
            if self.carrera_actual else TIPOS_APUESTA
        )
        tipo_actual = self.tipo_apuesta.get()
        for tipo, btn in self.botones_tipo.items():
            activo     = tipo == tipo_actual
            habilitado = tipo in disponibles
            if activo:
                bg = COLOR_AZUL; fg = "white"; cursor = "hand2"
                cmd = lambda t=tipo: self._seleccionar_tipo(t)
            elif habilitado:
                bg = COLOR_VERDE; fg = "white"; cursor = "hand2"
                cmd = lambda t=tipo: self._seleccionar_tipo(t)
            else:
                bg = T["deshab"]; fg = "white"; cursor = "arrow"
                cmd = lambda: None   # no disponible → silencioso
            btn.configure(bg=bg, fg=fg, cursor=cursor, command=cmd)


    # --- _focus_num_caballo ---
    def _focus_num_caballo(self):
        try:
            if self.entry_num_caballo:
                self.entry_num_caballo.focus_set()
        except tk.TclError:
            pass


    # --- _focus_busq_hip_entry ---
    def _focus_busq_hip_entry(self):
        try:
            if self.entry_busq_hip:
                self.entry_busq_hip.focus_set()
        except tk.TclError:
            pass

    # ═════════════════════════════════════════════════════════════════════════
    # ROUTING
    # ═════════════════════════════════════════════════════════════════════════

    # --- _actualizar_vista_caballos ---
    def _actualizar_vista_caballos(self, tipo):
        # Carrera SUSPENDIDA: no hay apuestas ni resultados → aviso claro de reembolso.
        if (self.carrera_actual
                and _carrera_suspendida(self.carrera_actual.get("track_codigo", ""),
                                        self.carrera_actual.get("numero"))):
            self._render_suspendida()
            return
        # Si la carrera ya terminó y hay resultado, SIEMPRE mostrar resultados
        # (sin importar el tipo de apuesta): no tiene sentido mostrar checkboxes.
        if (self.carrera_actual
                and estado_carrera(self.carrera_actual) == "finished"
                and self.carrera_actual.get("_resultado")):
            self._crear_vista_simple()   # detecta el resultado y renderiza la tabla
            return
        if tipo in TIPOS_COMBINADOS:
            self._crear_tabla_combinada(tipo)
            self._construir_barra_combinada(tipo)
        elif tipo in TIPOS_PICK:
            self._crear_vista_pick(tipo)
        else:
            self._crear_vista_simple()

    def _render_suspendida(self):
        T = self.T
        for w in self.frame_caballos.winfo_children():
            w.destroy()
        f = tk.Frame(self.frame_caballos, bg=T["panel"])
        f.pack(fill="both", expand=True, padx=6, pady=6)
        tk.Label(f, text="🚫 CARRERA SUSPENDIDA", bg=T["panel"], fg=COLOR_NARANJA,
                 font=("Segoe UI", 18, "bold")).pack(pady=(50, 10))
        tk.Label(f, text="Esta carrera fue suspendida o cancelada.\n\n"
                 "Se DEVUELVE el dinero de todos sus tickets (reembolso total).\n"
                 "Ya no acepta apuestas.",
                 bg=T["panel"], fg=T["texto"], font=("Segoe UI", 12),
                 justify="center").pack()

    # ═════════════════════════════════════════════════════════════════════════
    # VISTA DE RESULTADOS (orden de llegada + dividendos, desde TVG)
    # ═════════════════════════════════════════════════════════════════════════

    # --- _render_resultados ---
    def _render_resultados(self):
        T   = self.T
        res = self.carrera_actual.get("_resultado", [])
        # Construir la lista COMPLETA: colocados (con puesto/dividendos) primero,
        # y luego el resto del campo (TVG solo publica dividendos de los primeros).
        colocados = {r["num"] for r in res}
        filas = list(res)
        for cab in self.carrera_actual.get("caballos", []):
            if str(cab["num"]) not in colocados:
                filas.append({"pos": None, "num": str(cab["num"]),
                              "nombre": cab["nombre"], "win": 0, "place": 0, "show": 0})

        # Igual que la lista de caballos: hasta 12 filas rellenan el cuadro (crecen
        # para llenar el alto). Con más de 12, se activa el scroll vertical.
        usar_scroll = len(filas) > 12
        if usar_scroll:
            outer = tk.Frame(self.frame_caballos, bg=T["panel"])
            outer.pack(fill="both", expand=True, padx=6, pady=(2, 2))
            canvas = tk.Canvas(outer, bg=T["panel"], highlightthickness=0)
            vsb = tk.Scrollbar(outer, orient="vertical", command=canvas.yview)
            vsb.pack(side="right", fill="y")
            canvas.configure(yscrollcommand=vsb.set)
            cont = tk.Frame(canvas, bg=T["panel"])
            _win = canvas.create_window((0, 0), window=cont, anchor="nw")
            cont.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
            canvas.bind("<Configure>", lambda e: canvas.itemconfig(_win, width=e.width))
            canvas.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1*(e.delta/120)), "units"))
            canvas.pack(side="left", fill="both", expand=True)
        else:
            cont = tk.Frame(self.frame_caballos, bg=T["panel"])
            cont.pack(fill="both", expand=True, padx=6, pady=(2, 2))
        cont.grid_columnconfigure(2, weight=1)

        # Cabeceras: POS | N° | CABALLO | $2 WIN | $2 PLACE | $2 SHOW
        hdrs = [("POS", 6), ("N°", 5), ("CABALLO", 0),
                ("$2 WIN", 9), ("$2 PLACE", 9), ("$2 SHOW", 9)]
        for ci, (h, w) in enumerate(hdrs):
            tk.Label(cont, text=h, bg=COLOR_AZUL, fg="white", font=self.f_tabla_hdr,
                     pady=5, padx=4, anchor="w" if ci == 2 else "center",
                     width=w if w else 0).grid(row=0, column=ci, sticky="nsew",
                     padx=(0, 1) if ci < 5 else 0, pady=(0, 1))

        _col_pos = {1: "#B91C1C", 2: "#6D28D9", 3: "#0D9488", 4: "#B45309"}
        for ri, r in enumerate(filas, start=1):
            bg_row = T["suave"] if ri % 2 == 0 else T["panel"]
            if usar_scroll:
                cont.grid_rowconfigure(ri, minsize=24)
            else:
                # sin scroll: las filas se reparten el alto y llenan el cuadro
                cont.grid_rowconfigure(ri, weight=1, minsize=24)
            if r["pos"]:
                pcol = _col_pos.get(r["pos"], T["titulo"])
                tk.Label(cont, text=f"{r['pos']}°", bg=pcol, fg="white",
                         font=self.f_tabla_hdr, pady=2, anchor="center"
                         ).grid(row=ri, column=0, sticky="nsew", padx=(0, 1), pady=(0, 1))
            else:
                tk.Label(cont, text="—", bg=bg_row, fg=T["texto_sec"],
                         font=self.f_tabla_hdr, pady=2, anchor="center"
                         ).grid(row=ri, column=0, sticky="nsew", padx=(0, 1), pady=(0, 1))
            tk.Label(cont, text=f"#{r['num']}", bg=bg_row, fg=T["titulo"],
                     font=self.f_tabla_hdr, pady=2, anchor="center"
                     ).grid(row=ri, column=1, sticky="nsew", padx=(0, 1))
            tk.Label(cont, text=r["nombre"], bg=bg_row, fg=T["texto"],
                     font=self.f_tabla, pady=2, anchor="w", padx=6
                     ).grid(row=ri, column=2, sticky="nsew", padx=(0, 1))
            for ci, key in enumerate(["win", "place", "show"], start=3):
                val = r[key]
                txt = f"${val:.2f}" if val else "—"
                tk.Label(cont, text=txt, bg=bg_row,
                         fg=T["premio"] if val else T["texto_sec"],
                         font=self.f_tabla_hdr, pady=2, anchor="center"
                         ).grid(row=ri, column=ci, sticky="nsew",
                                padx=(0, 1) if ci < 5 else 0)

        # Barra inferior: limpiar (no hay apuesta en carrera terminada)
        for w in self.frame_posiciones.winfo_children():
            w.destroy()
        tk.Label(self.frame_posiciones,
                 text="  Carrera finalizada — dividendos oficiales por $2",
                 bg=T["suave"], fg=T["texto_sec"], font=self.f_pequena
                 ).pack(fill="x", ipady=6)

    # ═════════════════════════════════════════════════════════════════════════
    # VISTA SIMPLE (F1 Ganador / F2 Place / F3 Show)
    # Flujo: N° caballo [Enter] → monto en panel der [Enter] → emitir
    # ═════════════════════════════════════════════════════════════════════════

    # --- _crear_vista_simple ---
    def _crear_vista_simple(self):
        for w in self.frame_caballos.winfo_children():
            w.destroy()
        for w in self.frame_posiciones.winfo_children():
            w.destroy()
        self.entry_num_caballo = None
        self._lbl_caballo_sel  = None

        if not self.carrera_actual:
            return

        # Si la carrera ya terminó y hay resultado de TVG → mostrar RESULTADOS
        if (estado_carrera(self.carrera_actual) == "finished"
                and self.carrera_actual.get("_resultado")):
            self._render_resultados()
            return

        T    = self.T
        cabs = self.carrera_actual["caballos"]
        # Hasta 12 caballos caben sin scroll (las filas se reparten el alto y
        # llenan el cuadro). Con MÁS de 12, se activa el scroll vertical.
        usar_scroll = len(cabs) > 12

        # ── Tabla informativa (solo lectura) ──────────────────────────────────
        if usar_scroll:
            _cv  = tk.Canvas(self.frame_caballos, bg=T["panel"], highlightthickness=0)
            _vsb = tk.Scrollbar(self.frame_caballos, orient="vertical", command=_cv.yview)
            _cv.configure(yscrollcommand=_vsb.set)
            _vsb.pack(side="right", fill="y")
            _cv.pack(side="left", fill="both", expand=True)
            f_tabla = tk.Frame(_cv, bg=T["panel"])
            _win = _cv.create_window((0, 0), window=f_tabla, anchor="nw")
            f_tabla.bind("<Configure>", lambda e: _cv.configure(scrollregion=_cv.bbox("all")))
            _cv.bind("<Configure>", lambda e: _cv.itemconfig(_win, width=e.width))
            _cv.bind("<MouseWheel>", lambda e: _cv.yview_scroll(int(-1*(e.delta/120)), "units"))
        else:
            f_tabla = tk.Frame(self.frame_caballos, bg=T["panel"])
            f_tabla.pack(fill="both", expand=True, padx=4, pady=(2, 2))
        f_tabla.grid_columnconfigure(1, weight=1)

        # Cabeceras
        for col_i, (hdr, ancho) in enumerate(
                [("N°", 4), ("NOMBRE", 0), ("ODDS", 7), ("ESTADO", 8)]):
            tk.Label(f_tabla, text=hdr, bg=COLOR_AZUL, fg="white",
                     font=self.f_tabla_hdr, pady=2, padx=4,
                     anchor="w" if col_i == 1 else "center",
                     width=ancho if ancho else 0
                     ).grid(row=0, column=col_i, sticky="nsew",
                            padx=(0, 1) if col_i < 3 else 0)

        # Cargar posiciones de llegada si la carrera ya terminó
        car_terminada = estado_carrera(self.carrera_actual) == "finished"
        # Orden de llegada SOLO desde TVG (_aplicar_resultados_tvg). No leer de la
        # DB: puede tener resultados mal fechados de días anteriores.
        posiciones: dict[str, str] = {}  # horse_num_str -> "1°", "2°", etc.
        if car_terminada:
            posiciones = self.carrera_actual.get("_posiciones", {})

        # Filas de caballos. Cada fila lleva peso para REPARTIR el alto disponible:
        # con pocos caballos las filas crecen y llenan el cuadro; con muchos (hasta
        # ~12) se ajustan y siguen cabiendo sin scroll.
        self._lbl_odds_tabla: dict[int, tk.Label] = {}
        for row_i, cab in enumerate(cabs, start=1):
            if not usar_scroll:
                # sin scroll: las filas se reparten el alto y llenan el cuadro
                f_tabla.grid_rowconfigure(row_i, weight=1, minsize=24)
            retirado = cab.get("retirado", False)
            bg_row   = T["suave"] if row_i % 2 == 0 else T["panel"]
            col_txt  = T["texto_sec"] if retirado else T["texto"]

            tk.Label(f_tabla, text=f"#{cab['num']:>2}", bg=bg_row,
                     fg=T["texto_sec"] if retirado else T["titulo"],
                     font=self.f_tabla_hdr, pady=1, anchor="center"
                     ).grid(row=row_i, column=0, sticky="nsew", padx=(0, 1))

            tk.Label(f_tabla, text=cab["nombre"], bg=bg_row, fg=col_txt,
                     font=self.f_tabla_tachado if retirado else self.f_tabla,
                     pady=1, anchor="w", padx=6
                     ).grid(row=row_i, column=1, sticky="nsew", padx=(0, 1))

            lbl_odds = tk.Label(f_tabla, text=_fmt_odds(cab), bg=bg_row,
                     fg=T["texto_sec"] if retirado else T["odds"],
                     font=self.f_tabla_hdr, pady=1, anchor="center"
                     )
            lbl_odds.grid(row=row_i, column=2, sticky="nsew", padx=(0, 1))
            if not retirado:
                self._lbl_odds_tabla[cab["num"]] = lbl_odds

            if retirado:
                est_txt = "RETIRADO"
                est_col = COLOR_ROJO
            elif car_terminada:
                pos = posiciones.get(str(cab["num"]))
                if pos:
                    est_txt = pos
                    est_col = "#F59E0B" if pos == "1°" else COLOR_AZUL
                else:
                    est_txt = "—"
                    est_col = T["texto_sec"]
            else:
                est_txt = "ACTIVO"
                est_col = COLOR_VERDE
            tk.Label(f_tabla, text=est_txt, bg=bg_row, fg=est_col,
                     font=self.f_mini, pady=1, anchor="center"
                     ).grid(row=row_i, column=3, sticky="nsew")

        # ── Barra de entrada (frame_posiciones) ───────────────────────────────
        cont = tk.Frame(self.frame_posiciones, bg=T["suave"],
                        highlightbackground=T["borde"], highlightthickness=1)
        cont.pack(fill="x")

        tk.Label(cont, text="N° Caballo:", bg=T["suave"], fg=T["titulo"],
                 font=self.f_normal_bold).pack(side="left", padx=(14, 6), pady=4)

        _vcmd = (self.root.register(lambda s: s.isalnum()), "%S")
        self.entry_num_caballo = tk.Entry(
            cont, textvariable=self.var_num_caballo,
            font=self.f_num_grande, bg=T["panel"], fg=T["texto"],
            insertbackground=T["texto"], width=4, justify="center",
            relief="flat", highlightthickness=2,
            highlightbackground=COLOR_AZUL, highlightcolor=COLOR_NARANJA,
            validate="key", validatecommand=_vcmd)
        self.entry_num_caballo.pack(side="left", ipady=2, padx=(0, 10))
        self.entry_num_caballo.bind("<Return>", lambda e: self._confirmar_num_caballo())

        tk.Label(cont, text="→", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal_bold).pack(side="left", padx=(0, 8))

        self._lbl_caballo_sel = tk.Label(
            cont, text="escriba número y pulse Enter",
            bg=T["suave"], fg=T["texto_sec"],
            font=self.f_normal_bold, anchor="w")
        self._lbl_caballo_sel.pack(side="left", fill="x", expand=True)

        tk.Label(cont, text="→ luego monto en panel derecho →",
                 bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_pequena).pack(side="right", padx=14)


    # --- _crear_vista_pick ---
    def _crear_vista_pick(self, tipo):
        for w in self.frame_caballos.winfo_children():
            w.destroy()
        for w in self.frame_posiciones.winfo_children():
            w.destroy()
        self.entry_num_caballo = None
        self._lbl_caballo_sel  = None
        self._pick_entries     = []

        T       = self.T
        n_slots = PICK_CARRERAS[tipo]

        if not self.carrera_actual or not self.hipodromo_actual:
            tk.Label(self.frame_caballos, text="Seleccione un hipódromo y carrera primero.",
                     bg=T["panel"], fg=T["texto_sec"], font=self.f_normal).pack(pady=20)
            return

        carreras = sorted(self.hipodromo_actual["carreras"], key=lambda c: c["numero"])
        try:
            start_idx = next(i for i, c in enumerate(carreras)
                             if c["id"] == self.carrera_actual["id"])
        except StopIteration:
            start_idx = 0

        # Pre-popular slots si aún vacíos
        for slot in range(n_slots):
            if slot not in self._pick_selecciones:
                idx = start_idx + slot
                self._pick_selecciones[slot] = {
                    "carrera": carreras[idx] if idx < len(carreras) else None,
                    "caballo": None,
                }

        # Tabla de selección
        f = tk.Frame(self.frame_caballos, bg=T["panel"])
        f.pack(fill="both", expand=True, padx=4, pady=4)
        f.grid_columnconfigure(1, weight=1)
        f.grid_columnconfigure(3, weight=0)

        carrera_names = [f"#{c['numero']} {c['nombre']} {c['hora']}" for c in carreras]

        for col_i, hdr in enumerate(["Leg", "Carrera", "N° Cab", "", "Selección"]):
            tk.Label(f, text=hdr, bg=COLOR_AZUL, fg="white",
                     font=self.f_tabla_hdr, pady=4, padx=6,
                     anchor="w" if col_i in (1, 4) else "center"
                     ).grid(row=0, column=col_i, sticky="nsew",
                            padx=(0, 1) if col_i < 4 else 0)
        f.grid_columnconfigure(4, weight=1)

        for slot in range(n_slots):
            row_i  = slot + 1
            bg_row = T["suave"] if slot % 2 == 0 else T["panel"]
            sel    = self._pick_selecciones.get(slot, {})
            cur_c  = sel.get("carrera")
            cur_cab= sel.get("caballo")

            tk.Label(f, text=f"Leg {slot+1}", bg=bg_row, fg=T["texto"],
                     font=self.f_tabla_hdr, pady=6, padx=6, anchor="center"
                     ).grid(row=row_i, column=0, sticky="nsew", padx=(0, 1))

            var_c = tk.StringVar(value=(f"#{cur_c['numero']} {cur_c['nombre']} {cur_c['hora']}"
                                        if cur_c else "(sin carrera)"))
            om = tk.OptionMenu(f, var_c, *carrera_names,
                               command=lambda val, s=slot, vc=var_c, cl=carreras:
                                   self._pick_cambiar_carrera(s, val, cl))
            om.config(bg=bg_row, fg=T["texto"], font=self.f_pequena,
                      relief="flat", bd=0, padx=4, pady=3,
                      highlightthickness=0, activebackground=T["sel_fill"])
            om["menu"].config(bg=T["panel"], fg=T["texto"], font=self.f_pequena)
            om.grid(row=row_i, column=1, sticky="nsew", padx=(0, 1))

            var_num = tk.StringVar()
            entry = tk.Entry(f, textvariable=var_num, font=self.f_tabla,
                             bg=bg_row, fg=T["texto"], insertbackground=T["texto"],
                             relief="flat", width=6, justify="center",
                             highlightbackground=T["borde"], highlightthickness=1)
            entry.grid(row=row_i, column=2, sticky="nsew", padx=(0, 1), ipady=4)

            # Botón ver caballos
            RoundedButton(f, text="📋", font=self.f_mini, bg=COLOR_AZUL, fg="white",
                      padx=8, pady=4, cursor="hand2",
                      command=lambda s=slot: self._pick_ver_caballos(s)
                      ).grid(row=row_i, column=3, sticky="nsew", padx=(0, 1))

            lbl_cab = tk.Label(f, bg=bg_row, fg=COLOR_AZUL if cur_cab else T["texto_sec"],
                               font=self.f_pequena, padx=6, pady=6, anchor="w",
                               text=(f"#{cur_cab['num']} {cur_cab['nombre']}  "
                                     f"({_fmt_odds(cur_cab)})" if cur_cab else "(sin caballo)"))
            lbl_cab.grid(row=row_i, column=4, sticky="nsew")

            entry.bind("<Return>",
                       lambda e, s=slot, v=var_num, l=lbl_cab:
                           self._pick_confirmar_caballo(s, v, l))

            self._pick_entries.append((var_c, entry, lbl_cab))

        # Foco al primer slot vacío
        for slot in range(n_slots):
            if not self._pick_selecciones.get(slot, {}).get("caballo"):
                self.root.after(50, lambda e=self._pick_entries[slot][1]: e.focus_set())
                break


    # --- _crear_tabla_combinada ---
    def _crear_tabla_combinada(self, tipo):
        for w in self.frame_caballos.winfo_children():
            w.destroy()
        self._chk_vars     = {}
        self._lbl_hdrs_pos = {}

        if not self.carrera_actual:
            return

        T        = self.T
        req      = CABALLOS_REQUERIDOS[tipo]
        pos_cols = list(range(1, req + 1))
        n_cab    = len(self.carrera_actual["caballos"])

        # SIEMPRE dentro de un canvas con scroll: si todos los caballos caben,
        # la barra no aparece; si no caben (carreras con muchos), aparece el
        # scroll y ninguno se corta. Así sirve para pocos y muchos caballos.
        _canvas = tk.Canvas(self.frame_caballos, bg=T["panel"], highlightthickness=0)
        _vsb    = tk.Scrollbar(self.frame_caballos, orient="vertical",
                               command=_canvas.yview)
        _canvas.configure(yscrollcommand=_vsb.set)
        _canvas.pack(side="left", fill="both", expand=True)

        tabla   = tk.Frame(_canvas, bg=T["panel"])
        _win_id = _canvas.create_window((0, 0), window=tabla, anchor="nw")

        def _on_tabla_cfg(e, c=_canvas, vsb=_vsb):
            c.configure(scrollregion=c.bbox("all"))
            necesita = tabla.winfo_reqheight() > c.winfo_height()
            if necesita and not vsb.winfo_ismapped():
                vsb.pack(side="right", fill="y")
            elif not necesita and vsb.winfo_ismapped():
                vsb.pack_forget()
        tabla.bind("<Configure>", _on_tabla_cfg)

        def _on_canvas_cfg(e, c=_canvas, wid=_win_id):
            c.itemconfig(wid, width=e.width)
            _on_tabla_cfg(e)
        _canvas.bind("<Configure>", _on_canvas_cfg)

        def _mousewheel(e, c=_canvas):
            c.yview_scroll(int(-1 * (e.delta / 120)), "units")
        _canvas.bind("<MouseWheel>", _mousewheel)
        tabla.bind("<MouseWheel>", _mousewheel)

        # Cabeceras: N° | CABALLO | ODDS | 1RO … | BOX
        hdrs       = ["N°", "CABALLO", "ODDS"] + [POS_LABELS_SHORT[p] for p in pos_cols] + ["BOX"]
        anchos_col = [40,    0,         56    ] + [64] * len(pos_cols)                    + [64]
        box_col_i  = len(hdrs) - 1
        _POS_INI   = 3   # primera columna de posición (tras N°, CABALLO, ODDS)

        for col_i, hdr in enumerate(hdrs):
            pos_key = pos_cols[col_i - _POS_INI] if _POS_INI <= col_i < len(hdrs) - 1 else None
            activo  = (pos_key == self._pos_activa)
            is_box  = (col_i == box_col_i)
            bg_h    = COLOR_NARANJA if activo else (COLOR_AMBAR if is_box else COLOR_AZUL)
            lbl_h   = tk.Label(tabla, text=hdr, bg=bg_h, fg="white",
                                font=self.f_tabla_hdr, pady=3, anchor="center", justify="center",
                                width=(anchos_col[col_i] // 8 if anchos_col[col_i] else 20))
            lbl_h.grid(row=0, column=col_i, sticky="nsew",
                       padx=(0, 1) if col_i < len(hdrs)-1 else 0, pady=(0, 1))
            if pos_key is not None:
                self._lbl_hdrs_pos[pos_key] = lbl_h

        for col_i in range(len(hdrs)):
            if anchos_col[col_i] == 0:
                tabla.grid_columnconfigure(col_i, weight=1)

        for row_i, cab in enumerate(self.carrera_actual["caballos"], start=1):
            retirado = cab.get("retirado", False)
            bg_row   = T["suave"] if row_i % 2 == 0 else T["panel"]
            num      = cab["num"]
            col_num  = T["texto_sec"] if retirado else T["titulo"]
            col_txt  = T["texto_sec"] if retirado else T["texto"]

            tabla.grid_rowconfigure(row_i, minsize=20)

            tabla.grid_rowconfigure(row_i, minsize=25)

            tk.Label(tabla, text=f"#{num}", bg=bg_row, fg=col_num,
                     font=self.f_tabla_hdr, pady=0, anchor="center"
                     ).grid(row=row_i, column=0, sticky="nsew", padx=(0, 1), pady=0)

            nombre_txt = cab['nombre'] + ("  (RETIRADO)" if retirado else "")
            tk.Label(tabla, text=nombre_txt, bg=bg_row, fg=col_txt,
                     font=self.f_tabla_tachado if retirado else self.f_tabla,
                     pady=0, anchor="w", padx=6
                     ).grid(row=row_i, column=1, sticky="nsew", padx=(0, 1), pady=0)

            # ODDS en su propia columna (igual que en apuestas simples)
            tk.Label(tabla, text=_fmt_odds(cab), bg=bg_row,
                     fg=T["texto_sec"] if retirado else T["odds"],
                     font=self.f_tabla_hdr, pady=0, anchor="center"
                     ).grid(row=row_i, column=2, sticky="nsew", padx=(0, 1), pady=0)

            def _celda_check(col, var, sel_col, cmd):
                lbl = tk.Label(tabla, bg=bg_row, font=("Segoe UI", 14),
                               fg=T["texto_sec"] if retirado else sel_col)
                def _pinta(*_a):
                    lbl.configure(text="☑" if var.get() else "☐")
                _pinta()
                var.trace_add("write", _pinta)
                if not retirado:
                    lbl.configure(cursor="hand2")
                    def _click(_e, v=var, c=cmd):
                        v.set(0 if v.get() else 1)
                        c()
                    lbl.bind("<Button-1>", _click)
                lbl.grid(row=row_i, column=col, sticky="nsew",
                         padx=(0, 1) if col < box_col_i else 0, pady=0)

            for col_i, pos in enumerate(pos_cols, start=_POS_INI):
                var = tk.IntVar(value=0)
                self._chk_vars[(num, pos)] = var
                _celda_check(col_i, var, COLOR_AZUL,
                             lambda n=num, p=pos, v=var: self._on_chk_pos(n, p, v))

            var_box = tk.IntVar(value=0)
            self._chk_vars[(num, "box")] = var_box
            _celda_check(box_col_i, var_box, COLOR_AMBAR,
                         lambda n=num, v=var_box: self._on_chk_box(n, v))


    # --- _construir_barra_combinada ---
    def _construir_barra_combinada(self, tipo):
        T = self.T
        for w in self.frame_posiciones.winfo_children():
            w.destroy()
        self._lbl_jugadas_comb = None
        self._lbl_total_comb   = None

        cont = tk.Frame(self.frame_posiciones, bg=T["suave"],
                        highlightbackground=T["borde"], highlightthickness=1)
        cont.pack(fill="x")

        tk.Label(cont, text="Jugadas:", bg=T["suave"],
                 fg=T["titulo"], font=self.f_normal_bold).pack(side="left", padx=(12, 4), pady=8)
        self._lbl_jugadas_comb = tk.Label(cont, text="0", bg=T["suave"],
                                           fg=COLOR_AZUL, font=self.f_normal_bold)
        self._lbl_jugadas_comb.pack(side="left", padx=(0, 16))

        tk.Frame(cont, bg=T["borde"], width=1).pack(side="left", fill="y", pady=6)

        tk.Label(cont, text="Total:", bg=T["suave"],
                 fg=T["titulo"], font=self.f_normal_bold).pack(side="left", padx=(16, 4))
        self._lbl_total_comb = tk.Label(cont, text=formato_monto(0), bg=T["suave"],
                                         fg=T["premio"], font=self.f_normal_bold)
        self._lbl_total_comb.pack(side="left", padx=(0, 16))

        tk.Label(cont, text="→ monto en panel derecho →",
                 bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_pequena).pack(side="left", padx=8)

        # ENVIAR: valida selección y foca el monto en panel derecho
        RoundedButton(cont, text="ENVIAR ▶", font=self.f_normal_bold,
                  bg=COLOR_NARANJA, fg="white",
                  padx=18, pady=6, cursor="hand2",
                  command=self._enviar_combinada
                  ).pack(side="right", padx=12, pady=6)

        self._actualizar_barra_combinada()


    # --- _actualizar_barra_combinada ---
    def _actualizar_barra_combinada(self):
        if not self._lbl_jugadas_comb:
            return
        j     = self._calcular_jugadas()
        total = self.monto * j if j > 0 else 0
        self._lbl_jugadas_comb.configure(
            text=str(j), fg=COLOR_AZUL if j > 0 else COLOR_ROJO)
        self._lbl_total_comb.configure(text=formato_monto(total))

    # ═════════════════════════════════════════════════════════════════════════
    # LÓGICA DE JUGADAS / CÁLCULOS
    # ═════════════════════════════════════════════════════════════════════════

    # --- _mostrar_aviso ---
    def _mostrar_aviso(self, texto):
        self.lbl_aviso.configure(text=texto)
        if self._aviso_pendiente:
            self.root.after_cancel(self._aviso_pendiente)
        def limpiar():
            try:
                self.lbl_aviso.configure(text="")
            except tk.TclError:
                pass
        self._aviso_pendiente = self.root.after(3000, limpiar)

    # ── Monto ─────────────────────────────────────────────────────────────────

    # --- _on_monto_change ---
    def _on_monto_change(self, *args):
        txt = self.var_monto.get()
        dig = "".join(c for c in txt if c.isdigit())
        self.monto = int(dig) if dig else 0
        formateado = f"{self.monto:,}".replace(",", ".") if dig else ""
        if formateado != txt:
            entry = getattr(self, "entry_monto", None)
            dist_desde_fin = len(txt) - entry.index(tk.INSERT) if entry else 0
            self.var_monto.set(formateado)
            if entry is not None:
                entry.icursor(max(0, len(formateado) - dist_desde_fin))
        self._actualizar_barra_combinada()
        self._actualizar_panel_derecho()


    # --- _sumar_monto ---
    def _sumar_monto(self, v):
        self.var_monto.set(str(self.monto + v))


    # --- _limpiar_monto ---
    def _limpiar_monto(self):
        self.var_monto.set("")

    # ── Premio ────────────────────────────────────────────────────────────────

    # --- _actualizar_panel_derecho ---
    def _actualizar_panel_derecho(self):
        if not hasattr(self, "btn_emitir"):
            return
        T       = self.T
        tipo    = self.tipo_apuesta.get()
        try:
            jugadas = self._calcular_jugadas()
            self.lbl_premio.configure(text=formato_monto(self._calcular_premio()))
        except Exception:
            jugadas = 0

        if tipo in TIPOS_PICK:
            lineas = [f"Tipo: {tipo}", f"  Monto base: {formato_monto(self.monto)}"]
            n_slots = PICK_CARRERAS[tipo]
            for slot in range(n_slots):
                sel = self._pick_selecciones.get(slot, {})
                c   = sel.get("carrera")
                cab = sel.get("caballo")
                c_txt   = f"C#{c['numero']}" if c else "?"
                cab_txt = f"#{cab['num']} {cab['nombre']} ({_fmt_odds(cab)})" if cab else "(sin caballo)"
                lineas.append(f"  Leg {slot+1} {c_txt}: {cab_txt}")
            self.lbl_resumen.configure(text="\n".join(lineas))
        elif self.carrera_actual:
            lineas = [f"{self.hipodromo_actual['nombre']} · "
                      f"Carrera #{self.carrera_actual['numero']}: "
                      f"{self.carrera_actual['nombre']}",
                      f"Tipo: {tipo}"]
            if tipo in TIPOS_COMBINADOS:
                req = CABALLOS_REQUERIDOS[tipo]
                box = self._caballos_por_puesto.get("box", [])
                if box:
                    nums = ",".join(f"#{c['num']}" for c in box)
                    lineas.append(f"  CAJA: {nums} ({len(box)}c)")
                else:
                    partes = []
                    for pos in range(1, req + 1):
                        cabs = self._caballos_por_puesto.get(pos, [])
                        if cabs:
                            nums = ",".join(f"#{c['num']}" for c in cabs)
                            partes.append(f"{POS_LABELS_SHORT[pos]}: {nums}")
                    if partes:
                        lineas.append("  " + " | ".join(partes))
                if jugadas > 0:
                    lineas.append(
                        f"  {jugadas} jugadas × {formato_monto(self.monto)}"
                        f" = {formato_monto(self.monto * jugadas)}")
            else:
                lineas.append(f"  Monto: {formato_monto(self.monto)}")
                if self.caballos_seleccionados:
                    c = self.caballos_seleccionados[0]
                    lineas.append(f"  #{c['num']} {c['nombre']} ({_fmt_odds(c)})")
                else:
                    lineas.append("  (sin caballo seleccionado)")
            self.lbl_resumen.configure(text="\n".join(lineas))

        motivo = self._validar_apuesta()
        if motivo is None:
            self.btn_emitir.configure(state="normal", bg=COLOR_NARANJA, cursor="hand2")
            self.lbl_estado.configure(text="", fg=T["texto_sec"])
        elif motivo and "ya cerró apuestas" in motivo:
            self.btn_emitir.configure(state="disabled", bg=T["deshab"], cursor="arrow")
            self.lbl_estado.configure(text=motivo, fg=COLOR_ROJO)
        else:
            self.btn_emitir.configure(state="disabled", bg="#1E3A8A", cursor="arrow")
            self.lbl_estado.configure(text=motivo, fg=T["texto_sec"])


    # --- _abrir_config ---
    def _abrir_config(self):
        """Ventana de configuración (solo dueño): cambia sede y cajero por defecto."""
        T = self.T
        win = tk.Toplevel(self.root)
        win.title("Configuración del Sistema")
        win.configure(bg=T["panel"])
        win.geometry("400x260")
        win.resizable(False, False)
        win.grab_set()

        tk.Label(win, text="⚙  CONFIGURACIÓN", bg=COLOR_AZUL, fg="white",
                 font=self.f_titulo, pady=10).pack(fill="x")

        frm = tk.Frame(win, bg=T["panel"], padx=20, pady=14)
        frm.pack(fill="both", expand=True)

        tk.Label(frm, text="Nombre de la Sede:", bg=T["panel"], fg=T["texto"],
                 font=self.f_normal_bold).grid(row=0, column=0, sticky="w", pady=6)
        var_sede = tk.StringVar(value=self.config_app.get("sede", ""))
        tk.Entry(frm, textvariable=var_sede, font=self.f_normal,
                 bg=T["suave"], fg=T["texto"], insertbackground=T["texto"],
                 relief="flat", highlightthickness=1,
                 highlightbackground=T["borde"], width=28
                 ).grid(row=0, column=1, padx=8, pady=6)

        tk.Label(frm, text="Nombre del Cajero:", bg=T["panel"], fg=T["texto"],
                 font=self.f_normal_bold).grid(row=1, column=0, sticky="w", pady=6)
        var_cajero = tk.StringVar(value=self.config_app.get("cajero", ""))
        tk.Entry(frm, textvariable=var_cajero, font=self.f_normal,
                 bg=T["suave"], fg=T["texto"], insertbackground=T["texto"],
                 relief="flat", highlightthickness=1,
                 highlightbackground=T["borde"], width=28
                 ).grid(row=1, column=1, padx=8, pady=6)

        def _guardar():
            self.config_app["sede"]   = var_sede.get().strip() or "Sede Principal"
            self.config_app["cajero"] = var_cajero.get().strip() or "Cajero"
            _guardar_config(self.config_app)
            self.lbl_sede_cajero.configure(
                text=f"  {self.config_app['sede']}  ·  {self.config_app['cajero']}")
            win.destroy()
            self._mostrar_toast("✓ Configuración guardada")

        f_btns = tk.Frame(win, bg=T["panel"])
        f_btns.pack(pady=8)
        RoundedButton(f_btns, text="GUARDAR", font=self.f_normal_bold,
                  bg=COLOR_VERDE, fg="white", app_bg=T["panel"],
                  padx=18, pady=7, cursor="hand2", command=_guardar
                  ).pack(side="left", padx=6)
        RoundedButton(f_btns, text="CANCELAR", font=self.f_normal_bold,
                  bg=T["suave"], fg=T["texto"], app_bg=T["panel"],
                  padx=18, pady=7, cursor="hand2", command=win.destroy
                  ).pack(side="left", padx=6)

    # ═════════════════════════════════════════════════════════════════════════
    # INTEGRACIÓN API
    # ═════════════════════════════════════════════════════════════════════════

    # --- _actualizar_led ---
    def _actualizar_led(self, estado):
        """Actualiza el LED de la barra superior con el estado dado."""
        global _api_estado
        _api_estado = estado
        _, icono, texto = self._led_colores.get(estado, self._led_colores["grey"])
        color = self._led_colores[estado][0]
        try:
            if hasattr(self, "_lbl_led") and hasattr(self, "_lbl_led_txt"):
                self._lbl_led.configure(text=icono, fg=color)
                self._lbl_led_txt.configure(text=texto, fg=color)
        except tk.TclError:
            pass


    # --- _reordenar_hipodromos ---
    def _reordenar_hipodromos(self):
        """Reordena HIPODROMOS en vivo: (1) los que tienen TODAS sus carreras
        terminadas van al fondo; arriba quedan solo los que tienen carreras
        abiertas/corriendo. Dentro de cada grupo, por horario y luego alfabético.
        Solo reconstruye el panel si el orden realmente cambió."""
        global HIPODROMOS
        if not HIPODROMOS:
            return
        def _clave(h):
            cs = [c["cierre"] for c in h.get("carreras", []) if c.get("cierre")]
            primera = (min(cs) if cs else datetime.max).replace(second=0, microsecond=0)
            carreras = h.get("carreras", [])
            todas_term = 1 if (carreras and all(
                estado_carrera(c) == "finished" for c in carreras)) else 0
            return (todas_term, primera, (h.get("nombre") or "").lower())
        nuevo = sorted(HIPODROMOS, key=_clave)
        if [h["id"] for h in nuevo] != [h["id"] for h in HIPODROMOS]:
            HIPODROMOS = nuevo
            try:
                self._rebuild_panel_hipodromos()
            except Exception:
                pass


    # --- _rebuild_panel_hipodromos ---
    def _rebuild_panel_hipodromos(self):
        """Destruye y reconstruye los botones del panel izquierdo con los nuevos HIPODROMOS."""
        if not self.frame_hip:
            return
        for w in self.frame_hip.winfo_children():
            w.destroy()
        self.botones_hipodromo.clear()
        T = self.T
        for h in HIPODROMOS:
            primera = h["carreras"][0]["hora"] if h.get("carreras") else ""
            btn = RoundedButton(
                self.frame_hip,
                text=f"{h['nombre']}  {primera}",
                font=("Segoe UI", 8), bg=T["suave"], fg=T["texto"],
                anchor="w", padx=6, pady=4, cursor="hand2",
                command=lambda hh=h: self._seleccionar_hipodromo(hh))
            btn.pack(fill="x", padx=4, pady=1)
            self.botones_hipodromo[h["id"]] = btn
        # Seleccionar el primero si no hay uno activo
        if HIPODROMOS and (self.hipodromo_actual is None or
                           not any(h["id"] == self.hipodromo_actual["id"] for h in HIPODROMOS)):
            self._seleccionar_hipodromo(HIPODROMOS[0])
        # Colorear botones según estado abierto/cerrado. (Antes llamaba a un método
        # inexistente '_actualizar_botones_hipodromos' cuyo error se tragaba el except,
        # dejando los botones en GRIS y provocando el parpadeo tras cada reordenamiento.)
        try:
            self._refrescar_botones_hipodromo()
        except Exception:
            pass


    # --- _refrescar_todo ---
    def _refrescar_todo(self):
        """
        Recarga completa: tickets + carreras/hipodromos desde DB + reinicia daemon.
        No requiere reinicio manual del software.
        """
        # 1. Tickets — SOLO los de este cliente (aislamiento multi-tenant). La tabla es
        #    compartida y los logins de caja NO son únicos entre clientes (PK cliente_id+
        #    login), así que hay que filtrar por cliente_id, igual que en el arranque.
        self.tickets = load_tickets(self.cliente_id)
        self._actualizar_contadores()
        self._refrescar_ventana_historial()

        # 2. Hipodromos y carreras EN VIVO desde TVG
        def _recargar_bg():
            hips, estado = _cargar_desde_tvg()
            if hips:
                def _aplicar():
                    self._aplicar_hipodromos(hips, datos_reales=True)
                    self._actualizar_led("green")
                self.root.after(0, _aplicar)

        threading.Thread(target=_recargar_bg, daemon=True).start()

        # 3. Reiniciar daemon para que tome cualquier cambio de código
        def _reiniciar_daemon():
            _iniciar_daemon_resultados(forzar_reinicio=True)

        threading.Thread(target=_reiniciar_daemon, daemon=True).start()

        # 4. Limpiar selección actual
        try:
            self._limpiar_seleccion_simple()
        except Exception:
            pass


    # --- _refrescar_pistas_nuevas ---
    def _refrescar_pistas_nuevas(self):
        """Periódico: AÑADE al programa las pistas que aparecen en TVG DESPUÉS del
        arranque (p. ej. Fort Erie, que entra al feed más tarde en el día). Solo
        agrega pistas nuevas; NO toca las existentes ni la selección/venta en curso,
        así que es seguro correrlo en vivo. Respeta los hipódromos permitidos."""
        def _bg():
            try:
                hips, _ = _cargar_desde_tvg()
            except Exception:
                hips = None
            if not hips:
                return

            def _merge():
                global HIPODROMOS
                try:
                    permitidos = _codigos_permitidos(_cargar_config(), self.caja_id)
                except Exception:
                    permitidos = None
                existentes = {h.get("codigo") for h in HIPODROMOS}
                nuevas = [h for h in hips
                          if h.get("codigo") not in existentes
                          and (permitidos is None or h.get("codigo") in permitidos)]
                if nuevas:
                    HIPODROMOS.extend(nuevas)
                    try:
                        self._rebuild_panel_hipodromos()
                    except Exception:
                        pass

            try:
                self.root.after(0, _merge)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()


    # --- _actualizar_contadores ---
    def _actualizar_contadores(self):
        """Actualiza los contadores de la barra inferior."""
        if hasattr(self, "lbl_emitidos") and hasattr(self, "tickets") and self.tickets is not None:
            hoy = datetime.now().strftime("%Y-%m-%d")
            tickets_hoy = [t for t in self.tickets if t.get("fecha", "").startswith(hoy)]
            if hasattr(self, "local_actual") and self.local_actual:
                tickets_hoy = [t for t in tickets_hoy if t.get("local_id") == self.local_actual["id"]]
            emitidos = len(tickets_hoy)
            anulados = sum(1 for t in tickets_hoy if t.get("anulado"))
            pagados = sum(1 for t in tickets_hoy if t.get("cobrado"))
            self.lbl_emitidos.configure(text=f"EMITIDOS\n{emitidos}")
            self.lbl_anulados.configure(text=f"ANULADOS\n{anulados}")
            self.lbl_pagados.configure(text=f"PAGADOS\n{pagados}")

    # ═════════════════════════════════════════════════════════════════════════
    # EMISIÓN DE TICKET
    # ═════════════════════════════════════════════════════════════════════════

    # --- _mostrar_ticket_impreso ---
    def _mostrar_ticket_impreso(self, ticket):
        """Imprime el ticket a la impresora y muestra toast. El PIN nunca aparece en pantalla."""
        sede = self.config_app.get("sede", "Sede Principal").upper()

        caballos = ticket.get("caballos", [])
        cab_txt  = "  ".join(f"#{c['num']} {c['nombre']}" for c in caballos) if caballos else "—"

        jugadas = ticket.get("jugadas", 1)
        if jugadas > 1:
            monto_txt = (f"{formato_monto(ticket.get('apuesta_unitaria', ticket['monto']))} "
                         f"x {jugadas} = {formato_monto(ticket['total_apuesta'])}")
        else:
            monto_txt = f"{formato_monto(ticket['monto'])}"

        carrera_full = ticket.get("carrera", "")
        if "·" in carrera_full:
            partes  = carrera_full.split("·", 1)
            hip_txt = partes[0].strip()
            car_txt = partes[1].strip()
        else:
            hip_txt = ticket.get("hipodromo", "")
            car_txt = ticket.get("carrera_nombre", "")

        distancia = ""
        if self.carrera_actual and self.carrera_actual.get("id") == ticket.get("carrera_id"):
            distancia = _distancia_a_metros(self.carrera_actual.get("distancia", ""))
        car_dist = car_txt + (f" ({distancia})" if distancia else "")

        fecha_hora = ticket.get("fecha", "")
        if " " in fecha_hora:
            fecha_p, hora_p = fecha_hora.split(" ", 1)
        else:
            fecha_p, hora_p = fecha_hora, ""

        sep = "-" * 32

        # Número de carrera limpio (extrae dígito de "#4 Stakes" → "4")
        import re as _re
        _m = _re.match(r"#(\d+)", ticket.get("carrera_nombre", ""))
        num_car = _m.group(1) if _m else ticket.get("carrera_nombre", "")

        # Solo números de caballo, sin nombre
        cab_nums = "  ".join(f"#{c['num']}" for c in caballos) if caballos else "—"

        lineas = [
            f"[SEDE]{sede[:28]}",
            f"[SEP]{sep}",
            # Nombre DINÁMICO de la caja (el login/nombre que el cliente configuró
            # para ese cajero, ej. CAJ001). No es fijo entre clientes.
            f"[B]Caja: {ticket.get('caja_id', '')}",
            # ID aleatorio de caja + PIN en una línea. El PIN de 4 díg es lo único
            # para cobrar; el ID hace el número de cobro único (no cobrable en otra caja).
            f"[B]ID: {ticket.get('caja_num', 0):04d}  ·  PIN: {ticket['pin']}",
            f"{fecha_p}  {hora_p}",
            f"[SEP]{sep}",
            f"[B]{hip_txt[:24]}  C:{num_car}",
            f"{ticket['tipo']}: {cab_nums}"[:32],
            f"[SEP]{sep}",
            f"[B]Total = {monto_txt}",
            # (Se eliminó el separador final "---" que iba después del Total.)
            "",
        ]
        texto_ticket = "\n".join(lineas)

        self._guardar_ticket_txt(ticket["codigo"], texto_ticket)
        self._enviar_a_impresora(texto_ticket)
        self._mostrar_toast(f"✓ Ticket {ticket['codigo']} emitido")


    # --- _mostrar_toast ---
    def _mostrar_toast(self, texto):
        """Muestra un mensaje temporal en la parte superior."""
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        w, h = 400, 40
        rx = self.root.winfo_x() + (self.root.winfo_width() - w) // 2
        ry = self.root.winfo_y() + 10
        toast.geometry(f"{w}x{h}+{rx}+{ry}")
        tk.Label(toast, text=texto, bg=COLOR_VERDE, fg="white", font=self.f_normal_bold).pack(fill="both", expand=True)
        self.root.after(2000, lambda: toast.destroy() if toast.winfo_exists() else None)

    # ═════════════════════════════════════════════════════════════════════════
    # ATAJOS DE TECLADO
    # ═════════════════════════════════════════════════════════════════════════

    # --- _registrar_atajos ---
    def _registrar_atajos(self):
        r = self.root
        # Navegación hipódromos
        r.bind("<Up>",    lambda e: self._kb_nav_hip(-1))
        r.bind("<Down>",  lambda e: self._kb_nav_hip(+1))
        # Enter global
        r.bind("<Return>", lambda e: self._kb_enter())
        # ESC limpia selección
        r.bind("<Escape>", lambda e: self._kb_limpiar())
        # F1-F11: selección de tipo
        for i, tipo in enumerate(TIPOS_APUESTA, 1):
            r.bind(f"<F{i}>", lambda e, t=tipo: self._seleccionar_tipo(t, focus_entry=True))
        # Teclas de carácter: letras → buscador, dígitos → campo caballo
        r.bind("<Key>", self._on_root_key)


    # --- _foco_es_entry ---
    def _foco_es_entry(self):
        w = self.root.focus_get()
        return isinstance(w, tk.Entry)


    # --- _foco_es_entry_datos ---
    def _foco_es_entry_datos(self):
        """True solo si el foco está en un entry de datos (caballo/monto), no en el buscador."""
        w = self.root.focus_get()
        return w in (self.entry_num_caballo, self.entry_monto)


    # --- _on_root_key ---
    def _on_root_key(self, event):
        c = event.char
        if not c or len(c) != 1 or not c.isprintable():
            return
        focused = self.root.focus_get()

        if c.isalpha():
            # Letras: van al buscador de hipódromos, EXCEPTO si el foco está en un
            # entry de datos real (buscador, caballo, monto). Los campos PIN NO retienen
            # letras — se redirigen al buscador de hipódromos.
            _entries_datos = (self.entry_busq_hip, self.entry_num_caballo, self.entry_monto)
            if isinstance(focused, tk.Entry) and focused in _entries_datos:
                return
            if not self.entry_busq_hip:
                return
            cur = self.entry_busq_hip.get()
            if cur == self._busq_pholder:
                self.entry_busq_hip.delete(0, tk.END)
                self.entry_busq_hip.configure(fg=self.T["texto"])
            self.entry_busq_hip.focus_set()
            self.entry_busq_hip.insert(tk.END, c)
            self._filtrar_hipodromos()

        elif c.isdigit():
            # Dígitos: solo respetar foco si ya está en caballo, monto o PIN
            if focused in (self.entry_num_caballo, self.entry_monto,
                           self.entry_pin_cobrar, self.entry_pin_anular):
                return
            self._kb_digito(int(c))


    # --- _kb_nav_hip ---
    def _kb_nav_hip(self, delta):
        visible = [h for h in HIPODROMOS
                   if self.botones_hipodromo.get(h["id"])
                   and self.botones_hipodromo[h["id"]].winfo_ismapped()]
        if not visible:
            return
        ids    = [h["id"] for h in visible]
        nav_id = (HIPODROMOS[self._hip_idx]["id"]
                  if 0 <= self._hip_idx < len(HIPODROMOS) else ids[0])
        try:
            cur_pos = ids.index(nav_id)
        except ValueError:
            cur_pos = 0
        new_id       = ids[(cur_pos + delta) % len(ids)]
        self._hip_idx    = next(i for i, h in enumerate(HIPODROMOS) if h["id"] == new_id)
        self._en_nav_hip = True
        self._refrescar_botones_hipodromo()


    # --- _kb_cargar_hip ---
    def _kb_cargar_hip(self):
        if 0 <= self._hip_idx < len(HIPODROMOS):
            self._en_nav_hip = False
            self._seleccionar_hipodromo(HIPODROMOS[self._hip_idx])


    # --- _kb_enter ---
    def _kb_enter(self):
        focused = self.root.focus_get()
        if focused is self.entry_pin_cobrar:
            self._buscar_cobro()
            return
        if focused is self.entry_pin_anular:
            self._buscar_anulacion()
            return
        if self._foco_es_entry():
            return
        if self._en_nav_hip:
            self._kb_cargar_hip()
        elif self.tipo_apuesta.get() in TIPOS_COMBINADOS:
            # En combinadas: Enter valida la selección y pasa el foco al monto
            self._enviar_combinada()
        else:
            self._emitir_directo()


    # --- _kb_limpiar ---
    def _kb_limpiar(self):
        if self._foco_es_entry():
            self._limpiar_busqueda_hip()
            return
        self._en_nav_hip    = False
        self._ultimo_num_kb = None
        self._limpiar_busqueda_hip()
        self._refrescar_botones_hipodromo()
        if not self.carrera_actual:
            return
        self._caballos_por_puesto = {1: [], 2: [], 3: [], 4: [], "box": []}
        self._chk_vars            = {}
        tipo = self.tipo_apuesta.get()
        if tipo not in TIPOS_COMBINADOS:
            self._limpiar_seleccion_simple()
        else:
            self.caballos_seleccionados = []
            self._actualizar_vista_caballos(tipo)
        self._actualizar_panel_derecho()


    # --- _kb_digito ---
    def _kb_digito(self, n):
        """En modo simple: inserta el dígito en el campo N° caballo si está disponible."""
        if not self.carrera_actual:
            return
        tipo = self.tipo_apuesta.get()
        if tipo in TIPOS_COMBINADOS:
            return
        if not self.entry_num_caballo:
            return
        try:
            if not self.entry_num_caballo.winfo_ismapped():
                return
            self.entry_num_caballo.focus_set()
            self.entry_num_caballo.insert(tk.END, str(n))
        except tk.TclError:
            pass


    # --- _kb_focus_monto ---
    def _kb_focus_monto(self):
        try:
            self.entry_monto.focus_set()
            self.entry_monto.select_range(0, tk.END)
        except tk.TclError:
            pass




class CarreraManagerMixin:
    # --- _todas_las_carreras ---
    def _todas_las_carreras(self):
        for h in HIPODROMOS:
            yield from h["carreras"]


    # --- _tick ---
    def _tick(self):
        try:
            ahora = datetime.now()
            # Actualizar reloj solo si el widget existe
            if hasattr(self, "lbl_hora") and self.lbl_hora is not None:
                try:
                    self.lbl_hora.configure(text=ahora.strftime("%I:%M:%S %p").lstrip("0"))
                except tk.TclError:
                    pass
            # Mostrar alerta si TVG está caído (o restaurar LED cuando vuelva)
            try:
                _tvg_caido = callable(_tvg_esta_caido) and _tvg_esta_caido()
            except Exception:
                _tvg_caido = False
            if _tvg_caido:
                try:
                    self._actualizar_led("tvg_caido")
                    self._tvg_led_caido = True
                except Exception:
                    pass
            elif getattr(self, "_tvg_led_caido", False):
                # TVG recuperó conexión — restaurar LED de datos
                self._tvg_led_caido = False
                try:
                    self._actualizar_led("green")
                except Exception:
                    pass
            # La tupla distingue corriendo (SK) vs resultados (RO) y si ya llegó
            # el orden de llegada: estado_carrera() devuelve "finished" para
            # ambos, así que sin esto la transición roja→azul (y la llegada de
            # resultados) NO disparaba el refresco de pantalla.
            try:
                _todas = list(self._todas_las_carreras()) if hasattr(self, "_todas_las_carreras") else []
            except Exception:
                _todas = []
            if _todas:
                estados = tuple(
                    (estado_carrera(c),
                     _esta_corriendo(c.get("track_codigo", ""), c.get("numero", 0)),
                     bool(c.get("_resultado")))
                    for c in _todas)
                if estados != self._estados_prev:
                    self._estados_prev = estados
                    self._refrescar_carreras_rapidas()
                    # Si la carrera que se ESTÁ VIENDO acaba de recibir resultados,
                    # repintar su vista de INMEDIATO (antes solo se refrescaba cada 15s,
                    # por eso había que salirse a otro hipódromo y volver para verlos).
                    car_act = self.carrera_actual
                    if (car_act and estado_carrera(car_act) == "finished"
                            and (car_act.get("_posiciones") or car_act.get("_resultado"))
                            and not car_act.get("_pos_rendered")):
                        car_act["_pos_rendered"] = True
                        try:
                            self._crear_vista_simple()
                        except Exception:
                            pass
                    for carrera in _todas:
                        if (estado_carrera(carrera) == "finished"
                                and carrera["id"] not in self._carreras_liquidadas):
                            self._liquidar_carrera(carrera)
                            self._carreras_liquidadas.add(carrera["id"])
                    # Reordenar: hipódromos con todas sus carreras terminadas al fondo
                    self._reordenar_hipodromos()
            self._actualizar_panel_derecho()
            self._actualizar_countdown(ahora)
            self._refrescar_scratches_vivo()   # retiros reflejados al instante
            # Verificar scratches de la DB cada 30 segundos
            self._scratch_tick += 1
            if self._scratch_tick >= 30:
                self._scratch_tick = 0
                self._refrescar_scratches_db()
            # Actualizar odds en tabla cada 8 segundos (sincronizado con TVG poll)
            self._odds_tick = getattr(self, "_odds_tick", 0) + 1
            if self._odds_tick >= 8:
                self._odds_tick = 0
                self._refrescar_odds_tabla()
            # Auto-refrescar posiciones de llegada cada 15s para carreras terminadas sin resultado
            self._pos_tick = getattr(self, "_pos_tick", 0) + 1
            if self._pos_tick >= 15:
                self._pos_tick = 0
                self._refrescar_posiciones_si_hay_resultado()
            # Watchdog: cada 60s re-asegura que los daemons sigan vivos (auto-
            # reinicio si alguno murió). Los _iniciar_* son idempotentes (no
            # duplican) y corren en un hilo aparte para no trabar la UI.
            self._wd_tick = getattr(self, "_wd_tick", 0) + 1
            if self._wd_tick >= 20:
                self._wd_tick = 0
                threading.Thread(target=self._watchdog_daemons, daemon=True).start()
            # Cada 90s: añadir pistas que aparecieron en TVG después del arranque
            # (p. ej. Fort Erie). Solo agrega; no interrumpe la venta. Primer chequeo
            # a los 45s de abrir para captar pistas que abrieron temprano.
            self._pistas_tick = getattr(self, "_pistas_tick", 45) + 1
            if self._pistas_tick >= 90:
                self._pistas_tick = 0
                self._refrescar_pistas_nuevas()
            # Anulación automática por retiro (scratch) → reembolso. Cada 4s.
            self._reemb_tick = getattr(self, "_reemb_tick", 0) + 1
            if self._reemb_tick >= 4:
                self._reemb_tick = 0
                self._auto_marcar_reembolsos()
                self._auto_marcar_suspendidas()
                try: _chequear_min_caballos(self.cliente_id)
                except Exception: pass
                try: _chequear_tickets_vencidos(self.cliente_id)
                except Exception: pass
            # Resolución de tickets a ganador/perdedor con resultado oficial. Cada 5s.
            self._resol_tick = getattr(self, "_resol_tick", 0) + 1
            if self._resol_tick >= 5:
                self._resol_tick = 0
                self._resolver_tickets_pendientes()
            # Estado de internet: indicador + auto-refresco al reconectar. Cada ~5s.
            self._net_tick = getattr(self, "_net_tick", 0) + 1
            if self._net_tick >= 5:
                self._net_tick = 0
                internet_actual = _hay_internet()
                self._actualizar_indicador_internet(internet_actual)
                if self._internet_prev is False and internet_actual is True:
                    # Volvió el internet → recarga completa (TVG, daemons, UI).
                    try: self._refrescar_todo()
                    except Exception: pass
                self._internet_prev = internet_actual
            # Reintento de la cola de sincronización cada 30s (en hilo, no bloquea).
            self._sync_tick = getattr(self, "_sync_tick", 0) + 1
            if self._sync_tick >= 30:
                self._sync_tick = 0
                threading.Thread(target=_procesar_cola_sincronizacion, daemon=True).start()
        except tk.TclError:
            return  # ventana destruida → terminar el tick limpio
        except Exception:
            # BLINDAJE: un error puntual en cualquier refresco NUNCA debe matar el
            # tick (congelaría toda la UI). Se ignora y se reprograma igual.
            pass
        try:
            self._tick_pendiente = self.root.after(1000, self._tick)
        except tk.TclError:
            pass


    # --- _actualizar_indicador_internet ---
    def _actualizar_indicador_internet(self, conectado):
        """Pinta el indicador 🌐 de la barra: verde 'En línea' / rojo 'Sin conexión'."""
        lbl = getattr(self, "_lbl_internet", None)
        if lbl is None:
            return
        try:
            if conectado:
                lbl.configure(text="🌐 En línea", fg="#10B981")
            else:
                lbl.configure(text="🌐 Sin conexión", fg="#EF4444")
        except tk.TclError:
            pass

    # --- _toggle_modo_prueba_offline ---
    def _toggle_modo_prueba_offline(self):
        """Enciende/apaga el modo prueba offline (solo superadmin). Fuerza a
        _hay_internet() a reportar 'sin conexión' para ensayar el comportamiento
        offline sin desconectar la red de verdad."""
        global _MODO_PRUEBA_OFFLINE
        _MODO_PRUEBA_OFFLINE = not _MODO_PRUEBA_OFFLINE
        btn = getattr(self, "_btn_offline_test", None)
        if btn is not None:
            try:
                btn.configure(text=("📴 Offline: ON" if _MODO_PRUEBA_OFFLINE
                                    else "📴 Offline Test"),
                              bg=("#DC2626" if _MODO_PRUEBA_OFFLINE else "#7C2D12"))
            except tk.TclError:
                pass
        # Reflejar de inmediato en el indicador.
        self._actualizar_indicador_internet(_hay_internet())

    # --- _watchdog_daemons ---
    def _watchdog_daemons(self):
        """Re-asegura daemons vivos. Corre en hilo aparte. Nunca lanza."""
        try:
            _iniciar_daemon_twinspires()
        except Exception:
            pass
        try:
            _iniciar_daemon_stake()
        except Exception:
            pass
        try:
            _iniciar_daemon_resultados()
        except Exception:
            pass
        try:
            _chequear_caidas_fuentes()
        except Exception:
            pass


    # --- _liquidar_carrera ---
    def _liquidar_carrera(self, carrera):
        # Los resultados/ganadores los escribe el daemon de resultados en la DB
        # (desde TVG). El cajero los lee de pagos_carrera al cobrar. No se asignan
        # ganadores localmente.
        return

    # ── PIN ───────────────────────────────────────────────────────────────────

    # --- _auto_marcar_reembolsos ---
    def _auto_marcar_suspendidas(self):
        """CARRERAS SUSPENDIDAS ('Abandoned' de Stake, suspensión GLOBAL del dueño, o
        suspensión de SOLO su local). Sus tickets pendientes pasan a REEMBOLSO TOTAL
        con estado 'suspendida' (se devuelve todo el monto al apostador). Una
        suspensión con alcance de un local específico SOLO afecta a los tickets de
        ESE local; el resto de locales del cliente sigue igual. Los picks se dejan
        para manejo manual."""
        cambios = False
        for t in self.tickets:
            if t.get("anulado") or t.get("cobrado"):
                continue
            if (t.get("tipo") or "") in TIPOS_PICK or t.get("pick_legs"):
                continue
            if (t.get("resultado") or "pendiente") not in ("pendiente", "reembolso"):
                continue
            car = _carrera_viva(t)
            if not car:
                continue
            if not _carrera_suspendida_para_ticket(car, car.get("track_codigo", ""),
                                                    car.get("numero"), t.get("local_id")):
                continue
            monto = t.get("total_apuesta") or t.get("monto", 0) or 0
            t["resultado"] = "suspendida"
            t["premio"] = monto
            t["reembolso_monto"] = monto
            try: update_ticket_resultado(t["id"], "suspendida")
            except Exception: pass
            try: update_ticket_premio(t["id"], monto)
            except Exception: pass
            try: update_ticket_reembolso(t["id"], monto)
            except Exception: pass
            try: self._log_reembolso(t, monto, True)
            except Exception: pass
            cambios = True
        return cambios

    def _auto_marcar_reembolsos(self):
        """ANULACIÓN AUTOMÁTICA POR RETIRO (scratch). Cuando TVG marca un caballo
        como retirado, los tickets pendientes que lo incluyen se anulan solos y
        quedan como REEMBOLSO (se devuelve el monto al apostador al presentar el
        ticket) — sin que el dueño tenga que hacer nada manual.

        Seguridad: requiere ver el retiro 2 ciclos seguidos (evita un parpadeo
        falso de TVG). Los picks (multi-carrera) se dejan para manejo manual
        porque la regla real es sustitución por el favorito, no reembolso.
        Se auto-repara: mientras el caballo siga retirado, re-marca el reembolso."""
        try:
            confirm = getattr(self, "_scratch_confirm", None)
            if confirm is None:
                confirm = self._scratch_confirm = {}
            afectados = {}   # tid -> (monto_reembolso, es_total)
            for t in self.tickets:
                if t.get("anulado") or t.get("cobrado"):
                    continue
                if (t.get("tipo") or "") in TIPOS_PICK or t.get("pick_legs"):
                    continue
                if (t.get("resultado") or "pendiente") not in ("pendiente", "reembolso"):
                    continue
                # Err 17: si la carrera YA tiene resultado oficial, el reembolso por
                # retiro ya no aplica (solo cuenta ANTES del resultado). Evita marcar
                # reembolso a un caballo que en realidad corrió y ganó.
                dbid = t.get("db_carrera_id") or (_carrera_viva(t) or {}).get("db_carrera_id")
                if _hay_resultado_oficial(dbid):
                    continue
                monto_r, es_total = self._monto_reembolso(t)
                if monto_r > 0:
                    afectados[t["id"]] = (monto_r, es_total)
            cambios = False
            for t in self.tickets:
                tid = t["id"]
                if tid in afectados:
                    monto_r, es_total = afectados[tid]
                    # ya procesado (mismo monto)?
                    if t.get("resultado") == "reembolso":
                        continue
                    if t.get("reembolso_monto", 0) == monto_r and not es_total:
                        continue
                    if confirm.get(tid, 0) >= 1:      # confirmado 2º ciclo
                        if es_total:
                            # Reembolso TOTAL: el ticket queda anulado por retiro.
                            t["resultado"] = "reembolso"
                            t["premio"]    = monto_r
                            t["reembolso_monto"] = monto_r
                            try: update_ticket_resultado(tid, "reembolso")
                            except Exception: pass
                            try: update_ticket_premio(tid, monto_r)
                            except Exception: pass
                        else:
                            # Reembolso PARCIAL (box): se devuelve la porción con el
                            # caballo retirado; el resto del ticket sigue vivo.
                            t["reembolso_monto"] = monto_r
                        try: update_ticket_reembolso(tid, monto_r)
                        except Exception: pass
                        self._log_reembolso(t, monto_r, es_total)
                        confirm.pop(tid, None)
                        cambios = True
                    else:
                        confirm[tid] = 1
                else:
                    confirm.pop(tid, None)
            if cambios:
                try: self._actualizar_contadores()
                except Exception: pass
                try: self._refrescar_ventana_historial()
                except Exception: pass
        except Exception:
            pass


    # --- _resolver_tickets_pendientes ---
    def _resolver_tickets_pendientes(self):
        """Resuelve tickets pendientes con el resultado oficial (función compartida
        _resolver_tickets). Corre en el tick Y al abrir el programa."""
        try:
            if _resolver_tickets(self.tickets):
                try: self._actualizar_contadores()
                except Exception: pass
                try: self._refrescar_ventana_historial()
                except Exception: pass
        except Exception:
            pass


    # --- _primera_carrera_abierta ---
    def _primera_carrera_abierta(self, h):
        for c in sorted(h["carreras"], key=lambda x: x["cierre"]):
            if estado_carrera(c) == "open":
                return c
        return sorted(h["carreras"], key=lambda x: x["cierre"])[0]



    def _imprimir_pdf_66mm(self, texto: str):
        """
        Genera un PDF de 66mm de ancho con el texto del ticket y lo abre.
        Fallback cuando no hay impresora ESC/POS disponible.
        """
        try:
            from reportlab.pdfgen import canvas as _canvas   # type: ignore
            from reportlab.lib.units import mm as _mm        # type: ignore
        except ImportError:
            return  # sin reportlab tampoco → el .txt ya fue guardado

        import tempfile, os as _os

        PAGE_W  = 58 * _mm          # 58mm → ~164pt
class TicketManagerMixin:
    # --- _generar_pin ---
    def _generar_pin(self):
        # PIN único por ESTA caja hoy (sin bolsa global → sin límite de 9999 total).
        return _generar_pin_caja(self.caja_id, self.cliente_id)

    # ── Modo oscuro ───────────────────────────────────────────────────────────

    # --- _ticket_tiene_caballo_retirado ---
    def _ticket_tiene_caballo_retirado(self, ticket) -> bool:
        """True si algún caballo del ticket está retirado en la carrera CORRECTA
        (emparejada por db_carrera_id vía _carrera_viva, no por carrera_id volátil)."""
        return _caballo_del_ticket_retirado(ticket)


    # --- _pagar_ticket ---
    def _pagar_ticket(self):
        pass  # Cobro ocurre automáticamente en _buscar_cobro


    # --- _estado_ticket_display ---
    def _estado_ticket_display(self, ticket):
        if ticket["anulado"]:     return "ANULADO",   self.T["texto_sec"]
        if ticket.get("cobrado"): return "COBRADO",   COLOR_AZUL
        r = ticket.get("resultado", "pendiente")
        if r == "reembolso":      return "REEMBOLSO", COLOR_NARANJA
        if r == "suspendida":     return "SUSPENDIDA", COLOR_NARANJA
        if r == "ganador":        return "PENDIENTE", COLOR_AMBAR
        if r == "perdedor":       return "PERDEDOR",  COLOR_ROJO
        if r == "vencido":        return "VENCIDO",   self.T["texto_sec"]
        return "ABIERTO", self.T["texto_sec"]

    # ═════════════════════════════════════════════════════════════════════════
    # HISTORIAL
    # ═════════════════════════════════════════════════════════════════════════

    # --- _seleccionar_hipodromo ---
    def _seleccionar_hipodromo(self, h):
        self.hipodromo_actual = h
        self._en_nav_hip = False
        self.entry_busq_hip.delete(0, tk.END)
        self.entry_busq_hip.configure(fg=self.T["texto"])
        for hip in HIPODROMOS:
            btn = self.botones_hipodromo.get(hip["id"])
            if btn:
                btn.pack(fill="x", padx=10, pady=3)
        self.root.focus_set()
        self._refrescar_botones_hipodromo()
        self._seleccionar_carrera(self._primera_carrera_abierta(h))


    # --- _seleccionar_carrera ---
    def _seleccionar_carrera(self, carrera):
        self.carrera_actual         = carrera
        self.caballos_seleccionados = []
        self._caballos_por_puesto   = {1: [], 2: [], 3: [], 4: [], "box": []}
        self._chk_vars              = {}
        self.caballo_simple_sel     = None
        self.var_num_caballo.set("")
        self.var_monto.set("")

        self.lbl_carrera_titulo.configure(
            text=f"{self.hipodromo_actual['nombre']}  ·  Carrera #{carrera['numero']}  ·  {carrera['hora']}")

        # Si el tipo actual no está disponible en la nueva carrera, cambiar al primero disponible
        disponibles = set(carrera.get("tipos_disponibles", TIPOS_APUESTA))
        if self.tipo_apuesta.get() not in disponibles:
            primer_disponible = next((t for t in TIPOS_APUESTA if t in disponibles), "Ganador")
            self.tipo_apuesta.set(primer_disponible)
        self._refrescar_botones_tipo()
        self._actualizar_vista_caballos(self.tipo_apuesta.get())
        self._refrescar_carreras_rapidas()
        self._seleccionar_tipo(self.tipo_apuesta.get())


    # --- _confirmar_num_caballo ---
    def _confirmar_num_caballo(self):
        if not self.carrera_actual:
            return
        txt = self.var_num_caballo.get().strip().upper()
        if not txt:
            self._mostrar_aviso("Ingrese un número de caballo")
            return

        caballos = self.carrera_actual.get("caballos", [])

        # Buscar coincidencia exacta: comparar str(num).upper() con el texto ingresado
        cab = next((c for c in caballos
                    if str(c["num"]).upper() == txt), None)

        # Si no hubo coincidencia exacta y el texto es solo dígitos, buscar por entero
        if not cab and txt.isdigit():
            cab = next((c for c in caballos if c["num"] == int(txt)), None)

        if not cab:
            self._mostrar_aviso(f"#{txt} no existe en esta carrera")
            self.var_num_caballo.set("")
            return
        if cab.get("retirado"):
            self._mostrar_aviso(f"#{cab['num']} {cab['nombre']} está RETIRADO")
            return

        self.caballo_simple_sel     = cab
        self.caballos_seleccionados = [cab]

        if self._lbl_caballo_sel:
            try:
                self._lbl_caballo_sel.configure(
                    text=f"#{cab['num']}  {cab['nombre']}  ·  {_fmt_odds(cab)}",
                    fg=COLOR_AZUL)
            except tk.TclError:
                pass

        self._actualizar_panel_derecho()

        def _ir_a_monto():
            try:
                self.entry_monto.focus_set()
                self.entry_monto.select_range(0, tk.END)
            except (tk.TclError, AttributeError):
                pass
        self.root.after(200, _ir_a_monto)


    # --- _limpiar_seleccion_simple ---
    def _limpiar_seleccion_simple(self):
        self.caballo_simple_sel     = None
        self.caballos_seleccionados = []
        self.var_num_caballo.set("")
        if self._lbl_caballo_sel:
            try:
                self._lbl_caballo_sel.configure(
                    text="escriba número y pulse Enter",
                    fg=self.T["texto_sec"])
            except tk.TclError:
                pass
        if self.entry_num_caballo:
            try:
                self.entry_num_caballo.focus_set()
            except tk.TclError:
                pass

    # ═════════════════════════════════════════════════════════════════════════
    # VISTA PICK N — Daily Double / Pick 3-6
    # ═════════════════════════════════════════════════════════════════════════

    # --- _pick_cambiar_carrera ---
    def _pick_cambiar_carrera(self, slot, val, carreras):
        for c in carreras:
            if f"#{c['numero']} {c['nombre']} {c['hora']}" == val:
                self._pick_selecciones[slot] = {"carrera": c, "caballo": None}
                if slot < len(self._pick_entries):
                    _, entry, lbl = self._pick_entries[slot]
                    entry.delete(0, tk.END)
                    lbl.configure(text="(sin caballo)", fg=self.T["texto_sec"])
                break
        self._actualizar_panel_derecho()


    # --- _pick_confirmar_caballo ---
    def _pick_confirmar_caballo(self, slot, var_num, lbl_cab):
        txt    = var_num.get().strip()
        numstr = "".join(c for c in txt if c.isdigit())
        if not numstr:
            self._mostrar_aviso("Ingrese un número válido")
            return
        num = int(numstr)
        sel    = self._pick_selecciones.get(slot, {})
        carrera = sel.get("carrera")
        if not carrera:
            self._mostrar_aviso("Seleccione una carrera primero")
            return
        cab = next((c for c in carrera["caballos"] if c["num"] == num), None)
        if not cab:
            self._mostrar_aviso(f"#{num} no existe en esta carrera")
            return
        if cab.get("retirado"):
            self._mostrar_aviso(f"#{num} {cab['nombre']} está RETIRADO")
            return
        self._pick_selecciones[slot] = {"carrera": carrera, "caballo": cab}
        lbl_cab.configure(text=f"#{cab['num']} {cab['nombre']}  ({_fmt_odds(cab)})",
                          fg=COLOR_AZUL)
        self._actualizar_panel_derecho()
        # Foco al siguiente slot vacío o al monto
        n_slots = PICK_CARRERAS[self.tipo_apuesta.get()]
        for next_slot in range(slot + 1, n_slots):
            if not self._pick_selecciones.get(next_slot, {}).get("caballo"):
                if next_slot < len(self._pick_entries):
                    self._pick_entries[next_slot][1].focus_set()
                return
        self.root.after(100, lambda: self.entry_monto.focus_set())


    # --- _pick_ver_caballos ---
    def _pick_ver_caballos(self, slot):
        """Popup con la lista de caballos de la carrera del leg indicado."""
        sel     = self._pick_selecciones.get(slot, {})
        carrera = sel.get("carrera")
        if not carrera:
            self._mostrar_aviso("Seleccione una carrera primero")
            return
        caballos = carrera.get("caballos", [])
        if not caballos:
            self._mostrar_aviso("Esta carrera no tiene caballos cargados")
            return

        T   = self.T
        dlg = tk.Toplevel(self.root)
        dlg.title(f"Caballos — Carrera #{carrera['numero']}")
        dlg.configure(bg=T["app"])
        dlg.resizable(False, True)
        dlg.transient(self.root)

        tk.Label(dlg,
                 text=f"CARRERA #{carrera['numero']}  ·  {carrera['nombre']}",
                 bg=COLOR_AZUL, fg="white", font=self.f_normal_bold,
                 pady=8, padx=16, anchor="w").pack(fill="x")

        lista = tk.Frame(dlg, bg=T["app"])
        lista.pack(fill="both", expand=True, padx=10, pady=(8, 4))

        for cab in sorted(caballos, key=lambda c: c["num"]):
            retirado = cab.get("retirado", False)
            odds_txt = _fmt_odds(cab)
            texto    = f"  #{cab['num']}  {cab['nombre']}   —   {odds_txt}"
            if retirado:
                texto += "   (RETIRADO)"

            row = tk.Frame(lista, bg=T["suave"], pady=1)
            row.pack(fill="x", pady=1)

            if retirado:
                tk.Label(row, text=texto, bg=T["suave"], fg=T["texto_sec"],
                         font=self.f_normal, anchor="w", padx=4, pady=6,
                         cursor="arrow").pack(fill="x")
            else:
                lbl = tk.Label(row, text=texto, bg=T["suave"], fg=T["texto"],
                               font=self.f_normal, anchor="w", padx=4, pady=6,
                               cursor="hand2")
                lbl.pack(fill="x")
                lbl.bind("<Enter>",    lambda e, w=lbl: w.configure(bg=T["sel_fill"], fg="white"))
                lbl.bind("<Leave>",    lambda e, w=lbl, bg=T["suave"]: w.configure(bg=bg, fg=T["texto"]))
                lbl.bind("<Button-1>", lambda e, c=cab, d=dlg, s=slot:
                         (d.destroy(), self._pick_seleccionar_cab(s, c)))

        RoundedButton(dlg, text="Cerrar", font=self.f_normal_bold,
                  bg=T["deshab"], fg="white",
                  pady=7, cursor="hand2",
                  command=dlg.destroy).pack(fill="x", padx=10, pady=(4, 10))
        dlg.bind("<Escape>", lambda e: dlg.destroy())

        def _centrar():
            dlg.update_idletasks()
            w  = max(dlg.winfo_reqwidth(), 420)
            h  = min(dlg.winfo_reqheight() + 20, 560)
            rx = self.root.winfo_x()
            ry = self.root.winfo_y()
            rw = self.root.winfo_width()
            rh = self.root.winfo_height()
            x  = rx + (rw - w) // 2
            y  = ry + (rh - h) // 2
            dlg.geometry(f"{w}x{h}+{x}+{y}")
            dlg.lift()
            dlg.focus_force()
        self.root.after(50, _centrar)


    # --- _pick_seleccionar_cab ---
    def _pick_seleccionar_cab(self, slot, cab):
        """Aplica la selección de un caballo elegido desde el popup de lista."""
        sel     = self._pick_selecciones.get(slot, {})
        carrera = sel.get("carrera")
        if not carrera:
            return
        self._pick_selecciones[slot] = {"carrera": carrera, "caballo": cab}
        if slot < len(self._pick_entries):
            _, entry, lbl_cab = self._pick_entries[slot]
            entry.delete(0, tk.END)
            entry.insert(0, str(cab["num"]))
            lbl_cab.configure(
                text=f"#{cab['num']} {cab['nombre']}  ({_fmt_odds(cab)})",
                fg=COLOR_AZUL)
        self._actualizar_panel_derecho()
        # Avanzar al siguiente leg vacío o al campo de monto
        n_slots = PICK_CARRERAS[self.tipo_apuesta.get()]
        for next_slot in range(slot + 1, n_slots):
            if not self._pick_selecciones.get(next_slot, {}).get("caballo"):
                if next_slot < len(self._pick_entries):
                    self._pick_entries[next_slot][1].focus_set()
                return
        self.root.after(100, lambda: self.entry_monto.focus_set())

    # ═════════════════════════════════════════════════════════════════════════
    # TABLA CON CHECKBOXES — COMBINADAS (F4 Exacta / F5 Trifecta / F6 Superfecta)
    # ═════════════════════════════════════════════════════════════════════════

    # --- _on_chk_pos ---
    def _on_chk_pos(self, num, pos, var):
        cab = next((c for c in self.carrera_actual["caballos"] if c["num"] == num), None)
        if not cab:
            return
        if var.get() == 1:
            var_box = self._chk_vars.get((num, "box"))
            if var_box and var_box.get():
                var_box.set(0)
                if cab in self._caballos_por_puesto.get("box", []):
                    self._caballos_por_puesto["box"].remove(cab)
            if cab not in self._caballos_por_puesto[pos]:
                self._caballos_por_puesto[pos].append(cab)
        else:
            if cab in self._caballos_por_puesto.get(pos, []):
                self._caballos_por_puesto[pos].remove(cab)
        self._sincronizar_caballos_seleccionados()
        self._actualizar_barra_combinada()
        self._actualizar_panel_derecho()


    # --- _on_chk_box ---
    def _on_chk_box(self, num, var):
        # BOX de un caballo = ese caballo entra en el "box" (puede llegar en
        # cualquier posición). Marca TODAS las casillas de posición DE ESE MISMO
        # caballo (su fila) y lo agrega al conjunto box. NO toca a los demás.
        cab = next((c for c in self.carrera_actual["caballos"] if c["num"] == num), None)
        if not cab:
            return
        req = CABALLOS_REQUERIDOS[self.tipo_apuesta.get()]
        marcar = var.get() == 1
        boxlist = self._caballos_por_puesto.setdefault("box", [])
        for pos in range(1, req + 1):
            vp = self._chk_vars.get((num, pos))
            if vp:
                vp.set(1 if marcar else 0)   # visual: marca toda la fila del caballo
            # el conteo de jugadas lo maneja el conjunto "box", no las posiciones
            if cab in self._caballos_por_puesto.get(pos, []):
                self._caballos_por_puesto[pos].remove(cab)
        if marcar:
            if cab not in boxlist:
                boxlist.append(cab)
        else:
            if cab in boxlist:
                boxlist.remove(cab)
        self._sincronizar_caballos_seleccionados()
        self._actualizar_barra_combinada()
        self._actualizar_panel_derecho()


    # --- _sincronizar_caballos_seleccionados ---
    def _sincronizar_caballos_seleccionados(self):
        seen, todos = set(), []
        for key in ["box", 1, 2, 3, 4]:
            for c in self._caballos_por_puesto.get(key, []):
                if c["num"] not in seen:
                    todos.append(c)
                    seen.add(c["num"])
        self.caballos_seleccionados = todos

    # ── Barra inferior de combinadas ──────────────────────────────────────────

    # --- _enviar_combinada ---
    def _enviar_combinada(self):
        """Valida selección combinada y foca el campo monto del panel derecho."""
        motivo = self._validar_seleccion_combinada()
        if motivo:
            self._mostrar_aviso(motivo)
            return
        try:
            self.entry_monto.focus_set()
            self.entry_monto.select_range(0, tk.END)
        except tk.TclError:
            pass


    # --- _validar_seleccion_combinada ---
    def _validar_seleccion_combinada(self):
        if not self.carrera_actual:
            return "Seleccione una carrera"
        tipo = self.tipo_apuesta.get()
        req  = CABALLOS_REQUERIDOS[tipo]
        box  = self._caballos_por_puesto.get("box", [])
        if box:
            if len(box) < req:
                return f"BOX requiere al menos {req} caballos"
            return None
        for pos in range(1, req + 1):
            if not self._caballos_por_puesto.get(pos):
                return f"Seleccione al menos 1 caballo en {POS_LABELS_SHORT[pos]}"
        return None


    # --- _calcular_jugadas ---
    def _calcular_jugadas(self):
        tipo = self.tipo_apuesta.get()
        if tipo in TIPOS_PICK:
            return 1
        if tipo not in TIPOS_COMBINADOS:
            return 1
        req = CABALLOS_REQUERIDOS[tipo]
        box = self._caballos_por_puesto.get("box", [])
        if box:
            n = len(box)
            if n < req:
                return 0
            result = 1
            for i in range(req):
                result *= (n - i)
            return result
        result = 1
        for pos in range(1, req + 1):
            cnt = len(self._caballos_por_puesto.get(pos, []))
            if cnt == 0:
                return 0
            result *= cnt
        return result


    # --- _validar_apuesta ---
    def _validar_apuesta(self):
        tipo = self.tipo_apuesta.get()
        if tipo in TIPOS_PICK:
            n_slots = PICK_CARRERAS[tipo]
            for slot in range(n_slots):
                sel = self._pick_selecciones.get(slot, {})
                if not sel.get("carrera"):
                    return f"Leg {slot+1}: seleccione una carrera"
                if not sel.get("caballo"):
                    return f"Leg {slot+1}: ingrese el número del caballo y pulse Enter"
            if self.monto < MONTO_MINIMO:
                return f"Monto mínimo: {formato_monto(MONTO_MINIMO)}"
            motivo = self._chequear_limite_apuesta()
            if motivo:
                return motivo
            return None
        if not self.carrera_actual:
            return "Seleccione una carrera"
        if carrera_cerrada_para_local(self.carrera_actual, getattr(self, "local_id", None)):
            return f"Esta carrera ya cerró apuestas (#{self.carrera_actual['numero']})"
        if tipo in TIPOS_COMBINADOS:
            motivo = self._validar_seleccion_combinada()
            if motivo:
                return motivo
        else:
            req = CABALLOS_REQUERIDOS[tipo]
            if len(self.caballos_seleccionados) != req:
                return f"{tipo}: ingrese el número del caballo y pulse Enter"
        if self.monto < MONTO_MINIMO:
            return f"Monto mínimo: {formato_monto(MONTO_MINIMO)}"
        motivo = self._chequear_tope_pool()
        if motivo:
            return motivo
        motivo = self._chequear_limite_apuesta()
        if motivo:
            return motivo
        return None

    def _chequear_limite_apuesta(self):
        """Bloquea el ticket si su monto supera el límite de apuesta por ticket
        (general o el del hipódromo actual) que definió el dueño."""
        cid = getattr(self, "cliente_id", 1)
        try:
            hip = self.hipodromo_actual["nombre"] if self.hipodromo_actual else None
        except Exception:
            hip = None
        lim = limite_apuesta(cid, hip)
        if lim > 0 and (self.monto or 0) > lim:
            return f"El máximo por ticket es {formato_monto(lim)}. Reduce el monto."
        lim_min = limite_apuesta_min(cid)
        if lim_min > 0 and (self.monto or 0) < lim_min:
            return f"El mínimo por ticket es {formato_monto(lim_min)}. Aumenta el monto."
        return None

    def _chequear_tope_pool(self):
        """Bloquea nuevas apuestas si el hipódromo actual ya alcanzó el tope de pool
        que definió el dueño. El tope se comparte vía la DB (negocio_config)."""
        try:
            hip = self.hipodromo_actual["nombre"] if self.hipodromo_actual else None
        except Exception:
            hip = None
        if not hip:
            return None
        cid = getattr(self, "cliente_id", 1)
        topes = neg_get(cid, "pool_limite", {}) or {}
        topes_car = neg_get(cid, "pool_limite_carrera", {}) or {}
        tope = float(topes.get(hip, 0) or 0)
        # Tope por CARRERA específica de este hipódromo (además del tope de hipódromo).
        car = getattr(self, "carrera_actual", None) or {}
        num_car = car.get("numero")
        dbid_car = car.get("db_carrera_id")
        tope_car = float(topes_car.get(f"{hip}|{num_car}", 0) or 0)
        if tope <= 0 and tope_car <= 0:
            return None
        # Solo carreras de HOY de este hipódromo (cargadas en HIPODROMOS) cuentan
        # para el tope — igual que en _exposicion_hipodromos: un ticket ganador
        # viejo sin cobrar de otro día no debe bloquear apuestas nuevas de hoy.
        # Un ticket SIN db_carrera_id (aún no enlazado a la DB) se sigue contando
        # por seguridad: mejor ser más estricto con el tope que dejarlo pasar.
        dbids_hoy_hip = set()
        for h in HIPODROMOS:
            if h.get("nombre") == hip:
                for c in h.get("carreras", []):
                    d = c.get("db_carrera_id")
                    if d is not None:
                        dbids_hoy_hip.add(d)
        ap_hip = 0.0; ap_car = 0.0
        for t in load_tickets(cid):
            if t.get("hipodromo") != hip or t.get("anulado") or t.get("cobrado"):
                continue
            if t.get("resultado", "pendiente") not in ("pendiente", "ganador"):
                continue
            dbid_t = t.get("db_carrera_id")
            if dbid_t is not None and dbid_t not in dbids_hoy_hip:
                continue   # carrera de otro día: no cuenta para el tope de hoy
            monto = t.get("monto", 0) or 0
            ap_hip += monto
            if dbid_car is not None and dbid_t == dbid_car:
                ap_car += monto
        nuevo = self.monto or 0
        if tope_car > 0 and ap_car + nuevo > tope_car:
            return (f"La carrera {num_car} de «{hip}» alcanzó su tope de "
                    f"{formato_monto(tope_car)} (va {formato_monto(ap_car)}). "
                    f"No se aceptan más apuestas de esa carrera.")
        if tope > 0 and ap_hip + nuevo > tope:
            return (f"«{hip}» alcanzó su tope de {formato_monto(tope)} "
                    f"(va {formato_monto(ap_hip)}). No se aceptan más apuestas de ese hipódromo.")
        return None


    # --- _caballos_del_ticket ---
    def _caballos_del_ticket(self):
        tipo = self.tipo_apuesta.get()
        if tipo in TIPOS_PICK:
            n_slots = PICK_CARRERAS[tipo]
            return [self._pick_selecciones[s]["caballo"]
                    for s in range(n_slots)
                    if self._pick_selecciones.get(s, {}).get("caballo")]
        if tipo not in TIPOS_COMBINADOS:
            return list(self.caballos_seleccionados)
        todos, seen = [], set()
        for key in ["box", 1, 2, 3, 4]:
            for c in self._caballos_por_puesto.get(key, []):
                if c["num"] not in seen:
                    todos.append(c)
                    seen.add(c["num"])
        return todos


    # --- _emitir_directo ---
    def _emitir_directo(self):
        try:
            motivo = self._validar_apuesta()
            if motivo is not None:
                self._mostrar_aviso(motivo)
                return
            self._abrir_modal_confirmacion()
        except Exception as exc:
            import traceback
            import tkinter.messagebox as _mb
            _mb.showerror("Error al emitir", traceback.format_exc())


    # --- _abrir_modal_confirmacion ---
    def _abrir_modal_confirmacion(self):
        T       = self.T
        tipo    = self.tipo_apuesta.get()
        jugadas = self._calcular_jugadas()
        req     = CABALLOS_REQUERIDOS.get(tipo, 1)
        n_slots = PICK_CARRERAS.get(tipo, 0)
        alto    = 500 + (n_slots * 22 if tipo in TIPOS_PICK else 0)

        modal = tk.Toplevel(self.root)
        modal.title("Confirmar ticket")
        modal.configure(bg=T["panel"])
        modal.resizable(False, False)
        modal.transient(self.root)
        modal.grab_set()
        ancho = 520
        x = self.root.winfo_x() + (self.root.winfo_width()  - ancho) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - alto)  // 2
        modal.geometry(f"{ancho}x{alto}+{x}+{y}")

        tk.Label(modal, text="CONFIRMAR TICKET", bg=COLOR_AZUL, fg="white",
                 font=self.f_titulo, pady=10).pack(fill="x")

        frame = tk.Frame(modal, bg=T["panel"])
        frame.pack(fill="both", expand=True, padx=22, pady=14)

        if tipo in TIPOS_PICK:
            hipodromo_nombre = self.hipodromo_actual["nombre"] if self.hipodromo_actual else "—"
            datos = [
                ("Hipódromo:", hipodromo_nombre),
                ("Tipo:",      tipo),
                ("Monto:",     formato_monto(self.monto)),
            ]
            for slot in range(n_slots):
                sel = self._pick_selecciones.get(slot, {})
                c   = sel.get("carrera")
                cab = sel.get("caballo")
                c_txt   = f"#{c['numero']} {c['nombre']}" if c else "?"
                cab_txt = f"#{cab['num']} {cab['nombre']} ({_fmt_odds(cab)})" if cab else "?"
                datos.append((f"Leg {slot+1}:", f"{c_txt}  →  {cab_txt}"))
            datos.append(("Premio estimado:", formato_monto(self._calcular_premio())))
        elif tipo in TIPOS_COMBINADOS:
            box = self._caballos_por_puesto.get("box", [])
            if box:
                sel_txt = "CAJA: " + ", ".join(f"#{c['num']} {c['nombre']}" for c in box)
            else:
                partes = []
                for pos in range(1, req + 1):
                    cabs = self._caballos_por_puesto.get(pos, [])
                    if cabs:
                        partes.append(POS_LABELS_SHORT[pos] + ": "
                                      + ", ".join(f"#{c['num']}" for c in cabs))
                sel_txt = "  |  ".join(partes) if partes else "(sin selección)"
            datos = [
                ("Hipódromo:",        self.hipodromo_actual["nombre"]),
                ("Carrera:",          f"#{self.carrera_actual['numero']} "
                                      f"{self.carrera_actual['nombre']}"),
                ("Tipo:",             tipo),
                ("Selección:",        sel_txt),
                ("Jugadas:",          str(jugadas)),
                ("Apuesta unitaria:", formato_monto(self.monto)),
                ("Total apuesta:",    formato_monto(self.monto * jugadas)),
            ]
        else:
            cab     = self.caballos_seleccionados[0]
            cab_txt = f"#{cab['num']} {cab['nombre']}  ({_fmt_odds(cab)})"
            datos = [
                ("Hipódromo:",       self.hipodromo_actual["nombre"]),
                ("Carrera:",         f"#{self.carrera_actual['numero']} "
                                     f"{self.carrera_actual['nombre']}"),
                ("Tipo:",            tipo),
                ("Caballo:",         cab_txt),
                ("Monto:",           formato_monto(self.monto)),
            ]

        for etq, val in datos:
            row = tk.Frame(frame, bg=T["panel"])
            row.pack(fill="x", pady=3)
            tk.Label(row, text=etq, bg=T["panel"], fg=T["texto_sec"],
                     font=self.f_pequena, width=18, anchor="nw").pack(side="left")
            tk.Label(row, text=val, bg=T["panel"], fg=T["texto"],
                     font=self.f_normal, anchor="w", justify="left",
                     wraplength=300).pack(side="left", fill="x")

        tk.Frame(frame, bg=T["borde"], height=1).pack(fill="x", pady=(8, 4))
        tk.Label(frame,
                 text="Al confirmar se genera el ticket con el PIN del cliente (impreso).",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena).pack()

        f_btns = tk.Frame(modal, bg=T["panel"])
        f_btns.pack(fill="x", padx=22, pady=(4, 16))

        RoundedButton(f_btns, text="Cancelar", font=self.f_subtitulo,
                  bg=T["suave"], fg=T["texto"], app_bg=T["panel"],
                  pady=12, cursor="hand2",
                  command=modal.destroy
                  ).pack(side="left", expand=True, fill="x", padx=(0, 6))

        btn_confirmar = RoundedButton(
            f_btns, text="✓  CONFIRMAR  [Enter]", font=self.f_subtitulo,
            bg=COLOR_VERDE, fg="white", app_bg=T["panel"],
            pady=12, cursor="hand2",
            command=lambda: self._confirmar_ticket(modal))
        btn_confirmar.pack(side="left", expand=True, fill="x", padx=(6, 0))

        modal.bind("<Return>", lambda e: self._confirmar_ticket(modal))
        btn_confirmar.focus_set()


    # --- _confirmar_ticket ---
    def _confirmar_ticket(self, modal):
        if not modal.winfo_exists():
            return
        modal.destroy()
        self._procesar_emision()


    # --- _procesar_emision ---
    def _procesar_emision(self):
        tipo    = self.tipo_apuesta.get()
        jugadas = self._calcular_jugadas()
        pin     = self._generar_pin()

        if tipo in TIPOS_PICK:
            n_slots = PICK_CARRERAS[tipo]
            primera_carrera = self._pick_selecciones.get(0, {}).get("carrera") or {}
            _carrera_nombre = (f"#{primera_carrera.get('numero','')} "
                               f"{primera_carrera.get('nombre','')}") if primera_carrera else "—"
            legs = []
            for slot in range(n_slots):
                sel = self._pick_selecciones.get(slot, {})
                c   = sel.get("carrera", {})
                cab = sel.get("caballo", {})
                legs.append({"carrera_id": c.get("id"), "carrera_num": c.get("numero"),
                             "db_carrera_id": c.get("db_carrera_id"),
                             "carrera_nombre": c.get("nombre"), "caballo_num": cab.get("num"),
                             "caballo_nombre": cab.get("nombre"), "odds": cab.get("odds")})
            num_caja = _proximo_num_caja(self.caja_id, self.cliente_id)
            ticket = {
                "id":           self.proximo_id,
                "codigo":       f"{self.caja_id}-{num_caja:04d}",
                "pin":          pin,
                "fecha":        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "hipodromo":    self.hipodromo_actual["nombre"],
                "carrera_id":   primera_carrera.get("id", 0),
                "db_carrera_id": primera_carrera.get("db_carrera_id"),
                "carrera_nombre": _carrera_nombre,
                "carrera":      f"{self.hipodromo_actual['nombre']} · {_carrera_nombre}",
                "tipo":         tipo,
                "caballos":     self._caballos_del_ticket(),
                "pick_legs":    legs,
                "monto":        self.monto,
                "jugadas":      1,
                "apuesta_unitaria": self.monto,
                "total_apuesta": self.monto,
                "caballos_por_puesto": {},
                "premio":       self._calcular_premio(),
                "anulado":      False,
                "cobrado":      False,
                "resultado":    "pendiente",
                "caja_id":      self.caja_id,
                "cliente_id":   self.cliente_id,
                "caja_num":     self.caja_num,
                "cajero_nombre": self.cajero_nombre,
                "num_caja":     num_caja,
            }
        else:
            _carrera_nombre = (f"#{self.carrera_actual['numero']} "
                               f"{self.carrera_actual['nombre']}")
            num_caja = _proximo_num_caja(self.caja_id, self.cliente_id)
            ticket = {
                "id":              self.proximo_id,
                "codigo":          f"{self.caja_id}-{num_caja:04d}",
                "pin":             pin,
                "fecha":           datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "hipodromo":       self.hipodromo_actual["nombre"],
                "carrera_id":      self.carrera_actual["id"],
                "db_carrera_id":   self.carrera_actual.get("db_carrera_id"),
                "carrera_nombre":  _carrera_nombre,
                "carrera":         f"{self.hipodromo_actual['nombre']} · {_carrera_nombre}",
                "tipo":            tipo,
                "caballos":        self._caballos_del_ticket(),
                "monto":           self.monto,
                "jugadas":         jugadas,
                "apuesta_unitaria": self.monto,
                "total_apuesta":   self.monto * jugadas,
                "caballos_por_puesto": {
                    str(k): [c["num"] for c in v]
                    for k, v in self._caballos_por_puesto.items() if v
                },
                "premio":       self._calcular_premio(),
                "anulado":      False,
                "cobrado":      False,
                "resultado":    "pendiente",
                "caja_id":      self.caja_id,
                "cliente_id":   self.cliente_id,
                "caja_num":     self.caja_num,
                "cajero_nombre": self.cajero_nombre,
                "num_caja":     num_caja,
            }

        self.tickets.append(ticket)
        self.total_sesion += ticket["total_apuesta"]
        self.proximo_id   += 1
        save_ticket(ticket)
        # Sincronización con el servidor central EN SEGUNDO PLANO: la emisión no debe
        # bloquearse por la red. Si falla, queda pendiente en cola_sincronizacion.
        threading.Thread(target=_encolar_sincronizacion, args=(ticket["id"],),
                         daemon=True).start()

        self._actualizar_contadores()
        self._refrescar_ventana_historial()

        # Resetear selección
        self.caballos_seleccionados = []
        self._caballos_por_puesto   = {1: [], 2: [], 3: [], 4: [], "box": []}
        self._pick_selecciones      = {}
        self._pick_entries          = []
        self._chk_vars              = {}
        self.caballo_simple_sel     = None
        self.var_num_caballo.set("")
        self.var_monto.set("")

        self._actualizar_vista_caballos(tipo)
        self._actualizar_panel_derecho()
        self._mostrar_ticket_impreso(ticket)
        self.root.after(50, self._focus_busq_hip_entry)


    # --- _reimprimir_ultimo ---
    def _reimprimir_ultimo(self):
        """Reimprime el último ticket emitido en esta sesión (no genera nuevo ticket)."""
        from tkinter import messagebox as _mb
        tickets_caja = [t for t in self.tickets if t.get("caja_id") == self.caja_id]
        if not tickets_caja:
            _mb.showinfo("Reimprimir", "No hay tickets emitidos en esta sesión.")
            return
        ultimo = tickets_caja[-1]
        self._mostrar_ticket_impreso(ultimo)
        self._mostrar_toast(f"🖨 Reimprimiendo {ultimo['codigo']}")


    # --- _guardar_ticket_txt ---
    def _guardar_ticket_txt(self, codigo: str, texto: str):
        """Guarda el ticket como archivo .txt en la carpeta Tickets/ junto a cajero.py."""
        try:
            carpeta = os.path.join(_DIR, "Tickets")
            os.makedirs(carpeta, exist_ok=True)
            nombre  = codigo.replace("/", "-").replace("\\", "-") + ".txt"
            ruta    = os.path.join(carpeta, nombre)
            # Limpiar marcas de formato antes de guardar
            def _strip_marca(ln):
                for m in ("[SEDE]", "[SEP]", "[B]"):
                    if ln.startswith(m):
                        return ln[len(m):]
                return ln
            limpio = "\n".join(_strip_marca(ln) for ln in texto.split("\n"))
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(limpio)
        except Exception:
            pass

    # ── Impresión ESC/POS (Xprinter USB 66mm) ──────────────────────────────────

    # VID/PID conocidos de Xprinter.
    _XPRINTER_IDS: list[tuple[int, int]] = [
        (0x0483, 0x070B),   # Xprinter 58IIH (detectado en este sistema)
        (0x0483, 0x5743),   # Xprinter genérico
        (0x0493, 0x8760),   # XP-58 / XP-80
        (0x1504, 0x0006),   # XP-420B
        (0x28E9, 0x0289),   # variante común en Windows
    ]
    _ESCPOS_COLS = 32       # columnas a 58mm con font A estándar
    # La impresora ya NO está fija acá: la resuelve resolver_impresora() según lo
    # configurado en cada equipo, con auto-descubrimiento si nadie eligió nada.


    # --- _enviar_a_impresora ---
    def _enviar_a_impresora(self, texto: str):
        """
        Imprime en Xprinter 58IIH.
        Orden: win32print (driver instalado) → ESC/POS USB → PDF 58mm.
        """
        if self._imprimir_win32(texto):
            return
        if self._imprimir_escpos(texto):
            return
        self._imprimir_pdf_66mm(texto)


    # --- _imprimir_win32 ---
    def _imprimir_win32(self, texto: str) -> bool:
        """Imprime por el driver de Windows. La lógica está en `imprimir_win32()`
        a nivel de módulo para compartirla con la prueba de impresión del dueño."""
        return imprimir_win32(texto)


    # --- _imprimir_escpos ---
    def _imprimir_escpos(self, texto: str) -> bool:
        """
        Intenta imprimir via ESC/POS USB.
        Devuelve True si tuvo éxito, False si no hay impresora o hay error.
        """
        try:
            from escpos.printer import Usb as _EscUsb   # type: ignore
            import usb.core as _usb_core                # type: ignore
        except ImportError:
            return False

        printer = None
        for vid, pid in self._XPRINTER_IDS:
            dev = _usb_core.find(idVendor=vid, idProduct=pid)
            if dev is not None:
                try:
                    printer = _EscUsb(vid, pid)
                    break
                except Exception:
                    continue

        if printer is None:
            # Buscar cualquier dispositivo de impresión USB como último recurso
            try:
                for dev in _usb_core.find(find_all=True):
                    try:
                        cfg = dev.get_active_configuration()
                        for intf in cfg:
                            if intf.bInterfaceClass == 7:   # Printer class
                                vid = dev.idVendor
                                pid = dev.idProduct
                                printer = _EscUsb(vid, pid)
                                raise StopIteration
                    except StopIteration:
                        raise
                    except Exception:
                        continue
            except StopIteration:
                pass
            except Exception:
                pass

        if printer is None:
            return False

        try:
            cols = self._ESCPOS_COLS
            sep  = "-" * cols

            # Parsear líneas del texto pre-armado
            lineas = texto.split("\n")

            printer.set(align="center", bold=True, double_height=True, double_width=False)
            # Primera línea = sede
            if lineas:
                printer.text(lineas[0][:cols] + "\n")

            printer.set(align="left", bold=False, double_height=False)
            printer.text(sep + "\n")

            for ln in lineas[1:]:
                if not ln.strip():
                    continue
                if set(ln.strip()) <= {"-"}:
                    printer.text(sep + "\n")
                else:
                    # Ajustar líneas largas
                    while len(ln) > cols:
                        printer.text(ln[:cols] + "\n")
                        ln = ln[cols:]
                    printer.text(ln + "\n")

            printer.text(sep + "\n")
            printer.cut()
            return True
        except Exception:
            try:
                printer.close()
            except Exception:
                pass
            return False


    # --- _imprimir_pdf_66mm ---
class PagoManagerMixin:
    # --- _log_reembolso ---
    def _log_reembolso(self, ticket, monto_r, es_total):
        """Registra el reembolso automático en reembolsos.log (auditoría del dueño)."""
        try:
            _rp = _ruta_datos("reembolsos.log")
            with open(_rp, "a", encoding="utf-8") as f:
                nums = ",".join(str(c.get("num", "")) for c in ticket.get("caballos", []))
                clase = "TOTAL" if es_total else "PARCIAL"
                f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} · ticket {ticket.get('codigo')} "
                        f"· {ticket.get('carrera')} · {ticket.get('tipo')} #{nums} "
                        f"· reembolso {clase} {monto_r} (de {ticket.get('total_apuesta')}) "
                        f"· RETIRO (scratch)\n")
            _ocultar_ruta(_rp)
        except Exception:
            pass


    # --- _scratched_de_carrera ---
    def _scratched_de_carrera(self, ticket) -> set:
        """Retirados de la carrera del TICKET (por db_carrera_id, id estable)."""
        car = _carrera_viva(ticket)
        if not car:
            return set()
        return {str(c.get("num", "")) for c in car.get("caballos", [])
                if c.get("retirado")}


    # --- _monto_reembolso ---
    def _monto_reembolso(self, ticket):
        """Monto EXACTO a reembolsar por retiro, como las grandes casas:
        - Ganador/Place/Show y combinada straight: si el retirado está en la
          apuesta → se reembolsa TODO el ticket.
        - Exacta/Trifecta/Superfecta box/parcial: SOLO la porción de
          combinaciones que incluyen al caballo retirado; las demás siguen vivas.
        Devuelve (monto_reembolso, es_total)."""
        scratched = self._scratched_de_carrera(ticket)
        if not scratched:
            return 0, False
        tipo  = ticket.get("tipo") or ""
        unit  = ticket.get("monto", 0)
        total = ticket.get("total_apuesta", unit) or unit
        if tipo not in TIPOS_COMBINADOS:
            nums = {str(c.get("num", "")) for c in ticket.get("caballos", [])}
            return (total, True) if (nums & scratched) else (0, False)

        req = CABALLOS_REQUERIDOS.get(tipo, 2)
        cpp = ticket.get("caballos_por_puesto") or {}

        def perm(n, r):
            if n < r:
                return 0
            p = 1
            for i in range(r):
                p *= (n - i)
            return p

        box = cpp.get("box") or []
        if box:
            total_c = perm(len(box), req)
            vivos   = perm(len([x for x in box if str(x) not in scratched]), req)
        else:
            total_c = 1
            vivos   = 1
            for pos in range(1, req + 1):
                lst = cpp.get(str(pos)) or []
                total_c *= len(lst)
                vivos   *= len([x for x in lst if str(x) not in scratched])
        if total_c <= 0:
            return 0, False
        afectadas = total_c - vivos
        if afectadas <= 0:
            return 0, False
        return unit * afectadas, (vivos == 0)


    # --- _incentivo_pago ---
    def _incentivo_pago(self, stake_total):
        """Incentivo al jugador (extra que se suma al premio del ticket ganador).
        Configurable por el dueño:
          - 'fijo': una cantidad FIJA por ticket (ej. 600). [estándar]
          - 'pct' : un PORCENTAJE del monto apostado del ticket.
          - 'mil' : cantidad por cada $1000 apostado (comportamiento antiguo)."""
        cfg = self.config_app or {}
        try:
            inc = float(cfg.get("incentivo", 0) or 0)
        except Exception:
            inc = 0
        if inc <= 0 or stake_total <= 0:
            return 0
        tipo = cfg.get("incentivo_tipo", "fijo")
        if tipo == "pct":
            return int(stake_total * inc / 100.0)
        if tipo == "mil":
            unidad = moneda_actual().get("unidad", 1) or 1
            return (int(stake_total) // unidad) * int(inc)
        return int(inc)   # 'fijo': cantidad fija por ticket


    # --- _calcular_premio ---
    def _calcular_premio(self):
        tipo    = self.tipo_apuesta.get()
        jugadas = self._calcular_jugadas()
        if tipo in TIPOS_PICK:
            if self.monto <= 0:
                return 0
            n_slots = PICK_CARRERAS[tipo]
            producto = 1.0
            for slot in range(n_slots):
                cab = self._pick_selecciones.get(slot, {}).get("caballo")
                if not cab:
                    return 0
                producto *= cab["odds"]
            return int(self.monto * producto) + self._incentivo_pago(self.monto)
        if tipo in TIPOS_COMBINADOS:
            if self.monto <= 0 or jugadas == 0:
                return 0
            factor = {"Exacta": 8, "Trifecta": 25, "Superfecta": 50}[tipo]
            stake = self.monto * jugadas
            return stake * factor + self._incentivo_pago(stake)
        if self.monto <= 0 or not self.caballos_seleccionados:
            return 0
        odds   = self.caballos_seleccionados[0]["odds"]
        # odds es fraccionario (ganancia), +1 para incluir devolución del capital
        total_mult = odds + 1.0
        factor = {"Ganador": 1.0, "Place": 0.5, "Show": 0.25}.get(tipo, 1.0)
        return int(self.monto * total_mult * factor) + self._incentivo_pago(self.monto)

    # ── Validación ────────────────────────────────────────────────────────────


class DataManagerMixin:
    # --- _buscar_cobro ---
    def _buscar_cobro(self):
        from tkinter import messagebox as _mb
        pin = self.var_pin_cobrar.get().strip()
        if not pin:
            return
        # ANTI-FRAUDE: solo se busca entre los tickets de ESTA caja. Un cajero no
        # puede cobrar el ticket emitido por otra caja (evita cobros cruzados).
        # Si un PIN se reusó tras liquidarse un ticket viejo, se PREFIERE el ticket
        # cobrable (no cobrado/anulado/perdedor) para no confundir cobros tardíos.
        matches = [t for t in self.tickets
                   if str(t.get("pin", "")) == pin and t.get("caja_id") == self.caja_id]
        ticket = next((t for t in matches
                       if not t.get("cobrado") and not t.get("anulado")
                       and t.get("resultado") != "perdedor"), matches[0] if matches else None)
        if ticket is None:
            self.lbl_res_cobrar.configure(
                text="PIN no encontrado en esta caja.", fg=COLOR_ROJO)
            return
        # Vencimiento: pasado el plazo (24h por defecto) desde la EMISIÓN exacta,
        # el ticket ganador ya no se paga.
        try:
            horas_cobro = int(self.config_app.get("horas_cobro", 24) or 24)
            femi = datetime.strptime(ticket.get("fecha", "")[:19], "%Y-%m-%d %H:%M:%S")
            if ((datetime.now() - femi).total_seconds() > horas_cobro * 3600
                    and not ticket.get("cobrado")):
                self.lbl_res_cobrar.configure(text="")
                self.var_pin_cobrar.set("")
                _mb.showinfo("Ticket vencido",
                             f"Ticket {ticket['codigo']}: pasaron más de {horas_cobro} horas "
                             f"desde su emisión.\nEl plazo de cobro venció — no se paga.")
                return
        except Exception:
            pass
        self.lbl_res_cobrar.configure(text="")
        self.var_pin_cobrar.set("")
        codigo = ticket["codigo"]
        if ticket["anulado"]:
            _mb.showinfo("Cobro", f"Ticket {codigo} está anulado.")
        elif ticket.get("cobrado"):
            _mb.showinfo("Cobro", f"Ticket {codigo} ya fue cobrado.")
        elif ticket.get("resultado") in ("reembolso", "suspendida"):
            # Reembolso: retiro de caballo (scratch) o CARRERA SUSPENDIDA. Se devuelve el monto.
            _susp = ticket.get("resultado") == "suspendida"
            monto_reemb = ticket.get("reembolso_monto") or ticket.get("total_apuesta") or ticket.get("monto", 0)
            monto_str   = formato_monto(monto_reemb)
            ticket["premio"]  = monto_reemb
            ticket["cobrado"] = True
            update_ticket_status(ticket["id"], cobrado=True)
            update_ticket_premio(ticket["id"], monto_reemb)
            self._actualizar_contadores()
            self._refrescar_ventana_historial()
            _mb.showinfo("Carrera suspendida" if _susp else "Reembolso por retiro",
                         (f"Ticket {codigo}: la CARRERA fue SUSPENDIDA.\n\n" if _susp else
                          f"Ticket {codigo}: el caballo fue RETIRADO (scratch).\n\n")
                         + f"REEMBOLSAR AL APOSTADOR: {monto_str}\n"
                         + f"(apuesta total: {formato_monto(ticket.get('total_apuesta') or ticket.get('monto',0))})")
        elif ticket.get("resultado") == "perdedor":
            _mb.showinfo("Cobro", f"Ticket {codigo} PERDEDOR.\nNo hay pago.")
        elif ticket.get("resultado") == "pendiente" and self._ticket_tiene_caballo_retirado(ticket):
            # Caballo retirado → reembolso con el monto EXACTO (parcial en box).
            monto_reemb, es_total = self._monto_reembolso(ticket)
            if monto_reemb <= 0:
                monto_reemb = ticket.get("total_apuesta") or ticket.get("monto", 0)
                es_total = True
            monto_str = formato_monto(monto_reemb)
            total_str = formato_monto(ticket.get("total_apuesta") or ticket.get("monto", 0))
            clase = "TOTAL" if es_total else "PARCIAL (el resto del ticket sigue vivo)"
            if _mb.askyesno("Caballo retirado (scratch)",
                            f"Ticket {codigo}: caballo RETIRADO.\n\n"
                            f"Reembolso {clase}\n"
                            f"REEMBOLSAR AL APOSTADOR: {monto_str}\n"
                            f"(apuesta total: {total_str})\n\n"
                            f"¿Confirmar reembolso?"):
                ticket["reembolso_monto"] = monto_reemb
                update_ticket_reembolso(ticket["id"], monto_reemb)
                if es_total:
                    ticket["cobrado"] = True
                    ticket["premio"]  = monto_reemb
                    ticket["resultado"] = "reembolso"
                    update_ticket_status(ticket["id"], cobrado=True)
                    update_ticket_premio(ticket["id"], monto_reemb)
                    update_ticket_resultado(ticket["id"], "reembolso")
                self._actualizar_contadores()
                self._refrescar_ventana_historial()
                _mb.showinfo("Reembolso exitoso",
                             f"Ticket {codigo}: REEMBOLSAR {monto_str} al apostador.")
        elif ticket.get("resultado") != "ganador":
            _mb.showinfo("Cobro", f"Ticket {codigo} aún sin resultado.\nEspere el cierre de la carrera.")
        else:
            # PAGO CON DIVIDENDO OFICIAL. W/P/S del feed EN VIVO de TVG; exóticas de
            # pagos_carrera. NUNCA se paga con odds fijos.
            premio_real, hay = _resultado_ticket(ticket)
            if not hay:
                premio_real = None
            if premio_real is None:
                # El dividendo oficial aún no llegó (o TVG está retrasado). No se
                # paga con estimados; el cajero reintenta en unos minutos.
                _mb.showinfo(
                    "Dividendos aún no disponibles",
                    f"Ticket {codigo}: la carrera ya cerró pero los DIVIDENDOS "
                    f"OFICIALES todavía no están publicados.\n\n"
                    f"Espere unos minutos e intente cobrar de nuevo.")
                return
            # Incentivo del dueño sobre el dividendo oficial
            incentivo    = self._incentivo_pago(ticket.get("total_apuesta", ticket.get("monto", 0)))
            premio_final = premio_real + incentivo
            ticket["premio"] = premio_final
            update_ticket_premio(ticket["id"], premio_final)
            ticket["cobrado"] = True
            update_ticket_status(ticket["id"], cobrado=True)
            self._actualizar_contadores()
            self._refrescar_ventana_historial()
            extra = f"\n(incluye incentivo {formato_monto(incentivo)})" if incentivo > 0 else ""
            _mb.showinfo("Cobro exitoso",
                         f"Ticket {codigo} COBRADO.\n"
                         f"PAGAR AL APOSTADOR: {formato_monto(premio_final)}{extra}\n"
                         f"(dividendo oficial)")


    # --- _buscar_anulacion ---
    def _buscar_anulacion(self):
        from tkinter import messagebox as _mb
        pin = self.var_pin_anular.get().strip()
        if not pin:
            return
        # ANTI-FRAUDE: solo tickets de ESTA caja (no se anula el de otra caja).
        ticket = next((t for t in self.tickets
                       if str(t.get("pin", "")) == pin
                       and t.get("caja_id") == self.caja_id), None)
        if ticket is None:
            self.lbl_res_anular.configure(
                text="PIN no encontrado en esta caja.", fg=COLOR_ROJO)
            return
        self.lbl_res_anular.configure(text="")
        self.var_pin_anular.set("")
        codigo = ticket["codigo"]
        monto  = formato_monto(ticket["monto"])
        if ticket["anulado"]:
            _mb.showinfo("Anulación", f"Ticket {codigo} ya está anulado.")
        elif ticket.get("cobrado"):
            _mb.showinfo("Anulación", f"Ticket {codigo} ya fue cobrado.\nNo se puede anular.")
        else:
            carrera = buscar_carrera(ticket["carrera_id"])
            abierta = bool(carrera and estado_carrera(carrera) != "finished")
            caballo_retirado = self._ticket_tiene_caballo_retirado(ticket)
            if not abierta and not caballo_retirado:
                _mb.showinfo("Anulación", "No se puede anular:\nla carrera ya cerró.")
            else:
                if _mb.askyesno("Confirmar anulación",
                                f"¿Anular ticket {codigo} por {monto}?"):
                    self._ticket_anular = ticket
                    self._anular_ticket_gestion()


    # --- _anular_ticket_gestion ---
    def _anular_ticket_gestion(self):
        T = self.T
        ticket = self._ticket_anular
        if not ticket or ticket["anulado"] or ticket.get("cobrado"):
            return
        carrera = buscar_carrera(ticket["carrera_id"])
        if not carrera or estado_carrera(carrera) == "finished":
            self._mostrar_aviso("No se puede anular: esta carrera ya cerró apuestas")
            return
        ticket["anulado"]   = True
        update_ticket_status(ticket["id"], anulado=True)
        self.total_sesion  -= ticket["monto"]
        self._ticket_anular = None
        devuelto = formato_monto(ticket["monto"])
        self.lbl_res_anular.configure(
            text=f"✗ ANULADO {ticket['codigo']}\n{devuelto} devueltos.", fg=COLOR_ROJO)
        self.btn_anular_gestion.configure(state="disabled", bg=T["deshab"], cursor="arrow")
        self._actualizar_contadores()
        self._refrescar_ventana_historial()
        self._mostrar_aviso(f"Ticket {ticket['codigo']} ANULADO (-{devuelto})")


    # --- _abrir_ventana_historial ---
    def _abrir_ventana_historial(self):
        from tkinter import ttk
        if self._ventana_historial and self._ventana_historial.winfo_exists():
            self._ventana_historial.lift()
            return
        T    = self.T
        vent = tk.Toplevel(self.root)
        vent.title("Historial de Tickets — Reportes y Filtros")
        vent.configure(bg=T["panel"])
        vent.geometry("960x680")
        vent.minsize(720, 520)
        self._ventana_historial = vent
        _maximizar_ventana(vent)

        # ── Título ────────────────────────────────────────────────────────────
        tk.Label(vent, text="📋  HISTORIAL — REPORTES Y FILTROS",
                 bg=COLOR_AZUL, fg="white", font=self.f_titulo, pady=10).pack(fill="x")

        # ── Panel de filtros ──────────────────────────────────────────────────
        f_filtros = tk.Frame(vent, bg=T["suave"],
                             highlightbackground=T["borde"], highlightthickness=1)
        f_filtros.pack(fill="x", padx=12, pady=(8, 4))

        # Fila 1: filtros rápidos de período
        f_rap = tk.Frame(f_filtros, bg=T["suave"])
        f_rap.pack(fill="x", padx=8, pady=(6, 2))
        tk.Label(f_rap, text="Período:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal_bold).pack(side="left", padx=(0, 8))
        for lbl, periodo in [("Hoy", "hoy"), ("Ayer", "ayer"),
                              ("Esta semana", "semana"), ("Este mes", "mes"), ("Todos", "todos")]:
            RoundedButton(f_rap, text=lbl, font=self.f_pequena,
                      bg=COLOR_AZUL, fg="white", app_bg=T["suave"],
                      padx=10, pady=3, cursor="hand2",
                      command=lambda p=periodo: self._set_filtro_fecha_rapido(p)
                      ).pack(side="left", padx=2)

        # Fila 2: rango fechas + estado
        f_rng = tk.Frame(f_filtros, bg=T["suave"])
        f_rng.pack(fill="x", padx=8, pady=(2, 2))
        tk.Label(f_rng, text="Desde:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left")
        self._var_hist_desde = tk.StringVar()
        self._var_hist_desde.trace_add("write", lambda *a: self._hist_trace_refrescar())
        tk.Entry(f_rng, textvariable=self._var_hist_desde, font=self.f_normal,
                 bg=T["panel"], fg=T["texto"], width=11, relief="flat",
                 highlightthickness=1, highlightbackground=T["borde"],
                 insertbackground=T["texto"]
                 ).pack(side="left", padx=(4, 12), ipady=3)
        tk.Label(f_rng, text="Hasta:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left")
        self._var_hist_hasta = tk.StringVar()
        self._var_hist_hasta.trace_add("write", lambda *a: self._hist_trace_refrescar())
        tk.Entry(f_rng, textvariable=self._var_hist_hasta, font=self.f_normal,
                 bg=T["panel"], fg=T["texto"], width=11, relief="flat",
                 highlightthickness=1, highlightbackground=T["borde"],
                 insertbackground=T["texto"]
                 ).pack(side="left", padx=(4, 16), ipady=3)
        tk.Label(f_rng, text="Estado:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left")
        self._var_hist_estado = tk.StringVar(value="Todos")
        estados_hist = ["Todos", "Abierto", "Pendiente", "Cobrado", "Perdedor",
                        "Reembolso", "Suspendida", "Vencido", "Anulado"]
        cb_estado_hist = ttk.Combobox(f_rng, textvariable=self._var_hist_estado,
                                      values=estados_hist, state="readonly",
                                      width=11, font=self.f_normal)
        cb_estado_hist.pack(side="left", padx=4)
        cb_estado_hist.bind("<<ComboboxSelected>>", lambda e: self._refrescar_ventana_historial())

        tk.Label(f_rng, text="Tipo:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left", padx=(16, 0))
        self._var_hist_tipo = tk.StringVar(value="Todos")
        tipos_hist = ["Todos", "Ganador", "Place", "Show", "Exacta", "Trifecta",
                      "Superfecta", "Quinela", "Pick3", "Pick4", "Pick5", "Pick6"]
        cb_tipo_hist = ttk.Combobox(f_rng, textvariable=self._var_hist_tipo, values=tipos_hist,
                                    state="readonly", width=12, font=self.f_normal)
        cb_tipo_hist.pack(side="left", padx=4)
        cb_tipo_hist.bind("<<ComboboxSelected>>", lambda e: self._refrescar_ventana_historial())

        tk.Label(f_rng, text="Hipódromo:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left", padx=(10, 0))
        # Solo los hipódromos permitidos para ESTA caja (respeta también la
        # restricción por cajero, no solo la del negocio) — antes listaba todos
        # los de la tarjeta en vivo de TVG, incluidos los desactivados.
        _perm_hist_caj = _codigos_permitidos(self.config_app, self.caja_id)
        hips_hist = ["Todos"] + [h.get("nombre", "") for h in HIPODROMOS
                                 if _perm_hist_caj is None or h.get("codigo") in _perm_hist_caj]
        self._var_hist_hip = tk.StringVar(value="Todos")
        cb_hip_hist = ttk.Combobox(f_rng, textvariable=self._var_hist_hip, values=hips_hist,
                                   state="readonly", width=18, font=self.f_normal)
        cb_hip_hist.pack(side="left", padx=4)
        cb_hip_hist.bind("<<ComboboxSelected>>", lambda e: self._refrescar_ventana_historial())

        # Fila 3: búsqueda texto
        f_busq = tk.Frame(f_filtros, bg=T["suave"])
        f_busq.pack(fill="x", padx=8, pady=(2, 6))
        tk.Label(f_busq, text="Buscar:", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left")
        self._var_buscar_hist = tk.StringVar()
        self._var_buscar_hist.trace_add("write", lambda *a: self._refrescar_ventana_historial())
        tk.Entry(f_busq, font=self.f_normal, textvariable=self._var_buscar_hist,
                 bg=T["panel"], fg=T["texto"], insertbackground=T["texto"],
                 highlightthickness=1, highlightbackground=T["borde"], relief="flat"
                 ).pack(side="left", fill="x", expand=True, padx=8, ipady=3)

        # ── Resumen numérico ──────────────────────────────────────────────────
        f_res = tk.Frame(vent, bg=COLOR_AZUL)
        f_res.pack(fill="x", padx=12, pady=(0, 4))
        for col in range(7):
            f_res.grid_columnconfigure(col, weight=1)
        self._lbl_hist_emitidos = tk.Label(f_res, text="Emitidos\n—",
                                            bg=COLOR_AZUL, fg="white",
                                            font=self.f_normal_bold, justify="center")
        self._lbl_hist_emitidos.grid(row=0, column=0, padx=4, pady=6)
        self._lbl_hist_cobrados = tk.Label(f_res, text="Cobrados\n—",
                                            bg=COLOR_AZUL, fg=COLOR_VERDE,
                                            font=self.f_normal_bold, justify="center")
        self._lbl_hist_cobrados.grid(row=0, column=1, padx=4)
        self._lbl_hist_pendientes = tk.Label(f_res, text="Pendientes\n—",
                                             bg=COLOR_AZUL, fg=COLOR_AMBAR,
                                             font=self.f_normal_bold, justify="center")
        self._lbl_hist_pendientes.grid(row=0, column=2, padx=4)
        self._lbl_hist_anulados = tk.Label(f_res, text="Anulados\n—",
                                            bg=COLOR_AZUL, fg="#FCA5A5",
                                            font=self.f_normal_bold, justify="center")
        self._lbl_hist_anulados.grid(row=0, column=3, padx=4)
        self._lbl_hist_apostado = tk.Label(f_res, text="Total apostado\n—",
                                            bg=COLOR_AZUL, fg="#BFDBFE",
                                            font=self.f_normal_bold, justify="center")
        self._lbl_hist_apostado.grid(row=0, column=4, padx=4)
        self._lbl_hist_pagado   = tk.Label(f_res, text="Total cobrado\n—",
                                            bg=COLOR_AZUL, fg=COLOR_VERDE,
                                            font=self.f_normal_bold, justify="center")
        self._lbl_hist_pagado.grid(row=0, column=5, padx=4)
        self._lbl_hist_utilidad = tk.Label(f_res, text="Utilidad\n—",
                                            bg=COLOR_AZUL, fg="white",
                                            font=self.f_normal_bold, justify="center")
        self._lbl_hist_utilidad.grid(row=0, column=6, padx=4)

        # ── Lista de tickets ──────────────────────────────────────────────────
        from tkinter import ttk
        f_lista = tk.Frame(vent, bg=T["suave"],
                           highlightbackground=T["borde"], highlightthickness=1)
        f_lista.pack(fill="both", expand=True, padx=12, pady=4)
        f_lista.rowconfigure(0, weight=1)
        f_lista.columnconfigure(0, weight=1)
        scroll = tk.Scrollbar(f_lista)
        scroll.grid(row=0, column=1, sticky="ns")
        # Orden pedido por Danny: Hipódromo, Apuesta, Carrera, Monto, Estado
        # (la carrera ya no queda de última, va justo después del tipo de apuesta).
        _hcols = ("num", "codigo", "fecha", "hora", "hipodromo", "tipo", "carrera", "monto", "estado")
        self._tree_hist = ttk.Treeview(f_lista, columns=_hcols, show="headings",
                                       yscrollcommand=scroll.set)
        _hdefs = [("num", "#", 46, "center"), ("codigo", "CÓDIGO", 130, "w"),
                  ("fecha", "FECHA", 110, "center"), ("hora", "HORA", 90, "center"),
                  ("hipodromo", "HIPÓDROMO", 170, "w"), ("tipo", "APUESTA", 120, "w"),
                  ("carrera", "CARRERA", 70, "center"), ("monto", "MONTO", 110, "e"),
                  ("estado", "ESTADO", 120, "w")]
        for _c, _t, _w, _a in _hdefs:
            self._tree_hist.heading(_c, text=_t, anchor=("center" if _a == "center" else "w"))
            self._tree_hist.column(_c, width=_w, anchor=_a, stretch=True)
        # Filas alternas en NARANJA (una clara y otra un poco más oscura, texto oscuro legible)
        # + separadores de fila; las columnas quedan divididas por el encabezado del Treeview.
        _hst = ttk.Style()
        _hst.configure("Hist.Treeview", rowheight=28, font=self.f_normal,
                       borderwidth=0, relief="flat")
        _hst.configure("Hist.Treeview.Heading", font=self.f_normal_bold)
        self._tree_hist.configure(style="Hist.Treeview")
        self._tree_hist.tag_configure("par",   background="#FFF2E0", foreground="#3A2410")
        self._tree_hist.tag_configure("impar", background="#FCD9A8", foreground="#3A2410")
        # Colores por estado (pedido de Danny): verde = plata a favor (el cliente
        # perdió), rojo = plata que debemos (ganó y falta pagarle), negro = todavía
        # no se sabe (carrera sin correr).
        for _est, _col in COLORES_ESTADO_HISTORIAL.items():
            self._tree_hist.tag_configure(f"est_{_est}", foreground=_col)
        self._tree_hist.grid(row=0, column=0, sticky="nsew")
        scroll.config(command=self._tree_hist.yview)
        self._tree_hist.bind("<Double-Button-1>", self._detalle_desde_historial)

        self._lbl_hist_info = tk.Label(vent, text="", bg=T["panel"],
                                       fg=T["texto_sec"], font=self.f_pequena)
        self._lbl_hist_info.pack(pady=(0, 2))

        # ── Botones de acción ─────────────────────────────────────────────────
        f_btns = tk.Frame(vent, bg=T["panel"])
        f_btns.pack(fill="x", padx=12, pady=(0, 10))
        RoundedButton(f_btns, text="📥  LOG PDF", font=self.f_normal_bold,
                  bg=COLOR_VERDE, fg="white", app_bg=T["panel"],
                  padx=16, pady=7, cursor="hand2",
                  command=self._exportar_log_pdf
                  ).pack(side="left", padx=(0, 6))
        RoundedButton(f_btns, text="📊  CIERRE DE CAJA", font=self.f_normal_bold,
                  bg=COLOR_AMBAR, fg="white", app_bg=T["panel"],
                  padx=16, pady=7, cursor="hand2",
                  command=self._exportar_cierre_caja_pdf
                  ).pack(side="left", padx=6)

        RoundedButton(f_btns, text="Cerrar", font=self.f_normal_bold,
                  bg=T["suave"], fg=T["texto"], app_bg=T["panel"],
                  padx=16, pady=7, cursor="hand2",
                  command=vent.destroy
                  ).pack(side="right")

        # Filtro inicial: hoy
        ahora = datetime.now()
        self._var_hist_desde.set(ahora.strftime("%d/%m/%Y"))
        self._var_hist_hasta.set(ahora.strftime("%d/%m/%Y"))
        self._refrescar_ventana_historial()


    # --- _refrescar_ventana_historial ---
    def _refrescar_ventana_historial(self):
        if not self._ventana_historial or not self._ventana_historial.winfo_exists():
            return
        filtrados = self._tickets_filtrados()
        self._indice_listbox = filtrados

        # Tabla (Treeview): columnas reales + filas alternas en naranja.
        self._tree_hist.delete(*self._tree_hist.get_children())
        for idx, t in enumerate(filtrados, start=1):
            estado_txt, _color = self._estado_ticket_display(t)
            icono = ("✗" if t["anulado"] else
                     "✓" if t.get("cobrado") else
                     "★" if t.get("resultado") == "ganador" else
                     "✗" if t.get("resultado") == "perdedor" else "·")
            monto_str = formato_monto(t.get("total_apuesta", t["monto"]))
            dt_t      = self._parse_fecha_ticket(t["fecha"])
            fecha_str = dt_t.strftime("%Y-%m-%d") if dt_t != datetime.min else "—"
            hora_str  = dt_t.strftime("%H:%M:%S") if dt_t != datetime.min else "—"
            _tag = "par" if idx % 2 else "impar"
            _est_tag = f"est_{estado_txt}"
            numero_c = _num_carrera_ticket(t)
            self._tree_hist.insert("", "end", tags=(_tag, _est_tag), values=(
                f"{icono} {idx}", t["codigo"], fecha_str, hora_str,
                t.get("hipodromo", "")[:22], t["tipo"],
                f"#{numero_c}" if numero_c else "—", monto_str, estado_txt))

        info = (f"Sin resultados para los filtros aplicados."
                if not filtrados
                else f"Mostrando {len(filtrados)} de {len(self.tickets)} ticket(s).")
        try:
            self._lbl_hist_info.configure(text=info)
        except tk.TclError:
            pass

        # Resumen
        try:
            if not self._lbl_hist_emitidos.winfo_exists():
                return
        except (tk.TclError, AttributeError):
            return

        emitidos   = len(filtrados)
        cobrados   = sum(1 for t in filtrados if t.get("cobrado"))
        pendientes = sum(1 for t in filtrados
                        if not t["anulado"] and not t.get("cobrado")
                        and t.get("resultado") == "ganador")
        anulados   = sum(1 for t in filtrados if t["anulado"])
        apostado   = sum(t["monto"] for t in filtrados if not t["anulado"])
        pagado     = sum(t["premio"] for t in filtrados if t.get("cobrado"))
        utilidad   = apostado - pagado
        u_color    = COLOR_VERDE if utilidad >= 0 else "#FCA5A5"

        self._lbl_hist_emitidos.configure(text=f"Emitidos\n{emitidos}")
        self._lbl_hist_cobrados.configure(text=f"Cobrados\n{cobrados}")
        self._lbl_hist_pendientes.configure(text=f"Pendientes\n{pendientes}")
        self._lbl_hist_anulados.configure(text=f"Anulados\n{anulados}")
        self._lbl_hist_apostado.configure(text=f"Total apostado\n{formato_monto(apostado)}")
        self._lbl_hist_pagado.configure(text=f"Total cobrado\n{formato_monto(pagado)}")
        self._lbl_hist_utilidad.configure(
            text=f"Utilidad\n{formato_monto(utilidad)}", fg=u_color)


    # --- _detalle_desde_historial ---
    def _detalle_desde_historial(self, event):
        sel = self._tree_hist.selection()
        if not sel:
            return
        # El índice de la fila en el Treeview corresponde 1:1 con la lista filtrada.
        idx = self._tree_hist.index(sel[0])
        if idx < 0 or idx >= len(self._indice_listbox):
            return
        self._abrir_modal_detalle(self._indice_listbox[idx])

    # ── Filtros, resumen y exportación ────────────────────────────────────────
    @staticmethod

    # --- _parse_fecha_ticket ---
    def _parse_fecha_ticket(fecha_str):
        for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
            try:
                return datetime.strptime(fecha_str, fmt)
            except (ValueError, TypeError):
                pass
        return datetime.min


    # --- _tickets_filtrados ---
    def _tickets_filtrados(self):
        """Aplica todos los filtros activos y retorna lista de tickets de esta caja."""
        # Solo tickets de esta caja
        tickets = [t for t in self.tickets if t.get("caja_id") == self.caja_id]

        # Texto libre
        busq = getattr(self, "_var_buscar_hist", None)
        txt  = busq.get().strip().lower().lstrip("#") if busq else ""
        if txt:
            tickets = [t for t in tickets
                       if txt in str(t["id"])
                       or txt in t["codigo"].lower()
                       or txt in t["tipo"].lower()
                       or txt in t.get("hipodromo", "").lower()]

        # Desde
        var_d = getattr(self, "_var_hist_desde", None)
        d_str = var_d.get().strip() if var_d else ""
        if d_str:
            try:
                desde = datetime.strptime(d_str, "%d/%m/%Y")
                tickets = [t for t in tickets
                           if self._parse_fecha_ticket(t["fecha"]) >= desde]
            except ValueError:
                pass

        # Hasta (inclusive: incluye todo el día)
        var_h = getattr(self, "_var_hist_hasta", None)
        h_str = var_h.get().strip() if var_h else ""
        if h_str:
            try:
                hasta = datetime.strptime(h_str, "%d/%m/%Y") + timedelta(days=1)
                tickets = [t for t in tickets
                           if self._parse_fecha_ticket(t["fecha"]) < hasta]
            except ValueError:
                pass

        # Estado
        # Mismas 7 categorías que muestra _estado_ticket_display (misma prioridad:
        # anulado > cobrado > resultado), para que el filtro y la columna ESTADO
        # de la tabla siempre coincidan.
        var_e  = getattr(self, "_var_hist_estado", None)
        estado = var_e.get() if var_e else "Todos"
        if estado == "Abierto":
            tickets = [t for t in tickets if not t["anulado"] and not t.get("cobrado")
                       and t.get("resultado", "pendiente") == "pendiente"]
        elif estado == "Pendiente":
            tickets = [t for t in tickets
                       if not t["anulado"] and not t.get("cobrado")
                       and t.get("resultado") == "ganador"]
        elif estado == "Cobrado":
            tickets = [t for t in tickets if not t["anulado"] and t.get("cobrado")]
        elif estado == "Perdedor":
            tickets = [t for t in tickets
                       if t.get("resultado") == "perdedor" and not t["anulado"]]
        elif estado == "Reembolso":
            tickets = [t for t in tickets
                       if t.get("resultado") == "reembolso" and not t["anulado"]]
        elif estado == "Suspendida":
            tickets = [t for t in tickets
                       if t.get("resultado") == "suspendida" and not t["anulado"]]
        elif estado == "Vencido":
            tickets = [t for t in tickets
                       if t.get("resultado") == "vencido" and not t["anulado"]]
        elif estado == "Anulado":
            tickets = [t for t in tickets if t["anulado"]]

        # Tipo
        var_t = getattr(self, "_var_hist_tipo", None)
        tipo_f = var_t.get() if var_t else "Todos"
        if tipo_f and tipo_f != "Todos":
            tickets = [t for t in tickets if t.get("tipo") == tipo_f]

        # Hipódromo
        var_hi = getattr(self, "_var_hist_hip", None)
        hip_f = var_hi.get() if var_hi else "Todos"
        if hip_f and hip_f != "Todos":
            tickets = [t for t in tickets if t.get("hipodromo") == hip_f]

        return tickets


    def _hist_trace_refrescar(self):
        """Trace de Desde/Hasta: se suspende mientras un botón de período fija AMBAS
        fechas de golpe (así el historial se repinta UNA sola vez, no dos)."""
        if getattr(self, "_hist_suspender_trace", False):
            return
        self._refrescar_ventana_historial()

    # --- _set_filtro_fecha_rapido ---
    def _set_filtro_fecha_rapido(self, periodo):
        """Establece Desde/Hasta en los entries según un período predefinido."""
        if not hasattr(self, "_var_hist_desde"):
            return
        ahora = datetime.now()
        if periodo == "hoy":
            desde = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
            hasta = ahora
        elif periodo == "ayer":
            ayer  = ahora - timedelta(days=1)
            desde = ayer.replace(hour=0, minute=0, second=0, microsecond=0)
            hasta = ayer.replace(hour=23, minute=59, second=59)
        elif periodo == "semana":
            # Rolling 7 días (no semana calendario) para que SIEMPRE incluya lo reciente,
            # igual que en el perfil del dueño. Antes empezaba el lunes y podía salir vacío.
            desde = (ahora - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
            hasta = ahora
        elif periodo == "mes":
            # Rolling 30 días (no mes calendario): antes usaba el día 1 del mes actual y el
            # primer día de un mes nuevo salía vacío aunque hubiera tickets muy recientes.
            desde = (ahora - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
            hasta = ahora
        else:  # todos
            self._hist_suspender_trace = True
            self._var_hist_desde.set("")
            self._var_hist_hasta.set("")
            self._hist_suspender_trace = False
            self._refrescar_ventana_historial()
            return
        # Fija AMBAS fechas con el trace suspendido y repinta una sola vez al final.
        self._hist_suspender_trace = True
        self._var_hist_desde.set(desde.strftime("%d/%m/%Y"))
        self._var_hist_hasta.set(hasta.strftime("%d/%m/%Y"))
        self._hist_suspender_trace = False
        self._refrescar_ventana_historial()


    # --- _exportar_log_pdf ---
    # --- _exportar_cierre_caja_pdf ---
    # --- _aplicar_hipodromos ---
    def _aplicar_hipodromos(self, hips, datos_reales: bool = False):
        """Reemplaza HIPODROMOS global y refresca la lista de hipódromos en UI.
        Filtra según los hipódromos permitidos por el dueño para este cajero."""
        global HIPODROMOS, _hipodromos_api
        try:
            permitidos = _codigos_permitidos(_cargar_config(), self.caja_id)
        except Exception:
            permitidos = None
        if permitidos is not None and hips:
            hips = [h for h in hips if h.get("codigo") in permitidos]
        HIPODROMOS      = hips
        _hipodromos_api = hips
        if datos_reales and not getattr(self, "_datos_son_reales", False):
            self._datos_son_reales = True
            # Primer micro-pulso tras 30 s, luego cada 1 minuto
            self.root.after(30_000, self._iniciar_micropulso)
        # Reconstruir botones de hipódromo
        try:
            self._rebuild_panel_hipodromos()
        except Exception:
            pass


    # --- _hay_datos_hoy ---
    def _hay_datos_hoy(self) -> bool:
        """Devuelve True si la DB ya tiene carreras para la fecha de hoy."""
        hoy = datetime.now().strftime("%Y-%m-%d")
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            n = conn.execute(
                "SELECT COUNT(*) FROM carreras WHERE fecha=?", (hoy,)
            ).fetchone()[0]
            conn.close()
            return n > 0
        except Exception:
            return False


    # --- _correr_orquestador_bg ---
    def _correr_orquestador_bg(self):
        """
        Corre el orquestador (scraper) en segundo plano SOLO para llenar la DB,
        que se necesita para enlazar los cobros (db_carrera_id) y para que el
        daemon de resultados escriba los ganadores. NUNCA toca el display:
        los hipódromos y horas mostrados vienen SIEMPRE de TVG en vivo.
        """
        if getattr(self, "_orquestador_en_curso", False):
            return
        self._orquestador_en_curso = True

        import subprocess, sys, threading

        # Ruta RELATIVA (antes hardcodeada a C:\Users\ASUS\...), igual que
        # _iniciar_daemon_twinspires/_iniciar_daemon_stake. Sigue pendiente
        # empaquetar el daemon también (ver EMPAQUETADO_NOTAS.md) — esto solo
        # corrige que la ruta funcione en OTRA máquina con el mismo layout de
        # carpetas (StableTrackPro/ y STScrap/ como hermanas), no resuelve
        # todavía dónde vive python.exe una vez empaquetado con PyInstaller.
        orq_dir  = os.path.normpath(os.path.join(
            os.path.dirname(__file__), "..", "STScrap", "stabletrack_scraper"))
        orq_file = os.path.join(orq_dir, "orquestador.py")

        _candidatos = [
            sys.executable,
            os.path.normpath(os.path.join(
                os.path.dirname(__file__), ".venv", "Scripts", "python.exe")),
        ]
        python = next(
            (p for p in _candidatos
             if os.path.isfile(p) and "WindowsApps" not in p),
            sys.executable
        )

        def _lanzar():
            try:
                subprocess.run(
                    [python, orq_file],
                    cwd=orq_dir,
                    capture_output=True,
                    text=True,
                    timeout=1800,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                pass
            try:
                self._marcar_orquestador_hoy()
            except Exception:
                pass
            self._orquestador_en_curso = False
            # DB ya poblada → una recarga para enlazar db_carrera_id (cobros)
            try:
                self.root.after(1500, self._recargar_tvg_una_vez)
            except Exception:
                pass

        threading.Thread(target=_lanzar, daemon=True).start()

    # ── Micro-pulso periódico ─────────────────────────────────────────────────
    _MICROPULSO_INTERVALO_MS = 60 * 1000   # 1 minuto


    # --- _recargar_tickets_resultados ---
    def _recargar_tickets_resultados(self):
        """
        Recarga tickets desde DB y refresca UI.
        También detecta si hay nuevos hipódromos disponibles y los incorpora.
        """
        try:
            nuevos = load_tickets(self.cliente_id)
            if nuevos is None:
                return
            # Actualizar solo resultado y premio (no sobreescribir estado en memoria)
            by_id = {t["id"]: t for t in nuevos}
            for t in self.tickets:
                actualizado = by_id.get(t["id"])
                if actualizado:
                    # No pisar un reembolso automático por retiro (se auto-repara).
                    if (t.get("resultado") != actualizado.get("resultado")
                            and t.get("resultado") != "reembolso"):
                        t["resultado"] = actualizado["resultado"]
                    if actualizado.get("premio") and not t.get("cobrado"):
                        t["premio"] = actualizado["premio"]
            self._actualizar_contadores()
            self._refrescar_ventana_historial()
        except Exception:
            pass

        # (El cronograma ya está completo desde el arranque; no se recarga aquí.
        #  El poll en vivo mantiene odds/estado. No recargar desde la DB: metía
        #  horas mal convertidas.)


    # --- _orquestador_ya_corrio_hoy ---
    def _orquestador_ya_corrio_hoy(self) -> bool:
        """Revisa si el orquestador ya corrió hoy (archivo de marca por fecha)."""
        import tempfile
        marca = os.path.join(tempfile.gettempdir(), "stabletrack_orq_last.txt")
        hoy = datetime.now().strftime("%Y-%m-%d")
        try:
            with open(marca, "r") as f:
                return f.read().strip() == hoy
        except Exception:
            return False


    # --- _marcar_orquestador_hoy ---
    def _marcar_orquestador_hoy(self):
        """Guarda que el orquestador ya corrió hoy."""
        import tempfile
        marca = os.path.join(tempfile.gettempdir(), "stabletrack_orq_last.txt")
        hoy = datetime.now().strftime("%Y-%m-%d")
        try:
            with open(marca, "w") as f:
                f.write(hoy)
        except Exception:
            pass



    def _exportar_log_pdf(self):
        """Genera PDF con el historial filtrado de tickets."""
        filtrados = self._tickets_filtrados()
        if not filtrados:
            self._mostrar_aviso("No hay tickets para exportar")
            return

        from tkinter import filedialog
        nombre = f"log_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.pdf"
        ruta   = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf"), ("Todos los archivos", "*.*")],
            initialfile=nombre,
            title="Guardar LOG de tickets (PDF)")
        if not ruta:
            return

        AZL = (30, 58, 138)
        GRS = (110, 110, 110)
        VRD = (16, 185, 129)
        RJO = (220, 60, 60)
        MG  = _PDFWriter.MARGIN

        p = _PDFWriter()

        # ── Encabezado ────────────────────────────────────────────────────────
        p.row("StableTrack Pro", size=16, bold=True, rgb=AZL)
        p.row("LOG DE TICKETS", size=13, bold=True, rgb=AZL)
        p.gap(2)
        p.row(f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
              size=9, rgb=GRS)

        var_d  = getattr(self, "_var_hist_desde",  None)
        var_h  = getattr(self, "_var_hist_hasta",  None)
        var_e  = getattr(self, "_var_hist_estado", None)
        d_str  = var_d.get().strip() if var_d else ""
        h_str  = var_h.get().strip() if var_h else ""
        estado = var_e.get() if var_e else "Todos"
        periodo_txt = (f"{d_str or '...'} al {h_str or '...'}"
                       if (d_str or h_str) else "Todos los periodos")
        p.row(f"Periodo: {periodo_txt}   Estado: {estado}", size=9, rgb=GRS)
        p.gap(4)
        p.hline(rgb=AZL, w=1.5)

        # ── Resumen ───────────────────────────────────────────────────────────
        emitidos = len(filtrados)
        cobrados = sum(1 for t in filtrados if t.get("cobrado"))
        anulados = sum(1 for t in filtrados if t["anulado"])
        apostado = sum(t["monto"] for t in filtrados if not t["anulado"])
        pagado   = sum(t["premio"] for t in filtrados if t.get("cobrado"))
        utilidad = apostado - pagado

        p.row(f"Emitidos: {emitidos}   Cobrados: {cobrados}   Anulados: {anulados}",
              size=10, bold=True)
        u_rgb = VRD if utilidad >= 0 else RJO
        p.text(MG, p.y,
               f"Apostado: {formato_monto(apostado)}   "
               f"Pagado: {formato_monto(pagado)}   "
               f"Utilidad: {formato_monto(utilidad)}",
               size=10, bold=True, rgb=u_rgb)
        p.y -= 10 * 1.5
        p.gap(4)
        p.hline()

        # ── Cabecera de columnas ──────────────────────────────────────────────
        C = [MG, MG+68, MG+170, MG+283, MG+355, MG+420]
        p.cols(list(zip(C, ["CODIGO", "FECHA", "HIPODROMO",
                            "TIPO", "MONTO", "ESTADO"])),
               size=8, bold=True)
        p.hline(rgb=(210, 210, 210))

        # ── Filas ─────────────────────────────────────────────────────────────
        for idx, t in enumerate(filtrados):
            p.check(13)
            estado_txt, _ = self._estado_ticket_display(t)
            p.cols(list(zip(C, [
                t["codigo"],
                t["fecha"][:16],
                t.get("hipodromo", "")[:15],
                t["tipo"][:10],
                formato_monto(t["monto"]),
                estado_txt,
            ])), size=8)

            # Caballos en línea secundaria
            cabs = ", ".join(f"#{c['num']} {c['nombre']}" for c in t["caballos"])
            if cabs:
                p.check(10)
                p.text(MG + 10, p.y, cabs[:95], size=7, rgb=GRS)
                p.y -= 7 * 1.3

            # Separador cada 5 tickets
            if (idx + 1) % 5 == 0:
                p.check(8)
                p.hline(rgb=(230, 230, 230))

        p.gap(6)
        p.hline(rgb=AZL)
        p.row(f"Total: {len(filtrados)} ticket(s)", size=8, rgb=GRS)

        p.save(ruta)
        try:
            os.startfile(ruta)
        except Exception:
            pass
        self._mostrar_toast(f"✓ PDF generado: {os.path.basename(ruta)}")

    def _nombre_local_actual(self) -> str:
        """Nombre del local de ESTA caja (para el nombre de archivo y el PDF de
        cierre). Vacío si el cliente no tiene locales configurados (negocio de
        un solo local, sin distinción)."""
        lid = getattr(self, "local_id", None)
        if not lid:
            return ""
        try:
            for l in listar_locales(self.cliente_id):
                if l.get("id") == lid:
                    return l.get("nombre", "") or ""
        except Exception:
            pass
        return ""

    def _exportar_cierre_caja_pdf(self):
        """Genera PDF profesional de cierre de caja con lista detallada de tickets."""
        filtrados = self._tickets_filtrados()
        if not filtrados:
            self._mostrar_aviso("No hay tickets para el cierre")
            return

        from tkinter import filedialog
        local_nombre = self._nombre_local_actual()
        local_slug = re.sub(r"[^\w]+", "_", local_nombre).strip("_") if local_nombre else ""
        nombre = "cierre_" + (f"{local_slug}_" if local_slug else "") + f"{datetime.now().strftime('%Y-%m-%d')}.pdf"
        ruta   = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf"), ("Todos los archivos", "*.*")],
            initialfile=nombre,
            title="Guardar Cierre de Caja (PDF)")
        if not ruta:
            return

        # Agrupar por día
        por_dia = {}
        for t in filtrados:
            dt  = self._parse_fecha_ticket(t["fecha"])
            dia = dt.strftime("%Y-%m-%d") if dt != datetime.min else "Sin fecha"
            por_dia.setdefault(dia, []).append(t)

        # Paleta
        AZL  = (30,  58,  138)   # azul oscuro
        AZS  = (59,  130, 246)   # azul suave
        GRS  = (110, 110, 110)   # gris texto
        VRD  = (5,   150, 105)   # verde
        RJO  = (185, 28,  28)    # rojo
        BLC  = (255, 255, 255)   # blanco
        F0   = (245, 247, 252)   # fondo filas pares
        HDR  = (219, 234, 254)   # cabecera tabla (azul muy suave)
        HDRT = (30,  58,  138)   # texto cabecera

        MG  = _PDFWriter.MARGIN          # 50
        W   = _PDFWriter.PAGE_W - 2 * MG  # 495

        p = _PDFWriter()

        for pg_idx, dia in enumerate(sorted(por_dia)):
            if pg_idx > 0:
                p.new_page()

            ts       = por_dia[dia]
            emitidos = len(ts)
            cobrados = sum(1 for t in ts if t.get("cobrado"))
            anulados = sum(1 for t in ts if t["anulado"])
            perdedor = sum(1 for t in ts
                           if t.get("resultado") == "perdedor" and not t["anulado"])
            vencidos = sum(1 for t in ts
                           if t.get("resultado") == "vencido" and not t["anulado"])
            pendient = sum(1 for t in ts
                           if not t["anulado"] and not t.get("cobrado")
                           and t.get("resultado", "pendiente") == "pendiente")
            apostado = sum(t["monto"]  for t in ts if not t["anulado"])
            monto_an = sum(t["monto"]  for t in ts if t["anulado"])
            pagado   = sum(t["premio"] for t in ts if t.get("cobrado"))
            utilidad = apostado - pagado
            u_rgb    = VRD if utilidad >= 0 else RJO

            # ═══════════════════════════════════════════════════════════════════
            # 1. ENCABEZADO
            # ═══════════════════════════════════════════════════════════════════
            band_h = 52
            p.rect(MG, p.y - band_h, W, band_h, fill_rgb=AZL)
            p.text(MG + 10, p.y - 14, "StableTrack Pro",
                   size=16, bold=True, rgb=BLC)
            p.text(MG + 10, p.y - 33, "CIERRE DE CAJA" + (f" — {local_nombre}" if local_nombre else ""),
                   size=11, rgb=(180, 210, 255))
            # número de día en esquina derecha
            p.text(MG + W - 70, p.y - 14, dia, size=9, rgb=(180, 210, 255))
            p.y -= band_h + 8

            # Metadata: fecha/hora, sede, cajero
            now_str = datetime.now().strftime("%H:%M:%S")
            LX = MG;       LV = MG + 140
            RX = MG + 265; RV = MG + 370
            p.text(LX, p.y, "Fecha del cierre:", size=9, rgb=GRS)
            p.text(LV, p.y, dia,                  size=9, bold=True)
            p.text(RX, p.y, "Hora de generacion:", size=9, rgb=GRS)
            p.text(RV, p.y, now_str,               size=9, bold=True)
            p.y -= 13
            p.text(LX, p.y, "Sede:",   size=9, rgb=GRS)
            p.text(LV, p.y, local_nombre or ("_" * 30), size=9, bold=bool(local_nombre))
            p.text(RX, p.y, "Cajero:", size=9, rgb=GRS)
            p.text(RV, p.y, "_" * 30,  size=9)
            p.y -= 10
            p.gap(4)
            p.hline(rgb=AZL, w=1.5)

            # ═══════════════════════════════════════════════════════════════════
            # 2. RESUMEN DEL DÍA
            # ═══════════════════════════════════════════════════════════════════
            p.gap(4)
            sec_h = 14
            p.rect(MG, p.y - sec_h, W, sec_h, fill_rgb=AZL)
            p.text(MG + 6, p.y - 11, "RESUMEN DEL DIA",
                   size=10, bold=True, rgb=BLC)
            p.y -= sec_h + 8

            # Dos columnas de KV
            kv_izq = [
                ("Tickets emitidos", str(emitidos)),
                ("Cobrados",         str(cobrados)),
                ("Pendientes",       str(pendient)),
                ("Perdedores",       str(perdedor)),
                ("Vencidos",         str(vencidos)),
                ("Anulados",         str(anulados)),
            ]
            kv_der = [
                ("Total apostado",   formato_monto(apostado)),
                ("Monto anulado",    formato_monto(monto_an)),
                ("Total pagado",     formato_monto(pagado)),
                ("Utilidad del dia", formato_monto(utilidad)),
            ]
            y0 = p.y
            KX1, KV1 = MG, MG + 110
            KX2, KV2 = MG + 260, MG + 385
            for etq, val in kv_izq:
                p.text(KX1, p.y, f"{etq}:", size=9, rgb=GRS)
                p.text(KV1, p.y, val, size=9, bold=True)
                p.y -= 14
            y_izq_fin = p.y
            p.y = y0
            for etq, val in kv_der:
                col_rgb = u_rgb if etq == "Utilidad del dia" else (0, 0, 0)
                p.text(KX2, p.y, f"{etq}:", size=9, rgb=GRS)
                p.text(KV2, p.y, val, size=9, bold=True, rgb=col_rgb)
                p.y -= 14
            p.y = min(p.y, y_izq_fin)
            p.gap(6)
            p.hline(rgb=AZL, w=1)

            # ═══════════════════════════════════════════════════════════════════
            # 3. DETALLE DE TICKETS
            # ═══════════════════════════════════════════════════════════════════
            p.gap(2)
            p.rect(MG, p.y - sec_h, W, sec_h, fill_rgb=AZL)
            p.text(MG + 6, p.y - 11, "DETALLE DE TICKETS",
                   size=10, bold=True, rgb=BLC)
            p.y -= sec_h + 6

            C = [MG, MG + 95, MG + 195, MG + 300, MG + 380, MG + 455]
            p.rect(MG, p.y - 14, W, 14, fill_rgb=HDR)
            p.cols(list(zip(C, ["CODIGO", "HORA", "HIPODROMO", "TIPO", "MONTO", "ESTADO"])),
                   size=8, bold=True, fg_rgb=HDRT)
            p.y -= 2

            for idx, t in enumerate(sorted(ts, key=lambda x: x.get("fecha", ""))):
                p.check(14)
                if idx % 2 == 0:
                    p.rect(MG, p.y - 12, W, 13, fill_rgb=F0)
                estado_txt, _ = self._estado_ticket_display(t)
                p.cols(list(zip(C, [
                    t["codigo"], t.get("fecha", "")[11:19], t.get("hipodromo", "")[:16],
                    t["tipo"][:10], formato_monto(t["monto"]), estado_txt,
                ])), size=8)

            p.gap(6)
            p.hline(rgb=AZL, w=1)
            p.row(f"Total del dia: {emitidos} ticket(s)", size=8, rgb=GRS)

        p.save(ruta)
        try:
            os.startfile(ruta)
        except Exception:
            pass
        self._mostrar_toast(f"✓ PDF generado: {os.path.basename(ruta)}")


class NetworkManagerMixin:
    # --- _iniciar_micropulso ---
    def _iniciar_micropulso(self):
        """Lanza el primer micro-pulso y programa los siguientes cada 10 min."""
        if not getattr(self, "_datos_son_reales", False):
            return   # Solo en modo real
        self._micropulso_timer = None
        import threading
        t = threading.Thread(target=self._ejecutar_micropulso_bg, daemon=True)
        t.start()


    # --- _ejecutar_micropulso_bg ---
    def _ejecutar_micropulso_bg(self):
        """Corre micro_pulso.py en proceso separado y recarga tickets al terminar."""
        import subprocess, sys
        orq_dir  = r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper"
        mp_file  = os.path.join(orq_dir, "micro_pulso.py")
        _candidatos = [
            sys.executable,
            r"C:\Users\ASUS\AppData\Local\Programs\Python\Python314\python.exe",
            r"C:\Users\ASUS\AppData\Local\Programs\Python\Python313\python.exe",
            r"C:\Users\ASUS\AppData\Local\Programs\Python\Python312\python.exe",
        ]
        python = next(
            (p for p in _candidatos
             if os.path.isfile(p) and "WindowsApps" not in p),
            sys.executable
        )
        try:
            subprocess.run(
                [python, mp_file],
                cwd=orq_dir,
                capture_output=True,
                text=True,
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass
        # Recargar tickets desde DB para reflejar nuevos resultados
        self.root.after(0, self._recargar_tickets_resultados)
        # Programar siguiente ejecución
        if not getattr(self, "_modo_demo_forzado", False):
            self._micropulso_timer = self.root.after(
                self._MICROPULSO_INTERVALO_MS, self._iniciar_micropulso
            )


    # --- _conectar_api_bg ---
    def _conectar_api_bg(self):
        """
        Carga datos al iniciar:
          Fuente ÚNICA: TVG en vivo. Sin demo y sin respaldo de DB para el
          display (la DB con horas viejas causaba hipódromos con horas absurdas).
          Si TVG no responde: LED rojo y reintento. Es "conecta o no".
        """
        try:
            self.root.after(0, lambda: self._actualizar_led("grey"))

            # ── FUENTE ÚNICA: TVG en vivo ────────────────────────────────────────
            # Arma TODO el programa (todas las pistas del feed, horas correctas desde
            # el postTime UTC) directo de TVG. El poll de 8-12s lo mantiene en vivo.
            hips_tvg, _estado_tvg = _cargar_desde_tvg()
            if hips_tvg:
                n = sum(len(h["carreras"]) for h in hips_tvg)
                def _aplicar_tvg():
                    try:
                        self._aplicar_hipodromos(hips_tvg, datos_reales=True)
                        self._actualizar_led("green")
                        try:
                            self._lbl_led_txt.configure(
                                text=f"{len(hips_tvg)} hipódromos · {n} carreras ✓")
                        except Exception:
                            pass
                    except Exception:
                        pass
                self.root.after(0, _aplicar_tvg)
            else:
                # TVG no respondió → rojo y reintento en 15s. No mostrar datos viejos.
                def _sin_conexion():
                    try:
                        self._actualizar_led("red")
                        try:
                            self._lbl_led_txt.configure(text="Sin conexión — reintentando…")
                        except Exception:
                            pass
                        self.root.after(15_000, lambda: threading.Thread(
                            target=self._conectar_api_bg, daemon=True).start())
                    except Exception:
                        pass
                self.root.after(0, _sin_conexion)
        except Exception:
            # Si ocurre cualquier excepción en el hilo (timeout, DNS, etc.),
            # reprogramar reintento para no quedarse en "Verificando..." para siempre
            try:
                self.root.after(0, lambda: self._actualizar_led("red"))
                self.root.after(15_000, lambda: threading.Thread(
                    target=self._conectar_api_bg, daemon=True).start())
            except Exception:
                pass

        # ── Orquestador en background: llena la DB (cobros / db_carrera_id) ───
        if not getattr(self, "_orquestador_en_curso", False):
            t = threading.Thread(target=self._correr_orquestador_bg, daemon=True)
            t.start()

        # El cronograma del día está completo desde el arranque (TVG lo publica
        # con >24h de anticipación), así que NO se recarga cada rato. El poll de
        # odds/estado en vivo (cada 8-12s) mantiene todo actualizado. Solo se
        # hace UNA recarga cuando el orquestador termina, para enlazar cobros.


    # --- _recargar_tvg_una_vez ---
    def _recargar_tvg_una_vez(self):
        """Recarga la tarjeta UNA sola vez (tras el orquestador) para re-enlazar
        db_carrera_id ahora que la DB ya está poblada. No se repite: el
        cronograma ya está completo y el poll en vivo hace el resto."""
        def _bg():
            hips, _ = _cargar_desde_tvg()
            if hips:
                self.root.after(0, lambda: self._aplicar_hipodromos(hips, datos_reales=True))
        threading.Thread(target=_bg, daemon=True).start()


    # --- _reconectar_api ---
    def _reconectar_api(self):
        """Click en el LED: reintentar la conexión a TVG (no hay modo demo)."""
        self._actualizar_led("grey")
        t = threading.Thread(target=self._conectar_api_bg, daemon=True)
        t.start()



class CajeroApp(CarreraManagerMixin, DataManagerMixin, NetworkManagerMixin, PagoManagerMixin, TicketManagerMixin, UIManagerMixin):
    def __init__(self, root, usuario: dict | None = None):
        self.root = root
        self.root.title("StableTrack Pro — Cajero de Apuestas")
        self.root.geometry("1560x880")
        self.root.minsize(1280, 720)
        self.root.state("zoomed")
        try:
            self.root.iconbitmap(resource_path("iconostabletrack.ico"))
        except Exception:
            pass

        # BLINDAJE GLOBAL: cualquier excepción no capturada dentro de un callback
        # de Tkinter (clic de botón, binding, after, etc.) se registra y se ignora
        # en vez de tumbar la aplicación. La app nunca debe caerse por un error
        # puntual de la UI.
        try:
            self.root.report_callback_exception = self._on_tk_error
        except Exception:
            pass

        self.usuario_actual = usuario or {"nombre": "Cajero", "rol": "cajero"}
        self.config_app     = _cargar_config()

        self.modo_oscuro            = False
        self.T                      = TEMAS["claro"]
        self.inicio_sesion          = datetime.now()
        self._internet_prev         = None   # estado previo de conexión (para auto-refresco)
        self.hipodromo_actual       = None
        self.carrera_actual         = None
        self.tipo_apuesta           = tk.StringVar(value="Ganador")
        self.caballos_seleccionados = []
        self.monto                  = 0

        # Identidad de caja (login del cajero = caja_id) y cliente (dueño) dueño
        self.caja_id       = self.usuario_actual.get("login", "CAJ")
        self.cliente_id    = self.usuario_actual.get("cliente_id", 1)
        # Número identificador de la caja (va ANTES del PIN → número de cobro único)
        self.caja_num      = int(self.usuario_actual.get("caja_num", 0) or 0)
        self.cajero_nombre = _nombre_cajero(self.usuario_actual, self.config_app)
        # Local al que pertenece esta caja (para respetar cierres manuales POR LOCAL).
        self.local_id      = self.usuario_actual.get("local_id") or None

        # Base de datos
        init_db()
        # id global (tabla compartida) pero el cajero SOLO ve/opera tickets de SU
        # cliente (aislamiento multi-tenant). El id sigue siendo el máximo GLOBAL
        # (no del cliente): dos clientes no pueden repetir id.
        self.proximo_id   = _max_ticket_id() + 1
        self.tickets      = load_tickets(self.cliente_id)
        self.total_sesion = sum(t["monto"] for t in self.tickets
                                if t.get("caja_id") == self.caja_id
                                and not t["anulado"] and not t["cobrado"])
        self._indice_listbox        = []
        self._ventana_historial     = None

        # Apuestas combinadas
        self._caballos_por_puesto = {1: [], 2: [], 3: [], 4: [], "box": []}
        # Apuestas Pick N (multi-carrera)
        self._pick_selecciones = {}   # slot -> {"carrera": ..., "caballo": ...}
        self._pick_entries     = []   # [(var_carrera, entry_num, lbl_cab), ...]
        self._pos_activa          = 1
        self._chk_vars            = {}
        self._lbl_hdrs_pos        = {}

        # Apuestas simples — entrada por teclado
        self.var_num_caballo    = tk.StringVar()
        self.caballo_simple_sel = None
        self.entry_num_caballo  = None
        self._lbl_caballo_sel   = None

        # Navegación hipódromos con teclado
        self._hip_idx       = 0
        self._en_nav_hip    = False
        self._ultimo_num_kb = None
        self._skip_filtro   = False

        # PIN
        self.var_pin_cobrar       = tk.StringVar()
        self.var_pin_anular       = tk.StringVar()
        self._ticket_cobrar       = None
        self._ticket_anular       = None
        self._carreras_liquidadas = set()

        self.var_monto = tk.StringVar()
        self.var_monto.trace_add("write", self._on_monto_change)

        # Búsqueda de hipódromos
        self.entry_busq_hip  = None
        self._busq_pholder   = "🔍 Buscar hipódromo..."

        # Referencias UI
        self.botones_hipodromo      = {}
        self.frame_hip              = None
        self.frame_carreras_rapidas = None
        self.botones_tipo           = {}
        self.frame_posiciones       = None
        self.frame_caballos         = None
        self._lbl_jugadas_comb      = None
        self._lbl_total_comb        = None
        self._aviso_pendiente       = None
        self._tick_pendiente        = None
        self._estados_prev          = None
        self.lbl_countdown          = None
        self.lbl_badge_estado       = None
        self._scratch_tick          = 0   # contador para revisar scratches cada 30s

        self._crear_fuentes()
        self._construir_ui()
        if HIPODROMOS:
            self._seleccionar_hipodromo(HIPODROMOS[0])
        self._actualizar_contadores()
        self._tick()
        # Intentar conectar a la API en segundo plano
        t = threading.Thread(target=self._conectar_api_bg, daemon=True)
        t.start()
        # Polling TVG en vivo para cerrar carreras al instante
        _iniciar_tvg_poll()
        # Daemon de resultados (liquida tickets en tiempo real)
        _iniciar_daemon_resultados()
        # Daemon TwinSpires: se lanza RETRASADO 25s para que NO compita con la
        # carga inicial de TVG (el arranque de Chrome+Kasada es muy pesado y, si
        # coincide con la carga, ahoga el hilo de TVG y la app se queda en
        # "Verificando"). El watchdog igual lo mantiene vivo después.
        self.root.after(25_000, lambda: threading.Thread(
            target=_iniciar_daemon_twinspires, daemon=True).start())
        # Daemon Stake (cierre por su propio Chrome oculto; solo si hay stake_url.txt).
        self.root.after(30_000, lambda: threading.Thread(
            target=_iniciar_daemon_stake, daemon=True).start())
        # Vigila si esta caja se abrió en otro equipo (entonces acá se cierra).
        self.root.after(15_000, self._vigilar_desalojo)

    def _vigilar_desalojo(self):
        """Cada 15s revisa si a ESTE equipo lo desalojaron porque la misma caja se
        abrió en otro dispositivo. Si pasó, cierra la sesión explicando por qué —
        antes el segundo equipo simplemente no podía entrar y nadie se enteraba."""
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        login = (self.usuario_actual or {}).get("login")
        motivo = None
        if login:
            try:
                motivo = consultar_desalojo(self.cliente_id, login)
            except Exception:
                motivo = None
        if motivo:
            from tkinter import messagebox
            messagebox.showwarning("Sesión cerrada", motivo, parent=self.root)
            # Salida FORZADA: no se usa _cerrar_sesion() porque ese pregunta
            # "¿Cerrar sesión?" y acá no hay nada que decidir.
            try:
                for w in self.root.winfo_children():
                    w.destroy()
                self.root.withdraw()
                nuevo = _pantalla_login(self.root)
                if nuevo is None:
                    self.root.destroy()
                    raise SystemExit
                self.root.deiconify()
                _lanzar_por_rol(self.root, nuevo)
            except SystemExit:
                raise
            except Exception:
                self.root.destroy()
            return
        self.root.after(15_000, self._vigilar_desalojo)

    # ── Fuentes ──────────────────────────────────────────────────────────────

    # Los métodos de esta clase fueron movidos a las clases Mixin correspondientes.
    # Ver: UIManagerMixin, TicketManagerMixin, CarreraManagerMixin,
    #      PagoManagerMixin, DataManagerMixin, NetworkManagerMixin

class _ToolTip:
    """Tooltip simple para widgets Tkinter."""
    def __init__(self, widget, texto):
        self.widget = widget
        self.texto = texto
        self.tip = None
        widget.bind("<Enter>", self._show)
        widget.bind("<Leave>", self._hide)

    def _show(self, e=None):
        if self.tip:
            return
        try:
            x = self.widget.winfo_rootx() + 20
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
            self.tip = tk.Toplevel(self.widget)
            self.tip.overrideredirect(True)
            self.tip.attributes("-topmost", True)
            self.tip.geometry(f"+{x}+{y}")
            tk.Label(self.tip, text=self.texto, bg="#1E293B", fg="#F1F5F9",
                     font=("Segoe UI", 9), padx=8, pady=4, relief="flat", bd=1,
                     highlightbackground="#475569", highlightthickness=1).pack()
        except Exception:
            pass

    def _hide(self, e=None):
        if self.tip:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


class DueñoApp:
    """Panel administrativo exclusivo para el perfil DUEÑO (espejo del spec).
    - Sidebar izquierda (20%): MIS LOCALES + botón agregar.
    - Panel derecho (80%): KPIs, gráfico 7 días, ranking de cajeros, deuda
      general/por local, acciones (PDF, historial, hipódromos, config).
    Reglas: NO tiene botón de pago ni de prórroga; ve su deuda y el contacto
    del vendedor. Puede bloquear/desbloquear a sus clientes (cajeros).
    """

    def __init__(self, root, usuario: dict | None = None):
        self.root = root
        self.root.title("StableTrack Pro — Panel del Dueño")
        self.root.geometry("1280x840")
        self.root.minsize(960, 640)
        self.root.state("zoomed")
        try:
            self.root.iconbitmap(resource_path("iconostabletrack.ico"))
        except Exception:
            pass

        self.usuario_actual = usuario or {"nombre": "Propietario", "rol": "dueño"}
        self.cliente_id = self.usuario_actual.get("cliente_id", 1)
        self.config_app = _cargar_config()
        # El chat de Marce arranca LIMPIO cada vez que el dueño entra (así no se acumula
        # una conversación infinita, aunque la sesión anterior se haya cerrado con la X).
        try: borrar_mensajes_soporte(self.cliente_id)
        except Exception: pass
        # No se carga aquí: _construir_ui() no lo necesita, y _refrescar_datos(forzar=True)
        # más abajo lo carga de una — cargarlo dos veces (aquí Y ahí) duplicaba el costo
        # de arranque sin necesidad (era una de las causas de la demora al abrir el perfil).
        self.tickets = []
        self.modo_oscuro = False
        self.T = TEMAS["claro"]
        self.local_seleccionado = None
        self._last_tickets_hash = None
        self._last_refresh_ts = 0

        self._kpi_labels = {}
        self._frame_lista_locales = None
        self._canvas_locales = None
        self._frame_cajeros = None
        self._canvas_grafico = None
        self._lbl_deuda_general = None
        self._lbl_deuda_local = None
        self.lbl_sede = None
        self.lbl_estado = None

        init_db()
        self._crear_fuentes()
        self._construir_ui()
        self._seleccionar_primer_local()
        # NO hace falta refrescar aquí: _construir_ui() ya terminó llamando a
        # _ir_a(...), que por sí solo hace _refrescar_datos(forzar=True) — llamarlo
        # de nuevo acá duplicaba la carga completa de tickets al abrir el perfil.
        self._conectar_dueno_bg()
        self._tick()
        self._bind_teclas()

    def _seleccionar_primer_local(self):
        # Por defecto arranca en "Resumen general" (todos los locales juntos).
        self.local_seleccionado = None

    def _crear_fuentes(self):
        self.f_titulo = tkfont.Font(family="Segoe UI", size=14, weight="bold")
        self.f_subtitulo = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_normal = tkfont.Font(family="Segoe UI", size=10)
        self.f_normal_bold = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self.f_pequena = tkfont.Font(family="Segoe UI", size=9)
        self.f_mini = tkfont.Font(family="Segoe UI", size=8)
        self.f_grande = tkfont.Font(family="Segoe UI", size=22, weight="bold")
        self.f_lista = tkfont.Font(family="Consolas", size=9)
        self.f_kpi = tkfont.Font(family="Segoe UI", size=20, weight="bold")

    # Colores de la barra lateral (siempre oscura, en tema claro y oscuro).
    _SB_BG = "#0F172A"      # slate-900
    _SB_HOVER = "#1E293B"   # slate-800
    _SB_TXT = "#CBD5E1"     # slate-300
    _SB_MUT = "#64748B"     # slate-500

    def _construir_ui(self):
        T = self.T
        self.root.configure(bg=T["app"])
        self._nav_btns = {}
        self._vista_actual = None

        cont0 = tk.Frame(self.root, bg=T["app"])
        cont0.pack(fill="both", expand=True)

        # ── Barra lateral (izquierda, oscura) ──
        self._sidebar = tk.Frame(cont0, bg=self._SB_BG, width=224)
        self._sidebar.pack(side="left", fill="y")
        self._sidebar.pack_propagate(False)
        self._construir_sidebar(self._sidebar)

        # ── Área de contenido (derecha) ──
        right = tk.Frame(cont0, bg=T["app"])
        right.pack(side="left", fill="both", expand=True)

        head = tk.Frame(right, bg=T["app"])
        head.pack(fill="x", padx=18, pady=(14, 4))
        tit = tk.Frame(head, bg=T["app"]); tit.pack(side="left")
        self.lbl_titulo_vista = tk.Label(tit, text="Resumen general", bg=T["app"],
                                         fg=T["texto"], font=self.f_titulo, anchor="w")
        self.lbl_titulo_vista.pack(anchor="w")
        self.lbl_sub_vista = tk.Label(tit, text="", bg=T["app"], fg=T["texto_sec"],
                                      font=self.f_pequena, anchor="w")
        self.lbl_sub_vista.pack(anchor="w")
        self.lbl_estado = tk.Label(head, text="", bg=T["app"], fg=COLOR_VERDE,
                                   font=self.f_pequena)
        self.lbl_estado.pack(side="right", padx=(8, 0))
        self.btn_tema = tk.Button(head, text="☀" if self.modo_oscuro else "🌙",
                                  font=self.f_normal, bg=T["app"], fg=T["texto"],
                                  activebackground=T["suave"], relief="flat", bd=0,
                                  padx=8, cursor="hand2", command=self._toggle_tema)
        self.btn_tema.pack(side="right")
        RoundedButton(head, text="Refrescar", font=self.f_normal_bold, bg=COLOR_AZUL,
                      fg="white", padx=14, pady=6, app_bg=T["app"],
                      command=lambda: self._ir_a(self._vista_actual or "resumen")).pack(side="right", padx=(0, 8))
        self._btn_campana = tk.Button(head, text="🔔", font=self.f_subtitulo, bg=T["app"],
                                      fg=T["texto"], activebackground=T["suave"], relief="flat",
                                      bd=0, padx=8, cursor="hand2", command=self._ver_notificaciones)
        self._btn_campana.pack(side="right", padx=(0, 8))
        _ToolTip(self._btn_campana, "Alertas: hipódromos que alcanzaron su tope, "
                 "cajeros activos sin ventas, o fuente de datos sin conexión")
        # (El botón «Cerrar sesión» vive SOLO en el pie del sidebar, bajo el nombre del
        #  negocio. Se quitó el duplicado que estaba aquí en la barra superior.)

        # Contenedor de la vista activa (aquí se dibuja cada sección). Va directo (sin
        # scroll) para que las vistas que usan expand=True (resumen: panel de cajeros,
        # gráfico) reciban todo el alto disponible. Las vistas largas (Mi Cuenta,
        # Configuración) se diseñan para CABER (tarjetas compactas), no para hacer scroll.
        self._cont = tk.Frame(right, bg=T["app"])
        self._cont.pack(fill="both", expand=True, padx=18, pady=(6, 16))

        # Si entró recién activando por código, llevarlo directo a Mi Cuenta para que
        # revise/cambie su usuario y su contraseña. Si no, al Resumen normal.
        if self.usuario_actual.get("_ir_a_cuenta"):
            self._ir_a("cuenta")
        else:
            self._ir_a("resumen")

    def _construir_sidebar(self, sb):
        # Logo (FIJO arriba)
        top = tk.Frame(sb, bg=self._SB_BG)
        top.pack(side="top", fill="x", padx=12, pady=(14, 10))
        logo = tk.Frame(top, bg=COLOR_AZUL, width=32, height=32)
        logo.pack(side="left"); logo.pack_propagate(False)
        tk.Label(logo, text="🏇", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo).pack(expand=True)
        cap = tk.Frame(top, bg=self._SB_BG); cap.pack(side="left", padx=(9, 0))
        tk.Label(cap, text="StableTrack Pro", bg=self._SB_BG, fg="white",
                 font=self.f_normal_bold).pack(anchor="w")
        tk.Label(cap, text="Panel del Dueño", bg=self._SB_BG, fg=self._SB_MUT,
                 font=self.f_mini).pack(anchor="w")

        # Pie (FIJO abajo): usuario + salir. Se packea al fondo ANTES del área central
        # para reservarle su espacio, así NUNCA se corta aunque el menú crezca.
        pie = tk.Frame(sb, bg=self._SB_BG)
        pie.pack(side="bottom", fill="x", padx=12, pady=10)

        # Área central SCROLLEABLE (entre logo y pie). La barra SOLO aparece cuando el
        # contenido no cabe (con pocos clientes/locales no se ve scroll).
        midwrap = tk.Frame(sb, bg=self._SB_BG); midwrap.pack(side="top", fill="both", expand=True)
        midwrap.grid_columnconfigure(0, weight=1); midwrap.grid_rowconfigure(0, weight=1)
        mcv = tk.Canvas(midwrap, bg=self._SB_BG, highlightthickness=0)
        msb = tk.Scrollbar(midwrap, orient="vertical", command=mcv.yview)
        mcv.configure(yscrollcommand=msb.set)
        mcv.grid(row=0, column=0, sticky="nsew"); msb.grid(row=0, column=1, sticky="ns")
        msb.grid_remove()   # oculta hasta que de verdad se necesite
        mid = tk.Frame(mcv, bg=self._SB_BG)
        _mwid = mcv.create_window((0, 0), window=mid, anchor="nw")
        def _upd_scroll(*_a):
            try:
                mcv.configure(scrollregion=mcv.bbox("all"))
                if mid.winfo_reqheight() > mcv.winfo_height():
                    msb.grid()
                else:
                    msb.grid_remove(); mcv.yview_moveto(0)
            except Exception:
                pass
        mid.bind("<Configure>", _upd_scroll)
        mcv.bind("<Configure>", lambda e: (mcv.itemconfigure(_mwid, width=e.width), _upd_scroll()))
        mcv.bind("<Enter>", lambda e: mcv.bind_all("<MouseWheel>",
                 lambda ev: mcv.yview_scroll(int(-ev.delta / 120), "units")))
        mcv.bind("<Leave>", lambda e: mcv.unbind_all("<MouseWheel>"))

        # Navegación principal (dentro del área scrolleable)
        self._nav_item(mid, "resumen", "📊", "Resumen general",
                       lambda: self._ir_a("resumen", None))

        self._sb_seccion(mid, "MIS LOCALES")
        self._frame_lista_locales = tk.Frame(mid, bg=self._SB_BG)
        self._frame_lista_locales.pack(fill="x")
        self.btn_agregar_local = RoundedButton(
            mid, text="＋ Agregar local", bg=self._SB_HOVER, fg="#86EFAC",
            font=("Segoe UI", 11), anchor="w", padx=16, pady=7, radius=10,
            command=self._agregar_local)
        self.btn_agregar_local.pack(fill="x", padx=8, pady=(2, 0))

        self._sb_seccion(mid, "GESTIÓN")
        self._nav_item(mid, "cuenta", "👤", "Mi Cuenta", lambda: self._ir_a("cuenta"))
        self._nav_item(mid, "negocio", "⚙", "Configuración", lambda: self._ir_a("negocio"))
        self._nav_item(mid, "alertas", "🔔", "Alertas", lambda: self._ir_a("alertas"))
        self._nav_item(mid, "soporte", "💬", "Soporte", lambda: self._ir_a("soporte"))
        self._actualizar_badge_alertas()
        # Si su cuenta se activa en otro equipo, acá se cierra avisando por qué.
        self.root.after(15_000, self._vigilar_desalojo_dueno)
        tk.Frame(pie, bg=self._SB_HOVER, height=1).pack(fill="x", pady=(0, 8))
        row = tk.Frame(pie, bg=self._SB_BG); row.pack(fill="x")
        nombre = self.usuario_actual.get("nombre", "Propietario")
        ini = "".join([p[0] for p in nombre.split()[:2]]).upper() or "PR"
        av = tk.Frame(row, bg="#334155", width=32, height=32)
        av.pack(side="left"); av.pack_propagate(False)
        tk.Label(av, text=ini, bg="#334155", fg="white", font=self.f_pequena).pack(expand=True)
        cap2 = tk.Frame(row, bg=self._SB_BG); cap2.pack(side="left", padx=(9, 0))
        tk.Label(cap2, text=nombre, bg=self._SB_BG, fg="white", font=self.f_pequena).pack(anchor="w")
        tk.Label(cap2, text="Dueño", bg=self._SB_BG, fg=self._SB_MUT, font=self.f_mini).pack(anchor="w")
        RoundedButton(pie, text="Cerrar sesión", bg="#991B1B", fg="white",
                      font=self.f_normal_bold, pady=8, radius=11,
                      command=self._cerrar_sesion).pack(fill="x", pady=(10, 0))

    def _nav_item(self, parent, key, icono, texto, comando):
        b = RoundedButton(parent, text=f"{icono}   {texto}", bg=self._SB_BG, fg=self._SB_TXT,
                          anchor="w", font=("Segoe UI", 12), padx=16, pady=9,
                          radius=10, command=comando)
        b.pack(fill="x", padx=8, pady=1)
        self._nav_btns[key] = b
        return b

    def _sb_seccion(self, parent, texto):
        """Encabezado de sección del sidebar: LÍNEA NARANJA (paleta de la marca) + etiqueta
        clara. Separa visualmente las secciones (no etiquetas flotando)."""
        tk.Frame(parent, bg=COLOR_AMBAR, height=2).pack(fill="x", padx=12, pady=(12, 6))
        tk.Label(parent, text=texto, bg=self._SB_BG, fg=COLOR_AMBAR,
                 font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=14, pady=(0, 2))

    def _marcar_nav(self, key):
        for k, b in self._nav_btns.items():
            if k == key:
                b.configure(bg=COLOR_AZUL, fg="white")
            else:
                b.configure(bg=self._SB_BG, fg=self._SB_TXT)

    def _elegir_fecha(self, var):
        """Popup de calendario (sin dependencias) que fija `var` a 'YYYY-MM-DD'."""
        import calendar as _cal
        T = self.T
        win = tk.Toplevel(self.root); win.title("Elegir fecha")
        win.configure(bg=T["panel"]); win.grab_set(); win.resizable(False, False)
        tk.Label(win, text="📅 Elegir fecha", bg=COLOR_AZUL, fg="white",
                 font=self.f_normal_bold, pady=6).pack(fill="x")
        try:
            base = datetime.strptime((var.get() or "").strip(), "%Y-%m-%d")
        except Exception:
            base = datetime.now()
        estado = {"y": base.year, "m": base.month}
        cont = tk.Frame(win, bg=T["panel"], padx=12, pady=10); cont.pack()
        hdr = tk.Frame(cont, bg=T["panel"]); hdr.pack(fill="x")
        lbl = tk.Label(hdr, text="", bg=T["panel"], fg=T["texto"], font=self.f_normal_bold)
        grid = tk.Frame(cont, bg=T["panel"]); grid.pack(pady=(8, 0))
        meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
                 "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

        def _sel(y, m, d):
            var.set(f"{y:04d}-{m:02d}-{d:02d}"); win.destroy()

        def _pintar():
            for w in grid.winfo_children():
                w.destroy()
            y, m = estado["y"], estado["m"]
            lbl.configure(text=f"{meses[m-1]} {y}")
            for i, d in enumerate(["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"]):
                tk.Label(grid, text=d, bg=T["panel"], fg=T["texto_sec"],
                         font=self.f_mini, width=3).grid(row=0, column=i, padx=1, pady=1)
            hoy = datetime.now().date()
            for r, semana in enumerate(_cal.Calendar(firstweekday=0).monthdayscalendar(y, m), start=1):
                for c, dia in enumerate(semana):
                    if dia == 0:
                        continue
                    es_hoy = (y == hoy.year and m == hoy.month and dia == hoy.day)
                    tk.Button(grid, text=str(dia), width=3,
                              bg=(COLOR_AZUL if es_hoy else T["suave"]),
                              fg=("white" if es_hoy else T["texto"]), relief="flat", bd=0,
                              font=self.f_pequena, cursor="hand2",
                              command=lambda dd=dia: _sel(y, m, dd)).grid(row=r, column=c, padx=1, pady=1)

        def _nav(delta):
            m = estado["m"] + delta; y = estado["y"]
            if m < 1: m, y = 12, y - 1
            elif m > 12: m, y = 1, y + 1
            estado["y"], estado["m"] = y, m
            _pintar()

        tk.Button(hdr, text="<", bg=T["suave"], fg=T["texto"], relief="flat", bd=0,
                  font=self.f_normal_bold, padx=8, cursor="hand2",
                  command=lambda: _nav(-1)).pack(side="left")
        lbl.pack(side="left", expand=True)
        tk.Button(hdr, text=">", bg=T["suave"], fg=T["texto"], relief="flat", bd=0,
                  font=self.f_normal_bold, padx=8, cursor="hand2",
                  command=lambda: _nav(1)).pack(side="right")
        _pintar()
        win.wait_window()   # bloquea hasta elegir/cerrar, para poder refrescar después

    def _card(self, parent, titulo=None, **pack_kw):
        # Tarjeta redondeada blanca (mismo lenguaje visual que el cajero).
        T = self.T
        card = RoundedFrame(parent, radius=18, bg=T["panel"], bordecolor="#9CA3AF",
                            app_bg=T["app"], padx=16, pady=10)
        card.pack(**pack_kw)
        if titulo:
            tk.Label(card.inner, text=titulo, bg=T["panel"], fg=T["texto"],
                     font=self.f_normal_bold, anchor="w").pack(fill="x", pady=(0, 6))
        return card.inner

    def _limpiar_cont(self):
        for w in self._cont.winfo_children():
            w.destroy()
        # Los widgets de datos se recrean por vista; se resetean para que el
        # refresco (que corre cada 5s) no toque widgets ya destruidos.
        self._kpi_labels = {}
        self._frame_cajeros = None
        self._canvas_grafico = None
        self._lbl_deuda_general = None
        self._lbl_deuda_local = None

    def _ir_a(self, vista, lid="keep"):
        # Cambia la vista del área de contenido. lid="keep" no toca el local;
        # pásale un id (o None) para cambiar el local seleccionado.
        self._vista_actual = vista
        if lid != "keep":
            self.local_seleccionado = lid
        self._limpiar_cont()
        if vista == "resumen":
            self._marcar_nav("resumen" if self.local_seleccionado is None else "")
            self._vista_resumen()
        elif vista == "cajeros":
            self._marcar_nav("")
            self._vista_cajeros()
        elif vista == "cierres":
            self._marcar_nav("")
            self._vista_cierres()
        elif vista == "cuenta":
            self._marcar_nav("cuenta"); self._vista_cuenta()
        elif vista == "negocio":
            self._marcar_nav("negocio"); self._vista_negocio()
        elif vista == "soporte":
            self._marcar_nav("soporte"); self._vista_soporte()
        elif vista == "alertas":
            self._marcar_nav("alertas"); self._vista_alertas()
        self._refrescar_sidebar_locales()
        self._refrescar_datos(forzar=True)

    def _actualizar_badge_alertas(self):
        """Refresca el texto del nav 'Alertas' con el # sin leer."""
        b = getattr(self, "_nav_btns", {}).get("alertas")
        if not b:
            return
        try:
            n = alertas_no_leidas_dueno(self.cliente_id)
            b.configure(text=f"🔔   Alertas ({n})" if n else "🔔   Alertas")
        except Exception:
            pass

    def _vista_resumen(self):
        T = self.T
        hoy = datetime.now().strftime("%d/%m/%Y")
        if self.local_seleccionado:
            nom = next((l["nombre"] for l in listar_locales(self.cliente_id)
                        if l["id"] == self.local_seleccionado), "Local")
            self.lbl_titulo_vista.configure(text=nom)
            self.lbl_sub_vista.configure(text=f"Local · {hoy}")
        else:
            self.lbl_titulo_vista.configure(text="Resumen general")
            self.lbl_sub_vista.configure(text=f"Todos tus locales · {hoy}")
        # Selector de período (Hoy / Semana / Mes / Todo)
        per_bar = tk.Frame(self._cont, bg=T["app"]); per_bar.pack(fill="x", pady=(0, 8))
        tk.Label(per_bar, text="Período:", bg=T["app"], fg=T["texto_sec"],
                 font=self.f_pequena).pack(side="left", padx=(0, 6))
        actual = getattr(self, "_periodo", "hoy")
        for cod, lbl in [("hoy", "Hoy"), ("ayer", "Ayer"), ("semana", "Semana"), ("mes", "Mes"), ("todo", "Todo")]:
            sel = (actual == cod)
            RoundedButton(per_bar, text=lbl, bg=(COLOR_AZUL if sel else T["suave"]),
                          fg=("white" if sel else T["texto"]), font=self.f_pequena,
                          padx=14, pady=5, command=lambda c=cod: self._set_periodo(c)
                          ).pack(side="left", padx=2)
        # Rango de fechas específico (#4): botón que abre un selector de dos fechas.
        _sel_r = (actual == "personalizado")
        _rtxt = "Rango…"
        if _sel_r:
            _d = self._parse_dia(getattr(self, "_rango_desde", None))
            _h = self._parse_dia(getattr(self, "_rango_hasta", None))
            _rtxt = f"{_d or '…'}  →  {_h or '…'}"
        RoundedButton(per_bar, text=_rtxt, bg=(COLOR_AZUL if _sel_r else T["suave"]),
                      fg=("white" if _sel_r else T["texto"]), font=self.f_pequena,
                      padx=14, pady=5, command=self._elegir_rango_fechas
                      ).pack(side="left", padx=2)
        self._panel_kpis(self._cont)
        self._panel_grafico(self._cont)
        if self.local_seleccionado:
            # Vista de UN local específico: su desempeño de cajeros + su deuda + acciones.
            fila = tk.Frame(self._cont, bg=T["app"])
            fila.pack(fill="both", expand=True, pady=(10, 0))
            fila.grid_columnconfigure(0, weight=1)
            fila.grid_columnconfigure(1, weight=0, minsize=300)
            fila.grid_rowconfigure(0, weight=1)
            izq = tk.Frame(fila, bg=T["app"]); izq.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
            der = tk.Frame(fila, bg=T["app"]); der.grid(row=0, column=1, sticky="nsew")
            self._panel_cajeros(izq)
            self._panel_deuda(der)
            # «Acciones del local» se quitó: esas mismas opciones (Cierres/Cajeros/
            # Hipódromos/Historial/Cerrar carrera) ya salen en el sidebar al abrir el local.
        else:
            # Resumen GENERAL: solo el gráfico y la deuda general (los cajeros van dentro
            # de cada local; con varios locales saldrían todos mezclados).
            self._panel_deuda(self._cont)

    def _vista_cajeros(self):
        T = self.T
        self.lbl_titulo_vista.configure(text="Cajeros")
        self.lbl_sub_vista.configure(text="Lista del local · agregar, desactivar o eliminar")
        self._frame_cajeros = None   # esta vista arma su propia lista (no el ranking compartido)
        card = self._card(self._cont, "Cajeros del local", fill="both", expand=True)
        RoundedButton(card, text="＋ Agregar cajero", bg=COLOR_VERDE, fg="white",
                      font=self.f_normal_bold, pady=8,
                      command=self._agregar_cajero).pack(fill="x", pady=(0, 6))
        tk.Label(card, text="Doble clic (o «Ver / editar») en un cajero para su info, comisión, "
                 "clave y gráficos de rendimiento.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini).pack(anchor="w", pady=(0, 8))
        cajeros = listar_cajeros(self.cliente_id)
        # En la vista de UN local, mostrar SOLO los cajeros de ese local (si no, con
        # varios locales saldrían todos mezclados) — mismo criterio que _actualizar_cajeros.
        if self.local_seleccionado:
            cajeros = {lg: d for lg, d in cajeros.items()
                       if not isinstance(d, dict) or d.get("local_id") in (self.local_seleccionado, None)}
        if not cajeros:
            tk.Label(card, text="No hay cajeros en este local. Agrega uno con el botón de arriba.",
                     bg=T["panel"], fg=T["texto_sec"], font=self.f_normal).pack(anchor="w", pady=10)
            return
        hoy = datetime.now().strftime("%Y-%m-%d")
        th = [t for t in self.tickets if t.get("fecha", "").startswith(hoy)]
        for login, dd in cajeros.items():
            nombre = dd.get("nombre", login) if isinstance(dd, dict) else str(login)
            activo = dd.get("activo", True) if isinstance(dd, dict) else True
            cn = dd.get("caja_num", 0) if isinstance(dd, dict) else 0
            t_caja = [t for t in th if t.get("caja_id") == login and not t["anulado"]]
            monto = sum(t["monto"] for t in t_caja)
            fila = tk.Frame(card, bg=T["suave"], highlightbackground=T["borde"], highlightthickness=1)
            fila.pack(fill="x", pady=3)
            izq = tk.Frame(fila, bg=T["suave"]); izq.pack(side="left", fill="x", expand=True, padx=8, pady=8)
            tk.Label(izq, text=f"👤 {nombre}   [{login}]   ID:{cn:04d}", bg=T["suave"], fg=T["texto"],
                     font=self.f_normal_bold, anchor="w").pack(anchor="w")
            tk.Label(izq, text=f"{len(t_caja)} tickets hoy · {formato_monto(monto)}   ·   "
                     f"{'● ACTIVO' if activo else '○ INACTIVO'}",
                     bg=T["suave"], fg=(COLOR_VERDE if activo else T["texto_sec"]),
                     font=self.f_pequena).pack(anchor="w", pady=(2, 0))
            self._bind_dbl_recursivo(izq, login)
            der = tk.Frame(fila, bg=T["suave"]); der.pack(side="right", padx=8)
            RoundedButton(der, text="Ver / editar", bg=COLOR_AZUL, fg="white",
                      font=self.f_pequena, padx=10, pady=5, cursor="hand2",
                      command=lambda l=login: self._estadisticas_cajero(l)).pack(side="left", padx=2)
            RoundedButton(der, text=("Desactivar" if activo else "Activar"),
                      bg=(COLOR_AMBAR if activo else COLOR_VERDE), fg="white",
                      font=self.f_pequena, padx=10, pady=5, cursor="hand2",
                      command=lambda l=login, a=activo: self._toggle_cajero_activo(l, a)).pack(side="left", padx=2)
            RoundedButton(der, text="🗑 Eliminar", bg=COLOR_ROJO, fg="white",
                      font=self.f_pequena, padx=10, pady=5, cursor="hand2",
                      command=lambda l=login: self._eliminar_cajero(l)).pack(side="left", padx=2)

    def _toggle_cajero_activo(self, login, activo_actual):
        from tkinter import messagebox
        caj = listar_cajeros(self.cliente_id).get(login) or {}
        accion = "desactivar (cerrar temporalmente)" if activo_actual else "reactivar"
        if not messagebox.askyesno("Cajero",
                f"¿Seguro que quieres {accion} a {caj.get('nombre', login)}?", parent=self.root):
            return
        editar_cajero(self.cliente_id, login, caj.get("nombre", login), None, (not activo_actual))
        self._notificar_accion("Cajero " + ("desactivado" if activo_actual else "reactivado"),
                               f"{caj.get('nombre', login)} [{login}]")
        self._ir_a("cajeros", self.local_seleccionado)

    def _guardar_cajero_detalle(self, login, win):
        from tkinter import messagebox
        nombre = (self._ec_nombre.get() or login).strip()
        # Usuario de acceso (único global). Se valida antes de guardar.
        user = (getattr(self, "_ec_user", None) and self._ec_user.get() or "").strip()
        if not user:
            messagebox.showerror("Usuario", "El usuario de acceso no puede quedar vacío.",
                                 parent=win); return
        if usuario_login_existe(user, excepto=(self.cliente_id, login)):
            messagebox.showerror("Usuario",
                f"El usuario de acceso «{user}» ya lo usa otro cajero. Elige otro.",
                parent=win); return
        # La contraseña YA NO se cambia aquí: tiene su propia sección "Cambiar contraseña"
        # (password=None => no se toca la clave).
        editar_cajero(self.cliente_id, login, nombre, None, self._ec_activo.get(),
                      usuario_login=user)
        porcaj = neg_get(self.cliente_id, "comision_cajeros", {}) or {}
        if self._ec_com_modo.get() == "propia":
            try:
                val = float((self._ec_com_val.get() or "0").replace(",", "."))
            except Exception:
                messagebox.showerror("Comisión", "El valor de la comisión debe ser un número.",
                                     parent=win); return
            porcaj[login] = {"tipo": self._ec_com_tipo.get(), "valor": val}
        else:
            porcaj.pop(login, None)
        neg_set(self.cliente_id, "comision_cajeros", porcaj)
        self._notificar_accion("Cajero editado", f"{nombre} [{login}] · usuario: {user}")
        messagebox.showinfo("Guardado", "Cambios del cajero guardados.", parent=self.root)
        try:
            win.destroy()
        except Exception:
            pass
        self._ir_a("cajeros", self.local_seleccionado)

    def _cambiar_clave_cajero(self, login, win):
        """Sección DEDICADA de cambio de contraseña del cajero: pide la clave ACTUAL,
        la nueva y su repetición. No toca el resto de los datos del cajero."""
        from tkinter import messagebox
        actual_in = (getattr(self, "_ec_clave_actual", None) and self._ec_clave_actual.get() or "")
        nueva = (getattr(self, "_ec_clave", None) and self._ec_clave.get() or "").strip()
        repetir = (getattr(self, "_ec_clave_rep", None) and self._ec_clave_rep.get() or "").strip()
        if not nueva:
            messagebox.showerror("Contraseña", "Escribe la nueva contraseña.", parent=win); return
        caj = listar_cajeros(self.cliente_id).get(login, {}) or {}
        real = caj.get("password", "") if isinstance(caj, dict) else ""
        if not _verificar_password(actual_in, real):
            messagebox.showerror("Contraseña",
                "La contraseña ACTUAL del cajero no es correcta.\n\nSi el cajero la olvidó, usa "
                "«El cajero olvidó su contraseña».", parent=win); return
        if len(nueva) < 4:
            messagebox.showerror("Contraseña", "La nueva contraseña debe tener al menos 4 caracteres.",
                                 parent=win); return
        if nueva != repetir:
            messagebox.showerror("Contraseña", "La nueva contraseña y su repetición no coinciden.",
                                 parent=win); return
        editar_cajero(self.cliente_id, login, password=nueva)
        self._notificar_accion("Contraseña de cajero cambiada", f"[{login}]")
        for _v in ("_ec_clave_actual", "_ec_clave", "_ec_clave_rep"):
            try: getattr(self, _v).set("")
            except Exception: pass
        messagebox.showinfo("Contraseña", "Contraseña del cajero actualizada.", parent=self.root)

    def _olvido_clave_cajero(self, login, win):
        """El cajero olvidó su clave: el DUEÑO (autoridad sobre sus cajeros) la restablece
        SIN necesitar la anterior, confirmando con SU propia clave de dueño."""
        from tkinter import messagebox
        if not self._pedir_clave_dueno(win, f"restablecer la clave del cajero {login}"):
            return
        nueva = _pedir_clave_nueva(win, "Restablecer clave del cajero",
                                   f"Nueva clave para el cajero {login}.")
        if not nueva:
            return
        editar_cajero(self.cliente_id, login, password=nueva)
        self._notificar_accion("Contraseña de cajero restablecida (olvido)", f"[{login}]")
        messagebox.showinfo("Clave restablecida",
            f"La clave del cajero {login} se cambió a:\n\n{nueva}\n\nComunícasela al cajero.",
            parent=self.root)

    def _vista_cierres(self):
        T = self.T
        nom = next((l["nombre"] for l in listar_locales(self.cliente_id)
                    if l["id"] == self.local_seleccionado), "Todos los locales")
        self.lbl_titulo_vista.configure(text="Cierres de caja")
        self.lbl_sub_vista.configure(text=f"{nom} · lo que cerró cada caja")
        # Período
        per_bar = tk.Frame(self._cont, bg=T["app"]); per_bar.pack(fill="x", pady=(0, 8))
        tk.Label(per_bar, text="Período:", bg=T["app"], fg=T["texto_sec"],
                 font=self.f_pequena).pack(side="left", padx=(0, 6))
        actual = getattr(self, "_periodo", "hoy")
        for cod, lbl in [("hoy", "Hoy"), ("ayer", "Ayer"), ("semana", "Semana"), ("mes", "Mes"), ("todo", "Todo"),
                         ("personalizado", "📅 Rango")]:
            sel = (actual == cod)
            RoundedButton(per_bar, text=lbl, bg=(COLOR_AZUL if sel else T["suave"]),
                      fg=("white" if sel else T["texto"]),
                      font=self.f_pequena, padx=14, pady=4, cursor="hand2",
                      command=lambda c=cod: (setattr(self, "_periodo", c),
                                             self._ir_a("cierres", self.local_seleccionado))).pack(side="left", padx=2)
        if actual == "personalizado":
            if not hasattr(self, "_rango_desde"):
                self._rango_desde = tk.StringVar()
            if not hasattr(self, "_rango_hasta"):
                self._rango_hasta = tk.StringVar()
            rango = tk.Frame(self._cont, bg=T["app"]); rango.pack(fill="x", pady=(0, 8))

            def _fcampo(lbl_txt, var):
                tk.Label(rango, text=lbl_txt, bg=T["app"], fg=T["texto_sec"],
                         font=self.f_pequena).pack(side="left", padx=(0, 4))
                tk.Entry(rango, textvariable=var, font=self.f_pequena, relief="solid", bd=1,
                         bg=T["suave"], fg=T["texto"], insertbackground=T["texto"],
                         width=12).pack(side="left", ipady=2)
                RoundedButton(rango, text="📅", bg=T["suave"], fg=T["texto"], cursor="hand2",
                          padx=8, pady=3,
                          command=lambda v=var: (self._elegir_fecha(v),
                                                 self._ir_a("cierres", self.local_seleccionado))
                          ).pack(side="left", padx=(0, 10))
            _fcampo("Desde:", self._rango_desde)
            _fcampo("Hasta:", self._rango_hasta)
            RoundedButton(rango, text="Ver rango", bg=COLOR_AZUL, fg="white",
                      font=self.f_pequena, padx=12, pady=4, cursor="hand2",
                      command=lambda: self._ir_a("cierres", self.local_seleccionado)).pack(side="left", padx=(4, 0))
        # Tabla por caja — con desglose POR DÍA cuando el período abarca más de un
        # día (Semana/Mes/Todo/Rango), mismo formato visual (filas alternas en
        # naranja) que los historiales de tickets. TOTAL siempre al final.
        from tkinter import ttk
        card = self._card(self._cont, "Por caja", fill="both", expand=True)
        multi_dia = actual not in ("hoy", "ayer")
        th = self._tickets_periodo()
        cols = (("fecha", "Fecha", 95, "w"),) if multi_dia else ()
        cols = cols + (("caja", "Caja", 220, "w"), ("tickets", "Tickets", 70, "center"),
                       ("apostado", "Apostado", 120, "e"), ("pagado", "Pagado", 120, "e"),
                       ("utilidad", "Utilidad", 120, "e"), ("comision", "Comisión", 120, "e"))
        tf = tk.Frame(card, bg=T["panel"]); tf.pack(fill="both", expand=True)
        tree_c = ttk.Treeview(tf, columns=[c[0] for c in cols], show="headings", height=12)
        for cid, txt, w, anc in cols:
            tree_c.heading(cid, text=txt, anchor=("center" if anc == "center" else anc))
            tree_c.column(cid, width=w, anchor=anc, stretch=True)
        _cst = ttk.Style()
        _cst.configure("Cierres.Treeview", rowheight=26, font=self.f_pequena, borderwidth=0)
        _cst.configure("Cierres.Treeview.Heading", font=self.f_normal_bold)
        tree_c.configure(style="Cierres.Treeview")
        tree_c.tag_configure("par",   background="#FFF2E0", foreground="#3A2410")
        tree_c.tag_configure("impar", background="#FCD9A8", foreground="#3A2410")
        tree_c.tag_configure("total", background=COLOR_AZUL, foreground="white", font=self.f_normal_bold)
        tree_c.pack(fill="both", expand=True)

        cajeros_map = listar_cajeros(self.cliente_id)
        def _nombre_de(login):
            dd = cajeros_map.get(login)
            return dd.get("nombre", login) if isinstance(dd, dict) else (dd or login)

        def _fila_caja(dia_tickets, login, nombre):
            tc = [t for t in dia_tickets if t.get("caja_id") == login]
            if not tc:
                return None
            ta = [t for t in tc if not t["anulado"]]
            ap = sum(t["monto"] for t in ta)
            pg = sum(t["premio"] for t in ta if t.get("cobrado"))
            com = comision_monto(self.cliente_id, login, ap)
            return len(tc), ap, pg, com

        tot = {"n": 0, "ap": 0.0, "pg": 0.0, "com": 0.0}
        idx = 0
        if multi_dia:
            dias = {}
            for t in th:
                try:
                    d = self._parse_fecha(t.get("fecha", "")).date()
                except Exception:
                    continue
                dias.setdefault(d, []).append(t)
            for d in sorted(dias.keys(), reverse=True):
                for login, dd in cajeros_map.items():
                    r = _fila_caja(dias[d], login, _nombre_de(login))
                    if not r:
                        continue
                    n, ap, pg, com = r
                    tot["n"] += n; tot["ap"] += ap; tot["pg"] += pg; tot["com"] += com
                    idx += 1
                    tree_c.insert("", "end", tags=("par" if idx % 2 else "impar",), values=(
                        d.strftime("%Y-%m-%d"), f"{_nombre_de(login)} [{login}]", n,
                        formato_monto(ap), formato_monto(pg), formato_monto(ap - pg), formato_monto(com)))
        else:
            for login, dd in cajeros_map.items():
                r = _fila_caja(th, login, _nombre_de(login))
                if not r:
                    continue
                n, ap, pg, com = r
                tot["n"] += n; tot["ap"] += ap; tot["pg"] += pg; tot["com"] += com
                idx += 1
                tree_c.insert("", "end", tags=("par" if idx % 2 else "impar",), values=(
                    f"{_nombre_de(login)} [{login}]", n,
                    formato_monto(ap), formato_monto(pg), formato_monto(ap - pg), formato_monto(com)))

        if idx == 0:
            tk.Label(card, text="No hay cierres en este período.", bg=T["panel"],
                     fg=T["texto_sec"], font=self.f_normal).pack(anchor="w", pady=8)
        else:
            # Con desglose por día el nombre de la fila TOTAL va en "Fecha"; sin
            # desglose va en "Caja". El campo "Tickets" queda vacío en el primer
            # caso porque ya se indica en el nombre de la fila.
            if multi_dia:
                fila_total = ("TOTAL", f"{tot['n']} ticket(s)", "",
                              formato_monto(tot["ap"]), formato_monto(tot["pg"]),
                              formato_monto(tot["ap"] - tot["pg"]), formato_monto(tot["com"]))
            else:
                fila_total = ("TOTAL", tot["n"],
                              formato_monto(tot["ap"]), formato_monto(tot["pg"]),
                              formato_monto(tot["ap"] - tot["pg"]), formato_monto(tot["com"]))
            tree_c.insert("", "end", tags=("total",), values=fila_total)
        # Exportar a PDF (opcional)
        exp = tk.Frame(self._cont, bg=T["app"]); exp.pack(fill="x", pady=(10, 0))
        RoundedButton(exp, text="📄 Exportar consolidado PDF", bg=COLOR_AZUL, fg="white",
                  font=self.f_pequena, pady=7, cursor="hand2",
                  command=self._exportar_pdf).pack(side="left", expand=True, fill="x", padx=(0, 4))
        RoundedButton(exp, text="📄 Exportar por caja PDF", bg="#475569", fg="white",
                  font=self.f_pequena, pady=7, cursor="hand2",
                  command=self._exportar_pdf_por_caja).pack(side="left", expand=True, fill="x", padx=(4, 0))

    def _vista_cuenta(self):
        T = self.T
        self.lbl_titulo_vista.configure(text="Mi Cuenta")
        self.lbl_sub_vista.configure(text="Tu información y credenciales")
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {}) or {}

        cols = tk.Frame(self._cont, bg=T["app"]); cols.pack(fill="both", expand=True)
        cols.grid_columnconfigure(0, weight=1)
        cols.grid_columnconfigure(1, weight=1)
        cols.grid_rowconfigure(0, weight=1)
        colL = tk.Frame(cols, bg=T["app"]); colL.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        colR = tk.Frame(cols, bg=T["app"]); colR.grid(row=0, column=1, sticky="nsew")

        # ── Editables ──
        ed = self._card(colL, "Datos del negocio (editables)", fill="x")
        self._cuenta_vars = {}

        def _fila(parent, lbl, key, valor="", show=None):
            row = tk.Frame(parent, bg=T["panel"]); row.pack(fill="x", pady=5)
            tk.Label(row, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=16, anchor="w").pack(side="left")
            var = tk.StringVar(value=str(valor or ""))
            e = tk.Entry(row, textvariable=var, font=self.f_normal, relief="flat",
                         bg=T["suave"], fg=T["texto"], insertbackground=T["texto"])
            if show:
                e.configure(show=show)
            e.pack(side="left", fill="x", expand=True, ipady=4)
            self._cuenta_vars[key] = var

        # El nombre del negocio lo fija el superadmin: el dueño NO lo edita (solo por soporte).
        row_neg = tk.Frame(ed, bg=T["panel"]); row_neg.pack(fill="x", pady=5)
        tk.Label(row_neg, text="Nombre del negocio", bg=T["panel"], fg=T["texto_sec"],
                 font=self.f_pequena, width=16, anchor="w").pack(side="left")
        tk.Label(row_neg, text=(cli.get("nombre_negocio") or "—"), bg=T["panel"], fg=T["texto"],
                 font=self.f_normal_bold, anchor="w").pack(side="left", fill="x", expand=True)
        tk.Label(ed, text="🔒 Para cambiar el nombre del negocio, contacta a soporte.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, anchor="w").pack(fill="x", pady=(0, 6))
        _fila(ed, "Usuario (para entrar)", "usuario", cli.get("usuario"))
        _fila(ed, "Contacto", "contacto", cli.get("contacto"))
        _fila(ed, "Teléfono", "telefono", cli.get("telefono"))
        _fila(ed, "Email", "email", cli.get("email"))
        RoundedButton(ed, text="💾  Guardar cambios", bg=COLOR_VERDE, fg="white",
                      font=self.f_normal_bold, pady=9,
                      command=self._guardar_mi_cuenta).pack(fill="x", pady=(12, 0))

        # ── Cambiar contraseña (SECCIÓN DEDICADA, con su propio botón) ──
        pw = self._card(colL, "Cambiar contraseña", fill="x", pady=(10, 0))
        self._mc_pw = {}

        def _fila_pw(lbl, key):
            row = tk.Frame(pw, bg=T["panel"]); row.pack(fill="x", pady=5)
            tk.Label(row, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=16, anchor="w").pack(side="left")
            var = tk.StringVar()
            tk.Entry(row, textvariable=var, font=self.f_normal, relief="flat", show="*",
                     bg=T["suave"], fg=T["texto"], insertbackground=T["texto"]
                     ).pack(side="left", fill="x", expand=True, ipady=4)
            self._mc_pw[key] = var
        _fila_pw("Contraseña actual", "actual")
        _fila_pw("Nueva contraseña", "nueva")
        _fila_pw("Repetir la nueva", "rep")
        RoundedButton(pw, text="🔑  Cambiar contraseña", bg=COLOR_AZUL, fg="white",
                      font=self.f_normal_bold, pady=9,
                      command=self._cambiar_clave_dueno).pack(fill="x", pady=(10, 0))
        RoundedButton(pw, text="¿Olvidaste tu contraseña?", bg=T["panel"], fg=COLOR_AZUL,
                      font=self.f_pequena, anchor="w", padx=2,
                      command=self._solicitar_reset_clave).pack(anchor="w", pady=(6, 0))

        # ── Solo lectura ──
        ro = self._card(colR, "Datos comerciales", fill="both", expand=True)
        porc = cli.get("porcentaje", 0) or 0
        lim = cli.get("limite_locales", "—")
        hab = "Habilitado" if cli.get("habilitado", 1) else "Deshabilitado"
        for lbl, val, col in [
            ("Comisión", f"{porc}%", COLOR_AMBAR),
            ("Límite de locales", str(lim), T["texto"]),
            ("Estado de cuenta", hab, COLOR_VERDE if cli.get("habilitado", 1) else COLOR_ROJO),
        ]:
            row = tk.Frame(ro, bg=T["panel"]); row.pack(fill="x", pady=6)
            tk.Label(row, text=lbl, bg=T["panel"], fg=T["texto_sec"],
                     font=self.f_pequena, anchor="w").pack(side="left")
            tk.Label(row, text=val, bg=T["panel"], fg=col,
                     font=self.f_normal_bold, anchor="e").pack(side="right")
        tk.Frame(ro, bg=T["borde"], height=1).pack(fill="x", pady=10)
        tk.Label(ro, text="Estos datos los define tu proveedor.\nPara cambiarlos, contáctalo.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                 justify="left", anchor="w").pack(fill="x")

    def _guardar_mi_cuenta(self):
        from tkinter import messagebox
        v = self._cuenta_vars
        # nombre_negocio NO se edita aquí (lo fija el superadmin / soporte).
        campos = {k: v[k].get().strip() for k in ("contacto", "telefono", "email")}
        # Usuario editable (el cliente puede cambiar el que le puso el superadmin).
        if "usuario" in v:
            usuario_nuevo = v["usuario"].get().strip()
            if not usuario_nuevo:
                messagebox.showerror("Usuario", "El usuario no puede quedar vacío.", parent=self.root); return
            if usuario_nuevo.upper() in (SUPER_ADMIN["usuario"], "DUEÑO"):
                messagebox.showerror("Usuario", "Ese usuario está reservado. Elige otro.", parent=self.root); return
            campos["usuario"] = usuario_nuevo
        # La contraseña YA NO se cambia aquí: tiene su propia sección "Cambiar contraseña".
        ok, motivo = actualizar_cliente(self.cliente_id, **campos)
        if ok:
            self._notificar_accion("Datos de la cuenta actualizados")
            messagebox.showinfo("Guardado", "Tus datos se actualizaron.", parent=self.root)
            self._ir_a("cuenta")
        else:
            messagebox.showerror("Error", motivo or "No se pudo guardar.", parent=self.root)

    def _cambiar_clave_dueno(self):
        """Sección DEDICADA de cambio de contraseña del dueño (Mi Cuenta)."""
        from tkinter import messagebox
        pw = getattr(self, "_mc_pw", {}) or {}
        pa = (pw["actual"].get() if "actual" in pw else "")
        p1 = (pw["nueva"].get() if "nueva" in pw else "")
        p2 = (pw["rep"].get() if "rep" in pw else "")
        if not p1:
            messagebox.showerror("Contraseña", "Escribe la nueva contraseña.", parent=self.root); return
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {}) or {}
        if not _verificar_password(pa, cli.get("password") or ""):
            messagebox.showerror("Contraseña",
                "La contraseña ACTUAL no es correcta.\n\nSi la olvidaste, usa «¿Olvidaste tu contraseña?».",
                parent=self.root); return
        if len(p1) < 4:
            messagebox.showerror("Contraseña", "La nueva contraseña debe tener al menos 4 caracteres.",
                                 parent=self.root); return
        if p1 != p2:
            messagebox.showerror("Contraseña", "La nueva contraseña y su repetición no coinciden.",
                                 parent=self.root); return
        if not messagebox.askyesno("Cambiar contraseña",
                "¿Seguro que quieres cambiar tu contraseña?\n\nLa próxima vez entrarás con la nueva.",
                parent=self.root):
            return
        ok, motivo = actualizar_cliente(self.cliente_id, password=p1)
        if ok:
            self._notificar_accion("Contraseña de la cuenta cambiada")
            for k in ("actual", "nueva", "rep"):
                try: pw[k].set("")
                except Exception: pass
            messagebox.showinfo("Contraseña", "Contraseña actualizada. La próxima vez entra con la nueva.",
                                parent=self.root)
        else:
            messagebox.showerror("Error", motivo or "No se pudo cambiar la contraseña.", parent=self.root)

    def _solicitar_reset_clave(self):
        """Envía al superadmin (por Telegram) una solicitud para restablecer la
        contraseña del dueño. El superadmin la restablece y avisa por Soporte."""
        from tkinter import messagebox
        if not messagebox.askyesno("¿Olvidaste tu contraseña?",
                "Se enviará al superadmin una solicitud para restablecer tu contraseña.\n\n"
                "Cuando la restablezca te avisará por el chat de Soporte y podrás poner una nueva.\n\n"
                "¿Enviar la solicitud?", parent=self.root):
            return
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {}) or {}
        usuario = cli.get("usuario", "")
        detalle = f"Dueño «{usuario}» (cliente {self.cliente_id}) olvidó su contraseña (desde Mi Cuenta)."
        # 1) BANDEJA del superadmin (siempre).
        crear_solicitud("reset_clave", self.cliente_id, usuario, detalle)
        # 2) Telegram (best-effort).
        tok, chat = self._soporte_tg_cfg()
        if tok and chat:
            threading.Thread(target=self._soporte_tg_push,
                             args=(f"🔑 SOLICITUD DE RESET DE CONTRASEÑA (Mi Cuenta)\n{detalle}",),
                             daemon=True).start()
        messagebox.showinfo("Solicitud enviada",
            "Tu solicitud quedó registrada para el superadmin" +
            (" y le avisamos por Telegram." if (tok and chat) else ".") +
            "\nTe contactará por el chat de Soporte para restablecerla.",
            parent=self.root)

    def _vista_soporte(self):
        """En la barra lateral solo mostramos un lanzador: el chat vive en una VENTANA
        aparte (movible y con «siempre encima») para poder usar la app mientras te ayudan."""
        T = self.T
        self.lbl_titulo_vista.configure(text="Soporte")
        self.lbl_sub_vista.configure(text="Marce te ayuda al instante · si no, te conecta con el equipo")
        card = self._card(self._cont, None, fill="both", expand=True)
        box = tk.Frame(card, bg=T["panel"]); box.pack(expand=True)
        tk.Label(box, text="💬", bg=T["panel"], fg=COLOR_AZUL,
                 font=("Segoe UI", 46)).pack(pady=(20, 6))
        tk.Label(box, text="Chat de soporte", bg=T["panel"], fg=T["texto"],
                 font=self.f_subtitulo).pack()
        tk.Label(box, text=("El chat se abre en una ventana aparte que puedes mover y dejar\n"
                            "«siempre encima» para seguir usando la app mientras te ayudan."),
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_normal, justify="center").pack(pady=(6, 18))
        RoundedButton(box, text="💬 Abrir chat de soporte", bg=COLOR_AZUL, fg="white",
                      font=self.f_normal_bold, padx=22, pady=10,
                      command=self._abrir_ventana_soporte).pack()

        self._abrir_ventana_soporte()
        self._soporte_iniciar_poll()

    def _abrir_ventana_soporte(self):
        """Abre (o reenfoca) la ventana flotante del chat de soporte."""
        win = getattr(self, "_soporte_win", None)
        if win is not None:
            try:
                if win.winfo_exists():
                    win.deiconify(); win.lift(); win.focus_force()
                    return
            except Exception:
                pass
        T = self.T
        win = tk.Toplevel(self.root)
        win.title("Soporte — StableTrack")
        # Más horizontal que vertical y totalmente redimensionable: las burbujas ya
        # reajustan su ancho de texto al tamaño (ver _crear_area_chat) y el chat hace
        # auto-scroll al último mensaje, así siempre se lee sin importar el tamaño.
        win.configure(bg=T["panel"]); win.geometry("760x520"); win.minsize(420, 340)
        win.resizable(True, True)
        self._soporte_win = win

        def _liberar_grab_ajeno():
            """Si OTRA ventana de la app tiene un grab modal activo (p.ej. una
            ventana como 'Hipódromos permitidos' que sigue abierta detrás), Tk
            bloquea la interacción con CUALQUIER otra ventana de la aplicación
            -incluida esta, aunque esté 'siempre encima'- hasta que ese grab se
            libere. El chat debe poder usarse/cerrarse SIEMPRE, así que si hay
            un grab ajeno activo lo liberamos (no cierra ni afecta esa otra
            ventana, solo deja de ser exclusiva para la entrada de teclado/mouse)."""
            try:
                actual = win.grab_current()
                if actual is not None and actual != win:
                    actual.grab_release()
            except Exception:
                pass

        def _cerrar():
            _liberar_grab_ajeno()
            self._chat_inner = None; self._chat_canvas = None
            self._chat_entry = None; self._soporte_win = None
            try: win.destroy()
            except Exception: pass
        win.protocol("WM_DELETE_WINDOW", _cerrar)

        con_humano = soporte_escalado(self.cliente_id)
        head = tk.Frame(win, bg=T["panel"]); head.pack(fill="x", padx=14, pady=(12, 4))
        self._soporte_estado_lbl = tk.Label(head,
            text=("👤 Estás con el equipo" if con_humano else "🤖 Marce · asistente automático"),
            bg=T["panel"], fg=(COLOR_VERDE if con_humano else COLOR_AZUL), font=self.f_normal_bold)
        self._soporte_estado_lbl.pack(side="left")

        self._soporte_top = tk.BooleanVar(value=False)
        def _toggle_top():
            on = not self._soporte_top.get()
            self._soporte_top.set(on)
            try: win.attributes("-topmost", on)
            except Exception: pass
            if on:
                _liberar_grab_ajeno()
            btn_top.configure(fg=(COLOR_AZUL if on else T["texto_sec"]),
                              text=("📌 Siempre encima: ON" if on else "📌 Siempre encima"))
        btn_top = tk.Button(head, text="📌 Siempre encima", bg=T["panel"], fg=T["texto_sec"],
                            relief="flat", bd=0, font=self.f_pequena, cursor="hand2",
                            activebackground=T["panel"], command=_toggle_top)
        btn_top.pack(side="right")
        # Botón de cierre explícito ADEMÁS de la X del sistema (más confiable si
        # otra ventana modal quedó con el grab activo — ver _liberar_grab_ajeno).
        tk.Button(head, text="✕ Cerrar", bg=T["panel"], fg=T["texto_sec"],
                  relief="flat", bd=0, font=self.f_pequena, cursor="hand2",
                  activebackground=T["panel"], command=_cerrar).pack(side="right", padx=(0, 10))

        self._soporte_btn_escalar = RoundedButton(win, text="🙋 Hablar con una persona", bg=COLOR_AMBAR,
            fg="white", font=self.f_pequena, padx=12, pady=5, cursor="hand2", app_bg=T["panel"],
            command=self._soporte_escalar)
        if not con_humano:
            self._soporte_btn_escalar.pack(anchor="e", padx=14, pady=(0, 4))

        self._chat_wrap, self._chat_canvas, self._chat_inner = _crear_area_chat(win, T["suave"])
        self._chat_wrap.pack(fill="both", expand=True, padx=14, pady=6)

        bottom = tk.Frame(win, bg=T["panel"]); bottom.pack(fill="x", padx=14, pady=(4, 12))
        self._chat_entry = tk.Entry(bottom, font=self.f_normal, relief="flat",
                                    bg=T["suave"], fg=T["texto"], insertbackground=T["texto"])
        self._chat_entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
        self._chat_entry.bind("<Return>", lambda e: self._soporte_enviar())
        RoundedButton(bottom, text="Enviar ▸", bg=COLOR_AZUL, fg="white",
                  font=self.f_normal_bold, padx=16, pady=6, cursor="hand2", app_bg=T["panel"],
                  command=self._soporte_enviar).pack(side="right")

        self._soporte_render()
        try: self._chat_entry.focus_set()
        except Exception: pass

    # ── Chat de soporte (puente a Telegram) ──────────────────────────────────
    def _soporte_tg_cfg(self):
        """(token, chat_id) del bot de soporte.

        El token es uno solo para todo el sistema. El CHAT, en cambio, es el del
        ENCARGADO DIRECTO de este cliente: quien lo atiende es quien lo tiene,
        no el equipo entero. Antes todo caía en un chat compartido y cualquiera
        veía las conversaciones de clientes que no le tocaban. Si el encargado
        todavía no conectó su Telegram, cae al chat de acciones para que el
        mensaje no se pierda."""
        tok = neg_get(0, "soporte_tg_token", None) or _cargar_config().get("soporte_tg_token")
        chat = chat_encargado(self.cliente_id) or _chat_acciones()             or _cargar_config().get("soporte_tg_chat_id")
        return (str(tok).strip() if tok else ""), (str(chat).strip() if chat else "")

    def _soporte_archivo(self):
        return os.path.join(_DIR, f"soporte_chat_{self.cliente_id}.json")

    def _soporte_estado(self):
        try:
            with open(self._soporte_archivo(), encoding="utf-8") as f:
                d = json.load(f)
                if isinstance(d, dict):
                    d.setdefault("mensajes", []); d.setdefault("offset", 0)
                    d.setdefault("sent_ids", [])
                    return d
        except Exception:
            pass
        return {"mensajes": [], "offset": 0, "sent_ids": []}

    def _soporte_guardar_estado(self, st):
        st["mensajes"] = st.get("mensajes", [])[-200:]
        st["sent_ids"] = st.get("sent_ids", [])[-100:]
        try:
            with open(self._soporte_archivo(), "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False)
        except Exception:
            pass

    def _soporte_render(self):
        if not getattr(self, "_chat_inner", None):
            return
        try:
            # El saludo de Marce SIEMPRE va primero (no desaparece al haber mensajes).
            msgs = [{"de": "marce", "texto": MARCE_BIENVENIDA, "fecha": ""}] + \
                   listar_mensajes_soporte(self.cliente_id)
            estilos = {"dueno":   ("#1D4ED8", "white", "Tú"),
                       "marce":   ("#6D28D9", "white", "Marce 🤖"),
                       "soporte": ("#047857", "white", "Soporte 👤")}
            _pintar_burbujas(self._chat_inner, self._chat_canvas, msgs, "dueno",
                             self.T["suave"], estilos)
        except Exception:
            pass

    def _soporte_enviar(self):
        if not getattr(self, "_chat_entry", None):
            return
        txt = self._chat_entry.get().strip()
        if not txt:
            return
        self._chat_entry.delete(0, "end")
        escalado = soporte_escalado(self.cliente_id)
        crear_mensaje_soporte(self.cliente_id, "dueno", txt)
        if escalado:
            # Ya está con una PERSONA: Marce NO debe volver a responder con las
            # preguntas frecuentes diga lo que diga el mensaje — solo confirma
            # que ya está con el equipo y que espere la respuesta.
            crear_mensaje_soporte(self.cliente_id, "soporte",
                "Tu mensaje ya está con nuestro equipo. En breve te responden aquí mismo, gracias por tu paciencia.")
            threading.Thread(target=self._soporte_tg_push, args=(txt,), daemon=True).start()
        else:
            # Marce intenta resolver PRIMERO, recordando el TEMA (si el mensaje no nombra
            # otro, sigue con el anterior: "y cómo lo elimino" tras hablar de un ticket).
            tema = _marce_tema(txt) or getattr(self, "_marce_tema_actual", "")
            self._marce_tema_actual = tema
            resp = _marce_responder(txt, tema)
            if resp:
                crear_mensaje_soporte(self.cliente_id, "marce", resp)
            else:
                crear_mensaje_soporte(self.cliente_id, "marce",
                    "No tengo una respuesta para eso. Toca «🙋 Hablar con una persona» abajo para "
                    "que el equipo te ayude directamente.")
        self._soporte_render()

    def _soporte_escalar(self):
        """El dueño pide hablar con una persona: escala la conversación al superadmin."""
        if soporte_escalado(self.cliente_id):
            self._soporte_render()
            return
        escalar_soporte(self.cliente_id)
        crear_mensaje_soporte(self.cliente_id, "marce",
            "¡Listo! Te conecté con el equipo 👤. Escríbeles tu consulta por aquí y te responderán "
            "lo antes posible.")
        threading.Thread(target=self._soporte_tg_push,
                         args=("🙋 El cliente pidió hablar con una PERSONA (revisa el chat de soporte).",),
                         daemon=True).start()
        lbl = getattr(self, "_soporte_estado_lbl", None)
        if lbl is not None:
            try: lbl.configure(text="👤 Estás con el equipo", fg=COLOR_VERDE)
            except Exception: pass
        btn = getattr(self, "_soporte_btn_escalar", None)
        if btn is not None:
            try: btn.pack_forget()
            except Exception: pass
        self._soporte_render()

    def _soporte_tg_push(self, texto):
        tok, chat = self._soporte_tg_cfg()
        if not tok or not chat:
            return
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {}) or {}
        negocio = cli.get("nombre_negocio") or cli.get("usuario") or "Dueño"
        prefijo = f"💬 {negocio} (cliente {self.cliente_id}):\n"
        try:
            import urllib.request, urllib.parse
            data = urllib.parse.urlencode({"chat_id": chat, "text": prefijo + texto}).encode()
            req = urllib.request.Request(
                f"https://api.telegram.org/bot{tok}/sendMessage", data=data)
            resp = urllib.request.urlopen(req, timeout=15)
            j = json.loads(resp.read().decode("utf-8", "replace"))
            mid = j.get("result", {}).get("message_id")
            if mid:
                st = self._soporte_estado()
                st["sent_ids"].append(mid)
                self._soporte_guardar_estado(st)
        except Exception:
            pass

    def _soporte_iniciar_poll(self):
        # Un solo bucle de sondeo para toda la sesión.
        if getattr(self, "_soporte_poll_on", False):
            return
        self._soporte_poll_on = True
        self._soporte_poll_tick()

    def _soporte_poll_tick(self):
        tok, chat = self._soporte_tg_cfg()
        if tok and chat:
            threading.Thread(target=self._soporte_poll_once, daemon=True).start()
        try:
            self._soporte_render()   # refresca desde DB (respuestas del superadmin en la app)
        except Exception:
            pass
        try:
            self.root.after(6000, self._soporte_poll_tick)
        except Exception:
            pass

    def _soporte_poll_once(self):
        # Trae respuestas del equipo (mensajes que RESPONDEN a los nuestros en el grupo).
        tok, _chat = self._soporte_tg_cfg()
        if not tok:
            return
        st = self._soporte_estado()
        try:
            import urllib.request, urllib.parse
            q = urllib.parse.urlencode({"offset": st.get("offset", 0), "timeout": 0})
            resp = urllib.request.urlopen(
                f"https://api.telegram.org/bot{tok}/getUpdates?{q}", timeout=15)
            j = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception:
            return
        if not j.get("ok"):
            return
        nuevos = False
        sent = set(st.get("sent_ids", []))
        for upd in j.get("result", []):
            st["offset"] = upd.get("update_id", 0) + 1
            msg = upd.get("message") or {}
            reply = msg.get("reply_to_message") or {}
            if reply.get("message_id") in sent and msg.get("text"):
                crear_mensaje_soporte(self.cliente_id, "soporte", msg["text"])   # DB
                # Avisar al chat PRIVADO del dueño (además de guardarlo en la app,
                # por si no la tiene abierta en este momento).
                threading.Thread(target=self._alerta_tg_push,
                                 args=(f"💬 Respuesta de soporte:\n{msg['text']}",),
                                 daemon=True).start()
                nuevos = True
        self._soporte_guardar_estado(st)
        if nuevos:
            try:
                self.root.after(0, self._soporte_render)
            except Exception:
                pass

    def _config_soporte_tg(self):
        from tkinter import Toplevel, StringVar, messagebox
        T = self.T
        cfg = _cargar_config()
        win = Toplevel(self.root); win.title("Configurar soporte (Telegram)")
        win.configure(bg=T["panel"]); win.grab_set(); win.resizable(False, False)
        tk.Label(win, text="Bot de soporte — Telegram", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=8).pack(fill="x")
        tk.Label(win, text=("Pega el TOKEN del bot y el ID del grupo donde el equipo\n"
                            "recibe y responde los mensajes. Se guarda solo en este equipo."),
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena, justify="left").pack(anchor="w", padx=14, pady=8)
        v_tok = StringVar(value=cfg.get("soporte_tg_token", ""))
        v_chat = StringVar(value=cfg.get("soporte_tg_chat_id", ""))
        for lbl, var in [("Token del bot", v_tok), ("ID del grupo/chat", v_chat)]:
            row = tk.Frame(win, bg=T["panel"]); row.pack(fill="x", padx=14, pady=4)
            tk.Label(row, text=lbl, bg=T["panel"], fg=T["texto"], font=self.f_pequena,
                     width=16, anchor="w").pack(side="left")
            tk.Entry(row, textvariable=var, font=self.f_normal, relief="flat", width=34,
                     bg=T["suave"], fg=T["texto"], insertbackground=T["texto"]).pack(side="left", fill="x", expand=True, ipady=4)

        def _guardar():
            c = _cargar_config()
            c["soporte_tg_token"] = v_tok.get().strip()
            c["soporte_tg_chat_id"] = v_chat.get().strip()
            _guardar_config(c)
            win.destroy()
            self._ir_a("soporte")
        RoundedButton(win, text="💾  Guardar", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, pady=8, cursor="hand2", command=_guardar).pack(fill="x", padx=14, pady=(10, 6))
        RoundedButton(win, text="Cerrar", bg=T["suave"], fg=T["texto"],
                  font=self.f_normal, pady=6, cursor="hand2", command=win.destroy).pack(fill="x", padx=14, pady=(0, 12))

    # ── Configuración del negocio (comisiones, límites, pools) ────────────────
    def _vista_negocio(self):
        T = self.T
        self.lbl_titulo_vista.configure(text="Configuración")
        self.lbl_sub_vista.configure(text="Incentivo, límites y ajustes del negocio")

        # UN SOLO botón de guardar para toda la página. Antes cada tarjeta tenía el
        # suyo: había que pulsar cinco veces, era fácil perder los cambios de una
        # tarjeta al guardar otra, y al crecer una tarjeta su botón dejaba de caber.
        # Va con side="bottom" para que quede siempre visible por más que crezcan
        # las tarjetas de arriba.
        pie = tk.Frame(self._cont, bg=T["app"]); pie.pack(side="bottom", fill="x", pady=(10, 0))
        RoundedButton(pie, text="💾  GUARDAR TODA LA CONFIGURACIÓN", bg=COLOR_VERDE, fg="white",
                      relief="flat", bd=0, font=self.f_normal_bold, pady=10, cursor="hand2",
                      command=self._guardar_configuracion).pack(fill="x")

        cols = tk.Frame(self._cont, bg=T["app"]); cols.pack(fill="both", expand=True)
        cols.grid_columnconfigure(0, weight=1)
        cols.grid_columnconfigure(1, weight=1)
        cols.grid_rowconfigure(0, weight=1)
        colL = tk.Frame(cols, bg=T["app"]); colL.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        colR = tk.Frame(cols, bg=T["app"]); colR.grid(row=0, column=1, sticky="nsew")

        # ── Incentivo al jugador (configurable: cantidad FIJA por ticket o PORCENTAJE) ──
        _cfgn = _cargar_config()
        cfg_inc = _cfgn.get("incentivo", 0)
        ci = self._card(colL, "Incentivo al jugador", fill="x")
        self._incentivo_tipo = tk.StringVar(value=_cfgn.get("incentivo_tipo", "fijo"))
        self._incentivo_var = tk.StringVar(
            value=(str(cfg_inc).rstrip("0").rstrip(".") if cfg_inc else ""))
        rtipo = tk.Frame(ci, bg=T["panel"]); rtipo.pack(fill="x", pady=4)
        tk.Radiobutton(rtipo, text="Cantidad fija por ticket", variable=self._incentivo_tipo,
                       value="fijo", bg=T["panel"], fg=T["texto"], selectcolor=T["suave"],
                       activebackground=T["panel"], font=self.f_pequena, anchor="w").pack(side="left")
        tk.Radiobutton(rtipo, text="Porcentaje (%)", variable=self._incentivo_tipo, value="pct",
                       bg=T["panel"], fg=T["texto"], selectcolor=T["suave"], activebackground=T["panel"],
                       font=self.f_pequena, anchor="w").pack(side="left", padx=(10, 0))
        ri = tk.Frame(ci, bg=T["panel"]); ri.pack(fill="x", pady=4)
        tk.Label(ri, text="Valor", bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                 width=16, anchor="w").pack(side="left")
        tk.Entry(ri, textvariable=self._incentivo_var, font=self.f_normal, relief="flat",
                 bg=T["suave"], fg=T["texto"], insertbackground=T["texto"], width=12).pack(side="left", ipady=3)
        tk.Label(ci, text="Se suma al premio de cada ticket ganador.  Fija = cantidad exacta por "
                 "ticket (ej. 600).  Porcentaje = % del monto apostado.  0 = ninguno.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=300).pack(anchor="w", pady=(4, 0))

        # (Los topes de pool viven en «Hipódromos», no aquí — se sacaron de Configuración.)
        # "Mis locales" es una TARJETA como todas las demás: antes era un botón azul
        # suelto entre tarjetas y rompía la consistencia visual de la página.
        cloc = self._card(colL, "Mis locales", fill="x")
        tk.Label(cloc, text="Nombre, encargado, dirección y contacto de cada local. "
                 "Se abre en una ventana aparte porque cada local tiene su propia ficha.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=300).pack(anchor="w", pady=(0, 6))
        RoundedButton(cloc, text="🏢  Abrir mis locales", bg=COLOR_AZUL, fg="white", relief="flat",
                  bd=0, font=self.f_normal_bold, pady=7, cursor="hand2",
                  command=self._ventana_locales).pack(fill="x")

        # ── Ajustes del sistema (antes era una ventana aparte; sin moneda) ──
        _cfgs = _cargar_config()
        cs = self._card(colL, "Ajustes del sistema", fill="x")
        self._sys_horas = tk.StringVar(value=str(_cfgs.get("horas_cobro", 24)))
        self._sys_offline = tk.StringVar(value=str(_cfgs.get("offline_cierre_minutos", 5)))
        for lbl, var, ayuda in [
            ("Horas para cobrar un premio", self._sys_horas,
             "Pasado ese tiempo, un ticket premiado ya no se puede cobrar."),
            ("Minutos de cierre sin internet", self._sys_offline,
             "Si se cae la conexión, las carreras se cierran solas tras estos minutos (1–30).")]:
            r = tk.Frame(cs, bg=T["panel"]); r.pack(fill="x", pady=4)
            tk.Label(r, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=24, anchor="w").pack(side="left")
            tk.Entry(r, textvariable=var, font=self.f_normal, relief="flat", bg=T["suave"],
                     fg=T["texto"], insertbackground=T["texto"], width=8).pack(side="left", ipady=3)
            tk.Label(cs, text=ayuda, bg=T["panel"], fg=T["texto_sec"], font=self.f_mini,
                     justify="left", wraplength=300).pack(anchor="w", pady=(0, 2))

        # ── Impresora DE ESTE EQUIPO ──────────────────────────────────────────
        # Va en su propia tarjeta y no junto al resto a propósito: todo lo demás en
        # esta pantalla es del NEGOCIO (lo comparten todas las cajas), pero la
        # impresora es de la MÁQUINA — cada caja tiene la suya enchufada. Se elige
        # de una lista real en vez de escribir el nombre a mano.
        # El título va SIN emoji: es el único de esta pantalla que no lo necesita
        # y un glifo que la máquina no tenga deja el encabezado en blanco.
        ci_imp = self._card(colL, "Impresora de este equipo", fill="x")
        try:
            _impresoras = listar_impresoras_windows()
        except Exception:
            _impresoras = []
        try:
            _detectada = resolver_impresora()
        except Exception:
            _detectada = None
        self._sys_impresora = tk.StringVar(value=str(_cfgs.get("impresora_nombre", "") or ""))

        # La explicación se muestra SIEMPRE, haya impresoras o no. Antes vivía solo
        # dentro de la rama "hay impresoras": si la consulta a Windows fallaba, la
        # tarjeta quedaba sin una sola línea y parecía un recuadro vacío.
        tk.Label(ci_imp, text="Cada caja imprime con la impresora enchufada a SU computadora, "
                 "así que esto se configura equipo por equipo (no se comparte con tus locales).",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini,
                 justify="left", wraplength=300).pack(anchor="w", pady=(0, 6))

        if _impresoras:
            fila_i = tk.Frame(ci_imp, bg=T["panel"]); fila_i.pack(fill="x", pady=2)
            from tkinter import ttk as _ttk
            _ttk.Combobox(fila_i, textvariable=self._sys_impresora,
                          values=["(elegir automáticamente)"] + _impresoras,
                          state="readonly", font=self.f_pequena, width=34
                          ).pack(side="left", fill="x", expand=True)
            tk.Label(ci_imp,
                     text=(f"Ahora se está usando: {_detectada}" if _detectada
                           else "No se encontró ninguna impresora de tickets. El ticket saldrá en PDF."),
                     bg=T["panel"], fg=(COLOR_VERDE if _detectada else COLOR_AMBAR),
                     font=self.f_mini, justify="left", wraplength=300).pack(anchor="w", pady=(6, 0))
            tk.Label(ci_imp, text="En automático el programa elige sola una impresora de tickets "
                     "entre las instaladas en esta computadora.",
                     bg=T["panel"], fg=T["texto_sec"], font=self.f_mini,
                     justify="left", wraplength=300).pack(anchor="w", pady=(2, 0))
            RoundedButton(ci_imp, text="Imprimir una prueba", bg=T["suave"], fg=T["texto"],
                          font=self.f_pequena, pady=6, cursor="hand2",
                          command=self._probar_impresora).pack(fill="x", pady=(8, 0))
        else:
            tk.Label(ci_imp, text="Windows no está reportando impresoras instaladas en este equipo. "
                     "El ticket se intentará por USB directo y, si tampoco, saldrá en PDF.",
                     bg=T["panel"], fg=COLOR_AMBAR, font=self.f_mini,
                     justify="left", wraplength=300).pack(anchor="w", pady=(2, 0))

        # ── Límites de apuesta por ticket (mínimo y máximo) ──
        d = neg_get(self.cliente_id, "limite_apuesta", {}) or {}
        cl = self._card(colR, "Límites de apuesta por ticket", fill="x")
        self._lim_min = tk.StringVar(value=(_formato_miles(d.get("min", 0)) if d.get("min") else ""))
        self._lim_apuesta = tk.StringVar(value=(_formato_miles(d.get("default", 0)) if d.get("default") else ""))
        for lbl, var in [("Mínimo por ticket", self._lim_min), ("Máximo por ticket", self._lim_apuesta)]:
            r = tk.Frame(cl, bg=T["panel"]); r.pack(fill="x", pady=4)
            tk.Label(r, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=16, anchor="w").pack(side="left")
            ent = tk.Entry(r, textvariable=var, font=self.f_normal, relief="flat", bg=T["suave"],
                     fg=T["texto"], insertbackground=T["texto"], width=12)
            ent.pack(side="left", ipady=3)
            _wire_miles_vivo(var, ent)
        tk.Label(cl, text="0 o vacío = sin límite. El cajero no podrá emitir tickets fuera de este rango.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=300).pack(anchor="w", pady=(4, 0))

        # ── Suspensión automática si a una carrera le quedan pocos caballos ──
        # Muchas bancas no aceptan apuestas con campos muy chicos (2 caballos, por
        # ejemplo) porque es una desventaja matemática para el negocio. Un solo
        # valor para TODO el negocio (no por local): si una carrera ABIERTA queda
        # con ese número de caballos ACTIVOS o menos (descontando retirados, se
        # revisa en cada tick), se suspende sola para TODOS los locales y se
        # reembolsan sus tickets — mismo mecanismo que "Suspender" manual.
        _minc = neg_get(self.cliente_id, "min_caballos_suspender", 0) or 0
        cm = self._card(colR, "🐎 Suspensión automática por pocos caballos", fill="x")
        self._min_caballos = tk.StringVar(value=(str(int(_minc)) if _minc else ""))
        r = tk.Frame(cm, bg=T["panel"]); r.pack(fill="x", pady=4)
        tk.Label(r, text="Suspender si quedan (o menos)", bg=T["panel"], fg=T["texto_sec"],
                 font=self.f_pequena, width=24, anchor="w").pack(side="left")
        tk.Entry(r, textvariable=self._min_caballos, font=self.f_normal, relief="flat", bg=T["suave"],
                 fg=T["texto"], insertbackground=T["texto"], width=8).pack(side="left", ipady=3)
        tk.Label(cm, text="Si una carrera abierta se queda con este número de caballos activos o "
                 "menos (sin contar retiros), se suspende sola para TODOS tus locales y se "
                 "reembolsan sus tickets. 0 o vacío = desactivado.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=300).pack(anchor="w", pady=(4, 0))

        # ── Alertas / Notificaciones programables ──
        ca = self._card(colR, "🔔 Alertas que quieres recibir", fill="x")
        cfg_al = alertas_config(self.cliente_id)
        self._alerta_vars = {}
        for tipo, etq, tiene_umbral, ul, _ud in ALERTAS_CATALOGO:
            fila = tk.Frame(ca, bg=T["panel"]); fila.pack(fill="x", pady=3)
            on_var = tk.BooleanVar(value=cfg_al[tipo]["on"])
            # Auto-guarda al marcar/desmarcar (así la selección SÍ persiste entre sesiones
            # aunque el dueño no pulse "Guardar alertas").
            tk.Checkbutton(fila, text=etq, variable=on_var, bg=T["panel"], fg=T["texto"],
                           selectcolor=T["suave"], activebackground=T["panel"],
                           font=self.f_pequena, anchor="w",
                           command=self._autosave_alertas).pack(side="left")
            um_var = None
            if tiene_umbral:
                um_var = tk.StringVar(value=str(int(cfg_al[tipo]["umbral"])))
                ent_um = tk.Entry(fila, textvariable=um_var, font=self.f_pequena, relief="flat",
                         bg=T["suave"], fg=T["texto"], insertbackground=T["texto"], width=10)
                ent_um.pack(side="right", ipady=2)
                # Auto-guarda el umbral al salir del campo o pulsar Enter.
                ent_um.bind("<FocusOut>", lambda e: self._autosave_alertas())
                ent_um.bind("<Return>", lambda e: self._autosave_alertas())
                tk.Label(fila, text=ul, bg=T["panel"], fg=T["texto_sec"],
                         font=self.f_mini).pack(side="right", padx=(0, 6))
            self._alerta_vars[tipo] = (on_var, um_var)
        tk.Label(ca, text="Se guarda al marcar cada una. Llegan a la campana y a tu Telegram.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=300).pack(anchor="w", pady=(3, 0))
        _tg_ok = bool(neg_get(self.cliente_id, "alertas_tg_chat_id", None))
        RoundedButton(ca, text=("📱  Telegram conectado ✓ (reconectar)" if _tg_ok
                                else "📱  Conectar mi Telegram para alertas"),
                      bg=(T["suave"] if _tg_ok else COLOR_AZUL), fg=(T["texto"] if _tg_ok else "white"),
                      font=self.f_pequena, pady=7,
                      command=self._conectar_telegram_alertas).pack(fill="x", pady=(6, 0))

    def _recoger_alertas_cfg(self, strict=False, avisar=True):
        """Lee los checkboxes/umbrales actuales → dict {tipo:{on,umbral}}. En strict=True
        devuelve None si un umbral no es número; si no, ignora los inválidos (para
        auto-guardado). `avisar=False` no muestra el mensaje: lo usa el guardado de
        toda la página, que ya muestra UN error por su cuenta (si no, salían dos)."""
        from tkinter import messagebox
        cfg = {}
        for tipo, (on_var, um_var) in self._alerta_vars.items():
            d = {"on": bool(on_var.get())}
            if um_var is not None:
                s = (um_var.get() or "").strip().replace(".", "").replace(",", "")
                try:
                    d["umbral"] = float(s) if s else 0
                except Exception:
                    if strict:
                        if avisar:
                            messagebox.showerror("Alertas", "Los umbrales deben ser números.",
                                                 parent=self.root)
                        return None
                    d["umbral"] = 0
            cfg[tipo] = d
        return cfg

    def _autosave_alertas(self):
        """Persiste la selección de alertas al instante (al marcar una casilla o editar
        un umbral), sin mensajes ni recargar la vista."""
        cfg = self._recoger_alertas_cfg(strict=False)
        if cfg is not None:
            neg_set(self.cliente_id, "alertas_config", cfg)

    # ── Guardado de Configuración ────────────────────────────────────────────
    # Cada _aplicar_* valida y guarda SU tarjeta, y devuelve None si salió bien o
    # (título, texto) si hay un error que mostrarle al dueño. El botón único de la
    # página los corre en orden y se detiene en el primer problema.
    def _guardar_configuracion(self):
        """Guarda TODA la página de Configuración de una sola vez."""
        from tkinter import messagebox
        for aplicar in (self._aplicar_incentivo, self._aplicar_sistema,
                        self._aplicar_limites, self._aplicar_min_caballos,
                        self._aplicar_alertas):
            error = aplicar()
            if error:
                messagebox.showerror(error[0], error[1], parent=self.root)
                return
        messagebox.showinfo("Guardado", "Configuración guardada.", parent=self.root)
        self._ir_a("negocio")

    def _aplicar_alertas(self):
        cfg = self._recoger_alertas_cfg(strict=True, avisar=False)
        if cfg is None:
            return ("Alertas", "Revisa los umbrales: deben ser números.")
        neg_set(self.cliente_id, "alertas_config", cfg)
        self._notificar_accion("Configuración de alertas actualizada")
        return None

    def _conectar_telegram_alertas(self):
        """Auto-servicio: el dueño pulsa START en el bot y capturamos su chat_id solo
        (deep-link con su cliente_id). Usa el bot de soporte que el proveedor ya activó."""
        from tkinter import messagebox
        import urllib.request, json as _json
        T = self.T
        tok, _chat = self._soporte_tg_cfg()
        if not tok:
            messagebox.showinfo("Telegram",
                "Aún no hay un bot de Telegram activo. Tu proveedor lo activa una vez y luego "
                "cada dueño conecta su chat desde aquí.", parent=self.root)
            return
        try:
            r = urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getMe", timeout=10)
            username = ((_json.loads(r.read().decode("utf-8", "replace")).get("result") or {})
                        .get("username", ""))
        except Exception:
            username = ""
        token_pl = f"alert{self.cliente_id}"
        link = f"https://t.me/{username}?start={token_pl}" if username else ""

        win = tk.Toplevel(self.root); win.title("Conectar Telegram")
        win.configure(bg=T["app"]); win.geometry("540x320"); win.grab_set(); win.resizable(False, False)
        tk.Label(win, text="📱 Conectar tu Telegram", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=10).pack(fill="x")
        tk.Label(win, text="1) Abre este enlace en tu teléfono (o busca el bot en Telegram).\n"
                 "2) Pulsa START.\n3) Vuelve aquí y toca «Ya pulsé Start».",
                 bg=T["app"], fg=T["texto"], font=self.f_normal, justify="left"
                 ).pack(anchor="w", padx=16, pady=(10, 6))
        ent = tk.Entry(win, font=self.f_pequena, relief="flat", bg=T["suave"], fg=T["texto"])
        ent.insert(0, link or "Pídele a tu proveedor el nombre del bot")
        ent.configure(state="readonly"); ent.pack(fill="x", padx=16, pady=4, ipady=5)
        est = tk.Label(win, text="", bg=T["app"], fg=T["texto_sec"], font=self.f_pequena)
        est.pack(anchor="w", padx=16, pady=(4, 0))

        def _capturar():
            est.configure(text="Buscando tu mensaje…", fg=T["texto_sec"]); win.update_idletasks()
            try:
                r = urllib.request.urlopen(
                    f"https://api.telegram.org/bot{tok}/getUpdates?timeout=0", timeout=15)
                j = _json.loads(r.read().decode("utf-8", "replace"))
            except Exception:
                est.configure(text="No pude consultar Telegram. Revisa tu internet.", fg=COLOR_ROJO)
                return
            chat_id = None
            for upd in reversed(j.get("result", [])):
                msg = upd.get("message") or {}
                if str(msg.get("text", "")).startswith("/start") and token_pl in str(msg.get("text", "")):
                    chat_id = (msg.get("chat") or {}).get("id")
                    if chat_id:
                        break
            if not chat_id:
                est.configure(text="Aún no te encuentro. Pulsa START en el bot y reintenta.",
                              fg=COLOR_AMBAR)
                return
            neg_set(self.cliente_id, "alertas_tg_chat_id", str(chat_id))
            est.configure(text="¡Conectado! Te enviamos un mensaje de prueba.", fg=COLOR_VERDE)
            threading.Thread(target=self._alerta_tg_push,
                             args=("✅ Telegram conectado para tus alertas de StableTrack.",),
                             daemon=True).start()

        RoundedButton(win, text="✅ Ya pulsé Start", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, pady=8, cursor="hand2", command=_capturar
                  ).pack(fill="x", padx=16, pady=(12, 6))
        RoundedButton(win, text="Cerrar", bg=T["suave"], fg=T["texto"],
                  font=self.f_pequena, pady=6, cursor="hand2",
                  command=lambda: (win.destroy(), self._ir_a("negocio"))).pack(fill="x", padx=16, pady=(0, 12))

    def _guardar_limite_apuesta(self):
        from tkinter import messagebox
        s = (self._lim_apuesta.get() or "").strip().replace(".", "").replace(",", "")
        try:
            val = float(s) if s else 0
        except Exception:
            messagebox.showerror("Límite", "El valor debe ser un número.", parent=self.root); return
        d = neg_get(self.cliente_id, "limite_apuesta", {}) or {}
        d["default"] = val
        neg_set(self.cliente_id, "limite_apuesta", d)
        self._notificar_accion("Límite de apuesta actualizado", formato_monto(val))
        messagebox.showinfo("Guardado", "Límite de apuesta actualizado.", parent=self.root)
        self._ir_a("negocio")

    def _aplicar_limites(self):
        d = neg_get(self.cliente_id, "limite_apuesta", {}) or {}
        for key, var in [("min", self._lim_min), ("default", self._lim_apuesta)]:
            s = (var.get() or "").strip().replace(".", "").replace(",", "")
            try:
                d[key] = float(s) if s else 0
            except Exception:
                return ("Límites", "Los límites deben ser números.")
        if d.get("min") and d.get("default") and d["min"] > d["default"]:
            return ("Límites", "El mínimo no puede ser mayor que el máximo.")
        neg_set(self.cliente_id, "limite_apuesta", d)
        self._notificar_accion("Límites de apuesta actualizados",
                               f"mínimo {formato_monto(d.get('min', 0))} · máximo {formato_monto(d.get('default', 0))}")
        return None

    def _aplicar_min_caballos(self):
        s = (self._min_caballos.get() or "").strip()
        try:
            val = int(s) if s else 0
        except Exception:
            return ("Suspensión automática", "El valor debe ser un número entero.")
        if val < 0:
            return ("Suspensión automática", "El valor no puede ser negativo.")
        neg_set(self.cliente_id, "min_caballos_suspender", val)
        self._notificar_accion("Suspensión automática por pocos caballos actualizada",
                               f"{val} caballo(s) o menos" if val > 0 else "desactivada")
        return None

    # ── Gestión de locales (ver lista + editar nombre/encargado/contacto) ────────
    def _ventana_locales(self):
        T = self.T
        win = tk.Toplevel(self.root); win.title("Mis locales")
        win.configure(bg=T["app"]); win.geometry("840x600"); win.grab_set()
        _maximizar_ventana(win)
        tk.Label(win, text="Mis locales", bg=T["app"], fg=T["texto"],
                 font=self.f_subtitulo).pack(anchor="w", padx=22, pady=(16, 2))
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {}) or {}
        pct = cli.get("porcentaje", 0) or 0
        tk.Label(win, text=f"Le pagas a StableTrack el {pct:.2f}% de lo apostado (ese % lo fija tu "
                 "proveedor). Aquí puedes cambiar el nombre y los datos de cada local.",
                 bg=T["app"], fg=T["texto_sec"], font=self.f_pequena, justify="left",
                 wraplength=780).pack(anchor="w", padx=22, pady=(0, 8))
        cont = tk.Frame(win, bg=T["app"]); cont.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        cv = tk.Canvas(cont, bg=T["app"], highlightthickness=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        lista = tk.Frame(cv, bg=T["app"]); _wid = cv.create_window((0, 0), window=lista, anchor="nw")
        lista.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))

        def _pintar():
            for w in lista.winfo_children():
                w.destroy()
            locs = listar_locales(self.cliente_id)
            if not locs:
                tk.Label(lista, text="Aún no tienes locales.", bg=T["app"], fg=T["texto_sec"],
                         font=self.f_normal).pack(anchor="w", padx=8, pady=10)
                return
            for l in locs:
                card = RoundedFrame(lista, radius=12, bg=T["panel"], bordecolor=T["borde"],
                                    app_bg=T["app"], padx=14, pady=12)
                card.pack(fill="x", pady=6, padx=6)
                head = tk.Frame(card.inner, bg=T["panel"]); head.pack(fill="x")
                tk.Frame(head, bg=COLOR_AMBAR, width=4, height=20).pack(side="left", padx=(0, 8))
                tk.Label(head, text=l.get("nombre") or "(sin nombre)", bg=T["panel"], fg=COLOR_AZUL,
                         font=self.f_subtitulo, anchor="w").pack(side="left")
                RoundedButton(head, text="✏ Editar", bg=COLOR_AZUL, fg="white",
                          font=self.f_pequena, padx=12, pady=4, cursor="hand2", app_bg=T["panel"],
                          command=lambda lid=l["id"]: self._editar_local(lid, _pintar)).pack(side="right")
                direccion = " · ".join([x for x in (l.get("direccion"), l.get("ciudad"),
                                                    l.get("pais")) if x]) or "—"
                filas = [("Cajeros", str(contar_cajeros_local(l["id"]))),
                         ("Encargado", l.get("encargado") or "—"),
                         ("Dirección", direccion),
                         ("Teléfono", l.get("telefono") or "—"),
                         ("Email", l.get("email") or "—"),
                         ("Límite de cajas", str(l.get("limite_cajeros") or "—")),
                         ("% que pagas a StableTrack", f"{pct:.2f}%")]
                for k, v in filas:
                    r = tk.Frame(card.inner, bg=T["panel"]); r.pack(fill="x", pady=1)
                    tk.Label(r, text=k + ":", bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                             width=22, anchor="w").pack(side="left")
                    tk.Label(r, text=v, bg=T["panel"], fg=T["texto"], font=self.f_pequena,
                             anchor="w", justify="left", wraplength=560).pack(side="left")
        _pintar()
        RoundedButton(win, text="Cerrar", bg=T["suave"], fg=T["texto"],
                  font=self.f_normal_bold, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=22, pady=(4, 14))

    def _editar_local(self, lid, on_save=None):
        from tkinter import messagebox
        T = self.T
        l = next((x for x in listar_locales(self.cliente_id) if x["id"] == lid), None)
        if not l:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Editar local")
        dlg.configure(bg=T["panel"]); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="Editar local", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg=T["panel"], padx=22, pady=12); frm.pack()
        campos = [("Nombre", "nombre"), ("Encargado", "encargado"), ("Dirección", "direccion"),
                  ("Ciudad", "ciudad"), ("País", "pais"), ("Teléfono", "telefono"),
                  ("Email", "email"), ("Límite de cajas", "limite_cajeros")]
        vs = {}
        for i, (lbl, key) in enumerate(campos):
            tk.Label(frm, text=lbl + ":", bg=T["panel"], fg=T["texto_sec"], font=self.f_normal,
                     anchor="e", width=14).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
            var = tk.StringVar(value=str(l.get(key, "") or "")); vs[key] = var
            tk.Entry(frm, textvariable=var, font=self.f_normal, width=28, bg=T["suave"],
                     fg=T["texto"], insertbackground=T["texto"], relief="flat").grid(
                     row=i, column=1, sticky="w", pady=4, ipady=3)
        def _guardar():
            if not vs["nombre"].get().strip():
                messagebox.showerror("Local", "El nombre no puede quedar vacío.", parent=dlg); return
            upd = {k: var.get().strip() for k, var in vs.items() if k != "limite_cajeros"}
            try: upd["limite_cajeros"] = int(vs["limite_cajeros"].get() or 3)
            except Exception: pass
            actualizar_local(lid, **upd)
            self._notificar_accion("Local editado", upd.get("nombre", l.get("nombre", "")))
            dlg.destroy()
            if on_save:
                try: on_save()
                except Exception: pass
            self._refrescar_sidebar_locales()   # por si cambió el nombre
            messagebox.showinfo("Guardado", "Local actualizado.", parent=self.root)
        RoundedButton(dlg, text="💾 Guardar", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=22, pady=(8, 6))
        RoundedButton(dlg, text="Cancelar", bg=T["suave"], fg=T["texto"],
                  font=self.f_pequena, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=22, pady=(0, 14))

    # ── Alertas: bandeja + motor de detección ────────────────────────────────
    def _vista_alertas(self):
        T = self.T
        self.lbl_titulo_vista.configure(text="Alertas")
        self.lbl_sub_vista.configure(text="Avisos del negocio · configúralas en Configuración")
        marcar_alertas_leidas(self.cliente_id)   # al abrir, quedan leídas
        self._actualizar_badge_alertas()
        card = self._card(self._cont, None, fill="both", expand=True)
        top = tk.Frame(card, bg=T["panel"]); top.pack(fill="x", pady=(0, 6))
        RoundedButton(top, text="⚙ Configurar alertas", bg=T["suave"], fg=T["texto"],
                      font=self.f_pequena, padx=10, pady=5,
                      command=lambda: self._ir_a("negocio")).pack(side="right")
        alertas = listar_alertas(self.cliente_id)
        if not alertas:
            tk.Label(card, text="Sin alertas por ahora. Actívalas en Configuración → «Alertas que "
                     "quieres recibir».", bg=T["panel"], fg=T["texto_sec"], font=self.f_normal,
                     wraplength=600, justify="left").pack(anchor="w", pady=12)
            return
        cont = tk.Frame(card, bg=T["panel"]); cont.pack(fill="both", expand=True)
        cv = tk.Canvas(cont, bg=T["panel"], highlightthickness=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        lista = tk.Frame(cv, bg=T["panel"]); _wid = cv.create_window((0, 0), window=lista, anchor="nw")
        lista.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))
        for a in alertas:
            row = RoundedFrame(lista, radius=12, bg=T["panel"], bordecolor=T["borde"],
                               app_bg=T["panel"], padx=14, pady=10)
            row.pack(fill="x", pady=5, padx=4)
            tk.Label(row.inner, text=a.get("titulo", ""), bg=T["panel"], fg=T["texto"],
                     font=self.f_normal_bold, anchor="w").pack(anchor="w")
            tk.Label(row.inner, text=a.get("detalle", ""), bg=T["panel"], fg=T["texto_sec"],
                     font=self.f_pequena, anchor="w", justify="left", wraplength=760).pack(anchor="w")
            tk.Label(row.inner, text=a.get("fecha", ""), bg=T["panel"], fg="#64748B",
                     font=self.f_mini, anchor="w").pack(anchor="w", pady=(2, 0))

    def _chequear_alertas(self):
        """Evalúa las alertas ACTIVAS contra los datos actuales y dispara las que
        correspondan (guarda + Telegram). De-dup por día vía referencia. Corre en el
        tick del dueño (barato: sobre self.tickets ya cargados)."""
        try:
            cfg = alertas_config(self.cliente_id)
        except Exception:
            return
        if not any(v["on"] for v in cfg.values()):
            return
        cid = self.cliente_id
        tks = [t for t in getattr(self, "tickets", []) if not t.get("anulado")]
        nuevas = []

        # 1) Ticket muy grande
        if cfg["ticket_grande"]["on"]:
            u = cfg["ticket_grande"]["umbral"]
            for t in tks:
                monto = t.get("monto", 0) or 0
                if u > 0 and monto >= u:
                    a = crear_alerta(cid, "ticket_grande", "🎫 Ticket muy grande",
                        f"Ticket {t.get('codigo','')} por {formato_monto(monto)} "
                        f"({t.get('carrera','')}).", referencia=str(t.get("codigo") or t.get("id")))
                    if a: nuevas.append(("🎫 Ticket muy grande",
                        f"Ticket {t.get('codigo','')} por {formato_monto(monto)}."))

        # 2) Volumen inusual en una carrera
        if cfg["volumen_carrera"]["on"]:
            u = cfg["volumen_carrera"]["umbral"]
            por_car = {}
            for t in tks:
                k = t.get("carrera", "") or t.get("carrera_id", "")
                por_car[k] = por_car.get(k, 0) + (t.get("monto", 0) or 0)
            for car, total in por_car.items():
                if u > 0 and car and total >= u:
                    a = crear_alerta(cid, "volumen_carrera", "📈 Volumen inusual en una carrera",
                        f"{car}: {formato_monto(total)} apostados.", referencia=str(car))
                    if a: nuevas.append(("📈 Volumen inusual",
                        f"{car}: {formato_monto(total)} apostados."))

        # 3) Deuda por cobrar alta (una vez al día)
        if cfg["deuda_alta"]["on"]:
            u = cfg["deuda_alta"]["umbral"]
            try:
                deuda = calcular_deuda_cliente(cid)
            except Exception:
                deuda = 0
            if u > 0 and deuda >= u:
                hoy = datetime.now().strftime("%Y-%m-%d")
                a = crear_alerta(cid, "deuda_alta", "⚠ Deuda por cobrar alta",
                    f"Tu deuda de comisión es {formato_monto(deuda)}.", referencia=hoy)
                if a: nuevas.append(("⚠ Deuda alta",
                    f"Tu deuda de comisión es {formato_monto(deuda)}."))

        # 4) Cajero con muchas anulaciones (hoy) — usa la lista COMPLETA (incl. anulados)
        if cfg["cajero_anulaciones"]["on"]:
            u = cfg["cajero_anulaciones"]["umbral"]
            hoy = datetime.now().strftime("%Y-%m-%d")
            por_caj = {}
            for t in getattr(self, "tickets", []):
                if t.get("anulado") and str(t.get("fecha", "")).startswith(hoy):
                    k = t.get("cajero_nombre") or t.get("caja_id") or "?"
                    por_caj[k] = por_caj.get(k, 0) + 1
            for caj, ncaj in por_caj.items():
                if u > 0 and ncaj >= u:
                    a = crear_alerta(cid, "cajero_anulaciones", "🚫 Cajero con muchas anulaciones",
                        f"{caj} lleva {ncaj} anulaciones hoy.", referencia=f"{caj}|{hoy}")
                    if a: nuevas.append(("🚫 Muchas anulaciones", f"{caj}: {ncaj} anulaciones hoy."))

        # (Se quitó la alerta "5) Caída de datos" por cliente: TVG/daemon caído
        # ahora SOLO se avisa al superadmin — ver _chequear_caidas_fuentes.)

        if nuevas:
            self._actualizar_badge_alertas()
            for titulo, det in nuevas:
                threading.Thread(target=self._alerta_tg_push,
                                 args=(f"{titulo}\n{det}",), daemon=True).start()

    def _alerta_tg_push(self, texto):
        """Empuja una alerta al Telegram DEL DUEÑO. Si no lo conectó, no se manda a
        ningún lado: se queda en su app. Antes caía al chat del equipo como respaldo,
        y eso volcaba la operación diaria del cliente en el chat del proveedor."""
        _alerta_tg_push(self.cliente_id, texto)

    def _vigilar_desalojo_dueno(self):
        """El código del cliente permite N equipos a la vez. Si alguien activa la
        cuenta en otro y a este le toca salir, se cierra explicando por qué en vez
        de quedarse abierto como si nada."""
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        motivo = None
        try:
            motivo = consultar_desalojo(self.cliente_id, _LOGIN_EQUIPO)
        except Exception:
            motivo = None
        if motivo:
            from tkinter import messagebox
            messagebox.showwarning("Sesión cerrada", motivo, parent=self.root)
            try:
                for w in self.root.winfo_children():
                    w.destroy()
                self.root.withdraw()
                nuevo = _pantalla_login(self.root)
                if nuevo is None:
                    self.root.destroy()
                    raise SystemExit
                self.root.deiconify()
                _lanzar_por_rol(self.root, nuevo)
            except SystemExit:
                raise
            except Exception:
                self.root.destroy()
            return
        self.root.after(15_000, self._vigilar_desalojo_dueno)

    def _aplicar_incentivo(self):
        s = (self._incentivo_var.get() or "").strip().replace(".", "").replace(",", "")
        try:
            val = float(s) if s else 0
        except Exception:
            return ("Incentivo", "El valor debe ser un número.")
        tipo = self._incentivo_tipo.get() if hasattr(self, "_incentivo_tipo") else "fijo"
        cfg = _cargar_config()
        cfg["incentivo"] = val
        cfg["incentivo_tipo"] = tipo
        _guardar_config(cfg); self.config_app = cfg
        self._notificar_accion("Incentivo actualizado", f"{tipo}: {val:g}")
        return None

    def _guardar_comision_cajeros(self):
        from tkinter import messagebox
        cod = {"Def": "", "%": "pct", "x1000": "mil"}
        nuevo = {}
        for login, (v_tipo, v_val) in self._com_caj_vars.items():
            tipo = cod.get(v_tipo.get(), "")
            if not tipo:
                continue  # usa el default
            try:
                valor = float((v_val.get() or "0").replace(",", "."))
            except Exception:
                messagebox.showerror("Comisión", f"Valor inválido para {login}.", parent=self.root); return
            nuevo[login] = {"tipo": tipo, "valor": valor}
        neg_set(self.cliente_id, "comision_cajeros", nuevo)
        self._notificar_accion("Comisión por cajero actualizada", f"{len(nuevo)} cajero(s) con ajuste propio")
        messagebox.showinfo("Guardado", "Ajustes por cajero actualizados.", parent=self.root)
        self._ir_a("cajeros", self.local_seleccionado)

    # ── Monitor de exposición y topes de pool por hipódromo ───────────────────
    def _exposicion_hipodromos(self):
        """Por cada hipódromo PERMITIDO (aunque no tenga apuestas): apostado, posible
        pago (peor caso), posible pérdida, su tope, y la lista de carreras ABIERTAS con
        su apostado y tope por carrera. Así el dueño puede fijar topes proactivamente y
        por carrera específica, no solo por hipódromo.

        Solo cuenta carreras del día de HOY (las que están cargadas en HIPODROMOS,
        emparejadas por db_carrera_id). Antes se sumaba por NOMBRE de hipódromo sin
        mirar la fecha: un ticket GANADOR de hace días que el cliente nunca fue a
        cobrar seguía sumando como "exposición de hoy" para cualquier hipódromo que
        se llamara igual (p.ej. Mountaineer corre casi todos los días)."""
        topes = neg_get(self.cliente_id, "pool_limite", {}) or {}
        topes_car = neg_get(self.cliente_id, "pool_limite_carrera", {}) or {}
        dbid_a_hip = {}
        for h in HIPODROMOS:
            nombre_h = h.get("nombre", "")
            for c in h.get("carreras", []):
                dbid = c.get("db_carrera_id")
                if dbid is not None:
                    dbid_a_hip[dbid] = nombre_h
        ap_hip, ex_hip, ap_car = {}, {}, {}
        for t in self.tickets:
            if t.get("cliente_id", 1) != self.cliente_id:
                continue
            if t.get("anulado") or t.get("cobrado"):
                continue
            if t.get("resultado", "pendiente") not in ("pendiente", "ganador"):
                continue
            dbid = t.get("db_carrera_id")
            hip = dbid_a_hip.get(dbid) if dbid is not None else None
            if hip is None:
                continue   # carrera de otro día (ya no está en HIPODROMOS de hoy)
            ap_hip[hip] = ap_hip.get(hip, 0.0) + (t.get("monto", 0) or 0)
            ex_hip[hip] = ex_hip.get(hip, 0.0) + (t.get("premio", 0) or 0)
            ap_car[dbid] = ap_car.get(dbid, 0.0) + (t.get("monto", 0) or 0)
        _perm = _cargar_config().get("hipodromos_permitidos") or None
        _perm_set = set(_perm) if _perm else None
        out = []
        for h in HIPODROMOS:
            if _perm_set is not None and h.get("codigo") not in _perm_set:
                continue
            nombre = h.get("nombre", "")
            ap = ap_hip.get(nombre, 0.0); ex = ex_hip.get(nombre, 0.0)
            carreras = []
            for c in h.get("carreras", []):
                if estado_carrera(c) != "open":
                    continue
                num = c.get("numero")
                dbid = c.get("db_carrera_id")
                carreras.append({
                    "numero": num,
                    "apostado": ap_car.get(dbid, 0.0) if dbid is not None else 0.0,
                    "tope": float(topes_car.get(f"{nombre}|{num}", 0) or 0)})
            out.append({"nombre": nombre, "apostado": ap, "exposicion": ex,
                        "posible_perdida": max(0.0, ex - ap),
                        "tope": float(topes.get(nombre, 0) or 0),
                        "carreras": sorted(carreras, key=lambda x: x["numero"] or 0)})
        # Primero los que tienen exposición; luego alfabético.
        out.sort(key=lambda x: (-x["exposicion"], x["nombre"]))
        return out

    def _panel_topes_pool(self, win):
        """Panel 'Topes de pool y exposición' DENTRO de la ventana de Hipódromos
        (overlay sobre la misma Toplevel — mismo patrón que _aplicar_cajero — sin
        cerrarla ni saltar al panel principal)."""
        T = self.T
        self._tope_vars = {}; self._tope_car_vars = {}
        self._topes_pool_win = win
        sw = tk.Frame(win, bg=T["app"])
        sw.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._topes_pool_sw = sw

        tk.Label(sw, text="📊 Topes de pool y exposición", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=10).pack(fill="x")
        tk.Label(sw, text="Límite por hipódromo Y por carrera · define hasta cuánto aceptar",
                 bg=T["app"], fg=T["texto_sec"], font=self.f_pequena
                 ).pack(fill="x", padx=14, pady=(6, 0))
        back = tk.Frame(sw, bg=T["app"]); back.pack(fill="x", padx=14, pady=(6, 4))
        RoundedButton(back, text="←  Volver a Hipódromos", bg=T["suave"], fg=T["texto"],
                  font=self.f_pequena, padx=12, pady=5, cursor="hand2", app_bg=T["app"],
                  command=sw.destroy).pack(side="left")
        # Barra inferior fija (ayuda + guardar), luego el área scrolleable ocupa el resto.
        bottom = tk.Frame(sw, bg=T["app"]); bottom.pack(side="bottom", fill="x", padx=14, pady=(6, 10))
        tk.Label(bottom, text="«Tope» = máximo a aceptar (0 o vacío = sin tope). Puedes fijarlo por "
                 "HIPÓDROMO (arriba de cada tarjeta) o por CARRERA específica. Al llegar al tope, el "
                 "cajero deja de recibir de ese hipódromo o carrera.",
                 bg=T["app"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=680).pack(anchor="w", pady=(0, 6))
        RoundedButton(bottom, text="💾  Guardar topes", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, pady=8, cursor="hand2", app_bg=T["app"],
                  command=self._guardar_topes).pack(fill="x")

        # ── Buscador de hipódromo ──
        busc = tk.Frame(sw, bg=T["suave"], highlightbackground=T["borde"], highlightthickness=1)
        busc.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(busc, text="🔍", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left", padx=(10, 4), pady=6)
        v_busq = tk.StringVar()
        tk.Entry(busc, textvariable=v_busq, relief="flat", bg=T["suave"], fg=T["texto"],
                 insertbackground=T["texto"], font=self.f_normal
                 ).pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 12))

        card = self._card(sw, None, fill="both", expand=True, padx=14)
        cv = tk.Canvas(card, bg=T["panel"], highlightthickness=0)
        sb = tk.Scrollbar(card, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        lista = tk.Frame(cv, bg=T["panel"]); _wid = cv.create_window((0, 0), window=lista, anchor="nw")
        lista.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))

        def _render_hip_tope(d):
            hc = RoundedFrame(lista, radius=12, bg=T["suave"], bordecolor=T["borde"],
                              app_bg=T["panel"], padx=12, pady=10)
            hc.pack(fill="x", pady=6, padx=6)
            head = tk.Frame(hc.inner, bg=T["suave"]); head.pack(fill="x")
            tk.Frame(head, bg=COLOR_AZUL, width=4, height=20).pack(side="left", padx=(0, 8))
            tk.Label(head, text=d["nombre"], bg=T["suave"], fg=COLOR_AZUL,
                     font=self.f_normal_bold, anchor="w").pack(side="left")
            tk.Label(head, text="Tope hipódromo:", bg=T["suave"], fg=T["texto_sec"],
                     font=self.f_mini).pack(side="left", padx=(14, 4))
            vh = tk.StringVar(value=(_formato_miles(d["tope"]) if d["tope"] else ""))
            ent_h = tk.Entry(head, textvariable=vh, font=self.f_pequena, relief="flat", bg=T["panel"],
                     fg=T["texto"], insertbackground=T["texto"], width=12)
            ent_h.pack(side="left")
            _wire_miles_vivo(vh, ent_h)
            self._tope_vars[d["nombre"]] = vh
            perd = d["posible_perdida"]
            tk.Label(hc.inner, text=f"Apostado {formato_monto(d['apostado'])}   ·   "
                     f"Posible pago {formato_monto(d['exposicion'])}   ·   "
                     f"Posible pérdida {formato_monto(perd)}",
                     bg=T["suave"], fg=(COLOR_ROJO if perd > 0 else T["texto_sec"]),
                     font=self.f_mini, anchor="w").pack(anchor="w", pady=(3, 5))
            if d["carreras"]:
                for c in d["carreras"]:
                    fila = tk.Frame(hc.inner, bg=T["panel"]); fila.pack(fill="x", pady=1, ipady=2)
                    tk.Label(fila, text=f"Carrera {c['numero']}", bg=T["panel"], fg=T["texto"],
                             font=self.f_pequena, width=12, anchor="w").pack(side="left", padx=(8, 0))
                    tk.Label(fila, text=f"apostado {formato_monto(c['apostado'])}", bg=T["panel"],
                             fg=T["texto_sec"], font=self.f_mini, width=20, anchor="w").pack(side="left")
                    tk.Label(fila, text="Tope:", bg=T["panel"], fg=T["texto_sec"],
                             font=self.f_mini).pack(side="left", padx=(6, 2))
                    vc = tk.StringVar(value=(_formato_miles(c["tope"]) if c["tope"] else ""))
                    ent_c = tk.Entry(fila, textvariable=vc, font=self.f_pequena, relief="flat", bg=T["suave"],
                             fg=T["texto"], insertbackground=T["texto"], width=10)
                    ent_c.pack(side="left")
                    _wire_miles_vivo(vc, ent_c)
                    self._tope_car_vars[f"{d['nombre']}|{c['numero']}"] = vc
            else:
                tk.Label(hc.inner, text="(sin carreras abiertas ahora)", bg=T["suave"],
                         fg=T["texto_sec"], font=self.f_mini).pack(anchor="w", padx=8)

        datos_todos = self._exposicion_hipodromos()

        def _pintar(*_a):
            # Cancela un render por lotes previo (p.ej. al teclear en el buscador).
            job = getattr(self, "_exp_render_job", None)
            if job:
                try: self.root.after_cancel(job)
                except Exception: pass
            self._exp_render_job = None
            for w in lista.winfo_children():
                w.destroy()
            q = v_busq.get().strip().lower()
            datos = [d for d in datos_todos if q in d["nombre"].lower()] if q else datos_todos
            if not datos_todos:
                tk.Label(lista, text="No tienes hipódromos permitidos configurados. Actívalos en "
                         "«Hipódromos».", bg=T["panel"], fg=T["texto_sec"], font=self.f_normal,
                         wraplength=600, justify="left").pack(anchor="w", pady=12, padx=8)
                return
            if not datos:
                tk.Label(lista, text="Sin resultados para la búsqueda.", bg=T["panel"],
                         fg=T["texto_sec"], font=self.f_normal).pack(anchor="w", pady=12, padx=8)
                return
            # Render POR LOTES: la vista aparece al instante y se llena sin congelarse.
            _cola = list(datos)
            def _lote():
                self._exp_render_job = None
                for _ in range(3):
                    if not _cola:
                        return
                    d = _cola.pop(0)
                    try:
                        _render_hip_tope(d)
                    except tk.TclError:
                        return          # el dueño navegó a otra vista
                if _cola:
                    self._exp_render_job = self.root.after(1, _lote)
            _lote()

        v_busq.trace_add("write", _pintar)
        _pintar()

    def _guardar_topes(self):
        from tkinter import messagebox
        def _num(v):
            s = (v.get() or "").strip().replace(".", "").replace(",", "")
            try: return float(s) if s else 0
            except Exception: return 0
        topes = neg_get(self.cliente_id, "pool_limite", {}) or {}
        for nombre, v in self._tope_vars.items():
            val = _num(v)
            if val > 0: topes[nombre] = val
            else: topes.pop(nombre, None)
        topes_car = neg_get(self.cliente_id, "pool_limite_carrera", {}) or {}
        for clave, v in self._tope_car_vars.items():
            val = _num(v)
            if val > 0: topes_car[clave] = val
            else: topes_car.pop(clave, None)
        neg_set(self.cliente_id, "pool_limite", topes)
        neg_set(self.cliente_id, "pool_limite_carrera", topes_car)
        self._notificar_accion("Topes de pool actualizados",
                               f"{len(topes)} hipódromo(s) · {len(topes_car)} carrera(s)")
        win = self._topes_pool_win
        messagebox.showinfo("Guardado", "Topes actualizados.", parent=win)
        try: self._topes_pool_sw.destroy()
        except Exception: pass
        self._panel_topes_pool(win)

    # Nota: el control de dispositivos por cajero es responsabilidad EXCLUSIVA del
    # superadmin (se gestiona desde su perfil). El dueño no lo controla.

    def _panel_kpis(self, parent):
        T = self.T
        grid = tk.Frame(parent, bg=T["app"]); grid.pack(fill="x")
        for c in range(4):
            grid.columnconfigure(c, weight=1)
        specs = [
            ("tickets", "Tickets", "0", COLOR_AZUL, "#EFF6FF"),
            ("apostado", "Apostado", "$0", "#4B5563", "#F9FAFB"),
            ("pagado", "Pagado", "$0", COLOR_ROJO, "#FEF2F2"),
            ("utilidad", "Utilidad", "$0", COLOR_VERDE, "#ECFDF5"),
        ]
        for i, (key, lbl, val, color, bg) in enumerate(specs):
            # Altura FIJA y compacta: RoundedFrame es un Canvas y no se ajusta a su
            # contenido, así que sin esto tomaba una altura por defecto enorme.
            card = RoundedFrame(grid, radius=10, bg=bg, bordecolor=T["borde"],
                                app_bg=T["app"], padx=14, pady=9, height=74)
            card.grid(row=0, column=i, padx=(0 if i == 0 else 5, 0), sticky="ew")
            card.grid_propagate(False)
            tk.Label(card.inner, text=lbl, bg=bg, fg="#6B7280",
                     font=self.f_pequena).pack(anchor="w")
            lv = tk.Label(card.inner, text=val, bg=bg, fg=color, font=self.f_kpi)
            lv.pack(anchor="w", pady=(1, 0))
            self._kpi_labels[key] = lv

    def _panel_grafico(self, parent):
        wrap = self._card(parent, "Últimos 7 días — apostado, pagado y utilidad", fill="x", pady=(10, 0))
        self._canvas_grafico = tk.Canvas(wrap, bg=self.T["panel"], height=170,
                                         highlightthickness=0)
        self._canvas_grafico.pack(fill="x")
        self._canvas_grafico.bind("<Configure>", lambda e: self._dibujar_grafico())

    def _panel_cajeros(self, parent):
        # Solo RESUMEN de desempeño en el período (agregar cajero va en la sección Cajeros).
        T = self.T
        wrap = self._card(parent, "Desempeño de cajeros", fill="both", expand=True)
        tk.Label(wrap, text="Rendimiento en el período seleccionado (doble clic para ver más).",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, anchor="w").pack(fill="x", pady=(0, 4))
        # Scrolleable: si hay muchos cajeros no se cortan.
        cont = tk.Frame(wrap, bg=T["panel"]); cont.pack(fill="both", expand=True)
        cv = tk.Canvas(cont, bg=T["panel"], highlightthickness=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        self._frame_cajeros = tk.Frame(cv, bg=T["panel"])
        _wid = cv.create_window((0, 0), window=self._frame_cajeros, anchor="nw")
        self._frame_cajeros.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))

    def _panel_deuda(self, parent):
        T = self.T
        wrap = self._card(parent, "Deuda de comisión", fill="x")
        f = tk.Frame(wrap, bg=T["panel"]); f.pack(fill="x", pady=2)
        tk.Label(f, text="Total que le debes a StableTrack", bg=T["panel"],
                 fg=T["texto"], font=self.f_pequena).pack(side="left")
        self._lbl_deuda_general = tk.Label(f, text="$0", bg=T["panel"], fg=COLOR_ROJO,
                                           font=self.f_subtitulo)
        self._lbl_deuda_general.pack(side="right")
        # La «parte de este local» solo tiene sentido dentro de un local específico.
        if self.local_seleccionado:
            f2 = tk.Frame(wrap, bg=T["panel"]); f2.pack(fill="x", pady=2)
            tk.Label(f2, text="Parte de este local", bg=T["panel"],
                     fg=T["texto_sec"], font=self.f_pequena).pack(side="left")
            self._lbl_deuda_local = tk.Label(f2, text="—", bg=T["panel"], fg=COLOR_AMBAR,
                                              font=self.f_subtitulo)
            self._lbl_deuda_local.pack(side="right")
        else:
            self._lbl_deuda_local = None
            tk.Label(wrap, text="Es lo que le debes a StableTrack por todos tus locales.",
                     bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                     wraplength=280).pack(anchor="w", pady=(4, 0))
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {})
        vid = cli.get("vendedor_id")
        vend = next((x for x in listar_vendedores() if x["id"] == vid), None) if vid else None
        if vend:
            _nom = vend.get("nombre") or vend.get("usuario") or "—"
            _cont = vend.get("telefono") or vend.get("email") or "—"
            _vtxt = f"Tu vendedor: {_nom}  ·  {_cont}"
        else:
            _vtxt = "Sin vendedor asignado (el 100% es de StableTrack)."
        tk.Label(wrap, text=_vtxt, bg=T["panel"], fg=T["texto_sec"], font=self.f_mini,
                 justify="left", wraplength=280).pack(anchor="w", pady=(6, 0))

    # ── Sidebar de locales ──
    def _refrescar_sidebar_locales(self):
        if not getattr(self, "_frame_lista_locales", None):
            return
        for w in self._frame_lista_locales.winfo_children():
            w.destroy()
        limite = (next((c["limite_locales"] for c in listar_clientes()
                        if c["id"] == self.cliente_id), 1) or 1)
        locales = listar_locales(self.cliente_id)
        def _subs(loc):
            return [
                ("💵", "Cierres", lambda l=loc["id"]: self._ir_a("cierres", l)),
                ("👥", "Cajeros", lambda l=loc["id"]: self._ir_a("cajeros", l)),
                ("🏇", "Hipódromos", self._ventana_hipodromos_permitidos),
                ("📋", "Historial", self._ver_historial),
                ("🏁", "Cerrar carrera", self._ventana_cerrar_carrera),
            ]
        if not locales:
            tk.Label(self._frame_lista_locales, text="   Sin locales.",
                     bg=self._SB_BG, fg=self._SB_MUT, font=self.f_pequena).pack(anchor="w", padx=16, pady=4)
        else:
            # Cada local es un BOTÓN clickeable (aunque haya uno solo): al pulsarlo se ve
            # SU rendimiento/deuda/cajeros y se despliegan sus acciones debajo.
            for loc in locales:
                activo = bool(loc["activo"])
                # Queda seleccionado (y sus opciones desplegadas) MIENTRAS el local esté
                # elegido, sin importar en qué vista/ventana estés (antes se colapsaba al
                # abrir Cierres/Hipódromos/etc.).
                sel = (self.local_seleccionado == loc["id"])
                punto = "●" if activo else "○"
                b = RoundedButton(self._frame_lista_locales,
                                  text=f"{punto}  {loc['nombre']}",
                                  bg=(COLOR_AZUL if sel else self._SB_BG),
                                  fg=("white" if sel else self._SB_TXT),
                                  anchor="w", font=(self.f_normal_bold if sel else self.f_normal),
                                  padx=16, pady=7, radius=10,
                                  command=lambda lid=loc["id"]:
                                      self._ir_a("resumen", None if self.local_seleccionado == lid else lid))
                b.pack(fill="x", padx=8, pady=1)
                if sel:
                    for ic, tx, cm in _subs(loc):
                        RoundedButton(self._frame_lista_locales, text=f"    {ic}  {tx}",
                                      bg=self._SB_HOVER, fg="#E5E7EB", anchor="w",
                                      font=self.f_pequena, padx=16, pady=5, radius=9,
                                      command=cm).pack(fill="x", padx=(16, 8), pady=1)
        if len(locales) >= limite:
            self.btn_agregar_local.pack_forget()
        else:
            self.btn_agregar_local.pack(fill="x")
        # Fuerza a Tkinter a recalcular el layout/scroll YA MISMO (no en el próximo
        # idle loop). Sin esto, el clic siguiente sobre un nav de abajo (p.ej.
        # "Alertas") puede llegar antes de que el canvas termine de reubicar los
        # widgets tras agregar/quitar los sub-items del local, y se sentía "pegado".
        self._frame_lista_locales.update_idletasks()

    def _seleccionar_local(self, lid):
        if self.local_seleccionado != lid:
            self.local_seleccionado = lid
            self._refrescar_sidebar_locales()
            self._refrescar_datos(forzar=True)

    def _agregar_local(self):
        from tkinter import messagebox
        limite = (next((c["limite_locales"] for c in listar_clientes()
                        if c["id"] == self.cliente_id), 1) or 1)
        if len(listar_locales(self.cliente_id)) >= limite:
            messagebox.showinfo("Límite alcanzado",
                                f"Tu plan permite máximo {limite} locales.", parent=self.root)
            return
        dlg = tk.Toplevel(self.root); dlg.title("Agregar local")
        dlg.configure(bg=self.T["panel"]); dlg.resizable(False, False); dlg.grab_set()
        tk.Label(dlg, text="NUEVO LOCAL", bg=COLOR_AZUL, fg="white", font=self.f_subtitulo,
                 pady=8).pack(fill="x")
        f = tk.Frame(dlg, bg=self.T["panel"], padx=20, pady=12); f.pack()
        vs = {}
        for i, (lbl, key) in enumerate([("Nombre:", "nombre"),
                                       ("Dirección:", "direccion"),
                                       ("Ciudad:", "ciudad"),
                                       ("País:", "pais"),
                                       ("Teléfono:", "telefono"),
                                       ("Límite cajeros:", "limite_cajeros")]):
            tk.Label(f, text=lbl, bg=self.T["panel"], fg=self.T["texto"], font=self.f_normal,
                     anchor="e", width=16).grid(row=i, column=0, sticky="e", pady=3, padx=(0, 6))
            v = tk.StringVar(value=("3" if key == "limite_cajeros" else "")); vs[key] = v
            tk.Entry(f, textvariable=v, font=self.f_normal, width=24, relief="flat"
                     ).grid(row=i, column=1, sticky="w", pady=3, ipady=3)
        def _crear():
            nombre = vs["nombre"].get().strip()
            if not nombre:
                return
            try:
                lc = int(vs["limite_cajeros"].get() or 3)
            except ValueError:
                lc = 3
            crear_local(self.cliente_id, nombre, lc, vs["direccion"].get().strip(),
                        vs["ciudad"].get().strip(), vs["pais"].get().strip(),
                        vs["telefono"].get().strip())
            self._notificar_accion("Local nuevo", nombre)
            dlg.destroy(); self._refrescar_sidebar_locales(); self._refrescar_datos()
        RoundedButton(dlg, text="CREAR LOCAL", bg=COLOR_VERDE, fg="white",
                  font=self.f_subtitulo, pady=8, cursor="hand2", command=_crear
                  ).pack(fill="x", padx=20, pady=(6, 14))

    # ── Datos / KPIs por local ──
    def _refrescar_datos(self, forzar=False):
        if not forzar and not self._necesita_refresco():
            return
        try:
            self.tickets = load_tickets(self.cliente_id)
            # OJO: NO reconstruir el sidebar aquí — se destruye/recrea (parpadeo/"glitch")
            # en cada refresco y en cada clic. El sidebar se arma en _ir_a y cuando de
            # verdad cambian los locales (agregar/activar). Aquí solo se actualizan datos.
            self._actualizar_kpis()
            self._actualizar_cajeros()
            self._actualizar_deuda()
            self._dibujar_grafico()
            self._actualizar_campana()
            self._last_tickets_hash = self._hash_tickets()
            self._last_refresh_ts = datetime.now()
        except Exception:
            pass

    def _necesita_refresco(self):
        try:
            tickets_actuales = load_tickets(self.cliente_id)
            hash_actual = self._hash_tickets(tickets_actuales)
            if hash_actual != self._last_tickets_hash:
                return True
            if (datetime.now() - self._last_refresh_ts).total_seconds() > 60:
                return True
            return False
        except Exception:
            return True

    @staticmethod
    def _hash_tickets(tickets=None):
        if tickets is None:
            tickets = []
        try:
            import hashlib
            data = json.dumps(tickets, sort_keys=True, default=str).encode("utf-8")
            return hashlib.md5(data).hexdigest()
        except Exception:
            return str(len(tickets))

    def _mostrar_estado(self, texto):
        if self.lbl_estado:
            self.lbl_estado.configure(text=texto)

    # ── Notificaciones (campana) ──────────────────────────────────────────────
    def _calcular_notificaciones(self):
        """Avisos anclados a datos reales: topes de pool que definió el dueño y
        hechos operativos (sin inventar umbrales de dinero)."""
        avisos = []
        for d in self._exposicion_hipodromos():
            tope = d.get("tope", 0)
            if tope and tope > 0:
                if d["apostado"] >= tope:
                    avisos.append(("danger", f"🔴 {d['nombre']}: alcanzó el tope "
                                   f"({formato_monto(d['apostado'])} de {formato_monto(tope)}). "
                                   "El cajero ya no recibe de este hipódromo."))
                elif d["apostado"] >= tope * 0.8:
                    pct = d["apostado"] / tope * 100
                    avisos.append(("warn", f"🟠 {d['nombre']}: {pct:.0f}% del tope "
                                   f"({formato_monto(d['apostado'])} de {formato_monto(tope)})."))
        hoy = datetime.now().strftime("%Y-%m-%d")
        con_ventas = {t.get("caja_id") for t in self.tickets if t.get("fecha", "").startswith(hoy)}
        for login, dd in listar_cajeros(self.cliente_id).items():
            activo = dd.get("activo", True) if isinstance(dd, dict) else True
            if activo and login not in con_ventas:
                nombre = dd.get("nombre", login) if isinstance(dd, dict) else login
                avisos.append(("info", f"⚪ {nombre} [{login}] está activo pero sin ventas hoy."))
        if not HIPODROMOS:
            avisos.append(("warn", "🟠 No hay carreras cargadas (la fuente de datos está sin conexión)."))
        return avisos

    def _actualizar_campana(self):
        if not getattr(self, "_btn_campana", None):
            return
        try:
            n = len(self._calcular_notificaciones())
        except Exception:
            n = 0
        self._btn_campana.configure(text=(f"🔔 {n}" if n else "🔔"),
                                    fg=(COLOR_ROJO if n else self.T["texto"]))

    def _ver_notificaciones(self):
        T = self.T
        win = tk.Toplevel(self.root)
        win.title("Notificaciones")
        win.configure(bg=T["app"]); win.geometry("470x540"); win.grab_set()
        tk.Label(win, text="🔔 Notificaciones", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=10).pack(fill="x")
        tk.Label(win, text="Avisos que pueden necesitar tu atención (topes de pool, cajeros, conexión).",
                 bg=T["app"], fg=T["texto_sec"], font=self.f_pequena, wraplength=440,
                 justify="left").pack(fill="x", padx=14, pady=(8, 0))
        cont = tk.Frame(win, bg=T["app"]); cont.pack(fill="both", expand=True, padx=12, pady=10)
        avisos = self._calcular_notificaciones()
        if not avisos:
            card = RoundedFrame(cont, radius=12, bg=T["panel"], bordecolor=T["borde"],
                                app_bg=T["app"], padx=14, pady=16); card.pack(fill="x")
            tk.Label(card.inner, text="✅ Todo en orden. No hay avisos.", bg=T["panel"],
                     fg=COLOR_VERDE, font=self.f_normal).pack(anchor="w")
        for tipo, texto in avisos:
            color = {"danger": COLOR_ROJO, "warn": COLOR_AMBAR, "info": T["texto_sec"]}.get(tipo, T["texto"])
            card = RoundedFrame(cont, radius=12, bg=T["panel"], bordecolor=T["borde"],
                                app_bg=T["app"], padx=12, pady=10); card.pack(fill="x", pady=3)
            tk.Label(card.inner, text=texto, bg=T["panel"], fg=color, font=self.f_pequena,
                     anchor="w", justify="left", wraplength=410).pack(anchor="w")
        RoundedButton(win, text="Cerrar", bg=T["suave"], fg=T["texto"],
                  font=self.f_normal_bold, pady=8, cursor="hand2",
                  command=win.destroy).pack(fill="x", padx=12, pady=(0, 12))

    def _set_periodo(self, cod):
        self._periodo = cod
        self._ir_a("resumen")   # repinta el resumen con el período nuevo

    def _elegir_rango_fechas(self):
        """Selector de RANGO de fechas específico para los cuadros de estadísticas (#4)."""
        from tkinter import messagebox
        T = self.T
        win = tk.Toplevel(self.root); win.title("Rango de fechas")
        win.configure(bg=T["panel"]); win.grab_set(); win.resizable(False, False)
        tk.Label(win, text="Rango de fechas", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=8).pack(fill="x")
        hoy = datetime.now().strftime("%Y-%m-%d")
        _pd = self._parse_dia(getattr(self, "_rango_desde", None))
        _ph = self._parse_dia(getattr(self, "_rango_hasta", None))
        v_d = tk.StringVar(value=(str(_pd) if _pd else hoy))
        v_h = tk.StringVar(value=(str(_ph) if _ph else hoy))
        for lbl, var in [("Desde", v_d), ("Hasta", v_h)]:
            row = tk.Frame(win, bg=T["panel"]); row.pack(fill="x", padx=16, pady=6)
            tk.Label(row, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_normal,
                     width=7, anchor="w").pack(side="left")
            tk.Entry(row, textvariable=var, font=self.f_normal, relief="flat", bg=T["suave"],
                     fg=T["texto"], insertbackground=T["texto"], width=12).pack(side="left", ipady=3)
            RoundedButton(row, text="📅", bg=T["suave"], fg=T["texto"],
                      font=self.f_normal, cursor="hand2", padx=8, pady=3, app_bg=T["panel"],
                      command=lambda v=var: self._elegir_fecha(v)).pack(side="left", padx=(6, 0))
        def _aplicar():
            d = self._parse_dia(v_d); h = self._parse_dia(v_h)
            if not d or not h:
                messagebox.showerror("Rango", "Elige ambas fechas (AAAA-MM-DD).", parent=win); return
            if d > h:
                messagebox.showerror("Rango", "«Desde» no puede ser mayor que «Hasta».", parent=win); return
            self._rango_desde = v_d.get(); self._rango_hasta = v_h.get()
            self._periodo = "personalizado"
            win.destroy(); self._ir_a("resumen")
        RoundedButton(win, text="Aplicar", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, pady=8, cursor="hand2", command=_aplicar
                  ).pack(fill="x", padx=16, pady=(10, 6))
        RoundedButton(win, text="Cerrar", bg=T["suave"], fg=T["texto"],
                  font=self.f_pequena, pady=6, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=16, pady=(0, 12))

    @staticmethod
    def _parse_dia(valor):
        """'YYYY-MM-DD' (o un StringVar con ese texto) → date, o None si vacío/ inválido."""
        try:
            s = (valor.get() if hasattr(valor, "get") else valor) or ""
            s = s.strip()
            return datetime.strptime(s, "%Y-%m-%d").date() if s else None
        except Exception:
            return None

    def _tickets_periodo(self):
        """Tickets del cliente según el período (Hoy/Semana/Mes/Todo/Personalizado) y
        el local activo. Los tickets sin local_id pertenecen al local del cliente."""
        per = getattr(self, "_periodo", "hoy")
        hoy = datetime.now().date()
        fd = fh = None
        if per == "personalizado":
            fd = self._parse_dia(getattr(self, "_rango_desde", None))
            fh = self._parse_dia(getattr(self, "_rango_hasta", None))
            desde = None
        elif per == "ayer":
            fd = fh = hoy - timedelta(days=1)   # solo el día de ayer
            desde = None
        else:
            desde = {"hoy": hoy, "semana": hoy - timedelta(days=6),
                     "mes": hoy - timedelta(days=29)}.get(per, None)  # None = todo
        out = []
        for t in self.tickets:
            if t.get("cliente_id", 1) != self.cliente_id:
                continue
            if self.local_seleccionado and t.get("local_id") not in (self.local_seleccionado, None):
                continue
            try:
                d = self._parse_fecha(t.get("fecha", "")).date()
            except Exception:
                d = None
            if per in ("personalizado", "ayer"):
                if d is None:
                    continue
                if fd and d < fd:
                    continue
                if fh and d > fh:
                    continue
            elif desde is not None:
                if d is None or d < desde:
                    continue
            out.append(t)
        return out

    def _actualizar_kpis(self):
        if not self._kpi_labels:
            return
        th = self._tickets_periodo()
        activos = [t for t in th if not t["anulado"]]
        apostado = sum(t["monto"] for t in activos)
        pagado = sum(t["premio"] for t in activos if t.get("cobrado"))
        utilidad = apostado - pagado
        self._kpi_labels["tickets"].configure(text=str(len(th)))
        self._kpi_labels["apostado"].configure(text=formato_monto(apostado))
        self._kpi_labels["pagado"].configure(text=formato_monto(pagado))
        self._kpi_labels["utilidad"].configure(
            text=formato_monto(utilidad), fg=COLOR_VERDE if utilidad >= 0 else COLOR_ROJO)

    def _actualizar_deuda(self):
        if not self._lbl_deuda_general:
            return
        deuda_gen = calcular_deuda_cliente(self.cliente_id)
        self._lbl_deuda_general.configure(text=formato_monto(deuda_gen))
        if self.local_seleccionado and getattr(self, "_lbl_deuda_local", None):
            local_id = self.local_seleccionado
            t_local = [t for t in self.tickets if t.get("local_id") in (local_id, None)]
            apostado = sum(t["monto"] for t in t_local if not t["anulado"])
            cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {})
            pct = cli.get("porcentaje", 5.0) or 0
            self._lbl_deuda_local.configure(text=formato_monto(round(apostado * pct / 100.0, 2)))

    def _actualizar_cajeros(self):
        if not self._frame_cajeros:
            return
        for w in self._frame_cajeros.winfo_children():
            w.destroy()
        T = self.T
        th = self._tickets_periodo()
        cajeros = listar_cajeros(self.cliente_id)
        # En la vista de UN local, mostrar SOLO los cajeros de ese local (si no, con
        # varios locales saldrían todos mezclados).
        if self.local_seleccionado:
            cajeros = {lg: d for lg, d in cajeros.items()
                       if not isinstance(d, dict) or d.get("local_id") in (self.local_seleccionado, None)}
        if not cajeros:
            tk.Label(self._frame_cajeros, text="  Sin cajeros en este local.",
                     bg=T["panel"], fg=T["texto_sec"], font=self.f_normal).pack(anchor="w", padx=10, pady=8)
            return
        ranking = []
        for login, d in cajeros.items():
            if isinstance(d, dict):
                nombre = d.get("nombre", login); activo = d.get("activo", True)
                cn = d.get("caja_num", 0)
            else:
                nombre = str(d); activo = True; cn = 0
            t_caja = [t for t in th if t.get("caja_id") == login]
            n = len(t_caja)
            anulados = sum(1 for t in t_caja if t.get("anulado"))
            cobrados = sum(1 for t in t_caja if t.get("cobrado"))
            apostado = sum((t.get("monto", 0) or 0) for t in t_caja if not t.get("anulado"))
            pagado = sum((t.get("premio", 0) or 0) for t in t_caja if t.get("cobrado"))
            utilidad = apostado - pagado
            ranking.append((login, nombre, activo, cn, n, cobrados, anulados, apostado, utilidad))
        ranking.sort(key=lambda x: x[7], reverse=True)   # por lo apostado
        medallas = {0: "🥇", 1: "🥈", 2: "🥉"}
        for i, (login, nombre, activo, cn, n, cobrados, anulados, apostado, utilidad) in enumerate(ranking):
            fila = tk.Frame(self._frame_cajeros, bg=T["suave"],
                            highlightbackground=T["borde"], highlightthickness=1)
            fila.pack(fill="x", padx=6, pady=2)
            fila.bind("<Double-Button-1>", lambda e, l=login: self._estadisticas_cajero(l))
            izq = tk.Frame(fila, bg=T["suave"]); izq.pack(side="left", fill="x", expand=True, padx=6, pady=6)
            enc = tk.Frame(izq, bg=T["suave"]); enc.pack(fill="x")
            tk.Label(enc, text=f"{medallas.get(i, f'{i+1}.')} {nombre}  [{login}]  ID:{cn:04d}",
                     bg=T["suave"], fg=T["texto"], font=self.f_normal_bold, anchor="w").pack(side="left")
            tk.Label(enc, text=("● ACTIVO" if activo else "○ INACTIVO"), bg=T["suave"],
                     fg=(COLOR_VERDE if activo else T["texto_sec"]),
                     font=self.f_pequena).pack(side="right")
            tk.Label(izq, text=f"{n} tickets  ·  {cobrados} cobrados  ·  {anulados} anulados",
                     bg=T["suave"], fg=T["texto_sec"], font=self.f_pequena).pack(anchor="w", pady=(2, 0))
            tk.Label(izq, text=f"Apostado {formato_monto(apostado)}  ·  Utilidad {formato_monto(utilidad)}",
                     bg=T["suave"], fg=(COLOR_VERDE if utilidad >= 0 else COLOR_ROJO),
                     font=self.f_pequena).pack(anchor="w")
            _ToolTip(fila, f"Doble clic para ver estadísticas de {nombre}")
            self._bind_dbl_recursivo(fila, login)

    def _bind_dbl_recursivo(self, w, login):
        # El doble-clic debe funcionar aunque se haga sobre las etiquetas hijas
        # (que tapan el frame): se enlaza al frame y a TODOS sus descendientes.
        w.bind("<Double-Button-1>", lambda e, l=login: self._estadisticas_cajero(l))
        for ch in w.winfo_children():
            self._bind_dbl_recursivo(ch, login)

    def _estadisticas_cajero(self, login):
        from tkinter import Toplevel, Canvas
        T = self.T
        caj = listar_cajeros(self.cliente_id).get(login)
        if not caj:
            return
        nombre = caj.get("nombre", login) if isinstance(caj, dict) else str(caj)
        cn = caj.get("caja_num", 0) if isinstance(caj, dict) else 0

        win = Toplevel(self.root)
        win.title(f"Cajero — {nombre}")
        win.geometry("820x720"); win.configure(bg=T["app"]); win.grab_set()
        _maximizar_ventana(win)
        tk.Label(win, text=f"👤 {nombre}   ·   [{login}]   ·   ID {cn:04d}",
                 bg=COLOR_AZUL, fg="white", font=self.f_subtitulo, pady=10).pack(fill="x")

        # Área scrolleable
        _wrap = tk.Frame(win, bg=T["app"]); _wrap.pack(fill="both", expand=True)
        _cv = Canvas(_wrap, bg=T["app"], highlightthickness=0)
        _sb = tk.Scrollbar(_wrap, orient="vertical", command=_cv.yview)
        _cv.configure(yscrollcommand=_sb.set); _sb.pack(side="right", fill="y")
        _cv.pack(side="left", fill="both", expand=True)
        cont = tk.Frame(_cv, bg=T["app"]); _wid = _cv.create_window((0, 0), window=cont, anchor="nw")
        cont.bind("<Configure>", lambda e: _cv.configure(scrollregion=_cv.bbox("all")))
        _cv.bind("<Configure>", lambda e: _cv.itemconfigure(_wid, width=e.width))
        _cv.bind("<Enter>", lambda e: _cv.bind_all("<MouseWheel>",
                 lambda ev: _cv.yview_scroll(int(-ev.delta / 120), "units")))
        _cv.bind("<Leave>", lambda e: _cv.unbind_all("<MouseWheel>"))
        pad = tk.Frame(cont, bg=T["app"]); pad.pack(fill="both", expand=True, padx=14, pady=12)

        t_caja = [t for t in self.tickets if t.get("caja_id") == login]
        t_act = [t for t in t_caja if not t["anulado"]]
        monto_total = sum(t["monto"] for t in t_act)
        n_total = len(t_caja)
        pagado = sum(t["premio"] for t in t_act if t.get("cobrado"))
        comision = comision_monto(self.cliente_id, login, monto_total)
        tipo_com, val_com = comision_de_cajero(self.cliente_id, login)
        com_txt = ("sin comisión" if not val_com else
                   (f"{val_com:g}% del apostado" if tipo_com == "pct" else f"${val_com:g} por cada $1000"))
        n_disp = len(dispositivos_cajero(self.cliente_id, login))
        lim_disp = limite_dispositivos(self.cliente_id, login)

        # ── Datos del cajero (editables) ──
        ed = self._card(pad, "Datos del cajero", fill="x")
        tk.Label(ed, text=f"Caja: {login}    ·    ID de caja: {cn:04d}   (van en los tickets, no editables)",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena).pack(anchor="w", pady=(0, 6))
        activo0 = caj.get("activo", True) if isinstance(caj, dict) else True
        self._ec_nombre = tk.StringVar(value=nombre)
        self._ec_user = tk.StringVar(value=(caj.get("usuario_login") if isinstance(caj, dict) else "") or login)
        self._ec_clave = tk.StringVar()
        self._ec_activo = tk.BooleanVar(value=bool(activo0))

        def _fila_ed(lbl, var, show=None):
            r = tk.Frame(ed, bg=T["panel"]); r.pack(fill="x", pady=4)
            tk.Label(r, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=16, anchor="w").pack(side="left")
            e = tk.Entry(r, textvariable=var, font=self.f_normal, relief="solid", bd=1,
                         bg=T["suave"], fg=T["texto"], insertbackground=T["texto"])
            if show:
                e.configure(show=show)
            e.pack(side="left", fill="x", expand=True, ipady=3)
        _fila_ed("Nombre", self._ec_nombre)
        _fila_ed("Usuario de acceso", self._ec_user)
        tk.Label(ed, text="El «usuario de acceso» es único y solo sirve para entrar; no aparece en los tickets.",
                 bg=T["panel"], fg=T["texto_sec"], font=self.f_mini, justify="left",
                 wraplength=440).pack(anchor="w")

        # Comisión de ESTE cajero
        porcaj = neg_get(self.cliente_id, "comision_cajeros", {}) or {}
        tiene_propia = isinstance(porcaj.get(login), dict) and porcaj[login].get("tipo")
        self._ec_com_modo = tk.StringVar(value=("propia" if tiene_propia else "def"))
        self._ec_com_tipo = tk.StringVar(value=(tipo_com if tiene_propia else "pct"))
        self._ec_com_val = tk.StringVar(value=(str(val_com) if (tiene_propia and val_com) else ""))
        tk.Frame(ed, bg=T["borde"], height=1).pack(fill="x", pady=6)
        tk.Label(ed, text="Comisión de este cajero", bg=T["panel"], fg=T["texto"],
                 font=self.f_normal_bold, anchor="w").pack(fill="x")
        tk.Radiobutton(ed, text=f"Usar la comisión por defecto ({com_txt})", variable=self._ec_com_modo,
                       value="def", bg=T["panel"], fg=T["texto"], selectcolor=T["suave"],
                       font=self.f_pequena).pack(anchor="w", pady=(2, 0))
        r2 = tk.Frame(ed, bg=T["panel"]); r2.pack(fill="x", pady=(0, 2))
        tk.Radiobutton(r2, text="Comisión propia:", variable=self._ec_com_modo, value="propia",
                       bg=T["panel"], fg=T["texto"], selectcolor=T["suave"], font=self.f_pequena).pack(side="left")
        tk.Radiobutton(r2, text="%", variable=self._ec_com_tipo, value="pct", bg=T["panel"],
                       fg=T["texto"], selectcolor=T["suave"], font=self.f_pequena).pack(side="left", padx=(8, 0))
        tk.Radiobutton(r2, text="por $1000", variable=self._ec_com_tipo, value="mil", bg=T["panel"],
                       fg=T["texto"], selectcolor=T["suave"], font=self.f_pequena).pack(side="left")
        tk.Entry(r2, textvariable=self._ec_com_val, font=self.f_pequena, relief="solid", bd=1,
                 bg=T["suave"], fg=T["texto"], insertbackground=T["texto"], width=8).pack(side="left", padx=(8, 0), ipady=2)

        tk.Checkbutton(ed, text="Activo (desmárcalo para cerrarlo temporalmente)",
                       variable=self._ec_activo, bg=T["panel"], fg=T["texto"], selectcolor=T["suave"],
                       font=self.f_pequena).pack(anchor="w", pady=(6, 0))
        RoundedButton(ed, text="💾  Guardar cambios del cajero", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, pady=7, cursor="hand2", app_bg=T["panel"],
                  command=lambda: self._guardar_cajero_detalle(login, win)).pack(fill="x", pady=(10, 0))

        # ── Cambiar contraseña (SECCIÓN DEDICADA, separada de los datos) ──
        pw = self._card(pad, "🔑 Cambiar contraseña", fill="x", pady=(10, 0))
        self._ec_clave_actual = tk.StringVar()
        self._ec_clave_rep = tk.StringVar()

        def _fila_pw(lbl, var):
            r = tk.Frame(pw, bg=T["panel"]); r.pack(fill="x", pady=4)
            tk.Label(r, text=lbl, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=16, anchor="w").pack(side="left")
            tk.Entry(r, textvariable=var, font=self.f_normal, relief="solid", bd=1, show="•",
                     bg=T["suave"], fg=T["texto"], insertbackground=T["texto"]
                     ).pack(side="left", fill="x", expand=True, ipady=3)
        _fila_pw("Contraseña actual", self._ec_clave_actual)
        _fila_pw("Nueva contraseña", self._ec_clave)
        _fila_pw("Repetir nueva", self._ec_clave_rep)
        tk.Label(pw, text="Se necesita la contraseña ACTUAL del cajero. Si la olvidó, usa el botón de "
                 "restablecer (te pedirá TU clave de dueño).", bg=T["panel"],
                 fg=T["texto_sec"], font=self.f_mini, justify="left", wraplength=440).pack(anchor="w", pady=(2, 6))
        RoundedButton(pw, text="🔑  Cambiar contraseña", bg=COLOR_AZUL, fg="white",
                      font=self.f_normal_bold, pady=7, cursor="hand2", app_bg=T["panel"],
                      command=lambda l=login: self._cambiar_clave_cajero(l, win)).pack(fill="x")
        RoundedButton(pw, text="El cajero olvidó su contraseña (restablecer)", bg=T["suave"],
                      fg=T["texto"], font=self.f_pequena, anchor="w", padx=10, pady=5, app_bg=T["panel"],
                      command=lambda l=login: self._olvido_clave_cajero(l, win)).pack(anchor="w", pady=(6, 0))

        # ── Totales (KPIs) ──
        kp = self._card(pad, "Totales", fill="x", pady=(10, 0))
        grid = tk.Frame(kp, bg=T["panel"]); grid.pack(fill="x")
        for i, (lbl, val, color, bg) in enumerate([
                ("Tickets", str(n_total), COLOR_AZUL, "#EFF6FF"),
                ("Apostado", formato_monto(monto_total), "#4B5563", "#F9FAFB"),
                ("Pagado", formato_monto(pagado), COLOR_ROJO, "#FEF2F2"),
                ("Comisión", formato_monto(comision), COLOR_VERDE, "#ECFDF5")]):
            grid.columnconfigure(i, weight=1)
            ck = RoundedFrame(grid, radius=10, bg=bg, bordecolor=T["borde"], app_bg=T["panel"], padx=12, pady=9)
            ck.grid(row=0, column=i, padx=(0 if i == 0 else 5, 0), sticky="ew")
            tk.Label(ck.inner, text=lbl, bg=bg, fg="#6B7280", font=self.f_pequena).pack(anchor="w")
            tk.Label(ck.inner, text=val, bg=bg, fg=color, font=self.f_subtitulo).pack(anchor="w")

        # ── Cierres por día ──
        cd = self._card(pad, "Cierres por día", fill="x", pady=(10, 0))
        por_dia = {}
        for t in t_act:
            dt = self._parse_fecha(t.get("fecha", ""))
            dia = dt.strftime("%Y-%m-%d") if dt != datetime.min else "?"
            a = por_dia.setdefault(dia, {"n": 0, "ap": 0.0, "pg": 0.0})
            a["n"] += 1; a["ap"] += t.get("monto", 0) or 0
            if t.get("cobrado"):
                a["pg"] += t.get("premio", 0) or 0
        hdr = tk.Frame(cd, bg=T["panel"]); hdr.pack(fill="x")
        for txt, w in [("Fecha", 12), ("Tickets", 8), ("Apostado", 13), ("Pagado", 13),
                       ("Utilidad", 13), ("Comisión", 13)]:
            tk.Label(hdr, text=txt, bg=T["panel"], fg=T["texto_sec"], font=self.f_pequena,
                     width=w, anchor="w").pack(side="left")
        tk.Frame(cd, bg=T["borde"], height=1).pack(fill="x", pady=3)
        if not por_dia:
            tk.Label(cd, text="Sin cierres todavía.", bg=T["panel"], fg=T["texto_sec"],
                     font=self.f_normal).pack(anchor="w", pady=6)
        for dia in sorted(por_dia, reverse=True):
            a = por_dia[dia]; util = a["ap"] - a["pg"]
            com = comision_monto(self.cliente_id, login, a["ap"])
            r = tk.Frame(cd, bg=T["panel"]); r.pack(fill="x", pady=1)
            for txt, w, col in [(dia, 12, T["texto"]), (str(a["n"]), 8, T["texto"]),
                                (formato_monto(a["ap"]), 13, T["texto"]),
                                (formato_monto(a["pg"]), 13, COLOR_ROJO),
                                (formato_monto(util), 13, COLOR_VERDE if util >= 0 else COLOR_ROJO),
                                (formato_monto(com), 13, COLOR_AZUL)]:
                tk.Label(r, text=txt, bg=T["panel"], fg=col, font=self.f_pequena,
                         width=w, anchor="w").pack(side="left")

        # ── Rendimiento últimos 7 días ──
        gc = self._card(pad, "Rendimiento últimos 7 días", fill="x", pady=(10, 0))
        cv = Canvas(gc, bg=T["panel"], height=170, highlightthickness=0); cv.pack(fill="x")
        hoy = datetime.now().date()
        dias = [hoy - timedelta(days=i) for i in range(6, -1, -1)]
        montos = {}
        for t in t_act:
            dt = self._parse_fecha(t["fecha"])
            if dt != datetime.min:
                montos[dt.date()] = montos.get(dt.date(), 0) + t["monto"]
        valores = [montos.get(d, 0) for d in dias]
        max_val = max(valores) if any(v > 0 for v in valores) else 1000
        W, H = 740, 170
        pad_l, pad_r, pad_t, pad_b = 74, 16, 18, 30
        bar_w = (W - pad_l - pad_r) / 7
        for frac in (0.25, 0.5, 0.75, 1.0):
            yy = pad_t + (1 - frac) * (H - pad_t - pad_b)
            cv.create_line(pad_l, yy, W - pad_r, yy, fill=T["borde"], dash=(4, 4))
            cv.create_text(pad_l - 6, yy, anchor="e", text=formato_monto(int(max_val * frac)),
                           font=("Segoe UI", 7), fill=T["texto_sec"])
        dsem = {"Mon": "Lun", "Tue": "Mar", "Wed": "Mié", "Thu": "Jue",
                "Fri": "Vie", "Sat": "Sáb", "Sun": "Dom"}
        for i, (dia, val) in enumerate(zip(dias, valores)):
            x0 = pad_l + i * bar_w + bar_w * 0.12
            x1 = pad_l + i * bar_w + bar_w * 0.88
            y_base = H - pad_b
            y_top = pad_t + (1 - val / max_val) * (H - pad_t - pad_b)
            cv.create_rectangle(x0, y_top, x1, y_base,
                                fill=(COLOR_VERDE if dia == hoy else COLOR_AZUL), outline="")
            if val > 0:
                cv.create_text((x0 + x1) / 2, y_top - 5, text=formato_monto(val),
                               font=("Segoe UI", 7), fill=T["texto"])
            etq = "HOY" if dia == hoy else f"{dsem.get(dia.strftime('%a'), '')} {dia.day}"
            cv.create_text((x0 + x1) / 2, y_base + 13, text=etq, font=("Segoe UI", 8),
                           fill=COLOR_VERDE if dia == hoy else T["texto_sec"])

        RoundedButton(win, text="Cerrar", bg=T["suave"], fg=T["texto"],
                  font=self.f_normal_bold, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=12, pady=(6, 10))

    def _dibujar_grafico(self):
        cv = self._canvas_grafico
        if not cv:
            return
        cv.delete("all")
        cv.update_idletasks()
        T = self.T
        hoy = datetime.now().date()
        dias = [hoy - timedelta(days=i) for i in range(6, -1, -1)]
        local = self.local_seleccionado
        tks = [t for t in self.tickets if t.get("cliente_id", 1) == self.cliente_id]
        if local:
            tks = [t for t in tks if t.get("local_id") in (local, None)]
        # Por día: apostado, pagado (premios cobrados) y utilidad (apostado − pagado).
        ap = {d: 0.0 for d in dias}; pa = {d: 0.0 for d in dias}
        for t in tks:
            if t.get("anulado"):
                continue
            dt = self._parse_fecha(t.get("fecha", ""))
            if dt == datetime.min:
                continue
            d = dt.date()
            if d not in ap:
                continue
            ap[d] += t.get("monto", 0) or 0
            if t.get("cobrado"):
                pa[d] += t.get("premio", 0) or 0
        series = [("Apostado", COLOR_AZUL, [ap[d] for d in dias]),
                  ("Pagado", COLOR_ROJO, [pa[d] for d in dias]),
                  ("Utilidad", COLOR_VERDE, [ap[d] - pa[d] for d in dias])]
        allv = [v for _, _, vs in series for v in vs]
        hi = max(allv) if any(v != 0 for v in allv) else 1000.0
        lo = min(0.0, min(allv) if allv else 0.0)
        if hi <= lo:
            hi = lo + 1000.0
        W = cv.winfo_width() or 700
        H = cv.winfo_height() or 170
        pad_l, pad_r, pad_t, pad_b = 74, 14, 26, 28
        n = len(dias)
        def X(i): return pad_l + (W - pad_l - pad_r) * (i / (n - 1 if n > 1 else 1))
        def Y(v): return pad_t + (1 - (v - lo) / (hi - lo)) * (H - pad_t - pad_b)
        # Rejilla + etiquetas del eje Y
        for frac in (0, 0.25, 0.5, 0.75, 1.0):
            val = lo + frac * (hi - lo); yy = Y(val)
            cv.create_line(pad_l, yy, W - pad_r, yy, fill=T["borde"], dash=(3, 3))
            cv.create_text(pad_l - 6, yy, anchor="e", text=formato_monto(int(val)),
                           font=("Segoe UI", 7), fill=T["texto_sec"])
        # Etiquetas del eje X (día)
        dsem = {"Mon": "Lun", "Tue": "Mar", "Wed": "Mié", "Thu": "Jue",
                "Fri": "Vie", "Sat": "Sáb", "Sun": "Dom"}
        for i, d in enumerate(dias):
            etq = "HOY" if d == hoy else f"{dsem.get(d.strftime('%a'), '')} {d.day}"
            cv.create_text(X(i), H - pad_b + 12, text=etq, font=("Segoe UI", 7),
                           fill=COLOR_VERDE if d == hoy else T["texto_sec"])
        # Una LÍNEA con puntos por cada métrica (todas a la vez)
        for _nombre, color, vs in series:
            pts = []
            for i, v in enumerate(vs):
                pts += [X(i), Y(v)]
            if len(pts) >= 4:
                cv.create_line(*pts, fill=color, width=2)
            for i, v in enumerate(vs):
                cv.create_oval(X(i) - 3, Y(v) - 3, X(i) + 3, Y(v) + 3, fill=color, outline=T["panel"])
        # Leyenda
        lx = pad_l
        for nombre, color, _vs in series:
            cv.create_rectangle(lx, 7, lx + 11, 16, fill=color, outline="")
            cv.create_text(lx + 15, 12, anchor="w", text=nombre, font=("Segoe UI", 8, "bold"),
                           fill=T["texto"])
            lx += 30 + len(nombre) * 7

    @staticmethod
    def _parse_fecha(s):
        for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                pass
        return datetime.min

    def _bind_teclas(self):
        self.root.bind("<F5>", lambda e: self._refrescar_datos())
        self.root.bind("<Control-w>", lambda e: self._cerrar_sesion())
        self.root.bind("<Escape>", lambda e: self._cerrar_modal_activo())
        for w in self.root.winfo_children():
            self._bind_recursivo(w)

    def _bind_recursivo(self, w):
        try:
            w.bind("<Escape>", lambda e: self._cerrar_modal_activo())
            for child in w.winfo_children():
                self._bind_recursivo(child)
        except Exception:
            pass

    def _cerrar_modal_activo(self):
        try:
            focus = self.root.focus_get()
            if isinstance(focus, tk.Toplevel):
                focus.destroy()
        except Exception:
            pass

    def _toggle_tema(self):
        self.modo_oscuro = not self.modo_oscuro
        self.T = TEMAS["oscuro" if self.modo_oscuro else "claro"]
        cfg = _cargar_config()
        cfg["tema"] = "oscuro" if self.modo_oscuro else "claro"
        _guardar_config(cfg)
        self.config_app = cfg
        for w in self.root.winfo_children():
            w.destroy()
        self._construir_ui()
        self._refrescar_sidebar_locales()
        self._refrescar_datos(forzar=True)
        self._bind_teclas()

    def _conectar_dueno_bg(self):
        def _bg():
            try:
                hips, estado = _cargar_desde_tvg()
                if hips:
                    def _upd():
                        global HIPODROMOS, _api_estado
                        HIPODROMOS = hips
                        _api_estado = estado
                    self.root.after(0, _upd)
            except Exception:
                pass
        threading.Thread(target=_bg, daemon=True).start()

        def _daemons():
            # Antes esto corría en el hilo de la interfaz: arrancar el daemon de
            # resultados consulta la lista de procesos con PowerShell, y el perfil
            # quedaba congelado (botones sin pintar) hasta que esa consulta
            # terminaba. No hay nada que dibujar con esto, así que va aparte.
            try: _iniciar_tvg_poll()
            except Exception: pass
            try: _iniciar_daemon_resultados()
            except Exception: pass
        threading.Thread(target=_daemons, daemon=True).start()

    def _tick(self):
        try:
            _resolver_tickets(self.tickets)
        except Exception:
            pass
        try:
            _chequear_min_caballos(self.cliente_id)
        except Exception:
            pass
        try:
            _chequear_tickets_vencidos(self.cliente_id)
        except Exception:
            pass
        # Watchdog de daemons: el perfil Dueño también debe revivir el daemon de
        # TwinSpires si murió O se colgó (rancio). Antes solo el Cajero lo vigilaba,
        # así que en el Dueño un daemon trabado no se recuperaba y las carreras
        # dejaban de cerrar por TwinSpires. Cada ~20s (1 de cada 4 ticks de 5s).
        self._wd_tick = getattr(self, "_wd_tick", 0) + 1
        if self._wd_tick % 4 == 0:
            def _wd():
                try: _iniciar_daemon_twinspires()
                except Exception: pass
                try: _iniciar_daemon_stake()
                except Exception: pass
                try: _iniciar_daemon_resultados()
                except Exception: pass
                try: _chequear_caidas_fuentes()
                except Exception: pass
            threading.Thread(target=_wd, daemon=True).start()
        # Alertas programables: evaluar cada ~30s (1 de cada 6 ticks de 5s).
        self._al_tick = getattr(self, "_al_tick", 0) + 1
        if self._al_tick % 6 == 0:
            try: self._chequear_alertas()
            except Exception: pass
        self._refrescar_datos()
        self.root.after(5_000, self._tick)

    def _exportar_pdf(self):
        from tkinter import messagebox, filedialog
        hoy_str = datetime.now().strftime("%Y-%m-%d")
        local = self.local_seleccionado
        tickets_filtrados = [t for t in self.tickets if t.get("cliente_id", 1) == self.cliente_id]
        if local:
            tickets_filtrados = [t for t in tickets_filtrados if t.get("local_id") in (local, None)]
        filtrados = [t for t in tickets_filtrados if self._parse_fecha(t["fecha"]).strftime("%Y-%m-%d") == hoy_str and not t["anulado"]]
        if not filtrados:
            messagebox.showwarning("Sin datos", "No hay tickets registrados para hoy.", parent=self.root)
            return
        nombre = f"cierre_consolidado_{hoy_str}.pdf"
        ruta = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialfile=nombre, title="Guardar Cierre Consolidado (PDF)", parent=self.root)
        if not ruta:
            return
        apostado = sum(t["monto"] for t in filtrados)
        pagado = sum(t["premio"] for t in filtrados if t.get("cobrado"))
        utilidad = apostado - pagado
        resumen = {
            "Tickets": str(len(filtrados)),
            "Apostado": formato_monto(apostado),
            "Pagado": formato_monto(pagado),
            "Utilidad": formato_monto(utilidad),
        }
        self._generar_pdf(filtrados, hoy_str, ruta, titulo="CIERRE CONSOLIDADO — TODAS LAS CAJAS", resumen=resumen)
        try:
            os.startfile(ruta)
        except Exception:
            pass

    def _exportar_pdf_por_caja(self):
        from tkinter import messagebox, filedialog
        cajeros = listar_cajeros(self.cliente_id)
        if not cajeros:
            messagebox.showwarning("Sin cajeros", "No hay cajeros registrados.", parent=self.root)
            return
        opciones = [f"{login} — {(d.get('nombre',login) if isinstance(d,dict) else str(d))}" for login, d in cajeros.items()]
        sel_win = tk.Toplevel(self.root)
        sel_win.title("Seleccionar Caja")
        sel_win.configure(bg=self.T["panel"])
        sel_win.geometry("380x260")
        sel_win.grab_set()
        tk.Label(sel_win, text="  Selecciona la caja para el cierre:", bg=COLOR_AZUL, fg="white", font=self.f_normal_bold, pady=8).pack(fill="x")
        var_sel = tk.StringVar(value=opciones[0] if opciones else "")
        for op in opciones:
            tk.Radiobutton(sel_win, text=op, variable=var_sel, value=op, bg=self.T["panel"], fg=self.T["texto"], font=self.f_normal, anchor="w").pack(fill="x", padx=20, pady=4)
        def _confirmar():
            sel_win.destroy()
            login = var_sel.get().split(" — ")[0] if " — " in var_sel.get() else var_sel.get()
            hoy_str = datetime.now().strftime("%Y-%m-%d")
            local = self.local_seleccionado
            tickets_filtrados = [t for t in self.tickets if t.get("cliente_id", 1) == self.cliente_id]
            if local:
                tickets_filtrados = [t for t in tickets_filtrados if t.get("local_id") in (local, None)]
            filtrados = [t for t in tickets_filtrados if t.get("caja_id") == login and self._parse_fecha(t["fecha"]).strftime("%Y-%m-%d") == hoy_str and not t["anulado"]]
            if not filtrados:
                messagebox.showinfo("Sin datos", f"No hay tickets para la caja {login} hoy.", parent=self.root)
                return
            nombre = f"cierre_{login}_{hoy_str}.pdf"
            ruta = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialfile=nombre, title=f"Guardar Cierre - {login}", parent=self.root)
            if ruta:
                apostado = sum(t["monto"] for t in filtrados)
                pagado = sum(t["premio"] for t in filtrados if t.get("cobrado"))
                utilidad = apostado - pagado
                resumen = {
                    "Tickets": str(len(filtrados)),
                    "Apostado": formato_monto(apostado),
                    "Pagado": formato_monto(pagado),
                    "Utilidad": formato_monto(utilidad),
                }
                self._generar_pdf(filtrados, hoy_str, ruta, titulo=f"CIERRE DE CAJA — {login}", resumen=resumen)
                try:
                    os.startfile(ruta)
                except Exception:
                    pass
        RoundedButton(sel_win, text="GENERAR PDF", bg=COLOR_VERDE, fg="white", font=self.f_normal_bold, padx=20, pady=8, cursor="hand2", command=_confirmar).pack(pady=10)

    def _generar_pdf(self, tickets, dia, ruta, titulo="CIERRE DE CAJA", resumen=None):
        # Usa el generador de PDF INTERNO (_PDFWriter) — sin dependencias externas.
        # Antes usaba reportlab, que no está instalado, y por eso los cierres fallaban.
        from tkinter import messagebox
        AZL = (30, 58, 138); GRS = (110, 110, 110); NEG = (20, 20, 20)
        MG = _PDFWriter.MARGIN
        try:
            p = _PDFWriter()
            p.row("StableTrack Pro", size=18, bold=True, rgb=AZL)
            p.row(titulo, size=12, bold=True, rgb=NEG)
            p.row(f"Fecha: {dia}", size=10, rgb=GRS)
            p.gap(4); p.hline(); p.gap(6)
            if resumen:
                for k, v in resumen.items():
                    p.cols([(MG, f"{k}:"), (MG + 170, str(v))], size=11, bold=True, fg_rgb=NEG)
                p.gap(4); p.hline(); p.gap(6)
            p.row("Detalle de tickets", size=11, bold=True, rgb=AZL)
            p.cols([(MG, "Código"), (MG + 150, "Tipo"), (MG + 300, "Monto"), (MG + 400, "Estado")],
                   size=9, bold=True, fg_rgb=GRS)
            p.gap(2)
            for t in tickets:
                p.check(24)
                estado = ("ANULADO" if t.get("anulado") else
                          "COBRADO" if t.get("cobrado") else
                          str(t.get("resultado", "pendiente")))
                p.cols([(MG, str(t.get("codigo", ""))[:20]),
                        (MG + 150, str(t.get("tipo", ""))[:18]),
                        (MG + 300, formato_monto(t.get("monto", 0))),
                        (MG + 400, estado)], size=9, fg_rgb=NEG)
            p.save(ruta)
            messagebox.showinfo("PDF generado", f"PDF guardado en:\n{ruta}", parent=self.root)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo generar el PDF: {e}", parent=self.root)

    def _estado_ticket_display(self, ticket):
        if ticket["anulado"]:     return "ANULADO",   self.T["texto_sec"]
        if ticket.get("cobrado"): return "COBRADO",   COLOR_AZUL
        r = ticket.get("resultado", "pendiente")
        if r == "reembolso":      return "REEMBOLSO", COLOR_NARANJA
        if r == "suspendida":     return "SUSPENDIDA", COLOR_NARANJA
        if r == "ganador":        return "PENDIENTE", COLOR_AMBAR
        if r == "perdedor":       return "PERDEDOR",  COLOR_ROJO
        if r == "vencido":        return "VENCIDO",   self.T["texto_sec"]
        return "ABIERTO", self.T["texto_sec"]

    def _abrir_modal_detalle(self, ticket):
        T = self.T
        # El detalle se abre DESDE el historial, así que debe ser transient del
        # HISTORIAL (no de la ventana principal). Si fuera transient de la principal,
        # al cerrar el detalle el foco volvía a la principal y el historial quedaba
        # detrás / parecía cerrarse. Con el padre correcto, solo se cierra el detalle.
        parent = self.root
        hv = getattr(self, "_ventana_historial", None)
        if hv is not None and hv.winfo_exists():
            parent = hv
        modal = tk.Toplevel(parent)
        modal.title(f"Detalle — {ticket['codigo']}")
        modal.configure(bg=T["app"])
        modal.resizable(False, False)
        modal.transient(parent)
        modal.grab_set()
        ancho, alto = 480, 480
        x = parent.winfo_x() + (parent.winfo_width()  - ancho) // 2
        y = parent.winfo_y() + (parent.winfo_height() - alto)  // 2
        modal.geometry(f"{ancho}x{alto}+{x}+{y}")
        tk.Label(modal, text="🎫 Detalle del ticket", bg=COLOR_AZUL, fg="white",
                 font=self.f_titulo, pady=10).pack(fill="x")
        _dcard = RoundedFrame(modal, radius=12, bg=T["panel"], bordecolor=T["borde"],
                              app_bg=T["app"], padx=16, pady=12)
        _dcard.pack(fill="both", expand=True, padx=16, pady=(12, 6))
        frame = _dcard.inner
        estado_txt, estado_color = self._estado_ticket_display(ticket)
        jugadas   = ticket.get("jugadas", 1)
        monto_lbl = (f"{formato_monto(ticket['apuesta_unitaria'])} × {jugadas} jugadas"
                     f" = {formato_monto(ticket['total_apuesta'])}"
                     if jugadas > 1 else formato_monto(ticket["monto"]))
        for etq, val, col in [
            ("Ticket #:",  ticket["codigo"],  T["titulo"]),
            ("Fecha:",     ticket["fecha"],   T["texto"]),
            ("Carrera:",   ticket["carrera"], T["texto"]),
            ("Tipo:",      ticket["tipo"],    T["texto"]),
            ("Caballos:", "\n".join(
                f"#{c['num']} {c['nombre']} ({_fmt_odds(c)})"
                for c in ticket["caballos"]), T["texto"]),
            ("Apuesta:",   monto_lbl,         T["texto"]),
            ("Premio est.", formato_monto(ticket["premio"]), T["premio"]),
            ("Estado:",    estado_txt,        estado_color),
        ]:
            row = tk.Frame(frame, bg=T["panel"])
            row.pack(fill="x", pady=2)
            tk.Label(row, text=etq, bg=T["panel"], fg=T["texto_sec"],
                     font=self.f_pequena, width=12, anchor="nw").pack(side="left")
            tk.Label(row, text=val, bg=T["panel"], fg=col,
                     font=self.f_normal, anchor="w", justify="left",
                     wraplength=320).pack(side="left")
        tk.Frame(frame, bg=T["borde"], height=1).pack(fill="x", pady=6)
        # Acciones del DUEÑO: puede cobrar o anular el ticket incluso DESPUÉS de que
        # la carrera ya corrió. Ambas piden la contraseña del dueño y se registran.
        acc = tk.Frame(modal, bg=T["app"]); acc.pack(fill="x", padx=16, pady=(0, 6))
        RoundedButton(acc, text="💰 Cobrar", font=self.f_normal_bold, bg=COLOR_VERDE,
                  fg="white", pady=9, cursor="hand2", app_bg=T["app"],
                  command=lambda: self._dueno_cobrar_ticket(ticket, modal)
                  ).pack(side="left", expand=True, fill="x", padx=(0, 4))
        RoundedButton(acc, text="✕ Anular", font=self.f_normal_bold, bg=COLOR_ROJO,
                  fg="white", pady=9, cursor="hand2", app_bg=T["app"],
                  command=lambda: self._dueno_anular_ticket(ticket, modal)
                  ).pack(side="left", expand=True, fill="x", padx=(4, 0))
        RoundedButton(modal, text="🗑  Solicitar eliminación al superadmin", font=self.f_normal_bold,
                  bg="#7C3AED", fg="white", pady=9, cursor="hand2",
                  command=lambda: self._dueno_solicitar_eliminacion(ticket, modal)
                  ).pack(fill="x", padx=16, pady=(4, 0))
        RoundedButton(modal, text="Cerrar", font=self.f_subtitulo,
                  bg=T["suave"], fg=T["texto"],
                  pady=10, cursor="hand2",
                  command=modal.destroy).pack(fill="x", padx=16, pady=(6, 14))

    # ── Acciones sensibles del dueño (requieren contraseña) ───────────────────
    def _pedir_clave_dueno(self, parent, motivo="esta acción") -> bool:
        """Pide y valida la contraseña del dueño contra la DB. Se usa para cobrar/
        anular tickets y para cerrar carreras manualmente."""
        from tkinter import simpledialog, messagebox
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            row = conn.execute("SELECT password FROM clientes WHERE id=?",
                               (self.cliente_id,)).fetchone()
            conn.close()
        except Exception:
            row = None
        real = row[0] if row else None
        clave = simpledialog.askstring(
            "Confirmar identidad",
            f"Ingresa tu contraseña de dueño para {motivo}:",
            show="*", parent=parent)
        if not clave:
            return False
        if real is not None and _verificar_password(clave, real):
            if _password_necesita_migrar(real):
                actualizar_cliente(self.cliente_id, password=clave)
            return True
        messagebox.showerror("Contraseña incorrecta",
                             "La contraseña no es correcta.", parent=parent)
        return False

    def _log_accion_dueno(self, accion, ticket, monto):
        """Deja rastro de las acciones sensibles del dueño (auditoría) — al
        archivo LOCAL y al Telegram privado del dueño (si lo conectó; si no,
        cae al chat de soporte, ver _alerta_tg_push)."""
        detalle = (f"{accion} · {ticket.get('codigo','')} "
                   f"(id {ticket.get('id','')}) · {formato_monto(monto)}")
        try:
            with open(os.path.join(_DIR, "acciones_dueno.log"), "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] cliente={self.cliente_id} · {detalle}\n")
        except Exception:
            pass
        try:
            threading.Thread(target=self._alerta_tg_push, args=(f"🔧 {detalle}",), daemon=True).start()
        except Exception:
            pass

    def _notificar_accion(self, accion, detalle=""):
        """Registro genérico (no-ticket) de una acción del dueño que cambia su
        configuración: cajeros, topes de pool, límites, locales, cuenta,
        hipódromos permitidos, etc. Mismo destino que _log_accion_dueno:
        archivo local de auditoría + Telegram privado del dueño."""
        texto = accion + (f" · {detalle}" if detalle else "")
        try:
            with open(os.path.join(_DIR, "acciones_dueno.log"), "a", encoding="utf-8") as f:
                f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] cliente={self.cliente_id} · {texto}\n")
        except Exception:
            pass
        try:
            threading.Thread(target=self._alerta_tg_push, args=(f"🔧 {texto}",), daemon=True).start()
        except Exception:
            pass

    def _post_accion_ticket(self, modal):
        """Cierra el modal y refresca panel e historial tras cobrar/anular."""
        try: modal.destroy()
        except Exception: pass
        try: self._refrescar_datos(forzar=True)
        except Exception: pass
        if getattr(self, "_hist_refrescar", None):
            try: self._hist_refrescar()
            except Exception: pass

    def _dueno_cobrar_ticket(self, ticket, modal):
        from tkinter import messagebox
        if ticket.get("anulado"):
            messagebox.showinfo("Cobrar", "Este ticket está anulado; no se puede cobrar.",
                                parent=modal); return
        if ticket.get("cobrado"):
            messagebox.showinfo("Cobrar", "Este ticket ya fue cobrado.", parent=modal); return
        if not self._pedir_clave_dueno(modal, "cobrar este ticket"):
            return
        premio = ticket.get("premio", 0) or 0
        if not messagebox.askyesno(
                "Cobrar ticket",
                f"¿Marcar como COBRADO el ticket {ticket['codigo']}?\n\n"
                f"Premio a pagar: {formato_monto(premio)}\n\n"
                "El dueño puede cobrar aunque la carrera ya haya corrido.",
                parent=modal):
            return
        ticket["cobrado"] = True
        update_ticket_status(ticket["id"], cobrado=True)
        self._log_accion_dueno("COBRO", ticket, premio)
        self._post_accion_ticket(modal)
        messagebox.showinfo("Cobrado",
                            f"Ticket {ticket['codigo']} marcado como cobrado.",
                            parent=self.root)

    def _dueno_anular_ticket(self, ticket, modal):
        from tkinter import messagebox
        if ticket.get("anulado"):
            messagebox.showinfo("Anular", "Este ticket ya está anulado.", parent=modal); return
        era_cobrado = bool(ticket.get("cobrado"))
        if not self._pedir_clave_dueno(modal, "anular este ticket"):
            return
        if not messagebox.askyesno(
                "Anular ticket",
                f"¿ANULAR el ticket {ticket['codigo']}?\n\n"
                + ("Este ticket ya estaba cobrado; al anularlo se revierte el cobro.\n\n"
                   if era_cobrado else "")
                + "El dueño puede anular aunque la carrera ya haya corrido.",
                parent=modal):
            return
        ticket["anulado"] = True
        if era_cobrado:
            ticket["cobrado"] = False
            update_ticket_status(ticket["id"], anulado=True, cobrado=False)
        else:
            update_ticket_status(ticket["id"], anulado=True)
        self._log_accion_dueno("ANULACION", ticket, 0)
        self._post_accion_ticket(modal)
        messagebox.showinfo("Anulado", f"Ticket {ticket['codigo']} anulado.",
                            parent=self.root)

    def _dueno_solicitar_eliminacion(self, ticket, modal):
        """Envía al equipo (por Telegram) una solicitud de eliminación del ticket. La
        eliminación definitiva la hace el superadmin. Requiere la clave del dueño."""
        from tkinter import messagebox
        if not self._pedir_clave_dueno(modal, "solicitar la eliminación de este ticket"):
            return
        if not messagebox.askyesno(
                "Solicitar eliminación",
                f"¿Enviar al equipo la solicitud de ELIMINAR el ticket {ticket['codigo']}?\n\n"
                "La eliminación definitiva la hace el superadmin; te avisamos por el chat de Soporte.",
                parent=modal):
            return
        cli = next((c for c in listar_clientes() if c["id"] == self.cliente_id), {}) or {}
        negocio = cli.get("nombre_negocio") or cli.get("usuario") or "Dueño"
        detalle = (f"{negocio} (cliente {self.cliente_id}) · Ticket {ticket.get('codigo','')} · "
                   f"Carrera {ticket.get('carrera','')} · {formato_monto(ticket.get('monto',0))} · "
                   f"Estado {self._estado_ticket_display(ticket)[0]}")
        # 1) Guardar en la BANDEJA del superadmin (siempre, aunque Telegram no esté configurado).
        crear_solicitud("eliminar_ticket", self.cliente_id, ticket.get("codigo", ""), detalle)
        # 2) Avisar por Telegram al chat de ACCIONES (el ruteo decide los destinos).
        notificar_evento_async("solicitud_eliminar", "🗑 SOLICITUD DE ELIMINACIÓN DE TICKET",
                               self.cliente_id, detalle)
        tok, chat = self._soporte_tg_cfg()
        self._log_accion_dueno("SOLICITUD ELIMINACION", ticket, 0)
        messagebox.showinfo(
            "Solicitud enviada",
            "Tu solicitud quedó registrada para el superadmin" +
            (" y le avisamos por Telegram." if (tok and chat) else ".") +
            "\nTe responderemos por el chat de Soporte.",
            parent=self.root)
        try:
            modal.destroy()
        except Exception:
            pass

    # (El cierre MANUAL de carreras por el dueño se eliminó a pedido de Danny: las
    #  carreras cierran automáticamente por Stake/TwinSpires/TVG. No debe cerrarse a mano.)

    # ── Cerrar carrera MANUAL (rediseñada según la foto de Danny) ─────────────
    def _ventana_cerrar_carrera(self):
        """Cierra una carrera (o un hipódromo entero) manualmente aunque la fuente aún
        no la haya cerrado. Requiere contraseña. Lo respetan también los cajeros."""
        from tkinter import messagebox
        T = self.T
        win = tk.Toplevel(self.root)
        win.title("Cerrar carrera")
        win.configure(bg=T["app"]); win.geometry("720x680"); win.grab_set()
        _maximizar_ventana(win)

        head_bar = tk.Frame(win, bg=T["app"]); head_bar.pack(fill="x", padx=22, pady=(16, 2))
        tk.Label(head_bar, text="Cerrar carrera", bg=T["app"], fg=T["texto"],
                 font=self.f_subtitulo).pack(side="left")
        tk.Button(head_bar, text="✕", bg=T["app"], fg=T["texto_sec"], relief="flat", bd=0,
                  font=("Segoe UI", 15), cursor="hand2", activebackground=T["app"],
                  activeforeground=T["texto"], command=win.destroy).pack(side="right")

        # ── Alcance del cierre: TODOS los locales (por defecto) o uno específico ──
        self._cc_local = None
        _locales_cc = listar_locales(self.cliente_id)
        alc = tk.Frame(win, bg=T["app"]); alc.pack(fill="x", padx=22, pady=(4, 0))
        tk.Label(alc, text="Alcance:", bg=T["app"], fg=T["texto_sec"],
                 font=self.f_normal_bold).pack(side="left", padx=(0, 8))
        _cc_opciones = {"Todos los locales": None}
        for _l in _locales_cc:
            _cc_opciones[_l["nombre"]] = _l["id"]
        self._cc_local_var = tk.StringVar(value="Todos los locales")
        def _cc_set_local(*_a):
            self._cc_local = _cc_opciones.get(self._cc_local_var.get())
            _pintar()
        from tkinter import ttk
        om = ttk.Combobox(alc, textvariable=self._cc_local_var,
                          values=list(_cc_opciones.keys()), state="readonly",
                          width=22, font=self.f_normal)
        om.pack(side="left", ipady=2)
        om.bind("<<ComboboxSelected>>", _cc_set_local)
        tk.Label(alc, text="  (dónde deja de aceptarse la carrera)", bg=T["app"],
                 fg=T["texto_sec"], font=self.f_pequena).pack(side="left")

        _PH = "Buscar hipódromo o número de carrera..."
        self._cc_buscar = tk.StringVar(value=_PH)
        self._cc_ph = True
        busc = tk.Frame(win, bg=T["suave"], highlightbackground=T["borde"], highlightthickness=1)
        busc.pack(fill="x", padx=22, pady=(6, 10))
        tk.Label(busc, text="🔍", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left", padx=(12, 4), pady=7)
        ent = tk.Entry(busc, textvariable=self._cc_buscar, relief="flat", bg=T["suave"],
                       fg=T["texto_sec"], insertbackground=T["texto"], font=self.f_normal)
        ent.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 12))

        def _clr_ph(e=None):
            if getattr(self, "_cc_ph", False):
                self._cc_ph = False; self._cc_buscar.set(""); ent.configure(fg=T["texto"])
        def _set_ph(e=None):
            if not self._cc_buscar.get():
                self._cc_ph = True; ent.configure(fg=T["texto_sec"]); self._cc_buscar.set(_PH)
        ent.bind("<FocusIn>", _clr_ph)
        ent.bind("<FocusOut>", _set_ph)
        self._cc_buscar.trace_add("write", lambda *a: _pintar())

        def _q():
            return "" if getattr(self, "_cc_ph", False) else self._cc_buscar.get().strip().lower()

        cont = tk.Frame(win, bg=T["app"]); cont.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        cv = tk.Canvas(cont, bg=T["app"], highlightthickness=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        lista = tk.Frame(cv, bg=T["app"]); _wid = cv.create_window((0, 0), window=lista, anchor="nw")
        lista.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))

        def _donde():
            return "TODOS los locales" if not self._cc_local else self._cc_local_var.get()

        def _cerrar(car, hip_nombre):
            donde = _donde()
            if not self._pedir_clave_dueno(win, f"cerrar la carrera #{car.get('numero','?')}"):
                return
            if not messagebox.askyesno("Cerrar carrera",
                    f"¿Cerrar la carrera #{car.get('numero','?')} de {hip_nombre}?\n\n"
                    f"Dejará de aceptar apuestas en: {donde}.", parent=win):
                return
            _cerrar_carrera_manual_local(car, self._cc_local)
            self._log_accion_dueno("CIERRE CARRERA",
                                   {"codigo": f"{hip_nombre} #{car.get('numero','?')} [{donde}]",
                                    "id": car.get("db_carrera_id") or car.get("id")}, 0)
            try: self._refrescar_datos(forzar=True)
            except Exception: pass
            _pintar()

        def _cerrar_hipodromo(h):
            donde = _donde()
            abiertas = [c for c in h.get("carreras", []) if estado_carrera(c) == "open"]
            if not abiertas:
                return
            if not self._pedir_clave_dueno(win, f"cerrar TODO {h.get('nombre','')}"):
                return
            if not messagebox.askyesno("Cerrar hipódromo completo",
                    f"¿Cerrar las {len(abiertas)} carreras abiertas de {h.get('nombre','')}?\n\n"
                    f"Dejará de aceptar apuestas en: {donde}.", parent=win):
                return
            for c in abiertas:
                _cerrar_carrera_manual_local(c, self._cc_local)
            self._log_accion_dueno("CIERRE HIPODROMO",
                                   {"codigo": f"{h.get('nombre', '')} [{donde}]", "id": ""}, 0)
            try: self._refrescar_datos(forzar=True)
            except Exception: pass
            _pintar()

        def _suspender(car, hip_nombre):
            donde = _donde()
            if not self._pedir_clave_dueno(win, f"SUSPENDER la carrera #{car.get('numero','?')}"):
                return
            if not messagebox.askyesno("Suspender carrera",
                    f"¿Marcar SUSPENDIDA la carrera #{car.get('numero','?')} de {hip_nombre}?\n\n"
                    f"Se DEVUELVE el dinero (reembolso) de los tickets en: {donde}. "
                    "Deja de aceptar apuestas ahí. Úsalo cuando la carrera se "
                    "cancela/abandona.", parent=win):
                return
            _suspender_carrera_manual_local(car, hip_nombre, self._cc_local)
            self._log_accion_dueno("SUSPENSION CARRERA",
                                   {"codigo": f"{hip_nombre} #{car.get('numero','?')} [{donde}]", "id": ""}, 0)
            try: self._refrescar_datos(forzar=True)
            except Exception: pass
            _pintar()

        def _btn_rojo(parent, text, cmd):
            return RoundedButton(parent, text=text, bg=COLOR_ROJO, outline=True,
                                 font=self.f_pequena, padx=16, pady=5, cursor="hand2",
                                 command=cmd)

        def _render_hip(h, nombre, abiertas, cerradas_loc, suspendidas_loc):
            card = RoundedFrame(lista, radius=14, bg=T["panel"], bordecolor=T["borde"],
                                app_bg=T["app"], padx=14, pady=12)
            card.pack(fill="x", pady=8, padx=8)
            head = tk.Frame(card.inner, bg=T["panel"]); head.pack(fill="x")
            # Barra de acento azul + nombre en azul (menos gris, más contraste).
            tk.Frame(head, bg=COLOR_AZUL, width=4, height=22).pack(side="left", padx=(0, 8))
            tk.Label(head, text=nombre, bg=T["panel"], fg=COLOR_AZUL,
                     font=self.f_subtitulo, anchor="w").pack(side="left")
            _btn_rojo(head, "Cerrar todo",
                      lambda hh=h: _cerrar_hipodromo(hh)).pack(side="right")
            tk.Frame(card.inner, bg=T["app"], height=8).pack(fill="x")
            for c in sorted(abiertas, key=lambda x: x.get("numero", 0)):
                fila = tk.Frame(card.inner, bg=T["suave"]); fila.pack(fill="x", pady=4, ipady=6)
                clave_c = f"{_clave_carrera(c)}|{self._cc_local}"
                cerr_aqui = bool(self._cc_local) and (clave_c in cerradas_loc)
                susp_aqui = bool(self._cc_local) and (clave_c in suspendidas_loc)
                tk.Label(fila, text="●", bg=T["suave"],
                         fg=("#9CA3AF" if (cerr_aqui or susp_aqui) else COLOR_VERDE),
                         font=self.f_pequena).pack(side="left", padx=(12, 8))
                hora = c.get("hora", "") or ""
                txt = f"Carrera {c.get('numero','?')}" + (f"  -  {hora}" if hora else "")
                if susp_aqui:
                    txt += "  ·  suspendida en este local"
                elif cerr_aqui:
                    txt += "  ·  cerrada en este local"
                tk.Label(fila, text=txt, bg=T["suave"],
                         fg=("#9CA3AF" if (cerr_aqui or susp_aqui) else T["texto"]),
                         font=self.f_normal, anchor="w").pack(side="left")
                if not cerr_aqui and not susp_aqui:
                    _btn_rojo(fila, "Cerrar",
                              lambda car=c, hn=nombre: _cerrar(car, hn)).pack(side="right", padx=(0, 10))
                if not susp_aqui:
                    RoundedButton(fila, text="Suspender", bg=COLOR_AMBAR, fg="white",
                              font=self.f_pequena, padx=8, pady=3, cursor="hand2", app_bg=T["suave"],
                              command=lambda car=c, hn=nombre: _suspender(car, hn)).pack(side="right", padx=(0, 4))

        def _pintar():
            # Cancela un render por lotes pendiente (p.ej. al teclear en el buscador o cambiar alcance).
            job = getattr(self, "_cc_render_job", None)
            if job:
                try: win.after_cancel(job)
                except Exception: pass
            self._cc_render_job = None
            for w in lista.winfo_children():
                w.destroy()
            q = _q()
            # Solo los hipódromos PERMITIDOS (None/vacío = todos). Además de ser lo
            # correcto, achica mucho el trabajo (menos estado_carrera → abre más rápido).
            _perm = _cargar_config().get("hipodromos_permitidos") or None
            _perm_set = set(_perm) if _perm else None
            cerradas_loc = _cargar_cierres_locales()   # se lee UNA vez, no por hipódromo
            suspendidas_loc = _cargar_suspendidas_locales()
            # Prefiltra (rápido) qué hipódromos mostrar; el pintado pesado se hace por lotes.
            pendientes = []
            for h in HIPODROMOS:
                if _perm_set is not None and h.get("codigo") not in _perm_set:
                    continue
                nombre = h.get("nombre", "")
                abiertas = [c for c in h.get("carreras", []) if estado_carrera(c) == "open"]
                if not abiertas:
                    continue
                if q and q not in nombre.lower():
                    abiertas = [c for c in abiertas if q in str(c.get("numero", "")).lower()]
                    if not abiertas:
                        continue
                pendientes.append((h, nombre, abiertas))
            if not pendientes:
                empty = RoundedFrame(lista, radius=14, bg=T["panel"], bordecolor=T["borde"],
                                     app_bg=T["app"], padx=14, pady=20)
                empty.pack(fill="x", pady=8, padx=8)
                msg = ("No hay carreras que coincidan con la búsqueda."
                       if q else "No hay carreras abiertas en este momento.")
                tk.Label(empty.inner, text=msg, bg=T["panel"], fg=T["texto_sec"],
                         font=self.f_normal).pack(anchor="w")
                return
            # Render POR LOTES: la ventana aparece al instante y se va llenando sin congelarse.
            _cola = list(pendientes)
            def _lote():
                self._cc_render_job = None
                for _ in range(3):          # 3 hipódromos por tanda
                    if not _cola:
                        return
                    h, nombre, abiertas = _cola.pop(0)
                    try:
                        _render_hip(h, nombre, abiertas, cerradas_loc, suspendidas_loc)
                    except tk.TclError:
                        return              # la ventana se cerró a mitad
                if _cola:
                    self._cc_render_job = win.after(1, _lote)
            _lote()

        _pintar()


    def _ver_historial(self):
        from tkinter import Toplevel, Text, Scrollbar, Canvas, Frame, StringVar, IntVar, messagebox, filedialog
        from tkinter import ttk

        win = Toplevel(self.root)
        win.title("Historial de Tickets")
        win.geometry("1200x750")
        win.configure(bg=self.T["app"])
        win.grab_set()
        _maximizar_ventana(win)

        tk.Label(win, text="📋 Historial de tickets", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=10).pack(fill="x")

        # ── Panel de filtros ──
        filtro_frame = tk.Frame(win, bg=self.T["panel"], highlightbackground=self.T["borde"],
                                highlightthickness=1)
        filtro_frame.pack(fill="x", padx=12, pady=(8, 4))

        # Fila 1: Período + Fechas
        row1 = tk.Frame(filtro_frame, bg=self.T["panel"])
        row1.pack(fill="x", pady=(0, 4))

        tk.Label(row1, text="Período:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(0, 4))
        periodo_var = IntVar(value=0)
        periodos = [("Hoy", 0), ("Ayer", 1), ("Semana", 2), ("Mes", 3), ("Año", 4)]
        for txt, val in periodos:
            tk.Radiobutton(row1, text=txt, variable=periodo_var, value=val,
                           bg=self.T["panel"], fg=self.T["texto"], font=self.f_normal,
                           selectcolor=self.T["suave"]).pack(side="left", padx=4)

        tk.Label(row1, text="Desde:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(20, 4))
        fecha_desde = StringVar(value="")
        tk.Entry(row1, textvariable=fecha_desde, font=self.f_normal, width=12, relief="solid",
                 bd=1, bg=self.T["suave"], fg=self.T["texto"], insertbackground=self.T["texto"]
                 ).pack(side="left", padx=4, ipady=3)
        RoundedButton(row1, text="📅", font=self.f_normal, bg=self.T["suave"], fg=self.T["texto"],
                  padx=8, pady=3, app_bg=self.T["panel"],
                  cursor="hand2", command=lambda: self._elegir_fecha(fecha_desde)).pack(side="left")

        tk.Label(row1, text="Hasta:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(10, 4))
        fecha_hasta = StringVar(value="")
        tk.Entry(row1, textvariable=fecha_hasta, font=self.f_normal, width=12, relief="solid",
                 bd=1, bg=self.T["suave"], fg=self.T["texto"], insertbackground=self.T["texto"]
                 ).pack(side="left", padx=4, ipady=3)
        RoundedButton(row1, text="📅", font=self.f_normal, bg=self.T["suave"], fg=self.T["texto"],
                  padx=8, pady=3, app_bg=self.T["panel"],
                  cursor="hand2", command=lambda: self._elegir_fecha(fecha_hasta)).pack(side="left")

        # Fila 2: Estado + Tipo + Hipódromo + Cajero + Buscador
        row2 = tk.Frame(filtro_frame, bg=self.T["panel"])
        row2.pack(fill="x", pady=(4, 0))

        tk.Label(row2, text="Estado:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(0, 4))
        estado_var = StringVar(value="Todos")
        estados = ["Todos", "Abierto", "Pendiente", "Cobrado", "Perdedor",
                   "Reembolso", "Suspendida", "Vencido", "Anulado"]
        cb_estado = ttk.Combobox(row2, textvariable=estado_var, values=estados,
                                 state="readonly", width=12, font=self.f_normal)
        cb_estado.pack(side="left", padx=4)

        tk.Label(row2, text="Tipo:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(10, 4))
        tipo_var = StringVar(value="Todos")
        tipos = ["Todos", "Ganador", "Place", "Show", "Exacta", "Trifecta", "Superfecta", "Quinela", "Pick3", "Pick4", "Pick5", "Pick6"]
        cb_tipo = ttk.Combobox(row2, textvariable=tipo_var, values=tipos,
                               state="readonly", width=14, font=self.f_normal)
        cb_tipo.pack(side="left", padx=4)

        tk.Label(row2, text="Hipódromo:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(10, 4))
        # Solo los hipódromos PERMITIDOS para este negocio (None = sin restricción,
        # todos). Antes listaba TODOS los de la tarjeta en vivo de TVG, incluidos
        # los que este dueño tiene desactivados en "Hipódromos permitidos".
        _perm_hist = _cargar_config().get("hipodromos_permitidos") or None
        _perm_hist_set = set(_perm_hist) if _perm_hist else None
        hips = [h.get("nombre", "") for h in HIPODROMOS
                if _perm_hist_set is None or h.get("codigo") in _perm_hist_set]
        var_hip = StringVar(value="Todos")
        cb_hip = ttk.Combobox(row2, textvariable=var_hip, values=["Todos"] + hips,
                              state="readonly", width=22, font=self.f_normal)
        cb_hip.pack(side="left", padx=4)

        tk.Label(row2, text="Cajero:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(10, 4))
        cajeros = listar_cajeros(self.cliente_id)
        opciones_caja = ["Todos"] + [f"{login} — {(d.get('nombre',login) if isinstance(d,dict) else str(d))}" for login, d in cajeros.items()]
        var_caja = StringVar(value="Todos")
        cb_caja = ttk.Combobox(row2, textvariable=var_caja, values=opciones_caja,
                               state="readonly", width=28, font=self.f_normal)
        cb_caja.pack(side="left", padx=4)

        tk.Label(row2, text="Buscar:", bg=self.T["panel"], fg=self.T["texto"],
                 font=self.f_normal).pack(side="left", padx=(10, 4))
        busqueda_var = StringVar()
        tk.Entry(row2, textvariable=busqueda_var, font=self.f_normal, width=18, relief="flat"
                 ).pack(side="left", padx=4, ipady=2)

        # Resumen (barra con acento azul)
        resumen_frame = tk.Frame(win, bg="#EFF6FF", highlightbackground=self.T["borde"],
                                 highlightthickness=1)
        resumen_frame.pack(fill="x", padx=12, pady=(6, 4))
        self._lbl_resumen_hist = tk.Label(resumen_frame, text="", bg="#EFF6FF",
                                           fg=COLOR_AZUL, font=self.f_normal_bold)
        self._lbl_resumen_hist.pack(anchor="w", padx=10, pady=7)

        # Tabla
        tree_frame = tk.Frame(win, bg=self.T["panel"])
        tree_frame.pack(fill="both", expand=True, padx=12, pady=8)

        scroll_y = Scrollbar(tree_frame)
        scroll_y.pack(side="right", fill="y")
        scroll_x = Scrollbar(tree_frame, orient="horizontal")
        scroll_x.pack(side="bottom", fill="x")

        # SOLO en el perfil del DUEÑO el historial muestra el PIN de cobro/anulación
        # (para poder ubicar el ticket físico fácilmente).
        # Orden pedido por Danny: Hipódromo, Apuesta, Carrera, Monto, Estado
        # (antes no había columna de Hipódromo aquí y la carrera quedaba de última).
        cols = ("codigo", "pin", "cajero", "id_caja", "fecha", "hipodromo", "tipo", "carrera", "monto", "estado")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings",
                            yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        scroll_y.config(command=tree.yview)
        scroll_x.config(command=tree.xview)

        tree.heading("codigo", text="CÓDIGO", anchor="w")
        tree.heading("pin", text="PIN", anchor="w")
        tree.heading("cajero", text="CAJERO", anchor="w")
        tree.heading("id_caja", text="ID CAJA", anchor="center")
        tree.heading("fecha", text="FECHA", anchor="w")
        tree.heading("hipodromo", text="HIPÓDROMO", anchor="w")
        tree.heading("tipo", text="APUESTA", anchor="w")
        tree.heading("monto", text="MONTO", anchor="e")
        tree.heading("estado", text="ESTADO", anchor="w")
        tree.heading("carrera", text="CARRERA", anchor="center")
        tree.column("codigo", width=170, anchor="w")
        tree.column("pin", width=90, anchor="w")
        tree.column("cajero", width=150, anchor="w")
        tree.column("id_caja", width=80, anchor="center")
        tree.column("fecha", width=210, anchor="w")
        tree.column("hipodromo", width=150, anchor="w")
        tree.column("tipo", width=150, anchor="w")
        tree.column("monto", width=150, anchor="e")
        tree.column("estado", width=190, anchor="w")
        tree.column("carrera", width=80, anchor="center")
        tree.pack(fill="both", expand=True)
        _hist_style = ttk.Style()
        _hist_style.configure("Hist.Treeview", background=self.T["panel"],
                              fieldbackground=self.T["panel"], foreground=self.T["texto"],
                              rowheight=26, font=self.f_normal)
        _hist_style.configure("Hist.Treeview.Heading", font=self.f_normal_bold)
        tree.configure(style="Hist.Treeview")
        # Colores por estado (pedido de Danny): verde = plata a favor (el cliente
        # perdió), rojo = plata que debemos (ganó y falta pagarle), negro = todavía
        # no se sabe (carrera sin correr). Ver COLORES_ESTADO_HISTORIAL.
        tree.tag_configure("cobrado",    foreground=COLORES_ESTADO_HISTORIAL["COBRADO"])
        tree.tag_configure("anulado",    foreground=COLORES_ESTADO_HISTORIAL["ANULADO"])
        tree.tag_configure("perdedor",   foreground=COLORES_ESTADO_HISTORIAL["PERDEDOR"])
        tree.tag_configure("ganador",    foreground=COLORES_ESTADO_HISTORIAL["PENDIENTE"])
        tree.tag_configure("reembolso",  foreground=COLORES_ESTADO_HISTORIAL["REEMBOLSO"])
        tree.tag_configure("suspendida", foreground=COLORES_ESTADO_HISTORIAL["SUSPENDIDA"])
        tree.tag_configure("vencido",    foreground=COLORES_ESTADO_HISTORIAL["VENCIDO"])
        tree.tag_configure("abierto",    foreground=COLORES_ESTADO_HISTORIAL["ABIERTO"])
        # Filas alternas en naranja, igual que el historial de Cajero (solo el
        # fondo: el color de texto por estado arriba sigue mandando cuando aplica).
        tree.tag_configure("par",   background="#FFF2E0")
        tree.tag_configure("impar", background="#FCD9A8")

        local = self.local_seleccionado
        tickets_base = [t for t in self.tickets if t.get("cliente_id", 1) == self.cliente_id]
        if local:
            # Incluye tickets sin local_id asignado (None): pertenecen al local del
            # cliente. Si no, el historial sale vacío y no se puede abrir un ticket.
            tickets_base = [t for t in tickets_base if t.get("local_id") in (local, None)]

        def _aplicar_filtros():
            tree.delete(*tree.get_children())
            periodo = periodo_var.get()
            estado_f = estado_var.get()
            tipo_f = tipo_var.get()
            hip_f = var_hip.get()
            caja_f = var_caja.get()
            busqueda = busqueda_var.get().strip().lower()
            login_sel = caja_f.split(" — ")[0] if " — " in caja_f else None
            ahora = datetime.now()
            filtrados = []
            for t in tickets_base:
                dt = self._parse_fecha(t.get("fecha", ""))
                if dt == datetime.min:
                    continue

                # Período — si el dueño escribió una fecha propia (Desde/Hasta),
                # esa fecha manda y el radio de arriba se ignora: no hace falta
                # un modo "Personalizado" aparte, llenar las fechas ya alcanza.
                tiene_fecha_propia = bool(fecha_desde.get().strip() or fecha_hasta.get().strip())
                if tiene_fecha_propia:
                    if fecha_desde.get():
                        try:
                            fd = datetime.strptime(fecha_desde.get(), "%Y-%m-%d")
                            if dt < fd:
                                continue
                        except ValueError:
                            pass
                    if fecha_hasta.get():
                        try:
                            fh = datetime.strptime(fecha_hasta.get(), "%Y-%m-%d")
                            if dt > fh:
                                continue
                        except ValueError:
                            pass
                elif periodo == 0:
                    if dt.strftime("%Y-%m-%d") != ahora.strftime("%Y-%m-%d"):
                        continue
                elif periodo == 1:
                    ayer = ahora - timedelta(days=1)
                    if dt.strftime("%Y-%m-%d") != ayer.strftime("%Y-%m-%d"):
                        continue
                elif periodo == 2:
                    ini = ahora - timedelta(days=6)
                    if not (ini <= dt <= ahora):
                        continue
                elif periodo == 3:
                    ini = ahora - timedelta(days=29)
                    if not (ini <= dt <= ahora):
                        continue
                elif periodo == 4:
                    if dt.year != ahora.year:
                        continue

                # Estado — mismas 7 categorías que la columna ESTADO de la tabla
                # (misma prioridad que _estado_ticket_display: anulado > cobrado
                # > resultado). Antes "Perdedores" comparaba contra "GANADO"
                # (mayúsculas) que nunca coincide con el valor real "ganador" —
                # dejaba pasar tickets ganadores sin cobrar como si fueran perdedores.
                if estado_f == "Abierto" and not (not t["anulado"] and not t.get("cobrado")
                        and t.get("resultado", "pendiente") == "pendiente"):
                    continue
                elif estado_f == "Pendiente" and not (not t["anulado"] and not t.get("cobrado")
                        and t.get("resultado") == "ganador"):
                    continue
                elif estado_f == "Cobrado" and not (not t["anulado"] and t.get("cobrado")):
                    continue
                elif estado_f == "Perdedor" and not (not t["anulado"] and t.get("resultado") == "perdedor"):
                    continue
                elif estado_f == "Reembolso" and not (not t["anulado"] and t.get("resultado") == "reembolso"):
                    continue
                elif estado_f == "Suspendida" and not (not t["anulado"] and t.get("resultado") == "suspendida"):
                    continue
                elif estado_f == "Vencido" and not (not t["anulado"] and t.get("resultado") == "vencido"):
                    continue
                elif estado_f == "Anulado" and not t["anulado"]:
                    continue

                # Tipo
                if tipo_f != "Todos" and t.get("tipo") != tipo_f:
                    continue

                # Hipódromo
                if hip_f != "Todos":
                    track_nombre = next((h.get("nombre", "") for h in HIPODROMOS if h.get("codigo") == t.get("track_codigo")), "")
                    if track_nombre != hip_f:
                        continue

                # Cajero
                if login_sel and t.get("caja_id") != login_sel:
                    continue

                # Búsqueda
                if busqueda:
                    texto_busqueda = f"{t.get('codigo', '')} {t.get('pin', '')} {t.get('tipo', '')} {' '.join(c.get('nombre', '') for c in t.get('caballos', []))}".lower()
                    if busqueda not in texto_busqueda:
                        continue

                filtrados.append(t)

            for idx, t in enumerate(sorted(filtrados, key=lambda x: x.get("fecha", ""), reverse=True), start=1):
                estado = self._estado_ticket_display(t)[0]   # mismas etiquetas que el cajero
                r = t.get("resultado", "")
                _tag = ("anulado" if t["anulado"] else
                        "cobrado" if t.get("cobrado") else
                        "reembolso" if r == "reembolso" else
                        "suspendida" if r == "suspendida" else
                        "vencido" if r == "vencido" else
                        "perdedor" if r == "perdedor" else
                        "ganador" if r == "ganador" else "abierto")
                _paridad = "par" if idx % 2 else "impar"
                login_t = t.get("caja_id", "")
                dd_t = cajeros.get(login_t)
                nombre_caja = (dd_t.get("nombre", login_t) if isinstance(dd_t, dict) else login_t) or "—"
                id_caja = t.get("caja_num", 0) or 0
                numero_c = _num_carrera_ticket(t)
                tree.insert("", "end", tags=(_paridad, _tag), values=(
                    t.get("codigo", ""),
                    t.get("pin", ""),
                    nombre_caja,
                    f"{id_caja:04d}",
                    t.get("fecha", "")[:19],
                    t.get("hipodromo", ""),
                    t.get("tipo", ""),
                    f"#{numero_c}" if numero_c else "—",
                    formato_monto(t.get("monto", 0)),
                    estado,
                ))

            # Actualizar resumen
            apostado = sum(t["monto"] for t in filtrados)
            pagado = sum(t["premio"] for t in filtrados if t.get("cobrado"))
            utilidad = apostado - pagado
            self._lbl_resumen_hist.configure(
                text=f"Tickets: {len(filtrados)}   |   Apostado: {formato_monto(apostado)}   |   Pagado: {formato_monto(pagado)}   |   Utilidad: {formato_monto(utilidad)}"
            )
            return filtrados

        def _exportar_historial_pdf():
            filtrados = _aplicar_filtros()
            if not filtrados:
                messagebox.showinfo("Sin datos", "No hay tickets para el filtro seleccionado.", parent=win)
                return
            fecha_str = datetime.now().strftime("%Y-%m-%d")
            nombre = f"historial_{fecha_str}.pdf"
            ruta = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")], initialfile=nombre, title="Guardar Historial (PDF)", parent=win)
            if ruta:
                apostado = sum(t["monto"] for t in filtrados)
                pagado = sum(t["premio"] for t in filtrados if t.get("cobrado"))
                utilidad = apostado - pagado
                resumen = {
                    "Tickets": str(len(filtrados)),
                    "Apostado": formato_monto(apostado),
                    "Pagado": formato_monto(pagado),
                    "Utilidad": formato_monto(utilidad),
                }
                self._generar_pdf(filtrados, fecha_str, ruta, titulo="HISTORIAL DE TICKETS", resumen=resumen)

        def _abrir_detalle_ticket(event):
            item = tree.selection()
            if not item:
                return
            valores = tree.item(item, "values")
            codigo = valores[0]
            ticket = next((t for t in tickets_base if t.get("codigo") == codigo), None)
            if ticket:
                try:
                    self._abrir_modal_detalle(ticket)
                except Exception:
                    pass

        tree.bind("<Double-Button-1>", _abrir_detalle_ticket)
        # Permite que las acciones de cobro/anulación del dueño repinten este historial.
        self._hist_refrescar = _aplicar_filtros

        # Filtros EN VIVO: cualquier cambio repinta al instante (sin botón "Aplicar").
        for _v in (periodo_var, estado_var, tipo_var, var_hip, var_caja, busqueda_var):
            _v.trace_add("write", lambda *a: _aplicar_filtros())

        # Escribir (o elegir con el 📅) una fecha en "Desde"/"Hasta" ya filtra por
        # sí sola — no existe un modo "Personalizado" aparte que haya que activar.
        fecha_desde.trace_add("write", lambda *a: _aplicar_filtros())
        fecha_hasta.trace_add("write", lambda *a: _aplicar_filtros())

        btn_frame = tk.Frame(win, bg=self.T["panel"])
        btn_frame.pack(fill="x", padx=12, pady=(0, 8))
        RoundedButton(btn_frame, text="📄  Exportar PDF", bg=COLOR_VERDE, fg="white",
                  font=self.f_normal_bold, padx=14, pady=6, cursor="hand2",
                  command=_exportar_historial_pdf).pack(side="left", padx=(0, 8))
        RoundedButton(btn_frame, text="Cerrar", bg=COLOR_ROJO, fg="white",
                  font=self.f_normal_bold, padx=14, pady=6, cursor="hand2",
                  command=win.destroy).pack(side="right")

        _aplicar_filtros()

    # ── Gestión de cajeros ──
    def _agregar_cajero(self):
        from tkinter import messagebox
        local = self.local_seleccionado
        if not local:
            messagebox.showinfo("Selecciona local", "Elige un local primero.", parent=self.root)
            return
        limite = (next((l["limite_cajeros"] for l in listar_locales(self.cliente_id)
                        if l["id"] == local), 3) or 3)
        if contar_cajeros_local(local) >= limite:
            messagebox.showinfo("Límite", f"Este local permite máximo {limite} cajeros.",
                                parent=self.root)
            return
        dlg = tk.Toplevel(self.root); dlg.title("Agregar cajero")
        dlg.configure(bg=self.T["panel"]); dlg.resizable(False, False); dlg.grab_set()
        tk.Label(dlg, text="NUEVO CAJERO", bg=COLOR_AZUL, fg="white", font=self.f_subtitulo,
                 pady=8).pack(fill="x")
        f = tk.Frame(dlg, bg=self.T["panel"], padx=20, pady=12); f.pack()
        login_prev = proximo_login_cajero(self.cliente_id)
        v_nom = tk.StringVar(); v_pw = tk.StringVar(value="1234")
        v_user = tk.StringVar(value=login_prev)   # usuario de acceso (sugerido = CAJ00x)
        tk.Label(f, text="Nombre:", bg=self.T["panel"], fg=self.T["texto"], font=self.f_normal,
                 anchor="e", width=16).grid(row=0, column=0, sticky="e", pady=4, padx=(0, 6))
        tk.Entry(f, textvariable=v_nom, font=self.f_normal, width=24, relief="flat"
                 ).grid(row=0, column=1, pady=4, ipady=3)
        tk.Label(f, text="Usuario de acceso:", bg=self.T["panel"], fg=self.T["texto"], font=self.f_normal,
                 anchor="e", width=16).grid(row=1, column=0, sticky="e", pady=4, padx=(0, 6))
        tk.Entry(f, textvariable=v_user, font=self.f_normal, width=24, relief="flat"
                 ).grid(row=1, column=1, pady=4, ipady=3)
        tk.Label(f, text="Contraseña:", bg=self.T["panel"], fg=self.T["texto"], font=self.f_normal,
                 anchor="e", width=16).grid(row=2, column=0, sticky="e", pady=4, padx=(0, 6))
        tk.Entry(f, textvariable=v_pw, font=self.f_normal, width=24, relief="flat", show="•"
                 ).grid(row=2, column=1, pady=4, ipady=3)
        cn_prev = _caja_num_aleatorio()
        tk.Label(dlg, text=f"Caja: {login_prev}  ·  ID interno: {cn_prev:04d}  (van en los tickets).\n"
                 "El «usuario de acceso» es solo para entrar y es único; puede ser distinto de la caja.",
                 bg=self.T["panel"], fg=COLOR_VERDE_OSCURO, font=self.f_pequena,
                 justify="left").pack(padx=20, pady=(2, 6))
        def _crear():
            nombre = v_nom.get().strip()
            if not nombre:
                return
            user = v_user.get().strip()
            if not user:
                messagebox.showerror("Usuario", "Escribe el usuario de acceso.", parent=dlg); return
            if usuario_login_existe(user):
                messagebox.showerror("Usuario",
                    f"El usuario de acceso «{user}» ya existe. Elige otro.", parent=dlg); return
            if not messagebox.askyesno("Confirmar", f"¿Crear cajero '{nombre}'?", parent=dlg):
                return
            login = crear_cajero(self.cliente_id, nombre, v_pw.get().strip() or "1234", local,
                                 usuario_login=user)
            if login:
                self._notificar_accion("Cajero nuevo", f"{nombre} [{login}] · usuario: {user}")
                dlg.destroy(); self._refrescar_datos()
            else:
                messagebox.showerror("Usuario", "No se pudo crear (¿usuario de acceso repetido?).",
                                     parent=dlg)
        RoundedButton(dlg, text="CREAR CAJERO", bg=COLOR_VERDE, fg="white",
                  font=self.f_subtitulo, pady=8, cursor="hand2", command=_crear
                  ).pack(fill="x", padx=20, pady=(6, 14))

    # Nota: la gestión de cajeros (agregar, editar nombre/clave/comisión, activar,
    # eliminar y ver rendimiento) vive en la vista inline "Cajeros" (_vista_cajeros
    # + _estadisticas_cajero). Las ventanas Toplevel antiguas se eliminaron para no
    # duplicar la funcionalidad.

    def _ventana_hipodromos_permitidos(self):
        T = self.T
        win = tk.Toplevel(self.root)
        win.title("Hipódromos permitidos")
        win.geometry("1100x760"); win.configure(bg=T["app"]); win.grab_set()
        try: win.state("zoomed")
        except Exception: pass

        tk.Label(win, text="🏇 Hipódromos permitidos", bg=COLOR_AZUL, fg="white",
                 font=self.f_subtitulo, pady=10).pack(fill="x")
        tk.Label(win, text="Verde = se aceptan apuestas.  Gris = desactivado.  Toca un hipódromo "
                 "para prender/apagar. Están agrupados por país.",
                 bg=T["app"], fg=T["texto_sec"], font=self.f_pequena,
                 wraplength=1000, justify="left").pack(fill="x", padx=14, pady=(8, 4))
        # Acceso a los TOPES DE POOL por hipódromo desde la propia sección de hipódromos.
        RoundedButton(win, text="📊  Topes de pool y exposición por hipódromo",
                  bg=COLOR_AZUL, fg="white", font=self.f_pequena, app_bg=T["app"],
                  padx=12, pady=7, cursor="hand2",
                  command=lambda: self._panel_topes_pool(win)
                  ).pack(anchor="w", padx=14, pady=(0, 6))

        cfg = _cargar_config()
        permitidos = set(cfg.get("hipodromos_permitidos") or [])
        por_cajero = dict(cfg.get("hipodromos_por_cajero") or {})
        restringidos = set()
        for lst in por_cajero.values():
            restringidos.update(lst or [])

        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            rows = conn.execute("SELECT codigo, nombre, pais FROM hipodromos ORDER BY nombre").fetchall()
            conn.close()
        except Exception:
            rows = []

        self._hip_vars = {}
        datos = []  # (cod, nom, pais_grp)
        for cod, nom, pais in rows:
            estado = "todos" if (not permitidos or cod in permitidos) else "ninguno"
            if cod in restringidos and cod not in permitidos:
                estado = "parcial"
            self._hip_vars[cod] = tk.StringVar(value=estado)
            datos.append((cod, nom, _pais_hipodromo(nom, pais)))

        # ── Buscador ── (con borde visible: en tema claro el fondo suave se perdía)
        barra = tk.Frame(win, bg=T["suave"], highlightbackground=T["borde"], highlightthickness=1)
        barra.pack(fill="x", padx=14, pady=(2, 8))
        tk.Label(barra, text="🔍", bg=T["suave"], fg=T["texto_sec"],
                 font=self.f_normal).pack(side="left", padx=(10, 4), pady=6)
        v_busq = tk.StringVar()
        tk.Entry(barra, textvariable=v_busq, font=self.f_normal, relief="flat", bg=T["suave"],
                 fg=T["texto"], insertbackground=T["texto"]).pack(side="left", fill="x",
                 expand=True, ipady=6, padx=(0, 10))

        # ── Grilla scrolleable, agrupada por país, con botones verde/gris ──
        cont = tk.Frame(win, bg=T["app"]); cont.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        cv = tk.Canvas(cont, bg=T["app"], highlightthickness=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        lista = tk.Frame(cv, bg=T["app"]); _wid = cv.create_window((0, 0), window=lista, anchor="nw")
        lista.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))

        ORDEN = ["Estados Unidos", "Canadá", "Resto del mundo"]
        NCOL = 3

        def _color(sv):
            s = sv.get()
            if s == "ninguno":
                return (T["suave"], T["texto_sec"])
            if s == "parcial":
                return (COLOR_AMBAR, "white")
            return (COLOR_VERDE, "white")

        def _round_rect(cv, x1, y1, x2, y2, r, **kw):
            pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
                   x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
            return cv.create_polygon(pts, smooth=True, **kw)

        def _hip_pill(parent, text, cod):
            """Botón redondeado (pill) verde/gris/ámbar dibujado en Canvas."""
            sv = self._hip_vars[cod]
            pill = tk.Canvas(parent, height=36, bg=T["app"], highlightthickness=0, cursor="hand2")

            def _repaint(*_):
                pill.delete("all")
                w = pill.winfo_width() or 220
                bg, fg = _color(sv)
                _round_rect(pill, 2, 2, w - 2, 33, 11, fill=bg, outline=bg)
                pill.create_text(14, 18, text=text, fill=fg, anchor="w", font=self.f_normal_bold)

            def _click(e=None):
                sv.set("ninguno" if sv.get() != "ninguno" else "todos")
                _repaint()
            pill.bind("<Button-1>", _click)
            pill.bind("<Configure>", _repaint)
            return pill

        def _pintar(*_):
            for w in lista.winfo_children():
                w.destroy()
            filtro = v_busq.get().strip().lower()
            grupos = {p: [] for p in ORDEN}
            for cod, nom, pais_grp in datos:
                if filtro and filtro not in nom.lower() and filtro not in cod.lower():
                    continue
                grupos.setdefault(pais_grp, []).append((cod, nom))
            total_vis = 0
            for pais in ORDEN:
                items = sorted(grupos.get(pais, []), key=lambda x: x[1])
                if not items:
                    continue
                total_vis += len(items)
                tk.Label(lista, text=f"{pais}   ({len(items)})", bg=COLOR_AZUL, fg="white",
                         font=self.f_normal_bold, anchor="w", padx=10, pady=4).pack(fill="x", pady=(10, 4))
                grid = tk.Frame(lista, bg=T["app"]); grid.pack(fill="x")
                for c in range(NCOL):
                    grid.columnconfigure(c, weight=1, uniform="hip")
                for i, (cod, nom) in enumerate(items):
                    pill = _hip_pill(grid, nom, cod)
                    pill.grid(row=i // NCOL, column=i % NCOL, sticky="ew", padx=4, pady=4)
            if not total_vis:
                tk.Label(lista, text="Sin resultados.", bg=T["app"], fg=T["texto_sec"],
                         font=self.f_normal).pack(anchor="w", padx=10, pady=10)
        v_busq.trace_add("write", _pintar)
        _pintar()

        def _aplicar_todos(estado):
            for var in self._hip_vars.values():
                var.set(estado)
            _pintar()

        def _aplicar_cajero():
            from tkinter import messagebox
            cajeros = listar_cajeros(self.cliente_id)
            if not cajeros:
                messagebox.showinfo("Sin cajeros", "No hay cajeros registrados.", parent=win)
                return
            # Panel INLINE superpuesto sobre la MISMA ventana (sin abrir otra).
            sw = tk.Frame(win, bg=T["app"])
            sw.place(relx=0, rely=0, relwidth=1, relheight=1)
            tk.Label(sw, text="⚡ Restringir hipódromos por cajero", bg=COLOR_AZUL, fg="white",
                     font=self.f_subtitulo, pady=10).pack(fill="x")
            tk.Label(sw, text="Elige un cajero y marca en VERDE los hipódromos que SÍ puede usar. "
                     "Si los dejas TODOS en verde, ese cajero usa todos los permitidos.",
                     bg=T["app"], fg=T["texto_sec"], font=self.f_pequena, wraplength=900,
                     justify="left").pack(fill="x", padx=14, pady=(8, 4))

            ops = [f"{(d.get('nombre', l) if isinstance(d, dict) else l)} [{l}]" for l, d in cajeros.items()]
            logins = list(cajeros.keys())
            barra = tk.Frame(sw, bg=T["app"]); barra.pack(fill="x", padx=14, pady=(2, 8))
            tk.Label(barra, text="Cajero:", bg=T["app"], fg=T["texto"],
                     font=self.f_normal_bold).pack(side="left")
            v_caj = tk.StringVar(value=ops[0])
            om = tk.OptionMenu(barra, v_caj, *ops)
            om.configure(bg=T["suave"], fg=T["texto"], relief="flat", font=self.f_normal,
                         highlightthickness=0)
            om.pack(side="left", padx=(8, 12))
            busq2 = tk.Frame(barra, bg=T["suave"], highlightbackground=T["borde"], highlightthickness=1)
            busq2.pack(side="left", fill="x", expand=True)
            tk.Label(busq2, text="🔍", bg=T["suave"], fg=T["texto_sec"],
                     font=self.f_normal).pack(side="left", padx=(8, 4), pady=4)
            v_busq = tk.StringVar()
            tk.Entry(busq2, textvariable=v_busq, font=self.f_normal, relief="flat", bg=T["suave"],
                     fg=T["texto"], insertbackground=T["texto"]).pack(side="left", fill="x",
                     expand=True, ipady=5, padx=(0, 8))

            cont2 = tk.Frame(sw, bg=T["app"]); cont2.pack(fill="both", expand=True, padx=12, pady=(0, 6))
            cv2 = tk.Canvas(cont2, bg=T["app"], highlightthickness=0)
            sb2 = tk.Scrollbar(cont2, orient="vertical", command=cv2.yview)
            cv2.configure(yscrollcommand=sb2.set); sb2.pack(side="right", fill="y")
            cv2.pack(side="left", fill="both", expand=True)
            lst2 = tk.Frame(cv2, bg=T["app"]); _w2 = cv2.create_window((0, 0), window=lst2, anchor="nw")
            lst2.bind("<Configure>", lambda e: cv2.configure(scrollregion=cv2.bbox("all")))
            cv2.bind("<Configure>", lambda e: cv2.itemconfigure(_w2, width=e.width))
            cv2.bind("<Enter>", lambda e: cv2.bind_all("<MouseWheel>",
                     lambda ev: cv2.yview_scroll(int(-ev.delta / 120), "units")))
            cv2.bind("<Leave>", lambda e: cv2.unbind_all("<MouseWheel>"))

            estado = {}

            def _rr2(cv, x1, y1, x2, y2, r, **kw):
                pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2,
                       x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
                return cv.create_polygon(pts, smooth=True, **kw)

            def _pill2(parent, nom, cod):
                pill = tk.Canvas(parent, height=34, bg=T["app"], highlightthickness=0, cursor="hand2")
                def _rep(*_):
                    pill.delete("all"); w = pill.winfo_width() or 200
                    on = estado.get(cod, True)
                    bg = COLOR_VERDE if on else T["suave"]; fg = "white" if on else T["texto_sec"]
                    _rr2(pill, 2, 2, w - 2, 31, 10, fill=bg, outline=bg)
                    pill.create_text(12, 17, text=nom, fill=fg, anchor="w", font=self.f_normal_bold)
                def _clk(e=None):
                    estado[cod] = not estado.get(cod, True); _rep()
                pill.bind("<Button-1>", _clk); pill.bind("<Configure>", _rep)
                return pill

            def _cargar_estado(*_):
                login = logins[ops.index(v_caj.get())]
                actual = set(por_cajero.get(login, [])) if login in por_cajero else None
                estado.clear()
                for cod, nom, _p in datos:
                    estado[cod] = (actual is None) or (cod in actual)
                _pintar2()

            def _pintar2(*_):
                for w in lst2.winfo_children():
                    w.destroy()
                filtro = v_busq.get().strip().lower()
                grid = tk.Frame(lst2, bg=T["app"]); grid.pack(fill="x")
                for c in range(3):
                    grid.columnconfigure(c, weight=1, uniform="x")
                i = 0
                for cod, nom, _p in sorted(datos, key=lambda x: x[1]):
                    if filtro and filtro not in nom.lower() and filtro not in cod.lower():
                        continue
                    _pill2(grid, nom, cod).grid(row=i // 3, column=i % 3, sticky="ew", padx=3, pady=3)
                    i += 1

            v_caj.trace_add("write", _cargar_estado)
            v_busq.trace_add("write", _pintar2)
            _cargar_estado()

            def _guardar_caj():
                login = logins[ops.index(v_caj.get())]
                marcados = [cod for cod, on in estado.items() if on]
                if len(marcados) >= len(datos):
                    por_cajero.pop(login, None)   # todos marcados = sin restricción
                else:
                    por_cajero[login] = marcados
                messagebox.showinfo("Aplicado", "Restricción lista para este cajero. Pulsa "
                                    "«Guardar cambios» en la ventana para que quede guardada.",
                                    parent=win)
                sw.destroy()

            accf = tk.Frame(sw, bg=T["app"]); accf.pack(fill="x", padx=12, pady=(4, 12))
            RoundedButton(accf, text="✔  Aplicar a este cajero", bg=COLOR_VERDE, app_bg=T["app"],
                          radius=12, font=self.f_normal_bold,
                          command=_guardar_caj).pack(side="left", expand=True, fill="x", padx=(0, 5))
            RoundedButton(accf, text="← Volver", bg=T["texto_sec"], app_bg=T["app"], outline=True,
                          radius=12, font=self.f_normal_bold,
                          command=sw.destroy).pack(side="left", expand=True, fill="x", padx=(5, 0))

        def _guardar():
            global_activados = set()
            for cod, var in self._hip_vars.items():
                if var.get() == "todos":
                    global_activados.add(cod)
            # "Activar todos" (o ninguno) == SIN restricción → guardar None, para que
            # aparezcan TODAS las pistas del feed en vivo, incluidas las que no están
            # en la tabla local (p. ej. Fort Erie = FRT en TVG, que antes se caía por
            # no coincidir con el código FER de la DB). Solo se guarda un allowlist
            # explícito cuando el dueño elige un subconjunto REAL de pistas.
            total = len(self._hip_vars)
            if global_activados and len(global_activados) < total:
                cfg["hipodromos_permitidos"] = list(global_activados)
            else:
                cfg["hipodromos_permitidos"] = None
            cfg["hipodromos_por_cajero"] = por_cajero
            _guardar_config(cfg)
            self.config_app = cfg
            self._notificar_accion("Hipódromos permitidos actualizados")
            win.destroy()
            self._refrescar_datos()

        acc = tk.Frame(win, bg=T["app"]); acc.pack(fill="x", padx=12, pady=(2, 6))
        RoundedButton(acc, text="✔  Activar todos", bg=COLOR_VERDE, app_bg=T["app"], outline=True,
                      radius=12, font=self.f_normal_bold,
                      command=lambda: _aplicar_todos("todos")).pack(side="left", expand=True, fill="x", padx=(0, 5))
        RoundedButton(acc, text="✕  Desactivar todos", bg=COLOR_ROJO, app_bg=T["app"], outline=True,
                      radius=12, font=self.f_normal_bold,
                      command=lambda: _aplicar_todos("ninguno")).pack(side="left", expand=True, fill="x", padx=5)
        RoundedButton(acc, text="⚡  Restringir por cajero", bg=COLOR_AMBAR, app_bg=T["app"], outline=True,
                      radius=12, font=self.f_normal_bold,
                      command=_aplicar_cajero).pack(side="left", expand=True, fill="x", padx=(5, 0))

        RoundedButton(win, text="💾  Guardar cambios", bg=COLOR_VERDE, app_bg=T["app"],
                      radius=13, font=self.f_subtitulo, pady=9,
                      command=_guardar).pack(fill="x", padx=12, pady=(8, 6))
        RoundedButton(win, text="Cerrar", bg=T["texto_sec"], app_bg=T["app"], outline=True,
                      radius=12, font=self.f_normal_bold,
                      command=win.destroy).pack(fill="x", padx=12, pady=(0, 12))

    def _aplicar_sistema(self):
        """Ajustes del sistema (horas para cobrar, minutos de cierre sin internet,
        impresora). La moneda ya no se cambia aquí: es fija por versión/país."""
        cfg = _cargar_config()
        try:
            cfg["horas_cobro"] = int((self._sys_horas.get() or "24").strip())
            cfg["offline_cierre_minutos"] = max(1, min(30,
                int((self._sys_offline.get() or "5").strip())))
        except Exception:
            return ("Ajustes del sistema", "Los valores deben ser números.")
        # "(elegir automáticamente)" se guarda como vacío: así resolver_impresora()
        # vuelve al auto-descubrimiento en vez de buscar una impresora con ese nombre.
        elegida = (self._sys_impresora.get() or "").strip()
        cfg["impresora_nombre"] = "" if elegida.startswith("(") else elegida
        _guardar_config(cfg)
        self.config_app = cfg
        self._notificar_accion("Ajustes del sistema actualizados",
                               f"cobro {cfg['horas_cobro']}h · cierre sin internet {cfg['offline_cierre_minutos']}min "
                               f"· impresora '{cfg['impresora_nombre'] or 'automática'}'")
        return None

    def _probar_impresora(self):
        """Imprime un ticket de prueba con la impresora elegida AHORA (sin tener que
        guardar antes ni emitir un ticket real para saber si quedó bien)."""
        from tkinter import messagebox
        cfg = _cargar_config()
        previo = cfg.get("impresora_nombre", "")
        elegida = (self._sys_impresora.get() or "").strip()
        cfg["impresora_nombre"] = "" if elegida.startswith("(") else elegida
        _guardar_config(cfg)
        destino = resolver_impresora()
        if not destino:
            _guardar_config({**cfg, "impresora_nombre": previo})
            messagebox.showwarning("Impresora",
                "No se encontró una impresora utilizable en este equipo.\n\n"
                "Revisa que esté encendida y instalada en Windows → Impresoras y escáneres.",
                parent=self.root)
            return
        prueba = ("[SEDE]PRUEBA DE IMPRESION\n"
                  "[SEP]--------------------------------\n"
                  f"Equipo: {_nombre_equipo()}\n"
                  f"Impresora: {destino[:28]}\n"
                  f"Fecha: {datetime.now():%d/%m/%Y %H:%M}\n"
                  "[SEP]--------------------------------\n"
                  "[B]Si lees esto, quedo bien.\n")
        if imprimir_win32(prueba):
            messagebox.showinfo("Impresora",
                f"Se envió una prueba a:\n\n{destino}\n\n"
                "Si no salió papel, elige otra de la lista y vuelve a probar.",
                parent=self.root)
        else:
            # No se revierte la elección: puede ser que la impresora esté apagada y
            # el usuario quiera dejarla configurada igual.
            messagebox.showwarning("Impresora",
                f"No se pudo imprimir en:\n\n{destino}\n\n"
                "Revisa que esté encendida y con papel. La elección quedó guardada.",
                parent=self.root)

    def _cerrar_sesion(self):
        from tkinter import messagebox
        if not messagebox.askyesno("Confirmar", "¿Cerrar sesión?", parent=self.root):
            return
        # Borrar el chat de Marce para no acumular una conversación infinita (también se
        # limpia al volver a entrar). El superadmin recibe las escaladas por Telegram.
        try: borrar_mensajes_soporte(self.cliente_id)
        except Exception: pass
        for widget in self.root.winfo_children():
            widget.destroy()
        self.root.withdraw()
        nuevo_usuario = _pantalla_login(self.root)
        if nuevo_usuario is None:
            self.root.destroy()
            raise SystemExit
        self.root.deiconify()
        self.root.state("zoomed")
        _lanzar_por_rol(self.root, nuevo_usuario)

    def _eliminar_cajero(self, login):
        """Borra el cajero de forma PERMANENTE (distinto de Desactivar, que se puede
        revertir). Los tickets que ya emitió quedan intactos en el historial. Pide
        la clave del dueño porque no se puede deshacer."""
        from tkinter import messagebox
        caj = listar_cajeros(self.cliente_id).get(login)
        if not caj:
            return
        nombre = caj.get("nombre", login) if isinstance(caj, dict) else str(caj)
        if not messagebox.askyesno("Eliminar cajero",
                f"¿ELIMINAR PERMANENTEMENTE al cajero {nombre} [{login}]?\n\n"
                "Esta acción NO se puede deshacer. Sus tickets ya emitidos quedan "
                "en el historial. Si solo quieres cerrarlo temporalmente, usa "
                "«Desactivar» en vez de esto.", parent=self.root):
            return
        if not self._pedir_clave_dueno(self.root, "eliminar permanentemente este cajero"):
            return
        if eliminar_cajero_db(self.cliente_id, login):
            self._notificar_accion("Cajero eliminado permanentemente", f"{nombre} [{login}]")
            messagebox.showinfo("Eliminado", f"Cajero {nombre} eliminado.", parent=self.root)
        else:
            messagebox.showerror("Error", "No se pudo eliminar el cajero.", parent=self.root)
        self._refrescar_datos()


def _toast(parent, texto):
    try:
        top = tk.Toplevel(parent)
        top.overrideredirect(True)
        top.configure(bg="#10B981")
        top.attributes("-topmost", True)
        top.geometry(f"+{parent.winfo_rootx()+parent.winfo_width()//2-120}+{parent.winfo_rooty()+parent.winfo_height()-80}")
        tk.Label(top, text=texto, bg="#10B981", fg="white", font=("Segoe UI", 10, "bold"), padx=16, pady=8).pack()
        top.after(1800, top.destroy)
    except Exception:
        pass


class SuperAdminApp:
    """Panel del super-admin (dueño del SISTEMA): monitorea todos los clientes por
    separado, ve sus tickets, define el % de comisión por cliente y habilita/
    deshabilita a quien no paga."""
    def __init__(self, root, usuario=None):
        self.root = root
        self.root.title("StableTrack Pro — Super Administrador")
        try: self.root.configure(bg="#0F172A")
        except Exception: pass
        # Faltaba: era el ÚNICO perfil que no abría maximizado (por eso los botones
        # se cortaban a la derecha y se veía "roto").
        try:
            self.root.state("zoomed")
            self.root.minsize(1100, 680)
        except Exception:
            pass
        self.periodo = "hoy"
        self.f_tit  = tkfont.Font(family="Segoe UI", size=15, weight="bold")
        self.f_sub  = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_norm = tkfont.Font(family="Segoe UI", size=10)
        self.f_mono = tkfont.Font(family="Consolas", size=10)
        init_db()
        self._ui()
        self._refrescar()
        self.root.after(10_000, self._auto_refrescar)

    def _auto_refrescar(self):
        """Relee la lista cada 10 segundos. Sin esto, un cliente creado por un
        vendedor (o desde el teléfono) no aparecía hasta cerrar y volver a abrir
        sesión: los dos programas comparten la misma base, pero la pantalla se
        pintaba una sola vez al entrar."""
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        try:
            self._refrescar()
        except Exception:
            pass
        self.root.after(10_000, self._auto_refrescar)

    def _filtro_fecha(self):
        if self.periodo == "hoy":    return "date(fecha)=date('now')"
        if self.periodo == "ayer":   return "date(fecha)=date('now','-1 day')"
        if self.periodo == "semana": return "date(fecha)>=date('now','-6 day')"
        # "mes" = rolling 30 días (no mes calendario): el día 1 de un mes nuevo el
        # 'start of month' dejaba el dashboard en cero aunque hubiera tickets recientes.
        if self.periodo == "mes":    return "date(fecha)>=date('now','-29 day')"
        return "1=1"

    def _ui(self):
        top = tk.Frame(self.root, bg=COLOR_AZUL, height=52); top.pack(fill="x"); top.pack_propagate(False)
        tk.Label(top, text="🛡  SUPER ADMINISTRADOR", bg=COLOR_AZUL,
                 fg="white", font=self.f_tit).pack(side="left", padx=16)

        def _tb(text, color, cmd):
            return RoundedButton(top, text=text, bg=color, fg="white", app_bg=COLOR_AZUL,
                             padx=11, pady=6, cursor="hand2", font=("Segoe UI", 9, "bold"),
                             command=cmd)
        # Compactos y en orden lógico para que TODOS quepan sin cortarse.
        _tb("Cerrar sesión", COLOR_ROJO, self._logout).pack(side="right", padx=(6, 14))
        _tb("⚙ Config", "#475569", self._config_superadmin).pack(side="right", padx=6)
        _tb("🤝 Vendedores", "#047857", self._gestionar_vendedores).pack(side="right", padx=6)
        try:
            _nn = notificaciones_no_leidas()
        except Exception:
            _nn = 0
        self._btn_notif = _tb((f"🔔 Notificaciones ({_nn})" if _nn else "🔔 Notificaciones"),
                              (COLOR_ROJO if _nn else COLOR_MORADO), self._ventana_notificaciones)
        self._btn_notif.pack(side="right", padx=6)
        # Acceso DIRECTO al chat de soporte (donde llegan los que piden hablar con una
        # persona). Aparte de la campana: esto es la conversación, no las notificaciones.
        _tb("💬 Soporte", "#0EA5E9", lambda: self._ventana_soporte()).pack(side="right", padx=6)
        _tb("📡 Salud de conexión", "#0891B2", self._ventana_salud_conexion).pack(side="right", padx=6)
        _tb("➕ Agregar cliente", COLOR_VERDE, self._agregar_cliente).pack(side="right", padx=6)
        self.root.after(8000, self._campana_tick)   # refresca el contador de la campana
        barra = tk.Frame(self.root, bg="#1E293B"); barra.pack(fill="x")
        tk.Label(barra, text="Período:", bg="#1E293B", fg="#CBD5E1",
                 font=self.f_norm).pack(side="left", padx=(16, 6), pady=8)
        for txt, key in [("HOY","hoy"),("AYER","ayer"),("SEMANA","semana"),("MES","mes"),("TOTAL","total")]:
            RoundedButton(barra, text=txt, bg=COLOR_AZUL, fg="white", app_bg="#1E293B",
                      padx=12, pady=4, cursor="hand2",
                      command=lambda k=key: self._set_periodo(k)).pack(side="left", padx=3)
        self.lbl_tot = tk.Label(barra, text="", bg="#1E293B", fg="#4ADE80",
                                font=self.f_sub); self.lbl_tot.pack(side="right", padx=16)

        # ── Tarjetas KPI (dashboard): resumen del período, aprovecha el espacio ──
        self.kpis = tk.Frame(self.root, bg="#0F172A")
        self.kpis.pack(fill="x", padx=12, pady=(10, 6))

        # Columnas fijas (minsize en px) compartidas por cabecera y filas → alinean.
        self.COLS = [("NEGOCIO", 175), ("USUARIO", 105), ("VENDEDOR", 105),
                     ("TICKETS", 65), ("APOSTADO", 115), ("TU COMISIÓN", 115),
                     ("ESTADO", 105), ("ACCIONES", 470)]
        cab = tk.Frame(self.root, bg="#0B1220"); cab.pack(fill="x")
        for i, (txt, w) in enumerate(self.COLS):
            cab.grid_columnconfigure(i, minsize=w)
            tk.Label(cab, text=txt, bg="#0B1220", fg="#93C5FD", font=self.f_sub,
                     anchor="w").grid(row=0, column=i, sticky="w", padx=10, pady=8)
            if i < len(self.COLS) - 1:   # separador vertical entre columnas
                tk.Frame(cab, bg="#334155", width=1).grid(row=0, column=i, sticky="nse")
        wrap = tk.Frame(self.root, bg="#0F172A"); wrap.pack(fill="both", expand=True)
        cv = tk.Canvas(wrap, bg="#0F172A", highlightthickness=0)
        # ttk y no tk: el Scrollbar clásico de Windows sale grueso y con flechas,
        # distinto a los del resto del programa.
        from tkinter import ttk as _ttk
        sb = _ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        self.filas = tk.Frame(cv, bg="#0F172A")
        _win = cv.create_window((0, 0), window=self.filas, anchor="nw")
        self.filas.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfig(_win, width=e.width))
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-1*(e.delta/120)), "units"))

    def _set_periodo(self, k):
        self.periodo = k
        self._refrescar()

    # ── Tabla de clientes (reconstruida) ─────────────────────────────────────
    def _apostado_tickets(self, cid):
        """(apostado, n_tickets) del cliente en el período actual (sin anulados)."""
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            row = conn.execute(
                f"SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
                f"WHERE cliente_id=? AND anulado=0 AND {self._filtro_fecha()}", (cid,)).fetchone()
            conn.close()
            return (row[0] or 0), (row[1] or 0)
        except Exception:
            return 0, 0

    def _exp(self):
        if not hasattr(self, "_expandidos"):
            self._expandidos = set()
        return self._expandidos

    def _toggle_expand(self, cid):
        s = self._exp()
        s.discard(cid) if cid in s else s.add(cid)
        self._refrescar()

    def _refrescar(self):
        for w in self.filas.winfo_children():
            w.destroy()
        total_com = total_ap = 0.0
        total_tk = n_cli = n_act = 0
        clientes = listar_clientes()
        for idx, cli in enumerate(clientes):
            n_cli += 1
            if cli.get("habilitado", 1) and not cli.get("bloqueado"):
                n_act += 1
            apostado, ntk = self._apostado_tickets(cli["id"])
            comision = apostado * (cli.get("porcentaje", 0) or 0) / 100.0
            total_com += comision; total_ap += apostado; total_tk += ntk
            self._fila(cli, apostado, comision, ntk, par=(idx % 2 == 0))
            if cli["id"] in self._exp():
                self._filas_locales(cli)   # sub-filas por local (números por local)
            # Separador NARANJA entre clientes: evita confundir a qué cliente pertenece cada fila.
            tk.Frame(self.filas, bg=COLOR_NARANJA, height=2).pack(fill="x", pady=(3, 1))
        try:
            self.lbl_tot.configure(text=f"TU COMISIÓN TOTAL: {formato_monto(total_com)}")
        except Exception:
            pass
        try:
            deuda = sum(calcular_deuda_cliente(c["id"]) for c in clientes)
        except Exception:
            deuda = 0
        try:
            n_pend = len(listar_solicitudes("pendiente"))
        except Exception:
            n_pend = 0
        self._pintar_kpis(n_cli, n_act, int(total_tk), total_ap, total_com, deuda, n_pend)

    def _pintar_kpis(self, n_cli, n_act, n_tk, apostado, comision, deuda, n_pend):
        if not hasattr(self, "kpis"):
            return
        for w in self.kpis.winfo_children():
            w.destroy()
        per = {"hoy": "hoy", "ayer": "ayer", "semana": "esta semana",
               "mes": "este mes", "total": "histórico"}.get(self.periodo, "")
        # Las notificaciones viven SOLO en la campana 🔔 de la barra superior (antes había
        # también una tarjeta aquí = dos lugares para lo mismo, confuso).
        # Lo que falta que los vendedores liquiden. Antes acá decía "les debemos",
        # que era del modelo viejo: hoy la plata va al revés — ellos cobran y
        # liquidan la comisión de StableTrack.
        _por_liquidar = sum(cuenta_vendedor(v["id"])["debe_entregar"]
                            for v in listar_vendedores())
        cards = [
            ("👥", "Clientes", str(n_cli), f"{n_act} activos", "#3B82F6", None),
            ("🎫", "Tickets", str(n_tk), per, "#8B5CF6", None),
            ("💵", "Apostado", formato_monto(apostado), per, "#F59E0B", None),
            ("🤝", "Tu comisión", formato_monto(comision),
             f"{pct_stabletrack():.2f}% fijo de lo apostado", "#10B981", None),
            ("⚠", "Deuda de clientes", formato_monto(deuda), "por cobrar · ver pagos",
             ("#EF4444" if deuda > 0 else "#64748B"), self._ventana_historial_pagos),
            ("💸", "Por liquidar", formato_monto(_por_liquidar), "vendedores · ver detalle",
             ("#F59E0B" if _por_liquidar > 0 else "#64748B"), self._ventana_deuda_vendedores),
        ]
        for i, (ic, titulo, valor, sub, color, cmd) in enumerate(cards):
            self.kpis.grid_columnconfigure(i, weight=1, uniform="kpi")
            card = tk.Frame(self.kpis, bg="#1E293B", highlightbackground="#334155", highlightthickness=1)
            card.grid(row=0, column=i, sticky="ew", padx=5)
            tk.Frame(card, bg=color, width=4).pack(side="left", fill="y")
            inner = tk.Frame(card, bg="#1E293B"); inner.pack(side="left", fill="both", expand=True, padx=12, pady=9)
            lb1 = tk.Label(inner, text=f"{ic}  {titulo.upper()}", bg="#1E293B", fg="#94A3B8",
                     font=("Segoe UI", 8, "bold"), anchor="w"); lb1.pack(anchor="w")
            lb2 = tk.Label(inner, text=valor, bg="#1E293B", fg=color, font=("Segoe UI", 17, "bold"),
                     anchor="w"); lb2.pack(anchor="w")
            lb3 = tk.Label(inner, text=sub, bg="#1E293B", fg="#64748B", font=("Segoe UI", 8),
                     anchor="w"); lb3.pack(anchor="w")
            if cmd:
                for _w in (card, inner, lb1, lb2, lb3):
                    _w.configure(cursor="hand2")
                    _w.bind("<Button-1>", lambda e, c=cmd: c())

    def _ventana_deuda_vendedores(self):
        """Cobranza: cuánto tiene que ENTREGARME cada vendedor, y las entregas que
        declararon esperando mi confirmación.

        El vendedor le cobra al cliente el porcentaje total que acordaron y me
        entrega mi parte fija. Lo que cargue por encima es suyo y no se toca acá.
        """
        from tkinter import messagebox
        win = tk.Toplevel(self.root); win.title("Liquidaciones de vendedores")
        win.configure(bg="#0F172A"); win.geometry("700x620")
        tk.Label(win, text="Saldos por liquidar", bg=COLOR_MORADO,
                 fg="white", font=self.f_tit, pady=10).pack(fill="x")
        tk.Label(win, text=f"La comisión de StableTrack es el {pct_stabletrack():.2f}% de lo apostado por los "
                 "clientes de cada vendedor. El margen que el vendedor cobre por encima es suyo.",
                 bg="#0F172A", fg="#94A3B8", font=self.f_norm, wraplength=660,
                 justify="left").pack(fill="x", padx=16, pady=(8, 4))
        cont = tk.Frame(win, bg="#0F172A"); cont.pack(fill="both", expand=True, padx=12, pady=8)

        def _recargar():
            for w in cont.winfo_children():
                w.destroy()

            # 1) Entregas declaradas esperando confirmación — lo primero que hay que ver.
            pendientes = listar_entregas(estado="declarada")
            if pendientes:
                tk.Label(cont, text="⏳ LIQUIDACIONES PENDIENTES", bg="#0F172A", fg=COLOR_AMBAR,
                         font=self.f_sub, anchor="w").pack(fill="x", pady=(0, 4))
                tk.Label(cont, text="Confirma la recepción solo si el monto coincide.", bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 8),
                         anchor="w", wraplength=650, justify="left").pack(fill="x", pady=(0, 4))
                for e in pendientes:
                    row = tk.Frame(cont, bg="#2A2113", highlightbackground=COLOR_AMBAR,
                                   highlightthickness=1)
                    row.pack(fill="x", pady=3)
                    izq = tk.Frame(row, bg="#2A2113")
                    izq.pack(side="left", fill="x", expand=True, padx=12, pady=8)
                    tk.Label(izq, text=f"{_nombre_vendedor(e['vendedor_id'])}  ·  "
                             f"{formato_monto(e['monto'])}", bg="#2A2113", fg="white",
                             font=self.f_sub, anchor="w").pack(anchor="w")
                    det = f"{e.get('fecha_declarada','')}"
                    if e.get("medio_pago"):
                        det += f"  ·  {e['medio_pago']}"
                    if e.get("nota"):
                        det += f"  ·  {e['nota']}"
                    tk.Label(izq, text=det, bg="#2A2113", fg="#94A3B8",
                             font=("Segoe UI", 8), anchor="w").pack(anchor="w")
                    der = tk.Frame(row, bg="#2A2113"); der.pack(side="right", padx=12)
                    RoundedButton(der, text="✓ Confirmar", bg=COLOR_VERDE, fg="white", app_bg="#2A2113",
                              padx=10, pady=5, font=("Segoe UI", 9, "bold"), cursor="hand2",
                              command=lambda i=e["id"]: (confirmar_entrega(i, True), _recargar())
                              ).pack(side="left", padx=(0, 6))
                    RoundedButton(der, text="✕", bg="#7F1D1D", fg="white", app_bg="#2A2113",
                              padx=10, pady=5, font=("Segoe UI", 9, "bold"), cursor="hand2",
                              command=lambda i=e["id"]: (
                                  confirmar_entrega(i, False), _recargar())
                              ).pack(side="left")
                tk.Frame(cont, bg="#334155", height=1).pack(fill="x", pady=8)

            # 2) Estado de cada vendedor.
            vendedores = listar_vendedores()
            if not vendedores:
                tk.Label(cont, text="Todavía no hay vendedores.", bg="#0F172A",
                         fg="#64748B", font=self.f_norm).pack(anchor="w", pady=10)
                return
            total = 0.0
            for v in vendedores:
                c = cuenta_vendedor(v["id"])
                total += c["debe_entregar"]
                row = tk.Frame(cont, bg="#1E293B", highlightbackground="#334155", highlightthickness=1)
                row.pack(fill="x", pady=4)
                izq = tk.Frame(row, bg="#1E293B")
                izq.pack(side="left", fill="x", expand=True, padx=12, pady=8)
                tk.Label(izq, text=c["nombre"], bg="#1E293B", fg="white",
                         font=self.f_sub, anchor="w").pack(anchor="w")
                tk.Label(izq, text=f"{c['clientes']} cliente(s)  ·  comisión "
                         f"{formato_monto(c['para_stabletrack'])}  ·  liquidado "
                         f"{formato_monto(c['entregado_confirmado'])}", bg="#1E293B",
                         fg="#64748B", font=("Segoe UI", 8), anchor="w").pack(anchor="w")
                col = "#FBBF24" if c["debe_entregar"] > 0 else "#4ADE80"
                tk.Label(row, text=(formato_monto(c["debe_entregar"]) if c["debe_entregar"] > 0
                                    else "Al día"),
                         bg="#1E293B", fg=col, font=self.f_sub).pack(side="right", padx=14)
            tk.Frame(cont, bg="#334155", height=1).pack(fill="x", pady=(8, 4))
            tot = tk.Frame(cont, bg="#0F172A"); tot.pack(fill="x")
            tk.Label(tot, text="TOTAL POR LIQUIDAR", bg="#0F172A", fg="#CBD5E1",
                     font=self.f_sub, anchor="w").pack(side="left", padx=12)
            tk.Label(tot, text=formato_monto(total), bg="#0F172A", fg="#F59E0B",
                     font=self.f_tit, anchor="e").pack(side="right", padx=12)

        _recargar()
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=12, pady=(0, 12))

    def _ventana_historial_pagos(self):
        """Historial de TODOS los pagos que los clientes le hicieron a StableTrack
        — fecha, cliente, monto, medio de pago, nota. Filas alternas para
        diferenciar fácil (mismo lenguaje visual que los historiales de tickets)."""
        from tkinter import ttk
        win = tk.Toplevel(self.root); win.title("Historial de pagos")
        win.configure(bg="#0F172A"); win.geometry("760x560")
        _maximizar_ventana(win)
        tk.Label(win, text="💵 Historial de pagos", bg=COLOR_VERDE, fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")
        cont = tk.Frame(win, bg="#0F172A"); cont.pack(fill="both", expand=True, padx=12, pady=8)
        cols = ("fecha", "cliente", "monto", "medio", "nota")
        tree = ttk.Treeview(cont, columns=cols, show="headings")
        heads = {"fecha": "FECHA", "cliente": "CLIENTE", "monto": "MONTO",
                 "medio": "MEDIO DE PAGO", "nota": "NOTA"}
        anchos = {"fecha": 100, "cliente": 200, "monto": 110, "medio": 130, "nota": 180}
        for c in cols:
            tree.heading(c, text=heads[c], anchor=("center" if c in ("fecha", "monto") else "w"))
            tree.column(c, width=anchos[c], anchor=("center" if c in ("fecha", "monto") else "w"))
        sb = tk.Scrollbar(cont, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("par", background="#FFF2E0", foreground="#3A2410")
        tree.tag_configure("impar", background="#FCD9A8", foreground="#3A2410")
        nombres = {c["id"]: (c.get("nombre_negocio") or c.get("usuario") or "—")
                   for c in listar_clientes()}
        pagos = listar_pagos()
        for i, p in enumerate(pagos):
            tree.insert("", "end", tags=("par" if i % 2 == 0 else "impar",), values=(
                p.get("fecha_pago", ""), nombres.get(p.get("cliente_id"), "—"),
                formato_monto(p.get("monto", 0)), p.get("medio_pago", "") or "—",
                (p.get("nota", "") or "")[:60]))
        tk.Label(win, text=f"{len(pagos)} pago(s) en total.", bg="#0F172A", fg="#64748B",
                 font=self.f_norm).pack(pady=(0, 4))
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=12, pady=(0, 12))

    # _registrar_pago_vendedor se eliminó junto con el modelo viejo, en el que
    # StableTrack le PAGABA la comisión al vendedor. Hoy la plata va al revés: el
    # vendedor le cobra al cliente y liquida la comisión de StableTrack, que se
    # confirma desde la ventana de liquidaciones (ver _ventana_deuda_vendedores).

    def _locales_numeros(self, cid):
        """[(local_id|None, nombre, apostado, ntk)] por local del cliente en el período,
        más un bucket 'Sin local asignado' para tickets con local_id NULL/0."""
        out = []
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
            f = self._filtro_fecha()
            for loc in listar_locales(cid):
                r = conn.execute(
                    f"SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
                    f"WHERE cliente_id=? AND local_id=? AND anulado=0 AND {f}",
                    (cid, loc["id"])).fetchone()
                out.append((loc["id"], loc.get("nombre") or f"Local {loc['id']}", r[0] or 0, r[1] or 0))
            r = conn.execute(
                f"SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
                f"WHERE cliente_id=? AND (local_id IS NULL OR local_id=0) AND anulado=0 AND {f}",
                (cid,)).fetchone()
            conn.close()
            if (r[1] or 0) > 0:
                out.append((None, "Sin local asignado", r[0] or 0, r[1] or 0))
        except Exception:
            pass
        return out

    def _filas_locales(self, cli):
        cid = cli["id"]; pct = cli.get("porcentaje", 0) or 0
        bg = "#0B1220"
        datos = self._locales_numeros(cid)
        if not datos:
            f = tk.Frame(self.filas, bg=bg); f.pack(fill="x")
            tk.Label(f, text="        (sin actividad en el período)", bg=bg, fg="#64748B",
                     font=("Segoe UI", 8, "italic")).pack(anchor="w", padx=10, pady=3)
            return
        neg = cli.get("nombre_negocio") or cli.get("usuario") or ""
        activos = {l["id"]: bool(l.get("activo", 1)) for l in listar_locales(cid)}
        for loc_id, nombre, apostado, ntk in datos:
            comision = apostado * pct / 100.0
            f = tk.Frame(self.filas, bg=bg); f.pack(fill="x")
            for i, (_, w) in enumerate(self.COLS):
                f.grid_columnconfigure(i, minsize=w)
            act = activos.get(loc_id, True)
            estado_loc = "" if loc_id is None else ("  ●" if act else "  ○ (desactivado)")
            tk.Label(f, text=f"        ↳ {nombre}{estado_loc}", bg=bg,
                     fg=("#93C5FD" if act else "#F87171"), font=self.f_norm,
                     anchor="w").grid(row=0, column=0, sticky="w", padx=10, pady=4)
            tk.Label(f, text=str(ntk), bg=bg, fg="#93C5FD", font=self.f_mono,
                     anchor="w").grid(row=0, column=3, sticky="w", padx=10)
            tk.Label(f, text=formato_monto(apostado), bg=bg, fg="#FBBF24", font=self.f_mono,
                     anchor="w").grid(row=0, column=3, sticky="w", padx=10)
            tk.Label(f, text=formato_monto(comision), bg=bg, fg="#4ADE80", font=self.f_mono,
                     anchor="w").grid(row=0, column=3, sticky="w", padx=10)
            acc = tk.Frame(f, bg=bg); acc.grid(row=0, column=7, sticky="w", padx=6)
            def _bl(parent, txt, color, cmd):
                RoundedButton(parent, text=txt, bg=color, fg="white", app_bg=bg,
                          padx=8, pady=3, font=("Segoe UI", 8, "bold"), cursor="hand2",
                          command=cmd).pack(side="left", padx=2)
            _bl(acc, "📄 Ver tickets", "#334155",
                lambda l=loc_id, n=nombre: self._ver_tickets(cid, f"{neg} · {n}", l))
            _bl(acc, "Info", "#0EA5E9",
                lambda l=loc_id: (self._ver_info_local(l, cid) if l is not None
                                  else self._ver_info(cid)))
            if loc_id is not None:
                _bl(acc, "✏ Editar local", "#7C3AED",
                    lambda l=loc_id: self._editar_local_sa(l, cid))
                _bl(acc, ("Habilitar" if not act else "Desactivar"),
                    (COLOR_VERDE if not act else COLOR_AMBAR),
                    lambda l=loc_id, a=act: (set_local_activo(l, not a), self._refrescar()))
                _bl(acc, "🗑 Eliminar", "#7F1D1D",
                    lambda l=loc_id, n=nombre, c=cid: self._eliminar_local_confirmado(l, c, n))

    def _eliminar_local_confirmado(self, local_id, cliente_id, nombre):
        """Borra un local PARA SIEMPRE. Distinto de Desactivar (reversible). Sus
        cajeros quedan sin local asignado (el dueño los reasigna); sus tickets ya
        emitidos quedan intactos en el historial. Pide la clave del superadmin
        porque no hay vuelta atrás."""
        from tkinter import messagebox, simpledialog
        if not messagebox.askyesno("Eliminar local",
                f"¿ELIMINAR PERMANENTEMENTE el local «{nombre}»?\n\n"
                "Esto NO se puede deshacer. Sus cajeros quedarán sin local asignado. "
                "Si solo quieres cerrarlo temporalmente, usa «Desactivar» en vez de esto.",
                parent=self.root):
            return
        pw = simpledialog.askstring("Confirmar identidad",
                "Tu clave de superadmin, para eliminar este local:", show="*", parent=self.root)
        if not pw or not _verificar_password_superadmin(pw):
            messagebox.showerror("Clave", "Clave incorrecta. No se eliminó nada.", parent=self.root)
            return
        if eliminar_local_db(local_id, cliente_id):
            messagebox.showinfo("Eliminado", f"Local «{nombre}» eliminado.", parent=self.root)
        else:
            messagebox.showerror("Error", "No se pudo eliminar el local.", parent=self.root)
        self._refrescar()

    def _editar_local_sa(self, local_id, cliente_id):
        """El superadmin edita la info de UN LOCAL (encargado, dirección, contacto…),
        que es distinta a la del cliente/negocio."""
        from tkinter import messagebox
        l = next((x for x in listar_locales(cliente_id) if x["id"] == local_id), None)
        if not l:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Editar local")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="EDITAR LOCAL", bg=COLOR_AZUL, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#0F172A", padx=22, pady=12); frm.pack()
        campos = [("Nombre", "nombre"), ("Encargado", "encargado"), ("Dirección", "direccion"),
                  ("Ciudad", "ciudad"), ("País", "pais"), ("Teléfono", "telefono"),
                  ("Email", "email"), ("Límite de cajas", "limite_cajeros")]
        vs = {}
        for i, (lbl, key) in enumerate(campos):
            tk.Label(frm, text=lbl + ":", bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                     anchor="e", width=14).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
            var = tk.StringVar(value=str(l.get(key, "") or "")); vs[key] = var
            tk.Entry(frm, textvariable=var, font=self.f_norm, width=28, bg="#1E293B", fg="white",
                     insertbackground="white", relief="flat").grid(row=i, column=1, sticky="w",
                     pady=4, ipady=3)
        def _guardar():
            if not vs["nombre"].get().strip():
                messagebox.showerror("Local", "El nombre no puede quedar vacío.", parent=dlg); return
            upd = {k: var.get().strip() for k, var in vs.items() if k != "limite_cajeros"}
            try: upd["limite_cajeros"] = int(vs["limite_cajeros"].get() or 3)
            except Exception: pass
            actualizar_local(local_id, **upd)
            dlg.destroy()
            self._refrescar()
            messagebox.showinfo("Guardado", "Local actualizado.", parent=self.root)
        RoundedButton(dlg, text="GUARDAR", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=22, pady=(8, 6))
        RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=22, pady=(0, 14))

    def _ver_info_local(self, local_id, cliente_id):
        """Ficha de UN LOCAL (NO del cliente). Ventana con scroll para que siempre quepa."""
        l = next((x for x in listar_locales(cliente_id) if x["id"] == local_id), None)
        if not l:
            return
        cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
        cli_nom = (cli.get("nombre_negocio") or cli.get("usuario") or "—") if cli else "—"
        win = tk.Toplevel(self.root); win.title("Ficha del local")
        win.configure(bg="#0F172A"); win.grab_set(); win.resizable(False, True)
        tk.Label(win, text="FICHA DEL LOCAL", bg=COLOR_AZUL, fg="white",
                 font=self.f_tit, pady=8).pack(fill="x")
        # Botón Cerrar fijo abajo (empaquetado ANTES del cuerpo para que nunca se corte).
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                      font=self.f_sub, pady=8, cursor="hand2",
                      command=win.destroy).pack(side="bottom", fill="x", padx=26, pady=(4, 16))
        # Cuerpo scrolleable
        cont = tk.Frame(win, bg="#0F172A"); cont.pack(fill="both", expand=True)
        cv = tk.Canvas(cont, bg="#0F172A", highlightthickness=0)
        sb = tk.Scrollbar(cont, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); cv.pack(side="left", fill="both", expand=True)
        body = tk.Frame(cv, bg="#0F172A"); _wid = cv.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(_wid, width=e.width))
        cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
                lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
        cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))
        f = tk.Frame(body, bg="#0F172A", padx=26, pady=14); f.pack(fill="x")
        dirl = " · ".join([x for x in (l.get("direccion"), l.get("ciudad"),
                                       l.get("pais")) if x]) or "—"
        activo = bool(l.get("activo", 1))
        filas = [
            ("Cliente", cli_nom),
            ("Local", l.get("nombre") or "—"),
            ("Encargado", l.get("encargado") or "—"),
            ("Dirección", dirl),
            ("Teléfono", l.get("telefono") or "—"),
            ("Email", l.get("email") or "—"),
            ("Límite de cajas", l.get("limite_cajeros") or "—"),
            ("N° de cajas", contar_cajeros_local(local_id)),
            ("Estado", "HABILITADO" if activo else "DESHABILITADO"),
        ]
        for i, (k, v) in enumerate(filas):
            tk.Label(f, text=k + ":", bg="#0F172A", fg="#93C5FD", font=self.f_sub,
                     anchor="e", width=18).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 10))
            tk.Label(f, text=str(v if v not in (None, "") else "—"), bg="#0F172A",
                     fg="white", font=self.f_norm, anchor="w", justify="left",
                     wraplength=340).grid(row=i, column=1, sticky="w", pady=4)
        win.update_idletasks()
        h = min(body.winfo_reqheight() + 110, int(win.winfo_screenheight() * 0.85))
        win.geometry(f"470x{int(h)}")

    def _fila(self, cli, apostado, comision, ntk, par=True):
        cid = cli["id"]
        hab = bool(cli.get("habilitado", 1))
        # Filas alternas para diferenciar un cliente de otro de un vistazo (pedido
        # de Danny) — antes todas las filas eran del mismo color y solo había una
        # línea fina de separación, fácil de perder de vista con muchos clientes.
        bg = "#0F172A" if par else "#182233"
        f = tk.Frame(self.filas, bg=bg); f.pack(fill="x")
        tk.Frame(self.filas, bg="#334155", height=2).pack(fill="x")
        for i, (_, w) in enumerate(self.COLS):
            f.grid_columnconfigure(i, minsize=w)
        def cel(col, txt, fg="#E5E7EB", fnt=None):
            tk.Label(f, text=txt, bg=bg, fg=fg, font=fnt or self.f_norm,
                     anchor="w").grid(row=0, column=col, sticky="w", padx=10, pady=8)
        # Columna 0: flecha para desplegar los LOCALES + nombre del negocio (clic = ver/ocultar).
        # Ancho FIJO por el mismo motivo que en Vendedor: un nombre largo desalineaba
        # todas las columnas de esa fila respecto a las otras filas.
        c0 = tk.Frame(f, bg=bg, width=self.COLS[0][1], height=32)
        c0.grid(row=0, column=0, sticky="w", padx=10, pady=8)
        c0.pack_propagate(False)
        flecha = "▾" if cid in self._exp() else "▸"
        tk.Label(c0, text=flecha, bg=bg, fg="#93C5FD", font=("Segoe UI", 10, "bold"),
                 cursor="hand2").pack(side="left", padx=(0, 5))
        tk.Label(c0, text=_acortar(cli.get("nombre_negocio") or "-", 18), bg=bg, fg="white",
                 font=self.f_sub, cursor="hand2", anchor="w").pack(side="left")
        for _w in (c0, *c0.winfo_children()):
            _w.bind("<Button-1>", lambda e, c=cid: self._toggle_expand(c))
        cel(1, cli.get("usuario") or "-", "#CBD5E1")
        # De qué vendedor es cada cliente, a la vista en la lista principal: antes
        # había que abrir la ficha o irse a Cobranza para saberlo.
        _vid = cli.get("vendedor_id")
        cel(2, (_nombre_vendedor(_vid) if _vid else "Directo"),
            ("#C4B5FD" if _vid else "#64748B"))
        # El % ya no está por fila: es FIJO (0,45%) y se muestra una sola vez
        # arriba. Tenerlo editable en cada cliente daba a entender que se movía.
        cel(3, str(ntk), "#93C5FD", self.f_mono)
        cel(4, formato_monto(apostado), "#FBBF24", self.f_mono)
        cel(5, formato_monto(comision), "#4ADE80", self.f_mono)
        estado = "HABILITADO" if hab else "INHABILITADO"
        cel(6, estado, "#4ADE80" if hab else "#F87171")
        acc = tk.Frame(f, bg=bg); acc.grid(row=0, column=7, sticky="w", padx=4)
        r1 = tk.Frame(acc, bg=bg); r1.pack(anchor="w")
        r2 = tk.Frame(acc, bg=bg); r2.pack(anchor="w", pady=(3, 0))
        nombre = cli.get("nombre_negocio") or cli.get("usuario") or "-"

        def _b(parent, txt, color, cmd):
            RoundedButton(parent, text=txt, bg=color, fg="white",
                      padx=8, pady=3, font=("Segoe UI", 8, "bold"), cursor="hand2",
                      command=cmd).pack(side="left", padx=2)
        _b(r1, "Editar", "#7C3AED", lambda: self._editar_cliente(cid))
        _b(r1, "Info", "#0EA5E9", lambda: self._ver_info(cid))
        _b(r1, "📄 Ver tickets", "#334155", lambda: self._ver_tickets(cid, nombre))
        _b(r1, "＋ Local", "#0891B2",
           lambda c=cid: _dialogo_nuevo_local(self.root, c, self._refrescar))
        _b(r2, "💵 Pago", "#059669", lambda: self._registrar_pago_cliente(cid, nombre))
        # Código y dispositivos van juntos: son lo mismo (el código habilita equipos,
        # el límite dice cuántos). Antes eran dos botones separados sin motivo.
        _b(r2, "🔑 Código y dispositivos", "#0D9488",
           lambda: self._dispositivos(cid, nombre))
        _b(r2, ("Habilitar" if not hab else "Inhabilitar"), (COLOR_VERDE if not hab else COLOR_AMBAR),
           lambda: (set_cliente_habilitado(cid, not hab), self._refrescar()))
        _b(r2, "🗑 Eliminar", "#7F1D1D",
           lambda c=cid, n=nombre: self._eliminar_cliente_confirmado(c, n))

    def _eliminar_cliente_confirmado(self, cid, nombre):
        """Borra un cliente PARA SIEMPRE (tickets, cajeros, locales, todo). Distinto
        de Inhabilitar (reversible). Pide la clave del superadmin porque no hay
        vuelta atrás."""
        from tkinter import messagebox, simpledialog
        if not messagebox.askyesno("Eliminar cliente",
                f"¿ELIMINAR PERMANENTEMENTE a «{nombre}»?\n\n"
                "Esto borra TODOS sus tickets, cajeros y locales. NO se puede deshacer. "
                "Si solo quieres suspenderlo temporalmente, usa «Inhabilitar» en vez de esto.",
                parent=self.root):
            return
        pw = simpledialog.askstring("Confirmar identidad",
                "Tu clave de superadmin, para eliminar este cliente:", show="*", parent=self.root)
        if not pw or not _verificar_password_superadmin(pw):
            messagebox.showerror("Clave", "Clave incorrecta. No se eliminó nada.", parent=self.root)
            return
        if eliminar_cliente_db(cid):
            messagebox.showinfo("Eliminado", f"«{nombre}» fue eliminado permanentemente.", parent=self.root)
        else:
            messagebox.showerror("Error", "No se pudo eliminar.", parent=self.root)
        self._refrescar()

    def _guardar_pct(self, cid, var):
        from tkinter import messagebox
        try:
            pct = float(var.get())
        except ValueError:
            messagebox.showerror("%", "El porcentaje debe ser un número.", parent=self.root); return
        actualizar_cliente(cid, porcentaje=pct)
        self._refrescar()

    def _registrar_pago_cliente(self, cid, nombre):
        """El superadmin CONFIRMA que un cliente pagó su deuda: registra el pago (baja la
        deuda = comisión generada − pagos). Así confirmas cuando una persona ya pagó."""
        from tkinter import messagebox
        deuda = calcular_deuda_cliente(cid)
        dlg = tk.Toplevel(self.root); dlg.title("Registrar pago")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text=f"REGISTRAR PAGO — {nombre}", bg=COLOR_VERDE, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        tk.Label(dlg, text=f"Deuda actual: {formato_monto(deuda)}", bg="#0F172A", fg="#FBBF24",
                 font=self.f_sub).pack(padx=20, pady=(12, 2))
        tk.Label(dlg, text="Escribe cuánto pagó. Se descuenta de su deuda.", bg="#0F172A",
                 fg="#94A3B8", font=self.f_norm).pack(padx=20, pady=(0, 8))
        frm = tk.Frame(dlg, bg="#0F172A", padx=24, pady=6); frm.pack()
        from tkinter import ttk
        v_monto = tk.StringVar(); v_nota = tk.StringVar()
        v_fecha = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        v_medio = tk.StringVar(value="Efectivo")
        tk.Label(frm, text="Monto pagado:", bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                 anchor="e", width=14).grid(row=0, column=0, sticky="e", pady=4, padx=(0, 8))
        tk.Entry(frm, textvariable=v_monto, font=self.f_norm, width=20, bg="#1E293B", fg="white",
                 insertbackground="white", relief="flat").grid(row=0, column=1, sticky="w", pady=4, ipady=3)
        tk.Label(frm, text="Fecha del pago:", bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                 anchor="e", width=14).grid(row=1, column=0, sticky="e", pady=4, padx=(0, 8))
        ffrm = tk.Frame(frm, bg="#0F172A"); ffrm.grid(row=1, column=1, sticky="w", pady=4)
        tk.Entry(ffrm, textvariable=v_fecha, font=self.f_norm, width=13, bg="#1E293B", fg="white",
                 insertbackground="white", relief="flat").pack(side="left", ipady=3)
        RoundedButton(ffrm, text="📅", bg="#334155", fg="white", padx=8, pady=3, cursor="hand2",
                  command=lambda: (_popup_calendario(dlg, v_fecha, "Fecha del pago"))
                  ).pack(side="left", padx=(4, 0))
        tk.Label(frm, text="Medio de pago:", bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                 anchor="e", width=14).grid(row=2, column=0, sticky="e", pady=4, padx=(0, 8))
        ttk.Combobox(frm, textvariable=v_medio, values=_MEDIOS_PAGO_SUGERIDOS,
                     width=18, font=self.f_norm
                     ).grid(row=2, column=1, sticky="w", pady=4)
        tk.Label(frm, text="Nota (opcional):", bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                 anchor="e", width=14).grid(row=3, column=0, sticky="e", pady=4, padx=(0, 8))
        tk.Entry(frm, textvariable=v_nota, font=self.f_norm, width=20, bg="#1E293B", fg="white",
                 insertbackground="white", relief="flat").grid(row=3, column=1, sticky="w", pady=4, ipady=3)
        def _confirmar():
            s = (v_monto.get() or "").strip().replace(".", "").replace(",", "")
            try: monto = float(s)
            except Exception:
                messagebox.showerror("Pago", "El monto debe ser un número.", parent=dlg); return
            if monto <= 0:
                messagebox.showerror("Pago", "El monto debe ser mayor que 0.", parent=dlg); return
            registrar_pago(cid, monto, nota=v_nota.get().strip(), registrado_por="superadmin",
                           fecha=v_fecha.get().strip() or None, medio_pago=v_medio.get())
            dlg.destroy()
            self._refrescar()
            messagebox.showinfo("Pago registrado",
                f"Pago de {formato_monto(monto)} de «{nombre}».\n"
                f"Deuda nueva: {formato_monto(calcular_deuda_cliente(cid))}.", parent=self.root)
        RoundedButton(dlg, text="✅ CONFIRMAR PAGO", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_confirmar
                  ).pack(fill="x", padx=24, pady=(10, 6))
        RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=24, pady=(0, 14))

    def _generar_codigo(self, cid):
        cli = next((c for c in listar_clientes() if c["id"] == cid), {}) or {}
        nombre = cli.get("nombre_negocio") or cli.get("usuario") or "-"
        info = codigo_de_cliente(cid)
        if info and info.get("codigo"):
            self._mostrar_codigo(info["codigo"], info.get("num_cajeros", 1) or 1, nombre)
        else:
            ncaj = cli.get("limite_cajeros_local", 1) or 1
            cod = generar_codigo_cliente(cid, num_cajeros=ncaj, porcentaje=cli.get("porcentaje", 5) or 5)
            self._mostrar_codigo(cod, ncaj, nombre)

    def _dispositivos(self, cid, nombre):
        """Código de activación Y dispositivos en la MISMA ventana: son la misma cosa
        (el código habilita equipos y el límite dice cuántos), tenerlos en dos botones
        separados obligaba a saltar de uno a otro para entender el estado."""
        from tkinter import messagebox
        win = tk.Toplevel(self.root); win.title(f"Código y dispositivos — {nombre}")
        win.configure(bg="#0F172A"); win.geometry("620x600")
        tk.Label(win, text=f"🔑  Código y dispositivos — {nombre}", bg=COLOR_AZUL, fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")
        cont = tk.Frame(win, bg="#0F172A"); cont.pack(fill="both", expand=True, padx=16, pady=12)

        def _pintar():
            for w in cont.winfo_children():
                w.destroy()
            info = codigo_de_cliente(cid) or {}
            limite = info.get("num_cajeros", 0) or 0
            equipos = equipos_activados(cid)

            # ── El código, arriba de todo ────────────────────────────────────
            cf = tk.Frame(cont, bg="#1E293B", highlightbackground="#334155",
                          highlightthickness=1)
            cf.pack(fill="x", pady=(0, 12))
            tk.Label(cf, text="CÓDIGO DE ACTIVACIÓN", bg="#1E293B", fg="#93C5FD",
                     font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
            cod = info.get("codigo")
            if cod:
                ent_c = tk.Entry(cf, font=("Consolas", 15, "bold"), justify="center",
                                 bg="#0F172A", fg="#4ADE80", relief="flat")
                ent_c.insert(0, cod); ent_c.configure(state="readonly")
                ent_c.pack(fill="x", padx=12, pady=4, ipady=6)
                tk.Label(cf, text="El cliente lo usa en «ACTIVAR CUENTA NUEVA». Es SIEMPRE el "
                         "mismo: no vence y no se gasta. Lo único que cambia es cuántos "
                         "equipos permite (abajo).", bg="#1E293B", fg="#94A3B8",
                         font=("Segoe UI", 8), wraplength=560, justify="left"
                         ).pack(anchor="w", padx=12, pady=(0, 6))

                def _copiar():
                    try:
                        self.root.clipboard_clear(); self.root.clipboard_append(cod)
                        messagebox.showinfo("Copiado", "Código copiado.", parent=win)
                    except Exception:
                        pass
                RoundedButton(cf, text="📋 Copiar código", bg="#334155", fg="white",
                          font=("Segoe UI", 9), pady=5, cursor="hand2",
                          command=_copiar).pack(fill="x", padx=12, pady=(0, 10))
            else:
                tk.Label(cf, text="Este cliente todavía no tiene código.", bg="#1E293B",
                         fg="#94A3B8", font=self.f_norm).pack(anchor="w", padx=12, pady=(0, 6))
                RoundedButton(cf, text="🔑 Generar código", bg=COLOR_AZUL, fg="white",
                          font=("Segoe UI", 9, "bold"), pady=6, cursor="hand2",
                          command=lambda: (self._generar_codigo(cid), _pintar())
                          ).pack(fill="x", padx=12, pady=(0, 10))

            fl = tk.Frame(cont, bg="#0F172A"); fl.pack(fill="x", pady=(0, 10))
            tk.Label(fl, text="Dispositivos permitidos:", bg="#0F172A", fg="#CBD5E1",
                     font=self.f_norm).pack(side="left")
            v_lim = tk.StringVar(value=str(limite))
            tk.Entry(fl, textvariable=v_lim, width=6, bg="#1E293B", fg="white", relief="flat",
                     insertbackground="white", justify="center").pack(side="left", padx=8, ipady=3)

            def _guardar_lim():
                try:
                    n = int(v_lim.get())
                except ValueError:
                    messagebox.showerror("Límite", "Debe ser un número.", parent=win); return
                set_dispositivos_codigo(cid, max(0, n)); self._refrescar(); _pintar()
            RoundedButton(fl, text="Guardar", bg=COLOR_VERDE, fg="white",
                      padx=10, pady=3, font=("Segoe UI", 9, "bold"), cursor="hand2",
                      command=_guardar_lim).pack(side="left", padx=4)

            tk.Label(cont, text=f"Equipos activados: {len(equipos)} de {(limite if limite else '∞')}",
                     bg="#0F172A", fg="#93C5FD", font=self.f_sub, anchor="w").pack(fill="x", pady=(6, 4))
            if not equipos:
                tk.Label(cont, text="(aún no hay equipos activados con el código)", bg="#0F172A",
                         fg="#64748B", font=self.f_norm).pack(anchor="w", pady=6)
            for dev, meta in equipos.items():
                row = tk.Frame(cont, bg="#1E293B"); row.pack(fill="x", pady=2)
                nom = meta.get("nombre") or (dev[:14] if dev else "equipo")
                tk.Label(row, text=f"🖥  {nom}", bg="#1E293B", fg="white", font=self.f_norm,
                         anchor="w").pack(side="left", padx=10, pady=6)
                tk.Label(row, text=f"desde {meta.get('primero','')}", bg="#1E293B", fg="#64748B",
                         font=("Segoe UI", 8)).pack(side="left", padx=8)

            def _liberar():
                if messagebox.askyesno("Liberar equipos",
                        "¿Liberar TODOS los equipos de este cliente?\n\nPodrá volver a activar el "
                        "programa en cualquier máquina con su código.", parent=win):
                    liberar_equipos(cid); _pintar()
            if equipos:
                RoundedButton(cont, text="🗑  Liberar todos los equipos", bg=COLOR_ROJO, fg="white",
                          font=self.f_norm, pady=7, cursor="hand2", app_bg="#0F172A",
                          command=_liberar).pack(fill="x", pady=(12, 0))
        _pintar()
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=16, pady=(0, 12))

    def _ver_tickets(self, cid, nombre, local_id="ALL"):
        """Historial COMPLETO de tickets: mismos filtros que Dueño/Cajero (Período,
        Desde/Hasta, Estado, Tipo, Hipódromo, Cajero, Buscar), columna con el ID de
        caja y filas alternas en naranja para que sea igual de fácil de leer.
        local_id: 'ALL' = todos los locales del cliente · un id = ese local · None =
        tickets sin local asignado."""
        from tkinter import ttk
        win = tk.Toplevel(self.root); win.title(f"Tickets — {nombre}")
        win.configure(bg="#0F172A"); win.geometry("1250x760")
        _maximizar_ventana(win)
        tk.Label(win, text=f"🎫  Historial de tickets — {nombre}", bg=COLOR_AZUL, fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")

        filtro = tk.Frame(win, bg="#0F172A"); filtro.pack(fill="x", padx=14, pady=(10, 4))

        row1 = tk.Frame(filtro, bg="#0F172A"); row1.pack(fill="x", pady=(0, 4))
        tk.Label(row1, text="Período:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(0, 4))
        v_per = tk.StringVar(value="hoy")
        for lbl, key in [("Hoy", "hoy"), ("Ayer", "ayer"), ("Semana", "semana"), ("Mes", "mes"), ("Todo", "todo")]:
            RoundedButton(row1, text=lbl, bg="#334155", fg="white", padx=11, pady=5,
                      font=("Segoe UI", 8, "bold"), cursor="hand2", app_bg="#0F172A",
                      command=lambda k=key: (v_per.set(k), _cargar())).pack(side="left", padx=2)
        tk.Label(row1, text="Desde:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(16, 4))
        v_desde = tk.StringVar()
        tk.Entry(row1, textvariable=v_desde, width=11, font=self.f_norm, bg="#1E293B", fg="white",
                 insertbackground="white", relief="flat").pack(side="left", ipady=3)
        tk.Label(row1, text="Hasta:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(10, 4))
        v_hasta = tk.StringVar()
        tk.Entry(row1, textvariable=v_hasta, width=11, font=self.f_norm, bg="#1E293B", fg="white",
                 insertbackground="white", relief="flat").pack(side="left", ipady=3)
        tk.Label(row1, text="(AAAA-MM-DD, opcional — si lo llenás, manda sobre el período)",
                 bg="#0F172A", fg="#64748B", font=("Segoe UI", 8)).pack(side="left", padx=(8, 0))

        row2 = tk.Frame(filtro, bg="#0F172A"); row2.pack(fill="x")
        tk.Label(row2, text="Estado:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(0, 4))
        v_estado = tk.StringVar(value="Todos")
        estados = ["Todos", "Abierto", "Pendiente", "Cobrado", "Perdedor",
                   "Reembolso", "Suspendida", "Vencido", "Anulado"]
        ttk.Combobox(row2, textvariable=v_estado, values=estados, state="readonly",
                     width=12, font=self.f_norm).pack(side="left", padx=4)

        tk.Label(row2, text="Tipo:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(10, 4))
        v_tipo = tk.StringVar(value="Todos")
        tipos = ["Todos", "Ganador", "Place", "Show", "Exacta", "Trifecta", "Superfecta",
                 "Quinela", "Pick3", "Pick4", "Pick5", "Pick6"]
        ttk.Combobox(row2, textvariable=v_tipo, values=tipos, state="readonly",
                     width=14, font=self.f_norm).pack(side="left", padx=4)

        tk.Label(row2, text="Hipódromo:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(10, 4))
        try:
            _c0 = sqlite3.connect(DB_PATH, timeout=15)
            hips_cli = sorted({r[0] for r in _c0.execute(
                "SELECT DISTINCT hipodromo FROM tickets WHERE cliente_id=? "
                "AND hipodromo IS NOT NULL AND hipodromo != ''", (cid,))})
            _c0.close()
        except Exception:
            hips_cli = []
        v_hip = tk.StringVar(value="Todos")
        ttk.Combobox(row2, textvariable=v_hip, values=["Todos"] + hips_cli, state="readonly",
                     width=20, font=self.f_norm).pack(side="left", padx=4)

        tk.Label(row2, text="Cajero:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(10, 4))
        cajeros_cli = listar_cajeros(cid)
        opciones_caja = ["Todos"] + [
            f"{login} — {(d.get('nombre', login) if isinstance(d, dict) else str(d))}"
            for login, d in cajeros_cli.items()]
        v_caja = tk.StringVar(value="Todos")
        ttk.Combobox(row2, textvariable=v_caja, values=opciones_caja, state="readonly",
                     width=26, font=self.f_norm).pack(side="left", padx=4)

        tk.Label(row2, text="Buscar:", bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(side="left", padx=(10, 4))
        v_busq = tk.StringVar()
        tk.Entry(row2, textvariable=v_busq, bg="#1E293B", fg="white", insertbackground="white",
                 relief="flat", font=self.f_norm, width=16).pack(side="left", ipady=3, padx=4)

        cont = tk.Frame(win, bg="#0F172A"); cont.pack(fill="both", expand=True, padx=14, pady=8)
        # Orden pedido por Danny: Hipódromo, Apuesta, Carrera, Monto, Estado.
        cols = ("codigo", "id_caja", "fecha", "cajero", "hipodromo", "tipo", "carrera", "monto", "estado")
        heads = {"codigo": "CÓDIGO", "id_caja": "ID CAJA", "fecha": "FECHA", "cajero": "CAJERO",
                 "hipodromo": "HIPÓDROMO", "carrera": "CARRERA", "tipo": "APUESTA", "monto": "MONTO",
                 "estado": "ESTADO"}
        anchos = {"codigo": ("w", 140), "id_caja": ("center", 80), "fecha": ("w", 150),
                  "cajero": ("w", 140), "hipodromo": ("w", 170), "carrera": ("center", 70),
                  "tipo": ("w", 110), "monto": ("e", 110), "estado": ("w", 120)}
        style = ttk.Style()
        try:
            style.theme_use("clam")
            style.configure("SA.Treeview", background="#111827", fieldbackground="#111827",
                            foreground="#E5E7EB", rowheight=26, font=("Segoe UI", 10))
            style.configure("SA.Treeview.Heading", background="#1E293B", foreground="#93C5FD",
                            font=("Segoe UI", 9, "bold"))
        except Exception:
            pass
        tree = ttk.Treeview(cont, columns=cols, show="headings", style="SA.Treeview")
        for c in cols:
            anc, w = anchos[c]
            # La cabecera se alinea IGUAL que su columna de datos (antes siempre
            # quedaba centrada por default, aunque el dato fuera a la izquierda o
            # a la derecha — por eso se veía "desalineado").
            tree.heading(c, text=heads[c], anchor=anc)
            tree.column(c, width=w, anchor=anc, stretch=True)
        sb = tk.Scrollbar(cont, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        # Filas alternas en naranja, igual que los demás historiales (solo el fondo:
        # el color de texto por estado abajo sigue mandando cuando aplica).
        tree.tag_configure("par",   background="#FFF2E0")
        tree.tag_configure("impar", background="#FCD9A8")
        # Colores por estado (pedido de Danny): verde = plata a favor (el cliente
        # perdió), rojo = plata que debemos (ganó y falta pagarle), negro = todavía
        # no se sabe (carrera sin correr). Ver COLORES_ESTADO_HISTORIAL.
        tree.tag_configure("cobrado",       foreground=COLORES_ESTADO_HISTORIAL["COBRADO"])
        tree.tag_configure("anulado",       foreground=COLORES_ESTADO_HISTORIAL["ANULADO"])
        tree.tag_configure("pendiente_pago", foreground=COLORES_ESTADO_HISTORIAL["PENDIENTE"])
        tree.tag_configure("perdedor",      foreground=COLORES_ESTADO_HISTORIAL["PERDEDOR"])
        tree.tag_configure("reembolso",     foreground=COLORES_ESTADO_HISTORIAL["REEMBOLSO"])
        tree.tag_configure("suspendida",    foreground=COLORES_ESTADO_HISTORIAL["SUSPENDIDA"])
        tree.tag_configure("vencido",       foreground=COLORES_ESTADO_HISTORIAL["VENCIDO"])
        tree.tag_configure("abierto",       foreground=COLORES_ESTADO_HISTORIAL["ABIERTO"])
        lbl_tot = tk.Label(win, text="", bg="#0F172A", fg="#4ADE80", font=self.f_sub)
        lbl_tot.pack(pady=(0, 4))

        def _fsql(per):
            # "mes" = rolling 30 días (no mes calendario): el día 1 de un mes nuevo el
            # 'start of month' dejaba fuera tickets muy recientes y salía vacío.
            return {"hoy": "date(fecha)=date('now')", "ayer": "date(fecha)=date('now','-1 day')",
                    "semana": "date(fecha)>=date('now','-6 day')",
                    "mes": "date(fecha)>=date('now','-29 day')"}.get(per, "1=1")

        def _estado_de(r):
            if r["anulado"]:
                return "ANULADO", "anulado"
            if r["cobrado"]:
                return "COBRADO", "cobrado"
            res = r["resultado"] or "pendiente"
            return {"ganador": ("PENDIENTE", "pendiente_pago"),
                    "perdedor": ("PERDEDOR", "perdedor"),
                    "reembolso": ("REEMBOLSO", "reembolso"),
                    "suspendida": ("SUSPENDIDA", "suspendida"),
                    "vencido": ("VENCIDO", "vencido")}.get(res, ("ABIERTO", "abierto"))

        def _cargar(*a):
            for it in tree.get_children():
                tree.delete(it)
            q = v_busq.get().strip().lower()
            if local_id == "ALL":
                loc_clause, extra = "", []
            elif local_id is None:
                loc_clause, extra = " AND (local_id IS NULL OR local_id=0)", []
            else:
                loc_clause, extra = " AND local_id=?", [local_id]
            desde, hasta = v_desde.get().strip(), v_hasta.get().strip()
            if desde or hasta:
                fecha_clause = ""
                if desde:
                    fecha_clause += " AND date(fecha)>=date(?)"; extra.append(desde)
                if hasta:
                    fecha_clause += " AND date(fecha)<=date(?)"; extra.append(hasta)
            else:
                fecha_clause = f" AND {_fsql(v_per.get())}"
            try:
                conn = sqlite3.connect(DB_PATH, timeout=15); conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    f"SELECT codigo, fecha, cajero_nombre, caja_id, caja_num, hipodromo, tipo, "
                    f"monto, anulado, cobrado, resultado, carrera_nombre FROM tickets "
                    f"WHERE cliente_id=?{loc_clause}{fecha_clause} ORDER BY id DESC",
                    tuple([cid] + extra)).fetchall()
                conn.close()
            except Exception:
                rows = []
            login_sel = v_caja.get().split(" — ")[0] if " — " in v_caja.get() else None
            estado_f, tipo_f, hip_f = v_estado.get(), v_tipo.get(), v_hip.get()
            total = 0
            idx = 0
            for r in rows:
                cod = r["codigo"] or ""; caj = r["cajero_nombre"] or ""; tipo = r["tipo"] or ""
                hip = r["hipodromo"] or ""
                if q and not any(q in str(x or "").lower()
                                  for x in (cod, caj, tipo, hip, r["caja_num"])):
                    continue
                if login_sel and r["caja_id"] != login_sel:
                    continue
                if tipo_f != "Todos" and tipo != tipo_f:
                    continue
                if hip_f != "Todos" and hip != hip_f:
                    continue
                est, tag = _estado_de(r)
                if estado_f != "Todos" and est != estado_f.upper():
                    continue
                if not r["anulado"]:
                    total += (r["monto"] or 0)
                idx += 1
                _m = re.match(r"#(\d+)", str(r["carrera_nombre"] or ""))
                num_c = f"#{_m.group(1)}" if _m else "—"
                tree.insert("", "end", tags=("par" if idx % 2 else "impar", tag), values=(
                    cod, f"{(r['caja_num'] or 0):04d}", r["fecha"], caj, hip, tipo, num_c,
                    formato_monto(r["monto"] or 0), est))
            lbl_tot.configure(text=f"{len(tree.get_children())} tickets  ·  Apostado: {formato_monto(total)}")

        for _v in (v_busq, v_per, v_estado, v_tipo, v_hip, v_caja, v_desde, v_hasta):
            _v.trace_add("write", _cargar)
        _cargar()
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=14, pady=(0, 12))

    def _config_superadmin(self):
        """Configuración del superadmin: cambiar su propia contraseña de acceso."""
        from tkinter import messagebox
        dlg = tk.Toplevel(self.root); dlg.title("Configuración — Superadmin")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="⚙  CONFIGURACIÓN DEL SUPERADMIN", bg=COLOR_AZUL, fg="white",
                 font=self.f_sub, pady=10).pack(fill="x")
        frm = tk.Frame(dlg, bg="#0F172A", padx=26, pady=18); frm.pack()
        tk.Label(frm, text="Cambiar contraseña de acceso", bg="#0F172A", fg="#93C5FD",
                 font=self.f_sub, anchor="w").grid(row=0, column=0, columnspan=2,
                                                   sticky="w", pady=(0, 10))
        vs = {}
        for i, (lbl, key) in enumerate([("Contraseña actual:", "actual"),
                                        ("Nueva contraseña:", "nueva"),
                                        ("Repetir nueva:", "rep")], start=1):
            tk.Label(frm, text=lbl, bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                     anchor="e", width=18).grid(row=i, column=0, sticky="e", pady=6, padx=(0, 8))
            v = tk.StringVar(); vs[key] = v
            tk.Entry(frm, textvariable=v, show="•", font=self.f_norm, width=24,
                     relief="solid", bd=1, bg="#1E293B", fg="white",
                     insertbackground="white").grid(row=i, column=1, sticky="w", pady=6, ipady=3)
        lbl_e = tk.Label(dlg, text="", bg="#0F172A", fg="#F87171", font=self.f_norm)
        lbl_e.pack()

        # ── Bot de soporte (Telegram): a este grupo llegan los mensajes de los dueños ──
        tk.Frame(dlg, bg="#334155", height=1).pack(fill="x", padx=26, pady=(6, 2))
        frm2 = tk.Frame(dlg, bg="#0F172A", padx=26, pady=10); frm2.pack(fill="x")
        tk.Label(frm2, text="Bot de soporte (Telegram)", bg="#0F172A", fg="#93C5FD",
                 font=self.f_sub, anchor="w").grid(row=0, column=0, columnspan=2, sticky="w")
        tk.Label(frm2, text="ACCIONES = solicitudes donde alguien tiene que hacer algo (eliminar un "
                 "ticket, reset de clave).\nAVISOS = informativo (caídas de TVG/Stake). Si los dejas "
                 "vacíos, todo cae en el grupo de siempre.",
                 bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 8), anchor="w", justify="left"
                 ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 6))
        vtg = {}
        for i, (lbl, key) in enumerate([("Token del bot:", "soporte_tg_token"),
                                        ("ID del grupo:", "soporte_tg_chat_id"),
                                        ("Grupo ACCIONES:", "acciones_tg_chat_id"),
                                        ("Grupo AVISOS:", "avisos_tg_chat_id")], start=2):
            tk.Label(frm2, text=lbl, bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                     anchor="e", width=18).grid(row=i, column=0, sticky="e", pady=6, padx=(0, 8))
            v = tk.StringVar(value=str(neg_get(0, key, "") or ""))
            vtg[key] = v
            tk.Entry(frm2, textvariable=v, font=self.f_norm, width=30, relief="solid", bd=1,
                     bg="#1E293B", fg="white", insertbackground="white"
                     ).grid(row=i, column=1, sticky="w", pady=6, ipady=3)

        def _guardar_tg():
            for key, v in vtg.items():
                neg_set(0, key, v.get().strip())
            messagebox.showinfo("Listo", "Bot de soporte actualizado.", parent=dlg)
        RoundedButton(frm2, text="Guardar bot de soporte", bg="#047857", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2", command=_guardar_tg
                  ).grid(row=6, column=0, columnspan=2, sticky="we", pady=(8, 0))

        def _guardar():
            if not _verificar_password_superadmin(vs["actual"].get()):
                lbl_e.configure(text="La contraseña actual no es correcta."); return
            nueva = vs["nueva"].get()
            if len(nueva) < 4:
                lbl_e.configure(text="La nueva contraseña debe tener al menos 4 caracteres."); return
            if nueva != vs["rep"].get():
                lbl_e.configure(text="Las contraseñas nuevas no coinciden."); return
            _set_superadmin_password(nueva)
            dlg.destroy()
            messagebox.showinfo("Listo", "Contraseña actualizada. Úsala la próxima vez "
                                "que inicies sesión.", parent=self.root)

        RoundedButton(dlg, text="GUARDAR", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=26, pady=(6, 16))

    def _actualizar_campana_sa(self):
        """Refresca el número de la campana de notificaciones en la barra."""
        b = getattr(self, "_btn_notif", None)
        if not b:
            return
        try:
            n = notificaciones_no_leidas()
            b.configure(text=(f"🔔 Notificaciones ({n})" if n else "🔔 Notificaciones"),
                        bg=(COLOR_ROJO if n else COLOR_MORADO))
        except Exception:
            pass

    def _campana_tick(self):
        self._actualizar_campana_sa()
        try:
            self.root.after(8000, self._campana_tick)
        except Exception:
            pass

    def _ventana_notificaciones(self):
        """CAMPANA unificada: mensajes de soporte + olvidos de contraseña + solicitudes de
        eliminar ticket, lo más nuevo arriba, con Leído/No leído. Clic → acción."""
        from tkinter import messagebox, simpledialog
        win = tk.Toplevel(self.root); win.title("Notificaciones")
        win.configure(bg="#0F172A"); win.geometry("900x660")
        _maximizar_ventana(win)
        tk.Label(win, text="🔔  Notificaciones", bg=COLOR_MORADO, fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")
        tk.Label(win, text="Mensajes de soporte, olvidos de contraseña y solicitudes de eliminar "
                 "tickets. En rojo = sin leer.", bg="#0F172A", fg="#94A3B8",
                 font=self.f_norm).pack(fill="x", padx=16, pady=(8, 4))
        wrap, cv, lista = _crear_area_chat(win, "#0F172A")
        wrap.pack(fill="both", expand=True, padx=10, pady=6)

        def _clave_ok():
            pw = simpledialog.askstring("Confirmar", "Tu clave de superadmin:", show="•", parent=win)
            return pw is not None and _verificar_password_superadmin(pw)

        def _aprobar_eliminar(s):
            if not _clave_ok():
                messagebox.showerror("Clave", "Clave incorrecta.", parent=win); return
            cod = s.get("referencia", "")
            if messagebox.askyesno("Eliminar ticket",
                    f"¿ELIMINAR el ticket {cod}? No se puede deshacer.", parent=win):
                eliminar_ticket_db(cod, s.get("cliente_id")); resolver_solicitud(s["id"], "resuelta")
                messagebox.showinfo("Listo", f"Ticket {cod} eliminado.", parent=win)
                _pintar(); self._actualizar_campana_sa()

        def _aprobar_reset(s):
            cid = s.get("cliente_id")
            if not cid:
                messagebox.showwarning("Sin cliente", "Resuélvela manualmente.", parent=win); return
            if not _clave_ok():
                messagebox.showerror("Clave", "Clave incorrecta.", parent=win); return
            nueva = _pedir_clave_nueva(win, "Restablecer contraseña del cliente",
                                       f"Nueva contraseña para «{s.get('referencia','')}».")
            if not nueva:
                return
            ok, mot = actualizar_cliente(cid, password=nueva)
            if ok:
                resolver_solicitud(s["id"], "resuelta")
                messagebox.showinfo("Restablecida",
                    f"Contraseña de «{s.get('referencia','')}»:\n\n{nueva}\n\nComunícasela al dueño.",
                    parent=win)
                _pintar(); self._actualizar_campana_sa()
            else:
                messagebox.showerror("Error", mot or "No se pudo.", parent=win)

        def _rechazar(s):
            if messagebox.askyesno("Rechazar", "¿Rechazar esta solicitud?", parent=win):
                resolver_solicitud(s["id"], "rechazada"); _pintar(); self._actualizar_campana_sa()

        def _abrir_chat(c):
            self._ventana_soporte(c); _pintar(); self._actualizar_campana_sa()

        def _pintar():
            for w in lista.winfo_children():
                w.destroy()
            items = []
            for c, nombre, tot, nlei, ult in soporte_conversaciones():
                items.append(("soporte", ult or "", nlei > 0, {"cid": c, "nombre": nombre, "nlei": nlei}))
            for s in listar_solicitudes("pendiente"):
                items.append((s["tipo"], s.get("fecha", "") or "", not s.get("leido"), s))
            items.sort(key=lambda x: x[1], reverse=True)
            if not items:
                tk.Label(lista, text="✅ No hay notificaciones.", bg="#0F172A", fg="#4ADE80",
                         font=self.f_sub).pack(anchor="w", padx=12, pady=20)
                return
            for tipo, fecha, unread, data in items:
                card = tk.Frame(lista, bg="#1E293B", highlightbackground=("#EF4444" if unread else "#334155"),
                                highlightthickness=2)
                card.pack(fill="x", padx=8, pady=5)
                if tipo == "soporte":
                    ico, tit, col = "💬", f"{data['nombre']} te escribió", "#0EA5E9"
                    det = f"{data['nlei']} mensaje(s) sin leer" if data["nlei"] else "Conversación abierta"
                elif tipo == "reset_clave":
                    ico, tit, col = "🔑", "Olvido de contraseña", "#FBBF24"; det = data.get("detalle", "")
                else:
                    ico, tit, col = "🗑", "Solicitud de eliminar ticket", "#F87171"; det = data.get("detalle", "")
                top = tk.Frame(card, bg="#1E293B"); top.pack(fill="x", padx=12, pady=(8, 2))
                tk.Label(top, text=f"{ico}  {tit}", bg="#1E293B", fg=col, font=self.f_sub,
                         anchor="w").pack(side="left")
                if unread:
                    tk.Label(top, text=" NUEVO ", bg="#EF4444", fg="white",
                             font=("Segoe UI", 8, "bold")).pack(side="right")
                tk.Label(card, text=det, bg="#1E293B", fg="#CBD5E1", font=self.f_norm, anchor="w",
                         justify="left", wraplength=820).pack(fill="x", padx=12)
                tk.Label(card, text=fecha, bg="#1E293B", fg="#64748B", font=("Segoe UI", 8),
                         anchor="w").pack(fill="x", padx=12, pady=(2, 0))
                bf = tk.Frame(card, bg="#1E293B"); bf.pack(fill="x", padx=12, pady=(6, 10))
                if tipo == "soporte":
                    RoundedButton(bf, text="💬 Abrir chat", bg="#0EA5E9", fg="white", app_bg="#1E293B",
                              font=self.f_norm, padx=12, pady=5, cursor="hand2",
                              command=lambda c=data["cid"]: _abrir_chat(c)).pack(side="left")
                elif tipo == "reset_clave":
                    RoundedButton(bf, text="🔑 Restablecer clave", bg=COLOR_VERDE, fg="white",
                              app_bg="#1E293B", font=self.f_norm, padx=12, pady=5, cursor="hand2",
                              command=lambda s=data: _aprobar_reset(s)).pack(side="left", padx=(0, 6))
                    RoundedButton(bf, text="Rechazar", bg="#475569", fg="white", app_bg="#1E293B",
                              font=self.f_norm, padx=12, pady=5, cursor="hand2",
                              command=lambda s=data: _rechazar(s)).pack(side="left")
                else:
                    RoundedButton(bf, text="🗑 Eliminar ticket", bg=COLOR_ROJO, fg="white",
                              app_bg="#1E293B", font=self.f_norm, padx=12, pady=5, cursor="hand2",
                              command=lambda s=data: _aprobar_eliminar(s)).pack(side="left", padx=(0, 6))
                    RoundedButton(bf, text="Rechazar", bg="#475569", fg="white", app_bg="#1E293B",
                              font=self.f_norm, padx=12, pady=5, cursor="hand2",
                              command=lambda s=data: _rechazar(s)).pack(side="left")

        _pintar()
        marcar_solicitudes_leidas()   # al abrir la campana, las solicitudes quedan "vistas"
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2",
                  command=lambda: (self._actualizar_campana_sa(), win.destroy())
                  ).pack(fill="x", padx=10, pady=(0, 10))

    def _ventana_soporte(self, cid=None):
        """Mensajes de soporte de los dueños: el superadmin lee y RESPONDE en la app
        (respaldado en DB; Telegram queda como aviso extra). cid opcional = abre esa
        conversación de una."""
        win = tk.Toplevel(self.root); win.title("Mensajes de soporte")
        win.configure(bg="#0F172A"); win.geometry("1000x650")
        _maximizar_ventana(win)
        tk.Label(win, text="💬  Mensajes de soporte", bg="#0EA5E9", fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")
        body = tk.Frame(win, bg="#0F172A"); body.pack(fill="both", expand=True, padx=10, pady=8)
        left = tk.Frame(body, bg="#111827", width=300); left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text="CONVERSACIONES", bg="#111827", fg="#93C5FD", font=self.f_sub,
                 anchor="w").pack(fill="x", padx=12, pady=(10, 6))
        conv_wrap = tk.Frame(left, bg="#111827"); conv_wrap.pack(fill="both", expand=True)
        right = tk.Frame(body, bg="#0F172A"); right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        sel_cid = [None]
        lbl_tit = tk.Label(right, text="Elige una conversación a la izquierda", bg="#0F172A",
                           fg="#CBD5E1", font=self.f_sub, anchor="w"); lbl_tit.pack(fill="x", pady=(4, 6))
        chat_wrap, chat_cv, chat_inner = _crear_area_chat(right, "#111827")
        chat_wrap.pack(fill="both", expand=True)
        erow = tk.Frame(right, bg="#0F172A"); erow.pack(fill="x", pady=(8, 0))
        v_msg = tk.StringVar()
        ent = tk.Entry(erow, textvariable=v_msg, bg="#1E293B", fg="white", insertbackground="white",
                       relief="flat", font=("Segoe UI", 11))
        ent.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))

        def _render(cid):
            estilos = {"soporte": ("#0EA5E9", "white", "Tú (soporte)"),
                       "dueno":   ("#334155", "#E5E7EB", "Dueño"),
                       "marce":   ("#6D28D9", "white", "Marce 🤖")}
            _pintar_burbujas(chat_inner, chat_cv, listar_mensajes_soporte(cid), "soporte",
                             "#111827", estilos)

        def _abrir(cid, nombre):
            sel_cid[0] = cid
            lbl_tit.configure(text=f"💬  {nombre}")
            marcar_soporte_leido(cid)
            _render(cid); _pintar(); ent.focus_set()

        def _enviar(event=None):
            cid = sel_cid[0]; txt = v_msg.get().strip()
            if not cid or not txt:
                return
            v_msg.set("")
            crear_mensaje_soporte(cid, "soporte", txt)
            tok = neg_get(0, "soporte_tg_token", None); chat_id = neg_get(0, "soporte_tg_chat_id", None)
            if tok and chat_id:
                cli = next((c for c in listar_clientes() if c["id"] == cid), {})
                neg = cli.get("nombre_negocio") or cli.get("usuario") or ""
                def _s():
                    try:
                        import urllib.request, urllib.parse
                        d = urllib.parse.urlencode({"chat_id": str(chat_id),
                            "text": f"↩ Respuesta a {neg}:\n{txt}"}).encode()
                        urllib.request.urlopen(urllib.request.Request(
                            f"https://api.telegram.org/bot{tok}/sendMessage", data=d), timeout=15)
                    except Exception:
                        pass
                threading.Thread(target=_s, daemon=True).start()
            _render(cid)
        ent.bind("<Return>", _enviar)
        RoundedButton(erow, text="Enviar ▸", bg="#0EA5E9", fg="white",
                  font=self.f_norm, padx=14, pady=6, cursor="hand2", command=_enviar).pack(side="right")

        def _resolver():
            """Da por cerrada la conversación: vuelve a modo automático (Marce).

            Sin esto, un cliente que alguna vez pidió hablar con una persona quedaba
            escalado PARA SIEMPRE y todos sus mensajes seguían cayendo acá, aunque
            fueran preguntas que el asistente resuelve solo.
            """
            from tkinter import messagebox
            cid = sel_cid[0]
            if not cid:
                return
            if not messagebox.askyesno("Dar por resuelta",
                    "¿Dar por resuelta esta conversación?\n\nSe limpia el hilo y el cliente "
                    "vuelve a ser atendido por el asistente automático.", parent=win):
                return
            desescalar_soporte(cid)
            borrar_mensajes_soporte(cid)
            crear_mensaje_soporte(cid, "marce",
                "Damos por resuelta la consulta anterior. Si necesitás algo más, escribime "
                "por acá y te ayudo.")
            _render(cid); _pintar()
        RoundedButton(erow, text="✓ Dar por resuelta", bg=COLOR_VERDE, fg="white",
                  font=self.f_norm, padx=12, pady=6, cursor="hand2",
                  command=_resolver).pack(side="right", padx=(0, 8))

        def _bind_all(w, cid, nombre):
            w.bind("<Button-1>", lambda e: _abrir(cid, nombre))
            for ch in w.winfo_children():
                _bind_all(ch, cid, nombre)

        def _pintar():
            for w in conv_wrap.winfo_children():
                w.destroy()
            convs = soporte_conversaciones()
            if not convs:
                tk.Label(conv_wrap, text="No hay mensajes aún.", bg="#111827", fg="#64748B",
                         font=self.f_norm).pack(anchor="w", padx=12, pady=10)
                return
            for cid, nombre, tot, nlei, ult in convs:
                sel = (sel_cid[0] == cid)
                item = tk.Frame(conv_wrap, bg=("#1E293B" if sel else "#111827"), cursor="hand2")
                item.pack(fill="x", padx=6, pady=2)
                top = tk.Frame(item, bg=item["bg"]); top.pack(fill="x", padx=8, pady=(6, 0))
                tk.Label(top, text=nombre, bg=item["bg"], fg="white", font=("Segoe UI", 10, "bold"),
                         anchor="w").pack(side="left")
                if nlei:
                    tk.Label(top, text=f" {nlei} ", bg="#EF4444", fg="white",
                             font=("Segoe UI", 8, "bold")).pack(side="right")
                tk.Label(item, text=(ult or ""), bg=item["bg"], fg="#64748B",
                         font=("Segoe UI", 8), anchor="w").pack(fill="x", padx=8, pady=(0, 6))
                _bind_all(item, cid, nombre)

        _pintar()
        # Abrir la conversación pedida (cid) o, si no, la primera.
        _c0 = soporte_conversaciones()
        _obj = next((c for c in _c0 if c[0] == cid), (_c0[0] if _c0 else None))
        if _obj:
            _abrir(_obj[0], _obj[1])
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2",
                  command=lambda: (self._actualizar_campana_sa(), win.destroy())
                  ).pack(fill="x", padx=10, pady=(0, 10))

    def _gestionar_vendedores(self):
        from tkinter import messagebox
        win = tk.Toplevel(self.root); win.title("Referidos")
        win.configure(bg="#0F172A"); win.geometry("760x560")
        _maximizar_ventana(win)
        tk.Label(win, text="REFERIDOS DEL SISTEMA (VENDEDORES Y BEACONS)", bg=COLOR_AZUL, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        RoundedButton(win, text="➕ NUEVO REFERIDO", bg=COLOR_VERDE, fg="white",
                  padx=12, pady=6, cursor="hand2",
                  command=lambda: self._crear_vendedor(win)).pack(fill="x", padx=12, pady=8)
        cv = tk.Canvas(win, bg="#0F172A", highlightthickness=0)
        sb = tk.Scrollbar(win, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        lista = tk.Frame(cv, bg="#0F172A"); cv.create_window((0, 0), window=lista, anchor="nw")
        lista.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))

        def _eliminar(vid, nombre):
            from tkinter import messagebox
            nclientes = len(clientes_de_vendedor(vid))
            msg = f"¿Eliminar al vendedor «{nombre}»?"
            if nclientes:
                msg += (f"\n\nTiene {nclientes} cliente(s): quedarán SIN vendedor, así que el 100% "
                        f"de su comisión pasará a StableTrack. No se puede deshacer.")
            if messagebox.askyesno("Eliminar vendedor", msg, parent=win):
                eliminar_vendedor(vid); _recargar()

        def _recargar():
            for w in lista.winfo_children():
                w.destroy()
            vends = listar_vendedores()
            if not vends:
                tk.Label(lista, text="No hay referidos. Crea uno con «NUEVO REFERIDO».",
                         bg="#0F172A", fg="#64748B", font=self.f_norm).pack(anchor="w", padx=12, pady=12)
                return
            for v in vends:
                vid = v["id"]; hab = bool(v["habilitado"])
                es_vendedor = v.get("tipo") == "vendedor"
                nombre = v.get('nombre') or v['usuario']
                tk.Frame(lista, bg=COLOR_AMBAR, height=2).pack(fill="x", padx=6, pady=(8, 0))
                f = tk.Frame(lista, bg=("#111827" if hab else "#3F1D1D"))
                f.pack(fill="x", pady=(0, 2), padx=6)
                top = tk.Frame(f, bg=f["bg"]); top.pack(fill="x", padx=12, pady=(9, 0))
                tk.Label(top, text=nombre, bg=f["bg"], fg="white", font=("Segoe UI", 14, "bold"),
                         anchor="w").pack(side="left")
                tk.Label(top, text=("VENDEDOR (con acceso)" if es_vendedor else "BEACON (sin acceso)"),
                         bg=f["bg"], fg=("#93C5FD" if es_vendedor else "#94A3B8"),
                         font=("Segoe UI", 9, "bold")).pack(side="left", padx=(10, 0))
                tk.Label(top, text=("● HABILITADO" if hab else "● DESACTIVADO"), bg=f["bg"],
                         fg=("#4ADE80" if hab else "#F87171"), font=("Segoe UI", 10, "bold")
                         ).pack(side="right")
                det = f"usuario: {v['usuario']}    ·    clientes: {v.get('num_clientes', 0)}"
                if v.get("email"):
                    det += f"    ·    {v.get('email')}"
                tk.Label(f, text=det, bg=f["bg"], fg="#94A3B8", font=self.f_norm, anchor="w"
                         ).pack(fill="x", padx=12, pady=(2, 6))
                bar = tk.Frame(f, bg=f["bg"]); bar.pack(fill="x", padx=12, pady=(0, 11))
                def _b(txt, color, cmd):
                    return RoundedButton(bar, text=txt, bg=color, fg="white",
                                     padx=12, pady=5, font=("Segoe UI", 9, "bold"), cursor="hand2",
                                     command=cmd)
                _b("✏ Editar", "#2563EB", lambda c=vid: self._editar_vendedor(win, c)).pack(side="left", padx=(0, 6))
                _b("👥 Ver clientes", "#0EA5E9", lambda c=vid: self._ver_clientes_vendedor(c)).pack(side="left", padx=6)
                _b(("Activar" if not hab else "Desactivar"), (COLOR_VERDE if not hab else "#D97706"),
                   lambda c=vid, h=hab: (set_vendedor_habilitado(c, not h), _recargar())).pack(side="left", padx=6)
                _b("🗑 Eliminar", COLOR_ROJO, lambda c=vid, n=nombre: _eliminar(c, n)).pack(side="right")
        self._vend_recargar = _recargar
        _recargar()
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=6, cursor="hand2",
                  command=win.destroy).pack(fill="x", padx=12, pady=(4, 10))

    def _editar_vendedor(self, parent, vid):
        from tkinter import messagebox
        v = next((x for x in listar_vendedores() if x["id"] == vid), None)
        if not v:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Editar vendedor")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="EDITAR VENDEDOR", bg=COLOR_AZUL, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#0F172A", padx=24, pady=12); frm.pack()
        campos = [("Nombre", "nombre"), ("Apellido", "apellido"),
                  ("Usuario", "usuario"), ("Email", "email"), ("Teléfono", "telefono")]
        vs = {}
        for i, (lbl, key) in enumerate(campos):
            tk.Label(frm, text=lbl + ":", bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                     anchor="e", width=12).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
            var = tk.StringVar(value=str(v.get(key, "") or "")); vs[key] = var
            tk.Entry(frm, textvariable=var, font=self.f_norm, width=26, bg="#1E293B", fg="white",
                     insertbackground="white", relief="flat").grid(row=i, column=1, sticky="w",
                     pady=4, ipady=3)
        def _guardar():
            upd = {k: var.get().strip() for k, var in vs.items()}
            if not upd.get("usuario"):
                messagebox.showerror("Editar", "El usuario no puede quedar vacío.", parent=dlg); return
            # La clave NO se cambia aquí: tiene su propia sección abajo.
            actualizar_vendedor(vid, **upd)
            dlg.destroy()
            if getattr(self, "_vend_recargar", None):
                try: self._vend_recargar()
                except Exception: pass
            messagebox.showinfo("Guardado", "Vendedor actualizado.", parent=parent)
        RoundedButton(dlg, text="GUARDAR", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=24, pady=(6, 6))
        # (El vendedor NO entra al sistema: es solo una referencia para la comisión, así que
        #  ya no tiene contraseña. Lo administra el superadmin.)
        RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=24, pady=(4, 14))

    def _crear_vendedor(self, parent):
        from tkinter import messagebox
        dlg = tk.Toplevel(self.root); dlg.title("Nuevo referido")
        dlg.withdraw()
        dlg.configure(bg="#0F172A"); dlg.resizable(False, False)
        tk.Label(dlg, text="NUEVO REFERIDO", bg=COLOR_AZUL, fg="white", font=self.f_sub,
                 pady=8).pack(fill="x")

        # Ya no hay dos tipos: la figura del "beacon" (referido externo sin acceso)
        # se eliminó — todos son vendedores y todos entran al sistema con su usuario
        # y su clave. La variable se conserva fija para no tocar el resto del flujo.
        tipo_var = tk.StringVar(value="vendedor")
        tf = tk.Frame(dlg, bg="#0F172A", padx=20, pady=(10, 0)); tf.pack(fill="x")
        tk.Label(tf, text="El vendedor entra al sistema con su usuario y su clave, y ve "
                 "únicamente a sus propios clientes.",
                 bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 9), anchor="w",
                 wraplength=430, justify="left").pack(anchor="w")

        frm = tk.Frame(dlg, bg="#0F172A", padx=20, pady=10); frm.pack()
        vs = {}
        for i, (lbl, key, dflt) in enumerate([
            ("Nombre:", "nombre", ""), ("Apellido:", "apellido", ""),
            ("País:", "pais", ""), ("Email:", "email", ""),
            ("Teléfono:", "telefono", ""), ("Usuario:", "usuario", ""),
            ("% comisión def.:", "porcentaje", "0.45")]):
            tk.Label(frm, text=lbl, bg="#0F172A", fg="#CBD5E1", anchor="e", width=18,
                     font=self.f_norm).grid(row=i, column=0, sticky="e", pady=3, padx=(0, 6))
            v = tk.StringVar(value=dflt); vs[key] = v
            tk.Entry(frm, textvariable=v, font=self.f_norm, width=24, relief="flat"
                     ).grid(row=i, column=1, sticky="w", pady=3, ipady=3)
        # Clave: solo aplica (y se exige) si es Vendedor. La fila queda SIEMPRE
        # reservada (nunca se agrega/quita con grid_remove) para que el tamaño de
        # la ventana, calculado una sola vez más abajo, no quede corto al elegir
        # "Vendedor" — solo se habilita/deshabilita el campo.
        pw_row = len(vs) + 1
        lbl_pw = tk.Label(frm, text="Clave de acceso:", bg="#0F172A", fg="#CBD5E1",
                          anchor="e", width=18, font=self.f_norm)
        lbl_pw.grid(row=pw_row, column=0, sticky="e", pady=3, padx=(0, 6))
        v_pw = tk.StringVar()
        ent_pw = tk.Entry(frm, textvariable=v_pw, font=self.f_norm, width=24,
                          relief="flat", show="*")
        ent_pw.grid(row=pw_row, column=1, sticky="w", pady=3, ipady=3)
        def _toggle_pw():
            if tipo_var.get() == "vendedor":
                ent_pw.configure(state="normal", bg="white")
                lbl_pw.configure(fg="#CBD5E1")
            else:
                v_pw.set("")
                ent_pw.configure(state="disabled", bg="#1E293B")
                lbl_pw.configure(fg="#475569")
        _toggle_pw()

        lbl_e = tk.Label(dlg, text="", bg="#0F172A", fg="#F87171", font=self.f_norm)
        lbl_e.pack()
        def _crear():
            usr = vs["usuario"].get().strip()
            tipo = tipo_var.get()
            if not usr:
                lbl_e.configure(text="El usuario (identificador) es obligatorio"); return
            if usr.upper() == SUPER_ADMIN["usuario"]:
                lbl_e.configure(text="Usuario reservado"); return
            if tipo == "vendedor" and len(v_pw.get()) < 4:
                lbl_e.configure(text="La clave del vendedor debe tener al menos 4 caracteres"); return
            try:
                pct = float(vs["porcentaje"].get() or 5)
            except ValueError:
                lbl_e.configure(text="% inválido"); return
            vid = crear_vendedor(usr, v_pw.get(), vs["nombre"].get().strip(),
                                 vs["apellido"].get().strip(), vs["email"].get().strip(),
                                 vs["telefono"].get().strip(), vs["pais"].get().strip(), pct,
                                 tipo=tipo)
            if vid is None:
                lbl_e.configure(text="Ese usuario ya existe"); return
            dlg.destroy()
            messagebox.showinfo("Vendedor creado", f"Vendedor «{usr}» creado.", parent=parent)
        RoundedButton(dlg, text="CREAR", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_crear
                  ).pack(fill="x", padx=20, pady=(6, 14))

        dlg.update_idletasks()
        w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        x = self.root.winfo_x() + (self.root.winfo_width()  - w) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f"{w}x{h}+{x}+{y}")
        dlg.deiconify()
        dlg.grab_set()

    def _ver_clientes_vendedor(self, vendedor_id):
        from tkinter import Toplevel, Text, Scrollbar
        win = Toplevel(self.root); win.title("Clientes del vendedor")
        win.geometry("640x460"); win.configure(bg="#0F172A")
        tk.Label(win, text="CLIENTES DE ESTE VENDEDOR", bg=COLOR_AZUL, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        f = tk.Frame(win); f.pack(fill="both", expand=True, padx=10, pady=8)
        sc = Scrollbar(f); sc.pack(side="right", fill="y")
        tx = Text(f, yscrollcommand=sc.set, font=self.f_mono, bg="#0F172A", fg="#E5E7EB")
        tx.pack(fill="both", expand=True); sc.config(command=tx.yview)
        for c in clientes_de_vendedor(vendedor_id):
            tx.insert("end", f"{c.get('nombre_negocio') or c['usuario']}  [{c['usuario']}]  "
                             f"{c.get('porcentaje',0):.2f}%  "
                             f"{'HAB' if c['habilitado'] else 'INHAB'}\n")
        tx.configure(state="disabled")
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=10, pady=(0, 10))

    def _ventana_salud_conexion(self):
        """Estado en vivo de las fuentes de datos (TVG/TwinSpires/Stake/daemon de
        resultados) y del servidor central del VPS (placeholder hasta que exista).
        Se auto-refresca mientras esté abierta."""
        win = tk.Toplevel(self.root); win.title("Salud de conexión")
        win.configure(bg="#0F172A"); win.geometry("640x600"); win.minsize(560, 480)
        tk.Label(win, text="📡 Salud de conexión", bg="#0891B2", fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")
        cont = tk.Frame(win, bg="#0F172A", padx=18, pady=14); cont.pack(fill="both", expand=True)

        def _fila(parent):
            f = tk.Frame(parent, bg="#1E293B"); f.pack(fill="x", pady=4)
            punto = tk.Label(f, text="●", bg="#1E293B", font=self.f_sub)
            punto.pack(side="left", padx=(10, 8), pady=8)
            txt = tk.Label(f, bg="#1E293B", fg="white", font=self.f_norm, anchor="w", justify="left")
            txt.pack(side="left", fill="both", expand=True, pady=8, padx=(0, 10))
            # El texto se envuelve al ancho REAL de la fila (se recalcula cada vez
            # que la ventana cambia de tamaño) en vez de quedar en una sola línea
            # larga que obliga a agrandar la ventana para leerlo completo.
            f.bind("<Configure>", lambda e: txt.configure(wraplength=max(120, e.width - 60)))
            return punto, txt

        filas = {k: _fila(cont) for k in ("tvg", "ts", "stake", "resultados", "vps")}

        def _actualizar():
            if not win.winfo_exists():
                return
            ahora = _time_mod.time()
            # TVG
            try:
                caido = bool(_tvg_esta_caido())
            except Exception:
                caido = True
            p, t = filas["tvg"]
            p.configure(fg=(COLOR_ROJO if caido else COLOR_VERDE))
            t.configure(text="TVG (odds, resultados, tarjeta del día)\n" +
                             ("⚠ sin respuesta reciente" if caido else "✓ conectado"))
            # TwinSpires
            p, t = filas["ts"]
            try:
                edad = ahora - os.path.getmtime(TS_OFF_PATH)
                ok = edad < 90
                detalle = f"✓ activo (hace {int(edad)}s)" if ok else f"⚠ sin datos hace {int(edad)}s"
            except Exception:
                ok, detalle = False, "⚠ nunca reportó (¿daemon corriendo?)"
            p.configure(fg=(COLOR_VERDE if ok else COLOR_ROJO))
            t.configure(text=f"TwinSpires (cierre exacto de carreras)\n{detalle}")
            # Stake: se considera "conectado" por el LATIDO (heartbeat periódico
            # del userscript, llega haya o no una carrera cerrando ahora mismo),
            # NO por la última vez que cerró una carrera de verdad — antes se
            # confundían las dos cosas y se veía "sin conexión" solo por no haber
            # ninguna carrera activa en ese momento, aunque el userscript
            # estuviera perfectamente despierto. NO depende de stake_url.txt (eso
            # es solo para el daemon_stake.py opcional, otro camino distinto).
            p, t = filas["stake"]
            receptor_ok = _stake_receptor_vivo()
            edad_latido = _stake_ultimo_latido_hace()
            edad_senal = _stake_ultima_senal_hace()
            _ult_cierre = (f"  ·  último cierre real hace {int(edad_senal/60)} min"
                           if edad_senal is not None else "  ·  sin cierres reales todavía")
            if not receptor_ok:
                p.configure(fg=COLOR_ROJO)
                t.configure(text="Stake (userscript → receptor local)\n"
                                 "✗ el receptor local no responde — reinicia la app")
            elif edad_latido is None:
                p.configure(fg="#F59E0B")
                t.configure(text="Stake (userscript → receptor local)\n"
                                 "⚠ receptor activo, pero nunca llegó ni un latido — "
                                 "¿el userscript está instalado y activo en la pestaña de Stake? "
                                 "(si tu userscript es viejo y todavía no manda el latido periódico, "
                                 "actualízalo)")
            elif edad_latido < 60:
                p.configure(fg=COLOR_VERDE)
                t.configure(text=f"Stake (userscript → receptor local)\n"
                                 f"✓ conectado y observando (latido hace {int(edad_latido)}s){_ult_cierre}")
            else:
                p.configure(fg="#F59E0B")
                t.configure(text=f"Stake (userscript → receptor local)\n"
                                 f"⚠ sin latido hace {edad_latido/60:.0f} min — la pestaña de Stake "
                                 f"probablemente se cerró o el userscript se detuvo{_ult_cierre}")
            # Daemon de resultados
            p, t = filas["resultados"]
            try:
                edad = ahora - os.path.getmtime(RESULTADOS_HB_PATH)
                ok = edad < 180
                detalle = f"✓ activo (hace {int(edad)}s)" if ok else f"⚠ sin datos hace {int(edad)}s"
            except Exception:
                ok, detalle = False, "⚠ nunca reportó (¿daemon corriendo?)"
            p.configure(fg=(COLOR_VERDE if ok else COLOR_ROJO))
            t.configure(text=f"Daemon de resultados (pagos_carrera)\n{detalle}")
            # Servidor central (VPS) — todavía no existe.
            p, t = filas["vps"]
            p.configure(fg="#64748B")
            t.configure(text="Servidor central (VPS)\n○ no configurado todavía — pendiente de montar")
            try: win.after(4000, _actualizar)
            except Exception: pass
        _actualizar()

        RoundedButton(win, text="Cerrar", bg="#475569", fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=18, pady=(0, 14))

    def _agregar_cliente(self):
        """Alta de cliente con TODA la ficha comercial (la creas TÚ, no el cliente)."""
        from tkinter import messagebox
        dlg = tk.Toplevel(self.root); dlg.title("Agregar cliente")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="NUEVO CLIENTE", bg=COLOR_AZUL, fg="white",
                 font=self.f_tit, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#0F172A", padx=24, pady=12); frm.pack()
        campos = [
            ("Nombre del local:",   "nombre_negocio", ""),
            ("Usuario (login):",    "usuario", ""),
            ("Nombre:",             "nombre", ""),
            ("Contraseña:",         "password", ""),
            ("Apellido:",           "apellido", ""),
            ("% que paga:",         "porcentaje", "0.45"),
            ("País:",               "pais", ""),
            ("N° de locales:",      "num_locales", "1"),
            ("Teléfono / contacto:","contacto", ""),
            ("N° de cajeros (dispositivos):", "num_cajas", "1"),
            ("Email:",              "email", ""),
            ("Recomendado por:",    "referido_por", ""),
            ("Medios de pago preferidos:", "medios_pago", ""),
            # El "% del recomendador" se quitó: el margen del vendedor YA NO se
            # carga a mano, sale de la resta (% total del cliente − % de StableTrack).
            # Tenerlo suelto solo servía para que los dos números se contradijeran.
            ("Notas / comentarios:","notas", ""),
        ]
        vars_ = {}
        # Dos columnas de campos para que el formulario no quede demasiado alto.
        for i, (lbl, key, dflt) in enumerate(campos):
            col = (i % 2) * 2
            row = i // 2
            tk.Label(frm, text=lbl, bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                     anchor="e", width=22).grid(row=row, column=col, sticky="e",
                                                pady=3, padx=(0, 8))
            v = tk.StringVar(value=dflt); vars_[key] = v
            tk.Entry(frm, textvariable=v, font=self.f_norm, width=22,
                     bg="#1E293B", fg="white", insertbackground="white",
                     relief="flat").grid(row=row, column=col + 1, sticky="w",
                                         pady=3, padx=(0, 14), ipady=3)
        lbl_e = tk.Label(dlg, text="", bg="#0F172A", fg="#F87171", font=self.f_norm)
        lbl_e.pack()
        def _crear():
            usr = vars_["usuario"].get().strip(); pw = vars_["password"].get()
            if not usr or not pw:
                lbl_e.configure(text="Usuario y contraseña son obligatorios"); return
            if usr.upper() in (SUPER_ADMIN["usuario"], "DUEÑO"):
                lbl_e.configure(text="Ese usuario está reservado"); return
            try:
                pct = float(vars_["porcentaje"].get() or 5)
                nloc = int(vars_["num_locales"].get() or 1)
                ncaj = int(vars_["num_cajas"].get() or 1)
            except ValueError:
                lbl_e.configure(text="Revisa los campos numéricos (%, locales, cajas)"); return
            cid = crear_cliente(
                usr, pw, vars_["nombre_negocio"].get().strip(), pct,
                nombre=vars_["nombre"].get().strip(), apellido=vars_["apellido"].get().strip(),
                pais=vars_["pais"].get().strip(), num_locales=nloc, num_cajas=ncaj,
                contacto=vars_["contacto"].get().strip(),
                referido_por=vars_["referido_por"].get().strip())
            if cid is None:
                lbl_e.configure(text="Ese usuario ya existe"); return
            # Datos de contacto adicionales (email, medios de pago, notas).
            actualizar_cliente(cid,
                               email=vars_["email"].get().strip(),
                               medios_pago=vars_["medios_pago"].get().strip(),
                               notas=vars_["notas"].get().strip())
            # Fija el límite de dispositivos (cajeros) y genera el CÓDIGO ligado a este
            # cliente. El superadmin se lo entrega al cliente para activar sus equipos.
            set_dispositivos_codigo(cid, ncaj)
            codigo = generar_codigo_cliente(cid, num_cajeros=ncaj, porcentaje=pct,
                                            num_locales=nloc)
            dlg.destroy()
            self._refrescar()
            self._mostrar_codigo(codigo, ncaj, vars_["nombre_negocio"].get().strip() or usr)
        RoundedButton(dlg, text="CREAR CLIENTE", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2",
                  command=_crear).pack(fill="x", padx=24, pady=(6, 16))

    def _mostrar_codigo(self, codigo, num_cajeros, nombre):
        """Muestra al superadmin el código de activación recién generado, para que se
        lo dé al cliente. El código NO se le muestra al cliente en ningún lado."""
        dlg = tk.Toplevel(self.root); dlg.title("Código de activación")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="✅  CLIENTE CREADO", bg=COLOR_VERDE, fg="white",
                 font=self.f_tit, pady=10).pack(fill="x")
        cont = tk.Frame(dlg, bg="#0F172A", padx=30, pady=18); cont.pack()
        tk.Label(cont, text=f"Entrégale este código a «{nombre}»\npara que active sus equipos:",
                 bg="#0F172A", fg="#CBD5E1", font=self.f_norm, justify="center").pack(pady=(0, 10))
        ent = tk.Entry(cont, font=("Consolas", 20, "bold"), justify="center",
                       bg="#1E293B", fg="#4ADE80", relief="flat", width=14)
        ent.insert(0, codigo); ent.configure(state="readonly")
        ent.pack(ipady=10)
        tk.Label(cont, text=f"Activa: 1 dueño + {num_cajeros} cajero(s)  "
                            f"(CAJ001…CAJ{num_cajeros:03d})",
                 bg="#0F172A", fg="#94A3B8", font=self.f_norm).pack(pady=(10, 0))

        def _copiar():
            try:
                self.root.clipboard_clear(); self.root.clipboard_append(codigo)
                btn_cp.configure(text="✓ Copiado")
            except Exception:
                pass
        btn_cp = RoundedButton(dlg, text="📋 Copiar código", bg=COLOR_AZUL, fg="white",
                           font=self.f_sub, pady=8, cursor="hand2",
                           command=_copiar)
        btn_cp.pack(fill="x", padx=30, pady=(14, 6))
        RoundedButton(dlg, text="Listo", bg="#475569", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=30, pady=(0, 16))

    def _ver_info(self, cliente_id):
        cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
        if not cli:
            return
        win = tk.Toplevel(self.root); win.title("Ficha del cliente")
        win.configure(bg="#0F172A"); win.grab_set(); win.resizable(False, True)
        tk.Label(win, text="FICHA DEL CLIENTE", bg=COLOR_AZUL, fg="white",
                 font=self.f_tit, pady=8).pack(fill="x")
        # Cerrar fijo abajo (empaquetado ANTES del cuerpo para que nunca se corte).
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                      font=self.f_sub, pady=8, cursor="hand2",
                      command=win.destroy).pack(side="bottom", fill="x", padx=26, pady=(4, 16))
        # Cuerpo scrolleable (la ficha es larga y antes se cortaba abajo).
        _cont = tk.Frame(win, bg="#0F172A"); _cont.pack(fill="both", expand=True)
        _cv = tk.Canvas(_cont, bg="#0F172A", highlightthickness=0)
        _sb = tk.Scrollbar(_cont, orient="vertical", command=_cv.yview)
        _cv.configure(yscrollcommand=_sb.set)
        _sb.pack(side="right", fill="y"); _cv.pack(side="left", fill="both", expand=True)
        body = tk.Frame(_cv, bg="#0F172A"); _wid = _cv.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: _cv.configure(scrollregion=_cv.bbox("all")))
        _cv.bind("<Configure>", lambda e: _cv.itemconfigure(_wid, width=e.width))
        _cv.bind("<Enter>", lambda e: _cv.bind_all("<MouseWheel>",
                 lambda ev: _cv.yview_scroll(int(-ev.delta / 120), "units")))
        _cv.bind("<Leave>", lambda e: _cv.unbind_all("<MouseWheel>"))
        f = tk.Frame(body, bg="#0F172A", padx=26, pady=14); f.pack(fill="x")
        _dsg_info = desglose_cliente(cliente_id, cli)
        filas = [
            ("Local", cli.get("nombre_negocio")),
            ("Nombre", f"{cli.get('nombre','')} {cli.get('apellido','')}".strip()),
            ("País", cli.get("pais")),
            ("N° de locales", cli.get("num_locales")),
            ("N° de cajas", cli.get("num_cajas")),
            ("Contacto", cli.get("contacto")),
            ("Teléfono", cli.get("telefono")),
            ("Email", cli.get("email") or "—"),
            ("Medios de pago", cli.get("medios_pago") or "—"),
            ("Notas", cli.get("notas") or "—"),
            ("Usuario", cli.get("usuario")),
            # Se muestra el reparto REAL (calculado), no un porcentaje suelto que
            # nadie mantenía: total = mi parte fija + el margen del vendedor.
            ("% que paga", f'{_dsg_info["pct_total"]:.2f}%'),
            ("  → StableTrack", f'{_dsg_info["pct_stabletrack"]:.2f}%  '
                             f'({formato_monto(_dsg_info["generado_stabletrack"])})'),
            ("  → del vendedor", f'{_dsg_info["pct_vendedor"]:.2f}%  '
                                 f'({formato_monto(_dsg_info["generado_vendedor"])})'),
            ("Recomendado por", cli.get("referido_por") or "—"),
            ("Registrado", cli.get("fecha_registro")),
            ("Estado", "HABILITADO" if cli.get("habilitado") else "DESHABILITADO"),
        ]
        for i, (k, v) in enumerate(filas):
            tk.Label(f, text=k + ":", bg="#0F172A", fg="#93C5FD", font=self.f_sub,
                     anchor="e", width=18).grid(row=i, column=0, sticky="e", pady=4, padx=(0,10))
            tk.Label(f, text=str(v if v not in (None, "") else "—"), bg="#0F172A",
                     fg="white", font=self.f_norm, anchor="w").grid(row=i, column=1, sticky="w", pady=4)
        # Cajas del cliente con su número de identificación ALEATORIO
        cajas = listar_cajeros(cliente_id)
        tk.Label(body, text="CAJAS Y SUS NÚMEROS DE ID (para tickets)",
                 bg="#0B1220", fg="#93C5FD", font=self.f_sub, pady=5).pack(fill="x", padx=0, pady=(6,0))
        fc = tk.Frame(body, bg="#0F172A", padx=26, pady=6); fc.pack(fill="x")
        if cajas:
            for login, d in sorted(cajas.items()):
                tk.Label(fc, text=f"{login}  ({d.get('nombre','')})", bg="#0F172A",
                         fg="white", font=self.f_norm, anchor="w", width=26).pack(side="top", anchor="w")
                tk.Label(fc, text=f"      N° ID: {d.get('caja_num', 0):04d}", bg="#0F172A",
                         fg="#4ADE80", font=self.f_mono, anchor="w").pack(side="top", anchor="w")
        else:
            tk.Label(fc, text="(sin cajas registradas)", bg="#0F172A", fg="#94A3B8",
                     font=self.f_norm).pack(anchor="w")
        # LOCALES y sus ENCARGADOS (el número del encargado suele ser distinto al del dueño).
        locs = listar_locales(cliente_id)
        tk.Label(body, text="LOCALES Y ENCARGADOS (para contactarlos)", bg="#0B1220",
                 fg="#93C5FD", font=self.f_sub, pady=5).pack(fill="x", pady=(6, 0))
        fl = tk.Frame(body, bg="#0F172A", padx=26, pady=6); fl.pack(fill="x")
        if locs:
            for l in locs:
                cont = " · ".join([x for x in (l.get("telefono"), l.get("email")) if x]) or "sin contacto"
                enc = l.get("encargado") or "—"
                dirl = " · ".join([x for x in (l.get("direccion"), l.get("ciudad"), l.get("pais")) if x])
                tk.Label(fl, text=f"• {l.get('nombre') or '(local)'}   —   Encargado: {enc}   ·   {cont}"
                         + (f"   ·   {dirl}" if dirl else ""),
                         bg="#0F172A", fg="white", font=self.f_norm, anchor="w",
                         justify="left").pack(side="top", anchor="w", pady=1)
        else:
            tk.Label(fl, text="(sin locales)", bg="#0F172A", fg="#94A3B8",
                     font=self.f_norm).pack(anchor="w")
        win.update_idletasks()
        h = min(body.winfo_reqheight() + 110, int(win.winfo_screenheight() * 0.85))
        win.geometry(f"560x{int(h)}")

    def _editar_cliente(self, cliente_id):
        """Editar la info de un cliente: datos, USUARIO y CONTRASEÑA."""
        from tkinter import messagebox
        cli = next((c for c in listar_clientes() if c["id"] == cliente_id), None)
        if not cli:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Editar cliente")
        dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="EDITAR CLIENTE", bg=COLOR_AZUL, fg="white",
                 font=self.f_tit, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#0F172A", padx=24, pady=12); frm.pack()
        campos = [
            ("Nombre del local:", "nombre_negocio"), ("Nombre:", "nombre"),
            ("Apellido:", "apellido"), ("País:", "pais"),
            ("N° de locales:", "num_locales"), ("N° de cajas:", "num_cajas"),
            ("Contacto:", "contacto"), ("Usuario:", "usuario"),
            # "% que paga" es el TOTAL que el vendedor le cobra al cliente. De ahí
            # sale todo: mi parte fija y el margen del vendedor (la resta).
            ("% que paga:", "porcentaje"), ("Recomendado por:", "referido_por"),
        ]
        vs = {}
        for i, (lbl, key) in enumerate(campos):
            tk.Label(frm, text=lbl, bg="#0F172A", fg="#CBD5E1", font=self.f_norm,
                     anchor="e", width=20).grid(row=i, column=0, sticky="e", pady=3, padx=(0,8))
            v = tk.StringVar(value=str(cli.get(key, "") if cli.get(key) is not None else "")); vs[key] = v
            tk.Entry(frm, textvariable=v, font=self.f_norm, width=26, bg="#1E293B",
                     fg="white", insertbackground="white", relief="flat").grid(
                     row=i, column=1, sticky="w", pady=3, ipady=3)
        lbl_e = tk.Label(dlg, text="", bg="#0F172A", fg="#F87171", font=self.f_norm); lbl_e.pack()
        def _guardar():
            usr = vs["usuario"].get().strip()
            if not usr:
                lbl_e.configure(text="El usuario no puede quedar vacío"); return
            if usr.upper() == SUPER_ADMIN["usuario"]:
                lbl_e.configure(text="Ese usuario está reservado"); return
            try:
                campos_ok = dict(
                    usuario=usr, nombre_negocio=vs["nombre_negocio"].get().strip(),
                    nombre=vs["nombre"].get().strip(), apellido=vs["apellido"].get().strip(),
                    pais=vs["pais"].get().strip(), contacto=vs["contacto"].get().strip(),
                    referido_por=vs["referido_por"].get().strip(),
                    porcentaje=float(vs["porcentaje"].get() or 0),
                    num_locales=int(vs["num_locales"].get() or 1),
                    num_cajas=int(vs["num_cajas"].get() or 1))
            except ValueError:
                lbl_e.configure(text="Revisa los campos numéricos"); return
            ok, msg = actualizar_cliente(cliente_id, **campos_ok)
            if not ok:
                lbl_e.configure(text=msg); return
            dlg.destroy()
            messagebox.showinfo("Guardado", "Cliente actualizado.", parent=self.root)
            self._refrescar()
        RoundedButton(dlg, text="GUARDAR CAMBIOS", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2",
                  command=_guardar).pack(fill="x", padx=24, pady=(6, 16))
        # NOTA: a propósito NO hay forma de cambiarle la clave al cliente desde acá.
        # Una vez entregada la cuenta, la clave es del cliente — ni superadmin ni
        # vendedor deben poder tomarla sin que él lo pida (para eso existe el flujo
        # de "olvidé mi clave" → solicitud → el propio cliente recibe la nueva).

    def _logout(self):
        from tkinter import messagebox
        if not messagebox.askyesno("Confirmar", "¿Cerrar sesión?", parent=self.root):
            return
        for w in self.root.winfo_children():
            w.destroy()
        nuevo = _pantalla_login(self.root)
        if nuevo is None:
            self.root.destroy(); return
        _lanzar_por_rol(self.root, nuevo)


def _crear_area_chat(parent, bg):
    """Área de chat scrolleable (canvas + frame interno) para burbujas. (wrap, cv, inner)."""
    wrap = tk.Frame(parent, bg=bg)
    cv = tk.Canvas(wrap, bg=bg, highlightthickness=0)
    sb = tk.Scrollbar(wrap, orient="vertical", command=cv.yview)
    cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
    cv.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(cv, bg=bg)
    wid = cv.create_window((0, 0), window=inner, anchor="nw")
    inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
    cv._burbuja_labels = []   # labels de texto de cada burbuja (para re-ajustar el wrap)
    def _on_cfg(e):
        cv.itemconfigure(wid, width=e.width)
        # El texto de las burbujas SIEMPRE se ajusta al ancho actual de la ventana,
        # sin cortar palabras (wrap dinámico en cada resize).
        wl = max(160, e.width - 80)
        for lb in getattr(cv, "_burbuja_labels", []):
            try: lb.configure(wraplength=wl)
            except tk.TclError: pass
        # Al redimensionar, mantener a la vista los ÚLTIMOS mensajes (siempre legibles).
        try:
            cv.update_idletasks()
            cv.configure(scrollregion=(0, 0, e.width, inner.winfo_reqheight()))
            cv.yview_moveto(1.0)
        except tk.TclError:
            pass
    cv.bind("<Configure>", _on_cfg)
    cv.bind("<Enter>", lambda e: cv.bind_all("<MouseWheel>",
            lambda ev: cv.yview_scroll(int(-ev.delta / 120), "units")))
    cv.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))
    return wrap, cv, inner


def _pintar_burbujas(inner, cv, mensajes, mio, bg, estilos):
    """Pinta el chat como BURBUJAS estilo WhatsApp: los míos a la derecha, el resto a la
    izquierda; lo más NUEVO abajo y auto-scroll al fondo. mio = valor de 'de' que va a la
    derecha. estilos = {de: (bg_burbuja, fg, etiqueta)}."""
    for w in inner.winfo_children():
        w.destroy()
    cv._burbuja_labels = []
    _w = cv.winfo_width()
    wl = max(160, (_w if _w > 10 else 460) - 80)   # ancho de wrap según la ventana actual
    for m in mensajes:
        de = m.get("de", "")
        derecha = (de == mio)
        bcol, fcol, etq = estilos.get(de, ("#334155", "#E5E7EB", de or "?"))
        row = tk.Frame(inner, bg=bg); row.pack(fill="x", pady=5, padx=12)
        burb = tk.Frame(row, bg=bcol)
        burb.pack(side=("right" if derecha else "left"))
        tk.Label(burb, text=etq, bg=bcol, fg=fcol, font=("Segoe UI", 11, "bold"),
                 anchor="w").pack(anchor="w", padx=14, pady=(8, 1))
        _lbl_txt = tk.Label(burb, text=m.get("texto", ""), bg=bcol, fg=fcol, font=("Segoe UI", 13),
                 wraplength=wl, justify="left")
        _lbl_txt.pack(anchor="w", padx=14, pady=(0, 3))
        cv._burbuja_labels.append(_lbl_txt)
        fecha = m.get("fecha", "") or ""
        hora = fecha[11:16] if len(fecha) >= 16 else ""
        if hora:
            tk.Label(burb, text=hora, bg=bcol, fg=fcol,
                     font=("Segoe UI", 9)).pack(anchor="e", padx=14, pady=(0, 7))
    inner.update_idletasks()
    try:
        h = inner.winfo_reqheight()
        w = cv.winfo_width() or inner.winfo_reqwidth()
        cv.configure(scrollregion=(0, 0, w, h))   # top=0: no se puede subir del primer msg
        cv.yview_moveto(1.0)                        # auto-scroll al fondo (lo más nuevo abajo)
    except Exception:
        pass


def _acortar(texto, maximo):
    """Acorta con puntos suspensivos. Recortar por ancho fijo dejaba nombres
    cortados por los dos lados ("iente de Prueba (luisv"), ilegibles."""
    t = str(texto or "")
    return t if len(t) <= maximo else t[:maximo - 1].rstrip() + "…"


def _configurar_scrollbars(root):
    """Scrollbars VISIBLES y consistentes en TODA la app (dueño/cajero/superadmin).
    Antes eran una línea imperceptible. Se aplica global: los tk.Scrollbar clásicos vía
    option_add (afecta a todas las ventanas que se creen después) y los ttk.Scrollbar
    vía estilo. Pulgar gris medio (visible en fondo claro y oscuro) + canal contrastado
    + ancho 15px."""
    # Barra FINA y discreta. Antes era de 15px con el canal en gris CLARO (#CBD5E1):
    # sobre los paneles oscuros quedaba una franja ancha y brillante que cantaba.
    # Ahora el canal es del color del panel y solo se ve el pulgar.
    THUMB = "#64748B"; THUMB_ACT = "#94A3B8"; CANAL = "#1E293B"; ANCHO = 9
    try:
        root.option_add("*Scrollbar.width", ANCHO)
        root.option_add("*Scrollbar.borderWidth", 0)
        root.option_add("*Scrollbar.elementBorderWidth", 0)
        root.option_add("*Scrollbar.highlightThickness", 0)
        root.option_add("*Scrollbar.relief", "flat")
        root.option_add("*Scrollbar.troughColor", CANAL)
        root.option_add("*Scrollbar.background", THUMB)
        root.option_add("*Scrollbar.activeBackground", THUMB_ACT)
    except Exception:
        pass
    try:
        from tkinter import ttk
        st = ttk.Style()
        for orient in ("Vertical", "Horizontal"):
            st.configure(f"{orient}.TScrollbar", background=THUMB, troughcolor=CANAL,
                         bordercolor=CANAL, arrowcolor=CANAL, relief="flat",
                         borderwidth=0, width=ANCHO, arrowsize=ANCHO)
            st.map(f"{orient}.TScrollbar",
                   background=[("active", THUMB_ACT), ("pressed", THUMB_ACT)])
    except Exception:
        pass


def _lanzar_por_rol(root, usuario):
    """Enruta al panel según el rol: superadmin / dueño / vendedor / cajero.
    Los BEACON (antes: "vendedor" sin distinción) siguen sin entrar al sistema —
    son solo una referencia para la comisión. Un VENDEDOR (tipo='vendedor', con
    clave real) sí entra, y ve solo sus propios clientes referidos."""
    _configurar_scrollbars(root)   # scrollbars visibles y consistentes en todos los perfiles
    rol = usuario.get("rol")
    if rol == "superadmin":
        return SuperAdminApp(root, usuario=usuario)
    if rol == "dueño":
        return DueñoApp(root, usuario=usuario)
    if rol == "vendedor":
        return VendedorApp(root, usuario=usuario)
    return CajeroApp(root, usuario=usuario)


def _pantalla_login(root: tk.Tk):
    """
    Muestra login como Toplevel sobre la ventana principal (que está oculta).
    Bloquea hasta que el usuario se autentique o cierre.
    Devuelve dict de usuario o None.
    """
    resultado = {"usuario": None}

    # ── Paleta ────────────────────────────────────────────────────────────────
    C_BG     = "#0F172A"   # fondo oscuro principal
    C_PANEL  = "#1E293B"   # tarjeta central
    C_BORDE  = "#334155"   # bordes sutiles
    C_INPUT  = "#0F172A"   # fondo de inputs
    C_TEXTO  = "#F1F5F9"   # texto principal
    C_SEC    = "#94A3B8"   # texto secundario
    C_ERR    = "#FCA5A5"   # error (rojo claro)
    C_AZUL   = "#1E3A8A"   # azul marca
    C_AZUL2  = "#2563EB"   # azul hover
    C_NARJ   = "#D97706"   # naranja acento
    C_ACENTO = "#F59E0B"   # naranja claro

    win = tk.Toplevel(root)
    win.title("StableTrack Pro")
    win.resizable(False, False)
    win.configure(bg=C_BG)
    win.grab_set()

    win.update_idletasks()
    W, H = 440, 500
    sx = (win.winfo_screenwidth()  - W) // 2
    sy = (win.winfo_screenheight() - H) // 2
    win.geometry(f"{W}x{H}+{sx}+{sy}")

    # ══════════════════════════════════════════════════════════════════════════
    # FRANJA SUPERIOR DE COLOR (acento naranja)
    # ══════════════════════════════════════════════════════════════════════════
    tk.Frame(win, bg=C_NARJ, height=4).pack(fill="x")

    # ══════════════════════════════════════════════════════════════════════════
    # CABECERA
    # ══════════════════════════════════════════════════════════════════════════
    cab = tk.Frame(win, bg=C_BG)
    cab.pack(fill="x", pady=(30, 0))

    # Ícono en círculo azul simulado con label
    ic_frame = tk.Frame(cab, bg=C_AZUL, width=56, height=56)
    ic_frame.pack()
    ic_frame.pack_propagate(False)
    tk.Label(ic_frame, text="🏇", font=("Segoe UI", 22),
             bg=C_AZUL, fg="white").place(relx=0.5, rely=0.5, anchor="center")

    tk.Label(cab, text="StableTrack Pro",
             font=("Segoe UI", 17, "bold"),
             bg=C_BG, fg=C_TEXTO).pack(pady=(10, 2))
    tk.Label(cab, text="Ingresa tus credenciales para continuar",
             font=("Segoe UI", 9),
             bg=C_BG, fg=C_SEC).pack()

    # ══════════════════════════════════════════════════════════════════════════
    # TARJETA DEL FORMULARIO
    # ══════════════════════════════════════════════════════════════════════════
    card = RoundedFrame(win, radius=16, bg=C_PANEL, bordecolor=C_BORDE,
                        app_bg=C_BG, padx=26, pady=20, height=340)
    card.pack(fill="x", padx=38, pady=(4, 10))
    inner = card.inner

    def _campo(parent, etiqueta, show=None):
        tk.Label(parent, text=etiqueta.upper(),
                 font=("Segoe UI", 8, "bold"),
                 bg=C_PANEL, fg=C_SEC, anchor="w").pack(fill="x", pady=(0, 3))
        # Caja de input REDONDEADA: RoundedFrame (altura fija) con Entry plano adentro.
        box = RoundedFrame(parent, radius=10, bg=C_INPUT, bordecolor=C_BORDE,
                           app_bg=C_PANEL, padx=10, pady=3, height=42)
        box.pack(fill="x", pady=(0, 12))
        var = tk.StringVar()
        e = tk.Entry(box.inner, textvariable=var, show=show,
                     font=("Segoe UI", 12), bg=C_INPUT, fg=C_TEXTO,
                     insertbackground=C_ACENTO, relief="flat", highlightthickness=0)
        # Ojito para ver lo que se escribe — igual que en el teléfono. En la
        # computadora no existía, así que si la clave se tipeaba mal no había forma
        # de darse cuenta.
        if show:
            ojo = tk.Label(box.inner, text="👁", bg=C_INPUT, fg=C_SEC,
                           font=("Segoe UI", 11), cursor="hand2")
            ojo.pack(side="right", padx=(6, 2))

            def _alternar(_ev=None):
                visible = e.cget("show") == ""
                e.configure(show=show if visible else "")
                ojo.configure(fg=C_SEC if visible else C_ACENTO)
            ojo.bind("<Button-1>", _alternar)
        e.pack(fill="both", expand=True)
        # Resaltar el borde (azul) al enfocar, gris al salir.
        e.bind("<FocusIn>",  lambda ev: box.itemconfigure("card", outline=C_AZUL2))
        e.bind("<FocusOut>", lambda ev: box.itemconfigure("card", outline=C_BORDE))
        return var, e

    var_user, entry_user = _campo(inner, "Usuario")
    var_pass, entry_pass = _campo(inner, "Contraseña", show="•")

    # Mensaje de error
    lbl_error = tk.Label(inner, text="",
                         font=("Segoe UI", 9),
                         bg=C_PANEL, fg=C_ERR, anchor="w")
    lbl_error.pack(fill="x", pady=(0, 4))

    # ── ¿Olvidaste tu contraseña? → avisa al superadmin por Telegram ──────────
    def _olvide_clave(event=None):
        from tkinter import messagebox, simpledialog

        def _por_telegram():
            """Segundo camino de AUTOSERVICIO, para el que perdió su código: se le
            manda un código de un solo uso a SU Telegram y cambia la clave ahí mismo,
            sin esperar al proveedor."""
            u = var_user.get().strip()
            if not u:
                u = simpledialog.askstring("Recuperar por Telegram",
                        "Escribe tu usuario:", parent=win)
                if not u:
                    return
                u = u.strip()
            cli = cliente_por_usuario(u)
            if not cli:
                messagebox.showerror("Usuario", "No encontramos ese usuario.", parent=win); return
            cid = cli["id"]
            if not crear_codigo_reset(cid):
                messagebox.showinfo("Sin Telegram conectado",
                    "Esta cuenta todavía no tiene Telegram conectado, así que no podemos "
                    "mandarte un código.\n\nUsa tu código de activación para entrar, o pídele "
                    "ayuda a tu proveedor.", parent=win)
                return
            cod = simpledialog.askstring("Código enviado",
                    f"Te mandamos un código a tu Telegram (vence en {_RESET_VIGENCIA_MIN} min).\n\n"
                    "Escríbelo aquí:", parent=win)
            if not cod:
                return
            if not validar_codigo_reset(cid, cod):
                messagebox.showerror("Código",
                    "El código no es correcto o ya venció. Pide uno nuevo.", parent=win)
                return
            nueva = _pedir_clave_nueva(win, "Nueva contraseña",
                                       f"Elige tu nueva contraseña para «{u}».")
            if not nueva:
                return
            ok, motivo = consumir_codigo_reset(cid, cod, nueva)
            if ok:
                messagebox.showinfo("Listo",
                    "Tu contraseña quedó cambiada. Ya puedes entrar con ella.", parent=win)
            else:
                messagebox.showerror("No se pudo", motivo, parent=win)

        def _olvido_cajero():
            """El cajero olvidó su clave: se le avisa a SU DUEÑO, que es quien tiene
            autoridad sobre las cajas. No pasa por el proveedor: el dueño se la
            restablece en el momento desde su panel."""
            u = var_user.get().strip()
            if not u:
                u = simpledialog.askstring("Olvidé mi contraseña",
                        "Escribe tu usuario de cajero:", parent=win)
                if not u:
                    return
                u = u.strip()
            encontrado = None
            for c in listar_clientes():
                for login, d in listar_cajeros(c["id"]).items():
                    if not isinstance(d, dict):
                        continue
                    if (d.get("usuario_login") or login).strip().lower() == u.lower():
                        encontrado = (c["id"], login, d.get("nombre") or login)
                        break
                if encontrado:
                    break
            if not encontrado:
                messagebox.showerror("Usuario", "No encontramos ese usuario de cajero.", parent=win)
                return
            cid, login, nombre = encontrado
            detalle = f"El cajero «{nombre}» ({login}) olvidó su contraseña y pide que se la restablezcas."
            crear_alerta(cid, "cajero_olvido_clave", "🔑 Un cajero olvidó su contraseña",
                         detalle, referencia=login)
            notificar_evento_async("accion_dueno", "🔑 Un cajero olvidó su contraseña", cid, detalle)
            messagebox.showinfo("Aviso enviado",
                f"Le avisamos al dueño para que te restablezca la contraseña.\n\n"
                "Él puede hacerlo en el momento desde su panel — no hay que esperar a nadie más.",
                parent=win)

        def _pedir_ayuda():
            u = var_user.get().strip()
            if not u:
                u = simpledialog.askstring("Necesito ayuda",
                        "Escribe tu usuario para que tu proveedor te ayude:", parent=win)
                if not u:
                    return
                u = u.strip()
            _cid = None
            try:
                _cid = next((c["id"] for c in listar_clientes()
                             if str(c.get("usuario", "")).upper() == u.upper()), None)
            except Exception:
                _cid = None
            detalle = f"Usuario «{u}» olvidó su contraseña y dice no tener su código (desde el login)."
            crear_solicitud("reset_clave", _cid, u, detalle)
            # Va al chat de ACCIONES (no al de avisos): alguien tiene que resolverlo.
            notificar_evento_async("solicitud_reset", "🔑 RESET DE CONTRASEÑA sin código",
                                   _cid, detalle)
            messagebox.showinfo("Aviso enviado",
                "Le avisamos a tu proveedor. Te reenviará tu código o restablecerá tu acceso.",
                parent=win)

        d = tk.Toplevel(win); d.title("¿Olvidaste tu contraseña?"); d.configure(bg=C_BG)
        d.grab_set(); d.resizable(False, False); d.geometry("460x400")
        tk.Label(d, text="¿OLVIDASTE TU CONTRASEÑA?", bg=C_AZUL, fg="white",
                 font=("Segoe UI", 12, "bold"), pady=10).pack(fill="x")
        tk.Label(d, text="La forma más rápida: entra con tu CÓDIGO de activación (el\n"
                 "que te dio tu proveedor) y cambia tu contraseña desde tu\n"
                 "propia cuenta. No tienes que esperar a nadie.",
                 bg=C_BG, fg="#CBD5E1", font=("Segoe UI", 10), justify="center").pack(padx=24, pady=(18, 16))
        RoundedButton(d, text="🔑  Entrar con mi código", bg=C_AZUL, fg="white", app_bg=C_BG,
                  font=("Segoe UI", 11, "bold"), pady=11, cursor="hand2",
                  command=lambda: (d.destroy(), _abrir_activacion())).pack(fill="x", padx=24, pady=(0, 10))
        # Segundo autoservicio para el que perdió el código: así tampoco tiene que
        # esperar al proveedor. El aviso al proveedor queda como último recurso.
        RoundedButton(d, text="📱  Perdí mi código — mandarme uno por Telegram", bg=C_PANEL,
                  fg="white", app_bg=C_BG, font=("Segoe UI", 10, "bold"), pady=10, cursor="hand2",
                  command=lambda: (d.destroy(), _por_telegram())).pack(fill="x", padx=24, pady=(0, 10))
        RoundedButton(d, text="Tampoco tengo Telegram — pedir ayuda al proveedor", bg=C_PANEL,
                  fg="#94A3B8", app_bg=C_BG, font=("Segoe UI", 9), pady=8, cursor="hand2",
                  command=lambda: (d.destroy(), _pedir_ayuda())).pack(fill="x", padx=24, pady=(0, 10))
        tk.Frame(d, bg="#334155", height=1).pack(fill="x", padx=24, pady=(2, 8))
        RoundedButton(d, text="👤  Soy CAJERO — avisarle a mi dueño", bg=C_PANEL, fg="#94A3B8",
                  app_bg=C_BG, font=("Segoe UI", 9), pady=8, cursor="hand2",
                  command=lambda: (d.destroy(), _olvido_cajero())).pack(fill="x", padx=24)

    lbl_forgot = tk.Label(inner, text="¿Olvidaste tu contraseña?", bg=C_PANEL,
                          fg=C_SEC, font=("Segoe UI", 9, "underline"), cursor="hand2")
    lbl_forgot.pack(anchor="e", pady=(0, 10))
    lbl_forgot.bind("<Button-1>", _olvide_clave)

    # ── Lógica de autenticación ────────────────────────────────────────────
    def _login(event=None):
        lbl_error.configure(text="")
        u = var_user.get().strip()
        p = var_pass.get()

        if not u:
            lbl_error.configure(text="Ingresa tu usuario")
            entry_user.focus_set()
            return

        def _err(msg):
            lbl_error.configure(text=msg)
            var_pass.set("")
            entry_pass.focus_set()

        # 1) Super-admin del sistema (tú). La contraseña puede haberse cambiado desde
        #    Configuración (se guarda en el flags oculto); si no, es la de fábrica.
        if u == SUPER_ADMIN["usuario"]:
            if _verificar_password_superadmin(p):
                resultado["usuario"] = {**SUPER_ADMIN, "login": u, "nombre": "Super Administrador"}
                win.destroy()
            else:
                _err("Contraseña incorrecta")
            return

        # 2) Cliente (dueño de local)
        cli = autenticar_cliente(u, p)
        if cli is not None:
            if cli.get("_deshabilitado"):
                _err("⛔ Sistema deshabilitado. Contacte al administrador.")
                return
            resultado["usuario"] = cli
            win.destroy()
            return

        # 3) Cajero (de la tabla cajeros, con su cliente)
        caj = autenticar_cajero_db(u, p)
        if caj is not None:
            if caj.get("_desactivado"):
                _err("Este usuario está desactivado")
                return
            if caj.get("_deshabilitado"):
                _err("⛔ Sistema deshabilitado. Contacte al administrador.")
                return
            if caj.get("_limite_dispositivos"):
                _err(caj.get("motivo") or "Límite de dispositivos alcanzado.")
                return
            resultado["usuario"] = caj
            win.destroy()
            return

        # 4) Vendedor (entra con su usuario y su clave; solo ve a sus propios clientes)
        vend = autenticar_vendedor(u, p)
        if vend is not None:
            if vend.get("_deshabilitado"):
                _err("⛔ Sistema deshabilitado. Contacte al administrador.")
                return
            resultado["usuario"] = vend
            win.destroy()
            return

        _err("Usuario o contraseña incorrectos")

    # (Se eliminó el auto-registro "Crear cuenta": el alta de clientes la hace SOLO el
    #  superadmin, que genera el código de activación. El cliente entra por ese código.)

    # Botón principal REDONDEADO (ancho del formulario, proporcionado)
    btn = RoundedButton(inner, text="Ingresar al sistema", command=_login,
                        bg=C_AZUL, fg="white", app_bg=C_PANEL, radius=11,
                        font=("Segoe UI", 11, "bold"), pady=10)
    btn.pack(fill="x", pady=(2, 0))

    # Efecto hover en el botón
    btn.bind("<Enter>", lambda e: btn.configure(bg=C_AZUL2))
    btn.bind("<Leave>", lambda e: btn.configure(bg=C_AZUL))

    # Onboarding: crear cuenta nueva (cliente nuevo)
    # ÚNICO camino de alta: activar con CÓDIGO (lo genera el superadmin al dar de alta
    # al cliente). NO hay auto-registro — el alta la controla siempre el superadmin.
    # El mismo código sirve para activar cada dispositivo hasta el límite permitido.
    btn_act = tk.Label(inner, text="¿Primera vez?  Activa con tu código",
                       bg=C_PANEL, fg=C_AZUL2, font=("Segoe UI", 9, "underline"),
                       cursor="hand2")
    btn_act.pack(pady=(10, 0))
    btn_act.bind("<Button-1>", lambda e: _abrir_activacion())

    def _abrir_activacion():
        usr = _pantalla_activacion(win)
        if usr:
            resultado["usuario"] = usr
            win.destroy()

    # ══════════════════════════════════════════════════════════════════════════
    # PIE
    # ══════════════════════════════════════════════════════════════════════════
    pie = tk.Frame(win, bg=C_BG)
    pie.pack(fill="x", pady=(0, 16))
    tk.Label(pie, text="© 2026 StableTrack Pro  ·  Todos los derechos reservados",
             font=("Segoe UI", 8),
             bg=C_BG, fg="#475569").pack()

    # ── Bindings ──────────────────────────────────────────────────────────────
    def _cerrar():
        resultado["usuario"] = None
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", _cerrar)
    entry_user.bind("<Return>", lambda e: entry_pass.focus_set())
    entry_pass.bind("<Return>", _login)

    entry_user.focus_set()
    root.wait_window(win)
    return resultado["usuario"]


# ═══════════════════════════════════════════════════════════════════════════════
# PERFIL VENDEDOR
# ═══════════════════════════════════════════════════════════════════════════════
class VendedorApp:
    """Panel del VENDEDOR: ve SOLO sus clientes (dueños), genera códigos de
    activación, registra pagos de comisión y bloquea/desbloquea clientes.
    NO ve otros vendedores ni clientes ajenos."""

    def __init__(self, root, usuario: dict | None = None):
        self.root = root
        self.root.title("StableTrack Pro — Vendedor")
        self.root.geometry("1200x820")
        self.root.minsize(900, 600)
        self.root.state("zoomed")
        self.usuario_actual = usuario or {"nombre": "Vendedor", "rol": "vendedor"}
        self.vendedor_id = self.usuario_actual.get("vendedor_id",
                            self.usuario_actual.get("id", 1))
        self.cliente_id = self.vendedor_id
        self.config_app = _cargar_config()
        self.T = TEMAS["claro"]
        self.f_titulo = tkfont.Font(family="Segoe UI", size=15, weight="bold")
        self.f_sub  = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_norm = tkfont.Font(family="Segoe UI", size=10)
        self.f_mono = tkfont.Font(family="Consolas", size=10)
        self.f_peq  = tkfont.Font(family="Segoe UI", size=9)
        # Alias: las vistas que se reutilizan de SuperAdminApp (Info, Ver tickets)
        # esperan estos nombres. Sin esto reventaban con AttributeError.
        self.f_tit = self.f_titulo
        self.f_mini = self.f_peq
        init_db()
        self._ui()
        self._refrescar()
        self.root.after(10_000, self._auto_refrescar)

    def _auto_refrescar(self):
        """Igual que en Superadmin: relee la lista cada 10 segundos para ver al
        instante lo que se creó desde otro perfil o desde el teléfono."""
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        try:
            self._refrescar()
        except Exception:
            pass
        self.root.after(10_000, self._auto_refrescar)

    def _ui(self):
        top = tk.Frame(self.root, bg=COLOR_VERDE_OSCURO, height=54)
        top.pack(fill="x"); top.pack_propagate(False)
        tk.Label(top, text="VENDEDOR - MIS CLIENTES",
                 bg=COLOR_VERDE_OSCURO, fg="white", font=self.f_titulo
                 ).pack(side="left", padx=18)
        RoundedButton(top, text="Cerrar sesión", bg=COLOR_ROJO, fg="white", app_bg=COLOR_VERDE_OSCURO,
                  padx=14, pady=6, cursor="hand2",
                  command=self._logout).pack(side="right", padx=14)
        RoundedButton(top, text="🔑 Mi clave", bg="#0891B2", fg="white", app_bg=COLOR_VERDE_OSCURO,
                  padx=14, pady=6, cursor="hand2",
                  command=self._cambiar_mi_clave).pack(side="right", padx=6)
        RoundedButton(top, text="+ NUEVO CLIENTE", bg=COLOR_AZUL, fg="white", app_bg=COLOR_VERDE_OSCURO,
                  padx=14, pady=6, cursor="hand2",
                  command=self._nuevo_cliente).pack(side="right", padx=6)
        RoundedButton(top, text="💵 Historial de pagos", bg="#0EA5E9", fg="white", app_bg=COLOR_VERDE_OSCURO,
                  padx=14, pady=6, cursor="hand2",
                  command=self._ventana_historial_pagos).pack(side="right", padx=6)
        RoundedButton(top, text="💸 Liquidar comisión", bg=COLOR_AMBAR, fg="white",
                  app_bg=COLOR_VERDE_OSCURO, padx=14, pady=6, cursor="hand2",
                  command=self._ventana_entregas).pack(side="right", padx=6)
        _vtg_ok = bool(vendedor_tg_chat(self.vendedor_id))
        RoundedButton(top, text=("📱 Telegram ✓" if _vtg_ok else "📱 Conectar Telegram"),
                  bg=("#334155" if _vtg_ok else "#7C3AED"), fg="white", app_bg=COLOR_VERDE_OSCURO,
                  padx=14, pady=6, cursor="hand2",
                  command=self._conectar_telegram_vendedor).pack(side="right", padx=6)
        barra = tk.Frame(self.root, bg="#064E3B"); barra.pack(fill="x")
        tk.Label(barra, text="Resumen:", bg="#064E3B", fg="#A7F3D0",
                 font=self.f_norm).pack(side="left", padx=(16, 6), pady=8)
        self.lbl_res = tk.Label(barra, text="", bg="#064E3B", fg="#6EE7B7",
                                font=self.f_sub)
        self.lbl_res.pack(side="left", padx=6)
        self.COLS = [("CLIENTE", 175), ("PAIS", 80), ("% (ST+VEND)", 110),
                     ("APOSTADO", 110), ("COMISIÓN", 110), ("POR COBRAR", 110),
                     ("ESTADO", 100), ("ACCIONES", 470)]
        cab = tk.Frame(self.root, bg="#022C22"); cab.pack(fill="x")
        for i, (txt, w) in enumerate(self.COLS):
            cab.grid_columnconfigure(i, minsize=w)
            tk.Label(cab, text=txt, bg="#022C22", fg="#6EE7B7", font=self.f_sub,
                     anchor="w").grid(row=0, column=i, sticky="w", padx=10, pady=8)
            if i < len(self.COLS) - 1:
                tk.Frame(cab, bg="#064E3B", width=1).grid(row=0, column=i, sticky="nse")
        wrap = tk.Frame(self.root, bg="#ECFDF5"); wrap.pack(fill="both", expand=True)
        cv = tk.Canvas(wrap, bg="#ECFDF5", highlightthickness=0)
        from tkinter import ttk as _ttk
        sb = _ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        self.filas = tk.Frame(cv, bg="#ECFDF5")
        _win = cv.create_window((0, 0), window=self.filas, anchor="nw")
        self.filas.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfig(_win, width=e.width))
        cv.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-1*(e.delta/120)), "units"))

    def _refrescar(self):
        for w in self.filas.winfo_children():
            w.destroy()
        clientes = clientes_de_vendedor(self.vendedor_id)
        total_com = 0.0; total_deuda = 0.0
        for idx, cli in enumerate(clientes):
            cid = cli["id"]
            # Mismos números que el teléfono: los calcula desglose_cliente(), que es
            # la única fuente. Antes cada pantalla los sacaba por su cuenta.
            d = desglose_cliente(cid, cli)
            total_com += d["generado_vendedor"]; total_deuda += d["debe"]
            self._fila(cli, d, par=(idx % 2 == 0))
            if cid in self._exp():
                self._filas_locales(cli)   # sub-filas: un renglón por local del cliente
        cta = cuenta_vendedor(self.vendedor_id)
        self.lbl_res.configure(
            text=f"Clientes: {len(clientes)}   ·   Por cobrar: {formato_monto(total_deuda)}"
                 f"   ·   Mi comisión: {formato_monto(total_com)}"
                 f"   ·   Saldo por liquidar: {formato_monto(cta['debe_entregar'])}")

    def _apostado_cliente(self, cid):
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            v = conn.execute(
                "SELECT COALESCE(SUM(monto),0) FROM tickets WHERE cliente_id=? AND anulado=0",
                (cid,)).fetchone()[0]
            conn.close()
            return v
        except Exception:
            return 0

    def _ventana_entregas(self):
        """El vendedor declara que ya le entregó su parte a StableTrack. Queda
        PENDIENTE hasta que el superadmin confirme que recibió el monto correcto."""
        from tkinter import messagebox, ttk
        cta = cuenta_vendedor(self.vendedor_id)
        win = tk.Toplevel(self.root); win.title("Liquidación con StableTrack")
        win.configure(bg="#ECFDF5"); win.geometry("560x560"); win.grab_set()
        tk.Label(win, text="💸 Liquidación con StableTrack", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=9).pack(fill="x")
        res = tk.Frame(win, bg="#ECFDF5"); res.pack(fill="x", padx=16, pady=(12, 6))
        for etq, val, col in [
            (f"Comisión StableTrack ({pct_stabletrack():.2f}% de lo apostado)", cta["para_stabletrack"], "#064E3B"),
            ("Liquidado y confirmado", cta["entregado_confirmado"], "#047857"),
            ("Pendiente de confirmación", cta["entregado_pendiente"], COLOR_AMBAR),
            ("SALDO POR LIQUIDAR", cta["debe_entregar"], "#B91C1C"),
        ]:
            r = tk.Frame(res, bg="#ECFDF5"); r.pack(fill="x", pady=3)
            tk.Label(r, text=etq, bg="#ECFDF5", fg="#64748B", font=self.f_norm,
                     anchor="w").pack(side="left")
            tk.Label(r, text=formato_monto(val), bg="#ECFDF5", fg=col,
                     font=self.f_sub, anchor="e").pack(side="right")

        tk.Frame(win, bg="#A7F3D0", height=1).pack(fill="x", padx=16, pady=8)
        frm = tk.Frame(win, bg="#ECFDF5", padx=16); frm.pack(fill="x")
        v_monto = tk.StringVar(value=(f"{cta['debe_entregar']:.0f}" if cta["debe_entregar"] > 0 else ""))
        v_medio, v_nota = tk.StringVar(), tk.StringVar()
        for i, (etq, var) in enumerate([("Monto liquidado:", v_monto), ("Medio de pago:", v_medio),
                                        ("Nota (opcional):", v_nota)]):
            tk.Label(frm, text=etq, bg="#ECFDF5", fg="#064E3B", font=self.f_norm,
                     anchor="e", width=17).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
            if etq.startswith("Medio"):
                ttk.Combobox(frm, textvariable=var, values=_MEDIOS_PAGO_SUGERIDOS,
                             width=22, font=self.f_norm).grid(row=i, column=1, sticky="w", pady=4)
            else:
                tk.Entry(frm, textvariable=var, font=self.f_norm, width=24, relief="flat"
                         ).grid(row=i, column=1, sticky="w", pady=4, ipady=3)

        def _declarar():
            try:
                monto = float((v_monto.get() or "0").replace(".", "").replace(",", ""))
            except Exception:
                messagebox.showerror("Monto", "El monto debe ser un número.", parent=win); return
            if monto <= 0:
                messagebox.showerror("Monto", "Ingresa el monto liquidado.", parent=win); return
            if not declarar_entrega(self.vendedor_id, monto, v_medio.get().strip(),
                                    v_nota.get().strip()):
                messagebox.showerror("Liquidación", "No se pudo registrar.", parent=win); return
            messagebox.showinfo("Liquidación registrada",
                "Queda pendiente hasta que se confirme la recepción del monto.", parent=win)
            win.destroy(); self._refrescar()

        RoundedButton(win, text="Registrar liquidación", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_declarar
                  ).pack(fill="x", padx=16, pady=(12, 6))

        tk.Label(win, text="Historial de liquidaciones", bg="#ECFDF5", fg="#064E3B",
                 font=self.f_sub, anchor="w").pack(fill="x", padx=16, pady=(6, 2))
        cont = tk.Frame(win, bg="#ECFDF5"); cont.pack(fill="both", expand=True, padx=16)
        entregas = listar_entregas(self.vendedor_id)
        if not entregas:
            tk.Label(cont, text="Sin liquidaciones registradas.", bg="#ECFDF5",
                     fg="#64748B", font=self.f_norm).pack(anchor="w", pady=6)
        for e in entregas[:12]:
            col = {"confirmada": "#047857", "declarada": COLOR_AMBAR}.get(e["estado"], "#B91C1C")
            etq = {"confirmada": "CONFIRMADA", "declarada": "PENDIENTE"}.get(
                e["estado"], "RECHAZADA")
            r = tk.Frame(cont, bg="white", highlightbackground="#A7F3D0", highlightthickness=1)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=f"{formato_monto(e['monto'])}  ·  {e.get('fecha_declarada','')}"
                            + (f"  ·  {e.get('medio_pago')}" if e.get("medio_pago") else ""),
                     bg="white", fg="#064E3B", font=self.f_norm, anchor="w").pack(side="left", padx=8, pady=5)
            tk.Label(r, text=etq, bg="white", fg=col, font=("Segoe UI", 8, "bold")
                     ).pack(side="right", padx=8)
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=16, pady=(8, 14))

    # ── Mismas vistas que el superadmin, pero SOLO sobre sus propios clientes ──
    # Se reutilizan tal cual las de SuperAdminApp (son métodos independientes de la
    # clase) en vez de duplicarlas: así las dos pantallas no se separan con el tiempo.
    def _ver_info(self, cliente_id):
        """Ficha del cliente. Solo si es suyo."""
        if not any(c["id"] == cliente_id for c in clientes_de_vendedor(self.vendedor_id)):
            return
        SuperAdminApp._ver_info(self, cliente_id)

    def _ver_tickets(self, cliente_id, nombre, local_id="ALL"):
        """Historial de tickets del cliente. Solo si es suyo."""
        if not any(c["id"] == cliente_id for c in clientes_de_vendedor(self.vendedor_id)):
            return
        SuperAdminApp._ver_tickets(self, cliente_id, nombre, local_id)

    def _conectar_telegram_vendedor(self):
        """El vendedor conecta SU Telegram para recibir avisos SOLO de sus clientes
        (altas, pagos, deuda alta). Mismo auto-servicio que usa el dueño: pulsa START
        en el bot del proveedor y capturamos su chat_id."""
        from tkinter import messagebox
        import urllib.request, json as _json
        tok, _chat = _equipo_tg_cfg()
        if not tok:
            messagebox.showinfo("Telegram",
                "Todavía no hay un bot de Telegram activo. El superadmin lo activa una vez "
                "y después cada quien conecta el suyo desde acá.", parent=self.root)
            return
        try:
            r = urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/getMe", timeout=10)
            username = ((_json.loads(r.read().decode("utf-8", "replace")).get("result") or {})
                        .get("username", ""))
        except Exception:
            username = ""
        marca = f"vend{self.vendedor_id}"
        link = f"https://t.me/{username}?start={marca}" if username else ""

        win = tk.Toplevel(self.root); win.title("Conectar Telegram")
        win.configure(bg="#ECFDF5"); win.geometry("540x300"); win.grab_set(); win.resizable(False, False)
        tk.Label(win, text="📱 Conectar tu Telegram", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=10).pack(fill="x")
        tk.Label(win, text="1) Abrí este enlace en tu teléfono (o buscá el bot en Telegram).\n"
                 "2) Pulsá START.\n3) Volvé acá y tocá «Ya pulsé Start».\n\n"
                 "Vas a recibir avisos SOLO de tus propios clientes.",
                 bg="#ECFDF5", fg="#064E3B", font=self.f_norm, justify="left"
                 ).pack(anchor="w", padx=16, pady=(10, 6))
        ent = tk.Entry(win, font=self.f_norm, relief="flat", bg="white", fg="#064E3B")
        ent.insert(0, link or "Pedile al superadmin el nombre del bot")
        ent.configure(state="readonly"); ent.pack(fill="x", padx=16, pady=4, ipady=5)
        est = tk.Label(win, text="", bg="#ECFDF5", fg="#64748B", font=self.f_norm)
        est.pack(anchor="w", padx=16, pady=(4, 0))

        def _capturar():
            est.configure(text="Buscando tu mensaje…", fg="#64748B"); win.update_idletasks()
            try:
                r = urllib.request.urlopen(
                    f"https://api.telegram.org/bot{tok}/getUpdates?timeout=0", timeout=15)
                j = _json.loads(r.read().decode("utf-8", "replace"))
            except Exception:
                est.configure(text="No pude consultar Telegram. Revisá tu internet.", fg="#B91C1C")
                return
            chat_id = None
            for upd in reversed(j.get("result", [])):
                msg = upd.get("message") or {}
                if str(msg.get("text", "")).startswith("/start") and marca in str(msg.get("text", "")):
                    chat_id = (msg.get("chat") or {}).get("id")
                    if chat_id:
                        break
            if not chat_id:
                est.configure(text="Todavía no te encuentro. Pulsá START en el bot y reintentá.",
                              fg=COLOR_AMBAR)
                return
            set_vendedor_tg_chat(self.vendedor_id, chat_id)
            est.configure(text="¡Conectado! Te mandamos un mensaje de prueba.", fg=COLOR_VERDE)
            threading.Thread(target=_tg_enviar,
                             args=(chat_id, "✅ Telegram conectado. Vas a recibir avisos de TUS clientes."),
                             daemon=True).start()

        RoundedButton(win, text="Ya pulsé Start", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_capturar
                  ).pack(fill="x", padx=16, pady=(10, 6))
        RoundedButton(win, text="Cerrar", bg="#334155", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2",
                  command=lambda: (win.destroy(), self._refrescar())).pack(fill="x", padx=16, pady=(0, 12))

    # ── Locales de cada cliente (desplegable, igual que en Superadmin) ─────────
    def _exp(self):
        """Set de cliente_id que están desplegados mostrando sus locales."""
        if not hasattr(self, "_expandidos"):
            self._expandidos = set()
        return self._expandidos

    def _toggle_expand(self, cid):
        s = self._exp()
        s.discard(cid) if cid in s else s.add(cid)
        self._refrescar()

    def _locales_numeros(self, cid):
        """[(local_id|None, nombre, apostado, ntk)] por local del cliente, más un
        bucket 'Sin local asignado' para tickets viejos con local_id NULL/0."""
        out = []
        try:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            for loc in listar_locales(cid):
                r = conn.execute(
                    "SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
                    "WHERE cliente_id=? AND local_id=? AND anulado=0",
                    (cid, loc["id"])).fetchone()
                out.append((loc["id"], loc.get("nombre") or f"Local {loc['id']}",
                            r[0] or 0, r[1] or 0))
            r = conn.execute(
                "SELECT COALESCE(SUM(monto),0), COUNT(*) FROM tickets "
                "WHERE cliente_id=? AND (local_id IS NULL OR local_id=0) AND anulado=0",
                (cid,)).fetchone()
            conn.close()
            if (r[1] or 0) > 0:
                out.append((None, "Sin local asignado", r[0] or 0, r[1] or 0))
        except Exception:
            pass
        return out

    def _filas_locales(self, cli):
        """Un renglón por local del cliente, con sus propios números y sus propias
        acciones (ficha, editar, activar/desactivar). El vendedor NO puede eliminar
        locales ni tocar claves: eso es solo del superadmin / del propio dueño."""
        cid = cli["id"]; pct = cli.get("porcentaje", 0) or 0
        bg = "#F0FDF4"
        datos = self._locales_numeros(cid)
        if not datos:
            f = tk.Frame(self.filas, bg=bg); f.pack(fill="x")
            tk.Label(f, text="        (este cliente todavía no tiene locales)", bg=bg,
                     fg="#64748B", font=("Segoe UI", 8, "italic")).pack(anchor="w", padx=10, pady=3)
            return
        activos = {l["id"]: bool(l.get("activo", 1)) for l in listar_locales(cid)}
        for loc_id, nombre, apostado, ntk in datos:
            comision = apostado * pct / 100.0
            f = tk.Frame(self.filas, bg=bg); f.pack(fill="x")
            for i, (_, w) in enumerate(self.COLS):
                f.grid_columnconfigure(i, minsize=w)
            act = activos.get(loc_id, True)
            estado_loc = "" if loc_id is None else ("  ●" if act else "  ○ (desactivado)")
            # El conteo de tickets va pegado al nombre del local: las columnas de
            # esta tabla son CLIENTE/PAIS/%/APOSTADO/COMISION/… y no hay una de
            # tickets, así que meterlo en otra columna quedaba desalineado.
            tk.Label(f, text=f"        ↳ {nombre}{estado_loc}  ({ntk} tickets)", bg=bg,
                     fg=("#047857" if act else "#B91C1C"), font=self.f_norm,
                     anchor="w").grid(row=0, column=0, sticky="w", padx=10, pady=4)
            tk.Label(f, text=formato_monto(apostado), bg=bg, fg="#065F46", font=self.f_mono,
                     anchor="w").grid(row=0, column=3, sticky="w", padx=10)
            tk.Label(f, text=formato_monto(comision), bg=bg, fg="#047857", font=self.f_mono,
                     anchor="w").grid(row=0, column=4, sticky="w", padx=10)
            acc = tk.Frame(f, bg=bg); acc.grid(row=0, column=7, sticky="w", padx=6)
            def _bl(txt, color, cmd):
                RoundedButton(acc, text=txt, bg=color, fg="white", app_bg=bg,
                          padx=8, pady=3, font=("Segoe UI", 8, "bold"), cursor="hand2",
                          command=cmd).pack(side="left", padx=2)
            if loc_id is None:
                # Bucket de tickets sin local: no hay ficha ni ajustes que tocar.
                continue
            _bl("Info", "#0EA5E9", lambda l=loc_id, c=cid: self._ver_info_local(l, c))
            _bl("✏ Editar local", "#7C3AED", lambda l=loc_id, c=cid: self._editar_local(l, c))
            _bl(("Activar" if not act else "Desactivar"),
                (COLOR_VERDE if not act else COLOR_AMBAR),
                lambda l=loc_id, a=act: (set_local_activo(l, not a), self._refrescar()))

    def _ver_info_local(self, local_id, cliente_id):
        """Ficha de UN local del cliente (datos del local, no del negocio)."""
        l = next((x for x in listar_locales(cliente_id) if x["id"] == local_id), None)
        if not l:
            return
        win = tk.Toplevel(self.root); win.title("Ficha del local")
        win.configure(bg="#ECFDF5"); win.grab_set(); win.resizable(False, False)
        tk.Label(win, text=f"🏢 {l.get('nombre', '') or 'Local'}", bg=COLOR_VERDE_OSCURO,
                 fg="white", font=self.f_sub, pady=8).pack(fill="x")
        body = tk.Frame(win, bg="#ECFDF5", padx=22, pady=14); body.pack(fill="both", expand=True)
        campos = [("Nombre", l.get("nombre")), ("Encargado", l.get("encargado")),
                  ("Dirección", l.get("direccion")), ("Ciudad", l.get("ciudad")),
                  ("País", l.get("pais")), ("Teléfono", l.get("telefono")),
                  ("Email", l.get("email")),
                  ("Límite de cajeros", l.get("limite_cajeros")),
                  ("Estado", "Activo" if l.get("activo", 1) else "Desactivado")]
        for i, (etq, val) in enumerate(campos):
            tk.Label(body, text=f"{etq}:", bg="#ECFDF5", fg="#64748B", font=self.f_norm,
                     anchor="e", width=17).grid(row=i, column=0, sticky="e", pady=3, padx=(0, 8))
            tk.Label(body, text=str(val or "—"), bg="#ECFDF5", fg="#064E3B",
                     font=self.f_sub, anchor="w").grid(row=i, column=1, sticky="w", pady=3)
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=22, pady=(0, 14))

    def _editar_local(self, local_id, cliente_id):
        """El vendedor corrige los datos de UN local de su cliente (encargado,
        dirección, contacto…). NO toca claves ni borra nada."""
        from tkinter import messagebox
        l = next((x for x in listar_locales(cliente_id) if x["id"] == local_id), None)
        if not l:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Editar local")
        dlg.configure(bg="#ECFDF5"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="EDITAR LOCAL", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#ECFDF5", padx=22, pady=12); frm.pack()
        campos = [("Nombre", "nombre"), ("Encargado", "encargado"), ("Dirección", "direccion"),
                  ("Ciudad", "ciudad"), ("País", "pais"), ("Teléfono", "telefono"),
                  ("Email", "email"), ("Límite de cajeros", "limite_cajeros")]
        vs = {}
        for i, (lbl, key) in enumerate(campos):
            tk.Label(frm, text=lbl + ":", bg="#ECFDF5", fg="#064E3B", font=self.f_norm,
                     anchor="e", width=17).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
            var = tk.StringVar(value=str(l.get(key, "") or "")); vs[key] = var
            tk.Entry(frm, textvariable=var, font=self.f_norm, width=26, relief="flat"
                     ).grid(row=i, column=1, sticky="w", pady=4, ipady=3)
        def _guardar():
            if not vs["nombre"].get().strip():
                messagebox.showerror("Local", "El nombre no puede quedar vacío.", parent=dlg); return
            upd = {k: v.get().strip() for k, v in vs.items() if k != "limite_cajeros"}
            try:
                upd["limite_cajeros"] = int(vs["limite_cajeros"].get() or 3)
            except Exception:
                pass
            actualizar_local(local_id, **upd)
            dlg.destroy()
            self._refrescar()
            messagebox.showinfo("Guardado", "Local actualizado.", parent=self.root)
        RoundedButton(dlg, text="GUARDAR", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=22, pady=(8, 6))
        RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
                  font=self.f_norm, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=22, pady=(0, 14))

    def _fila(self, cli, d, par=True):
        """`d` es el desglose del cliente (ver desglose_cliente)."""
        apostado, deuda = d["apostado"], d["debe"]
        hab = bool(cli["habilitado"])
        # Filas alternas para diferenciar un cliente de otro de un vistazo (pedido
        # de Danny), con un tono más fuerte si el cliente está inhabilitado.
        if not hab:
            bg = "#FEE2E2"
        else:
            bg = "#ECFDF5" if par else "#D1FAE5"
        f = tk.Frame(self.filas, bg=bg, highlightbackground="#A7F3D0", highlightthickness=1)
        f.pack(fill="x", pady=(0, 3))
        for i, (_, w) in enumerate(self.COLS):
            f.grid_columnconfigure(i, minsize=w)
        def cel(col, txt, fg="#064E3B", fnt=None):
            tk.Label(f, text=txt, bg=bg, fg=fg, font=fnt or self.f_norm,
                     anchor="w").grid(row=0, column=col, sticky="w", padx=10, pady=6)
        nombre_cli = cli.get("nombre_negocio") or cli.get("nombre") or cli["usuario"]
        # Columna 0: flecha + nombre del cliente. Al hacer clic se despliegan sus
        # LOCALES abajo, cada uno con sus propios números y acciones.
        # Ancho FIJO: cada fila es un Frame independiente, así que un nombre largo
        # hacía crecer su columna y desalineaba TODAS las columnas de esa fila
        # respecto a las demás (se veía en la captura con dos clientes).
        c0 = tk.Frame(f, bg=bg, width=self.COLS[0][1], height=30)
        c0.grid(row=0, column=0, sticky="w", padx=10, pady=6)
        c0.pack_propagate(False)
        flecha = "▾" if cli["id"] in self._exp() else "▸"
        tk.Label(c0, text=flecha, bg=bg, fg="#047857", font=("Segoe UI", 10, "bold"),
                 cursor="hand2").pack(side="left", padx=(0, 5))
        tk.Label(c0, text="🏢 " + _acortar(nombre_cli, 18), bg=bg, fg="#065F46", font=self.f_sub,
                 cursor="hand2", anchor="w").pack(side="left")
        for _w in (c0, *c0.winfo_children()):
            _w.bind("<Button-1>", lambda e, c=cli["id"]: self._toggle_expand(c))
        cel(1, cli.get("pais") or "-")
        # El % se muestra desglosado: total = lo de StableTrack + lo mío. Así el
        # vendedor ve de dónde sale cada peso sin tener que hacer la cuenta.
        cel(2, f'{d["pct_total"]:.2f} ({d["pct_stabletrack"]:.2f}+{d["pct_vendedor"]:.2f})')
        cel(3, formato_monto(apostado), "#065F46", self.f_mono)
        cel(4, formato_monto(d["generado_vendedor"]), "#047857", self.f_mono)
        cel(5, formato_monto(deuda), "#B91C1C" if deuda > 0 else "#064E3B", self.f_mono)
        estado = "HABILITADO" if hab else "INHABILITADO"
        cel(6, estado, "#047857" if hab else "#B91C1C")
        acc = tk.Frame(f, bg=bg); acc.grid(row=0, column=7, sticky="w", padx=6, pady=4)
        acc.grid_columnconfigure(0, weight=0)
        # El vendedor tiene LAS MISMAS acciones que el superadmin sobre sus clientes,
        # salvo lo IRREVERSIBLE (eliminar cliente / eliminar local) y los CÓDIGOS de
        # activación, que son del superadmin. Inhabilitar sí, porque se deshace.
        _cid = cli["id"]
        botones = [
            ("Editar", "#7C3AED", lambda c=_cid: self._editar_cliente(c)),
            ("Info", "#0EA5E9", lambda c=_cid: self._ver_info(c)),
            ("📄 Ver tickets", "#334155",
             lambda c=_cid, n=nombre_cli: self._ver_tickets(c, n)),
            ("＋ Local", "#0891B2", lambda c=_cid: _dialogo_nuevo_local(self.root, c, self._refrescar)),
            ("Comisiones", "#0EA5E9", lambda c=_cid: self._ver_comisiones(c)),
            ("💵 Pago", COLOR_VERDE, lambda c=_cid: self._registrar_pago(c)),
            (("Inhabilitar" if hab else "Habilitar"), (COLOR_AMBAR if hab else COLOR_VERDE),
             lambda c=_cid, h=hab: (set_cliente_habilitado(c, not h), self._refrescar())),
        ]
        # Dos filas de botones chicos en vez de una sola línea — así no se cortan
        # aunque la ventana no esté maximizada (antes se salían del borde derecho).
        fila1 = tk.Frame(acc, bg=bg); fila1.pack(anchor="w")
        fila2 = tk.Frame(acc, bg=bg); fila2.pack(anchor="w", pady=(3, 0))
        for i, (txt, color, cmd) in enumerate(botones):
            destino = fila1 if i < 3 else fila2
            RoundedButton(destino, text=txt, bg=color, fg="white", app_bg=bg,
                      padx=7, pady=3, cursor="hand2", font=("Segoe UI", 8, "bold"),
                      command=cmd).pack(side="left", padx=2)

    def _nuevo_cliente(self):
        """Misma ficha que usa el superadmin (ver CAMPOS_CLIENTE): el vendedor pide
        EXACTAMENTE la misma información. Lo único distinto es el porcentaje — él
        escribe su margen y el 0,45% de StableTrack se suma solo."""
        from tkinter import messagebox
        dlg = tk.Toplevel(self.root); dlg.title("Nuevo cliente")
        dlg.configure(bg="#ECFDF5"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="NUEVO CLIENTE", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_titulo, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#ECFDF5", padx=22, pady=12); frm.pack()
        campos = campos_cliente("vendedor")
        vs = _pintar_campos_cliente(frm, campos, colores={
            "fondo": "#ECFDF5", "etiqueta": "#064E3B",
            "campo_bg": "white", "campo_fg": "#064E3B"})
        tk.Label(dlg, text=f"El cliente pagará {pct_stabletrack():.2f}% de StableTrack "
                 "(fijo, no editable) más tu comisión.",
                 bg="#ECFDF5", fg="#64748B", font=("Segoe UI", 8),
                 wraplength=560, justify="left").pack(anchor="w", padx=24, pady=(0, 4))
        lbl_e = tk.Label(dlg, text="", bg="#ECFDF5", fg="#B91C1C", font=self.f_norm)
        lbl_e.pack()

        def _crear():
            datos, err = leer_campos_cliente(vs, "vendedor")
            if err:
                lbl_e.configure(text=err); return
            if not datos.get("password"):
                lbl_e.configure(text="La contraseña es obligatoria."); return
            cid = crear_cliente(
                datos["usuario"], datos["password"],
                datos.get("nombre_negocio") or datos["usuario"], datos["porcentaje"],
                nombre=datos.get("nombre", ""), apellido=datos.get("apellido", ""),
                pais=datos.get("pais", ""), contacto=datos.get("contacto", ""),
                email=datos.get("email", ""), medios_pago=datos.get("medios_pago", ""),
                notas=datos.get("notas", ""), referido_por=datos.get("referido_por", ""),
                num_locales=datos["num_locales"], num_cajas=datos["num_cajas"],
                limite_locales=datos["num_locales"], limite_cajeros_local=datos["num_cajas"],
                dia_cobro=datos["dia_cobro"], vendedor_id=self.vendedor_id)
            if cid is None:
                lbl_e.configure(text="Ese usuario ya existe"); return
            crear_local(cid, "Local Principal", datos["num_cajas"])
            dlg.destroy()
            messagebox.showinfo("Cliente creado",
                f"Cliente «{datos['usuario']}» creado y asignado a ti.\n\n"
                "Puedes agregarle más locales desde el botón «＋ Local».",
                parent=self.root)
            self._refrescar()

        RoundedButton(dlg, text="CREAR CLIENTE", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_crear
                  ).pack(fill="x", padx=24, pady=(6, 16))

    def _generar_codigo(self, cliente_id):
        """El código es SIEMPRE el mismo mientras el cliente ya tenga uno — lo
        único que cambia con el tiempo es la cantidad de dispositivos permitidos
        (eso se ajusta aparte). Antes generaba uno NUEVO cada vez que se apretaba
        el botón (y encima sin ligarlo al cliente), lo que no tenía sentido."""
        from tkinter import messagebox
        cli = next((c for c in clientes_de_vendedor(self.vendedor_id)
                    if c["id"] == cliente_id), None)
        if not cli:
            return
        info = codigo_de_cliente(cliente_id)
        if info and info.get("codigo"):
            codigo = info["codigo"]
        else:
            codigo = generar_codigo_cliente(
                cliente_id, num_cajeros=cli.get("limite_cajeros_local", 3),
                porcentaje=cli.get("porcentaje", 5.0),
                num_locales=cli.get("limite_locales", 1), vendedor_id=self.vendedor_id)
        win = tk.Toplevel(self.root); win.title("Codigo de activacion")
        win.configure(bg="#ECFDF5"); win.resizable(False, False); win.grab_set()
        tk.Label(win, text="CODIGO DE ACTIVACION", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        tk.Label(win, text=f"Enviale este codigo a {cli.get('nombre_negocio')}:",
                 bg="#ECFDF5", fg="#064E3B", font=self.f_norm).pack(padx=20, pady=(10, 2))
        tk.Label(win, text=codigo, bg="#D1FAE5", fg="#065F46",
                 font=("Consolas", 22, "bold"), padx=20, pady=12).pack(padx=20)
        tk.Label(win, text="El cliente lo usa en 'ACTIVAR CUENTA NUEVA' para crear su primer local.",
                 bg="#ECFDF5", fg="#64748B", font=self.f_peq).pack(padx=20, pady=(2, 10))
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=6, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=20, pady=(2, 14))
        messagebox.showinfo("Codigo generado",
                            f"Codigo {codigo} generado para {cli.get('nombre_negocio')}.",
                            parent=self.root)

    def _ver_comisiones(self, cliente_id):
        from tkinter import Toplevel, Text, Scrollbar
        cli = next((c for c in clientes_de_vendedor(self.vendedor_id)
                    if c["id"] == cliente_id), None)
        if not cli:
            return
        win = Toplevel(self.root); win.title("Comisiones")
        win.geometry("700x500"); win.configure(bg="#ECFDF5")
        tk.Label(win, text=f"COMISIONES - {cli.get('nombre_negocio')}", bg=COLOR_VERDE_OSCURO,
                 fg="white", font=self.f_sub, pady=8).pack(fill="x")
        f = tk.Frame(win); f.pack(fill="both", expand=True, padx=10, pady=8)
        sc = Scrollbar(f); sc.pack(side="right", fill="y")
        tx = Text(f, yscrollcommand=sc.set, font=self.f_mono); tx.pack(fill="both", expand=True)
        sc.config(command=tx.yview)
        pagos = listar_pagos(cliente_id)
        apostado = self._apostado_cliente(cliente_id)
        pct = cli.get("porcentaje", 0) or 0
        generado = apostado * pct / 100.0
        tx.insert("end", f"Apostado total : {formato_monto(apostado)}\n")
        tx.insert("end", f"Comision {pct:.2f}% : {formato_monto(generado)}\n")
        tx.insert("end", "-" * 60 + "\n")
        for p in pagos:
            tx.insert("end", f"{str(p.get('fecha_pago',''))[:10]:<12}{str(p.get('medio_pago','') or '—'):<14}"
                            f"{formato_monto(p.get('monto',0)):>14}{(p.get('nota') or '')[:20]:<20}\n")
        tx.configure(state="disabled")
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=10, pady=(0, 10))

    def _ventana_historial_pagos(self):
        """Historial de pagos, pero SOLO de los clientes de este vendedor — filas
        alternas para diferenciar fácil."""
        from tkinter import ttk
        win = tk.Toplevel(self.root); win.title("Historial de pagos")
        win.configure(bg="#ECFDF5"); win.geometry("720x540")
        _maximizar_ventana(win)
        tk.Label(win, text="💵 Historial de pagos — mis clientes", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=10).pack(fill="x")
        cont = tk.Frame(win, bg="#ECFDF5"); cont.pack(fill="both", expand=True, padx=12, pady=8)
        cols = ("fecha", "cliente", "monto", "medio", "nota")
        tree = ttk.Treeview(cont, columns=cols, show="headings")
        heads = {"fecha": "FECHA", "cliente": "CLIENTE", "monto": "MONTO",
                 "medio": "MEDIO DE PAGO", "nota": "NOTA"}
        anchos = {"fecha": 100, "cliente": 190, "monto": 110, "medio": 130, "nota": 170}
        for c in cols:
            tree.heading(c, text=heads[c], anchor=("center" if c in ("fecha", "monto") else "w"))
            tree.column(c, width=anchos[c], anchor=("center" if c in ("fecha", "monto") else "w"))
        sb = tk.Scrollbar(cont, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("par", background="#FFF2E0", foreground="#3A2410")
        tree.tag_configure("impar", background="#FCD9A8", foreground="#3A2410")
        filas = []
        for cli in clientes_de_vendedor(self.vendedor_id):
            nombre = cli.get("nombre_negocio") or cli.get("usuario") or "—"
            for p in listar_pagos(cli["id"]):
                filas.append((p.get("fecha_pago", ""), nombre, p.get("monto", 0),
                              p.get("medio_pago", "") or "—", p.get("nota", "") or ""))
        filas.sort(key=lambda f: f[0], reverse=True)
        for i, (fecha, nombre, monto, medio, nota) in enumerate(filas):
            tree.insert("", "end", tags=("par" if i % 2 == 0 else "impar",),
                       values=(fecha, nombre, formato_monto(monto), medio, nota[:60]))
        tk.Label(win, text=f"{len(filas)} pago(s) en total.", bg="#ECFDF5", fg="#64748B",
                 font=self.f_norm).pack(pady=(0, 4))
        RoundedButton(win, text="Cerrar", bg=COLOR_AZUL, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=win.destroy
                  ).pack(fill="x", padx=12, pady=(0, 12))

    def _registrar_pago(self, cliente_id):
        from tkinter import messagebox
        cli = next((c for c in clientes_de_vendedor(self.vendedor_id)
                    if c["id"] == cliente_id), None)
        if not cli:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Registrar pago")
        dlg.configure(bg="#ECFDF5"); dlg.resizable(False, False); dlg.grab_set()
        tk.Label(dlg, text=f"REGISTRAR PAGO - {cli.get('nombre_negocio')}",
                 bg=COLOR_VERDE_OSCURO, fg="white", font=self.f_sub, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#ECFDF5", padx=20, pady=10); frm.pack()
        from tkinter import ttk
        v_monto = tk.StringVar(); v_nota = tk.StringVar()
        v_fecha = tk.StringVar(value=datetime.now().strftime("%Y-%m-%d"))
        v_medio = tk.StringVar(value="Efectivo")
        tk.Label(frm, text="Monto:", bg="#ECFDF5", fg="#064E3B", anchor="e", width=14
                 ).grid(row=0, column=0, sticky="e", pady=4, padx=(0, 6))
        tk.Entry(frm, textvariable=v_monto, font=self.f_norm, width=20
                 ).grid(row=0, column=1, pady=4, ipady=3)
        tk.Label(frm, text="Fecha del pago:", bg="#ECFDF5", fg="#064E3B", anchor="e", width=14
                 ).grid(row=1, column=0, sticky="e", pady=4, padx=(0, 6))
        ffrm = tk.Frame(frm, bg="#ECFDF5"); ffrm.grid(row=1, column=1, sticky="w", pady=4)
        tk.Entry(ffrm, textvariable=v_fecha, font=self.f_norm, width=13
                 ).pack(side="left", ipady=3)
        RoundedButton(ffrm, text="📅", bg=COLOR_VERDE_OSCURO, fg="white", padx=8, pady=3, cursor="hand2",
                  command=lambda: (_popup_calendario(dlg, v_fecha, "Fecha del pago"))
                  ).pack(side="left", padx=(4, 0))
        tk.Label(frm, text="Medio de pago:", bg="#ECFDF5", fg="#064E3B", anchor="e", width=14
                 ).grid(row=2, column=0, sticky="e", pady=4, padx=(0, 6))
        ttk.Combobox(frm, textvariable=v_medio, values=_MEDIOS_PAGO_SUGERIDOS,
                     width=18, font=self.f_norm
                     ).grid(row=2, column=1, sticky="w", pady=4)
        tk.Label(frm, text="Nota:", bg="#ECFDF5", fg="#064E3B", anchor="e", width=14
                 ).grid(row=3, column=0, sticky="e", pady=4, padx=(0, 6))
        tk.Entry(frm, textvariable=v_nota, font=self.f_norm, width=20
                 ).grid(row=3, column=1, pady=4, ipady=3)
        lbl_e = tk.Label(dlg, text="", bg="#ECFDF5", fg="#B91C1C", font=self.f_norm)
        lbl_e.pack()
        def _guardar():
            try:
                m = float(v_monto.get() or 0)
            except ValueError:
                lbl_e.configure(text="Monto invalido"); return
            if m <= 0:
                lbl_e.configure(text="El monto debe ser mayor a 0"); return
            registrar_pago(cliente_id, m, nota=v_nota.get().strip(),
                          registrado_por=self.vendedor_id,
                          fecha=v_fecha.get().strip() or None, medio_pago=v_medio.get())
            dlg.destroy(); self._refrescar()
        RoundedButton(dlg, text="REGISTRAR PAGO", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=20, pady=(6, 16))

    def _editar_cliente(self, cliente_id):
        from tkinter import messagebox
        cli = next((c for c in clientes_de_vendedor(self.vendedor_id)
                    if c["id"] == cliente_id), None)
        if not cli:
            return
        dlg = tk.Toplevel(self.root); dlg.title("Editar cliente")
        dlg.configure(bg="#ECFDF5"); dlg.resizable(False, False); dlg.grab_set()
        tk.Label(dlg, text="EDITAR CLIENTE", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#ECFDF5", padx=20, pady=10); frm.pack()
        # MISMA ficha que al crear (ver CAMPOS_CLIENTE). El campo del porcentaje es
        # SU MARGEN, no el total: el 0,45% de StableTrack se suma solo. Antes acá
        # decía "% comisión" y guardaba el total tal cual, así que escribir 0,15
        # dejaba al cliente pagando 0,15% en vez de 0,60%.
        campos = [c for c in campos_cliente("vendedor") if c[1] != "password"]
        valores = dict(cli)
        valores["margen"] = f'{margen_desde_pct_total(cli.get("porcentaje", 0)):g}'
        valores["num_locales"] = cli.get("limite_locales", cli.get("num_locales", 1))
        valores["num_cajas"] = cli.get("limite_cajeros_local", cli.get("num_cajas", 3))
        vs = _pintar_campos_cliente(frm, campos, valores, colores={
            "fondo": "#ECFDF5", "etiqueta": "#064E3B",
            "campo_bg": "white", "campo_fg": "#064E3B"})
        tk.Label(dlg, text=f"El cliente paga {pct_stabletrack():.2f}% de StableTrack "
                 f"(fijo) + tu comisión. Total actual: {cli.get('porcentaje', 0):.2f}%.",
                 bg="#ECFDF5", fg="#64748B", font=("Segoe UI", 8),
                 wraplength=560, justify="left").pack(anchor="w", padx=24, pady=(0, 4))
        lbl_e = tk.Label(dlg, text="", bg="#ECFDF5", fg="#B91C1C", font=self.f_norm)
        lbl_e.pack()
        def _guardar():
            datos, err = leer_campos_cliente(vs, "vendedor")
            if err:
                lbl_e.configure(text=err); return
            campos_ok = dict(
                nombre_negocio=datos.get("nombre_negocio", ""),
                usuario=datos.get("usuario", ""),
                nombre=datos.get("nombre", ""), apellido=datos.get("apellido", ""),
                pais=datos.get("pais", ""), contacto=datos.get("contacto", ""),
                email=datos.get("email", ""), medios_pago=datos.get("medios_pago", ""),
                notas=datos.get("notas", ""), referido_por=datos.get("referido_por", ""),
                dia_cobro=datos["dia_cobro"],
                num_locales=datos["num_locales"], num_cajas=datos["num_cajas"],
                porcentaje=datos["porcentaje"])   # ya viene como fijo + margen
            ok, msg = actualizar_cliente(cliente_id, **campos_ok)
            if not ok:
                lbl_e.configure(text=msg); return
            dlg.destroy(); messagebox.showinfo("Guardado", "Cliente actualizado.",
                                                parent=self.root)
            self._refrescar()
        RoundedButton(dlg, text="GUARDAR CAMBIOS", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=20, pady=(6, 16))
        # NOTA: a propósito NO hay forma de cambiarle la clave al cliente desde acá.
        # Una vez entregada la cuenta, la clave es del cliente — ni superadmin ni
        # vendedor deben poder tomarla sin que él lo pida (para eso existe el flujo
        # de "olvidé mi clave" → solicitud → el propio cliente recibe la nueva).

    def _cambiar_mi_clave(self):
        """El vendedor cambia SU PROPIA contraseña (distinto del botón dentro de
        «Editar cliente», que cambia la del cliente)."""
        from tkinter import messagebox
        dlg = tk.Toplevel(self.root); dlg.title("Cambiar mi contraseña")
        dlg.configure(bg="#ECFDF5"); dlg.grab_set(); dlg.resizable(False, False)
        tk.Label(dlg, text="CAMBIAR MI CONTRASEÑA", bg=COLOR_VERDE_OSCURO, fg="white",
                 font=self.f_sub, pady=8).pack(fill="x")
        frm = tk.Frame(dlg, bg="#ECFDF5", padx=20, pady=12); frm.pack()
        v_act, v_n1, v_n2 = tk.StringVar(), tk.StringVar(), tk.StringVar()
        for i, (lbl, var) in enumerate([("Clave actual:", v_act),
                                         ("Nueva clave:", v_n1),
                                         ("Repetir nueva:", v_n2)]):
            tk.Label(frm, text=lbl, bg="#ECFDF5", fg="#064E3B", anchor="e", width=14,
                     font=self.f_norm).grid(row=i, column=0, sticky="e", pady=4, padx=(0, 8))
            tk.Entry(frm, textvariable=var, font=self.f_norm, width=24, relief="flat", show="*"
                     ).grid(row=i, column=1, sticky="w", pady=4, ipady=3)
        lbl_e = tk.Label(dlg, text="", bg="#ECFDF5", fg="#B91C1C", font=self.f_norm)
        lbl_e.pack()
        def _guardar():
            actual = v_act.get(); n1 = v_n1.get().strip(); n2 = v_n2.get().strip()
            row = None
            try:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                row = conn.execute("SELECT password FROM vendedores WHERE id=?",
                                   (self.vendedor_id,)).fetchone()
                conn.close()
            except Exception:
                pass
            if not row or not _verificar_password(actual, row[0]):
                lbl_e.configure(text="Clave actual incorrecta"); return
            if len(n1) < 4:
                lbl_e.configure(text="La nueva clave debe tener al menos 4 caracteres"); return
            if n1 != n2:
                lbl_e.configure(text="Las claves nuevas no coinciden"); return
            actualizar_vendedor(self.vendedor_id, password=n1)
            dlg.destroy()
            messagebox.showinfo("Listo", "Tu contraseña se actualizó.", parent=self.root)
        RoundedButton(dlg, text="💾 Guardar", bg=COLOR_VERDE, fg="white",
                  font=self.f_sub, pady=8, cursor="hand2", command=_guardar
                  ).pack(fill="x", padx=20, pady=(6, 6))
        RoundedButton(dlg, text="Cancelar", bg="#E5E7EB", fg="#064E3B",
                  font=self.f_norm, pady=6, cursor="hand2", command=dlg.destroy
                  ).pack(fill="x", padx=20, pady=(0, 14))

    def _logout(self):
        from tkinter import messagebox
        if not messagebox.askyesno("Confirmar", "¿Cerrar sesión?", parent=self.root):
            return
        for w in self.root.winfo_children():
            w.destroy()
        nuevo = _pantalla_login(self.root)
        if nuevo is None:
            self.root.destroy(); return
        _lanzar_por_rol(self.root, nuevo)


def _pantalla_activacion(root: tk.Tk):
    """Activación del DUEÑO por CÓDIGO. El superadmin ya creó la cuenta con toda la info
    y generó este código; aquí SOLO se ingresa el código: activa este equipo y entra
    directo al perfil de dueño (donde el cliente puede cambiar su usuario y su clave)."""
    resultado = {"usuario": None}
    dlg = tk.Toplevel(root); dlg.title("Activar con tu código")
    dlg.configure(bg="#0F172A"); dlg.grab_set(); dlg.resizable(False, False)
    dlg.geometry("430x310")
    tk.Label(dlg, text="ACTIVAR ESTE EQUIPO", bg=COLOR_AZUL, fg="white",
             font=("Segoe UI", 13, "bold"), pady=10).pack(fill="x")
    tk.Label(dlg, text="Escribe el código que te dio tu proveedor.\nCon él se activa este equipo y entras a tu cuenta.",
             bg="#0F172A", fg="#94A3B8", font=("Segoe UI", 9), justify="center").pack(padx=30, pady=(16, 10))
    v_cod = tk.StringVar()
    ent = tk.Entry(dlg, textvariable=v_cod, font=("Consolas", 18, "bold"), justify="center",
                   width=14, bg="#1E293B", fg="#4ADE80", insertbackground="#4ADE80", relief="flat")
    ent.pack(ipady=8, pady=(0, 6)); ent.focus_set()
    lbl_e = tk.Label(dlg, text="", bg="#0F172A", fg="#F87171", font=("Segoe UI", 9),
                     justify="center"); lbl_e.pack(pady=(2, 0))

    def _activar(event=None):
        codigo = v_cod.get().strip().upper()
        if not codigo:
            lbl_e.configure(text="Escribe tu código."); return
        info = validar_codigo_activacion(codigo)
        if not info:
            lbl_e.configure(text="Código inválido o ya no disponible."); return
        cid = info.get("cliente_id")
        if not cid:
            lbl_e.configure(text="Código no ligado a una cuenta.\nContacta a tu proveedor."); return
        cli = usuario_dueno_por_id(cid)
        if not cli or cli.get("_deshabilitado"):
            lbl_e.configure(text="No se pudo activar (cuenta no disponible)."); return
        # Límite de dispositivos del código: registra este equipo y rechaza si se pasó.
        ok_dev, motivo = _activar_equipo_codigo(cid, int(info.get("num_cajeros") or 0))
        if not ok_dev:
            lbl_e.configure(text=motivo); return
        cli["_ir_a_cuenta"] = True   # entra directo a Mi Cuenta (cambiar usuario/clave)
        dlg.destroy()
        resultado["usuario"] = cli

    RoundedButton(dlg, text="ACTIVAR Y ENTRAR", bg=COLOR_VERDE, fg="white",
              font=("Segoe UI", 11, "bold"), pady=9,
              cursor="hand2", command=_activar).pack(fill="x", padx=30, pady=(12, 6))
    RoundedButton(dlg, text="Cancelar", bg="#334155", fg="white",
              font=("Segoe UI", 10), pady=6, cursor="hand2",
              command=dlg.destroy).pack(fill="x", padx=30, pady=(0, 14))
    ent.bind("<Return>", _activar)
    dlg.wait_window(dlg)
    return resultado["usuario"]


_APP_MUTEX_HANDLE = None   # se conserva viva toda la vida del proceso (no cerrar)


def _instancia_unica_app() -> bool:
    """True si somos la ÚNICA instancia de la app (mutex de Windows, atómico). Evita
    que corran DOS StableTrackPro a la vez: eso hacía que pelearan por el puerto 8080
    (el receptor de Stake quedaba en una sola instancia → la otra no cerraba por Stake)
    y duplicaba daemons. Al morir el proceso, Windows libera el mutex solo. El cierre de
    sesión NO crea proceso nuevo (relanza en el mismo), así que no se auto-bloquea."""
    global _APP_MUTEX_HANDLE
    ERROR_ALREADY_EXISTS = 183
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = [wintypes.LPCVOID, wintypes.BOOL, wintypes.LPCWSTR]
        _APP_MUTEX_HANDLE = k32.CreateMutexW(None, False, "Local\\stabletrack_app_v1")
        err = ctypes.get_last_error()
        if not _APP_MUTEX_HANDLE:
            return True   # si el SO no pudo crear el mutex, mejor correr que no correr
        if err == ERROR_ALREADY_EXISTS:
            return False
        return True
    except Exception:
        return True       # sin ctypes (no-Windows) → no bloquear


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()             # ocultar ventana principal durante el login

    if not _instancia_unica_app():
        from tkinter import messagebox
        messagebox.showwarning(
            "StableTrack Pro ya está abierto",
            "Ya hay una ventana de StableTrack Pro abierta en este equipo.\n\n"
            "Usa esa. Tener dos abiertas a la vez hace que el cierre por Stake y los "
            "servicios en segundo plano choquen entre sí.")
        root.destroy()
        raise SystemExit

    usuario = _pantalla_login(root)

    if usuario is None:
        root.destroy()
        raise SystemExit        # cerró sin loguearse

    root.deiconify()
    root.state("zoomed")
    _iniciar_receptor_stake()          # recibe los "Closed" de Stake (POST del userscript)
    app = _lanzar_por_rol(root, usuario)
    root.mainloop()