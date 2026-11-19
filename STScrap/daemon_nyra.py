"""Lector de NYRA Bets: cuando SALE cada carrera (de todos los paises que tiene).

Danny (14 nov 2026): buscar fuentes para las pistas que no estan en Stake y ver
si cierran antes que TVG y TwinSpires. Medido ese dia: NYRA avisa la salida real
15-25 s antes que TVG en pistas sin Stake, y a la par de Stake donde lo hay.

COMO: escucha la misma conexion en vivo (websocket) que usa la pagina de NYRA,
sin cuenta. Al conectar llega el estado de TODAS las carreras, y despues cada
cambio en el momento. Preguntar a su API cada pocos segundos NO sirve: contesta
"429 Too Many Requests". Para saber que carrera es cada raceId se le pide la
lista UNA vez cada 10 minutos.

ESCRIBE `nyra_off.json` en la carpeta del programa:
    {"ts": epoch, "carreras": {"<PAIS>:<pista normalizada>|<numero>|<AAAA-MM-DD>":
     {"t": epoch de la salida, "e": estado, "p": salida pautada de NYRA (UTC)}}}
La FECHA es el dia, en hora de Colombia, de la salida pautada. Sin ella la
Northfield 12 de anoche cerraba la Northfield 12 de hoy (Danny, 16 nov 2026).
El PAIS es el codigo de dos letras de NYRA (US, CA, FR, ZA, AU...).
Estados de NYRA: 1 abierta, 2 aplazada, 3 corriendo, 4 terminada, 5 oficial,
6 cancelada, 7 cerrada. "Salio" = paso de 1 a 3, 4, 5 o 7 (6 no: cancelada).
"""
import json, os, random, re, string, sys, time, uuid, urllib.parse, urllib.request
import websocket
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

APP_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
OUT_PATH = os.path.join(APP_DIR, "nyra_off.json")
sys.path.insert(0, APP_DIR)
from identidad import normalizar_pista  # el mismo nombre normalizado que usa el programa

