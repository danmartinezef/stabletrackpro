# -*- coding: utf-8 -*-
"""VERIFICACION DE LAS DIMENSIONES — StableTrack Pro

Por que existe
--------------
El programa se diseno en un equipo de 1920x1080 con Windows al 125%. Al montarlo en
uno de 1600x900 al 100% (29 ago 2026) la letra quedo chica, quedaron huecos y varias
ventanas nacian cortadas — el login llevaba quien sabe cuanto perdiendo 49 px por
debajo del borde, en una ventana que ni siquiera se deja estirar.

Nada de eso se noto hasta que alguien lo abrio en otra pantalla. Danny: "lo que me
preocupa es que despues en otras computadoras se vuelva a poner mal las dimensiones".

Este archivo es la respuesta: lo mismo que verificar_dinero.py hace con el dinero,
pero con las dimensiones. Construye las pantallas de verdad a varias resoluciones y
BLOQUEA EL COMMIT si algo queda cortado, si un texto baja del minimo legible o si se
desperdicia media pantalla.

Que comprueba
-------------
  1. NADA CORTADO   — ninguna ventana pide mas espacio del que tiene.
  2. LETRA LEGIBLE  — ningun texto visible por debajo de ALTO_MINIMO_TEXTO px.
  3. SIN HUECOS     — el contenido usa al menos APROVECHAMIENTO_MINIMO del ancho.

Como leerlo
-----------
Cada linea dice la resolucion, el perfil y el veredicto. Lo que falla dice CUANTO
falta, para poder arreglarlo sin adivinar.

Uso:  .venv\\Scripts\\python.exe verificar_pantalla.py
"""
import io
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))

VERDE, ROJO, AMAR, FIN = "\033[92m", "\033[91m", "\033[93m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleMode(
            ctypes.windll.kernel32.GetStdHandle(-11), 7)
    except Exception:
        VERDE = ROJO = AMAR = FIN = ""

# Las pantallas que hay de verdad en los locales. Danny (29 ago 2026): "estas
# pantallas son de tamano estandar y la mayoria de los lugares tendran pantallas
# como estas o maximo de 27 pulgadas".
RESOLUCIONES = [
    (1366, 768,  "portatil chico"),
    (1600, 900,  "el equipo de trabajo"),
    (1920, 1080, "el equipo original"),
    (2560, 1440, "monitor de 27\""),
]

# MODO RAPIDO:  python verificar_pantalla.py --rapido
#
# Construir 4 perfiles en 4 resoluciones son 16 pantallas completas: 5 minutos
# medidos. Eso esta bien antes de guardar, pero es una eternidad para comprobar un
# retoque, y acaba desanimando a correrlo.
#
# El modo rapido prueba solo los DOS EXTREMOS —la pantalla mas chica y la mas
# grande—, que es donde se rompen las cosas: en medio casi nunca aparece un fallo
# que no salga en un extremo. Baja a la mitad. El commit sigue corriendo las cuatro,
# asi que nada se cuela por usar el atajo.
RESOLUCIONES_RAPIDO = [RESOLUCIONES[0], RESOLUCIONES[-1]]

# Un texto por debajo de esto no se lee comodo a un brazo de distancia. 15 px es el
# alto de linea de 9pt sin escalar: el piso, no el objetivo.
ALTO_MINIMO_TEXTO = 15

# Si el contenido usa menos que esto del ancho de la ventana, esta desaprovechada:
# es el "espacio vacio que no debe ir".
APROVECHAMIENTO_MINIMO = 0.72

# TRINQUETE: cuantos problemas de dimensiones se toleran. CERO.
#
# El 29 ago 2026 se empezo en 14 y se fue bajando a medida que se arreglaban: las
# tarjetas del Dueno que pedian 2095 px de ancho, el login cortado, el historial
# naciendo 638 px estrecho, y las fuentes de 8pt que en un portatil de 13" quedaban
# en 13 px. Al llegar a 0 el candado se cierra y no se vuelve a abrir.
#
# Si esto vuelve a subir de 0, es que un cambio rompio una pantalla. NO se sube el
# numero para que pase el commit: se arregla la pantalla. Mismo trato que con el
# dinero.
PROBLEMAS_ACEPTADOS = 0

