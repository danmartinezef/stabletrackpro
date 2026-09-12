# -*- coding: utf-8 -*-
"""CUANTO TARDA CADA FUENTE EN DECIR QUE UNA CARRERA CERRO.

Danny (6 sep 2026): "no entiendo que tan dificil puede ser simplemente ponerle un
timestamp a cuando cada uno cambia de estado y asi determinar la diferencia de
tiempo y ya".

Tiene razon, y la primera version de esto se complico de mas: reutilizaba las
marcas de tiempo que cada archivo trae DENTRO, sin poder comprobar que las tres
significaran lo mismo. El resultado contradecia lo que Danny ve todos los dias
(Stake ~2 s, TwinSpires ~14 s), o sea que estaba mal.

ASI QUE NO SE USA NINGUNA MARCA AJENA. Este programa mira los tres archivos cada
segundo y, la primera vez que ve una carrera cerrada en uno de ellos, apunta SU
PROPIO reloj. Los tres instantes salen del mismo reloj y miden lo mismo: cuando
se entero ESTA maquina. La resta ya es la respuesta.

    Stake        stake_cerradas.json   la carrera aparece en el archivo
    TwinSpires   twinspires_off.json   su estado pasa a Off/Closed
    TVG          tvg_off.json          aparece en la lista de cerradas

    python medir_fuentes.py             mira hasta que lo pares (Ctrl+C)
    python medir_fuentes.py --minutos 30

No escribe nada en el sistema: solo lee y saca el informe por pantalla.
"""
import io
import json
import os
import re
import sqlite3
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERDE, AMAR, FIN = "\033[92m", "\033[93m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    VERDE = AMAR = FIN = ""

