"""Prueba del cuadro de las horizontales: matriz, "Todos", conteo y patas seguidas."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk
import StableTrackPro as core

core.init_db()
root = tk.Tk(); root.withdraw()
cid = core.listar_clientes()[0]["id"]
app = core.CajeroApp(tk.Toplevel(root),
                     {"usuario": "CAJ001", "rol": "cajero", "cliente_id": cid, "nombre": "C"})
root.update()


def _cab(n, nombre):
    return {"num": n, "nombre": nombre, "odds": 5.0, "retirado": False}


# Hipódromo de prueba con 8 carreras seguidas.
carreras = []
for i in range(1, 9):
    carreras.append({
        "id": f"X{i}", "numero": i, "nombre": f"Carrera {i}", "hora": "12:00",
        "track_codigo": "XX",
        "caballos": [_cab(n, f"Caballo {n}") for n in range(1, 10)],
        "tipos_disponibles": list(core.TIPOS_APUESTA),
    })
# En la carrera 2, el #9 va retirado y no existe el #8: para ver los huecos.
carreras[1]["caballos"] = [c for c in carreras[1]["caballos"] if c["num"] != 8]
for c in carreras[1]["caballos"]:
    if c["num"] == 9:
        c["retirado"] = True

app.hipodromo_actual = {"id": "XX", "nombre": "Hipodromo Prueba",
                        "codigo": "XX", "carreras": carreras}
app.carrera_actual = carreras[0]
app.monto = 1000
app._pick_selecciones = {}
app._pick_firma = None

print("=== PICK 3 desde la carrera #1 ===")
app.tipo_apuesta.set("Pick 3")
app._crear_vista_pick("Pick 3")
root.update()

patas = [app._pick_selecciones[s]["carrera"]["numero"] for s in sorted(app._pick_selecciones)]
print("  patas:", patas, "  <- deben ser seguidas")
print("  casillas dibujadas:", len(app._pick_chk))
print("  columnas con 'Todos':", sorted(app._pick_todos))

print()
print("=== el ejemplo de Danny: C1={1,2}  C2={3,4,5}  C3={6} ===")
for num in (1, 2):
    app._pick_chk[(0, num)].set(True)
app._pick_marcado(0)
for num in (3, 4, 5):
    app._pick_chk[(1, num)].set(True)
app._pick_marcado(1)
app._pick_chk[(2, 6)].set(True)
app._pick_marcado(2)
root.update()
print("  ", app._lbl_pick_jugadas.cget("text"), "  <- Jugadas: 6 combinaciones")
print("  ", app._lbl_pick_total.cget("text"), "  <- Total: $6.000")

print()
print("=== si sube el monto a 2.000, el total se recalcula solo ===")
app.monto = 2000
app._pick_actualizar_pie(); root.update()
print("  ", app._lbl_pick_total.cget("text"), "  <- Total: $12.000")
app.monto = 1000

print()
print("=== la casilla 'Todos' de la carrera 2 ===")
app._pick_todos[1].set(True)
app._pick_marcar_todos(1); root.update()
n2 = len(app._pick_selecciones[1]["caballos"])
print(f"  al marcarla quedan {n2} caballos en C2 (son 9, menos el #8 que no corre "
      f"y el #9 retirado = 7)")
print("  ", app._lbl_pick_jugadas.cget("text"), "  <- 2 x 7 x 1 = 14")

print()
print("=== desmarcar UNO apaga 'Todos' sola ===")
app._pick_chk[(1, 3)].set(False)
app._pick_marcado(1); root.update()
print("   'Todos' de C2 quedo en:", app._pick_todos[1].get(), "  <- debe ser False")

print()
print("=== marcarlos todos a mano la vuelve a encender ===")
app._pick_chk[(1, 3)].set(True)
app._pick_marcado(1); root.update()
print("   'Todos' de C2 quedo en:", app._pick_todos[1].get(), "  <- debe ser True")

print()
print("=== cambiar de pestana limpia el cuadro ===")
app.tipo_apuesta.set("Pick 4")
app._crear_vista_pick("Pick 4")
root.update()
marcados = sum(1 for v in app._pick_chk.values() if v.get())
patas4 = [app._pick_selecciones[s]["carrera"]["numero"] for s in sorted(app._pick_selecciones)]
print("  patas de Pick 4:", patas4)
print("  casillas marcadas:", marcados, "  <- debe ser 0")
print("  ", app._lbl_pick_jugadas.cget("text"), "  <- Jugadas: 0")

print()
print("=== no alcanzan las carreras: se avisa ===")
app.carrera_actual = carreras[6]      # carrera #7, solo quedan 2
app._pick_selecciones = {}; app._pick_firma = None
app._crear_vista_pick("Pick 4")
root.update()
txt = ""
def rec(w):
    global txt
    for h in w.winfo_children():
        if isinstance(h, tk.Label) and h.cget("text"):
            txt += h.cget("text") + " | "
        rec(h)
rec(app.frame_caballos)
print("  dice:", txt[:160])

print()
print("=== la validacion de emitir ===")
app.carrera_actual = carreras[0]
app.tipo_apuesta.set("Pick 3")
app._pick_selecciones = {}; app._pick_firma = None
app._crear_vista_pick("Pick 3"); root.update()
print("  sin marcar nada ->", app._validar_apuesta())
app._pick_chk[(0, 1)].set(True); app._pick_marcado(0)
app._pick_chk[(1, 1)].set(True); app._pick_marcado(1)
print("  con 2 de 3 patas ->", app._validar_apuesta())
app._pick_chk[(2, 1)].set(True); app._pick_marcado(2)
print("  con las 3 patas  ->", app._validar_apuesta(), " (None = se puede emitir)")

root.destroy()
