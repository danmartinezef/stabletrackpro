"""Auditoría del CIERRE de carreras: quién manda, quién puede cerrar y cuándo.

Comprueba las reglas una por una, sobre carreras inventadas y con las fuentes
simuladas, para poder afirmar cada cosa en vez de suponerla:

  · Stake manda siempre; una carrera que SÍ está en Stake nunca cierra por otra.
  · Las que Stake no cubre cierran por TwinSpires o TVG, la que llegue primero.
  · Con Stake caído no se paraliza todo: las otras fuentes siguen cerrando.
  · El tope de 3 minutos solo aplica donde SABEMOS que Stake no llega.
  · Una carrera demorada vuelve a abrirse si la fuente sigue diciendo "Open".
  · Una carrera suspendida cierra y sus tickets quedan POR REEMBOLSAR.

Uso:  python auditoria_cierre.py
"""
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import StableTrackPro as core
import time as _t  # noqa: E402

OK, FALLO = [], []


def afirmar(texto, condicion, detalle=""):
    (OK if condicion else FALLO).append(texto)
    print(f"  {'OK  ' if condicion else 'FALLA'}  {texto}" + (f"   [{detalle}]" if detalle else ""))


# ── Fuentes simuladas, para no depender de que hoy haya carreras ──────────────
_STAKE_CERRADAS = set()
_TS_OFF = set()
_TS_ESTADO = {}
_TVG_CERRADAS = set()
_SUSPENDIDAS = set()

# El panel del cajero se arma ANTES de tocar HIPODROMOS: necesita los de verdad
# para dibujarse. Después se reemplazan por los de prueba.
import tkinter as tk  # noqa: E402

core.init_db()
_root = tk.Tk(); _root.withdraw()
_cid = core.listar_clientes()[0]["id"]
_app = core.CajeroApp(tk.Toplevel(_root),
                      {"usuario": "CAJ001", "rol": "cajero", "cliente_id": _cid,
                       "nombre": "C"})
_root.update()

core.HIPODROMOS = [
    {"id": "gp", "codigo": "GP", "nombre": "Gulfstream Park", "carreras": []},
    {"id": "fe", "codigo": "FE", "nombre": "Fort Erie", "carreras": []},
]
core.STAKE_PISTAS_PATH = os.path.join(tempfile.gettempdir(), "stake_pistas_audit.json")

# STAKE LLEGA POR DOS CAMINOS Y HAY QUE TAPAR LOS DOS.
#
# `_pistas_que_ve_stake()` suma dos fuentes: el inventario de pistas
# (STAKE_PISTAS_PATH, que ya se desvia arriba) y LAS PISTAS DE LAS QUE LLEGO UN
# CIERRE HACE POCO, que salen de stake_cerradas.json — el archivo VIVO.
#
# Al desviar solo el primero, "Stake caido" no era Stake caido: el segundo
# camino seguia devolviendo las pistas reales del daemon, asi que la premisa de
# tres pruebas era falsa y el resultado dependia de la hora del dia y de si el
# daemon habia registrado cierres. Contra el sistema vivo daban 3 mal; en una
# copia sin ese archivo, 0. Una auditoria cuyo resultado cambia con la hora no
# sirve para decidir nada.
core._STAKE_ARCHIVO = os.path.join(tempfile.gettempdir(), "stake_cerradas_audit.json")
if os.path.exists(core._STAKE_ARCHIVO):
    os.remove(core._STAKE_ARCHIVO)
core._stake_cache, core._stake_cache_ts = {}, 0.0

core._stake_esta_cerrada = lambda c, n: (c, n) in _STAKE_CERRADAS
core._ts_esta_off = lambda c, n: (c, n) in _TS_OFF
core._ts_estado = lambda c, n: _TS_ESTADO.get((c, n))
core._tvg_esta_cerrada = lambda c, n: (c, n) in _TVG_CERRADAS
_REAL_SUSP = core._carrera_suspendida   # la de verdad, para la seccion 9
core._carrera_suspendida = lambda c, n: (c, n) in _SUSPENDIDAS
core._hay_resultado_oficial = lambda _d: False
core._hay_internet = lambda: True
core._cargar_cierres_manuales = lambda: set()


