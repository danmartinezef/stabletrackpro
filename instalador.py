# -*- coding: utf-8 -*-
"""El instalador de StableTrack Pro: «Instalar StableTrack Pro.exe».

Danny (27 oct 2026): "cuando abres la carpeta, lo que haces es copiar unos
archivos y no sale el programa por ningun lado, ahi deberia es salir un cuadro
de instalacion como el de cualquier otro software que pide a la persona aceptar
los terminos y condiciones, poniendoselos por escrito ahi y un boton instalar y
que automaticamente salga el icono del software al terminar".

Es UN SOLO .exe. Lleva dentro el programa ya armado (payload.zip, el mismo que
baja la actualizacion automatica) y hace lo de cualquier instalador:

  1. Muestra los términos y condiciones y la política de datos, por escrito.
     «Instalar» no se puede pulsar hasta marcar «Acepto».
  2. Copia el programa a la carpeta de programas DEL USUARIO
     (%LOCALAPPDATA%\\Programs\\StableTrack Pro). Ahi no hace falta ser
     administrador, y el programa puede escribir su base y actualizarse solo:
     en "Archivos de programa" no podria sin pedir permiso cada vez.
  3. Pone el icono en el escritorio y en el menú Inicio.
  4. Queda en "Agregar o quitar programas" de Windows, para desinstalarlo.

Si ya estaba instalado, reemplaza el programa y NO toca los datos de la caja.
Lo arma empaquetar.py (construir_instalador); aca no hay nada que configurar.

    Instalar StableTrack Pro.exe                 instala
    Instalar StableTrack Pro.exe --desinstalar   desinstala (lo usa Windows)
"""
import json
import os
import shutil
import stat
import subprocess
import time
import sys
import tempfile
import threading
import zipfile
import tkinter as tk
from tkinter import messagebox


def _recurso(nombre):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, nombre)


try:
    with open(_recurso("instalador_info.json"), encoding="utf-8") as _f:
        INFO = json.load(_f)
except Exception:
    INFO = {"nombre": "StableTrack Pro", "version": "",
            "exe": "StableTrackPro.exe", "clave": "StableTrackPro"}

NOMBRE = INFO["nombre"]                      # "StableTrack Pro"
EXE = INFO["exe"]                            # el .exe del programa, dentro de la carpeta
CARPETA = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                       "Programs", NOMBRE)
CLAVE_REG = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % INFO["clave"]
DESINSTALADOR = os.path.join(CARPETA, "Desinstalar %s.exe" % NOMBRE)
# La guia, los terminos y la politica viajan DENTRO del instalador (la pagina da
# el .exe directo, sin zip) y se dejan junto al programa.
GUIA = "LÉAME - Cómo instalar y primeros pasos.txt"
ACCESO_GUIA = "%s - Guía de primeros pasos" % NOMBRE

FONDO, PANEL, AZUL, TEXTO, SEC = "#0F172A", "#1E293B", "#1E3A8A", "#E5E7EB", "#94A3B8"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ── Lo que hace ──────────────────────────────────────────────────────────────
def _carpetas_de_iconos():
    """El escritorio y el menú Inicio DE VERDAD. Se le preguntan a Windows: con
    OneDrive el escritorio no esta en C:\\Users\\<usuario>\\Desktop."""
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetFolderPath('Desktop'); [Environment]::GetFolderPath('Programs')"],
        capture_output=True, text=True, creationflags=SIN_VENTANA)
    lineas = [l.strip() for l in (r.stdout or "").splitlines() if l.strip()]
    escritorio = lineas[0] if lineas else os.path.join(os.path.expanduser("~"), "Desktop")
    inicio = lineas[1] if len(lineas) > 1 else os.path.join(
        os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")
    return escritorio, inicio


def _crear_icono(lnk, destino, carpeta, icono=None):
    def q(s):
        return "'" + s.replace("'", "''") + "'"
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(%s);"
          "$s.TargetPath=%s;$s.WorkingDirectory=%s;%s$s.Save()"
          % (q(lnk), q(destino), q(carpeta),
             "" if icono == "" else "$s.IconLocation=%s;" % q(icono or destino + ",0")))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   capture_output=True, creationflags=SIN_VENTANA)


def _esta_abierto():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq %s" % EXE],
                       capture_output=True, text=True, creationflags=SIN_VENTANA)
    return EXE.lower() in (r.stdout or "").lower()


