# -*- coding: utf-8 -*-
"""CUANTO TARDA CADA FUENTE EN DECIR QUE UNA CARRERA CERRO.

Danny (6 sep 2026): "toma los hipodromos que salen en stake y lo comparas con el
cierre en tvg y twinspires para medir la diferencia de tiempo en cambiar el
estado de una carrera".

Se mide sobre las pistas QUE STAKE CUBRE, que son las unicas donde se puede
comparar a los tres. Stake es la referencia (0) porque es la senal rapida: lo que
interesa es cuanto MAS tardan los otros dos, que es exactamente lo que se pierde
en las pistas donde Stake no llega.

DE DONDE SALE CADA INSTANTE
  Stake        stake_cerradas.json   {(pista, num): epoch del cierre}
  TwinSpires   twinspires_off.json   off_desde: epoch del PRIMER "Off"
  TVG          tvg_off.json          off_desde: epoch del primer RO/SK

Los tres son el instante en que la fuente lo dijo, no en que el programa se
entero. Ninguno se toca: esto solo lee.

    python medir_fuentes.py           lo que haya acumulado hoy
    python medir_fuentes.py --seguir  se queda mirando y avisa de cada carrera

OJO CON LO QUE NO MIDE
  Una carrera solo entra si las dos fuentes que se comparan la vieron. Si
  TwinSpires nunca reporto esa pista, no cuenta — y eso es correcto: seria medir
  un retraso infinito y ensuciaria la media. El numero de carreras comparadas va
  siempre al lado del resultado, para saber cuanto pesa.
"""
import io
import json
import os
import re
import sqlite3
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERDE, AMAR, GRIS, FIN = "\033[92m", "\033[93m", "\033[90m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    VERDE = AMAR = GRIS = FIN = ""


