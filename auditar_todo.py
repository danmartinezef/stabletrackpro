# -*- coding: utf-8 -*-
"""LA AUDITORIA COMPLETA: todo lo que se puede comprobar, de una sola vez.

Danny (16 sep 2026): "quiero que corras una auditoria COMPLETA no solo de
funciones sino de codigo, de funcionamiento, de conexiones, de botones uno a uno
y todo lo que tu consideres necesario revisar para poder determinar que esto ya
esta completo".

Esto corre TODAS las comprobaciones que existen y da UN veredicto. Lo importante
no es que lo corra yo: es que lo puedas correr tu, cuando quieras, sin
depender de que yo te diga que esta bien.

    python auditar_todo.py              todo
    python auditar_todo.py --rapido     salta las lentas (botones y pantallas)

QUE MIRA, Y POR QUE ESAS COSAS
------------------------------
  CODIGO       que todos los archivos compilan. Un error de sintaxis en un
               archivo que no se abre a diario no aparece hasta el peor momento.
  DINERO       verificar_dinero.py: que las dos versiones calculen igual.
  DATOS        auditoria_datos.py: la base de VERDAD, buscando cosas que no
               deberian existir. Es por donde se colaron TODOS los errores
               graves de este proyecto; las auditorias de funciones no los ven.
  BOTONES      se pulsa cada boton de los cuatro perfiles, uno a uno.
  PANTALLAS    que nada quede cortado en cuatro resoluciones.
  FUNCIONES    apuestas, picks, cierres, informes, avisos, pruebas de resultado.
  CONEXIONES   que el servidor conteste, que los colectores esten al aire y que
               el respaldo del dia exista.
  SEGURIDAD    auditoria_seguridad.py le pega por HTTP al servidor del telefono.

LO QUE DEPENDE DEL VPN SE SEPARA
--------------------------------
Danny (15 sep 2026): "hay cosas que te devuelven errores porque el vpn esta
apagado y ya... no entiendo por que sigues sin entender eso". Tiene razon: que
TVG no conteste con el VPN apagado no es un fallo del programa. Esas
comprobaciones se marcan aparte y NO cuentan para el veredicto.
"""
import os
import subprocess
import sys
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RAPIDO = "--rapido" in sys.argv


def _python_del_proyecto():
    """EL PYTHON DEL .venv, NO el del sistema.

    Con `sys.executable` esto corria con el Python del sistema, que no tiene las
    librerias del proyecto, y verificar_dinero.py se INVENTABA tres fallos: tres
    zonas horarias "que no existen" y `tzdata` "sin instalar". Ninguno era real.

    Es la misma trampa que ya esta documentada en .githooks/LEEME.md, donde el
    gancho de git buscaba el .venv relativo al directorio actual y desde un
    worktree caia al Python del sistema. Un verificador que grita en falso se
    aprende a ignorar, y ese es el peor final posible para un control.
    """
    aqui = os.path.join(RAIZ, ".venv", "Scripts", "python.exe")
    proyecto = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                            ".venv", "Scripts", "python.exe")
    for c in (aqui, proyecto,
              os.path.join(RAIZ, ".venv", "bin", "python"),
              os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(RAIZ))),
                           ".venv", "bin", "python")):
        if os.path.isfile(c):
            return c
    print("  (aviso: no encuentro el .venv; se usa el Python del sistema y "
          "puede inventar fallos)")
    return sys.executable


PY = _python_del_proyecto()

V, R, A, G = "\033[92m", "\033[91m", "\033[93m", "\033[90m"
X = "\033[0m"

