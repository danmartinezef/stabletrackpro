"""RED DE CIERRES, aparte del servidor central (Danny, 20 nov 2026).

Churchill 1 quedo abierta 5 minutos con NYRA diciendo que habia salido, y no se
pudo probar del todo por que el central no la cerro. Danny: "una carrera no puede
nunca quedar abierta"; "haz lo que tu consideres correcto pero prevee los problemas
posibles". Este programa NO depende del central: si el central se traba, la red lo
cubre.

Cada 0,3 s, para cada carrera de EE.UU./Canada de hoy que el central tiene ABIERTA:
  - Stake dijo "Closed"                         -> salio
  - NYRA la vio salir (no antes de SU hora)     -> salio
  - TwinSpires "Off"/"Closed" (no mas de 2 min antes de la hora mas temprana)
                                                -> salio
Son las mismas fuentes y los mismos filtros del central (TVG no: su estado en vivo
solo lo tiene el proceso del central). Si alguna dice que salio y el central la
sigue dando abierta 2 s despues, se cierra A MANO (cierres_manuales.json, la misma
via que el cierre del dueno), se anota en /home/azureuser/vigilancia/red_cierres.log
y avisa por Telegram.

Con --seco no cierra nada: dice que habria hecho (para probar).
"""
import sys, os, json, time, sqlite3
from datetime import datetime, timezone, timedelta

ST = os.path.dirname(os.path.abspath(__file__)) if os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "StableTrackPro.py")) else "/home/azureuser/st"
sys.path.insert(0, ST)
os.chdir(ST)
import StableTrackPro as core

SECO = "--seco" in sys.argv
LOG = "/home/azureuser/vigilancia/red_cierres.log"
MAN = os.path.join(ST, "cierres_manuales.json")
VER = os.path.join(ST, "veredictos.json")
GRACIA = 2.0


def anota(txt):
    linea = "%s %s" % (core.ahora_colombia().strftime("%Y-%m-%d %H:%M:%S"), txt)
    if SECO:
        print(linea)
        return
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def cargar():
    """Pistas de EE.UU./Canada y sus carreras de hoy (de la base)."""
    hoy = core.ahora_colombia().strftime("%Y-%m-%d")
    c = sqlite3.connect(os.path.join(ST, "stabletrack.db"))
    hs = {}
    car = {}
    for cid, cod, nom, pais, num, hu in c.execute(
            "SELECT c.id, h.codigo, h.nombre, h.pais, c.numero, c.hora_utc FROM carreras c "
            "JOIN hipodromos h ON h.id=c.id_hipodromo WHERE c.fecha=? AND h.pais IN ('USA','CA')", (hoy,)):
        hs.setdefault(cod, {"codigo": cod, "nombre": nom, "pais": pais, "carreras": []})
        try:
            pau = datetime.fromisoformat(hu).timestamp() if hu else None
        except Exception:
            pau = None
        car[(cod, int(num))] = (cid, pau)
    c.close()
    core.HIPODROMOS[:] = list(hs.values())
    return car


def nyra_salio(cod, num, pau):
    if not core._nyra_activa():
        return None
    core._nyra_cargar()
    clave = core._nyra_clave_de(cod)
    if not clave or pau is None:
        return None
    dia = datetime.fromtimestamp(pau, core.ZONA_COLOMBIA).strftime("%Y-%m-%d")
    d = (core._nyra.get("carreras") or {}).get("%s|%s|%s" % (clave, num, dia))
    if not d:
        return None
    t = float(d.get("t") or 0)
    p = d.get("p")
    if p:
        pe = datetime.strptime(str(p)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        if t < pe:
            return None          # NYRA cerrando sus apuestas antes de su hora: no es salida
    return t


def cerrar_a_mano(cid):
    try:
        d = json.load(open(MAN, encoding="utf-8"))
        if not isinstance(d, dict):
            d = {}
    except Exception:
        d = {}
    d["db:%s" % cid] = datetime.now().isoformat(timespec="seconds")
    tmp = MAN + ".tmp_red"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, MAN)


def vuelta(car, visto, hechas):
    try:
        ver = json.load(open(VER, encoding="utf-8"))
    except Exception:
        return
    if time.time() - float(ver.get("ts") or 0) > 60:
        return                    # el central no esta publicando: no se decide a ciegas
    ver = ver.get("carreras") or {}
    ahora = time.time()
    for (cod, num), (cid, pau) in car.items():
        k = "%s|%s" % (cod, num)
        if cid in hechas:
            continue
        v = ver.get(k)
        if not v or v.get("e") == "c":
            visto.pop(k, None)
            continue
        if core._carrera_suspendida(cod, num):
            continue
        horas = [x for x in (pau, v.get("h")) if x]
        temprana = min(horas) if horas else None
        fuente = None
        # Ni Stake ni nadie cuenta mas de 2 min antes de la hora mas temprana: las
        # cerradas de Stake van sin fecha y las de anoche cerraron Lone Star 7-9 de
        # hoy a las 00:34 (21 nov 2026).
        if not temprana or ahora < temprana - 120:
            visto.pop(k, None)
            continue
        if core._stake_esta_cerrada(cod, num):
            fuente = "Stake"
        elif nyra_salio(cod, num, pau):
            fuente = "NYRA"
        elif temprana and ahora >= temprana - 120 and core._ts_esta_off(cod, num):
            fuente = "TwinSpires"
        if not fuente:
            visto.pop(k, None)
            continue
        t0 = visto.setdefault(k, ahora)
        if ahora - t0 < GRACIA:
            continue
        hechas.add(cid)
        hora_txt = datetime.fromtimestamp(temprana, core.ZONA_COLOMBIA).strftime("%H:%M") if temprana else "?"
        anota("CERRADA A MANO %s (db:%s): %s la vio salir y el central la tenia ABIERTA %.1f s despues (hora %s)"
              % (k, cid, fuente, ahora - t0, hora_txt))
        if not SECO:
            cerrar_a_mano(cid)
            try:
                pista = next((h.get("nombre") for h in core.HIPODROMOS if h.get("codigo") == cod), cod)
                core.notificar_evento("sistema", "\U0001f6df CARRERA CERRADA POR LA RED DE RESPALDO\n%s, carrera %s: "
                                      "%s ya la vio arrancar y el servidor la seguia teniendo abierta, asi que la red "
                                      "la cerro a mano. Desde ya no se venden tickets de esa carrera. Quiere decir "
                                      "que el servidor fallo en cerrarla solo: hay que revisar por que."
                                      % (pista, num, fuente))
            except Exception:
                pass


if __name__ == "__main__":
    car = cargar()
    t_car = time.time()
    visto, hechas = {}, set()
    if SECO:
        for _ in range(int(GRACIA / 0.3) + 3):
            vuelta(car, visto, hechas)
            time.sleep(0.3)
        print("seco: %d carreras de EE.UU./Canada hoy, %d habria cerrado" % (len(car), len(hechas)))
        sys.exit(0)
    anota("INICIO red de cierres (Stake, NYRA y TwinSpires; todas las pistas de EE.UU./Canada)")
    while True:
        try:
            if time.time() - t_car > 120:
                car = cargar()
                t_car = time.time()
            vuelta(car, visto, hechas)
        except Exception as e:
            anota("error %r" % (e,))
            time.sleep(2)
        time.sleep(0.3)