def _norm(s):
    """El mismo aplanado de nombres que usa el programa para casar pistas."""
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _leer(ruta):
    try:
        with io.open(ruta, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _pistas_de_la_base():
    """{nombre_normalizado: codigo} y {codigo: nombre}, de la base."""
    por_nombre, por_codigo = {}, {}
    try:
        cn = sqlite3.connect("file:%s?mode=ro" % os.path.join(RAIZ, "stabletrack.db").replace("\\", "/"),
                             uri=True)
        for cod, nom in cn.execute("SELECT codigo, nombre FROM hipodromos"):
            if not cod:
                continue
            por_codigo[str(cod).upper()] = nom or cod
            n = _norm(nom)
            if n:
                por_nombre[n] = str(cod).upper()
        cn.close()
    except Exception:
        pass
    return por_nombre, por_codigo


def recoger():
    """{(codigo, numero): {"stake": epoch, "twinspires": epoch, "tvg": epoch}}"""
    por_nombre, por_codigo = _pistas_de_la_base()

    def _codigo_de(nombre_norm):
        if nombre_norm in por_nombre:
            return por_nombre[nombre_norm]
        # Los nombres varian entre fuentes ("gulfstreampark" / "gulfstream"), asi
        # que si no casa exacto se busca por contencion, con un minimo de largo
        # para que "fe" no case con cualquier cosa.
        if len(nombre_norm) >= 6:
            for n, c in por_nombre.items():
                if len(n) >= 6 and (n in nombre_norm or nombre_norm in n):
                    return c
        return None

    datos = {}

    def _poner(cod, num, fuente, ts):
        if not cod or num is None or not ts:
            return
        d = datos.setdefault((cod, int(num)), {})
        if fuente not in d or ts < d[fuente]:
            d[fuente] = float(ts)

    # ── Stake ───────────────────────────────────────────────────────────────
    for clave, ts in _leer(os.path.join(RAIZ, "stake_cerradas.json")).items():
        try:
            pista, num = str(clave).rsplit("|", 1)
        except ValueError:
            continue
        _poner(_codigo_de(_norm(pista)), num, "stake", ts)

    # ── TwinSpires ──────────────────────────────────────────────────────────
    ts_d = _leer(os.path.join(RAIZ, "twinspires_off.json"))
    for clave, ts in (ts_d.get("off_desde") or {}).items():
        try:
            pista, num = str(clave).rsplit("|", 1)
        except ValueError:
            continue
        _poner(_codigo_de(_norm(pista)), num, "twinspires", ts)

    # ── TVG (ya viene por codigo) ───────────────────────────────────────────
    tvg_d = _leer(os.path.join(RAIZ, "tvg_off.json"))
    for clave, ts in (tvg_d.get("off_desde") or {}).items():
        try:
            cod, num = str(clave).rsplit("|", 1)
        except ValueError:
            continue
        _poner(str(cod).upper(), num, "tvg", ts)

    return datos, por_codigo


def _mediana(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def informar(datos, por_codigo, detalle=12):
    # Solo las pistas que Stake cubre: son donde se puede comparar.
    con_stake = {k: v for k, v in datos.items() if "stake" in v}
    print("=" * 78)
    print("  CUANTO TARDA CADA FUENTE, comparado con Stake")
    print("=" * 78)
    print("  carreras con cierre de Stake: %d   (de %d en total)"
          % (len(con_stake), len(datos)))
    if not con_stake:
        print("")
        print("  Todavia no hay con que comparar. Stake tiene que haber cerrado")
        print("  alguna carrera hoy; se acumula solo durante la jornada.")
        print("=" * 78)
        return 0

    for fuente, etiqueta in (("twinspires", "TwinSpires"), ("tvg", "TVG")):
        difs = [v[fuente] - v["stake"] for v in con_stake.values() if fuente in v]
        print("")
        print("  %s%s%s" % (VERDE, etiqueta, FIN))
        if not difs:
            print("    sin datos: no coincidio en ninguna carrera con Stake")
            continue
        med = _mediana(difs)
        print("    carreras comparadas : %d" % len(difs))
        print("    mediana             : %+.1f s" % med)
        print("    media               : %+.1f s" % (sum(difs) / len(difs)))
        print("    mas rapido / lento  : %+.1f s  /  %+.1f s" % (min(difs), max(difs)))
        antes = sum(1 for d in difs if d < 0)
        if antes:
            print("    %sen %d carrera(s) llego ANTES que Stake%s" % (AMAR, antes, FIN))

    print("")
    print("  ULTIMAS CARRERAS, una por una (segundos respecto a Stake)")
    print("  %-28s %-4s %10s %10s" % ("pista", "c#", "TwinSpires", "TVG"))
    print("  " + "-" * 56)
    ordenadas = sorted(con_stake.items(), key=lambda kv: -kv[1]["stake"])[:detalle]
    for (cod, num), v in ordenadas:
        nom = (por_codigo.get(cod) or cod)[:28]
        d_ts = ("%+.0f" % (v["twinspires"] - v["stake"])) if "twinspires" in v else "—"
        d_tv = ("%+.0f" % (v["tvg"] - v["stake"])) if "tvg" in v else "—"
        print("  %-28s %-4s %10s %10s" % (nom, num, d_ts, d_tv))
    print("=" * 78)
    return 0


def main():
    seguir = "--seguir" in sys.argv
    if not seguir:
        datos, por_codigo = recoger()
        return informar(datos, por_codigo)

    print("Mirando... (Ctrl+C para parar). Avisa de cada carrera nueva.")
    vistas = set()
    try:
        while True:
            datos, por_codigo = recoger()
            for (cod, num), v in sorted(datos.items(), key=lambda kv: kv[1].get("stake", 0)):
                if (cod, num) in vistas or "stake" not in v:
                    continue
                if "twinspires" not in v and "tvg" not in v:
                    continue          # todavia puede llegar; se espera
                vistas.add((cod, num))
                nom = (por_codigo.get(cod) or cod)[:24]
                d_ts = ("%+.0fs" % (v["twinspires"] - v["stake"])) if "twinspires" in v else "—"
                d_tv = ("%+.0fs" % (v["tvg"] - v["stake"])) if "tvg" in v else "—"
                print("  %s  %-24s c%-3s  TwinSpires %-8s TVG %-8s"
                      % (time.strftime("%H:%M:%S"), nom, num, d_ts, d_tv), flush=True)
            time.sleep(10)
    except KeyboardInterrupt:
        print("")
        datos, por_codigo = recoger()
        return informar(datos, por_codigo)


if __name__ == "__main__":
    sys.exit(main())
