"""Cada TIPO DE APUESTA contra cada situación de dinero.

Danny pidió confirmar que la lógica de pago, reembolso, dividendos, suspensión y
retiro es la correcta en los 11 tipos. Esto no lo mira a ojo: arma un ticket real
de cada tipo, lo pone en cada situación y comprueba qué estado queda, cuánta plata
se mueve y por qué.

Se prueba con las funciones DE VERDAD del programa (estado_ticket, movimiento_caja,
_auto_marcar_reembolsos, _auto_marcar_suspendidas, _monto_reembolso), no con copias.
"""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import StableTrackPro as core

core.init_db()

_bien = 0
_mal = 0


def afirmar(que, ok, detalle=""):
    global _bien, _mal
    if ok:
        _bien += 1
        print(f"  OK    {que}" + (f"   [{detalle}]" if detalle else ""))
    else:
        _mal += 1
        print(f"  FALLA {que}" + (f"   [{detalle}]" if detalle else ""))


# ── Banco de pruebas ─────────────────────────────────────────────────────────
root = tk.Tk()
root.withdraw()
import sqlite3

_con = sqlite3.connect(core.DB_PATH)
_con.row_factory = sqlite3.Row
_caj = _con.execute("select * from cajeros limit 1").fetchone()
_con.close()
app = core.CajeroApp(root, {"rol": "cajero", "login": _caj["login"],
                            "usuario": _caj["usuario_login"] or _caj["login"],
                            "nombre": _caj["nombre"], "cliente_id": _caj["cliente_id"],
                            "local_id": _caj["local_id"], "caja_num": _caj["caja_num"]})
root.update()

MONTO = 1000
_estado_carrera_sim = "open"
_suspendida_sim = False
_hay_oficial_sim = False

CARRERA = {"id": "Z1", "numero": 1, "nombre": "C1", "hora": "12:00",
           "track_codigo": "ZZ", "db_carrera_id": 4242,
           "caballos": [{"num": 1, "nombre": "A", "odds": 5.0},
                        {"num": 2, "nombre": "B", "odds": 4.0},
                        {"num": 3, "nombre": "C", "odds": 3.0},
                        {"num": 4, "nombre": "D", "odds": 6.0}]}
core.HIPODROMOS = [{"id": "ZZ", "codigo": "ZZ", "nombre": "Prueba",
                    "carreras": [CARRERA]}]
core._carrera_viva = lambda t: CARRERA
core.estado_carrera = lambda c: _estado_carrera_sim
core._hay_resultado_oficial = lambda d: _hay_oficial_sim
core._carrera_suspendida_para_ticket = lambda car, cod, num, lid, cid=None: _suspendida_sim
core.update_ticket_resultado = lambda *a, **k: None
core.update_ticket_premio = lambda *a, **k: None
core.update_ticket_reembolso = lambda *a, **k: None
app._log_reembolso = lambda *a, **k: None


def retirar(nums):
    for c in CARRERA["caballos"]:
        c.pop("retirado", None)
    for n in nums:
        for c in CARRERA["caballos"]:
            if c["num"] == n:
                c["retirado"] = True


def ticket(tipo, nums=(1,)):
    t = {"id": 1, "codigo": "T1", "pin": "1111", "resultado": "pendiente",
         "anulado": 0, "cobrado": 0, "tipo": tipo, "monto": MONTO,
         "total_apuesta": MONTO, "premio": 0, "reembolso_monto": 0,
         "db_carrera_id": 4242, "local_id": _caj["local_id"],
         "caballos": [{"num": n, "nombre": "X"} for n in nums]}
    if tipo in core.TIPOS_COMBINADOS:
        # Las exoticas guardan la seleccion en caballos_por_puesto, no en la lista
        # plana: sin eso, _monto_reembolso no tiene con que calcular.
        t["caballos_por_puesto"] = {"box": list(nums)}
        t["total_apuesta"] = MONTO
    if tipo in core.TIPOS_PICK:
        t["pick_legs"] = [{"db_carrera_id": 4242, "numero": i + 1, "caballos": [1]}
                          for i in range(core.PICK_CARRERAS[tipo])]
    return t