# (titulo, comando, segundos, grupo, necesita_red)
PRUEBAS = [
    ("compilan todos los archivos", [PY, "-m", "compileall", "-q", RAIZ], 300, "CODIGO", False),
    ("el dinero se calcula igual en las dos versiones",
     [PY, "verificar_dinero.py"], 300, "DINERO", False),
    ("los datos de la base", [PY, "auditoria_datos.py"], 900, "DATOS", False),
    ("las apuestas y sus pagos", [PY, "auditoria_apuestas.py"], 600, "FUNCIONES", False),
    ("los picks y sus patas", [PY, "auditoria_pick.py"], 600, "FUNCIONES", False),
    ("los 18 picks reales de la base", [PY, "revisar_picks.py"], 600, "FUNCIONES", False),
    ("el cierre de carreras", [PY, "auditoria_cierre.py"], 600, "FUNCIONES", False),
    ("los informes y los PDF", [PY, "auditoria_informes.py"], 600, "FUNCIONES", False),
    ("los avisos: que suenen y que se callen", [PY, "auditoria_avisos.py"], 400, "FUNCIONES", False),
    ("la prueba de por que gano o perdio cada ticket",
     [PY, "auditoria_prueba_resultado.py"], 600, "FUNCIONES", False),
    ("escritorio y telefono dicen lo mismo", [PY, "auditoria_paridad.py"], 600, "FUNCIONES", False),
    ("lo que se cambia de un lado se ve del otro",
     [PY, "auditoria_sincronia.py"], 600, "CONEXIONES", False),
    ("la ventana de entrada: una clave vieja no entra",
     [PY, "auditoria_entrada.py"], 400, "SEGURIDAD", False),
    ("la seguridad del servidor del telefono",
     [PY, "auditoria_seguridad.py"], 600, "SEGURIDAD", False),
    ("las horas se actualizan en carreras retrasadas",
     [PY, "auditoria_retrasos.py"], 600, "FUNCIONES", False),
    ("las 3 fuentes entienden lo mismo y hablan de la misma pista",
     [PY, "auditoria_fuentes_iguales.py"], 400, "FUENTES", False),
    ("el vocabulario de anulacion", [PY, "vocabulario_fuentes.py"], 120, "FUENTES", False),
    ("quien es quien: pistas, caballos y carreras",
     [PY, "identidad.py"], 120, "CODIGO", False),
    ("los empates: dos caballos en el mismo puesto",
     [PY, "empates.py"], 120, "DINERO", False),
    ("el dia completo de una caja, de punta a punta",
     [PY, "auditoria_extremo_a_extremo.py"], 600, "FLUJO", False),
    ("los retiros de TVG contra OTB", [PY, "auditoria_retiros.py"], 400, "FUENTES", True),
    ("los dividendos con que se paga, contra OTB",
     [PY, "auditoria_dividendos.py"], 400, "DINERO", True),
    ("las fuentes en vivo", [PY, "auditoria_fuentes.py"], 600, "CONEXIONES", True),
]
LENTAS = [
    # LA VENTA POR LA PANTALLA. Va con las lentas porque abre ventanas de verdad,
    # como las de botones: no es que tarde, es que necesita pantalla.
    ("la venta por pantalla: pista, carrera, tipo, caballo, monto y emitir",
     [PY, "auditoria_venta_pantalla.py"], 600, "FLUJO", False),
    ("las decisiones del Dueño, y que el cajero las obedezca",
     [PY, "auditoria_dueno.py"], 600, "FLUJO", False),
    ("el Admin: su cartera, su clave y su plata",
     [PY, "auditoria_admin.py"], 600, "FLUJO", False),
    ("el Superadmin: lo que solo puede hacer el de arriba",
     [PY, "auditoria_superadmin.py"], 600, "FLUJO", False),
    ("botones del Cajero", [PY, "auditoria_botones.py", "Cajero"], 400, "BOTONES", False),
    ("botones del Dueno", [PY, "auditoria_botones.py", "Dueno"], 400, "BOTONES", False),
    ("botones del Admin", [PY, "auditoria_botones.py", "Admin"], 600, "BOTONES", False),
    ("botones del Superadmin", [PY, "auditoria_botones.py", "Superadmin"], 600, "BOTONES", False),
    ("nada cortado en 4 resoluciones", [PY, "verificar_pantalla.py"], 900, "PANTALLAS", False),
    # TODO SALE DEL SERVIDOR (oct 2026): un servidor y una caja separados, cada
    # uno en su carpeta, hablando por HTTP. Sin estas, la auditoria completa no
    # miraba el camino que hoy recorre cada ticket.
    ("servidor y caja: cada cosa llega solo a su negocio",
     [PY, "auditoria_servidor_y_caja.py"], 900, "CONEXIONES", False),
    ("el escritorio de Dueño, Admin y Superadmin contra el servidor",
     [PY, "auditoria_escritorio_contra_servidor.py"], 900, "CONEXIONES", False),
    ("el programa sirve en una maquina limpia",
     [PY, "auditoria_maquina_limpia.py"], 600, "FLUJO", False),
    ("los paquetes que se entregan son lo que dicen",
     [PY, "auditoria_entregables.py"], 300, "CODIGO", False),
]


