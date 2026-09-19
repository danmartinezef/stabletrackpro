# -*- coding: utf-8 -*-
"""LA VENTA, RECORRIDA POR LA PANTALLA: pista → carrera → tipo → caballos → monto → emitir.

Danny (16 sep 2026): "yo ya he comprobado que eso funciona bien lo de elegir la
pista, carrera, tipo, caballo, monto y emitir, pero si tu tambien puedes
probarlo, mejor".

POR QUE FALTABA, habiendo ya dos auditorias que se le acercan
  · `auditoria_botones` PULSA cada boton, pero sueltos: comprueba que ninguno
    revienta, no que de la venta salga un ticket.
  · `auditoria_extremo_a_extremo` vende, pero llamando a `save_ticket` por
    debajo. Si la PANTALLA dejara de pasar bien los caballos o el monto, esa
    prueba seguiria en verde con el ticket mal.

Esta recorre el camino ENTERO por donde lo hace una persona, tocando los mismos
cuadros y casillas: escribe el numero del caballo y pulsa Enter, marca los
puestos de la exotica, escribe el monto, pulsa EMITIR, y confirma en la ventana
que sale. Despues va a la base a ver que el ticket quedo con lo que se eligio, y
al papel a ver que dice lo mismo.

Y COMPROBAR QUE SE NIEGUE, que es la otra mitad
Una venta que sale siempre no esta bien: esta mal. Se le piden cinco cosas que
NO debe dejar hacer —sin caballo, por debajo del minimo, una exotica a medias,
un caballo retirado, una carrera ya corrida— y se exige que las rechace.

Sobre una COPIA de la base, con el estado y la carpeta de tickets desviados a
una carpeta temporal, sin mandar un solo mensaje y sin tocar la impresora.

    python auditoria_venta_pantalla.py
"""
import json
import os
import shutil
import sqlite3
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

# ── El corral: nada de esto puede salir de aca ───────────────────────────────
#
# Copiar la base NO ALCANZA, y esto ya costo caro una vez: el 6 sep 2026 una
# auditoria de botones suspendio Kentucky Downs carrera 8 EN EL SISTEMA REAL,
# porque las suspensiones no viven en la base sino en archivos JSON al lado del
# programa. Aca se desvia todo: los JSON de estado, la carpeta Tickets (via
# `_DIR`, que es de donde cuelga) y los avisos.
_corral = os.path.join(tempfile.gettempdir(), "st_venta_pantalla")
shutil.rmtree(_corral, ignore_errors=True)
os.makedirs(_corral, exist_ok=True)   # una corrida anterior colgada no puede impedir la siguiente

_real = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if not os.path.exists(_real):
    _real = core.DB_PATH
_db = os.path.join(_corral, "stabletrack.db")
shutil.copy(_real, _db)
core.DB_PATH = _db
core._DIR = _corral          # la carpeta Tickets/ del papel guardado
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
for _n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH", "_CIERRES_MANUALES_PATH",
           "_AVISADOS_PATH", "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH",
           "STAKE_FUTURAS_PATH", "STAKE_MUESTRA_PATH", "STAKE_ESPERA_PATH",
           "_STAKE_ARCHIVO", "_STAKE_LATIDO_PATH", "RESPALDO_DIR"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))
for _n in ("_avisado_suspendida", "_avisado_hipodromo"):
    _o = getattr(core, _n, None)
    if _o is not None and hasattr(_o, "_cache"):
        _o._cache, _o._mtime = {}, None

# LA IMPRESORA, NI TOCARLA. `_enviar_a_impresora` habla con el spooler de
# Windows y rastrea el USB; aca solo se guarda el papel para poder leerlo.
PAPELES = []
core.CajeroApp._enviar_a_impresora = lambda self, texto: PAPELES.append(texto)

# LOS AVISOS, APUNTADOS AL VUELO.
#
# El cartel de la pantalla se borra solo a los 3 segundos, asi que leerlo despues
# da vacio: la comprobacion del caballo retirado pasaba o fallaba segun lo que
# hubiera tardado el paso anterior. Una prueba que cambia de resultado sin que
# cambie el programa es peor que no tenerla. Aca se anota cada aviso cuando se
# muestra, y ademas se sigue mostrando igual que siempre.
AVISOS = []
_aviso_real = core.CajeroApp._mostrar_aviso


def _aviso_apuntado(self, texto):
    AVISOS.append(texto)
    return _aviso_real(self, texto)


core.CajeroApp._mostrar_aviso = _aviso_apuntado
# Y que la emision no dependa de tener impresora conectada: lo que se prueba es
# la venta, y que sin impresora no se emite ya lo cubre `auditoria_botones`.
core.EXIGIR_IMPRESORA = False
core.impresora_disponible = lambda: (True, "prueba")

fallos = []


def ok(cond, que, detalle=""):
    print(("  OK    " if cond else "  FALLA ") + que + (("  — " + detalle) if detalle else ""))
    if not cond:
        fallos.append(que)
    return bool(cond)


def carrera_falsa(numero, caballos=8, minutos=30, retirado=False):
    """Una carrera con la forma exacta que tiene una de verdad.

    `minutos` negativo = ya corrio (queda 'finished' y no se puede vender).
    """
    cierre = core.datetime.now() + core.timedelta(minutes=minutos)
    cabs = [{"num": i, "nombre": "Caballo %d" % i, "odds": 1.0 + i,
             "odds_str": "%d/1" % i, "retirado": False}
            for i in range(1, caballos + 1)]
    if retirado:
        cabs.append({"num": 99, "nombre": "Retirado", "odds": 0,
                     "odds_str": "SCR", "retirado": True})
    return {"id": 91000 + numero, "numero": numero, "nombre": "Prueba",
            "hora": cierre.strftime("%I:%M %p").lstrip("0"),
            "cierre": cierre, "distancia": "6f",
            "track_codigo": "ZZV", "tipos_disponibles": list(core.TIPOS_APUESTA),
            "caballos": cabs}