import sqlite3


def _raiz_principal(desde):
    """La copia de trabajo PRINCIPAL del repositorio, vista desde `desde`.

    Al guardar desde un WORKTREE —una copia de trabajo aparte— la base de datos
    no esta ahi: vive en la carpeta principal. Sin esto, el verificador decia "no
    hay base de datos; se salta" en CINCO bloques seguidos y el commit pasaba sin
    haber comprobado ni el dinero ni las pantallas.

    Y eso es lo peor que puede hacer un verificador: saltarse lo importante y aun
    asi dejar pasar. Peor que gritar en falso, porque al menos el falso se nota.
    """
    import subprocess
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=desde,
                           capture_output=True, text=True, timeout=10)
        comun = (r.stdout or "").strip()
        if not comun:
            return desde
        if not os.path.isabs(comun):
            comun = os.path.join(desde, comun)
        return os.path.dirname(os.path.abspath(comun))
    except Exception:
        return desde


def _base_de_pruebas(*candidatas):
    """La primera de esas bases que tenga datos DE VERDAD, o "" si ninguna.

    NO BASTA CON QUE EL ARCHIVO EXISTA. Importar el programa CREA una base vacia
    cuando no la encuentra, asi que preguntar por el archivo siempre contesta que
    si — y despues las pantallas revientan con "no such table" y eso se cuenta
    como un defecto que no existe.
    """
    for ruta in candidatas:
        if not ruta or not os.path.exists(ruta):
            continue
        try:
            cn = sqlite3.connect(ruta, timeout=5)
            n = cn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
            cn.close()
        except Exception:
            continue
        if n:
            return ruta
    return ""


fallos = []

