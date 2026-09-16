# -*- coding: utf-8 -*-
"""PULSA CADA BOTON DE CADA PERFIL, UNO POR UNO, Y DICE CUALES REVIENTAN.

Danny (6 sep 2026): "¿puedes hacer una auditoria completa probando cada funcion
una a una, cada boton, cada accion...?".

Se puede, y no hace falta la contrasena de nadie: los perfiles se construyen
directamente —`CajeroApp(ventana, usuario={...})`— con un usuario inventado, que
es lo que ya hacia `verificar_pantalla.py` para medirlos. Y un boton de Tk se
dispara por codigo igual que con el raton.

QUE SE PULSA
  · Los `RoundedButton` (el boton propio del programa), por su `_click()`, que es
    exactamente el camino del raton — incluido el respeto al estado desactivado.
  · Los `Button` y `ttk.Button` de siempre, por su `.invoke()`.
  · Y despues de cada pulsacion, si se abrio una ventana, se entra y se pulsan
    tambien los suyos, hasta dos niveles.

DONDE SE PULSA: NUNCA EN LA BASE DE VERDAD
  Se trabaja sobre una COPIA. Pulsar "eliminar cliente" lo elimina, y "abrir
  turno" manda un mensaje al grupo — eso ya paso de verdad el 22 ago 2026 con el
  verificador. Aca la base es una copia y los avisos estan amordazados.

LOS FALLOS SE CONFIRMAN ANTES DE ACUSAR
  Pulsar cien botones seguidos cambia el estado: el fallo del numero cuarenta
  puede ser culpa del treinta y nueve. Por eso, cada boton que revienta se vuelve
  a probar SOLO, sobre un perfil recien construido. Si ahi tambien revienta, es
  suyo. Si no, se dice que depende de lo que se hizo antes, que es un dato
  distinto y tambien util.

    python auditoria_botones.py              los cuatro perfiles
    python auditoria_botones.py Cajero       solo uno
"""
import io
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERDE, ROJO, AMAR, FIN = "\033[92m", "\033[91m", "\033[93m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    VERDE = ROJO = AMAR = FIN = ""

# Botones que se dejan para el final: cierran la sesion o la ventana, y con eso
# se acaba el recorrido. Se pulsan igual, pero de ultimos.
AL_FINAL = ("salir", "cerrar sesion", "cerrar sesión", "cerrar", "volver", "atras",
            "atrás", "apagar", "reiniciar", "×", "✕", "x")


def _texto(w) -> str:
    for atajo in ("_text",):
        v = getattr(w, atajo, None)
        if isinstance(v, str) and v.strip():
            return v.strip()
    try:
        v = w.cget("text")
        if isinstance(v, str) and v.strip():
            return v.strip()
    except Exception:
        pass
    return w.__class__.__name__


def _recorrer(w):
    yield w
    try:
        for h in w.winfo_children():
            yield from _recorrer(h)
    except Exception:
        return


def _clicables(raiz, tk):
    """[(etiqueta, pulsar, widget)] de todo lo que se puede pulsar dentro de `raiz`.

    El widget viaja tambien para poder comprobar, antes de cada pulsacion, que
    siga existiendo: pulsar uno puede cerrar la ventana y llevarse los demas.
    """
    salida = []
    for w in _recorrer(raiz):
        try:
            if not w.winfo_exists():
                continue
        except Exception:
            continue
        cls = w.__class__.__name__
        if cls == "RoundedButton":
            if getattr(w, "_cmd", None) is None:
                continue
            if getattr(w, "_state", "normal") == "disabled":
                continue
            salida.append((_texto(w), (lambda w=w: w._click()), w))
        elif isinstance(w, tk.Button) or cls in ("Button", "TButton"):
            try:
                if str(w.cget("state")) == "disabled":
                    continue
            except Exception:
                pass
            salida.append((_texto(w), (lambda w=w: w.invoke()), w))
    return salida


def _orden(par):
    return 1 if par[0].strip().lower() in AL_FINAL else 0