def carrera_num(hip, numero):
    """La carrera por su NUMERO, no por su sitio en la lista.

    La pantalla ORDENA las carreras por hora en la misma lista (lo dice en el log:
    "tras ordenar por hora los numeros quedan [9, 1, 2...]"), asi que
    `carreras[0]` deja de ser la #1 en cuanto se dibuja. Buscandola por numero da
    igual como quede ordenada.
    """
    return next(c for c in hip["carreras"] if c["numero"] == numero)


def respirar(raiz, n=2):
    for _ in range(n):
        try:
            raiz.update(); raiz.update_idletasks()
        except Exception:
            return


def boton_confirmar(modal):
    """El boton CONFIRMAR de la ventana de confirmacion, buscado como lo ve el ojo:
    por lo que dice. Es un Canvas dibujado (RoundedButton), no un tk.Button."""
    pila = list(modal.winfo_children())
    while pila:
        w = pila.pop()
        pila.extend(w.winfo_children())
        if isinstance(w, core.RoundedButton) and "CONFIRMAR" in str(getattr(w, "_text", "")):
            return w
    return None


def emitir_por_pantalla(app, raiz):
    """Pulsa EMITIR y confirma en la ventana, como el cajero. Devuelve el motivo
    del rechazo, o None si el ticket salio."""
    del AVISOS[:]
    app._emitir_directo()
    respirar(raiz)
    modal = getattr(app, "_ventana_confirmar", None)
    if modal is None or not modal.winfo_exists():
        return (AVISOS[-1] if AVISOS else "") or "no se abrio la ventana de confirmar"
    btn = boton_confirmar(modal)
    if btn is None:
        return "la ventana de confirmar no tiene boton CONFIRMAR"
    btn._click()
    respirar(raiz, 3)
    return None