def stake_reporta(pistas):
    """Simula lo que Stake está mostrando. `None` = Stake caído.

    Se tocan LOS DOS caminos por los que el programa se entera de que Stake
    esta vivo (ver la nota de arriba): el inventario de pistas y los cierres
    recientes. Tapar uno solo dejaba a Stake medio vivo.
    """
    if pistas is None:
        if os.path.exists(core.STAKE_PISTAS_PATH):
            os.remove(core.STAKE_PISTAS_PATH)
        if os.path.exists(core._STAKE_ARCHIVO):
            os.remove(core._STAKE_ARCHIVO)
    else:
        with open(core.STAKE_PISTAS_PATH, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "pistas": pistas}, f)
    core._sin_stake_cache["ts"] = 0.0
    core._stake_cache, core._stake_cache_ts = {}, 0.0


def carrera(codigo, numero, hace_minutos=0, con_hora_tvg=True):
    """Una carrera cuya hora pautada fue hace `hace_minutos`."""
    core._cierre_log.clear()
    c = {"id": f"{codigo}{numero}", "numero": numero, "nombre": f"Carrera {numero}",
         "hora": "12:00", "track_codigo": codigo,
         "cierre": datetime.now() - timedelta(minutes=hace_minutos),
         "caballos": []}
    # Como las de verdad (ver la carga de la jornada): traen su hora pautada.
    # Sin ella _aplicar_posttime_tvg no calcula retraso, a proposito.
    c["_cierre_original"] = c["cierre"]
    if con_hora_tvg:
        c["_tvg_hora"] = True
    return c


def limpiar():
    _STAKE_CERRADAS.clear(); _TS_OFF.clear(); _TS_ESTADO.clear()
    _TVG_CERRADAS.clear(); _SUSPENDIDAS.clear()
    core._cierre_log.clear()


print("=" * 78)
print("1. STAKE MANDA: una carrera que SI esta en Stake nunca cierra por otra fuente")
print("=" * 78)
limpiar(); stake_reporta(["Gulfstream Park"])
_TS_OFF.add(("GP", 1)); _TVG_CERRADAS.add(("GP", 1))
c = carrera("GP", 1, hace_minutos=1)
afirmar("TwinSpires y TVG la dan por cerrada, pero Stake no: sigue ABIERTA",
        core.estado_carrera(c) == "open")

limpiar(); stake_reporta(["Gulfstream Park"])
_STAKE_CERRADAS.add(("GP", 1))
c = carrera("GP", 1, hace_minutos=1)
afirmar("cuando Stake la cierra, cierra — y queda registrada como 'stake'",
        core.estado_carrera(c) == "finished"
        and core._cierre_log[core._clave_carrera(c)]["fuente"] == "stake")

print()
print("=" * 78)
print("2. LAS QUE STAKE NO CUBRE: cierran por TwinSpires o TVG, la primera que sea")
print("=" * 78)
limpiar(); stake_reporta(["Gulfstream Park"])     # Fort Erie NO esta
_TS_OFF.add(("FE", 3))
c = carrera("FE", 3, hace_minutos=1)
afirmar("TwinSpires la cierra",
        core.estado_carrera(c) == "finished"
        and core._cierre_log[core._clave_carrera(c)]["fuente"] == "twinspires")

limpiar(); stake_reporta(["Gulfstream Park"])
_TVG_CERRADAS.add(("FE", 4))
c = carrera("FE", 4, hace_minutos=1)
afirmar("y si TwinSpires no dice nada, la cierra TVG",
        core.estado_carrera(c) == "finished"
        and core._cierre_log[core._clave_carrera(c)]["fuente"] == "tvg")

print()
print("=" * 78)
print("3. CON STAKE CAIDO no se paraliza todo (este era el error grave)")
print("=" * 78)
limpiar(); stake_reporta(None)                    # Stake no reporta nada
_TS_OFF.add(("GP", 5))
c = carrera("GP", 5, hace_minutos=1)
afirmar("sin saber si Stake la cubre, TwinSpires SI puede cerrarla",
        core.estado_carrera(c) == "finished")

limpiar(); stake_reporta(None)
_TVG_CERRADAS.add(("GP", 6))
c = carrera("GP", 6, hace_minutos=1)
afirmar("y TVG tambien", core.estado_carrera(c) == "finished")

limpiar(); stake_reporta(None)
c = carrera("GP", 7, hace_minutos=1)
afirmar("pero sin senal de nadie NO se cierra sola",
        core.estado_carrera(c) == "open")

print()
print("=" * 78)
print(f"4. EL TOPE DE {core.TOPE_SIN_STAKE_MIN} MINUTOS: solo donde SABEMOS que "
      "Stake no llega")
