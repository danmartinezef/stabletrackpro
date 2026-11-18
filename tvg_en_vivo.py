# -*- coding: utf-8 -*-
"""TVG EN VIVO: una conexion que TVG mantiene abierta y por la que avisa cada
cambio, en vez de preguntarle cada pocos segundos.

Danny (18 nov 2026): "TVG tambien hay que estarlo viendo todo el tiempo, todas
las fuentes es viendolas todo el tiempo, no preguntando cada cierto tiempo porque
eso manda muchas señales y ademas es mas pesado y arcaico".

TVG lo ofrece: su API GraphQL (api.tvg.com/cosmo/v1/graphql) acepta
SUSCRIPCIONES por websocket (protocolo graphql-transport-ws). Se usan:
  - raceStatusUpdate:  una carrera cambia de estado (O, IC, SK=salio, RO=oficial...)
  - raceResultsUpdate: TVG publica resultados

Quien la usa le pasa una funcion `al_aviso(tipo, carrera)` y sigue preguntando de
vez en cuando como RESPALDO: si la conexion se corta, se reconecta sola y, mientras
tanto, la pregunta de siempre sigue andando.
"""
import json
import threading
import time

URL = "wss://api.tvg.com/cosmo/v1/graphql"
CABECERAS = ["Origin: https://www.tvg.com",
             "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"]
SUSCRIPCIONES = {
    "estado": 'subscription { raceStatusUpdate(profile: "PORT-Generic") '
              '{ number postTime status { code name } track { code } } }',
    "resultados": 'subscription { raceResultsUpdate(profile: "PORT-Generic") '
                  '{ number status { code name } track { code } } }',
    # retiros y otros cambios de la carrera
    "cambios": 'subscription { raceChangesUpdate(profile: "PORT-Generic") '
               '{ number status { code } track { code } } }',
}


class EscuchaTVG:
    def __init__(self, al_aviso, que=("estado", "resultados"), nombre="tvg-en-vivo"):
        self.al_aviso = al_aviso
        self.que = tuple(que)
        self.nombre = nombre
        self.ultimo = 0.0          # ultima vez que la conexion dio señales de vida
        self.conectado = False
        self._hilo = None

    def vivo(self) -> bool:
        """Conectado y con señales de vida hace menos de 2 minutos."""
        return self.conectado and time.time() - self.ultimo < 120

    def arrancar(self):
        if self._hilo is None:
            self._hilo = threading.Thread(target=self._ciclo, daemon=True, name=self.nombre)
            self._hilo.start()
        return self

    def _ciclo(self):
        espera = 5
        while True:
            try:
                self._una_conexion()
                espera = 5
            except Exception as e:
                print("[TVG EN VIVO] conexion caida: %r" % (e,), flush=True)
            self.conectado = False
            time.sleep(espera)
            espera = min(espera * 2, 120)

    def _una_conexion(self):
        import websocket
        ws = websocket.create_connection(URL, timeout=15, subprotocols=["graphql-transport-ws"],
                                         header=CABECERAS)
        try:
            ws.send(json.dumps({"type": "connection_init", "payload": {}}))
            if json.loads(ws.recv()).get("type") != "connection_ack":
                raise RuntimeError("TVG no acepto la conexion en vivo")
            ids = {}
            for i, q in enumerate(self.que, start=1):
                ids[str(i)] = q
                ws.send(json.dumps({"id": str(i), "type": "subscribe",
                                    "payload": {"query": SUSCRIPCIONES[q]}}))
            self.conectado, self.ultimo = True, time.time()
            print("[TVG EN VIVO] conectado (%s)" % ", ".join(self.que), flush=True)
            ws.settimeout(30)
            while True:
                try:
                    m = ws.recv()
                except websocket.WebSocketTimeoutException:
                    # Sin novedades en 30 s: se le pregunta si sigue ahi.
                    ws.send(json.dumps({"type": "ping"}))
                    continue
                if not m:
                    raise RuntimeError("TVG cerro la conexion")
                self.ultimo = time.time()
                d = json.loads(m)
                tipo = d.get("type")
                if tipo == "ping":
                    ws.send(json.dumps({"type": "pong"}))
                elif tipo == "next":
                    data = ((d.get("payload") or {}).get("data") or {})
                    for v in data.values():
                        for rc in (v if isinstance(v, list) else [v]):
                            if isinstance(rc, dict):
                                try:
                                    self.al_aviso(ids.get(d.get("id"), ""), rc)
                                except Exception as e:
                                    print("[TVG EN VIVO] aviso: %r" % (e,), flush=True)
                elif tipo in ("error", "complete"):
                    raise RuntimeError("TVG corto la suscripcion: %s" % (m[:200],))
        finally:
            try:
                ws.close()
            except Exception:
                pass