def _cerrar_si_esta_abierto(parent):
    """True si se puede seguir. Danny (27 oct 2026): "dice que StableTrack esta
    abierto pero es mentira, nunca abrio": puede haber quedado abierto SIN
    VERSE (la 1.1.7 escondia una ventana). Decirle "cierralo" no sirve si no
    lo ve: se ofrece cerrarlo desde aca."""
    if not _esta_abierto():
        return True
    if not messagebox.askyesno(
            NOMBRE, "%s está abierto en este computador (puede que no se vea en la "
            "pantalla).\n\n¿Lo cierro para continuar?" % NOMBRE, parent=parent):
        return False
    subprocess.run(["taskkill", "/F", "/T", "/IM", EXE], capture_output=True,
                   creationflags=SIN_VENTANA)
    for _ in range(20):
        if not _esta_abierto():
            return True
        time.sleep(0.25)
    messagebox.showwarning(NOMBRE, "No se pudo cerrar %s. Reinicia el computador y "
                           "vuelve a intentarlo." % NOMBRE, parent=parent)
    return False


def _registrar(peso_kb):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLAVE_REG) as k:
        exe = os.path.join(CARPETA, EXE)
        for nombre, valor in (("DisplayName", NOMBRE), ("DisplayVersion", INFO.get("version", "")),
                              ("Publisher", "StableTrack Pro"), ("DisplayIcon", exe),
                              ("InstallLocation", CARPETA),
                              ("UninstallString", '"%s" --desinstalar' % DESINSTALADOR)):
            winreg.SetValueEx(k, nombre, 0, winreg.REG_SZ, valor)
        for nombre, valor in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", int(peso_kb))):
            winreg.SetValueEx(k, nombre, 0, winreg.REG_DWORD, valor)


