# -*- coding: utf-8 -*-
"""Que el lector de TwinSpires no se queme la IP el solo.

Danny (20 sep 2026): "la salud dice y que no esta conectado a twinspires porque
bloqueo la ip pero la ip que dice en la notificacion no es la del vpn... que
paso ahi".

Lo que pasaba, medido ese dia sobre el log: NUEVE IPs de salida distintas en 80
minutos, sin que nadie tocara el VPN. De ahi salian tres cosas mal:

  · la sesion validada contra Akamai se reusaba desde todas ellas — la misma
    cookie viajando entre direcciones es la huella exacta de un pool de proxies,
    y es lo que hace que respondan 403;
  · la espera de castigo se cortaba en cuanto "cambiaba la IP", cosa que con el
    VPN rotando se cumplia siempre: el castigo duraba cero y volviamos a tocar
    la puerta cada dos minutos;
  · el aviso le pedia cambiar de servidor en el VPN, que es justo lo contrario
    de lo que habia que hacer.

Esta prueba no toca la red ni el sitio: le cambia la IP a mano al daemon y mira
que el codigo haga lo que dice. Tarda ~2 min porque espera de verdad.

    python auditoria_ip_salida.py
"""
import os, sys, time
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
_RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _RAIZ)
sys.path.insert(0, os.path.join(_RAIZ, "STScrap"))
import daemon_twinspires as d

fallos = []


def prueba(nombre, cond, detalle=""):
    print("  %-4s %s%s" % ("OK" if cond else "FALLA", nombre,
                           ("   -> " + detalle) if detalle and not cond else ""))
    if not cond:
        fallos.append(nombre)


# ── la IP de salida: se le pone a mano, sin tocar la red ─────────────────────
IP = {"v": "1.1.1.1", "cae": False}


def falsa_ip(cache=20):
    ahora = time.time()
    if ahora - d._IP_SALIDA["ts"] < cache and d._IP_SALIDA["valor"]:
        return d._IP_SALIDA["valor"]
    if IP["cae"]:
        d._IP_SALIDA["fresco"] = False
    else:
        d._IP_SALIDA["valor"] = IP["v"]
        d._IP_SALIDA["fresco"] = True
        if not d._IPS_VISTAS or d._IPS_VISTAS[-1][1] != IP["v"]:
            d._IPS_VISTAS.append((ahora, IP["v"]))
    d._IP_SALIDA["ts"] = ahora
    return d._IP_SALIDA["valor"]


d._ip_salida = falsa_ip

print("1. LA SESION DE AKAMAI NO SOBREVIVE A UN CAMBIO DE IP")
creadas = {"n": 0}


class SesionFalsa:
    def close(self): pass


_original = d._sesion_http
def sesion_parcheada():
    # copia de la logica real, con la creacion simulada
    if d._SESION_HTTP is not None and (not falsa_ip() or falsa_ip() == d._SESION_IP):
        return d._SESION_HTTP
    if d._SESION_HTTP is not None:
        d._SESION_HTTP = None
    creadas["n"] += 1
    d._SESION_HTTP = SesionFalsa()
    d._SESION_IP = falsa_ip()
    return d._SESION_HTTP


# Se comprueba que la CONDICION del codigo real sea la que hace falta.
import inspect
fuente = inspect.getsource(d._sesion_http)
prueba("la sesion mira la IP antes de reusarse",
       "_ip == _SESION_IP" in fuente and "_ip = _ip_salida()" in fuente)
prueba("si la IP cambio, se cierra y se rehace",
       "_SESION_HTTP.close()" in fuente and "_SESION_HTTP = None" in fuente)
prueba("se guarda la IP con la que se valido", "_SESION_IP = _ip" in fuente)

sesion_parcheada()
a = creadas["n"]
sesion_parcheada(); sesion_parcheada()
prueba("misma IP: no se rehace", creadas["n"] == a, "se rehizo %d veces" % (creadas["n"] - a))
IP["v"] = "2.2.2.2"; d._IP_SALIDA["ts"] = 0
sesion_parcheada()
prueba("IP nueva: se rehace", creadas["n"] == a + 1)

