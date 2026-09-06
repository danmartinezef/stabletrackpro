"""Prueba del cuadro de las horizontales: matriz, "Todos", conteo y patas seguidas."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk
import StableTrackPro as core
from datetime import datetime, timedelta

_LEJOS = datetime.now() + timedelta(hours=6)   # que ninguna carrera de prueba salga cerrada

core.init_db()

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
        "cierre": _LEJOS + timedelta(minutes=30 * i),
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
_tk_borron_y_cuenta_nueva(tk, core)


# ── Lo que se pidió después: rótulos cortos, casillas grandes, rojo y monto al pie
print()
print("=" * 62)
print("=== rotulos cortos cuando hay mas de 3 carreras ===")
root2 = tk.Tk(); root2.withdraw()
app2 = core.CajeroApp(tk.Toplevel(root2),
                      {"usuario": "CAJ001", "rol": "cajero", "cliente_id": cid, "nombre": "C"})
root2.update()
app2.hipodromo_actual = {"id": "XX", "nombre": "Hipodromo Prueba",
                         "codigo": "XX", "carreras": carreras}
app2.carrera_actual = carreras[0]
app2.monto = 1000


def _textos(w, acc=None):
    acc = acc if acc is not None else []
    for h in w.winfo_children():
        if isinstance(h, tk.Label):
            acc.append((h.cget("text"), str(h.cget("fg")), str(h.cget("font"))))
        _textos(h, acc)
    return acc


for tipo in ("Pick 3", "Pick 5"):
    app2.tipo_apuesta.set(tipo)
    app2._pick_selecciones = {}; app2._pick_firma = None
    app2._crear_vista_pick(tipo); root2.update()
    hdrs = [t for t, _f, _fo in _textos(app2.frame_caballos)
            if t.startswith("Carrera #") or (t.startswith("C") and t[1:].isdigit())]
    print(f"  {tipo}: encabezados -> {hdrs[:6]}")

print()
print("=== casillas grandes ===")
app2.tipo_apuesta.set("Pick 3")
app2._pick_selecciones = {}; app2._pick_firma = None
app2._crear_vista_pick("Pick 3"); root2.update()
cajas = [fo for t, _f, fo in _textos(app2.frame_caballos) if t in ("☐", "☑")]
print("  fuente de las casillas:", cajas[0] if cajas else "ninguna",
      f"  ({len(cajas)} casillas)")

print()
print("=== retirados en rojo y tachados ===")
rets = [(t, f, fo) for t, f, fo in _textos(app2.frame_caballos) if t == "RET"]
print("  RET ->", rets[0] if rets else "no aparece")
print("  color esperado:", core.COLOR_RETIRADO)

print()
print("=== el monto esta al pie del cuadro ===")
ents = []
def _entries(w):
    for h in w.winfo_children():
        if isinstance(h, tk.Entry):
            ents.append(h)
        _entries(h)
_entries(app2.frame_caballos)
print("  campos de monto bajo el cuadro:", len(ents))
if ents:
    app2.var_monto.set("3000"); root2.update()
    print("  al escribir 3.000 en ese campo, self.monto =", app2.monto)
    for n in (1, 2):
        app2._pick_chk[(0, n)].set(True)
    app2._pick_marcado(0)
    app2._pick_chk[(1, 1)].set(True); app2._pick_marcado(1)
    app2._pick_chk[(2, 1)].set(True); app2._pick_marcado(2)
    root2.update()
    print("  ", app2._lbl_pick_jugadas.cget("text"), "·", app2._lbl_pick_total.cget("text"),
          "  <- 2 combinaciones x $3.000 = $6.000")

print()
print("=== la tabla combinada: casillas grandes y monto propio ===")
app2.tipo_apuesta.set("Exacta")
app2._actualizar_vista_caballos("Exacta"); root2.update()
cajas2 = [fo for t, _f, fo in _textos(app2.frame_caballos) if t in ("☐", "☑")]
print("  fuente de las casillas:", cajas2[0] if cajas2 else "ninguna")
ents2 = []
_entries2 = lambda w: [(_entries2(h), ents2.append(h) if isinstance(h, tk.Entry) else None)
                       for h in w.winfo_children()]
_entries2(app2.frame_posiciones)
print("  campo de monto en la barra combinada:", len(ents2))
print("  ya no dice 'monto en panel derecho':",
      not any("panel derecho" in t for t, _f, _fo in _textos(app2.frame_posiciones)))
root2.destroy()
_tk_borron_y_cuenta_nueva(tk, core)


print()
print("=== carreras con DISTINTA cantidad de caballos ===")
print("    (Danny: la grilla no puede asumir que todas tienen los mismos; debe usar")
print("     el máximo y poner una raya donde ese caballo no corre esa carrera)")
root3 = tk.Tk(); root3.withdraw()
app3 = core.CajeroApp(tk.Toplevel(root3),
                      {"usuario": "CAJ001", "rol": "cajero", "cliente_id": cid, "nombre": "C"})
root3.update()

# C1: 5 caballos | C2: 9 caballos | C3: 7 caballos, con el #3 retirado
_tam = {1: 5, 2: 9, 3: 7}
_carreras3 = []
for _i in (1, 2, 3):
    _cabs = []
    for _n in range(1, _tam[_i] + 1):
        _c = _cab(_n, f"Caballo {_n}")
        if _i == 3 and _n == 3:
            _c["retirado"] = True
        _cabs.append(_c)
    _carreras3.append({"id": f"Y{_i}", "numero": _i, "nombre": f"Carrera {_i}",
                       "hora": "12:00", "track_codigo": "YY", "caballos": _cabs,
                       "cierre": _LEJOS + timedelta(minutes=30 * _i),
                       "tipos_disponibles": list(core.TIPOS_APUESTA)})

app3.hipodromo_actual = {"id": "YY", "nombre": "Desiguales", "codigo": "YY",
                         "carreras": _carreras3}
app3.carrera_actual = _carreras3[0]
app3.monto = 1000
app3._pick_selecciones = {}
app3._pick_firma = None
app3.tipo_apuesta.set("Pick 3")
app3._crear_vista_pick("Pick 3")
root3.update()

_t3 = [t for t, _f, _fo in _textos(app3.frame_caballos)]
_filas3 = {t for t in _t3 if t.startswith("#")}
_rayas3 = sum(1 for t in _t3 if t == "—")
_rets3 = sum(1 for t in _t3 if t == "RET")
_cajas3 = len(app3._pick_chk)
print(f"   filas: {len(_filas3)} (debe ser 9, el máximo entre 5, 9 y 7)")
print(f"   rayas donde no corre: {_rayas3} (deben ser 6: 4 de C1 + 2 de C3)")
print(f"   RET del retirado: {_rets3} (debe ser 1)")
print(f"   casillas marcables: {_cajas3} (deben ser 20: 21 menos el retirado)")
print("  ", "BIEN" if (len(_filas3) == 9 and _rayas3 == 6 and _rets3 == 1 and _cajas3 == 20)
      else "MAL")
root3.destroy()
_tk_borron_y_cuenta_nueva(tk, core)


print()
print("=== que NO se corten caballos sin forma de bajar ===")
print("    (era el bug: las filas se dibujaban fuera de pantalla y no había barra,")
print("     así que toda carrera parecía tener 5 caballos como máximo)")
root4 = tk.Tk(); root4.update()
app4 = core.CajeroApp(root4,
                      {"usuario": "CAJ001", "rol": "cajero", "cliente_id": cid, "nombre": "C"})
root4.update()


def _todos_w(w, out=None):
    out = [] if out is None else out
    for x in w.winfo_children():
        out.append(x)
        _todos_w(x, out)
    return out


_malos = []
for _n_cab in (5, 8, 12, 16, 20):
    _cs = []
    for _i in (1, 2, 3):
        _cs.append({"id": f"Z{_i}", "numero": _i, "nombre": f"Carrera {_i}",
                    "hora": "12:00", "track_codigo": "ZZ",
                    "cierre": _LEJOS + timedelta(minutes=30 * _i),
                    "caballos": [_cab(_k, f"Caballo {_k}") for _k in range(1, _n_cab + 1)],
                    "tipos_disponibles": list(core.TIPOS_APUESTA)})
    app4.hipodromo_actual = {"id": "ZZ", "nombre": "Grande", "codigo": "ZZ", "carreras": _cs}
    app4.carrera_actual = _cs[0]
    app4.monto = 1000
    app4._pick_selecciones = {}
    app4._pick_firma = None
    app4.tipo_apuesta.set("Pick 3")
    app4._crear_vista_pick("Pick 3")
    for _ in range(4):
        root4.update_idletasks(); root4.update()

    _cv = [w for w in _todos_w(app4.frame_caballos) if isinstance(w, tk.Canvas)]
    _vsb = [w for w in _todos_w(app4.frame_caballos) if isinstance(w, tk.Scrollbar)]
    _filas = [x for x in _todos_w(app4.frame_caballos)
              if isinstance(x, tk.Label) and str(x.cget("text")).startswith("#")
              and len(str(x.cget("text"))) < 4]

    def _dentro(w, cv=_cv[0] if _cv else None):
        y = w.winfo_rooty() - cv.winfo_rooty()
        return -1 <= y and y + w.winfo_height() <= cv.winfo_height() + 2

    _hay_todas = len(_filas) == _n_cab
    _visibles = sum(1 for x in _filas if _dentro(x)) if _cv else 0
    _cv[0].yview_moveto(1.0)
    for _ in range(3):
        root4.update_idletasks(); root4.update()
    _llega = _dentro(_filas[-1]) if (_cv and _filas) else False
    _barra_ok = (_visibles >= len(_filas)) or (_vsb and _vsb[0].winfo_ismapped())
    _ok = _hay_todas and _llega and _barra_ok
    if not _ok:
        _malos.append(_n_cab)
    print("   %2d caballos -> filas=%2d  se ven de una=%2d  barra=%s  se llega al último=%s  %s"
          % (_n_cab, len(_filas), _visibles,
             "sí" if (_vsb and _vsb[0].winfo_ismapped()) else "no hace falta",
             "sí" if _llega else "NO", "BIEN" if _ok else "MAL"))

print("  ", "BIEN — ningún caballo queda fuera del alcance del cajero"
      if not _malos else f"MAL en: {_malos}")
root4.destroy()
_tk_borron_y_cuenta_nueva(tk, core)

# QUE LA SALIDA DIGA LA VERDAD.
#
# Esto terminaba en 0 pasara lo que pasara. Metido en cualquier comprobacion
# automatica —el hook de pre-commit, por ejemplo— la auditoria PASABA MIENTRAS
# FALLABA. El 6 sep 2026 cinco de las siete estaban asi, y varias llevaban
# semanas reventando a mitad sin que nadie se enterara.
import sys as _sys
_sys.exit(1 if _malos else 0)
