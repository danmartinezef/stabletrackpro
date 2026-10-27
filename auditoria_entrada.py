#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""La ventana de entrada, pulsando el boton de verdad.

Danny (27 oct 2026): "cambie la contraseña en SUPERADMIN y sigue entrando con
1234 tambien, eso es un error grave". El servidor decia que esa clave no era, y
la ventana seguia y la probaba contra la copia de ESTE PC, que guardaba la de la
ultima vez. Ninguna auditoria lo vio porque ninguna pulsaba "Ingresar" con una
clave vieja: probaban las funciones sueltas.

Cada caso corre en su propio proceso (una ventana de Tk por proceso):

  · el servidor dice NO y la copia local dice SI  -> NO se entra
  · sin internet, con la clave de la ultima vez    -> SI se entra
  · el servidor dice SI                            -> SI se entra

Se corre:   python auditoria_entrada.py
"""
import os
import subprocess
import sys

_AQUI = os.path.dirname(os.path.abspath(__file__))

UN_CASO = r'''
import os, sys, tempfile
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="st_entrada_")
sys.path.insert(0, sys.argv[1]); os.chdir(tempfile.mkdtemp())
import tkinter as tk
import StableTrackPro as c

# NADA EN LA CARPETA DEL CODIGO: la base y las claves de esta prueba van a una
# carpeta temporal (antes se escribian junto a StableTrackPro.py y ensuciaban
# la base con la que se miden las pantallas).
c.DB_PATH = os.path.join(os.getcwd(), "stabletrack.db")
c._SUPERADMIN_FLAGS = os.path.join(os.getcwd(), "flags.json")
c._SUPERADMIN_FLAGS_ESPEJO = os.path.join(os.getcwd(), "flags_espejo.json")
c.init_db()
c._guardar_config({"servidor_central": "https://ejemplo.invalid"})
c._verificar_password_superadmin = lambda p: p == "clave-vieja"   # la copia de este PC
respuesta = {"no": ("rechazado", "Clave incorrecta."),
             "sin_internet": ("sin_conexion", ""),
             "si": ("ok", {"token": "t", "rol": "superadmin"})}[sys.argv[2]]
c.entrar_en_central = lambda u, p: respuesta
c.preparar_entrada_desde_central = lambda *a: None
root = tk.Tk(); root.withdraw()


def pulsar():
    w = [x for x in root.winfo_children() if isinstance(x, tk.Toplevel)][-1]
    entradas, boton = [], []

    def recorrer(x):
        for h in x.winfo_children():
            if isinstance(h, tk.Entry):
                entradas.append(h)
            try:
                if "Ingresar al sistema" in str(h.cget("text")):
                    boton.append(h)
            except Exception:
                pass
            recorrer(h)
    recorrer(w)
    entradas[0].insert(0, "SUPERADMIN")
    entradas[1].insert(0, "clave-vieja")
    boton[0]._cmd()
    root.after(800, lambda: w.winfo_exists() and w.destroy())


root.after(1200, pulsar)
u = c._pantalla_login(root)
print("ENTRO" if u else "NO_ENTRO", flush=True)
os._exit(0)
'''

CASOS = (("el servidor dice NO y la copia de este PC dice SI: no se entra", "no", "NO_ENTRO"),
         ("sin internet, con la clave de la ultima vez: se entra", "sin_internet", "ENTRO"),
         ("el servidor dice SI: se entra", "si", "ENTRO"))


def main():
    print("\nLA VENTANA DE ENTRADA, PULSANDO «INGRESAR»")
    print("=" * 62)
    fallos = 0
    for que, caso, esperado in CASOS:
        r = subprocess.run([sys.executable, "-c", UN_CASO, _AQUI, caso],
                           capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        salio = [l for l in (r.stdout or "").splitlines() if l in ("ENTRO", "NO_ENTRO")]
        ok = salio == [esperado]
        fallos += not ok
        print("   [%s]  %s%s" % ("ok" if ok else "MAL", que,
                                 "" if ok else "  -- salio %r" % (salio or (r.stderr or "")[-300:])))
    print("=" * 62)
    print("Todo bien." if not fallos else "%d MAL." % fallos)
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