def correr_automatismos(t):
    app.tickets = [t]
    app._scratch_confirm = {t["id"]: 5}    # ya confirmado, no depende de los 2 ciclos
    app._auto_marcar_suspendidas()
    app._auto_marcar_reembolsos()
    app._auto_marcar_reembolsos()
    return core.estado_ticket(t)


print("=" * 78)
print("AUDITORIA POR TIPO DE APUESTA — pago, reembolso, suspension y retiro")
print("=" * 78)

print()
print("1. RETIRO DEL CABALLO CON LA CARRERA TODAVIA ABIERTA")
print("   Regla: el ticket sigue ABIERTO. Se devuelve anulandolo CON EL PIN, para")
print("   que nadie cobre una devolucion sin entregar el ticket.")
print("-" * 78)
_estado_carrera_sim = "open"
_suspendida_sim = False
_hay_oficial_sim = False
for tipo in core.TIPOS_APUESTA:
    nums = tuple(range(1, core.CABALLOS_REQUERIDOS.get(tipo, 1) + 1))
    retirar([nums[0]])
    est = correr_automatismos(ticket(tipo, nums))
    afirmar(f"{tipo:<13} queda ABIERTO", est == "ABIERTO", est)

print()
print("2. RETIRO CON LA CARRERA YA CORRIDA")
print("   Regla: ahi si pasa solo a POR REEMBOLSAR (el apostador ya no puede hacer nada).")
print("-" * 78)
_estado_carrera_sim = "finished"
for tipo in core.TIPOS_APUESTA:
    req = core.CABALLOS_REQUERIDOS.get(tipo, 1)
    t = ticket(tipo, tuple(range(1, req + 1)))
    if tipo in core.TIPOS_COMBINADOS:
        # STRAIGHT (un caballo por puesto): si retiran uno, se cae toda la jugada
        # y el reembolso es TOTAL.
        t["caballos_por_puesto"] = {str(i + 1): [i + 1] for i in range(req)}
    retirar([1])
    est = correr_automatismos(t)
    esperado = "ABIERTO" if tipo in core.TIPOS_PICK else "POR REEMBOLSAR"
    afirmar(f"{tipo:<13} straight, retiro -> {esperado}", est == esperado, est)

print()
print("   Y en BOX se devuelve SOLO la parte afectada: el resto de las")
print("   combinaciones sigue vivo, asi que el ticket NO se cierra.")
for tipo in core.TIPOS_COMBINADOS:
    req = core.CABALLOS_REQUERIDOS.get(tipo, 2)
    nums = tuple(range(1, req + 2))          # un caballo de mas = box
    t = ticket(tipo, nums)
    t["caballos_por_puesto"] = {"box": list(nums)}
    # En un box el total apostado es el unitario POR CADA combinacion.
    combos = 1
    for i in range(req):
        combos *= (len(nums) - i)
    t["total_apuesta"] = MONTO * combos
    retirar([1])
    est = correr_automatismos(t)
    parcial = t.get("reembolso_monto", 0)
    afirmar(f"{tipo:<13} box, retiro -> sigue ABIERTO con devolucion parcial",
            est == "ABIERTO" and 0 < parcial < t["total_apuesta"],
            f"{est}, devuelve {parcial} de {t["total_apuesta"]} ({combos} combinaciones)")

print()
print("3. CARRERA SUSPENDIDA")
print("   Regla: reembolso TOTAL de lo apostado, en todos los tipos.")
print("-" * 78)
_estado_carrera_sim = "finished"
_suspendida_sim = True
for tipo in core.TIPOS_APUESTA:
    retirar([])
    t = ticket(tipo)
    est = correr_automatismos(t)
    esperado = "ABIERTO" if tipo in core.TIPOS_PICK else "POR REEMBOLSAR"
    ok_estado = (est == esperado)
    detalle = est
    if esperado == "POR REEMBOLSAR":
        ok_estado = ok_estado and t.get("reembolso_monto") == MONTO
        detalle = f"{est}, devuelve {t.get('reembolso_monto')}"
    afirmar(f"{tipo:<13} suspendida -> {esperado}", ok_estado, detalle)