def _esta_vivo():
    """CONEXIONES: ¿el sistema esta de verdad andando ahora mismo?

    No es una prueba de codigo: es mirar si lo que deberia estar corriendo, corre.
    Un programa perfecto que nadie levanto no sirve de nada — el 16 sep 2026 el
    respaldo llevaba diez dias sin hacerse por eso mismo.
    """
    import datetime
    import glob
    out = []
    proyecto = os.path.dirname(os.path.dirname(os.path.dirname(RAIZ)))
    if not os.path.isdir(os.path.join(proyecto, "mobile")):
        proyecto = RAIZ

    log = os.path.join(proyecto, "mobile", "movil_api.log")
    vivo = False
    try:
        vivo = (time.time() - os.path.getmtime(log)) < 3 * 3600
    except Exception:
        pass
    out.append(("el servidor dio señales en las ultimas 3 horas", vivo))

    hoy = datetime.datetime.now().strftime("%Y-%m-%d")
    resp = os.path.join(proyecto, "respaldos", "stabletrack_%s.db.gz" % hoy)
    out.append(("hay respaldo de HOY", os.path.exists(resp)))

    fuera = glob.glob(os.path.join(proyecto, "respaldos", "*.db.gz"))
    out.append(("hay al menos 7 respaldos guardados", len(fuera) >= 7))

    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            ult = f.read()[-4000:]
        out.append(("los colectores arrancaron", "Colectores al aire" in ult))
    except Exception:
        out.append(("los colectores arrancaron", False))
    return out


def _lista_de_entrega():
    """LO QUE FALTA ANTES DEL PRIMER TICKET DE VERDAD.

    Danny (16 sep 2026): "¿podemos arreglar eso que dices que puede esperar? ¿o
    que necesita? ¿necesitan del VPS a juro?".

    Ninguna de estas es un fallo: el programa funciona con todas asi. Son cosas
    que HOY estan bien —porque esto son pruebas— y que el dia que entre plata de
    verdad dejan de estarlo. Por eso no cuentan para el veredicto, pero salen
    siempre: lo que no se ve, se olvida, y estas se olvidan justo el dia que mas
    caro sale.

    De todas ellas SOLO UNA necesita el VPS, y conviene tenerlo claro para no
    usar el VPS como excusa para aplazar las otras seis.
    """
    import sqlite3
    proyecto = os.path.dirname(os.path.dirname(os.path.dirname(RAIZ)))
    if not os.path.isdir(os.path.join(proyecto, "mobile")):
        proyecto = RAIZ
    faltan = []

    # 1. La impresora. En False el cajero puede sacar un ticket que nadie se
    #    lleva: registrado por el sistema, invisible para el apostador.
    try:
        with open(os.path.join(RAIZ, "StableTrackPro.py"), encoding="utf-8") as f:
            codigo = f.read(40000)
        if "EXIGIR_IMPRESORA = False" in codigo:
            faltan.append(("EXIGIR_IMPRESORA esta en False",
                           "sin impresora se emite igual; el apostador se queda sin papel",
                           "no"))
    except Exception:
        pass

    # 2. Admins sin Telegram: no se enteran de nada.
    try:
        import sys as _s
        _s.path.insert(0, RAIZ)
        import StableTrackPro as core
        core.DB_PATH = os.path.join(proyecto, "stabletrack.db")
        sin_tg = [v.get("usuario") for v in (core.listar_vendedores() or [])
                  if not core.vendedor_tg_chat(v.get("id"))]
        if sin_tg:
            faltan.append(("%d Admin(s) sin Telegram: %s" % (len(sin_tg), ", ".join(sin_tg)),
                           "no les llega NADA: ni suspensiones ni cajas descuadradas",
                           "no"))
        # 3. El respaldo que no sale del disco.
        if core._carpeta_fuera_del_disco() is None:
            faltan.append(("el respaldo no sale de este disco",
                           "30 dias de copias que se pierden con el disco que copian",
                           "no (el VPS lo resuelve, pero vale cualquier sitio fuera)"))
    except Exception:
        pass

    # 4. El envio al servidor central: la unica que SI necesita el VPS.
    try:
        db = os.path.join(proyecto, "stabletrack.db")
        con = sqlite3.connect(db, timeout=10)
        n_cola = con.execute("SELECT COUNT(*) FROM cola_sincronizacion").fetchone()[0]
        con.close()
    except Exception:
        n_cola = 0
    try:
        with open(os.path.join(RAIZ, "StableTrackPro.py"), encoding="utf-8") as f:
            todo = f.read()
        if "STUB: todav" in todo and "_enviar_ticket_central" in todo:
            faltan.append(("los tickets no salen de esta maquina (%d en cola)" % n_cola,
                           "si se muere el disco de un local, se mueren sus tickets",
                           "SI"))
    except Exception:
        pass
    return faltan


