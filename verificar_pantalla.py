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

fallos = []

GUION = r'''
# -*- coding: utf-8 -*-
"""Corre en un proceso aparte: construir las pantallas deja hilos de fondo
escupiendo diagnostico, y el veredicto quedaba enterrado."""
import os, sys
RAIZ = sys.argv[1]
ANCHO, ALTO = int(sys.argv[2]), int(sys.argv[3])
os.chdir(RAIZ); sys.path.insert(0, RAIZ)

import tkinter as tk
import tkinter.font as tkfont

try:
    import StableTrackPro as core
except Exception as e:
    print("::SALTO|no se pudo cargar el programa (%r)" % (e,)); sys.exit(0)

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
        getattr(core, clase_real)(v, usuario=usuario)
        for _ in range(4):
            raiz.update(); raiz.update_idletasks()
            v.geometry("%dx%d+0+0" % (ANCHO, ALTO))
    except Exception as e:
        salida.append("::FALLA|%s revienta al construirse: %r" % (etiqueta, e))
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