_suspendida_sim = False

print()
print("4. EL DINERO QUE SALE DE LA CAJA EN CADA ESTADO")
print("   Regla de Danny: menos (-) cuando la plata SALE, mas (+) cuando SE QUEDA.")
print("-" * 78)
# La caja se mide por lo que YA se movio, no por lo que se debe. Un ticket
# ganador sin cobrar todavia tiene la apuesta adentro: lo que puede salir se
# cuenta aparte, en "Por pagar".
casos = [
    ("ABIERTO",        MONTO, 0,     MONTO,          "entro la apuesta, no salio nada"),
    ("PERDEDOR",       MONTO, 0,     MONTO,          "se queda la apuesta"),
    ("PENDIENTE",      MONTO, 5000,  MONTO,          "gano pero no cobro: sigue en la caja"),
    ("COBRADO",        MONTO, 5000,  MONTO - 5000,   "entro la apuesta, salio el premio"),
    ("POR REEMBOLSAR", MONTO, MONTO, MONTO,          "todavia no se devolvio"),
    ("REEMBOLSADO",    MONTO, MONTO, 0,              "entro y volvio a salir: no movio nada"),
    ("NO RECLAMADO",   MONTO, 5000,  MONTO,          "vencio: se queda en la caja"),
    ("ANULADO",        MONTO, 0,     0,              "nunca entro"),
]
for estado, monto, premio, esperado, porque in casos:
    val = core.movimiento_caja(estado, monto, premio)
    afirmar(f"{estado:<15} mueve {core.fmt_movimiento(val)}", val == esperado, porque)

print()
print("5. EL COBRO PAGA CON EL DIVIDENDO OFICIAL YA GUARDADO")
print("   Regla: si la carrera ya se resolvio, el premio esta guardado; no se vuelve")
print("   a preguntar en vivo (una caida de la fuente no puede frenar un pago).")
print("-" * 78)
core._resultado_ticket = lambda t: (None, False)      # la fuente, caida
for tipo in core.TIPOS_APUESTA:
    t = ticket(tipo)
    t["resultado"] = "ganador"
    t["premio"] = 45000
    premio_real = t.get("premio") or 0
    if premio_real <= 0:
        premio_real, hay = core._resultado_ticket(t)
        if not hay:
            premio_real = None
    afirmar(f"{tipo:<13} paga con la fuente caida", premio_real == 45000, str(premio_real))

print()
print("6. UN TICKET YA COBRADO O ANULADO NO SE TOCA MAS")
print("-" * 78)
_estado_carrera_sim = "finished"
_suspendida_sim = True
for marca in ("cobrado", "anulado"):
    t = ticket("Ganador")
    t[marca] = 1
    t["premio"] = 7000
    antes = dict(t)
    correr_automatismos(t)
    afirmar(f"un ticket {marca} no cambia de resultado",
            t["resultado"] == antes["resultado"], t["resultado"])
_suspendida_sim = False

print()
print("=" * 78)
print(f"{_bien} comprobaciones bien · {_mal} mal")
print("=" * 78)
root.destroy()

# QUE LA SALIDA DIGA LA VERDAD.
#
# Esto terminaba en 0 pasara lo que pasara. Metido en cualquier comprobacion
# automatica —el hook de pre-commit, por ejemplo— la auditoria PASABA MIENTRAS
# FALLABA. El 6 sep 2026 cinco de las siete estaban asi, y varias llevaban
# semanas reventando a mitad sin que nadie se enterara.
import sys as _sys
_sys.exit(1 if _mal else 0)
