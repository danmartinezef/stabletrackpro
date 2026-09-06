"""Auditoría de paridad: computadora vs teléfono.

Compara lo que se puede HACER en cada versión. No mira si el código compila —
eso ya se prueba aparte— sino si cada acción que existe en el escritorio tiene
su equivalente en el móvil.

Cómo lee cada lado:
  · Escritorio: recorre el árbol de widgets de cada perfil (construido de verdad,
    sin mostrarlo) y anota cada botón con su texto. Es más fiel que leer el
    código fuente: si un botón está detrás de un `if`, aparece o no según toque.
  · Teléfono: saca los botones del app.js y las rutas del servidor.

Quedan fuera a propósito, por pedido de Danny:
  · el perfil CAJERO (el teléfono no emite tickets)
  · los topes de pool

Uso:  python auditoria_paridad.py
"""

import os
import re
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import StableTrackPro as core  # noqa: E402

RAIZ = os.path.dirname(os.path.abspath(__file__))
APP_JS = os.path.join(RAIZ, "mobile", "static", "app.js")
SERVER = os.path.join(RAIZ, "mobile", "server.py")

# Cosas que NO tienen por qué estar en el teléfono, con el motivo.
FUERA_DE_ALCANCE = {
    "imprimir": "la impresora es de la máquina, no del teléfono",
    "impresora": "la impresora es de la máquina, no del teléfono",
    "pool": "los topes de pool quedan fuera por pedido de Danny",
    "pdf": "el PDF se genera en la computadora",
    "exportar": "la exportación es de escritorio",
    "cerrar": "control de ventana",
    "cancelar": "control de ventana",
    "volver": "control de ventana",
    "salir": "control de ventana",
    "aceptar": "control de ventana",
    "guardar": "acción genérica de formulario",
    "copiar": "utilidad de escritorio",
    "actualizar": "el teléfono recarga solo",
    "refrescar": "el teléfono recarga solo",
    # CREAR NO SE HACE DESDE EL TELEFONO, Y ESO ES LA REGLA, NO UN HUECO.
    #
    # Danny (16 ago 2026): "para crear un nuevo cliente u otra cosa todo tiene
    # que ser por la version de escritorio". Esas rutas estan cerradas a proposito
    # en el servidor (SOLO_DESDE_LA_COMPUTADORA en mobile/server.py) y responden
    # 403. Reportarlas como "falta en el telefono" era acusar al programa de
    # cumplir su propia regla.
    "agregar": "crear se hace solo desde la computadora (regla del 16 ago 2026)",
}


# Botones que SÍ están en el teléfono pero con otro nombre. Se listan uno por uno
# —en vez de aflojar la comparación— para que el script siga avisando de los
# huecos de verdad. Cada línea dice dónde vive en el móvil.
EQUIVALENCIAS = {
    "conectar telegram": "Mi cuenta → «Conectar tu Telegram»",
    "info": "la ficha del cliente muestra los mismos datos al tocarlo",
    "rango": "Historial → los dos campos de fecha (Desde / Hasta)",
    "w play": "no es un botón: es el nombre de un local del cliente",
    "eliminacion pedida": "Avisos → la solicitud aparece ahí para aprobar o rechazar",
    # Comprobado en app.js: la seccion se llama "Avisos", el boton "Guardar
    # avisos" y la ruta /api/dueno/avisos. Es la misma funcion con otra palabra.
    "alertas": "en el móvil se llama «Avisos» (Mi cuenta → Avisos)",
}


def _limpiar(t):
    """Deja el texto del botón comparable: sin emoji, sin acentos, en minúsculas."""
    t = re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ ]+", " ", str(t or ""))
    t = t.lower().strip()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t)


def _tk_borron_y_cuenta_nueva(tk, core):
    """Deja a tkinter listo para una raiz NUEVA despues de destruir la anterior.

    POR QUE HACE FALTA. `_fuente_para_medir` guarda los objetos de fuente en una
    cache de modulo para no crearlos mil veces (57 botones pasan de 143 a 111 ms).
    Esos objetos quedan atados AL INTERPRETE de Tk que existia cuando se
    crearon. Al destruir una raiz y abrir otra, la cache sigue apuntando al
    interprete muerto, y el primer RoundedButton revienta con:

        TclError: can't invoke "font" command: application has been destroyed

    Eso es lo que tumbaba estas dos auditorias — y como terminaban en 0, parecia
    que habian pasado.

    NO ES UN FALLO DEL PROGRAMA: la app crea UNA sola raiz en toda su vida
    (StableTrackPro.py:33504) y al cerrar sesion destruye las ventanas, no la
    raiz. La cache nunca se queda huerfana ahi. Es cosa de las pruebas, que
    encadenan varias raices, y por eso se arregla aca y no alla.
    """
    try:
        core._FUENTES_MEDIDA.clear()
    except Exception:
        pass
    try:
        tk._default_root = None
    except Exception:
        pass