def auditar(nombre_perfil):
    import tkinter as tk
    import shutil
    import tempfile
    import StableTrackPro as core

    # ── La base: una COPIA, y la boca cerrada ────────────────────────────────
    if not os.path.exists(core.DB_PATH):
        print("::SALTO|no hay base de datos; se salta.")
        return 0
    tmp = os.path.join(tempfile.gettempdir(), "stabletrack_botones.db")
    shutil.copy(core.DB_PATH, tmp)
    core.DB_PATH = tmp
    core._tg_enviar = lambda *a, **k: None
    core.notificar_evento = lambda *a, **k: None
    core.notificar_evento_async = lambda *a, **k: None

    # ── Y LOS ARCHIVOS DE ESTADO, A UNA CARPETA DE MENTIRA ───────────────────
    #
    # Copiar la base NO ALCANZA. Las suspensiones, los cierres manuales y los
    # avisos ya mandados no viven en la base: viven en archivos JSON al lado del
    # programa. Al pulsar "Suspender carrera" en esta auditoria se escribio en el
    # archivo DE VERDAD, y Kentucky Downs carrera 8 quedo suspendida en el sistema
    # real el 6 sep 2026 a las 14:38. Danny lo vio en pantalla y pregunto por que.
    #
    # Es el mismo fallo que verificar_pantalla.py tenia con Telegram, en la misma
    # tarde. La leccion es que "no toca nada" hay que comprobarlo archivo por
    # archivo, no darlo por hecho porque se copio la base.
    _corral = os.path.join(tempfile.gettempdir(), "stabletrack_auditoria_botones")
    os.makedirs(_corral, exist_ok=True)
    for _nombre in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH",
                    "_CIERRES_MANUALES_PATH", "_AVISADOS_PATH",
                    "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH",
                    "STAKE_FUTURAS_PATH", "STAKE_MUESTRA_PATH",
                    "STAKE_ESPERA_PATH"):
        _v = getattr(core, _nombre, None)
        if isinstance(_v, str):
            setattr(core, _nombre, os.path.join(_corral, os.path.basename(_v)))
    # Los objetos que ya se hicieron con la ruta vieja, tambien.
    for _nombre in ("_avisado_suspendida", "_avisado_hipodromo"):
        _o = getattr(core, _nombre, None)
        if _o is not None and hasattr(_o, "_cache"):
            _o._cache, _o._mtime = {}, None
    print("::INFO|los archivos de estado apuntan a %s" % _corral)

    try:
        raiz = tk.Tk()
        raiz.withdraw()
    except Exception as e:
        print("::SALTO|no hay entorno grafico (%r)" % (e,))
        return 0

    # ── Nada puede quedarse esperando un clic humano ────────────────────────
    tk.Misc.wait_window = lambda self, w=None: None
    tk.Misc.grab_set = lambda self: None
    tk.Misc.grab_set_global = lambda self: None
    try:
        from tkinter import messagebox as _mb, simpledialog as _sd, filedialog as _fd
        for _n in ("showinfo", "showwarning", "showerror"):
            setattr(_mb, _n, lambda *a, **k: "ok")
        for _n in ("askyesno", "askokcancel", "askretrycancel"):
            setattr(_mb, _n, lambda *a, **k: False)
        _mb.askquestion = lambda *a, **k: "no"
        for _n in ("askstring", "askinteger", "askfloat"):
            setattr(_sd, _n, lambda *a, **k: None)
        for _n in ("askopenfilename", "asksaveasfilename", "askdirectory"):
            setattr(_fd, _n, lambda *a, **k: "")
    except Exception:
        pass

    # LA JORNADA, ANTES DE CONSTRUIR NADA.
    #
    # Sin `HIPODROMOS` cargado, el Cajero se dibuja VACIO: no hay pista que
    # elegir, no hay carrera, y por tanto no existe el panel de apuestas. La
    # primera corrida encontro 25 botones y ninguna ventana de adentro — estaba
    # auditando una pantalla en blanco. Con la jornada puesta salen los tipos de
    # apuesta, los caballos y todo lo que de verdad toca dinero.
    try:
        _hips, _est = core._cargar_cartelera()
        core.HIPODROMOS = _hips or []
        print("::INFO|jornada cargada: %d pistas (%s)" % (len(core.HIPODROMOS), _est))
    except Exception as e:
        print("::INFO|sin jornada (%r): se prueba lo que haya" % (e,))

    cli = (core.listar_clientes() or [{}])[0]
    cid = cli.get("id", 1)
    PERFILES = {
        "Cajero":     ("CajeroApp", {"rol": "cajero", "cliente_id": cid, "usuario": "CAJ001",
                                     "nombre": "Cajero", "caja_num": 1, "local_id": 1, "id": 1}),
        "Dueno":      ("Due" + chr(0xF1) + "oApp", {"rol": "due" + chr(0xF1) + "o",
                                                    "cliente_id": cid, "usuario": "DUENO", "id": cid}),
        "Superadmin": ("SuperAdminApp", {"rol": "superadmin", "usuario": "SUPERADMIN", "id": 0}),
        # OJO CON `admin_id`. Un login de verdad lo devuelve (StableTrackPro:4005) y
        # el perfil lo lee como `self.actor_id`. Sin el, "Mis avisos > Guardar"
        # revienta con int(None) — un fallo que NO existe en la realidad, porque
        # ningun Admin llega ahi sin admin_id. Auditar con un usuario incompleto
        # es auditar un estado imposible: da falsos fallos y, peor, esconde los de
        # verdad detras del ruido. verificar_pantalla.py tiene el mismo Admin a
        # medias desde el 29 ago 2026.
        "Admin":      ("SuperAdminApp", {"rol": "admin", "usuario": "ADM", "id": 1,
                                         "es_admin": True, "admin_id": 1,
                                         "login": "ADM", "nombre": "Admin"}),
    }
    if nombre_perfil not in PERFILES:
        # NO SE DEVUELVE 0 AQUI. Antes si, y el resultado era una auditoria que no
        # probaba NADA y terminaba diciendo "NINGUN BOTON REVIENTA". Paso de
        # verdad el 16 sep 2026 al escribir "Dueño" con eñe en vez de "Dueno": el
        # perfil entero se salto y la pantalla dio verde.
        #
        # Un falso verde es peor que un fallo: un fallo se arregla, un verde
        # mentiroso se cree. Los nombres validos se dicen, para que el que se
        # equivoque lo vea enseguida.
        print("::FALLO|perfil desconocido: %s (validos: %s)"
              % (nombre_perfil, ", ".join(sorted(PERFILES))))
        return 2
    clase, usuario = PERFILES[nombre_perfil]

    def construir():
        v = tk.Toplevel(raiz)
        v.geometry("1600x900+0+0")
        app = getattr(core, clase)(v, usuario=dict(usuario))
        for _ in range(3):
            raiz.update(); raiz.update_idletasks()
        # Y se entra en una carrera. Muchos botones solo existen con una carrera
        # elegida: los tipos de apuesta, los caballos, el boton de emitir. Sin
        # esto se audita el vestibulo y no la taquilla.
        try:
            if getattr(app, "_seleccionar_carrera", None) and core.HIPODROMOS:
                _h = core.HIPODROMOS[0]
                if getattr(app, "_seleccionar_hipodromo", None):
                    app._seleccionar_hipodromo(_h)
                    for _ in range(2):
                        raiz.update(); raiz.update_idletasks()
                _cs = _h.get("carreras") or []
                if _cs:
                    app._seleccionar_carrera(_cs[0])
                    for _ in range(2):
                        raiz.update(); raiz.update_idletasks()
        except Exception:
            pass
        return v, app

    def respirar(n=3):
        for _ in range(n):
            try:
                raiz.update(); raiz.update_idletasks()
            except Exception:
                return

    def ventanas_de(v):
        """Las ventanas que se abrieron y todavia estan.

        Se busca en TODO el arbol, no solo en los hijos directos de la raiz: una
        ventana que abre el perfil cuelga del perfil, no de la raiz. Mirando solo
        la raiz salian cero, y con cero no se probaba ni un boton de adentro —
        que es justo donde estan las acciones que mueven dinero.
        """
        vistas = []
        try:
            for w in _recorrer(raiz):
                if isinstance(w, tk.Toplevel) and w is not v and w is not raiz:
                    try:
                        if w.winfo_exists():
                            vistas.append(w)
                    except Exception:
                        pass
        except Exception:
            pass
        return vistas

    try:
        ventana, _app = construir()
    except Exception as e:
        print("::FALLA|%s no se pudo construir: %r" % (nombre_perfil, e))
        return 1
    print("::INFO|%s construido" % nombre_perfil)

    # ── Primera pasada: pulsar todo ─────────────────────────────────────────
    # LA LISTA SE VUELVE A MIRAR DESPUES DE CADA PULSACION.
    #
    # Un boton puede hacer que el perfil se redibuje entero, y ahi los widgets que
    # se habian apuntado dejan de existir. Recorriendo una lista tomada al
    # principio pasaba una de dos cosas: o reventaba con "invalid command name"
    # —242 falsos fallos en la primera corrida— o, al saltarme los muertos, me
    # saltaba TODO lo que venia despues del primer redibujado: el Dueno paso de 17
    # botones de ventanas de adentro a 0 sin que nadie lo hubiera roto.
    #
    # Asi que se lleva la cuenta por ETIQUETA, no por widget: se mira quien hay
    # ahora mismo, se pulsa el primero que no se haya pulsado, y se vuelve a
    # mirar. Sobrevive a los redibujados y no repite.
    pulsados = set()
    primeros = sorted(_clicables(ventana, tk), key=_orden)
    print("::INFO|%d botones a la vista" % len(primeros))
    sospechosos = []
    dentro = 0
    for _vuelta in range(400):          # tope, por si algo repinta sin parar
        try:
            if not ventana.winfo_exists():
                break
        except Exception:
            break
        pendientes = [(e, p, w) for e, p, w in sorted(_clicables(ventana, tk), key=_orden)
                      if e not in pulsados]
        if not pendientes:
            break
        etiqueta, pulsar, w = pendientes[0]
        pulsados.add(etiqueta)
        try:
            if not w.winfo_exists():
                continue
        except Exception:
            continue
        try:
            pulsar()
            respirar()
        except Exception:
            sospechosos.append((etiqueta, traceback.format_exc(limit=6)))
            continue
        # Si se abrio una ventana, se entra y se pulsa lo suyo tambien.
        for sub in ventanas_de(ventana):
            titulo = ""
            try:
                titulo = sub.title()
            except Exception:
                pass
            for et2, pul2, w2 in sorted(_clicables(sub, tk), key=_orden):
                # SI LA VENTANA YA SE CERRO, NO SE SIGUE PULSANDO.
                #
                # El calendario se cierra al elegir un dia, y los otros 29 dias
                # dejan de existir. Sin esta comprobacion salian 242 "fallos" que
                # eran del arnes, no del programa — y con ese ruido encima, el
                # unico aviso de verdad se perdia en la lista.
                try:
                    if not sub.winfo_exists() or not w2.winfo_exists():
                        break
                except Exception:
                    break
                dentro += 1
                try:
                    pul2()
                    respirar(2)
                except Exception:
                    sospechosos.append(("%s > %s" % (etiqueta, et2),
                                        traceback.format_exc(limit=6)))
            try:
                sub.destroy()
            except Exception:
                pass
            respirar(1)
    print("::INFO|%d botones de ventanas de adentro" % dentro)

    if not sospechosos:
        print("::OK|%s: los %d botones responden sin reventar (y %d de adentro)"
              % (nombre_perfil, len(botones), dentro))
        return 0

    # ── Segunda pasada: confirmar cada fallo sobre un perfil RECIEN hecho ────
    print("::INFO|%d sospechosos; se confirman uno a uno sobre un perfil nuevo"
          % len(sospechosos))
    for etiqueta, rastro in sospechosos:
        solo = etiqueta.split(" > ")[0]
        try:
            ventana.destroy()
        except Exception:
            pass
        respirar(2)
        try:
            ventana, _app = construir()
        except Exception:
            print("::FALLA|%s > %s revienta: %s" % (nombre_perfil, etiqueta,
                                                    rastro.strip().splitlines()[-1]))
            continue
        # SE REHACE EL CAMINO ENTERO, no solo el primer paso.
        #
        # Antes se volvia a pulsar unicamente el boton de fuera. Para un fallo de
        # una ventana de adentro eso solo abria la ventana y nunca llegaba a
        # pulsar el boton culpable, asi que SIEMPRE salia "no revienta el solo" —
        # y cualquier fallo de adentro quedaba rebajado a sospecha.
        dentro_de = etiqueta.split(" > ")[1] if " > " in etiqueta else None
        de_nuevo = None
        for et, pulsar, _w in _clicables(ventana, tk):
            if et != solo:
                continue
            try:
                pulsar(); respirar()
            except Exception:
                de_nuevo = traceback.format_exc(limit=6)
            break
        if dentro_de and not de_nuevo:
            for sub in ventanas_de(ventana):
                for et2, pul2, w2 in _clicables(sub, tk):
                    if et2 != dentro_de:
                        continue
                    try:
                        pul2(); respirar()
                    except Exception:
                        de_nuevo = traceback.format_exc(limit=6)
                    break
                if de_nuevo:
                    break
        if de_nuevo:
            print("::FALLA|%s > %s revienta el solo: %s"
                  % (nombre_perfil, etiqueta, de_nuevo.strip().splitlines()[-1]))
        else:
            print("::AVISO|%s > %s solo revienta DESPUES de otras pulsaciones: %s"
                  % (nombre_perfil, etiqueta, rastro.strip().splitlines()[-1]))
    return 1