print("=" * 78)
limpiar(); stake_reporta(["Gulfstream Park"])
# UN MINUTO ANTES DEL TOPE, NO "2" A SECAS.
#
# Esto decia 2 porque el tope era de 3. Cuando el tope bajo a 2, la prueba se
# quedo pidiendo que a los 2 minutos siguiera abierta — justo el minuto en que
# ahora cierra. Fallaba sin que nada estuviera mal, y como el script terminaba
# en 0, nadie lo vio.
#
# Ahora se calcula desde la constante: sea cual sea el tope, un minuto antes
# tiene que seguir abierta.
_antes = max(0, int(core.TOPE_SIN_STAKE_MIN) - 1)
c = carrera("FE", 8, hace_minutos=_antes)
afirmar(f"a los {_antes} min (uno antes del tope) sigue abierta",
        core.estado_carrera(c) == "open")

limpiar(); stake_reporta(["Gulfstream Park"])
c = carrera("FE", 8, hace_minutos=int(core.TOPE_SIN_STAKE_MIN) + 1)
afirmar(f"pasados los {core.TOPE_SIN_STAKE_MIN} min cierra por tope",
        core.estado_carrera(c) == "finished" and c.get("_cerrada_por_tope"))

limpiar(); stake_reporta(["Gulfstream Park"])
c = carrera("GP", 9, hace_minutos=int(core.TOPE_SIN_STAKE_MIN) + 1)
afirmar("a una pista que SI esta en Stake, el tope NO se le aplica",
        core.estado_carrera(c) == "open")

limpiar(); stake_reporta(None)
c = carrera("FE", 10, hace_minutos=int(core.TOPE_SIN_STAKE_MIN) + 1)
afirmar("con Stake CAIDO el tope se aplica a TODAS (pasan al respaldo)",
        core.estado_carrera(c) == "finished")

limpiar(); stake_reporta(None)
c = carrera("GP", 10, hace_minutos=int(core.TOPE_SIN_STAKE_MIN) + 1)
afirmar("incluso a una que normalmente SI esta en Stake",
        core.estado_carrera(c) == "finished")

print()
print("=" * 78)
print("5. CARRERA DEMORADA: vuelve a abrirse si la fuente sigue diciendo 'Open'")
print("=" * 78)
# LO QUE IMPORTA ES EL ORDEN, NO LA CUENTA EXACTA.
#
# Esto exigia REABRIR == TOPE + 4. El programa usa + 5 y lo explica en su
# comentario, asi que la prueba fallaba por un numero que alguien afino a
# proposito. Una prueba que se rompe cada vez que se ajusta una constante no
# comprueba nada: solo repite el numero en dos sitios y obliga a cambiarlo en
# los dos.
#
# Lo que de verdad no puede pasar es que reabrir llegue ANTES o AL MISMO TIEMPO
# que cerrar: ahi la carrera se cerraria y se reabriria en el mismo instante,
# para siempre.
afirmar(f"reabrir ({core.REABRIR_SIN_STAKE_MIN} min) va DESPUES de cerrar "
        f"({core.TOPE_SIN_STAKE_MIN} min)",
        core.REABRIR_SIN_STAKE_MIN > core.TOPE_SIN_STAKE_MIN)

limpiar(); stake_reporta(["Gulfstream Park"])
_TS_ESTADO[("FE", 11)] = "Open"
c = carrera("FE", 11, hace_minutos=core.TOPE_SIN_STAKE_MIN + 2)
afirmar("entre el cierre y los 4 min siguientes sigue CERRADA (no reabre antes)",
        core.estado_carrera(c) == "finished")

limpiar(); stake_reporta(["Gulfstream Park"])
_TS_ESTADO[("FE", 11)] = "Open"
c = carrera("FE", 11, hace_minutos=int(core.REABRIR_SIN_STAKE_MIN) + 1)
est = core.estado_carrera(c)
afirmar("pasados esos 4 min, si la fuente la sigue viendo abierta -> REABRE",
        est == "open" and c.get("_demorada"), f"estado={est}")

limpiar(); stake_reporta(["Gulfstream Park"])
_TS_ESTADO[("FE", 11)] = "Open"
c = carrera("FE", 11, hace_minutos=45)
afirmar("y sigue abierta 45 min despues, mientras la fuente no diga que arranco",
        core.estado_carrera(c) == "open")

limpiar(); stake_reporta(["Gulfstream Park"])
_TS_ESTADO[("FE", 12)] = "Off"
c = carrera("FE", 12, hace_minutos=int(core.REABRIR_SIN_STAKE_MIN) + 1)
afirmar("si la fuente dice que ya arranco, NO reabre",
        core.estado_carrera(c) == "finished")

