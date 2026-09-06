# -*- coding: utf-8 -*-
"""LO QUE SALE EN PANTALLA Y EN EL PDF ES EXACTAMENTE LO QUE HAY.

Danny (6 sep 2026): "asegurate de que todas las cosas salen como es, por ejemplo
que si yo pongo el historial entre unas fechas especificas y saco el log en pdf,
el log sale con los tickets entre esas fechas. Que salen siempre los cierres, los
tickets, etc".

Lo que se comprueba, y por que cada cosa:

  · LOS BORDES. Un ticket a las 00:00:00 del dia "desde" y otro a las 23:59:59
    del dia "hasta" tienen que SALIR — los dos dias van completos. Y uno de un
    segundo antes o despues, no. Ahi es donde se equivoca todo el mundo: un
    "hasta" mal hecho se come el ultimo dia entero.

  · QUE NO FALTE NINGUNO. No basta con que los que salen esten dentro del rango;
    hace falta que salgan TODOS los que estan dentro. Se compara contra la
    cuenta hecha aparte, sin pasar por el filtro.

  · QUE EL PDF DIGA LO MISMO QUE LA PANTALLA. Los dos salen de
    `_tickets_filtrados()`, asi que aca se comprueba que sigan saliendo del mismo
    sitio: el dia que alguien le ponga su propio filtro al PDF, esto se entera.

  · QUE UNA FECHA ILEGIBLE NO ESCONDA UN TICKET. `_parse_fecha_ticket` devolvia
    datetime.min, y con eso el filtro "desde" borraba el ticket del historial y
    del PDF sin decir nada. Un ticket invisible es lo peor que puede pasar en un
    sistema de dinero.

  · QUE NO SE MEZCLEN LAS CAJAS. El historial de una caja no puede traer tickets
    de otra.

No toca nada: todo corre sobre tickets inventados en memoria.
"""
import io
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERDE, ROJO, FIN = "\033[92m", "\033[91m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    VERDE = ROJO = FIN = ""

import StableTrackPro as core

RESULTADOS = []


def afirmar(texto, condicion, detalle=""):
    RESULTADOS.append((bool(condicion), texto, detalle))
    print("   %s%s%s  %s%s" % (VERDE if condicion else ROJO,
                               "OK   " if condicion else "FALLA",
                               FIN, texto, ("   [%s]" % detalle) if detalle else ""))


class _Var:
    """Lo mínimo de un tk.StringVar, para no tener que abrir una ventana."""

    def __init__(self, v=""):
        self._v = v

    def get(self):
        return self._v

    def set(self, v):
        self._v = v


class _CajaFalsa(core.DataManagerMixin):
    """Una caja con los tickets que le pongamos, sin interfaz.

    Se hereda de DataManagerMixin, que es donde vive el filtro de verdad, para
    probar EL MISMO codigo que corre en el programa: si alguien cambia el filtro,
    esto se entera.
    """

    def __init__(self, tickets, caja_id=1):
        self.tickets = tickets
        self.caja_id = caja_id
        self._var_buscar_hist = _Var("")
        self._var_hist_desde = _Var("")
        self._var_hist_hasta = _Var("")
        self._var_hist_estado = _Var("Todos")
        self._var_hist_hip = _Var("Todos")


def ticket(tid, cuando, caja_id=1, **extra):
    t = {"id": tid, "codigo": "CAJ001-%04d" % tid, "tipo": "Ganador",
         "hipodromo": "Gulfstream", "fecha": cuando, "caja_id": caja_id,
         "monto": 1000, "total_apuesta": 1000, "premio": 0,
         "resultado": "pendiente", "cobrado": 0, "anulado": 0}
    t.update(extra)
    return t


