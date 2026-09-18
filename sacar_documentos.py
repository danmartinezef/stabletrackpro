# -*- coding: utf-8 -*-
"""Saca los documentos (log y cierre) para poder MIRARLOS.

Danny (18 sep 2026): "saca unos logs y cierres para verlos con los arreglos".

Los genera con los tickets DE VERDAD, sobre una COPIA de la base y sin tocar
nada: ni Telegram, ni la impresora, ni los archivos de estado. Los deja en una
carpeta y dice cuales son.

    python sacar_documentos.py
"""
import os
import shutil
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import tkinter as tk

import StableTrackPro as core

SALIDA = os.path.join(tempfile.gettempdir(), "stabletrack_documentos")
shutil.rmtree(SALIDA, ignore_errors=True)
os.makedirs(SALIDA, exist_ok=True)

_corral = os.path.join(tempfile.gettempdir(), "st_docs_corral")
shutil.rmtree(_corral, ignore_errors=True)
os.makedirs(_corral, exist_ok=True)
_real = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if not os.path.exists(_real):
    _real = core.DB_PATH
shutil.copy(_real, os.path.join(_corral, "stabletrack.db"))
core.DB_PATH = os.path.join(_corral, "stabletrack.db")
core._DIR = _corral
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
core.CajeroApp._enviar_a_impresora = lambda self, texto: None
os.startfile = lambda *a, **k: None          # que no abra visores


def main():
    raiz = tk.Tk()
    raiz.withdraw()
    tk.Misc.grab_set = lambda self: None
    tk.Misc.wait_window = lambda self, w=None: None
    from tkinter import messagebox as _mb, filedialog as _fd
    for _n in ("showinfo", "showwarning", "showerror"):
        setattr(_mb, _n, lambda *a, **k: "ok")
    for _n in ("askyesno", "askokcancel"):
        setattr(_mb, _n, lambda *a, **k: True)

    destino = [""]
    _fd.asksaveasfilename = lambda *a, **k: destino[0]

    hips, _est = core._cargar_cartelera()
    core.HIPODROMOS = hips or []
    cli = (core.listar_clientes() or [{}])[0]
    usuario = {"rol": "cajero", "cliente_id": cli.get("id", 1), "usuario": "CAJ001",
               "login": "CAJ001", "nombre": "Cajero", "caja_num": 1, "local_id": 1, "id": 1}
    ven = tk.Toplevel(raiz)
    ven.geometry("1600x900+0+0")
    app = core.CajeroApp(ven, usuario=dict(usuario))
    for _ in range(4):
        raiz.update(); raiz.update_idletasks()

    print("tickets del cliente:", len(app.tickets))
    hechos = []
    for nombre, metodo in (("log_de_tickets.pdf", "_exportar_log_pdf"),
                           ("cierre_de_caja.pdf", "_exportar_cierre_caja_pdf")):
        destino[0] = os.path.join(SALIDA, nombre)
        fn = getattr(app, metodo, None)
        if fn is None:
            print("  %-22s NO EXISTE ese boton" % nombre)
            continue
        try:
            fn()
            for _ in range(4):
                raiz.update(); raiz.update_idletasks()
            if os.path.exists(destino[0]):
                hechos.append(destino[0])
                print("  %-22s %6.0f KB" % (nombre, os.path.getsize(destino[0]) / 1024))
            else:
                print("  %-22s no se escribio (¿no habia tickets?)" % nombre)
        except Exception as e:
            print("  %-22s ERROR %s: %s" % (nombre, type(e).__name__, str(e)[:60]))

    print()
    print("carpeta:", SALIDA)
    return hechos


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
    os._exit(0)