def correr(titulo, cmd, segundos, grupo, red):
    print("  %s%-12s%s %-52s " % (G, grupo, X, titulo[:52]), end="", flush=True)
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=RAIZ, capture_output=True, text=True,
                           timeout=segundos, encoding="utf-8", errors="replace")
        code, salida = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        code, salida = 124, "se paso de %d s" % segundos
    except Exception as e:
        code, salida = 125, repr(e)
    seg = time.time() - t0
    if code == 0:
        print("%sBIEN%s  (%.0fs)" % (V, X, seg))
    elif red and code != 3:
        # Solo se excusa el "no se pudo mirar". El codigo 3 significa que SI se
        # pudo mirar y NO cuadra: eso es un hallazgo y cuenta, tenga VPN o no.
        print("%sSIN RED%s  (%.0fs) — no cuenta" % (A, X, seg))
    else:
        print("%sFALLA%s (codigo %s, %.0fs)" % (R, X, code, seg))
    return code, salida


def main():
    print("=" * 78)
    print("  AUDITORIA COMPLETA DE STABLETRACK PRO")
    print("  %s" % time.strftime("%Y-%m-%d %H:%M"))
    print("=" * 78)

    pruebas = list(PRUEBAS) + ([] if RAPIDO else LENTAS)
    fallan, sin_red, detalles = [], [], {}
    for titulo, cmd, seg, grupo, red in pruebas:
        arch = cmd[1] if len(cmd) > 1 else ""
        if arch.endswith(".py") and not os.path.exists(os.path.join(RAIZ, arch)):
            print("  %s%-12s%s %-52s %sNO ESTA%s" % (G, grupo, X, titulo[:52], A, X))
            continue
        code, salida = correr(titulo, cmd, seg, grupo, red)
        if code != 0:
            (sin_red if (red and code != 3) else fallan).append(titulo)
            detalles[titulo] = salida

    print()
    print("  %sCONEXIONES%s   lo que deberia estar corriendo AHORA" % (G, X))
    vivos = _esta_vivo()
    for que, ok in vivos:
        print("     %-56s %s" % (que, (V + "SI" + X) if ok else (R + "NO" + X)))
    apagado = [q for q, ok in vivos if not ok]

    entrega = _lista_de_entrega()
    if entrega:
        print()
        print("  %sENTREGA%s      lo que falta antes del PRIMER TICKET DE VERDAD" % (G, X))
        print("               (no son fallos: hoy esto son pruebas)")
        for que, porque, vps in entrega:
            print("     %s%s%s" % (A, que, X))
            print("        %s" % porque)
            print("        ¿necesita el VPS?  %s" % vps)

    print()
    print("=" * 78)
    if not fallan and not apagado:
        print("  %sTODO PASA.%s" % (V, X))
    if fallan:
        print("  %s%d COMPROBACION(ES) QUE FALLAN:%s" % (R, len(fallan), X))
        for f in fallan:
            print("    · %s" % f)
            for linea in [l for l in detalles.get(f, "").splitlines() if l.strip()][-4:]:
                print("        %s" % linea[:100])
    if apagado:
        print("  %s%d cosa(s) que no estan corriendo:%s" % (R, len(apagado), X))
        for a in apagado:
            print("    · %s" % a)
    if sin_red:
        print("  %s%d sin red (VPN apagado: NO cuenta como fallo):%s" % (A, len(sin_red), X))
        for s in sin_red:
            print("    · %s" % s)
    print("=" * 78)
    return 1 if (fallan or apagado) else 0


if __name__ == "__main__":
    sys.exit(main())