def main():
    raiz = tk.Tk()
    raiz.withdraw()
    # Nada puede quedarse esperando un clic humano.
    tk.Misc.grab_set = lambda self: None
    tk.Misc.wait_window = lambda self, w=None: None
    # NADA PUEDE QUEDARSE ESPERANDO A UNA PERSONA. Aqui solo se silenciaban los
    # avisos; faltaban los cuadros de PREGUNTA y el de GUARDAR ARCHIVO. Al probar
    # el PDF del cierre, el programa abrio el "guardar como" de Windows y la
    # auditoria se quedo ahi parada — diez minutos sin escribir una linea.
    from tkinter import messagebox as _mb, simpledialog as _sd, filedialog as _fd
    for _n in ("showinfo", "showwarning", "showerror"):
        setattr(_mb, _n, lambda *a, **k: "ok")
    for _n in ("askyesno", "askokcancel", "askretrycancel"):
        setattr(_mb, _n, lambda *a, **k: True)     # que SI confirme: se prueba el camino largo
    _mb.askquestion = lambda *a, **k: "yes"
    for _n in ("askstring", "askinteger", "askfloat"):
        setattr(_sd, _n, lambda *a, **k: None)
    # El "guardar como" contesta con una ruta DENTRO del corral, para que el PDF
    # se escriba de verdad y se pueda comprobar que existe.
    # OJO CON EL NOMBRE: mas abajo se usa `_guardados` para la lista de .txt, y
    # cuando este contador se llamaba igual, la funcion de "guardar como" acababa
    # sumandole 1 a un nombre de archivo — y el PDF parecia reventar cuando el
    # que estaba mal era esto.
    _n_guardado = [0]

    def _donde_guardar(*a, **k):
        # NOMBRE DISTINTO EN CADA CORRIDA. Al terminar de escribirlo, el programa
        # ABRE el PDF, y el visor se queda con el archivo: la corrida siguiente no
        # podia sobrescribirlo y salia "Permission denied" como si el PDF
        # estuviera roto. Con la hora en el nombre no se pisan nunca.
        _n_guardado[0] += 1
        return os.path.join(_corral, "salida_%s_%d.pdf"
                            % (time.strftime("%H%M%S"), _n_guardado[0]))

    # Y QUE NO ABRA NADA. Estas pruebas corren solas y de noche: abrir un visor de
    # PDF por cada archivo dejaria la pantalla llena de ventanas.
    _abrir_real = getattr(os, "startfile", None)
    if _abrir_real is not None:
        os.startfile = lambda *a, **k: None

    _fd.asksaveasfilename = _donde_guardar
    _fd.askopenfilename = lambda *a, **k: ""
    _fd.askdirectory = lambda *a, **k: _corral

    # LA JORNADA DE VERDAD, UNA SOLA VEZ Y ANTES DE NADA. Se guarda para la
    # ultima parte; de aqui en adelante la pantalla trabaja con la pista de
    # prueba.
    try:
        _hips_reales, _est_real = core._cargar_cartelera()
    except Exception as e:
        _hips_reales, _est_real = [], repr(e)

    hip = {"id": "ZZV", "codigo": "ZZV", "nombre": "Pista de Pantalla",
           "carreras": [carrera_falsa(n) for n in range(1, 9)]}
    hip["carreras"][0]["caballos"].append(
        {"num": 99, "nombre": "Retirado", "odds": 0, "odds_str": "SCR", "retirado": True})
    hip["carreras"].append(carrera_falsa(9, minutos=-40))    # ya corrio
    core.HIPODROMOS = [hip]
    # Y QUE LA RECARGA DE FONDO NO PISE LA PRUEBA.
    #
    # El Cajero recarga la cartelera solo, en un hilo, cada pocos segundos
    # (`_refrescar_pistas_nuevas` y la recarga del arranque). Con la jornada de
    # verdad entrando en medio, la seleccion se limpiaba a mitad de camino y la
    # prueba fallaba una vuelta si y otra no — sin que el programa hubiera
    # cambiado en nada, que es la peor clase de prueba que hay.
    #
    # No se apaga la recarga: se le da SIEMPRE la pista de prueba, asi que la
    # pantalla sigue repintandose igual que en la realidad, pero con datos
    # quietos. La jornada real ya quedo guardada arriba para el final.
    core._cargar_cartelera = lambda *a, **k: ([hip], "green")

    cli = (core.listar_clientes() or [{}])[0]
    cid = cli.get("id", 1)
    usuario = {"rol": "cajero", "cliente_id": cid, "usuario": "CAJ001", "login": "CAJ001",
               "nombre": "Cajero", "caja_num": 1, "local_id": 1, "id": 1}

    # EL MONTO, DENTRO DE LOS LIMITES DE ESTE NEGOCIO. Si el dueño puso un tope
    # por ticket mas bajo, un rechazo legitimo saldria como fallo de la venta.
    MONTO = 5000
    _lim = core.limite_apuesta(cid, None)
    if _lim and _lim < MONTO:
        MONTO = max(core.MONTO_MINIMO, int(_lim))

    ven = tk.Toplevel(raiz)
    ven.geometry("1600x900+0+0")
    app = core.CajeroApp(ven, usuario=dict(usuario))
    respirar(raiz, 3)

    con = sqlite3.connect(_db, timeout=20)
    con.row_factory = sqlite3.Row

    print("=" * 78)
    print("  LA VENTA, PASO A PASO POR LA PANTALLA")
    print("  base: copia en %s" % _corral)
    print("  monto de cada apuesta: %s" % core.formato_monto(MONTO))
    print("=" * 78)

    # ── 1 y 2: la pista y la carrera ─────────────────────────────────────────
    app._seleccionar_hipodromo(hip)
    respirar(raiz)
    ok(app.hipodromo_actual is hip, "1. se elige la pista", hip["nombre"])
    app._seleccionar_carrera(carrera_num(hip, 1))
    respirar(raiz)
    ok(app.carrera_actual is carrera_num(hip, 1), "2. se elige la carrera", "#1")

    antes_n = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    antes_sesion = app.total_sesion
    vendidos = []

    # ── 3 a 6: tipo, caballos, monto, emitir ─────────────────────────────────
    for tipo in core.TIPOS_APUESTA:
        print()
        print("  ── %s ──" % tipo)
        n_papeles = len(PAPELES)
        try:
            app._seleccionar_carrera(carrera_num(hip, 1))
            respirar(raiz)
            app._seleccionar_tipo(tipo)
            respirar(raiz)
            if not ok(app.tipo_apuesta.get() == tipo, "3. queda elegido el tipo %s" % tipo):
                continue

            # ── 4. los caballos, por donde los marca el cajero ───────────────
            esperados = []
            if tipo in core.TIPOS_PICK:
                # Casilla por casilla, una por pata.
                for slot in range(core.PICK_CARRERAS[tipo]):
                    v = app._pick_chk.get((slot, 1))
                    if v is None:
                        raise RuntimeError("no hay casilla del caballo 1 en la pata %d" % (slot + 1))
                    v.set(True)
                    app._pick_marcado(slot)
                esperados = [1] * core.PICK_CARRERAS[tipo]
                respirar(raiz)
                ok(len(app._pick_selecciones) == core.PICK_CARRERAS[tipo]
                   and all(s.get("caballos") for s in app._pick_selecciones.values()),
                   "4. quedan marcadas las %d patas" % core.PICK_CARRERAS[tipo])
            elif tipo in core.TIPOS_COMBINADOS:
                # El caballo N al puesto N: 1ro el 1, 2do el 2, 3ro el 3...
                req = core.CABALLOS_REQUERIDOS[tipo]
                for pos in range(1, req + 1):
                    v = app._chk_vars.get((pos, pos))
                    if v is None:
                        raise RuntimeError("no hay casilla (caballo %d, puesto %d)" % (pos, pos))
                    v.set(1)
                    app._on_chk_pos(pos, pos, v)
                esperados = list(range(1, req + 1))
                respirar(raiz)
                ok(all(app._caballos_por_puesto.get(p) for p in range(1, req + 1)),
                   "4. quedan marcados los %d puestos" % req)
            else:
                # Se escribe el numero y se pulsa Enter, que es como se hace.
                app.var_num_caballo.set("3")
                app._confirmar_num_caballo()
                esperados = [3]
                respirar(raiz)
                ok([c["num"] for c in app.caballos_seleccionados] == [3],
                   "4. queda marcado el caballo escrito", "#3")

            # ── 5. el monto ──────────────────────────────────────────────────
            app.var_monto.set(str(MONTO))
            respirar(raiz)
            if not ok(app.monto == MONTO, "5. el monto escrito llega a la apuesta",
                      "%s" % core.formato_monto(app.monto)):
                continue

            # ── 6. emitir y confirmar ────────────────────────────────────────
            motivo = emitir_por_pantalla(app, raiz)
            if not ok(motivo is None, "6. se emite el ticket", motivo or ""):
                continue
            tk_emitido = app.tickets[-1]
            vendidos.append((tipo, tk_emitido, esperados))
            ok(len(PAPELES) == n_papeles + 1, "7. sale el papel por la impresora")
        except Exception as e:
            ok(False, "la venta de %s se rompe" % tipo, "%s: %s" % (type(e).__name__, str(e)[:60]))

    # ── LO QUE QUEDO EN LA BASE ES LO QUE SE ELIGIO ──────────────────────────
    print()
    print("=" * 78)
    print("  LO QUE QUEDO GUARDADO")
    print("=" * 78)
    ahora_n = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    ok(ahora_n == antes_n + len(vendidos), "un ticket por venta, ni uno de mas",
       "%d nuevos para %d ventas" % (ahora_n - antes_n, len(vendidos)))
    ok(len(vendidos) == len(core.TIPOS_APUESTA),
       "se vendio UNA apuesta de CADA tipo (%d)" % len(core.TIPOS_APUESTA),
       "salieron %d" % len(vendidos))

    for tipo, t, esperados in vendidos:
        r = con.execute("SELECT * FROM tickets WHERE codigo=?", (t["codigo"],)).fetchone()
        if not ok(r is not None, "%-13s esta en la base" % tipo, t["codigo"]):
            continue
        nums = [c.get("num") for c in json.loads(r["caballos"] or "[]")]
        # No hay columna `jugadas`: el ticket guarda el monto y el total,
        # y las jugadas son lo que hay entre uno y otro.
        jug = int(round((r["total_apuesta"] or 0) / (r["monto"] or 1))) or 1
        print("     %-13s %-13s caballos %-14s %s x %d = %s"
              % (r["codigo"], r["tipo"], "-".join(str(n) for n in nums),
                 core.formato_monto(r["monto"]), jug,
                 core.formato_monto(r["total_apuesta"])))
        ok(r["tipo"] == tipo, "%-13s guarda el tipo" % tipo)
        ok(r["monto"] == MONTO, "%-13s guarda el monto escrito" % tipo, str(r["monto"]))
        ok(r["hipodromo"] == hip["nombre"], "%-13s guarda la pista elegida" % tipo)
        # En un Pick va UN caballo por pata, asi que el mismo numero puede
        # repetirse: [1, 1, 1] son tres caballos de tres carreras distintas, no
        # el mismo tres veces.
        ok(nums == esperados, "%-13s guarda los caballos marcados" % tipo,
           "esperado %s, guardado %s" % (esperados, nums))
        ok(r["total_apuesta"] == r["monto"] * jug,
           "%-13s el total es monto x jugadas" % tipo)
        ok(r["db_carrera_id"], "%-13s queda enlazado a la carrera de la base" % tipo)
        ok(r["resultado"] == "pendiente" and not r["cobrado"] and not r["anulado"],
           "%-13s nace pendiente, sin cobrar y sin anular" % tipo)
        ok((r["caja_id"], r["cliente_id"]) == (app.caja_id, app.cliente_id),
           "%-13s queda a nombre de la caja que vendio" % tipo)

    # El papel: lo unico que se lleva el apostador.
    print()
    papel = PAPELES[0] if PAPELES else ""
    ok(vendidos and vendidos[0][1]["codigo"] in papel,
       "el papel lleva el codigo del ticket")
    ok(core.formato_monto(MONTO) in papel, "el papel lleva el monto")
    ok("PIN" in papel, "el papel lleva el PIN (es con lo que se cobra)")
    _txts = os.path.join(_corral, "Tickets")
    _guardados = os.listdir(_txts) if os.path.isdir(_txts) else []
    ok(len(_guardados) == len(vendidos), "queda una copia .txt de cada ticket",
       "%d archivos" % len(_guardados))
    if _guardados:
        with open(os.path.join(_txts, _guardados[0]), encoding="utf-8") as f:
            _copia = f.read()
        ok("PIN" not in _copia.upper(),
           "la copia .txt NO lleva el PIN (el cajero no debe verlo)")

    # La caja: la plata de la sesion tiene que haber subido lo que se vendio.
    esperado_sesion = antes_sesion + sum(t["total_apuesta"] for _x, t, _e in vendidos)
    ok(app.total_sesion == esperado_sesion, "la sesion suma lo vendido",
       core.formato_monto(app.total_sesion))

    # Y la pantalla queda limpia para la venta siguiente.
    ok(not app.caballos_seleccionados and app.var_monto.get() == "",
       "despues de emitir, la pantalla queda en blanco")

    # ── LA EXOTICA EN CAJA: donde el monto se multiplica ─────────────────────
    print()
    print("=" * 78)
    print("  UNA EXACTA EN CAJA CON 3 CABALLOS = 6 JUGADAS")
    print("=" * 78)
    try:
        app._seleccionar_carrera(carrera_num(hip, 1))
        app._seleccionar_tipo("Exacta")
        respirar(raiz)
        for num in (1, 2, 3):
            v = app._chk_vars.get((num, "box"))
            v.set(1)
            app._on_chk_box(num, v)
        app.var_monto.set(str(MONTO))
        respirar(raiz)
        ok(app._calcular_jugadas() == 6, "la pantalla cuenta 6 jugadas",
           str(app._calcular_jugadas()))
        motivo = emitir_por_pantalla(app, raiz)
        if ok(motivo is None, "se emite la exacta en caja", motivo or ""):
            r = con.execute("SELECT * FROM tickets WHERE codigo=?",
                            (app.tickets[-1]["codigo"],)).fetchone()
            _jug = int(round(r["total_apuesta"] / r["monto"]))
            ok(_jug == 6, "el ticket cobra 6 jugadas", str(_jug))
            ok(r["total_apuesta"] == MONTO * 6, "el total es el monto x 6",
               core.formato_monto(r["total_apuesta"]))
            cpp = json.loads(r["caballos_por_puesto"] or "{}")
            ok(sorted(cpp.get("box", [])) == [1, 2, 3],
               "el ticket guarda los 3 caballos de la caja", str(cpp.get("box")))
    except Exception as e:
        ok(False, "la exacta en caja se rompe", "%s: %s" % (type(e).__name__, str(e)[:60]))

    # ── Y QUE SE NIEGUE CUANDO DEBE ──────────────────────────────────────────
    print()
    print("=" * 78)
    print("  LO QUE NO DEBE DEJAR VENDER")
    print("=" * 78)
    n_antes = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]

    app._seleccionar_carrera(carrera_num(hip, 1))
    app._seleccionar_tipo("Ganador")
    app.var_monto.set(str(MONTO))
    respirar(raiz)
    ok(emitir_por_pantalla(app, raiz) is not None, "sin caballo, NO emite")

    app._seleccionar_tipo("Ganador")
    app.var_num_caballo.set("3")
    app._confirmar_num_caballo()
    app.var_monto.set(str(core.MONTO_MINIMO - 1))
    respirar(raiz)
    ok(emitir_por_pantalla(app, raiz) is not None,
       "por debajo del minimo (%s), NO emite" % core.formato_monto(core.MONTO_MINIMO))

    app._seleccionar_tipo("Trifecta")
    v = app._chk_vars.get((1, 1))
    v.set(1); app._on_chk_pos(1, 1, v)
    app.var_monto.set(str(MONTO))
    respirar(raiz)
    ok(emitir_por_pantalla(app, raiz) is not None,
       "una trifecta con un solo puesto marcado, NO emite")

    # LO QUE HAY QUE EXIGIR ES QUE NO LO MARQUE, NO QUE LA LISTA QUEDE VACIA.
    #
    # Estas dos comprobaciones pedian `not caballos_seleccionados`, y eso fallaba
    # una vez de cada tantas sin que el programa hubiera cambiado: al venir de
    # una exotica queda marcado el caballo 1 en `_caballos_por_puesto`, y
    # cualquier repintado que sincronice las dos listas lo devuelve a
    # `caballos_seleccionados`. La lista no estaba vacia por eso, no porque el
    # #99 se hubiera colado.
    #
    # Y ademas es lo correcto: escribir un numero que no vale NO tiene por que
    # borrarte lo que ya tenias marcado. Lo que no puede pasar es que ese numero
    # entre. Eso es lo que se comprueba ahora, y es estable.
    # SE COMPRUEBA EL MONTAJE ANTES DE JUZGAR AL PROGRAMA.
    #
    # Esta comprobacion fallaba de vez en cuando y las dos veces que la mire, el
    # programa estaba haciendo lo correcto. El fallo era del montaje: el caballo
    # retirado se le pone a la carrera 1, y si en ese momento la pantalla estaba
    # parada en otra carrera —la lista se reordena sola por hora— el #99 no
    # existia ahi, asi que el aviso era "no existe" en vez de "esta RETIRADO" y
    # la prueba acusaba al programa de algo que no hizo.
    #
    # Una prueba que acusa en falso es peor que no tenerla. Ahora se asegura la
    # carrera, se comprueba que el retirado ESTE, y si no esta lo dice como lo
    # que es: un fallo de la prueba, no del programa.
    app._seleccionar_carrera(carrera_num(hip, 1))
    app._seleccionar_tipo("Ganador")
    respirar(raiz)
    # Y SE VUELVE A MARCAR JUSTO ANTES, porque el programa lo des-retira.
    #
    # El Cajero sincroniza los retiros con la base: si la carrera no dice en la
    # base que ese caballo esta retirado, le quita la marca (se ve en el log:
    # "[SCRATCH_DB] ... caballo #99 Retirado: API=True -> DB=False"). Eso esta
    # bien —manda la base, no una marca suelta en memoria— pero esta carrera es
    # de mentira y no tiene fila alli. De ahi venia la inestabilidad: segun lo
    # que hubiera tardado el paso anterior, la sincronizacion habia corrido o no.
    #
    # Se marca aqui, al lado de lo que se va a probar, que es donde tiene que
    # estar la condicion de una prueba.
    _cab99 = next((c for c in (app.carrera_actual or {}).get("caballos", [])
                   if c.get("num") == 99), None)
    if _cab99 is not None:
        _cab99["retirado"] = True
    if not ok(_cab99 is not None and _cab99.get("retirado"),
              "el montaje pone un caballo retirado en la carrera",
              "carrera=%s" % (app.carrera_actual or {}).get("numero")):
        pass
    else:
        del AVISOS[:]
        app.var_num_caballo.set("99")
        app._confirmar_num_caballo()
        ok(99 not in [c.get("num") for c in app.caballos_seleccionados]
           and any("RETIRADO" in a.upper() for a in AVISOS),
           "un caballo RETIRADO no se puede marcar", (AVISOS[-1] if AVISOS else "")[:40])
    respirar(raiz)

    del AVISOS[:]
    app.var_num_caballo.set("77")
    app._confirmar_num_caballo()
    ok(77 not in [c.get("num") for c in app.caballos_seleccionados]
       and any("no existe" in a for a in AVISOS),
       "un caballo que no existe no se puede marcar", (AVISOS[-1] if AVISOS else "")[:40])
    respirar(raiz)

    # La carrera 9 ya corrio: no se vende ni con todo lo demas bien.
    app._seleccionar_carrera(carrera_num(hip, 9))
    respirar(raiz)
    ok(core.estado_carrera(carrera_num(hip, 9)) == "finished",
       "la carrera vieja esta cerrada")
    app._seleccionar_tipo("Ganador")
    app.var_num_caballo.set("3")
    app._confirmar_num_caballo()
    app.var_monto.set(str(MONTO))
    respirar(raiz)
    ok(emitir_por_pantalla(app, raiz) is not None, "una carrera ya corrida, NO emite")

    n_desp = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    ok(n_desp == n_antes, "ninguno de los rechazos dejo un ticket en la base",
       "%d de mas" % (n_desp - n_antes))

    # ── Y AHORA CON LA JORNADA DE VERDAD ─────────────────────────────────────
    #
    # Todo lo de arriba corre sobre una pista inventada, que es lo que permite
    # probar los once tipos cualquier dia y a cualquier hora. Pero una pista
    # inventada no demuestra que la cartelera REAL llegue bien a la pantalla, asi
    # que si hay una carrera abierta ahora mismo, se le vende una.
    print()
    print("=" * 78)
    print("  UNA VENTA SOBRE LA JORNADA REAL")
    print("=" * 78)
    _hips, _est = _hips_reales, _est_real
    core._cargar_cartelera = lambda *a, **k: (_hips, _est)
    elegido = None
    for h in (_hips or []):
        for c in h.get("carreras", []):
            if (core.estado_carrera(c) == "open"
                    and not core.carrera_cerrada_para_local(c, 1)
                    and [x for x in c.get("caballos", []) if not x.get("retirado")]):
                elegido = (h, c)
                break
        if elegido:
            break
    if not elegido:
        # NO ES UN FALLO Y TAMPOCO SE CALLA: de noche no hay nada abierto.
        print("  No hay ninguna carrera abierta ahora mismo (%s, %d pistas):"
              % (_est, len(_hips or [])))
        print("  esta parte no se pudo probar. Lo de arriba si corrio entero.")
    else:
        h, c = elegido
        core.HIPODROMOS = _hips
        cab = next(x for x in c["caballos"] if not x.get("retirado"))
        app._seleccionar_hipodromo(h)
        app._seleccionar_carrera(c)
        app._seleccionar_tipo("Ganador")
        app.var_num_caballo.set(str(cab["num"]))
        app._confirmar_num_caballo()
        app.var_monto.set(str(MONTO))
        respirar(raiz)
        motivo = emitir_por_pantalla(app, raiz)
        print("  %s · carrera #%s · caballo #%s %s"
              % (h["nombre"], c["numero"], cab["num"], cab["nombre"]))
        if ok(motivo is None, "se vende sobre una carrera de verdad", motivo or ""):
            r = con.execute("SELECT * FROM tickets WHERE codigo=?",
                            (app.tickets[-1]["codigo"],)).fetchone()
            ok(r["hipodromo"] == h["nombre"], "guarda la pista real")
            ok(str(c["numero"]) in (r["carrera_nombre"] or ""), "guarda la carrera real",
               r["carrera_nombre"])
            ok(r["db_carrera_id"], "queda enlazado a la carrera real de la base")
            ok([x.get("num") for x in json.loads(r["caballos"])] == [cab["num"]],
               "guarda el caballo real")


    # ── EL RESTO DEL DIA DEL CAJERO ─────────────────────────────────────────
    #
    # Danny (18 sep 2026): "¿probaste sacar todos los tipos de tickets?
    # ¿suspender carreras manualmente? ¿sacar cierres y logs? ¿probaste todo en
    # Cajero seguro?".
    #
    # La respuesta medida era que no: se listaron las acciones del Cajero y diez
    # no las llamaba NINGUNA auditoria por su nombre — entre ellas COBRAR, que es
    # entregar plata. `auditoria_botones` las pulsa y comprueba que no revienten,
    # que no es lo mismo que comprobar que hagan lo correcto.
    #
    # (Suspender una carrera NO es del Cajero: es del Dueño. Va en su auditoria.)
    print()
    print("=" * 78)
    print("  EL RESTO DEL DIA: COBRAR, ANULAR, REIMPRIMIR, CERRAR LA CAJA")
    print("=" * 78)
    # De vuelta a la pista de prueba: los tickets que se van a anular y cobrar son
    # de ella, y `_anular_ticket_gestion` busca su carrera en la cartelera cargada.
    # Con la jornada real puesta no la encuentra y no anula — parecia un fallo del
    # programa y era el orden de la prueba.
    core.HIPODROMOS = [hip]

    # ── COBRAR UN GANADOR ──────────────────────────────────────────────────
    _gan = next((t for _tp, t, _e in vendidos if _tp == "Ganador"), None)
    if _gan:
        con.execute("UPDATE tickets SET resultado='ganador', premio=? WHERE codigo=?",
                    (MONTO * 4, _gan["codigo"]))
        con.commit()
        for t in app.tickets:
            if t.get("codigo") == _gan["codigo"]:
                t["resultado"], t["premio"] = "ganador", MONTO * 4
        app.var_pin_cobrar.set(str(_gan["pin"]))
        app._buscar_cobro()
        respirar(raiz, 3)
        r = con.execute("SELECT cobrado, premio FROM tickets WHERE codigo=?",
                        (_gan["codigo"],)).fetchone()
        ok(bool(r["cobrado"]), "se COBRA un ganador con su PIN", _gan["codigo"])
        ok((r["premio"] or 0) >= MONTO * 4,
           "y se le paga el premio (mas el incentivo del dueño)",
           core.formato_monto(r["premio"] or 0))
        # Y NO SE PUEDE COBRAR DOS VECES.
        app.var_pin_cobrar.set(str(_gan["pin"]))
        app._buscar_cobro()
        respirar(raiz, 2)
        _n = con.execute("SELECT COUNT(*) FROM tickets WHERE codigo=? AND cobrado=1",
                         (_gan["codigo"],)).fetchone()[0]
        ok(_n == 1, "el mismo PIN no paga dos veces")

    # ── UN PIN QUE NO EXISTE ───────────────────────────────────────────────
    app.var_pin_cobrar.set("000000")
    app._buscar_cobro()
    respirar(raiz)
    ok("no encontrado" in app.lbl_res_cobrar.cget("text").lower(),
       "un PIN que no existe no paga nada", app.lbl_res_cobrar.cget("text")[:40])

    # ── ANULAR ─────────────────────────────────────────────────────────────
    _anu = next((t for _tp, t, _e in vendidos if _tp == "Place"), None)
    if _anu:
        app._ticket_anular = next((t for t in app.tickets
                                   if t.get("codigo") == _anu["codigo"]), None)
        _antes_sesion = app.total_sesion
        app._anular_ticket_gestion()
        respirar(raiz, 2)
        r = con.execute("SELECT anulado FROM tickets WHERE codigo=?",
                        (_anu["codigo"],)).fetchone()
        ok(bool(r["anulado"]), "se ANULA un ticket", _anu["codigo"])
        ok(app.total_sesion == _antes_sesion - _anu["monto"],
           "y la caja deja de contarlo", core.formato_monto(app.total_sesion))

    # ── REIMPRIMIR: otro papel, NO otro ticket ─────────────────────────────
    _n_papeles = len(PAPELES)
    _n_tickets = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    app._reimprimir_ultimo()
    respirar(raiz, 2)
    ok(len(PAPELES) == _n_papeles + 1, "REIMPRIMIR saca otro papel")
    ok(con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == _n_tickets,
       "y NO crea otro ticket")
    ok("COPIA" in (PAPELES[-1] if PAPELES else "").upper(),
       "y el papel sale marcado COPIA (no se puede cobrar dos veces)")

    # ── EL CIERRE DE CAJA ──────────────────────────────────────────────────
    _mios = [t for t in app.tickets if t.get("caja_id") == app.caja_id]
    _texto = app._texto_cierre_caja(_mios)
    _plano = chr(10).join(_texto) if isinstance(_texto, (list, tuple)) else str(_texto)
    ok(bool(_plano.strip()), "el CIERRE DE CAJA sale con contenido",
       "%d lineas" % len(_plano.splitlines()))
    _emitidos = len([t for t in _mios if not t.get("anulado")])
    ok(str(_emitidos) in _plano or str(len(_mios)) in _plano,
       "y dice cuantos tickets se emitieron", "emitidos=%d" % _emitidos)
    _apostado = sum(t.get("total_apuesta", t.get("monto", 0)) for t in _mios
                    if not t.get("anulado"))
    ok(core.formato_monto(_apostado).lstrip("$") in _plano.replace("$", ""),
       "y cuadra con lo apostado de verdad", core.formato_monto(_apostado))
    ok(any("ANULADO" in l.upper() for l in _plano.splitlines())
       or _anu is None or not _mios,
       "y el anulado aparece como anulado")

    # ── EL LOG Y EL PDF DEL CIERRE ─────────────────────────────────────────
    #
    # Y NO SOLO QUE EXISTAN: que quepan. Danny (18 sep 2026): "no caben todas las
    # letras horizontalmente... hay lineas que estan casi encima de la otra".
    #
    # Se apunta CADA texto que el documento dibuja, con su posicion y su tamaño,
    # y se comprueba que ninguno pase del margen derecho. Es la unica forma de
    # que esto no vuelva: mirar un PDF a ojo no escala, y el que lo mira siempre
    # termina siendo Danny.
    _desbordes = []
    _textos = []
    _docs = []
    _cortados = []
    _text_real = core._PDFWriter.text
    _recortar_real = core._PDFWriter.recortar

    # ── Y LO QUE SE CORTA, QUE NO SE VE ────────────────────────────────────
    #
    # Danny (18 sep 2026): "en los logs no cabe la hora completa y eso es un
    # error... la fecha tampoco cabe completa".
    #
    # Lo de arriba no lo cazaba, y no por descuido: un texto RECORTADO nunca se
    # sale del margen ni se monta con el vecino — se corta justo para que eso no
    # pase. O sea que esta auditoria decia "ninguno fuera de sitio" mientras 590
    # celdas salian partidas. Una fecha a medias se lee prolija; por eso hace
    # falta preguntarlo aparte.
    def _recortar_apuntado(self, s_, ancho_max, size=10, bold=False):
        _r = _recortar_real(self, s_, ancho_max, size, bold)
        if _r != str(s_):
            _cortados.append((str(s_), _r))
        return _r

    core._PDFWriter.recortar = _recortar_apuntado

    def _text_apuntado(self, x, y, s, size=10, bold=False, rgb=(0, 0, 0)):
        try:
            _fin = x + self.ancho(s, size, bold)
            _textos.append((x, y, str(s), _fin, size))
            if _fin > self.PAGE_W - self.MARGIN + 0.5:
                _desbordes.append((str(s)[:32], round(_fin - (self.PAGE_W - self.MARGIN), 1)))
        except Exception:
            pass
        return _text_real(self, x, y, s, size, bold, rgb)

    core._PDFWriter.text = _text_apuntado

    # ── EL LOG Y EL PDF DEL CIERRE: que el archivo EXISTA ──────────────────
    import glob as _glob
    for _que, _fn in (("el PDF del cierre de caja", getattr(app, "_exportar_cierre_caja_pdf", None)),
                      ("el PDF del log", getattr(app, "_exportar_log_pdf", None))):
        if _fn is None:
            ok(False, "%s: el boton no existe" % _que)
            continue
        _antes = set(_glob.glob(os.path.join(_corral, "**", "*.pdf"), recursive=True))
        try:
            _fn()
            respirar(raiz, 3)
            _nuevos = set(_glob.glob(os.path.join(_corral, "**", "*.pdf"), recursive=True)) - _antes
            _docs.append(list(_textos))
            ok(bool(_nuevos), "%s se escribe de verdad" % _que,
               os.path.basename(list(_nuevos)[0]) if _nuevos else "no aparecio ningun PDF")
        except Exception as e:
            import traceback as _tb
            _linea = ""
            for _l in _tb.format_exc().splitlines():
                if "StableTrackPro.py" in _l:
                    _linea = _l.strip()
            ok(False, "%s revienta" % _que,
               "%s: %s  ·  %s" % (type(e).__name__, str(e)[:40], _linea[-70:]))

    core._PDFWriter.text = _text_real
    core._PDFWriter.recortar = _recortar_real
    ok(not _cortados, "en los PDF no se corta ningun dato por no caber",
       ("%d celdas salen partidas, p.ej. %r queda en %r"
        % (len(_cortados), _cortados[0][0][:28], _cortados[0][1][:28]))
       if _cortados else "ninguna de las celdas medidas se partio")
    ok(not _desbordes, "en los PDF no se sale ni una letra del margen",
       ("%d se pasan, p.ej. %r por %s pt" % (len(_desbordes), _desbordes[0][0], _desbordes[0][1]))
       if _desbordes else "%d textos medidos en %d documentos" % (sum(len(d) for d in _docs), len(_docs)))
    # Y QUE NO SE PISEN.
    #
    # LA REGLA BUENA: dos textos se montan si estan cerca EN ALTURA **y** se
    # cruzan EN HORIZONTAL. Mirando solo la altura salian 34 falsos, y todos eran
    # lo mismo: una etiqueta y su cifra puestas en la misma linea con dos puntos
    # de diferencia a proposito —"DEBE HABER EN CAJA" y "+$117.333"—, que no se
    # tocan porque estan en columnas distintas.
    #
    # Antes de eso hubo otro error de medida peor: se juntaban los textos de los
    # DOS documentos en una sola lista, asi que un renglon del log y otro del
    # cierre "se pisaban" sin compartir papel. Se separa por documento y por
    # pagina (dentro de un documento la altura solo baja; cuando sube, es otra
    # pagina).
    _juntas = []
    for _doc in _docs:
        _paginas, _pagina, _ultima = [], [], None
        for _t in _doc:
            if _ultima is not None and _t[1] > _ultima + 1:
                _paginas.append(_pagina); _pagina = []
            _pagina.append(_t); _ultima = _t[1]
        _paginas.append(_pagina)
        for _pg in _paginas:
            for _a in range(len(_pg)):
                _x1, _y1, _s1, _f1, _sz1 = _pg[_a]
                for _b in range(_a + 1, len(_pg)):
                    _x2, _y2, _s2, _f2, _sz2 = _pg[_b]
                    _dy = abs(_y1 - _y2)
                    if _dy >= max(_sz1, _sz2) * 0.75 or _dy < 0.05:
                        continue                 # lejos, o la misma linea exacta
                    if _x1 < _f2 and _x2 < _f1:  # se cruzan en horizontal
                        _juntas.append(("%.1f %r" % (_y1, _s1[:22]),
                                        "%.1f %r" % (_y2, _s2[:22])))
    ok(not _juntas, "y no hay renglones montados uno encima de otro",
       ("%d pares a menos de 6,5 pt, p.ej. %s" % (len(_juntas), _juntas[0]))
       if _juntas else "comprobado en %d documentos" % len(_docs))

    con.close()
    print()
    print("=" * 78)
    if fallos:
        print("  FALLARON %d:" % len(fallos))
        for f in fallos:
            print("    · %s" % f)
        print("=" * 78)
        return 1
    print("  LA VENTA POR PANTALLA SALE ENTERA, Y SE NIEGA CUANDO DEBE.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    try:
        codigo = main()
    except Exception:
        import traceback
        traceback.print_exc()
        codigo = 1
    try:
        sys.stdout.flush()
    except Exception:
        pass
    # os._exit: la app deja hilos de red vivos y un sys.exit se queda colgado.
    os._exit(codigo)