def main():
    print("=" * 78)
    print("  LO QUE SALE ES LO QUE HAY — historial y PDF entre fechas")
    print("=" * 78)

    # ── 1. Los bordes del rango ─────────────────────────────────────────────
    print()
    print("1. LOS DOS DIAS DEL RANGO VAN COMPLETOS")
    tickets = [
        ticket(1, "2026-09-01 23:59:59"),   # un segundo antes: fuera
        ticket(2, "2026-09-02 00:00:00"),   # primer instante del "desde": DENTRO
        ticket(3, "2026-09-03 12:30:00"),   # en medio: dentro
        ticket(4, "2026-09-04 23:59:59"),   # ultimo instante del "hasta": DENTRO
        ticket(5, "2026-09-05 00:00:00"),   # un segundo despues: fuera
    ]
    caja = _CajaFalsa(tickets)
    caja._var_hist_desde.set("02/09/2026")
    caja._var_hist_hasta.set("04/09/2026")
    salen = {t["id"] for t in caja._tickets_filtrados()}
    afirmar("el primer instante del dia 'desde' SALE", 2 in salen)
    afirmar("el ultimo instante del dia 'hasta' SALE (el dia va completo)", 4 in salen)
    afirmar("un segundo antes del rango NO sale", 1 not in salen)
    afirmar("un segundo despues del rango NO sale", 5 not in salen)
    afirmar("salen exactamente los tres del rango", salen == {2, 3, 4},
            "salieron %s" % sorted(salen))

    # ── 2. No falta ninguno ─────────────────────────────────────────────────
    print()
    print("2. NO FALTA NINGUNO DE LOS QUE ESTAN DENTRO")
    muchos = []
    for i in range(60):
        dia = datetime(2026, 9, 1) + timedelta(hours=i * 7)
        muchos.append(ticket(100 + i, dia.strftime("%Y-%m-%d %H:%M:%S")))
    caja = _CajaFalsa(muchos)
    caja._var_hist_desde.set("05/09/2026")
    caja._var_hist_hasta.set("10/09/2026")
    desde = datetime(2026, 9, 5)
    hasta = datetime(2026, 9, 11)
    esperados = {t["id"] for t in muchos
                 if desde <= datetime.strptime(t["fecha"], "%Y-%m-%d %H:%M:%S") < hasta}
    salen = {t["id"] for t in caja._tickets_filtrados()}
    afirmar("salen TODOS los del rango y solo esos", salen == esperados,
            "esperados %d, salieron %d" % (len(esperados), len(salen)))

    # ── 3. El PDF sale de la misma lista que la pantalla ────────────────────
    print()
    print("3. EL PDF Y LA PANTALLA SALEN DEL MISMO SITIO")
    fuente = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "StableTrackPro.py"), encoding="utf-8").read()
    cuerpo = fuente.split("def _exportar_log_pdf", 1)[1][:1500]
    afirmar("el PDF del log usa _tickets_filtrados()",
            "_tickets_filtrados()" in cuerpo)
    cuerpo_c = fuente.split("def _exportar_cierre_caja_pdf", 1)[1][:2500]
    afirmar("el PDF del cierre de caja tambien filtra por lo mismo",
            "_tickets_filtrados()" in cuerpo_c or "filtrados" in cuerpo_c)

    # ── 4. Una fecha ilegible NO esconde el ticket ──────────────────────────
    print()
    print("4. UN TICKET CON LA FECHA RARA SE VE IGUAL, NO DESAPARECE")
    raros = [
        ticket(200, "2026-09-03 10:00:00"),
        ticket(201, "no es una fecha"),
        ticket(202, ""),
    ]
    caja = _CajaFalsa(raros)
    caja._var_hist_desde.set("01/09/2026")
    caja._var_hist_hasta.set("30/09/2026")
    salen = {t["id"] for t in caja._tickets_filtrados()}
    afirmar("con la fecha ilegible, el ticket SIGUE saliendo", 201 in salen)
    afirmar("sin fecha, el ticket SIGUE saliendo", 202 in salen)
    afirmar("y el normal tambien", 200 in salen)

    # ── 5. Ordenar no revienta ni pierde nada ───────────────────────────────
    print()
    print("5. ORDENAR NO PIERDE NI REVIENTA")
    try:
        caja = _CajaFalsa(raros)
        ordenados = caja._tickets_filtrados()
        afirmar("con fechas raras mezcladas, ordena sin reventar",
                len(ordenados) == 3, "%d de 3" % len(ordenados))
    except Exception as e:
        afirmar("con fechas raras mezcladas, ordena sin reventar", False, repr(e))

    # ── 6. Las cajas no se mezclan ──────────────────────────────────────────
    print()
    print("6. EL HISTORIAL DE UNA CAJA NO TRAE TICKETS DE OTRA")
    mezcla = [ticket(300, "2026-09-03 10:00:00", caja_id=1),
              ticket(301, "2026-09-03 11:00:00", caja_id=2),
              ticket(302, "2026-09-03 12:00:00", caja_id=1)]
    caja = _CajaFalsa(mezcla, caja_id=1)
    salen = {t["id"] for t in caja._tickets_filtrados()}
    afirmar("solo salen los de esta caja", salen == {300, 302},
            "salieron %s" % sorted(salen))

    # ── 7. Sin fechas puestas, salen todos ──────────────────────────────────
    print()
    print("7. SIN FILTRO DE FECHAS, SALEN TODOS")
    caja = _CajaFalsa(tickets)
    afirmar("los cinco salen cuando no hay rango",
            len(caja._tickets_filtrados()) == 5,
            "%d de 5" % len(caja._tickets_filtrados()))

    # ── Informe ─────────────────────────────────────────────────────────────
    mal = [r for r in RESULTADOS if not r[0]]
    print()
    print("=" * 78)
    print("%d comprobaciones bien · %d mal" % (len(RESULTADOS) - len(mal), len(mal)))
    for _ok, texto, det in mal:
        print("   FALTA: %s %s" % (texto, ("[%s]" % det) if det else ""))
    print("=" * 78)
    return 1 if mal else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