def _quitar_solo_lectura(ruta):
    """Danny (27 oct 2026): "se quedo trancado en registrando en Windows". La
    1.1.7 se instalo abriendo el .exe DESDE EL ZIP, y Windows deja de solo
    lectura lo que se abre asi: el desinstalador copiado heredo esa marca y
    la siguiente instalacion no lo podia reemplazar (acceso denegado)."""
    try:
        if os.path.exists(ruta):
            os.chmod(ruta, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _copiar_exe(origen, destino):
    """Copia SIN la marca de solo lectura del origen (copy2 la copiaba)."""
    _quitar_solo_lectura(destino)
    shutil.copyfile(origen, destino)


def _borrar_carpeta(ruta):
    def _reintentar(funcion, camino, _info):
        _quitar_solo_lectura(camino)
        try:
            funcion(camino)
        except OSError:
            pass
    shutil.rmtree(ruta, onerror=_reintentar)


def instalar(con_escritorio, avance):
    """Hace la instalacion. `avance(fraccion, texto)`. Devuelve el .exe."""
    tmp = tempfile.mkdtemp(prefix="st_instalar_")
    try:
        avance(0.02, "Preparando…")
        with zipfile.ZipFile(_recurso("payload.zip")) as z:
            nombres = [n for n in z.namelist() if not n.endswith("/")]
            for i, n in enumerate(nombres):
                z.extract(n, tmp)
                if i % 40 == 0:
                    avance(0.05 + 0.55 * i / max(1, len(nombres)), "Descomprimiendo…")
        dentro = [os.path.join(tmp, d) for d in os.listdir(tmp)]
        origen = dentro[0] if len(dentro) == 1 and os.path.isdir(dentro[0]) else tmp
        os.makedirs(CARPETA, exist_ok=True)
        archivos = []
        for base, _d, fs in os.walk(origen):
            for f in fs:
                archivos.append(os.path.join(base, f))
        peso = 0
        for i, f in enumerate(archivos):
            rel = os.path.relpath(f, origen)
            dest = os.path.join(CARPETA, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            _quitar_solo_lectura(dest)
            shutil.copy2(f, dest)          # reemplaza el programa; los datos no vienen aqui
            peso += os.path.getsize(f)
            if i % 40 == 0:
                avance(0.60 + 0.30 * i / max(1, len(archivos)), "Copiando el programa…")
        # La guia, los terminos y la politica, junto al programa
        try:
            with open(_recurso("documentos.json"), encoding="utf-8") as f:
                for nombre, texto in json.load(f).items():
                    with open(os.path.join(CARPETA, nombre), "w", encoding="utf-8-sig",
                              newline="\r\n") as g:
                        g.write(texto)
        except Exception:
            pass
        avance(0.92, "Creando el icono…")
        exe = os.path.join(CARPETA, EXE)
        escritorio, inicio = _carpetas_de_iconos()
        if con_escritorio:
            _crear_icono(os.path.join(escritorio, NOMBRE + ".lnk"), exe, CARPETA)
        _crear_icono(os.path.join(inicio, NOMBRE + ".lnk"), exe, CARPETA)
        if os.path.isfile(os.path.join(CARPETA, GUIA)):
            _crear_icono(os.path.join(inicio, ACCESO_GUIA + ".lnk"),
                         os.path.join(CARPETA, GUIA), CARPETA, icono="")
        avance(0.96, "Registrando en Windows…")
        if getattr(sys, "frozen", False):
            _copiar_exe(sys.executable, DESINSTALADOR)
        _registrar(peso / 1024)
        avance(1.0, "Listo")
        return exe
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _avisar_al_servidor():
    """Le dice al servidor que este equipo se va. Devuelve lo que contesto, o
    None si no se pudo (sin internet, o el equipo nunca se activo).

    Si era el ULTIMO equipo del negocio, el servidor guarda su informacion 30
    dias por si vuelve y despues la borra (Danny, 27 oct 2026)."""
    import urllib.request
    try:
        ruta = os.path.join(os.environ.get("APPDATA", ""), "StableTrackPro", "config.json")
        with open(ruta, encoding="utf-8") as f:
            cfg = json.load(f)
        url = (cfg.get("servidor_central") or "").strip().rstrip("/")
        llave = (cfg.get("servidor_central_token") or "").strip()
        if not url or not llave.startswith("caja-"):
            return None
        pedido = urllib.request.Request(url + "/api/caja/desinstalado", data=b"{}", method="POST")
        pedido.add_header("Content-Type", "application/json")
        pedido.add_header("Authorization", "Bearer " + llave)
        with urllib.request.urlopen(pedido, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def _olvidar_la_llave():
    """La llave de la caja se da de baja en el servidor al desinstalar, pero la
    configuracion (en %APPDATA%) sobrevive. Al reinstalar, la caja se creia
    activada con una llave muerta y no recibia a sus cajeros (Danny, 27 oct
    2026). Se borra SOLO la llave: lo demas de la configuracion se queda."""
    try:
        ruta = os.path.join(os.environ.get("APPDATA", ""), "StableTrackPro", "config.json")
        with open(ruta, encoding="utf-8") as f:
            cfg = json.load(f)
        if str(cfg.get("servidor_central_token") or "").startswith("caja-"):
            cfg["servidor_central_token"] = ""
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


AVISO_30_DIAS = ("Si este es el ÚLTIMO equipo de su negocio, su información en el servidor "
                 "(tickets, cierres de caja, cajeros, locales y pagos) se guarda 30 días por si "
                 "vuelve a instalarlo, y pasados esos 30 días se borra para siempre.")


def desinstalar():
    # El desinstalador vive DENTRO de la carpeta que hay que borrar, y un .exe
    # no se puede borrar mientras corre: se copia a TEMP y sigue desde alla.
    if (getattr(sys, "frozen", False) and "--desde-temp" not in sys.argv
            and os.path.normcase(os.path.dirname(sys.executable)) == os.path.normcase(CARPETA)):
        copia = os.path.join(tempfile.gettempdir(), "desinstalar_stabletrack.exe")
        _copiar_exe(sys.executable, copia)
        subprocess.Popen([copia, "--desinstalar", "--desde-temp"])
        return
    raiz = tk.Tk(); raiz.withdraw()
    if not messagebox.askyesno(
            "Desinstalar %s" % NOMBRE,
            "¿Desinstalar %s de este computador?\n\nSe borran el programa y lo que "
            "guarda esta caja en el computador.\n\n%s" % (NOMBRE, AVISO_30_DIAS), parent=raiz):
        return
    if not _cerrar_si_esta_abierto(raiz):
        return
    escritorio, inicio = _carpetas_de_iconos()
    for lnk in (os.path.join(escritorio, NOMBRE + ".lnk"), os.path.join(inicio, NOMBRE + ".lnk"),
                os.path.join(inicio, ACCESO_GUIA + ".lnk")):
        try:
            os.remove(lnk)
        except OSError:
            pass
    respuesta = _avisar_al_servidor()
    _olvidar_la_llave()
    if os.path.isdir(CARPETA):
        _borrar_carpeta(CARPETA)
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CLAVE_REG)
    except OSError:
        pass
    if respuesta and respuesta.get("ultimo"):
        final = ("%s quedó desinstalado.\n\nEra el último equipo de su negocio: su "
                 "información en el servidor se borrará para siempre el %s, salvo que antes "
                 "vuelva a instalar y activar una caja." % (NOMBRE, respuesta.get("se_borra_el", "")))
    elif respuesta:
        final = ("%s quedó desinstalado.\n\nSu negocio sigue teniendo otras cajas en uso: "
                 "su información en el servidor se mantiene." % NOMBRE)
    else:
        final = ("%s quedó desinstalado.\n\n%s" % (NOMBRE, AVISO_30_DIAS))
    messagebox.showinfo(NOMBRE, final, parent=raiz)


# ── La ventana ───────────────────────────────────────────────────────────────
class Instalador:
    def __init__(self, raiz):
        import textos_cliente as tx
        self.raiz = raiz
        raiz.title("Instalar %s" % NOMBRE)
        raiz.configure(bg=FONDO)
        # A la medida de la pantalla: con la letra agrandada de Windows, 640 px de
        # alto no alcanzaban y los botones quedaban fuera de la ventana.
        alto = min(760, raiz.winfo_screenheight() - 80)
        ancho = min(760, raiz.winfo_screenwidth() - 40)
        raiz.geometry("%dx%d+%d+%d" % (ancho, alto, max(0, (raiz.winfo_screenwidth() - ancho) // 2),
                                       max(0, (raiz.winfo_screenheight() - alto) // 2 - 20)))
        raiz.minsize(520, 460)
        try:
            raiz.iconbitmap(_recurso("icono.ico"))
        except Exception:
            pass
        cab = tk.Frame(raiz, bg=AZUL)
        cab.pack(fill="x")
        tk.Label(cab, text="🏇  Instalar %s" % NOMBRE, bg=AZUL, fg="white",
                 font=("Segoe UI", 16, "bold"), anchor="w", padx=18, pady=12).pack(fill="x")
        self.cuerpo = tk.Frame(raiz, bg=FONDO, padx=18, pady=12)
        self.cuerpo.pack(fill="both", expand=True)
        self.texto_legal = (tx.terminos_texto() + "\n\n" + "─" * 60 + "\n\n" + tx.politica_texto())
        self.pantalla_terminos()

    def limpiar(self):
        for w in self.cuerpo.winfo_children():
            w.destroy()

    def pantalla_terminos(self):
        self.limpiar()
        c = self.cuerpo
        tk.Label(c, text="Lea los términos y condiciones y la política de datos personales.",
                 bg=FONDO, fg=TEXTO, font=("Segoe UI", 11), anchor="w", justify="left",
                 wraplength=620).pack(fill="x", pady=(0, 8))
        self.acepto = tk.BooleanVar(value=False)
        self.escritorio = tk.BooleanVar(value=True)
        op = dict(bg=FONDO, fg=TEXTO, selectcolor=PANEL, activebackground=FONDO,
                  activeforeground=TEXTO, font=("Segoe UI", 10), anchor="w")
        # LO DE ABAJO SE ACOMODA PRIMERO. Asi los botones siempre quedan a la
        # vista, y el texto se encoge si la ventana es chica (antes los botones
        # quedaban cortados fuera de la ventana).
        botones = tk.Frame(c, bg=FONDO)
        botones.pack(side="bottom", fill="x", pady=(10, 0))
        self.btn_instalar = tk.Button(botones, text="Instalar", state="disabled", width=14,
                                      bg="#10B981", fg="white", disabledforeground="#64748B",
                                      font=("Segoe UI", 11, "bold"), relief="flat",
                                      command=self._instalar, cursor="hand2")
        self.btn_instalar.pack(side="right")
        tk.Button(botones, text="Cancelar", width=12, bg=PANEL, fg=TEXTO, relief="flat",
                  font=("Segoe UI", 11), command=self.raiz.destroy,
                  cursor="hand2").pack(side="right", padx=(0, 8))
        tk.Label(c, text="Se instala en: %s" % CARPETA, bg=FONDO, fg=SEC,
                 font=("Segoe UI", 9), anchor="w", wraplength=620,
                 justify="left").pack(side="bottom", fill="x", pady=(6, 0))
        tk.Checkbutton(c, text="Poner el icono en el escritorio", variable=self.escritorio,
                       **op).pack(side="bottom", fill="x")
        tk.Checkbutton(c, text="He leído y ACEPTO los términos y condiciones y la política de datos",
                       variable=self.acepto, command=self._habilitar,
                       **op).pack(side="bottom", fill="x", pady=(10, 2))

        caja = tk.Frame(c, bg=PANEL)
        caja.pack(fill="both", expand=True)
        barra = tk.Scrollbar(caja)
        barra.pack(side="right", fill="y")
        t = tk.Text(caja, wrap="word", bg=PANEL, fg=TEXTO, relief="flat", padx=12, pady=10,
                    font=("Segoe UI", 10), yscrollcommand=barra.set, highlightthickness=0)
        t.insert("1.0", self.texto_legal)
        t.configure(state="disabled")
        t.pack(fill="both", expand=True)
        barra.configure(command=t.yview)

    def _habilitar(self):
        self.btn_instalar.configure(state="normal" if self.acepto.get() else "disabled")

    def _instalar(self):
        if not _cerrar_si_esta_abierto(self.raiz):
            return
        self.limpiar()
        c = self.cuerpo
        tk.Label(c, text="Instalando %s…" % NOMBRE, bg=FONDO, fg=TEXTO,
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x", pady=(40, 14))
        fondo = tk.Frame(c, bg=PANEL, height=18)
        fondo.pack(fill="x")
        fondo.pack_propagate(False)
        self.relleno = tk.Frame(fondo, bg="#10B981", width=0)
        self.relleno.place(x=0, y=0, relheight=1, relwidth=0)
        self.lbl_paso = tk.Label(c, text="", bg=FONDO, fg=SEC, font=("Segoe UI", 10), anchor="w")
        self.lbl_paso.pack(fill="x", pady=(8, 0))
        con_escritorio = self.escritorio.get()

        def avance(fr, txt):
            self.raiz.after(0, lambda: (self.relleno.place_configure(relwidth=max(0, min(1, fr))),
                                        self.lbl_paso.configure(text=txt)))

        def trabajo():
            try:
                exe = instalar(con_escritorio, avance)
                self.raiz.after(0, lambda: self.pantalla_lista(exe))
            except Exception as e:
                # `e` se borra al salir del except: si la lambda lo usa tal cual,
                # revienta y la pantalla de error NUNCA sale (la barra se queda
                # quieta para siempre, que es lo que vio Danny).
                self.raiz.after(0, lambda e=e: self.pantalla_error(e))
        threading.Thread(target=trabajo, daemon=True).start()

    def pantalla_lista(self, exe):
        self.limpiar()
        c = self.cuerpo
        tk.Label(c, text="✅  %s quedó instalado" % NOMBRE, bg=FONDO, fg="#4ADE80",
                 font=("Segoe UI", 15, "bold"), anchor="w").pack(fill="x", pady=(40, 10))
        tk.Label(c, text="Lo encuentras en el icono del escritorio y en el menú Inicio, junto "
                         "con la guía de primeros pasos.\n\n"
                         "La primera vez, pulsa «¿Primera vez? Activa con tu código» y escribe el "
                         "código que te dio tu proveedor.",
                 bg=FONDO, fg=TEXTO, font=("Segoe UI", 11), justify="left", anchor="w",
                 wraplength=620).pack(fill="x")
        abrir = tk.BooleanVar(value=True)
        ver_guia = tk.BooleanVar(value=True)
        op = dict(bg=FONDO, fg=TEXTO, selectcolor=PANEL, activebackground=FONDO,
                  activeforeground=TEXTO, font=("Segoe UI", 11), anchor="w")
        tk.Checkbutton(c, text="Abrir %s ahora" % NOMBRE, variable=abrir,
                       **op).pack(fill="x", pady=(18, 0))
        tk.Checkbutton(c, text="Leer la guía de primeros pasos (cajeros, equipos, pagos)",
                       variable=ver_guia, **op).pack(fill="x")

        def terminar():
            if ver_guia.get():
                try:
                    os.startfile(os.path.join(CARPETA, GUIA))
                except Exception:
                    pass
            if abrir.get():
                try:
                    subprocess.Popen([exe], cwd=CARPETA)
                except Exception:
                    pass
            self.raiz.destroy()
        tk.Button(c, text="Terminar", width=14, bg="#10B981", fg="white", relief="flat",
                  font=("Segoe UI", 11, "bold"), command=terminar,
                  cursor="hand2").pack(side="bottom", anchor="e")

    def pantalla_error(self, e):
        self.limpiar()
        tk.Label(self.cuerpo, text="No se pudo instalar", bg=FONDO, fg="#FCA5A5",
                 font=("Segoe UI", 14, "bold"), anchor="w").pack(fill="x", pady=(40, 8))
        tk.Label(self.cuerpo, text="Cierra %s si está abierto y vuelve a intentarlo.\n\n"
                                   "Detalle: %s" % (NOMBRE, e),
                 bg=FONDO, fg=TEXTO, font=("Segoe UI", 10), justify="left", anchor="w",
                 wraplength=620).pack(fill="x")
        tk.Button(self.cuerpo, text="Cerrar", width=12, command=self.raiz.destroy,
                  relief="flat").pack(side="bottom", anchor="e")


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)      # letra nitida en pantallas HD
    except Exception:
        pass
    if "--desinstalar" in sys.argv:
        desinstalar()
        return
    raiz = tk.Tk()
    Instalador(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    main()