INTERVALO = 1.0          # cada cuanto se miran los archivos


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _leer(nombre):
    try:
        with io.open(os.path.join(RAIZ, nombre), encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:
        return {}


def _pistas():
    """{nombre_normalizado: codigo} y {codigo: nombre}."""
    por_nombre, por_codigo = {}, {}
    try:
        cn = sqlite3.connect("file:%s?mode=ro"
                             % os.path.join(RAIZ, "stabletrack.db").replace("\\", "/"), uri=True)
        for cod, nom in cn.execute("SELECT codigo, nombre FROM hipodromos"):
            if cod:
                por_codigo[str(cod).upper()] = nom or cod
                if _norm(nom):
                    por_nombre[_norm(nom)] = str(cod).upper()
        cn.close()
    except Exception:
        pass
    return por_nombre, por_codigo


class Medidor:
    def __init__(self):
        self.por_nombre, self.por_codigo = _pistas()
        self.visto = {}          # (cod, num) -> {fuente: instante en que LO VI}

    def _codigo(self, nombre_norm):
        if nombre_norm in self.por_nombre:
            return self.por_nombre[nombre_norm]
        if len(nombre_norm) >= 6:
            for n, c in self.por_nombre.items():
                if len(n) >= 6 and (n in nombre_norm or nombre_norm in n):
                    return c
        return None

    def _anotar(self, cod, num, fuente, ahora):
        """Apunta MI reloj la primera vez que veo esta carrera cerrada aqui."""
        if not cod or num is None:
            return None
        d = self.visto.setdefault((cod, int(num)), {})
        if fuente in d:
            return None
        d[fuente] = ahora
        return (cod, int(num))

    def mirar(self):
        """Una pasada. Devuelve las carreras que acaban de completar el trio."""
        ahora = time.time()
        nuevas = []

        for clave in _leer("stake_cerradas.json"):
            try:
                pista, num = str(clave).rsplit("|", 1)
            except ValueError:
                continue
            r = self._anotar(self._codigo(_norm(pista)), num, "stake", ahora)
            if r:
                nuevas.append(r)

        for pista, carreras in (_leer("twinspires_off.json").get("pistas") or {}).items():
            cod = self._codigo(_norm(pista))
            for num, estado in (carreras or {}).items():
                if str(estado) in ("Off", "Closed"):
                    r = self._anotar(cod, num, "twinspires", ahora)
                    if r:
                        nuevas.append(r)

        for clave in (_leer("tvg_off.json").get("off_desde") or {}):
            try:
                cod, num = str(clave).rsplit("|", 1)
            except ValueError:
                continue
            r = self._anotar(str(cod).upper(), num, "tvg", ahora)
            if r:
                nuevas.append(r)

        return nuevas

    def informe(self):
        # Solo sirven las que Stake vio: es la referencia.
        utiles = {k: v for k, v in self.visto.items() if "stake" in v and len(v) > 1}
        print("")
        print("=" * 74)
        print("  DIFERENCIA DE TIEMPO, medida con un solo reloj")
        print("=" * 74)
        print("  carreras vistas por Stake y por alguien mas: %d" % len(utiles))
        if not utiles:
            print("")
            print("  Todavia no hay ninguna. Hace falta que una carrera cierre")
            print("  MIENTRAS esto esta mirando: lo que ya estaba cerrado al")
            print("  arrancar no cuenta, porque de eso no se sabe cuando paso.")
            print("=" * 74)
            return 0
        for fuente, etiqueta in (("twinspires", "TwinSpires"), ("tvg", "TVG")):
            difs = sorted(v[fuente] - v["stake"] for v in utiles.values() if fuente in v)
            print("")
            print("  %s%s%s frente a Stake" % (VERDE, etiqueta, FIN))
            if not difs:
                print("    sin coincidencias todavia")
                continue
            n = len(difs)
            med = difs[n // 2] if n % 2 else (difs[n // 2 - 1] + difs[n // 2]) / 2
            print("    carreras   : %d" % n)
            print("    mediana    : %+.1f s" % med)
            print("    media      : %+.1f s" % (sum(difs) / n))
            print("    rango      : %+.1f s  a  %+.1f s" % (difs[0], difs[-1]))
            antes = sum(1 for d in difs if d < -1)
            if antes:
                print("    %s%d llegaron ANTES que Stake%s" % (AMAR, antes, FIN))
        print("=" * 74)
        return 0


def main():
    minutos = 0
    if "--minutos" in sys.argv:
        try:
            minutos = float(sys.argv[sys.argv.index("--minutos") + 1])
        except Exception:
            minutos = 0

    m = Medidor()
    m.mirar()          # foto inicial: lo que YA estaba cerrado no cuenta
    base = dict(m.visto)
    print("Mirando los tres archivos cada segundo. Ctrl+C para el informe.")
    print("(las %d carreras ya cerradas al arrancar no cuentan)" % len(base))
    print("")
    fin = time.time() + minutos * 60 if minutos else None
    contadas = set()
    try:
        while True:
            for cod, num in m.mirar():
                if (cod, num) in base:
                    continue
                v = m.visto[(cod, num)]
                if len(v) < 2 or (cod, num) in contadas:
                    continue
                contadas.add((cod, num))
                nom = (m.por_codigo.get(cod) or cod)[:26]
                partes = []
                for f, et in (("stake", "Stake"), ("twinspires", "TwinSpires"), ("tvg", "TVG")):
                    if f in v:
                        d = v[f] - v.get("stake", v[f])
                        partes.append("%s %+.1fs" % (et, d))
                print("  %s  %-26s c%-3s  %s"
                      % (time.strftime("%H:%M:%S"), nom, num, "  ".join(partes)), flush=True)
            if fin and time.time() > fin:
                break
            time.sleep(INTERVALO)
    except KeyboardInterrupt:
        pass
    # Solo se informa de lo que ocurrio MIENTRAS mirabamos.
    m.visto = {k: v for k, v in m.visto.items() if k not in base}
    return m.informe()


if __name__ == "__main__":
    sys.exit(main())
