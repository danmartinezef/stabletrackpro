"""QUÉ DA CADA FUENTE, y si llegamos a ella.

Danny pidió comprobar si todas las fuentes dan lo mismo, cuál llega primero y
cuál es más consistente — para saber si hacen falta todas y de dónde conviene
sacar cada cosa.

Distingue tres cosas que hoy el programa confunde, todas terminando en cero:
  · NO LLEGO   → problema de red/DNS/bloqueo. Es una falla que hay que atender.
  · SIN DATOS  → la fuente responde pero no tiene cartelera todavía. Es normal.
  · OK         → responde y trae datos.

Esa distinción es la que me hizo concluir mal el 14 ago 2026: TVG devolvía cero
y di por hecho que no había carreras, cuando en realidad el DNS del proveedor no
resolvía su dominio.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# OJO: nada de llamar a un campo "estado": choca con el estado de la
# consulta (OK / SIN DATOS / NO LLEGO) y lo pisaba con False.
CAMPOS = ["hipodromos", "carreras", "hora", "caballos", "cotizacion",
          "estado_carrera", "dividendos"]


def _vacio(nombre):
    d = {c: False for c in CAMPOS}
    d.update({"fuente": nombre, "estado": "NO LLEGO", "detalle": "", "ms": 0,
              "n_hip": 0, "n_car": 0})
    return d


def probar_tvg():
    r = _vacio("TVG")
    t0 = time.perf_counter()
    try:
        import StableTrackPro as core
        hips, _ = core._cargar_desde_tvg()
    except Exception as e:
        r["detalle"] = f"{type(e).__name__}: {str(e)[:60]}"
        return r
    r["ms"] = int((time.perf_counter() - t0) * 1000)
    if hips is None:
        r["detalle"] = "la lectura devolvió None (no se pudo consultar)"
        return r
    if not hips:
        r["estado"] = "SIN DATOS"
        return r
    r["estado"] = "OK"
    r["n_hip"] = len(hips)
    r["n_car"] = sum(len(h.get("carreras", [])) for h in hips)
    r["hipodromos"] = True
    r["carreras"] = r["n_car"] > 0
    for h in hips:
        for c in h.get("carreras", []):
            if c.get("hora"):
                r["hora"] = True
            cabs = c.get("caballos") or []
            if cabs:
                r["caballos"] = True
                if any(x.get("odds") or x.get("odds_str") for x in cabs):
                    r["cotizacion"] = True
    r["estado_carrera"] = True
    return r


def probar_hrn():
    r = _vacio("Horse Racing Nation")
    t0 = time.perf_counter()
    try:
        # Ruta RELATIVA (antes hardcodeada a C:\Users\ASUS\...): las carpetas
        # stabletrack\ y STScrap\ son hermanas.
        sys.path.insert(0, os.path.normpath(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "STScrap", "stabletrack_scraper")))
        import scraper_hrn as hrn
        tracks = hrn.get_tracks()
    except Exception as e:
        r["detalle"] = f"{type(e).__name__}: {str(e)[:60]}"
        return r
    r["ms"] = int((time.perf_counter() - t0) * 1000)
    if not tracks:
        r["estado"] = "SIN DATOS"
        return r
    r["estado"] = "OK"
    r["n_hip"] = len(tracks)
    r["hipodromos"] = True
    # Se prueba UNA pista, no las 104: solo interesa saber QUÉ trae.
    import datetime
    hoy = datetime.date.today().isoformat()
    for t in tracks[:6]:
        try:
            cs = hrn.get_entries(hoy, t["codigo"])
        except Exception:
            continue
        if not cs:
            continue
        r["n_car"] += len(cs)
        r["carreras"] = True
        for c in cs:
            if c.get("hora"):
                r["hora"] = True
            for cab in (c.get("caballos") or []):
                r["caballos"] = True
                if cab.get("odds"):
                    r["cotizacion"] = True
        break
    return r


def _estado(nombre):
    """El archivo de estado, DONDE VIVE EL PROGRAMA.

    Estaba tomado como "al lado de este archivo", y corriendo desde una copia de
    trabajo (un worktree de git) eso apunta a una carpeta donde esos archivos no
    existen: la auditoria daba "Stake y TwinSpires NO LLEGO" con las dos leyendo
    perfectamente. Un control que no encuentra lo que mira no dice "no se", dice
    "esta roto", y eso es peor que no tenerlo.

    Se busca primero en la carpeta del programa (tres niveles arriba cuando se
    corre desde un worktree) y, si no, al lado.
    """
    aqui = os.path.dirname(os.path.abspath(__file__))
    proyecto = os.path.dirname(os.path.dirname(os.path.dirname(aqui)))
    for base in (proyecto, aqui):
        ruta = os.path.join(base, nombre)
        if os.path.exists(ruta):
            return ruta
    return os.path.join(aqui, nombre)


def probar_archivo(nombre, ruta, campo_estado=True):
    """Fuentes que llegan por archivo (Stake, TwinSpires): se mira qué tan fresco
    está y qué trae."""
    import json
    r = _vacio(nombre)
    if not os.path.exists(ruta):
        r["detalle"] = "su daemon nunca escribió el archivo"
        return r
    edad = time.time() - os.path.getmtime(ruta)
    try:
        d = json.load(open(ruta, encoding="utf-8"))
    except Exception as e:
        r["detalle"] = f"archivo ilegible: {type(e).__name__}"
        return r
    r["ms"] = int(edad * 1000)
    r["detalle"] = f"escrito hace {int(edad)}s"
    if edad > 900:
        r["estado"] = "SIN DATOS"
        r["detalle"] += " (viejo: su daemon no está reportando)"
        return r
    r["estado"] = "OK"
    pistas = d.get("pistas") if isinstance(d, dict) else None
    if isinstance(pistas, dict):
        r["n_hip"] = len(pistas)
        r["n_car"] = sum(len(v) for v in pistas.values() if isinstance(v, dict))
    elif isinstance(pistas, list):
        r["n_hip"] = len(pistas)
    r["hipodromos"] = r["n_hip"] > 0
    r["carreras"] = r["n_car"] > 0
    if campo_estado:
        r["estado_carrera"] = True
    return r


def main():
    print("=" * 78)
    print("QUE DA CADA FUENTE — y si llegamos a ella")
    print("=" * 78)
    print()

    filas = [probar_tvg(), probar_hrn()]
    filas.append(probar_archivo("TwinSpires", _estado("twinspires_off.json")))
    filas.append(probar_archivo("Stake", _estado("stake_pistas.json")))
    # FANDUEL NO SE MIRA: NO ES UNA FUENTE NUESTRA.
    #
    # Se quito del programa el 20 ago 2026 —"FanDuel NO ES UNA FUENTE", esta
    # anotado en StableTrackPro.py— porque da lo mismo que TVG y no aporta nada.
    # Danny lo confirmo el 30 ago 2026: "FanDuel es el mismo TVG, no nos anade
    # nada y por eso no vamos a usarlo".
    #
    # Pero esta auditoria siguio sondeandolo, y como su daemon no lo lanza nadie,
    # salia "NO LLEGO" en cada revision. Es un rojo por algo que decidimos no usar,
    # y un rojo falso hace desconfiar de los rojos de verdad — el mismo motivo por
    # el que se arreglo el semaforo de TVG.
    #
    # El daemon_fanduel.py se deja donde esta por si algun dia cambia la decision.

    print("%-22s %-10s %6s %6s %8s" % ("FUENTE", "ESTADO", "HIPOD", "CARR", "TIEMPO"))
    print("-" * 78)
    for f in filas:
        print("%-22s %-10s %6d %6d %6d ms   %s" %
              (f["fuente"], f["estado"], f["n_hip"], f["n_car"], f["ms"],
               f["detalle"][:28]))

    print()
    print("QUE INFORMACION TRAE CADA UNA")
    print("-" * 78)
    print("%-22s %-11s %-9s %-6s %-10s %s" %
          ("FUENTE", "HIPODROMOS", "CARRERAS", "HORA", "CABALLOS", "ESTADO CARR"))
    for f in filas:
        print("%-22s %-11s %-9s %-6s %-10s %s" %
              (f["fuente"],
               "si" if f["hipodromos"] else "-",
               "si" if f["carreras"] else "-",
               "si" if f["hora"] else "-",
               "si" if f["caballos"] else "-",
               "si" if f["cotizacion"] else "-",
               ))

    print()
    llegamos = [f for f in filas if f["estado"] == "OK"]
    print(f"Fuentes que responden: {len(llegamos)} de {len(filas)}")
    caidas = [f["fuente"] for f in filas if f["estado"] == "NO LLEGO"]
    if caidas:
        print("NO SE LLEGA a:", ", ".join(caidas))
    return 1 if caidas else 0


if __name__ == "__main__":
    # QUE LA SALIDA DIGA LA VERDAD.
    #
    # Esto terminaba en 0 pasara lo que pasara. Metido en cualquier comprobacion
    # automatica —el hook de pre-commit, por ejemplo— la auditoria PASABA MIENTRAS
    # FALLABA. El 6 sep 2026 cinco de las siete estaban asi, y varias llevaban
    # semanas reventando a mitad sin que nadie se enterara.
    try:
        sys.exit(main() or 0)
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