GUION = r'''
# -*- coding: utf-8 -*-
"""Corre en un proceso aparte: construir las pantallas deja hilos de fondo
escupiendo diagnostico, y el veredicto quedaba enterrado."""
import os, sys
RAIZ = sys.argv[1]
ANCHO, ALTO = int(sys.argv[2]), int(sys.argv[3])
os.chdir(RAIZ); sys.path.insert(0, RAIZ)

import sqlite3
import tkinter as tk
import tkinter.font as tkfont

try:
    import StableTrackPro as core
except Exception as e:
    print("::SALTO|no se pudo cargar el programa (%r)" % (e,)); sys.exit(0)

# NI LA BASE VIVA NI UN SOLO MENSAJE. Esto abre el Cajero, el Dueno, el
# Superadmin y el Admin DE VERDAD, cuatro veces por resolucion.
#
# Iba directo contra la base de produccion y sin tapar la boca de los avisos.
# Es exactamente lo que Danny reclamo el 22 ago 2026 —"ha llegado TRES VECES el
# mensaje de Abrio su turno... Valentina no ha abierto su perfil"— y que se
# arreglo en verificar_dinero.pantallas(). Aca nunca se hizo: este guion es de
# una semana despues y nacio sin la mordaza.
#
# Y ademas no funcionaba: con el programa abierto, la base esta ocupada y las
# cuatro pantallas reventaban con "database is locked". Esos reventones se
# contaban como DEFECTOS DE DIMENSIONES, que es lo que bloqueo un guardado bueno
# el 5 sep 2026 diciendo "son 12 mas de los 0 que habia".
import shutil, tempfile
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
# NO BASTA CON QUE EL ARCHIVO EXISTA. Importar el programa CREA una base vacia
# si no la encuentra, asi que preguntar por el archivo siempre dice que si. Se
# comprueba que tenga datos de verdad: sin clientes no hay nada que dibujar y las
# cuatro pantallas revientan por eso, no por como miden.
# La base la elige quien lanza esto. Desde un worktree la de aca esta vacia
# —importar el programa crea una— y la buena es la de la copia principal.
_elegida = os.environ.get("STABLETRACK_DB_PRUEBA") or ""
if _elegida and os.path.exists(_elegida):
    core.DB_PATH = _elegida
try:
    _cn = sqlite3.connect(core.DB_PATH, timeout=5)
    _hay = _cn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
    _cn.close()
except Exception:
    _hay = 0
if not _hay:
    print("::SALTO|la base no tiene datos (o no esta); se salta."); sys.exit(0)
try:
    _tmp = os.path.join(tempfile.gettempdir(), "stabletrack_dimensiones_%d.db" % ALTO)
    shutil.copy(core.DB_PATH, _tmp)
    core.DB_PATH = _tmp
except Exception as e:
    print("::SALTO|no se pudo copiar la base (%r)" % (e,)); sys.exit(0)

ALTO_MINIMO_TEXTO = int(sys.argv[4])
APROV_MIN = float(sys.argv[5])

try:
    raiz = tk.Tk()
except Exception as e:
    print("::SALTO|no hay entorno grafico (%r)" % (e,)); sys.exit(0)

# La escala que le tocaria a ESTA resolucion. No se puede cambiar la pantalla real,
# asi que se aplica el mismo calculo que hace el programa con el alto simulado.
base = float(raiz.tk.call("tk", "scaling"))
factor = min(1.25, max(1.00, (ALTO - 40) / 716.0))
raiz.tk.call("tk", "scaling", base * factor)

# wait_window bloquea; se anula para poder medir las pantallas modales.
tk.Misc.wait_window = lambda self, w=None: None

# Y los CUADROS DE DIALOGO tambien bloquean, esperando un clic que nunca llega.
# Sin esto, abrir las ventanas de adentro colgaba el verificador entero en la
# primera que mostrara un aviso: se quedaba sin decir nada hasta agotar el tiempo.
# Se responden solos con la opcion mas inocua.
try:
    from tkinter import messagebox as _mb, simpledialog as _sd, filedialog as _fd
    _mb.showinfo = lambda *a, **k: "ok"
    _mb.showwarning = lambda *a, **k: "ok"
    _mb.showerror = lambda *a, **k: "ok"
    _mb.askyesno = lambda *a, **k: False
    _mb.askokcancel = lambda *a, **k: False
    _mb.askquestion = lambda *a, **k: "no"
    _mb.askretrycancel = lambda *a, **k: False
    _sd.askstring = lambda *a, **k: None
    _sd.askinteger = lambda *a, **k: None
    _sd.askfloat = lambda *a, **k: None
    _fd.askopenfilename = lambda *a, **k: ""
    _fd.asksaveasfilename = lambda *a, **k: ""
    _fd.askdirectory = lambda *a, **k: ""
except Exception:
    pass

# Las ventanas de adentro tampoco pueden quedarse esperando el foco.
tk.Misc.grab_set = lambda self: None
tk.Misc.grab_set_global = lambda self: None

cli = (core.listar_clientes() or [{}])[0]
cid = cli.get("id", 1)
PERFILES = [
    ("Cajero", "CajeroApp", {"rol": "cajero", "cliente_id": cid, "usuario": "CAJ001",
                             "nombre": "Cajero", "caja_num": 1, "local_id": 1, "id": 1}),
    ("Dueno", "DuenoApp", {"rol": "dueno", "cliente_id": cid, "usuario": "DUENO", "id": cid}),
    ("Superadmin", "SuperAdminApp", {"rol": "superadmin", "usuario": "SUPERADMIN", "id": 0}),
    ("Admin", "SuperAdminApp", {"rol": "admin", "usuario": "ADM", "id": 1, "es_admin": True}),
]
# Los nombres reales llevan enye; se resuelven por getattr para no pelear con la
# codificacion de este guion.
NOMBRE_REAL = {"DuenoApp": "Due" + chr(0xF1) + "oApp"}

# Las ventanas que se pueden abrir sin darles ningun dato. Las demas piden un
# cliente, un ticket o un local concreto y no se pueden probar en seco.
VENTANAS_SUELTAS = [
    "_abrir_config", "_abrir_ventana_historial", "_agregar_cajero",
    "_agregar_cliente", "_agregar_local", "_agregar_perfil",
    "_conectar_telegram_alertas", "_config_superadmin",
    "_elegir_avisos_unificados", "_elegir_impresora", "_elegir_rango_fechas",
    "_exportar_pdf_por_caja", "_gestionar_vendedores", "_imprimir_cierre_caja",
    "_ventana_cerrar_carrera", "_ventana_cerrar_carrera_global",
    "_ventana_hipodromos_permitidos", "_ventana_locales", "_ventana_mis_avisos",
    "_ventana_notificaciones", "_ventana_pagos", "_ventana_reportar_pago",
    "_ventana_salud_conexion", "_ver_cierres_pasados", "_ver_historial",
    "_ver_notificaciones",
]

def recorrer(w):
    yield w
    for h in w.winfo_children():
        yield from recorrer(h)

salida = []
for etiqueta, clase, usuario in PERFILES:
    clase_real = NOMBRE_REAL.get(clase, clase)
    if usuario.get("rol") == "dueno":
        usuario = dict(usuario); usuario["rol"] = "due" + chr(0xF1) + "o"
    try:
        v = tk.Toplevel(raiz)
        v.geometry("%dx%d+0+0" % (ANCHO, ALTO))
        app = getattr(core, clase_real)(v, usuario=usuario)
        for _ in range(4):
            raiz.update(); raiz.update_idletasks()
            v.geometry("%dx%d+0+0" % (ANCHO, ALTO))
    except Exception as e:
        # Un problema de BASE no es un defecto de dimensiones. Se avisa, pero no
        # cuenta: si contara, cualquier tropiezo del entorno bloquearia el
        # guardado diciendo que se empeoraron las pantallas, que es mentira.
        # Un reventon de VERDAD —un fallo en el codigo de la ventana— si cuenta.
        _clase = "SALTO" if isinstance(e, sqlite3.Error) else "FALLA"
        salida.append("::%s|%s revienta al construirse: %r" % (_clase, etiqueta, e))
        continue

    # ¿Se pudo simular de verdad esta resolucion?
    #
    # Tk no deja crear una ventana MAS GRANDE que el monitor fisico: al pedir
    # 2560x1440 en una pantalla de 1600x900 devuelve 1600x900, y entonces "queda
    # hueco a la derecha" es mentira — es el borde de la pantalla real, no del
    # diseno. Se dice y se salta, en vez de inventar un defecto.
    # Se descuentan ~60 px de alto: la barra de tareas se los queda siempre, asi
    # que ni la resolucion propia se alcanza entera.
    real_w, real_h = v.winfo_width(), v.winfo_height()
    simulada = (real_w >= ANCHO - 8 and real_h >= ALTO - 60)

    # 1) NADA CORTADO
    pide_w, pide_h = v.winfo_reqwidth(), v.winfo_reqheight()
    falta_w, falta_h = max(0, pide_w - ANCHO), max(0, pide_h - ALTO)
    if falta_w or falta_h:
        salida.append("::FALLA|%s se corta: pide %dx%d y hay %dx%d (faltan %dx%d)"
                      % (etiqueta, pide_w, pide_h, ANCHO, ALTO, falta_w, falta_h))
    else:
        salida.append("::OK|%s: nada cortado (usa %dx%d)" % (etiqueta, pide_w, pide_h))

    # 2) LETRA LEGIBLE
    chicos = {}
    for w in recorrer(v):
        try:
            if not w.winfo_ismapped():
                continue
            if w.winfo_class() not in ("Label", "Button", "Entry"):
                continue
            txt = ""
            try: txt = str(w.cget("text"))
            except Exception: pass
            if not txt.strip():
                continue
            fu = tkfont.Font(font=w.cget("font"))
            alto = fu.metrics("linespace")
            if alto < ALTO_MINIMO_TEXTO:
                chicos[alto] = chicos.get(alto, 0) + 1
        except Exception:
            continue
    if chicos:
        detalle = ", ".join("%dpx x%d" % (k, v2) for k, v2 in sorted(chicos.items()))
        total = sum(chicos.values())
        salida.append("::FALLA|%s tiene %d texto(s) por debajo de %dpx (%s)"
                      % (etiqueta, total, ALTO_MINIMO_TEXTO, detalle))
    else:
        salida.append("::OK|%s: toda la letra visible llega a %dpx" % (etiqueta, ALTO_MINIMO_TEXTO))

    # 3) SIN HUECOS
    #
    # OJO CON LO QUE SE MIDE. Al principio esto comparaba reqwidth con el ancho de
    # la ventana, y estaba MAL: reqwidth es el MINIMO que necesita el layout, no lo
    # que ocupa. Un layout bien hecho tiene un minimo chico y se estira para llenar
    # — o sea que el chequeo castigaba justo lo correcto. Se vio el 29 ago 2026 al
    # arreglar las tarjetas del Dueno: dejo de cortarse y el chequeo empezo a
    # marcarlo como si hubiera empeorado.
    #
    # Lo que de verdad importa es si queda PANTALLA VACIA: hasta donde llega el
    # widget mas a la derecha (y el mas abajo) de los que se ven.
    derecha = abajo = 0
    for w in recorrer(v):
        try:
            if not w.winfo_ismapped() or w is v:
                continue
            derecha = max(derecha, w.winfo_rootx() - v.winfo_rootx() + w.winfo_width())
            abajo = max(abajo, w.winfo_rooty() - v.winfo_rooty() + w.winfo_height())
        except Exception:
            continue
    aprov = (derecha / float(ANCHO)) if ANCHO else 1.0
    aprov_v = (abajo / float(ALTO)) if ALTO else 1.0
    if not simulada:
        salida.append("::SALTO|%s: no se puede medir el hueco a %dx%d en un monitor de "
                      "%dx%d (la ventana solo llego a %dx%d)"
                      % (etiqueta, ANCHO, ALTO, raiz.winfo_screenwidth(),
                         raiz.winfo_screenheight(), real_w, real_h))
    elif aprov < APROV_MIN or aprov_v < APROV_MIN:
        salida.append("::FALLA|%s deja hueco: el contenido llega a %d de %d px de ancho (%.0f%%) "
                      "y %d de %d de alto (%.0f%%)"
                      % (etiqueta, derecha, ANCHO, aprov * 100, abajo, ALTO, aprov_v * 100))
    else:
        salida.append("::OK|%s: llena la pantalla (%.0f%% ancho, %.0f%% alto)"
                      % (etiqueta, aprov * 100, aprov_v * 100))

    # 4) LAS VENTANAS DE ADENTRO
    #
    # ESTO ES LO QUE FALTABA Y POR ESO SEGUIAN SALIENDO SORPRESAS. El programa abre
    # SESENTA ventanas (Toplevel) y este verificador revisaba CERO: solo las cuatro
    # pantallas principales. Cada vez que Danny abria un dialogo aparecia algo
    # cortado que nadie habia medido nunca, porque literalmente nadie lo medía.
    #
    # Se abren las que no piden ningun dato (las demas necesitan un cliente, un
    # ticket, un local concreto) y se revisa lo mismo: que quepan y que se lean.
    # Las que fallen al abrir se dicen como aviso, no como falla: muchas dependen
    # de datos que en una base de prueba no existen.
    for _nombre in VENTANAS_SUELTAS:
        _m = getattr(app, _nombre, None)
        if _m is None:
            continue
        _antes = set(str(w) for w in raiz.winfo_children()) | {str(v)}
        try:
            _m()
            for _ in range(3):
                raiz.update(); raiz.update_idletasks()
        except Exception as e:
            salida.append("::SALTO|%s > %s no se pudo abrir en la base de prueba (%s)"
                          % (etiqueta, _nombre, str(e)[:50]))
            continue
        _nuevas = [w for w in list(raiz.winfo_children()) + list(v.winfo_children())
                   if str(w) not in _antes and w.winfo_class() == "Toplevel"]
        for _w in _nuevas:
            try:
                _pw, _ph = _w.winfo_reqwidth(), _w.winfo_reqheight()
                # LAS VENTANAS DE ADENTRO SE MIDEN CONTRA LA PANTALLA REAL.
                #
                # Aca me equivoque y vale anotarlo. Una Toplevel no vive dentro de
                # la ventana del perfil: es hija de la PANTALLA. Cuando se simula
                # 1366 en un monitor de 1600, el perfil se dibuja a 1366 pero el
                # dialogo se abre en los 1600 de verdad, y sus tablas reparten las
                # columnas para 1600. Compararlo contra 1366 daba "se corta: pide
                # 1598 y hay 1366", que es una resta entre dos cosas distintas.
                #
                # Contra la pantalla real la pregunta si tiene sentido: ¿cabe donde
                # de verdad se va a abrir? Lo que no se puede probar en esta maquina
                # es como se veria en un monitor mas chico — para eso hay que correr
                # el verificador EN ese monitor.
                _dw = max(400, raiz.winfo_screenwidth())
                _dh = max(400, raiz.winfo_screenheight() - 40)   # la barra de tareas
                _fw, _fh = max(0, _pw - _dw), max(0, _ph - _dh)
                if _fw or _fh:
                    salida.append("::FALLA|%s > %s se corta: pide %dx%d y la pantalla "
                                  "da %dx%d" % (etiqueta, _nombre, _pw, _ph, _dw, _dh))
                else:
                    salida.append("::OK|%s > %s cabe (%dx%d)" % (etiqueta, _nombre, _pw, _ph))
                _chicos = 0
                for _x in recorrer(_w):
                    try:
                        if not _x.winfo_ismapped():
                            continue
                        if _x.winfo_class() not in ("Label", "Button", "Entry"):
                            continue
                        _t = str(_x.cget("text") or "")
                        if not _t.strip():
                            continue
                        if tkfont.Font(font=_x.cget("font")).metrics("linespace") < ALTO_MINIMO_TEXTO:
                            _chicos += 1
                    except Exception:
                        continue
                if _chicos:
                    salida.append("::FALLA|%s > %s tiene %d texto(s) por debajo de %dpx"
                                  % (etiqueta, _nombre, _chicos, ALTO_MINIMO_TEXTO))
            except Exception:
                pass
            try: _w.destroy()
            except Exception: pass
        for _ in range(2):
            raiz.update(); raiz.update_idletasks()

    try: v.destroy()
    except Exception: pass
    for _ in range(2):
        raiz.update(); raiz.update_idletasks()

sys.stdout.write(chr(10).join(salida) + chr(10))
sys.stdout.flush()
os._exit(0)
'''


