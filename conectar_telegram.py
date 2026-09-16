# -*- coding: utf-8 -*-
"""Conecta el Telegram de un vendedor o un Admin, para que le lleguen los avisos.

Danny (16 sep 2026): "ponle los chats de telegram a luis y valentina".

POR QUE HACE FALTA ESTA HERRAMIENTA
El programa ya sabe enlazar un Telegram —token de un solo uso, enlace con
/start, captura del chat— pero ese camino SOLO existe en la pantalla del
cliente (`StableTrackPro.py:24957`). Para un vendedor o un Admin no hay ningun
boton que lo haga, y por eso Luis Vega y Valentina Ochoa llevaban sin recibir
NADA: no era que estuviera mal configurado, es que no habia por donde.

UN CHAT DE TELEGRAM NO SE PUEDE INVENTAR
Es un numero que Telegram le asigna a la conversacion entre esa persona y el
bot, y no existe hasta que ELLA le escribe. Nadie —ni yo, ni Danny— puede
ponerlo a mano: hay que abrir el enlace y pulsar START. Esto genera el enlace y
se queda esperando.

Por que el enlace lleva un token al azar y no el nombre: antes la marca era
"vend3", correlativa y adivinable, y quien le escribiera "/start vend3" al bot
antes que el dueño se quedaba con sus avisos. El token caduca a los 15 minutos y
se quema al usarse.

    python conectar_telegram.py                # quien tiene Telegram y quien no
    python conectar_telegram.py luisvg         # genera el enlace y espera
    python conectar_telegram.py luisvg --quitar
"""
import os
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import StableTrackPro as core

_padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if os.path.exists(_padre) and os.path.abspath(_padre) != os.path.abspath(core.DB_PATH):
    core.DB_PATH = _padre

ESPERA = 300          # 5 minutos esperando el START


def _listar():
    print("=" * 72)
    print("  QUIEN TIENE TELEGRAM CONECTADO")
    print("=" * 72)
    for v in core.listar_vendedores() or []:
        chat = core.vendedor_tg_chat(v.get("id"))
        print("  %-10s %-22s %-8s %s"
              % (v.get("usuario", ""),
                 ("%s %s" % (v.get("nombre", ""), v.get("apellido", ""))).strip()[:22],
                 v.get("tipo", ""),
                 ("chat %s" % chat) if chat else "SIN TELEGRAM — no le llega nada"))
    print()
    print("  Para conectar uno:  python conectar_telegram.py <usuario>")


def _conectar(usuario):
    v = next((x for x in (core.listar_vendedores() or [])
              if str(x.get("usuario", "")).lower() == usuario.lower()), None)
    if not v:
        print("No existe ningun vendedor/admin con usuario %r." % usuario)
        return 1
    vid = v["id"]
    nombre = ("%s %s" % (v.get("nombre", ""), v.get("apellido", ""))).strip()

    if "--quitar" in sys.argv:
        core.set_vendedor_tg_chat(vid, "")
        print("Telegram desconectado para %s." % nombre)
        return 0

    marca = "vend%d" % int(vid)
    token = core.nuevo_token_telegram(marca)
    enlace, bot = core.enlace_conectar_telegram(token)
    if not enlace:
        print("No se pudo hablar con Telegram para armar el enlace.")
        print("Suele ser que el bot no esta configurado o que no hay internet")
        print("(ojo con el VPN). El token del equipo vive en negocio_config,")
        print("clave 'soporte_tg_token'.")
        return 1

    print("=" * 72)
    print("  CONECTAR EL TELEGRAM DE %s" % (nombre or usuario).upper())
    print("=" * 72)
    print()
    print("  Mandale ESTE enlace a %s (es suyo y de un solo uso):" % (nombre or usuario))
    print()
    print("      %s" % enlace)
    print()
    print("  Que lo abra y pulse START en el bot @%s." % bot)
    print("  El token caduca en 15 minutos.")
    print()
    print("  Esperando... (Ctrl+C para cortar)")

    fin = time.time() + ESPERA
    while time.time() < fin:
        chat = core.capturar_chat_telegram(marca, token)
        if chat:
            core.set_vendedor_tg_chat(vid, chat)
            print()
            print("  CONECTADO: %s -> chat %s" % (nombre, chat))
            try:
                core._tg_enviar(str(chat),
                                "StableTrack Pro: listo, %s. A este chat te van a "
                                "llegar los avisos del sistema." % (v.get("nombre") or ""))
                print("  Le mande un mensaje de prueba.")
            except Exception:
                print("  (no se pudo mandar el mensaje de prueba, pero el chat quedo guardado)")
            return 0
        time.sleep(3)
    print()
    print("  Se acabo la espera y nadie pulso START. El token ya no vale;")
    print("  vuelve a correrlo para generar otro.")
    return 1


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sys.exit(_conectar(args[0]) if args else (_listar() or 0))