WS = "wss://brk0201-pbg-aapi-webservice.nyrabets.com/AAPI/%03d/%s/websocket"
IAPI = "https://brk0201-iapi-webservice.nyrabets.com/"
HDR = {"version": 2, "fragmentLanguage": "Javascript", "fragmentVersion": "", "clientIdentifier": "nyra.1b"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124"
COLOMBIA = ZoneInfo("America/Bogota")


def fecha_colombia(post_time):
    """'2026-11-17T03:25:00Z' -> '2026-11-16' (el dia en Colombia). '' si no hay."""
    try:
        t = datetime.strptime(str(post_time)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        return t.astimezone(COLOMBIA).strftime("%Y-%m-%d")
    except Exception:
        return ""
SALIO = {3, 4, 5, 7}
RECONECTAR_SEG = 15 * 60


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def _pedir(pag, cuerpo):
    datos = urllib.parse.urlencode({"request": json.dumps(dict(cuerpo, header=HDR))}).encode()
    req = urllib.request.Request(IAPI + pag, data=datos, headers={
        "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    return json.loads(urllib.request.urlopen(req, timeout=20).read())


def nombre_de_pista(n, pais=""):
    """'Meadowlands (H)' -> 'meadowlands'; 'Los Alamitos QH' -> 'losalamitos';
    'FR Marseille-Borely (H)' -> 'marseilleborely' (fuera el pais de adelante)."""
    n = str(n or "")
    m = re.match(r"^([A-Z]{2,3})\s+(.+)$", n)
    if m and pais not in ("US", "CA"):
        n = m.group(2)
    n = re.sub(r"\((h|qh|t)\)|\bqh\b", " ", n, flags=re.I)
    return normalizar_pista(n.strip())


class Lector:
    def __init__(self):
        self.mapa = {}           # raceId -> ("PAIS:pista|numero|fecha", salida pautada)
        self.mapa_ts = 0.0
        self.estado = {}         # raceId -> ultimo estado
        self.salidas = {}        # "pista|numero" -> {"t", "e"}
        self.canceladas = {}     # misma clave -> {"t", "p"}: NYRA la paso a 6
        # AL ARRANCAR SE RECUPERA LO YA ANOTADO: sin esto, reiniciar el lector
        # borraba las salidas de hoy y una carrera ya corrida sin resultado
        # todavia podia volver a abrirse en las cajas.
        try:
            with open(OUT_PATH, encoding="utf-8") as f:
                _d = json.load(f) or {}
            self.salidas = dict(_d.get("carreras") or {})
            self.canceladas = dict(_d.get("canceladas") or {})
        except Exception:
            pass
        self.escrito = 0.0
        self.sucio = True

    def refrescar_mapa(self, forzar=False):
        if not forzar and time.time() - self.mapa_ts < 600:
            return
        try:
            cards = _pedir("ListCards.ashx", {"cohort": "A--", "wageringCohort": "NBI", "cardDate": None,
                                              "wantHiddenCards": False,
                                              "wantFeaturedContent": False}).get("cards", [])
            # TODOS LOS PAISES (Danny: "es todo lo que no salga en Stake"). El pais
            # va en la clave ("FR:vincennes|9") para no confundir dos pistas del
            # mismo nombre en paises distintos.
            pais_de = {c["cardId"]: c.get("countryCode") or "" for c in cards}
            ids = list(pais_de)
            races = _pedir("ListRaces.ashx", {"cohort": "A--", "wageringCohort": "NBI",
                                              "cardIds": ids}).get("races", [])
            self.mapa = {}
            for x in races:
                fecha = fecha_colombia(x.get("postTime"))
                if not x.get("raceNumber") or not fecha:
                    continue
                cid = (x.get("cards") or [{}])[0].get("cardId")
                pais = x.get("countryCode") or pais_de.get(cid, "")
                self.mapa[x["raceId"]] = ("%s:%s|%s|%s" % (pais, nombre_de_pista(x.get("raceMeetingName"), pais),
                                                           x.get("raceNumber"), fecha), x.get("postTime"))
            self.mapa_ts = time.time()
            log("mapa:", len(self.mapa), "carreras de", len(ids), "pistas")
        except Exception as e:
            log("mapa fallo:", repr(e)[:150])
            self.mapa_ts = time.time() - 540     # reintenta en un minuto

    def recibir(self, body, t):
        rid, st = body.get("raceId"), body.get("raceStatusId")
        if rid is None or st is None:
            return
        antes = self.estado.get(rid)
        self.estado[rid] = st
        # CANCELADA (estado 6): el programa la SUSPENDE, igual que el
        # "Abandoned" de Stake y el "No Contest" de TVG. Danny (19 nov 2026):
        # "asegurate de que tanto Stake como NYRA muestre cuando una carrera o
        # hipodromo es suspendido... sino la carrera quedaria abierta y sacarias
        # tickets en falso". Vale tambien al conectar (antes = None).
        if st == 6 and antes != 6:
            if rid not in self.mapa and time.time() - self.mapa_ts > 60:
                self.refrescar_mapa(forzar=True)
            clave, pautada = self.mapa.get(rid) or (None, None)
            if clave and clave not in self.canceladas:
                self.canceladas[clave] = {"t": t, "p": pautada}
                self.sucio = True
                log("CANCELADA", clave)
        if antes == 1 and st in SALIO:
            if rid not in self.mapa and time.time() - self.mapa_ts > 60:
                # Una carrera que no estaba en la lista: se pide otra vez, como
                # mucho cada minuto (NYRA bloquea si se le pregunta seguido).
                self.refrescar_mapa(forzar=True)
            clave, pautada = self.mapa.get(rid) or (None, None)
            # UN "CERRADA" MUCHO ANTES DE LA HORA NO ES UNA SALIDA. Danny (19 nov
            # 2026): a las 13:00 NYRA paso Parx 4 a 9 de 1 a 7 en 20 s, con la 4
            # saliendo a las 13:26 (y Monticello 4 a 11 antes): NYRA pasa a 7
            # todas las que siguen cuando sale una. Antes de la salida pautada,
            # nunca se anota (Danny: no se cierra antes de la hora pautada).
            try:
                if pautada:
                    _pe = datetime.strptime(str(pautada)[:19], "%Y-%m-%dT%H:%M:%S").replace(
                        tzinfo=timezone.utc).timestamp()
                    if t < _pe:
                        log("IGNORADA", clave, "estado", st, "faltaban %d min" % int((_pe - t) / 60))
                        return
            except Exception:
                pass
            if clave and clave not in self.salidas:
                self.salidas[clave] = {"t": t, "e": st, "p": pautada}
                self.sucio = True
                log("SALIO", clave, "estado", st)

    def escribir(self):
        ahora = time.time()
        if not self.sucio and ahora - self.escrito < 10:
            return
        # Solo las de las ultimas 12 horas: el archivo no crece sin fin.
        self.salidas = {k: v for k, v in self.salidas.items() if ahora - v["t"] < 12 * 3600}
        self.canceladas = {k: v for k, v in self.canceladas.items() if ahora - v["t"] < 12 * 3600}
        tmp = OUT_PATH + ".tmp"
        # LAS PISTAS QUE TIENE NYRA HOY, aunque todavia no haya salido ninguna
        # carrera: el programa no le pone el tope de 2 min a una pista que NYRA
        # cubre (Danny, 18 nov 2026: "tienen de prioridad NYRA y el backup es el
        # tope"). Antes solo se sabia cuando ya habia salido la primera.
        pistas = sorted({c.split("|", 1)[0] for c, _ in self.mapa.values()})
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": ahora, "carreras": self.salidas, "pistas": pistas,
                       "canceladas": self.canceladas}, f)
        os.replace(tmp, OUT_PATH)
        self.escrito, self.sucio = ahora, False

    def una_conexion(self):
        url = WS % (random.randint(0, 999),
                    "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(8)))
        ws = websocket.create_connection(url, timeout=15, header=["User-Agent: " + UA,
                                                                  "Origin: https://www.nyrabets.com"])
        try:
            ws.recv()        # "o"
            mandar = lambda o: ws.send(json.dumps([json.dumps(o)]))
            mandar({"aapiId": 1, "correlationId": 0, "cohort": "A--", "wageringCohort": "NBI", "state": "",
                    "zipCode": "", "integrationPartnerId": 7, "aAPIVersion": "1.0",
                    "clientSpecifiedGuid": str(uuid.uuid4()), "granularChannelType": 5,
                    "channelInformation": "NYRA Bets website", "clientIdentifier": "nyra.1b"})
            mandar({"aapiId": 4, "correlationId": 1})
            log("conectado")
            # SE RECONECTA CADA 15 MINUTOS. Danny (15 nov 2026): "las carreras
            # estan cerrando tarde". Conectado desde la noche anterior, NYRA solo
            # le mandaba cambios de las carreras que existian al conectarse: las del
            # dia nuevo no llegaban, y las pistas sin Stake volvieron a esperar al
            # tope o a TVG. Al reconectar llega el estado de TODAS las de ese
            # momento; la que salio justo en el cambio se ve igual (estaba en 1).
            inicio = time.time()
            while time.time() - inicio < RECONECTAR_SEG:
                self.refrescar_mapa()
                try:
                    m = ws.recv()
                except websocket.WebSocketTimeoutException:
                    m = ""
                t = time.time()
                if m and m.startswith("a"):
                    for parte in json.loads(m[1:]):
                        try:
                            d = json.loads(parte)
                        except Exception:
                            continue
                        if str((d.get("header") or {}).get("topicName", "")).startswith("R/"):
                            self.recibir(d.get("body") or {}, t)
                self.escribir()
        finally:
            try:
                ws.close()
            except Exception:
                pass


def main():
    lector = Lector()
    lector.refrescar_mapa(forzar=True)
    while True:
        try:
            lector.una_conexion()
            continue                     # reconexion programada: de una vez
        except Exception as e:
            log("conexion caida:", repr(e)[:150])
        time.sleep(5)


if __name__ == "__main__":
    main()