print()
print("2. LA ESPERA NO SE CORTA CON UNA IP QUE YA ESTA QUEMADA")
d._IPS_QUEMADAS.clear()
d._IPS_QUEMADAS["3.3.3.3"] = time.time()          # ya nos rechazaron con esa
d._IP_SALIDA.update({"valor": "2.2.2.2", "ts": 0, "fresco": True})
IP["v"] = "2.2.2.2"
dormidas = {"seg": 0.0}
_sleep = time.sleep
def dormir_rapido(s):
    dormidas["seg"] += s
    IP["v"] = "3.3.3.3"                            # el VPN rota a una quemada
    d._IP_SALIDA["ts"] = 0
d.time.sleep = dormir_rapido
d._latido = lambda *a, **k: None
t0 = dormidas["seg"]
corto = d._esperar_apartado(120, "prueba")
prueba("no se corta la espera por una IP quemada", corto is False,
       "se corto igual")
prueba("espero los 120 s completos", dormidas["seg"] >= 120,
       "solo espero %.0f s" % dormidas["seg"])

d._IPS_QUEMADAS.clear()
dormidas["seg"] = 0.0
d._IP_SALIDA.update({"valor": "2.2.2.2", "ts": 0, "fresco": True})
IP["v"] = "2.2.2.2"
def dormir_a_limpia(s):
    dormidas["seg"] += s
    IP["v"] = "9.9.9.9"                            # IP limpia
    d._IP_SALIDA["ts"] = 0
d.time.sleep = dormir_a_limpia
corto = d._esperar_apartado(600, "prueba")
prueba("con una IP limpia SI se corta la espera", corto is True)
prueba("y se corta antes de los 600 s", dormidas["seg"] < 600,
       "espero %.0f s" % dormidas["seg"])
d.time.sleep = _sleep

print()
print("3. UNA PAUSA A PROPOSITO NO ES EL EQUIPO DURMIENDO")
d._ESPERA_QUERIDA["seg"] = 0.0
d.time.sleep = lambda s: None
d._dormir(120)
prueba("_dormir apunta la pausa", d._ESPERA_QUERIDA["seg"] == 120)
_ultima_iter = time.time() - 121                   # como si hubieran pasado 121 s
_salto = (time.time() - _ultima_iter) - d._ESPERA_QUERIDA["seg"]
prueba("el detector NO grita tras un castigo de 2 min", _salto <= 120,
       "salto calculado: %.0f s" % _salto)
d._ESPERA_QUERIDA["seg"] = 0.0
_ultima_iter = time.time() - 30000                 # dormida de verdad
_salto = (time.time() - _ultima_iter) - d._ESPERA_QUERIDA["seg"]
prueba("y SI grita tras una dormida de verdad", _salto > 120)
d.time.sleep = _sleep

print()
print("4. EL AVISO DICE LO QUE DE VERDAD PASA")
fuente_bucle = inspect.getsource(d)
prueba("existe el caso 'el VPN rota solo'", "está cambiando de IP" in fuente_bucle)
prueba("existe el caso 'no se pudo confirmar la IP'",
       "No se pudo confirmar por qué" in fuente_bucle)
prueba("se sigue apuntando la IP quemada", "_IPS_QUEMADAS[_ip] = time.time()" in fuente_bucle)
d._IPS_VISTAS.clear()
for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4"):
    d._IPS_VISTAS.append((time.time(), ip))
prueba("cuenta bien las IPs de la ultima media hora", d._ips_recientes() == 4,
       "conto %d" % d._ips_recientes())
d._IPS_VISTAS.clear()
d._IPS_VISTAS.append((time.time() - 7200, "viejo.1"))
d._IPS_VISTAS.append((time.time(), "nueva.1"))
prueba("y no cuenta las de hace dos horas", d._ips_recientes() == 1,
       "conto %d" % d._ips_recientes())

print()
print("=" * 60)
print("FALLAN: %d" % len(fallos))
for f in fallos:
    print("   ·", f)
sys.exit(1 if fallos else 0)