print()
print("=" * 78)
print("6. CARRERA SUSPENDIDA: cierra y sus tickets quedan POR REEMBOLSAR")
print("=" * 78)
limpiar(); stake_reporta(["Gulfstream Park"])
_SUSPENDIDAS.add(("GP", 13))
c = carrera("GP", 13, hace_minutos=1)
afirmar("una carrera suspendida deja de aceptar apuestas",
        core.estado_carrera(c) == "finished")

t_susp = {"anulado": 0, "cobrado": 0, "resultado": "suspendida", "monto": 5000, "premio": 5000}
t_scr = {"anulado": 0, "cobrado": 0, "resultado": "reembolso", "monto": 3000, "premio": 3000}
afirmar("el ticket de una carrera suspendida se ve como POR REEMBOLSAR",
        _app._estado_ticket_display(t_susp)[0] == "POR REEMBOLSAR")
afirmar("el de un caballo retirado antes de arrancar, tambien",
        _app._estado_ticket_display(t_scr)[0] == "POR REEMBOLSAR")
afirmar("y esa plata sigue contando como que esta EN la caja",
        core.movimiento_caja("POR REEMBOLSAR", 5000, 5000) == 5000)
afirmar("una vez devuelta, pasa a REEMBOLSADO y deja de mover la caja",
        _app._estado_ticket_display(dict(t_susp, cobrado=1))[0] == "REEMBOLSADO"
        and core.movimiento_caja("REEMBOLSADO", 5000, 5000) == 0)
_root.destroy()

stake_reporta(None)


print()
print("=" * 78)
print("7. HORARIO REPROGRAMADO: si la fuente mueve la hora, el programa la sigue")
print("=" * 78)
# Cuando una carrera se retrasa mucho, la fuente le cambia el post time. La app
# lo adopta en cada consulta (_aplicar_posttime_tvg reescribe "cierre"), así que
# el tope se vuelve a medir desde la hora NUEVA, no desde la vieja.
limpiar(); stake_reporta(["Gulfstream Park"])
c = carrera("FE", 20, hace_minutos=core.TOPE_SIN_STAKE_MIN + 1)
afirmar("con la hora vieja, el tope la cierra",
        core.estado_carrera(c) == "finished")

# La fuente reprograma: ahora sale dentro de 20 minutos.
nueva = datetime.now() + timedelta(minutes=20)
core.HIPODROMOS[1]["carreras"] = [c]
core._aplicar_posttime_tvg([{
    "track": {"code": "FE"}, "number": 20,
    "postTime": (nueva.astimezone(__import__("datetime").timezone.utc)
                 .strftime("%Y-%m-%dT%H:%M:%SZ")),
}])
afirmar("la fuente reprograma y el programa adopta la hora nueva",
        abs((c["cierre"] - nueva).total_seconds()) < 90,
        f"quedo en {c['cierre']:%H:%M}")

limpiar()
afirmar("y con la hora nueva vuelve a estar ABIERTA",
        core.estado_carrera(c) == "open")

afirmar("la hora que se muestra en pantalla tambien se actualiza",
        c["hora"] == core._hora_12(c["cierre"]), c["hora"])

print()
print("=" * 78)
print("8. LOS AVISOS AL GRUPO: suspendida, hipodromo caido y retraso largo")
print("=" * 78)
_mandados = []
core.notificar_evento_async = lambda ev, txt, cid=None, det="": _mandados.append((ev, txt))
core._avisado_suspendida.clear(); core._avisado_demorada.clear(); core._avisado_hipodromo.clear()

limpiar(); stake_reporta(["Gulfstream Park"])
_SUSPENDIDAS.add(("FE", 30))
c = carrera("FE", 30, hace_minutos=1)
core.estado_carrera(c)
afirmar("una carrera suspendida manda aviso al grupo",
        any(e == "carrera_suspendida" for e, _t in _mandados))

n_antes = len(_mandados)
core.estado_carrera(c); core.estado_carrera(c)
afirmar("y NO lo repite en cada repintado", len(_mandados) == n_antes)

# Con la pista a medias NO se avisa del hipodromo: son carreras sueltas.
for num in (31, 32):
    _SUSPENDIDAS.add(("FE", num))
    core.estado_carrera(carrera("FE", num, hace_minutos=1))
afirmar("con la pista a medias NO avisa del hipodromo entero",
        not any(e == "hipodromo_suspendido" for e, _t in _mandados))
afirmar("y si manda el aviso de cada carrera suelta",
        sum(1 for e, _t in _mandados if e == "carrera_suspendida") == 3)