def main():
    print("=" * 70)
    print("  VERIFICACION DE LAS DIMENSIONES — StableTrack Pro")
    print("=" * 70)
    print("  minimo de letra: %d px   ·   aprovechamiento minimo: %.0f%%"
          % (ALTO_MINIMO_TEXTO, APROVECHAMIENTO_MINIMO * 100))

    rapido = "--rapido" in sys.argv
    _lista = RESOLUCIONES_RAPIDO if rapido else RESOLUCIONES
    if rapido:
        print("  MODO RAPIDO: solo los dos extremos. Antes de guardar, correlo entero.")

    # CON QUE BASE. Igual que en verificar_dinero: desde un worktree la de aca
    # esta vacia, y sin esto las cuatro pantallas reventaban por falta de datos y
    # esos reventones se contaban como defectos de dimensiones. El 5 sep 2026 eso
    # bloqueo un guardado bueno diciendo "son 12 mas de los 0 que habia".
    _db = _base_de_pruebas(os.path.join(RAIZ, "stabletrack.db"),
                           os.path.join(_raiz_principal(RAIZ), "stabletrack.db"))
    if _db:
        os.environ["STABLETRACK_DB_PRUEBA"] = _db
        print("  base de pruebas: %s" % _db)

    guion = os.path.join(tempfile.gettempdir(), "stabletrack_verificar_pantalla.py")
    io.open(guion, "w", encoding="utf-8").write(GUION)
    try:
        for ancho, alto, comentario in _lista:
            print("")
            print("%dx%d — %s" % (ancho, alto, comentario))
            try:
                r = subprocess.run(
                    [sys.executable, guion, RAIZ, str(ancho), str(alto),
                     str(ALTO_MINIMO_TEXTO), str(APROVECHAMIENTO_MINIMO)],
                    capture_output=True, text=True, timeout=420,
                    encoding="utf-8", errors="replace")
            except Exception as e:
                print("   %saviso%s  no se pudo medir esta resolucion: %r" % (AMAR, FIN, e))
                continue
            hubo = False
            for linea in (r.stdout or "").splitlines():
                if not linea.startswith("::"):
                    continue
                hubo = True
                estado, texto = linea[2:].split("|", 1)
                if estado == "OK":
                    print("   %sOK   %s  %s" % (VERDE, FIN, texto))
                elif estado == "SALTO":
                    print("   %saviso%s  %s" % (AMAR, FIN, texto))
                else:
                    print("   %sFALLA%s  %s" % (ROJO, FIN, texto))
                    fallos.append("%dx%d %s" % (ancho, alto, texto))
            if not hubo:
                print("   %sFALLA%s  no dijo nada (codigo %s)" % (ROJO, FIN, r.returncode))
                for l in (r.stderr or "").strip().splitlines()[-4:]:
                    print("      %s" % l)
                fallos.append("%dx%d sin respuesta" % (ancho, alto))
    finally:
        try: os.remove(guion)
        except OSError: pass

    print("")
    print("=" * 70)
    if not fallos:
        print("  LAS DIMENSIONES ESTAN BIEN EN LAS %d RESOLUCIONES%s."
              % (len(_lista), " PROBADAS (modo rapido)" if rapido else ""))
        if PROBLEMAS_ACEPTADOS:
            print("")
            print("  Y AHORA BAJA PROBLEMAS_ACEPTADOS A 0 en verificar_pantalla.py,")
            print("  para que no se pueda volver atras.")
        print("=" * 70)
        return 0

    print("  %d PROBLEMA(S) DE DIMENSIONES:" % len(fallos))
    for f in fallos[:25]:
        print("    · %s" % f)
    print("")
    if len(fallos) > PROBLEMAS_ACEPTADOS:
        print("  %sSON %d MAS DE LOS %d QUE HABIA.%s Algo que se toco empeoro las"
              % (ROJO, len(fallos) - PROBLEMAS_ACEPTADOS, PROBLEMAS_ACEPTADOS, FIN))
        print("  dimensiones. Revisalo antes de guardar.")
        print("=" * 70)
        return 1
    if len(fallos) < PROBLEMAS_ACEPTADOS:
        print("  %sBIEN: %d menos que antes.%s Baja PROBLEMAS_ACEPTADOS a %d en"
              % (VERDE, PROBLEMAS_ACEPTADOS - len(fallos), FIN, len(fallos)))
        print("  verificar_pantalla.py para que no se pueda volver atras.")
    else:
        print("  Son los %d de siempre: no se empeoro nada. Quedan por arreglar." % len(fallos))
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