def main():
    import subprocess
    perfiles = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not perfiles:
        perfiles = ["Cajero", "Dueno", "Superadmin", "Admin"]

    print("=" * 74)
    print("  AUDITORIA DE BOTONES — se pulsa cada uno y se mira si revienta")
    print("=" * 74)

    fallos, avisos = [], []
    for p in perfiles:
        print("")
        print("── %s " % p + "─" * (68 - len(p)))
        try:
            r = subprocess.run([sys.executable, os.path.abspath(__file__), p, "--hijo"],
                               capture_output=True, text=True, timeout=900,
                               encoding="utf-8", errors="replace")
        except Exception as e:
            print("   %sFALLA%s  no se pudo probar: %r" % (ROJO, FIN, e))
            fallos.append("%s: no se pudo probar" % p)
            continue
        hubo = False
        for linea in (r.stdout or "").splitlines():
            if not linea.startswith("::"):
                continue
            hubo = True
            estado, texto = linea[2:].split("|", 1)
            if estado == "OK":
                print("   %sOK   %s  %s" % (VERDE, FIN, texto))
            elif estado == "INFO":
                print("          %s" % texto)
            elif estado == "SALTO":
                print("   %saviso%s  %s" % (AMAR, FIN, texto))
            elif estado == "AVISO":
                print("   %saviso%s  %s" % (AMAR, FIN, texto))
                avisos.append(texto)
            else:
                print("   %sFALLA%s  %s" % (ROJO, FIN, texto))
                fallos.append(texto)
        if not hubo:
            print("   %sFALLA%s  no dijo nada (codigo %s)" % (ROJO, FIN, r.returncode))
            for l in (r.stderr or "").strip().splitlines()[-4:]:
                print("      %s" % l)
            fallos.append("%s: sin respuesta" % p)

    print("")
    print("=" * 74)
    if not fallos and not avisos:
        print("  NINGUN BOTON REVIENTA.")
        print("=" * 74)
        return 0
    if fallos:
        print("  %d BOTON(ES) QUE REVIENTAN:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
    if avisos:
        print("  %d que solo fallan despues de otras pulsaciones (mirar, pero no urgente):"
              % len(avisos))
        for a in avisos:
            print("    · %s" % a)
    print("=" * 74)
    return 1 if fallos else 0


def _salir(codigo):
    """Termina de verdad.

    `sys.exit` no bastaba: construir los perfiles deja a Tk con ventanas y
    temporizadores vivos, y el proceso se quedaba colgado DESPUES de imprimir su
    veredicto. Desde fuera parecia que la auditoria no terminaba nunca —25
    minutos sin una linea— cuando en realidad ya habia acabado. Se vacian los
    buffers a mano y se sale con os._exit, que no espera a nadie.
    """
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(codigo)


if __name__ == "__main__":
    if "--hijo" in sys.argv:
        _salir(auditar([a for a in sys.argv[1:] if not a.startswith("--")][0]))
    _salir(main())