# Jornada entera caida: UN SOLO mensaje del hipodromo, ninguno por carrera.
# (Danny: con Hoosier e Indianapolis llegaron mas de treinta mensajes seguidos.)
_mandados.clear()
core._avisado_suspendida.clear(); core._avisado_hipodromo.clear()
_cs = [carrera("GP", n, hace_minutos=1) for n in range(1, 9)]
core.HIPODROMOS = [{"codigo": "GP", "nombre": "Gulfstream Park",
                    "carreras": [{"numero": n} for n in range(1, 9)]}]
for n in range(1, 9):
    _SUSPENDIDAS.add(("GP", n))
for _c in _cs:
    core.estado_carrera(_c)
_n_hip = sum(1 for e, _t in _mandados if e == "hipodromo_suspendido")
_n_car = sum(1 for e, _t in _mandados if e == "carrera_suspendida")
afirmar("con TODA la jornada suspendida avisa UNA sola vez del hipodromo", _n_hip == 1)
afirmar("y NO manda un mensaje por cada carrera", _n_car == 0,
        f"mando {_n_car} mensajes de carrera")

_mandados.clear()
limpiar(); stake_reporta(["Gulfstream Park"])
_TS_ESTADO[("FE", 40)] = "Open"
c = carrera("FE", 40, hace_minutos=core.MIN_ATRASO_AVISO + 2)
core.estado_carrera(c)
afirmar(f"una carrera con mas de {core.MIN_ATRASO_AVISO} min de atraso avisa",
        any(e == "carrera_demorada" for e, _t in _mandados),
        next((t for e, t in _mandados if e == "carrera_demorada"), "")[:60])

_mandados.clear()
limpiar(); stake_reporta(["Gulfstream Park"])
_TS_ESTADO[("FE", 41)] = "Open"
c = carrera("FE", 41, hace_minutos=core.TOPE_SIN_STAKE_MIN + 5)
core.estado_carrera(c)
afirmar("con poco atraso NO molesta al grupo",
        not any(e == "carrera_demorada" for e, _t in _mandados))

print()
print("=" * 78)
print(f"{len(OK)} comprobaciones bien · {len(FALLO)} mal")
for f in FALLO:
    print("   FALTA:", f)


print()
print("=" * 78)
print("9. UNA SUSPENSION TIENE QUE ESTAR 100% CONFIRMADA")
print("=" * 78)
# 13 ago 2026: quedaron marcadas 31 carreras (Hoosier Park, Horseshoe
# Indianapolis, Wellington) por UNA lectura mala de TwinSpires. En Stake estaban
# abiertas. Una marca vieja no puede pesar mas que lo que la fuente dice ahora.
_susp_orig = core._leer_suspendidas
_ts_orig = core._ts_cargar
core._ts_cargar = lambda: None
core.HIPODROMOS = [{"codigo": "HOO", "nombre": "Hoosier Park",
                    "carreras": [{"numero": n} for n in range(1, 15)]},
                   {"codigo": "GP", "nombre": "Gulfstream Park",
                    "carreras": [{"numero": 3}]}]
core._ts_cod2norm = {"HOO": "hoosierpark", "GP": "gulfstreampark"}
core._leer_suspendidas = lambda: {("hoosierpark", 1): _t.time(),
                                  ("gulfstreampark", 3): _t.time()}

# La auditoria ya simula la fuente en vivo con _TS_ESTADO.
_TS_ESTADO.clear()
_TS_ESTADO[("HOO", 1)] = "Open"        # TwinSpires la sigue viendo ABIERTA
_TS_ESTADO[("GP", 3)] = "Canceled"
afirmar("una marca de suspension NO vale si la fuente la ve ABIERTA",
        _REAL_SUSP("HOO", 1) is False)
afirmar("pero si vale cuando la fuente NO la contradice",
        _REAL_SUSP("GP", 3) is True)

_TS_ESTADO.clear()
afirmar("sin dato de la fuente, la marca se respeta",
        _REAL_SUSP("HOO", 1) is True)

core._leer_suspendidas = _susp_orig
core._ts_cargar = _ts_orig

# QUE LA SALIDA DIGA LA VERDAD.
#
# Esto terminaba en 0 pasara lo que pasara. Metido en cualquier comprobacion
# automatica, la auditoria PASABA MIENTRAS FALLABA — y esta llevaba semanas
# reventando en la seccion 8 sin que nadie se enterara, porque el reventon
# tampoco cambiaba el codigo de salida.
import sys as _sys
_sys.exit(1 if FALLO else 0)