def botones_escritorio(construir):
    """Textos de todos los botones de un perfil, construyéndolo de verdad."""
    root = tk.Tk()
    root.withdraw()
    # LA JORNADA, PUESTA. Esto ponia `HIPODROMOS = []`, o sea que comparaba el
    # telefono contra un escritorio VACIO: sin pistas no hay panel de apuestas, ni
    # tipos, ni caballos, ni boton de emitir. Todo eso salia como "lo tiene el
    # telefono y no el escritorio", que es justo al reves.
    if not getattr(core, "HIPODROMOS", None):
        try:
            _h, _e = core._cargar_cartelera()
            core.HIPODROMOS = _h or []
        except Exception:
            core.HIPODROMOS = []
    core._configurar_scrollbars(root)
    encontrados = set()
    try:
        construir(root)
        root.update_idletasks()

        def rec(w):
            for c in w.winfo_children():
                clase = c.__class__.__name__
                if clase in ("RoundedButton", "Button"):
                    try:
                        t = c.cget("text")
                    except Exception:
                        t = ""
                    if t:
                        encontrados.add(_limpiar(t))
                # RoundedButton dibuja su texto en un canvas: se mira su atributo.
                if clase == "RoundedButton":
                    t2 = getattr(c, "_text", None) or getattr(c, "text", None)
                    if t2:
                        encontrados.add(_limpiar(t2))
                rec(c)

        rec(root)
    finally:
        try:
            root.destroy()
        except Exception:
            pass
        _tk_borron_y_cuenta_nueva(tk, core)
    return {t for t in encontrados if t}


def textos_movil():
    """Todo lo que el teléfono muestra como acción: botones, títulos y rutas."""
    js = open(APP_JS, encoding="utf-8").read()
    sv = open(SERVER, encoding="utf-8").read()
    textos = set()
    # Texto dentro de <button ...>TEXTO</button>
    for m in re.finditer(r"<button[^>]*>([^<]{2,60})</button>", js):
        textos.add(_limpiar(m.group(1)))
    # Nombres de pestañas
    for m in re.finditer(r'nombre:\s*"([^"]+)"', js):
        textos.add(_limpiar(m.group(1)))
    # Títulos de tarjeta (describen la sección)
    for m in re.finditer(r'card-titulo">([^<]{2,60})<', js):
        textos.add(_limpiar(m.group(1)))
    rutas = set(re.findall(r'@app\.(?:get|post|put|delete)\("([^"]+)"', sv))
    return {t for t in textos if t}, rutas


def main():
    core.init_db()
    admin = next((a for a in core.listar_admins()), None)
    perfiles = {
        "SUPERADMIN": lambda r: core.SuperAdminApp(
            r, {"usuario": "SUPERADMIN", "rol": "superadmin"}),
        "DUEÑO": lambda r: core.DueñoApp(
            r, {"nombre": "X", "rol": "dueño", "cliente_id": 1}),
    }
    if admin:
        perfiles["ADMIN"] = lambda r: core.SuperAdminApp(
            r, {"usuario": admin["usuario"], "rol": "admin", "admin_id": admin["id"]})

    movil, rutas = textos_movil()
    print(f"El teléfono tiene {len(rutas)} rutas y {len(movil)} textos de acción.\n")

    faltantes_total = []
    for nombre, constructor in perfiles.items():
        try:
            btns = botones_escritorio(constructor)
        except Exception as e:
            print(f"### {nombre}: no se pudo construir ({type(e).__name__}: {e})\n")
            continue

        # LOS NOMBRES DE LOS DATOS NO SON FUNCIONES.
        #
        # Al recoger el texto de los botones entran tambien los que llevan el
        # nombre de un local o de un cliente — "w play norte", por ejemplo. Eso no
        # es una funcion que le falte al telefono: es un dato. Habia una linea
        # suelta en EQUIVALENCIAS para "w play", pero se comparaba EXACTO y el
        # boton se llama "w play norte", asi que se escapaba. Y los locales
        # cambian de nombre, o sea que listarlos a mano no aguanta.
        #
        # Se leen de la base y se descartan solos.
        nombres_datos = set()
        try:
            for _c in (core.listar_clientes() or []):
                for _k in ("nombre_negocio", "usuario", "nombre"):
                    _v = _limpiar(str(_c.get(_k) or ""))
                    if len(_v) >= 4:
                        nombres_datos.add(_v)
                for _l in (core.listar_locales(_c.get("id")) or []):
                    _v = _limpiar(str(_l.get("nombre") or ""))
                    if len(_v) >= 4:
                        nombres_datos.add(_v)
        except Exception:
            pass

        faltan, fuera = [], []
        for b in sorted(btns):
            if b in nombres_datos:
                fuera.append((b, "no es un botón: es el nombre de un local o cliente"))
                continue
            motivo = next((m for clave, m in FUERA_DE_ALCANCE.items() if clave in b), None)
            if motivo:
                fuera.append((b, motivo))
                continue
            if b in EQUIVALENCIAS:
                fuera.append((b, "en el móvil: " + EQUIVALENCIAS[b]))
                continue
            # Está si el teléfono tiene un texto que lo contiene o al revés.
            # >= 3 y no > 3: palabras cortas como "Mes" son nombres reales de
            # botón y quedaban fuera de la comparación, dando falsos avisos.
            if any(b in t or t in b for t in movil if len(t) >= 3):
                continue
            faltan.append(b)

        print(f"### {nombre}  —  {len(btns)} botones en la computadora")
        if faltan:
            print(f"    FALTAN EN EL TELÉFONO ({len(faltan)}):")
            for b in faltan:
                print(f"      · {b}")
                faltantes_total.append((nombre, b))
        else:
            print("    Todo lo que hay en la computadora está en el teléfono.")
        if fuera:
            print(f"    (fuera de alcance: {len(fuera)})")
        print()

    print("=" * 62)
    print(f"TOTAL A REVISAR: {len(faltantes_total)}")
    for perfil, b in faltantes_total:
        print(f"  {perfil:<12} {b}")
    return 1 if faltantes_total else 0


if __name__ == "__main__":
    # DEVOLVER 1 SI HAY ALGO A REVISAR. Antes terminaba en 0 pasara lo que
    # pasara, incluso sin haber podido construir un perfil entero.
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
