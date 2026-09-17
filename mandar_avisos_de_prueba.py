# -*- coding: utf-8 -*-
"""Manda a Telegram UN mensaje de cada tipo, para verlos en el telefono.

Danny (16 sep 2026): "necesito que mandes los mensajes a telegram, quiero es ver
todos los tipos de mensajes posibles".

A DONDE VAN
A UN solo chat, el que se le pase por parametro. NO a sus destinos de verdad.

El ruteo manda cada aviso a quien le toca —el dueño, el encargado, el grupo
tecnico— y son grupos reales donde trabaja gente. Meterles 25 mensajes de prueba
es la forma mas rapida de que se acostumbren a ignorarlos, y el dia que llegue
uno de verdad nadie lo lee. El destino real de cada uno se ve igual en la
auditoria, sin mandar nada.

Cada mensaje va marcado como PRUEBA en la primera linea. Van despacio (1,2 s
entre uno y otro) porque Telegram corta si llegan en rafaga.

    python mandar_avisos_de_prueba.py                  # dice a donde iria y no manda
    python mandar_avisos_de_prueba.py --chat 12345678  # los manda a ese chat
    python mandar_avisos_de_prueba.py --chat 12345678 --solo carrera_suspendida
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

# LA BASE DEL PROYECTO, no la del worktree. El token del bot vive en
# negocio_config y la copia del worktree no lo tiene: sin esto el script dice
# "no hay token configurado" y no manda nada, pareciendo un fallo del sistema.
_padre = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))), "stabletrack.db")
if os.path.exists(_padre) and os.path.abspath(_padre) != os.path.abspath(core.DB_PATH):
    core.DB_PATH = _padre

CHAT = None
if "--chat" in sys.argv:
    CHAT = sys.argv[sys.argv.index("--chat") + 1]
SOLO = None
if "--solo" in sys.argv:
    SOLO = sys.argv[sys.argv.index("--solo") + 1]

# Un ejemplo REALISTA de cada aviso. Un mensaje de prueba que diga "prueba" no
# sirve para juzgar si se entiende: hay que ver el que llegaria de verdad.
EJEMPLOS = {
    "accion_cajero":      ("El cajero Valentina abrió turno en la Caja 1.", "Local: W Play · 08:12"),
    "accion_dueno":       ("El dueño suspendió la carrera 4 de Del Mar.", "Alcance: solo el local W Play"),
    "alerta_negocio":     ("Hoy se vendieron $1.240.000 en 63 tickets.", "Pagado en premios: $310.000"),
    "caballo_retirado":   ("Retiraron el caballo #5 (Du Monde) en Belterra Park, carrera 2.",
                           "3 tickets afectados: se reembolsan."),
    "carrera_demorada":   ("Del Mar carrera 7 se retrasó 40 minutos: ahora sale 4:12 PM.", ""),
    "carrera_suspendida": ("Suspendida la carrera 8 de Kentucky Downs.",
                           "Motivo: la pista la dio por abandonada. Se reembolsan 4 tickets."),
    "cliente_deuda_alta": ("Grupo Majestic debe $2.400.000, más de un mes.", ""),
    "cliente_estado":     ("Grupo Majestic quedó DESHABILITADO por falta de pago.", ""),
    "cliente_nuevo":      ("Nuevo cliente: Turf Center, con 2 locales.", "Vendedor: Luis Vega"),
    "cliente_transferido": ("Grupo Majestic pasa de Luis Vega a Valentina Ochoa.", ""),
    "cobro_manana":       ("Mañana toca cobrarle a 3 clientes.", "Grupo Majestic · Turf Center · La Rinconada"),
    "descuadre_dinero":   ("La caja CAJ001 cerró con $50.000 de menos.",
                           "Esperado $2.507.955 · contado $2.457.955"),
    "entrega_declarada":  ("Valentina Ochoa declaró una entrega de $800.000.", ""),
    "fuente_caida":       ("TVG lleva 12 minutos sin responder.",
                           "Stake y TwinSpires siguen bien. Las pistas que solo cubre TVG "
                           "quedan sin cierre automático."),
    "hipodromo_suspendido": ("Se suspendió la jornada entera de Assiniboia Downs.", ""),
    "pago_confirmado":    ("Tu pago de $1.200.000 quedó confirmado.", ""),
    "pago_rechazado":     ("El pago de $1.200.000 fue rechazado: el comprobante no coincide.", ""),
    "pago_registrado":    ("Se registró un pago de $1.200.000 de Grupo Majestic.", ""),
    "pago_reportado":     ("Grupo Majestic reportó un pago de $1.200.000.", "Falta confirmarlo."),
    "sistema":            ("El servidor se reinició y ya está al aire.", ""),
    "solicitud_eliminar": ("Piden eliminar el ticket CAJ001-0294 ($20.000).",
                           "Motivo: el cliente se arrepintió antes de que cerrara la carrera."),
    "solicitud_reset":    ("El cajero Mariana pide que le reinicien la clave.", ""),
    "solicitud_resuelta": ("Tu solicitud sobre el ticket CAJ001-0294 quedó resuelta.", ""),
    "soporte_escalado":   ("Grupo Majestic escaló un problema: no le imprime la caja 2.", ""),
    "vendedor_reasignado": ("El vendedor Luis Vega pasa a depender de Valentina Ochoa.", ""),
}


def main():
    eventos = sorted(core.RUTEO_NOTIFICACIONES)
    if SOLO:
        eventos = [e for e in eventos if e == SOLO]
        if not eventos:
            print("No existe el aviso %r. Los que hay: %s"
                  % (SOLO, ", ".join(sorted(core.RUTEO_NOTIFICACIONES))))
            return 1

    print("=" * 78)
    print("  LOS %d TIPOS DE AVISO" % len(eventos))
    print("  destino: %s" % (("el chat %s (TODOS ahi, no a sus destinos reales)" % CHAT)
                             if CHAT else "NINGUNO — falta --chat, solo se listan"))
    print("=" * 78)

    tok, _chat_equipo = core._equipo_tg_cfg()
    if CHAT and not tok:
        print("  No hay token del bot configurado. No se puede mandar nada.")
        return 1

    enviados = fallidos = 0
    for ev in eventos:
        texto, detalle = EJEMPLOS.get(ev, ("Aviso de tipo %s." % ev, ""))
        destinos = ",".join(core.RUTEO_NOTIFICACIONES.get(ev, ("avisos",)))
        if not CHAT:
            print("  %-22s iria a: %s" % (ev, destinos))
            continue
        # Se arma con la MISMA funcion que usa el sistema, para que el mensaje sea
        # identico al de verdad; solo se cambia a donde va.
        cuerpo = None
        capturado = []
        _real = core._tg_enviar
        core._tg_enviar = lambda chat, txt, *a, **k: capturado.append(txt) or True
        try:
            core.notificar_evento(ev, texto, cliente_id=1, detalle=detalle)
        finally:
            core._tg_enviar = _real
        cuerpo = capturado[0] if capturado else (texto + ("\n" + detalle if detalle else ""))
        marcado = "🧪 PRUEBA · aviso de tipo «%s» (iría a: %s)\n\n%s" % (ev, destinos, cuerpo)
        try:
            if core._tg_enviar(CHAT, marcado):
                enviados += 1
                print("  %-22s ENVIADO   (de verdad iria a: %s)" % (ev, destinos))
            else:
                fallidos += 1
                print("  %-22s NO SALIO" % ev)
        except Exception as e:
            fallidos += 1
            print("  %-22s ERROR: %s" % (ev, str(e)[:50]))
        time.sleep(1.2)          # Telegram corta si llegan en rafaga

    print()
    print("=" * 78)
    if not CHAT:
        print("  No se mando nada. Para mandarlos: --chat <numero de chat>")
        print("  Tu chat de dueño esta en la configuracion como alertas_tg_chat_id.")
    else:
        print("  enviados: %d   |   fallidos: %d" % (enviados, fallidos))
    print("=" * 78)
    return 1 if fallidos else 0


if __name__ == "__main__":
    sys.exit(main())
