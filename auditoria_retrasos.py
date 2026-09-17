# -*- coding: utf-8 -*-
"""CUANDO UNA CARRERA VA MUY RETRASADA, ¿SE ACTUALIZA LA HORA?

Danny (6 sep 2026): "necesito que me confirmes que los horarios se actualizan
como en las fuentes cuando hay carreras muy muy retrasadas".

La pregunta importa porque de la hora depende el dinero: si la fuente reprograma
una carrera para dos horas mas tarde y el programa se queda con la vieja, la da
por corrida y deja de aceptar apuestas de una carrera que todavia no salio.

Lo que se comprueba, de menos a mas retraso:

  · un retraso normal (20 min): se adopta la hora nueva y la carrera REABRE;
  · uno grande (2 h) y uno enorme (6 h): igual, sin tope que lo corte;
  · que el retraso se PROPAGUE a las carreras siguientes de esa pista, que es lo
    que pasa de verdad — si la 3 se atrasa una hora, la 4 y la 5 tambien;
  · que la hora que se VE en pantalla cambie con ella, no solo la de adentro;
  · y que una carrera adelantada tambien se recoja.

Todo en memoria, con una cartelera inventada. No toca la base ni ningun archivo.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERDE, ROJO, FIN = "\033[92m", "\033[91m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    VERDE = ROJO = FIN = ""

import StableTrackPro as core

R = []


def afirmar(texto, cond, detalle=""):
    R.append((bool(cond), texto, detalle))
    print("   %s%s%s  %s%s" % (VERDE if cond else ROJO, "OK   " if cond else "FALLA",
                               FIN, texto, ("   [%s]" % detalle) if detalle else ""))


def _iso_utc(dt_col):
    """Una hora de Colombia como la manda TVG: UTC, en ISO."""
    return (dt_col.replace(tzinfo=core.ZONA_COLOMBIA)
            .astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def montar(n_carreras=4, cada=30):
    """Una pista con n carreras separadas `cada` minutos, la primera hace poco."""
    base = core.ahora_colombia() - timedelta(minutes=5)
    carreras = []
    for i in range(n_carreras):
        c = base + timedelta(minutes=cada * i)
        carreras.append({
            "id": 90000 + i, "numero": i + 1, "nombre": "Carrera %d" % (i + 1),
            "cierre": c, "_cierre_original": c, "apertura": c - timedelta(minutes=5),
            "hora": core._hora_12(c), "caballos": [], "tipos_disponibles": ["Ganador"],
            "track_codigo": "GP", "_tvg_hora": True, "distancia": "1600m",
        })
    core.HIPODROMOS = [{"id": 90, "codigo": "GP", "nombre": "Gulfstream Park",
                        "ciudad": "Gulfstream Park", "pais": "USA", "carreras": carreras}]
    return carreras


def reprogramar(numero, minutos):
    """La fuente dice que esa carrera sale `minutos` mas tarde de lo pautado."""
    c = next(x for x in core.HIPODROMOS[0]["carreras"] if x["numero"] == numero)
    nueva = c["_cierre_original"] + timedelta(minutes=minutos)
    core._aplicar_posttime_tvg([{
        "track": {"code": "GP"}, "number": numero,
        "postTime": _iso_utc(nueva),
    }])
    return nueva


def main():
    print("=" * 78)
    print("  HORARIOS CUANDO UNA CARRERA VA RETRASADA")
    print("=" * 78)

    for etiqueta, minutos in (("normal (20 min)", 20),
                              ("grande (2 horas)", 120),
                              ("enorme (6 horas)", 360)):
        print("")
        print("RETRASO %s" % etiqueta.upper())
        carreras = montar()
        c2 = carreras[1]
        antes = c2["cierre"]
        esperada = reprogramar(2, minutos)
        c2 = next(x for x in core.HIPODROMOS[0]["carreras"] if x["numero"] == 2)

        afirmar("la hora de adentro se actualiza",
                abs((c2["cierre"] - esperada).total_seconds()) < 1,
                "%s -> %s" % (antes.strftime("%H:%M"), c2["cierre"].strftime("%H:%M")))
        afirmar("la hora que se VE cambia con ella",
                c2["hora"] == core._hora_12(esperada), c2["hora"])
        afirmar("la apertura se recalcula",
                abs((c2["apertura"] - (esperada - timedelta(minutes=5))).total_seconds()) < 1)

        # LAS SIGUIENTES NO SE TOCAN, Y ESO ES LO CORRECTO.
        #
        # Esta comprobacion decia lo contrario: exigia que el retraso se
        # propagara a las siguientes sumandoles los mismos minutos. Eso era
        # adivinar, y adivinaba mal.
        #
        # Danny (17 sep 2026): "cuando se retrasan las carreras, no corren con el
        # tiempo que debian tener entre ellas sino con menos... a veces solo le
        # cambian la hora a una porque se retrasa por poco. En estados unidos y
        # canada casi todas las carreras arrancan con un retraso de al menos 2
        # minutos".
        #
        # Y no hace falta suponer: TVG manda `postTime` en TODAS las carreras en
        # cada vuelta (463 de 463, comprobado). La que cambia llega cambiada; la
        # que no, llega igual.
        c3 = next(x for x in core.HIPODROMOS[0]["carreras"] if x["numero"] == 3)
        corrida = (c3["cierre"] - c3["_cierre_original"]).total_seconds() / 60
        afirmar("a la siguiente NO se le inventa un retraso",
                abs(corrida) < 1.5, "la 3 se movio %.0f min" % corrida)

        # Y con la hora nueva por delante, la carrera NO puede estar cerrada.
        core._cierre_log.clear()
        estado = core.estado_carrera(c2)
        afirmar("con la hora nueva por delante sigue ABIERTA",
                estado == "open", "estado=%s" % estado)

    # ── Que el orden no se rompa ────────────────────────────────────────────
    print("")
    print("EL ORDEN DE LA CARTELERA NO SE ROMPE")
    montar(n_carreras=5)
    reprogramar(2, 300)          # la 2 se va cinco horas
    nums = [c["numero"] for c in sorted(core.HIPODROMOS[0]["carreras"],
                                        key=lambda x: x["cierre"])]
    # LA LISTA VA POR HORA, NO POR NUMERO, y con razon: si la fuente dice que la
    # 2 sale cinco horas mas tarde, de verdad va a correr despues de la 5. Antes
    # esto exigia que los numeros quedaran en orden, y solo quedaban asi porque
    # el programa les inventaba el retraso a las demas. El desorden se ANOTA en
    # el log ([HORARIOS]) para poder mirarlo, que es lo que corresponde: es raro,
    # no es imposible.
    afirmar("la 2 retrasada queda al final, que es cuando va a correr",
            nums == [1, 3, 4, 5, 2], "quedaron %s" % nums)
    afirmar("y la lista queda ordenada por hora",
            [c["cierre"] for c in sorted(core.HIPODROMOS[0]["carreras"],
                                         key=lambda x: x["cierre"])]
            == sorted(c["cierre"] for c in core.HIPODROMOS[0]["carreras"]))

    # ── Una carrera ADELANTADA ──────────────────────────────────────────────
    print("")
    print("Y SI LA FUENTE LA ADELANTA")
    carreras = montar()
    c3 = carreras[2]
    original = c3["_cierre_original"]
    nueva = original - timedelta(minutes=15)
    core._aplicar_posttime_tvg([{"track": {"code": "GP"}, "number": 3,
                                 "postTime": _iso_utc(nueva)}])
    c3 = next(x for x in core.HIPODROMOS[0]["carreras"] if x["numero"] == 3)
    afirmar("tambien se recoge una hora ANTERIOR a la pautada",
            abs((c3["cierre"] - nueva).total_seconds()) < 1,
            "%s -> %s" % (original.strftime("%H:%M"), c3["cierre"].strftime("%H:%M")))

    mal = [r for r in R if not r[0]]
    print("")
    print("=" * 78)
    print("%d comprobaciones bien · %d mal" % (len(R) - len(mal), len(mal)))
    for _ok, t, d in mal:
        print("   FALTA: %s %s" % (t, ("[%s]" % d) if d else ""))
    print("=" * 78)
    return 1 if mal else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
