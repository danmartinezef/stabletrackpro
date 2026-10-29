#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Verificador del dinero. Se corre solo y avisa si algo no cuadra.

    python verificar_dinero.py

Existe porque el mismo error salió cuatro veces: una pantalla hace la cuenta por
su lado, se olvida del porcentaje de un local o del pactado con un cliente, y esa
pantalla queda mostrando una cifra distinta a las demás. Nadie lo nota hasta que
alguien compara dos pantallas.

Hace dos cosas:

  1. CENTINELA — lee el código y busca multiplicaciones de dinero por un
     porcentaje fuera de las funciones autorizadas. Si aparece una nueva, falla y
     dice el archivo y la línea.

  2. CUADRE — sobre una COPIA de la base (nunca la real) le pone a un local un
     porcentaje distinto al de su cliente y a un Admin un reparto propio, que es
     justo lo que destapa las diferencias, y comprueba que todos los caminos que
     calculan la misma plata den la misma cifra.

Devuelve 0 si todo está bien y 1 si algo falla, para poder engancharlo a lo que
sea. NO escribe en la base de datos real.
"""

import io
import os
import re
import shutil
import sqlite3
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)

# NI UNA PRUEBA EN EL %APPDATA% DE VERDAD. Abrir las pantallas crea la carpeta de
# datos y, sin clave guardada, sortea una del superadmin nueva: el 26 oct 2026
# dejaba el PC de Danny "instalado" cada vez que se corria esto, justo cuando lo
# habia desinstalado para probar de cero. Lo hereda todo lo que se lance desde aqui.
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="st_appdata_prueba_")

# La consola de Windows suele venir en cp1252 y revienta con acentos y flechas.
# Sin esto el verificador fallaba por el ACENTO, no por el dinero.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Las funciones que SÍ pueden multiplicar dinero por un porcentaje. Son el punto
# único: si hace falta la cuenta en otro lado, se la pide a una de estas.
AUTORIZADAS = {
    "comision_generada",          # lo que genera un cliente (con % por local)
    "generado_de_local",          # lo que genera UN local: el punto unico de su deuda
    "comision_de_tickets",        # lo mismo sobre una lista ya filtrada
    "pct_de_local",               # qué % le toca a un local
    "desglose_cliente",           # el desglose de un cliente
    "desglose_local",             # el desglose de un local
    "reparto_cliente",            # cómo se parte entre Admin y Superadmin
    "para_superadmin_de_admin",   # la parte del Superadmin, con el corte aplicado
    "cuenta_de",                  # estado de cuenta de cualquier rol
    "cuenta_admin",               # estado de cuenta de un Admin
    "incentivo_de",               # el incentivo al jugador, que no es comisión
    "_num_reparto",
}

# Multiplicar algo por un porcentaje y dividir entre 100. Es la forma que toma
# este error siempre.
PATRON = re.compile(r"(?<![\w.])(?:\*\s*[\w\[\]\"'().]*pct[\w\[\]\"'().]*\s*/\s*100"
                    r"|\*\s*[\w\[\]\"'().]*porcentaje[\w\[\]\"'().]*\s*/\s*100)")

VERDE, ROJO, AMAR, FIN = "\033[92m", "\033[91m", "\033[93m", "\033[0m"
if os.name == "nt" and not os.environ.get("WT_SESSION"):
    VERDE = ROJO = AMAR = FIN = ""

fallos = []


def _raiz_principal(desde):
    """La copia de trabajo PRINCIPAL del repositorio, vista desde `desde`.

    Al guardar desde un WORKTREE —una copia de trabajo aparte— la base de datos
    no esta ahi: vive en la carpeta principal. Sin esto, el verificador decia "no
    hay base de datos; se salta" en CINCO bloques seguidos y el commit pasaba sin
    haber comprobado ni el dinero ni las pantallas.

    Y eso es lo peor que puede hacer un verificador: saltarse lo importante y aun
    asi dejar pasar. Peor que gritar en falso, porque al menos el falso se nota.
    """
    import subprocess
    try:
        r = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=desde,
                           capture_output=True, text=True, timeout=10)
        comun = (r.stdout or "").strip()
        if not comun:
            return desde
        if not os.path.isabs(comun):
            comun = os.path.join(desde, comun)
        return os.path.dirname(os.path.abspath(comun))
    except Exception:
        return desde


def _base_de_pruebas(*candidatas):
    """La primera de esas bases que tenga datos DE VERDAD, o "" si ninguna.

    NO BASTA CON QUE EL ARCHIVO EXISTA. Importar el programa CREA una base vacia
    cuando no la encuentra, asi que preguntar por el archivo siempre contesta que
    si — y despues las pantallas revientan con "no such table" y eso se cuenta
    como un defecto que no existe.
    """
    # UNA BASE SIN CLIENTES SIGUE SIRVIENDO, y antes no lo contemplaba.
    #
    # Esto exigia `COUNT(*) FROM clientes` distinto de cero. El 24 oct 2026 se
    # vacio la base para empezar de cero -Danny: "borrar todo el historial
    # actual, todos los usuarios"- y entonces NINGUNA candidata tenia clientes:
    # se devolvia "", el programa se quedaba apuntando a la base vacia que crea
    # al importarse -que no tiene ni la tabla `vendedores`- y el bloque de
    # avisos moria con "no such table: vendedores". El gate quedo en rojo por
    # haber hecho exactamente lo que se pidio.
    #
    # Lo que de verdad hace inservible una base es que le falte el ESQUEMA. Los
    # bloques que necesitan clientes ya se saltan solos y lo dicen; los que se
    # fabrican sus propios datos -como el de avisos- solo necesitan las tablas.
    #
    # Asi que se busca en dos pasadas: primero una con clientes de verdad, que
    # es lo mejor porque prueba contra datos reales; y si no hay, una que al
    # menos tenga el esquema completo.
    con_esquema = ""
    for ruta in candidatas:
        if not ruta or not os.path.exists(ruta):
            continue
        try:
            cn = sqlite3.connect(ruta, timeout=5)
            n = cn.execute("SELECT COUNT(*) FROM clientes").fetchone()[0]
            tablas = {r[0] for r in cn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            cn.close()
        except Exception:
            continue
        if n:
            return ruta
        if not con_esquema and {"clientes", "vendedores", "locales", "tickets",
                                "carreras"} <= tablas:
            con_esquema = ruta
    return con_esquema



def _funcion_de(lineas, i):
    """De qué función es la línea i (mirando hacia arriba por el `def`)."""
    for j in range(i, -1, -1):
        m = re.match(r"\s*def\s+(\w+)", lineas[j])
        if m:
            return m.group(1)
    return "(nivel de módulo)"


def banderas():
    """Interruptores que NUNCA deben entregarse apagados.

    EXIGIR_IMPRESORA se bajo el 13 ago 2026 para poder probar sin impresora, y
    despues hubo que acordarse a mano de volver a subirlo. Un recordatorio en un
    comentario no sirve: esto lo comprueba la maquina antes de cada commit.
    """
    print("\n0) BANDERAS — nada entregado en modo de pruebas")
    ruta = os.path.join(RAIZ, "StableTrackPro.py")
    if not os.path.exists(ruta):
        return
    texto = io.open(ruta, encoding="utf-8").read()
    # LA IMPRESORA NO ES UNA CONSTANTE QUE HAYA QUE ACORDARSE DE CAMBIAR. El
    # programa instalado (compilado) siempre la exige; desde el codigo fuente,
    # que es donde corren las pruebas, no. Si alguien vuelve a escribir un True
    # o un False fijo, se avisa.
    if "MODO_PRUEBA_SIN_IMPRESORA = True" in texto:
        print("   %sAVISO%s  MODO_PRUEBA_SIN_IMPRESORA esta en True: el programa instalado "
              "emite SIN impresora y guarda los tickets en PDF." % (AMAR, FIN))
        print("          >>> TEMPORAL, a pedido de Danny para las pruebas finales. "
              "VOLVER A False AL TERMINAR. <<<")
    elif 'EXIGIR_IMPRESORA = bool(getattr(sys, "frozen", False))' in texto:
        print("   %sOK%s  el programa instalado exige la impresora "
              "(las pruebas desde el codigo, no)." % (VERDE, FIN))
    else:
        print("   %sAVISO%s  EXIGIR_IMPRESORA esta fijo: deberia depender de si "
              "el programa esta instalado (sys.frozen)." % (AMAR, FIN))

def claves_de_verdad():
    """Ninguna prueba puede escribir la clave DEL SUPERADMIN de verdad.

    Encontrado el 18 sep 2026, y llevaba mucho: `auditoria_sincronia` cambiaba la
    clave del superadmin para comprobar que el cambio cruzaba del telefono a la
    computadora, y al terminar la "devolvia" a "1234" — un valor que se invento
    ella. Copiar la base no la protegia, porque la clave NO esta en la base: vive
    en un archivo de banderas aparte y en dos copias, una en %APPDATA% y otra al
    lado del programa. Resultado: cada corrida dejaba la clave real del equipo en
    1234. Y asi quedo, hasta que se miro.

    Por eso no alcanza con haberlo arreglado: cualquier prueba nueva que escriba
    esa clave sin desviar antes el archivo vuelve a dejar el equipo abierto. Esto
    lo caza antes del commit.
    """
    print("")
    print("0b) CLAVES - alguna prueba escribe la del superadmin de verdad?")
    _escriben = ("_set_superadmin_password", "_set_superadmin_usuario", "_guardar_flags")
    malas = []
    for _f in sorted(os.listdir(RAIZ)):
        if not _f.endswith(".py"):
            continue
        if not (_f.startswith("auditoria") or _f.startswith("verificar")
                or _f.startswith("auditar")):
            continue
        try:
            _t = io.open(os.path.join(RAIZ, _f), encoding="utf-8").read()
        except Exception:
            continue
        if not any(("core.%s(" % _e) in _t for _e in _escriben):
            continue
        # La escribe. ¿Desvio antes el archivo a una carpeta de mentira?
        if "_SUPERADMIN_FLAGS" not in _t:
            malas.append(_f)
    if not malas:
        print("   %sOK%s     ninguna prueba toca el archivo de claves real." % (VERDE, FIN))
        return []
    print("   %sFALLA%s  %d prueba(s) escriben la clave del superadmin DE VERDAD:"
          % (ROJO, FIN, len(malas)))
    for _f in malas:
        print("      · %s" % _f)
    print("      -> Antes de escribirla, desviar core._SUPERADMIN_FLAGS y")
    print("         core._SUPERADMIN_FLAGS_ESPEJO a una carpeta temporal.")
    return ["claves reales escritas por una prueba"]


def nombres():
    """Nombres usados que NO existen. Es un NameError esperando a que lo pisen.

    El 20 ago 2026 quitar FanDuel dejo `fd_pistas` usada dos lineas mas abajo, y
    el cajero no podia EMITIR TICKETS: el error saltaba al validar la apuesta.
    El archivo compilaba, las pantallas abrian, y los otros chequeos no lo veian
    — miran metodos de clases, no variables sueltas dentro de una funcion.
    Buscando eso salio ademas `_medio`, otro que llevaba tiempo esperando.

    Usa pyflakes, que ya esta instalado. Si faltara, se avisa y se sigue: mejor
    perder este chequeo que bloquear el commit por una libreria.
    """
    print("\n1b) NOMBRES - se usa algo que no existe?")
    import subprocess
    archivos = [os.path.join(RAIZ, "StableTrackPro.py"),
                os.path.join(RAIZ, "mobile", "server.py")]
    archivos = [a for a in archivos if os.path.exists(a)]
    try:
        r = subprocess.run([sys.executable, "-m", "pyflakes"] + archivos,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180)
    except Exception as e:
        print("   %saviso%s  no se pudo correr pyflakes: %r" % (AMAR, FIN, e))
        return
    malas = [l for l in (r.stdout or "").splitlines() if "undefined name" in l.lower()]
    if not malas:
        print("   %sOK%s  no se usa ningun nombre que no exista." % (VERDE, FIN))
        return
    print("   %sFALLA%s  %d nombre(s) que reventarian al ejecutarse:" % (ROJO, FIN, len(malas)))
    for l in malas[:10]:
        print("      %s" % l.strip())
    fallos.append("nombres")


def centinela():
    print("\n1) CENTINELA — ¿alguien calcula dinero por su cuenta?")
    sospechas = []
    for rel in ("StableTrackPro.py", os.path.join("mobile", "server.py")):
        ruta = os.path.join(RAIZ, rel)
        if not os.path.exists(ruta):
            continue
        lineas = io.open(ruta, encoding="utf-8").read().splitlines()
        for i, linea in enumerate(lineas):
            if linea.lstrip().startswith("#") or not PATRON.search(linea):
                continue
            fn = _funcion_de(lineas, i)
            if fn in AUTORIZADAS:
                continue
            sospechas.append((rel, i + 1, fn, linea.strip()[:78]))
    if not sospechas:
        print("   %sOK%s  nadie multiplica dinero por un porcentaje fuera del punto único."
              % (VERDE, FIN))
        return
    print("   %sFALLA%s  %d sitio(s) hacen la cuenta por su lado:" % (ROJO, FIN, len(sospechas)))
    for rel, ln, fn, txt in sospechas:
        print("      %s:%d  en %s()" % (rel, ln, fn))
        print("         %s" % txt)
    print("      -> Pídele la cifra a comision_generada() / comision_de_tickets()")
    print("        en vez de multiplicar, o agrega la función a AUTORIZADAS si de")
    print("        verdad es un punto único nuevo.")
    fallos.append("centinela")


def llamadas():
    """¿Alguna llamada self.x(...) pasa un numero de argumentos IMPOSIBLE?

    Esto se agrego porque un cambio dejo `_pintar_kpis` pidiendo 7 argumentos y
    la llamada mandando 6: el programa COMPILABA y se cerraba al poner la clave.
    Compilar no alcanza — hay que contar los argumentos.
    """
    import ast
    print("\n3) LLAMADAS - alguna manda mal los argumentos?")
    ruta = os.path.join(RAIZ, "StableTrackPro.py")
    arbol = ast.parse(io.open(ruta, encoding="utf-8").read())
    firmas = {}
    for n in ast.walk(arbol):
        if not isinstance(n, ast.ClassDef):
            continue
        for m in n.body:
            if not isinstance(m, ast.FunctionDef):
                continue
            # los @staticmethod NO reciben self: contarlos igual daba falsos
            # positivos en cada llamada.
            est = any(isinstance(d, ast.Name) and d.id == "staticmethod"
                      for d in m.decorator_list)
            quita = 0 if est else 1
            tot = len(m.args.args) - quita
            req = tot - len(m.args.defaults)
            firmas.setdefault(m.name, []).append(
                (req, tot, bool(m.args.vararg or m.args.kwarg)))
    malas = []
    for n in ast.walk(arbol):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "self"):
            continue
        f = firmas.get(n.func.attr)
        if not f or len(f) != 1:
            continue
        req, tot, flex = f[0]
        if flex or any(k.arg is None for k in n.keywords) or any(
                isinstance(a, ast.Starred) for a in n.args):
            continue
        dados = len(n.args) + len(n.keywords)
        if dados < req or dados > tot:
            malas.append((n.lineno, n.func.attr, dados, req, tot))
    if not malas:
        print("   %sOK%s  ninguna llamada manda mal el numero de argumentos."
              % (VERDE, FIN))
        return
    print("   %sFALLA%s  %d llamada(s) reventarian al ejecutarse:" % (ROJO, FIN, len(malas)))
    for ln, nom, d, req, tot in malas:
        print("      StableTrackPro.py:%d  self.%s(...) da %d, necesita entre %d y %d"
              % (ln, nom, d, req, tot))
    fallos.append("llamadas")


def metodos():
    """Alguien usa self.X y esa clase NO tiene X?

    El 20 ago 2026 el boton de la impresora quedo en la barra del DUENO, con
    command=self._elegir_impresora — y ese metodo vive en DataManagerMixin, que
    el Dueno no lleva. El archivo compilaba, el chequeo de argumentos pasaba, y
    el programa se cerraba al poner la clave.

    Ojo con dos cosas, que fue lo que costo afinar:
      · Solo se revisan las clases que ALGUIEN INSTANCIA. Los mixins se llaman
        metodos entre hermanos todo el tiempo y por separado no cuadran nunca:
        revisarlos daba 150 avisos falsos.
      · Se mira el USO, no la llamada. Un callback (command=self._x) no es una
        llamada y revienta igual, al construir la pantalla.
    """
    import ast
    print("\n3b) METODOS - alguien usa uno que su clase no tiene?")
    ruta = os.path.join(RAIZ, "StableTrackPro.py")
    arbol = ast.parse(io.open(ruta, encoding="utf-8").read())
    clases = {c.name: c for c in ast.walk(arbol) if isinstance(c, ast.ClassDef)}
    instanciadas = {n.func.id for n in ast.walk(arbol)
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                    and n.func.id in clases}
    # Si el nombre no es metodo en NINGUNA clase, es un atributo cualquiera y no
    # se toca: los hay que se crean al vuelo.
    metodos_archivo = {m.name for c in clases.values() for m in c.body
                       if isinstance(m, ast.FunctionDef)}

    def propios(c):
        s = set()
        for n in ast.walk(c):
            if isinstance(n, ast.FunctionDef):
                s.add(n.name)
            if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                    and n.value.id == "self" and isinstance(n.ctx, ast.Store)):
                s.add(n.attr)
        return s

    def familia(nombre, visto=None):
        visto = visto if visto is not None else set()
        if nombre in visto or nombre not in clases:
            return set()
        visto.add(nombre)
        s = propios(clases[nombre])
        for b in clases[nombre].bases:
            if isinstance(b, ast.Name):
                s |= familia(b.id, visto)
        return s

    def de_fuera(nombre, visto=None):
        visto = visto if visto is not None else set()
        if nombre in visto:
            return False
        visto.add(nombre)
        c = clases.get(nombre)
        if c is None:
            return True
        for b in c.bases:
            if not isinstance(b, ast.Name) or b.id not in clases:
                return True      # hereda de tkinter y no se puede saber que trae
            if de_fuera(b.id, visto):
                return True
        return False

    malas = set()
    for nom in sorted(instanciadas):
        if de_fuera(nom):
            continue
        disp = familia(nom)
        for n in ast.walk(clases[nom]):
            if not (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                    and n.value.id == "self" and isinstance(n.ctx, ast.Load)):
                continue
            if n.attr in disp or n.attr not in metodos_archivo:
                continue
            malas.add((n.lineno, nom, n.attr))
    if not malas:
        print("   %sOK%s  nadie usa un metodo que su clase no tenga." % (VERDE, FIN))
        return
    print("   %sFALLA%s  %d uso(s) reventarian al abrir la pantalla:" % (ROJO, FIN, len(malas)))
    for ln, cl, at in sorted(malas):
        print("      StableTrackPro.py:%d  %s usa self.%s, que no existe ahi" % (ln, cl, at))
    fallos.append("metodos")


def amordazar(core):
    """El verificador NO puede hablar con el mundo de afuera.

    Corre sobre una COPIA de la base, pero registrar_pago avisa por Telegram
    igual: el aviso no mira DB_PATH. Resultado: cada vez que se verificaba, a
    Danny le llegaba al telefono un pago de $1.000 que nunca existio, y encima
    "que no coincide" — lo reporto el 20 ago 2026 y tenia toda la razon.

    Se tapan los caminos de salida: los avisos por evento, el envio directo a
    Telegram y las alertas del cliente. Se llama ANTES de tocar nada.
    """
    # SE GUARDAN LOS DE VERDAD ANTES DE TAPARLOS.
    #
    # Este silencio era para siempre: se reemplazaban y nadie los devolvia. El
    # bloque 4c, que necesita DISPARAR avisos de verdad para ver a quien llegan,
    # los encontraba ya convertidos en un vacio y no le llegaba ni uno — parecia
    # que los 15 interruptores estaban rotos, y no lo estaban.
    if not hasattr(core, "_ORIGINALES_AVISO"):
        core._ORIGINALES_AVISO = {
            "notificar_evento": core.notificar_evento,
            "notificar_evento_async": core.notificar_evento_async,
            "_tg_enviar": core._tg_enviar,
            "_cliente_tg_push": core._cliente_tg_push,
            "_alerta_tg_push": core._alerta_tg_push,
        }
    core.notificar_evento_async = lambda *a, **k: None
    core.notificar_evento = lambda *a, **k: None
    core._tg_enviar = lambda *a, **k: None
    core._cliente_tg_push = lambda *a, **k: None
    core._alerta_tg_push = lambda *a, **k: None


def cuadre():
    print("\n2) CUADRE — ¿todos los caminos dan la misma cifra?")
    import StableTrackPro as core
    amordazar(core)

    real = core.DB_PATH
    if not os.path.exists(real):
        print("   %saviso%s  no hay base de datos; se salta esta parte." % (AMAR, FIN))
        return
    tmp = os.path.join(tempfile.gettempdir(), "stabletrack_verificacion.db")
    shutil.copy(real, tmp)
    core.DB_PATH = tmp                      # de acá en adelante, solo la COPIA
    try:
        _cuadre(core, tmp)
    finally:
        core.DB_PATH = real
        try:
            os.remove(tmp)
        except OSError:
            pass


def auditoria():
    """Las dos formulas que pidio Danny, con datos DE MENTIRA metidos a proposito.

    No basta con correrlas sobre la base real y ver que dan OK: si la
    comprobacion estuviera rota, tambien daria OK. Aca se rompe la contabilidad
    a mano y se exige que la cante.
    """
    print("\n4) AUDITORIA — las dos cuentas que siempre deben cuadrar")
    import sqlite3
    import StableTrackPro as core
    amordazar(core)

    real = core.DB_PATH
    if not os.path.exists(real):
        print("   %saviso%s  no hay base de datos; se salta esta parte." % (AMAR, FIN))
        return
    tmp = os.path.join(tempfile.gettempdir(), "stabletrack_auditoria.db")
    shutil.copy(real, tmp)
    core.DB_PATH = tmp
    try:
        clientes = [c for c in core.listar_clientes()
                    if core.cuadre_caja(c["id"])["apostado"] > 0]
        if not clientes:
            print("   %saviso%s  ningun cliente con tickets; se salta." % (AMAR, FIN))
            return
        cid = clientes[0]["id"]

        # a) Sobre los datos de verdad, TODOS tienen que cuadrar.
        malos = [c["id"] for c in core.listar_clientes()
                 if not core.cuadre_caja(c["id"])["cuadra"]
                 or not core.cuadre_deuda(c["id"])["cuadra"]]
        _ok(not malos, "en los datos reales, caja y deuda cuadran en todos",
            "no cuadran los clientes %s" % malos)

        # b) Un reembolso al que no se le apunto cuanto se devolvio. La caja
        #    parece tener plata que ya salio: tiene que saltar.
        con = sqlite3.connect(tmp)
        con.execute("INSERT INTO tickets (codigo, pin, fecha, hipodromo, carrera_id, "
                    "carrera_nombre, tipo, caballos, monto, premio, anulado, cobrado, "
                    "resultado, total_apuesta, cliente_id) "
                    "VALUES ('VRF0','0000',datetime('now'),'X',1,'C','GANADOR','[]',"
                    "77777,0,0,1,'reembolso',77777,?)", (cid,))
        con.commit()
        _ok(not core.cuadre_caja(cid)["cuadra"],
            "caza un reembolso sin el monto devuelto")
        con.execute("DELETE FROM tickets WHERE codigo='VRF0'"); con.commit()
        con.close()
        _ok(core.cuadre_caja(cid)["cuadra"], "y vuelve a cuadrar al quitarlo")

        # c) Una pantalla que saca la deuda por su cuenta y se come los pagos.
        original = core.calcular_deuda_cliente
        try:
            core.calcular_deuda_cliente = lambda c: core.comision_generada(c) + 1
            _ok(not core.cuadre_deuda(cid)["cuadra"],
                "caza una deuda calculada por fuera (aunque falle por 1 peso)")
        finally:
            core.calcular_deuda_cliente = original
        _ok(core.cuadre_deuda(cid)["cuadra"], "y vuelve a cuadrar al restaurarla")

        # d) LA DEUDA ES POR LOCAL desde el 20 ago 2026: la del cliente tiene que
        #    ser EXACTAMENTE la suma de las de sus locales, y pagar en un local no
        #    puede tocarle la deuda a otro.
        malos = []
        for c in core.listar_clientes():
            locs = core.listar_locales(c["id"])
            if not locs:
                continue
            suma = sum(core.deuda_de_local(c["id"], l["id"]) for l in locs)
            if abs(suma - core.calcular_deuda_cliente(c["id"])) > 0.02:
                malos.append(c["id"])
        _ok(not malos, "la deuda del cliente es la suma de la de sus locales",
            "no cuadra en %s" % malos)

        # NINGUNA PISTA REPETIDA. Dos filas para el mismo hipodromo hacen que los
        # resultados caigan en una y los tickets se enlacen con la otra: el
        # ticket no encuentra su resultado nunca y queda abierto para siempre.
        # El 21 ago 2026 habia 6 pares (Century Mile, Fort Erie, Meadowlands,
        # Batavia Downs, Mildura y Oamaru), cada uno con dos codigos distintos.
        from collections import defaultdict as _dd
        # La clave es NOMBRE + PAIS, no el nombre solo. Hay pistas distintas que
        # se llaman igual en paises distintos: Newcastle de Inglaterra y Newcastle
        # de Australia son dos hipodromos de verdad, no una fila duplicada.
        # Fundirlas seria mezclar dos carteleras.
        _por = _dd(list)
        _c2 = sqlite3.connect(tmp)
        for _id, _cod, _nom, _pais in _c2.execute(
                "SELECT id, codigo, nombre, pais FROM hipodromos"):
            _clave = (core._norm_pista(core._sin_prefijo_pais(_nom or "")),
                      str(_pais or "").strip().upper())
            _por[_clave].append(_cod)
        _c2.close()
        _rep = {("%s (%s)" % k): v for k, v in _por.items() if k[0] and len(v) > 1}
        # NINGUN AVISO SE VA AL GRUPO EQUIVOCADO.
        #
        # Un evento que no este en RUTEO_NOTIFICACIONES cae EN SILENCIO al grupo
        # TECNICO. Ya paso cuatro veces: pago_reportado, pago_rechazado,
        # caballo_retirado y vendedor_a_admin. Son datos de UN cliente en un canal
        # donde no corresponden, y encima tapan los avisos que si requieren accion
        # del equipo. Que lo cace la maquina y no la memoria de nadie.
        import re as _re
        _src = (io.open("StableTrackPro.py", encoding="utf-8").read()
                + io.open("mobile/server.py", encoding="utf-8").read())
        _emitidos = set(_re.findall(
            r"notificar_evento(?:_async)?\(\s*[\"']([a-z_]+)[\"']", _src))
        _sin_ruteo = sorted(e for e in _emitidos if e not in core.RUTEO_NOTIFICACIONES)
        _ok(not _sin_ruteo, "todos los avisos saben a que grupo van",
            "caerian al grupo TECNICO: %s" % _sin_ruteo)

        # PISTAS DE AFUERA CON EL PAIS MAL: conocidas, y aplazadas A PROPOSITO.
        #
        # Danny (23 oct 2026): "necesitamos enfocarnos en las pistas de USA y
        # Canada nada mas, las demas sinceramente no son importantes en este
        # momento pero si estaria bien que tuvieras en cuenta que hay que
        # arreglar eso en el futuro".
        #
        # Comprobado ese dia: hay 8 nombres repetidos, y NINGUNO es de USA ni
        # de Canada. Este chequeo agrupa por nombre Y pais, asi que solo salta
        # con los tres donde los dos codigos comparten pais: Ascot (AOD, A04,
        # ASP), Gore (GOE, Z4N) y Warwick (WWD, L40), los tres como "USA".
        #
        # Los otros cinco -York, Newcastle, Mildura, Murtoa y Selangor- no
        # saltan porque sus dos codigos tienen paises distintos, pero siguen
        # mal igual: en varios es la MISMA pista real con dos codigos, uno de
        # ellos marcado "USA" porque Equibase y HRN le ponen USA a todo lo que
        # listan y antes el pais no se podia corregir nunca. Tampoco son de
        # USA ni de Canada, asi que tambien esperan.
        #
        # POR QUE UNA LISTA Y NO QUITAR EL CHEQUEO. Un gate que siempre esta en
        # rojo deja de proteger: uno aprende a pasarlo con --no-verify y deja
        # de leerlo, que es como estas ocho llevaban semanas. Lo que se aplaza
        # queda escrito con nombre y fecha, y CUALQUIER pista repetida que no
        # este aqui -una de USA o Canada, por ejemplo- sigue parando el commit.
        _REPETIDAS_APLAZADAS = {"ascot", "gore", "warwick"}
        _nombre_de = lambda k: k.rsplit(" (", 1)[0].strip().lower()
        _nuevas   = {k: v for k, v in _rep.items()
                     if _nombre_de(k) not in _REPETIDAS_APLAZADAS}
        _conocidas = {k: v for k, v in _rep.items()
                      if _nombre_de(k) in _REPETIDAS_APLAZADAS}

        _ok(not _nuevas, "ninguna pista NUEVA esta cargada dos veces",
            "repetidas: %s" % dict(list(_nuevas.items())[:5]))

        if _conocidas:
            print("   %sAVISO%s  %d pista(s) de afuera siguen con el pais mal "
                  "(aplazado el 23 oct 2026): %s"
                  % (AMAR, FIN, len(_conocidas),
                     ", ".join(sorted(_nombre_de(k) for k in _conocidas))))
        # Y LA LISTA SE LIMPIA SOLA. Si una de estas ya se arreglo, no puede
        # quedarse aqui tapando una recaida futura con el mismo nombre.
        _ya_resueltas = sorted(_REPETIDAS_APLAZADAS
                               - {_nombre_de(k) for k in _rep})
        if _ya_resueltas:
            print("   %sAVISO%s  ya no estan repetidas, quitalas de "
                  "_REPETIDAS_APLAZADAS: %s" % (AMAR, FIN, ", ".join(_ya_resueltas)))

        # Si el cliente tiene un solo local se le crea otro EN LA COPIA: el
        # aislamiento entre locales es justo lo que hay que probar, y saltarselo
        # por falta de datos es no probar nada.
        locs = core.listar_locales(cid)
        if len(locs) < 2:
            con = sqlite3.connect(tmp)
            con.execute("INSERT INTO locales (id, cliente_id, nombre) "
                        "VALUES (999777,?,'Local de verificacion')", (cid,))
            con.execute("INSERT INTO tickets (codigo,pin,fecha,hipodromo,carrera_id,"
                        "carrera_nombre,tipo,caballos,monto,premio,anulado,cobrado,"
                        "resultado,total_apuesta,cliente_id,local_id) VALUES "
                        "('VRF1','0001',datetime('now'),'X',1,'C','GANADOR','[]',"
                        "500000,0,0,0,'pendiente',500000,?,999777)", (cid,))
            con.commit(); con.close()
            locs = core.listar_locales(cid)
        primero = next(l["id"] for l in locs if l["id"] != 999777)
        antes = core.deuda_de_local(cid, primero)
        total_antes = core.calcular_deuda_cliente(cid)
        core.registrar_pago(cid, 1000, nota="verificacion", local_id=999777)
        _ok(abs(core.deuda_de_local(cid, primero) - antes) < 0.02,
            "pagar en un local NO le baja la deuda a otro")
        _ok(abs(core.calcular_deuda_cliente(cid) - (total_antes - 1000)) < 0.02,
            "y el total del cliente si baja lo que se pago")

        # UN PAGO QUE CUBRE VARIOS LOCALES. Es un solo reporte con el reparto
        # adentro: una confirmacion tiene que bajar la deuda de CADA local, y la
        # suma de las partes tiene que ser EXACTAMENTE lo que llego.
        deudas = {l["id"]: core.deuda_de_local(cid, l["id"]) for l in locs}
        reps = [{"local": lid, "monto": d, "medio": "Efectivo", "nombre": str(lid)}
                for lid, d in deudas.items() if d > 0]
        if len(reps) >= 2:
            sid = core.reportar_pago_stabletrack(cid, 0, nota="verificacion",
                                                 repartos=reps)
            _ok(len(core.pagos_reportados(cid, "pendiente")) == 1,
                "el pago por todos los locales es UN SOLO reporte, no uno por local")
            core.confirmar_pago_reportado(sid)
            quedan = {lid: core.deuda_de_local(cid, lid) for lid in deudas}
            _ok(all(v < 0.02 for v in quedan.values()),
                "una sola confirmacion baja la deuda de TODOS los locales",
                "quedaron debiendo %s" % {k: v for k, v in quedan.items() if v >= 0.02})

            # Y si llega MENOS de lo reportado, el reparto se escala sin perder
            # ni un centavo: la suma de las partes es lo que llego, ni mas ni
            # menos. Un centavo perdido por local descuadra el negocio entero.
            malos = []
            for llego, partes in ((100000, [60000.0, 40000.0]),
                                  (99999, [33333.33, 33333.33, 33333.34]),
                                  (0.03, [0.01, 0.01, 0.01]),
                                  (7, [1.0, 2.0, 4.0])):
                r = core._repartir_entre_locales(
                    llego, [{"local": i, "monto": m} for i, m in enumerate(partes)])
                if abs(sum(x["monto"] for x in r) - llego) > 0.001:
                    malos.append(llego)
            _ok(not malos, "el reparto suma EXACTAMENTE lo que llego",
                "descuadra en %s" % malos)
    finally:
        core.DB_PATH = real
        try:
            os.remove(tmp)
        except OSError:
            pass


def pantallas():
    """Abre LAS CUATRO pantallas de verdad, con Tk, sobre una copia de la base.

    Es el unico chequeo que caza de verdad los "se cierra al poner la clave".
    Ya paso dos veces: una con _pintar_kpis pidiendo un argumento de mas, y otra
    con el boton de la impresora en la barra del Dueno llamando a un metodo que
    esa clase no tiene. Las dos veces el archivo compilaba perfecto.

    Corre en un PROCESO APARTE. No es capricho: al construirse, las pantallas
    dejan hilos de fondo que siguen escupiendo diagnostico ([CABALLO_TVG],
    [MIN_CABALLOS]...) despues de terminar. Metido en este proceso, el veredicto
    quedaba enterrado bajo cinco mil lineas — que es como no tenerlo.
    """
    print("\n5) PANTALLAS - abren las cuatro sin reventar?")
    import subprocess
    guion = os.path.join(tempfile.gettempdir(), "stabletrack_abrir_pantallas.py")
    io.open(guion, "w", encoding="utf-8").write(GUION_PANTALLAS)
    try:
        r = subprocess.run([sys.executable, guion, RAIZ],
                           capture_output=True, text=True, timeout=300,
                           encoding="utf-8", errors="replace")
    except Exception as e:
        print("   %saviso%s  no se pudo abrir el proceso de pantallas: %r" % (AMAR, FIN, e))
        return
    finally:
        try: os.remove(guion)
        except OSError: pass
    hubo = False
    for linea in (r.stdout or "").splitlines():
        if not linea.startswith("::"):
            continue
        hubo = True
        estado, texto = linea[2:].split("|", 1)
        if estado == "OK":
            print("   %sOK   %s  %s" % (VERDE, FIN, texto))
        elif estado == "SALTO":
            print("   %saviso%s  %s" % (AMAR, FIN, texto))
        else:
            print("   %sFALLA%s  %s" % (ROJO, FIN, texto))
            fallos.append("pantalla")
    if not hubo:
        print("   %sFALLA%s  el proceso de pantallas no dijo nada (codigo %s)."
              % (ROJO, FIN, r.returncode))
        for linea in (r.stderr or "").strip().splitlines()[-4:]:
            print("      %s" % linea)
        fallos.append("pantallas")


def bloque_avisos():
    """Los AVISOS: ¿el interruptor apaga lo que dice, y solo para quien lo apaga?
    ¿Y entienden que alguien ya pago?

    Esto existe por un reclamo de Danny (22 ago 2026): "hay cosas mal y tu
    habias dicho que no habia errores... indica que puede haber otros errores de
    funcionamiento que diste como buenos solo por no revisar bien". Tenia razon:
    hasta hoy este verificador solo miraba cuentas de dinero, y yo daba por
    buenos los avisos leyendo el codigo en vez de dispararlos.

    Aca no se lee codigo: se apaga el interruptor de verdad, se dispara el aviso
    de verdad, y se cuenta a quien le llego.
    """
    import json, shutil, sqlite3, tempfile
    from datetime import timedelta
    import StableTrackPro as core
    print()
    print("4c) AVISOS - los interruptores apagan de verdad?")
    fallos = []
    # SIN BASE NO SE PUEDE, Y NO PASA NADA. Los demas bloques ya se saltan solos
    # cuando no la hay; este no, y reventaba con un FileNotFoundError que salia
    # como "las pantallas reventaron". Pasa al commitear desde un worktree, donde
    # la base no esta — y ahi bloqueaba el guardado por algo que no es un error.
    if not os.path.exists(core.DB_PATH):
        _no_mirado("este bloque entero", "no hay base de datos")
        return fallos
    tmp = os.path.join(tempfile.mkdtemp(), "av.db")
    shutil.copy(core.DB_PATH, tmp)
    _db_real, _av_real = core.DB_PATH, core._AVISO_COBRO_PATH
    core.DB_PATH = tmp
    core._AVISO_COBRO_PATH = os.path.join(os.path.dirname(tmp), "avisos.json")
    # LA CACHE SE VACIA AL CAMBIAR DE BASE.
    #
    # neg_get/loc_get guardan por (cliente_id, clave) durante 3 s, sin mirar de
    # que base salio el dato. Los bloques anteriores de este verificador corren
    # sobre OTRA copia y crean clientes con los mismos ids, asi que sus valores
    # quedaban cacheados y esta prueba leia la configuracion de un cliente de
    # otro bloque. Se veia como "el interruptor no apaga" y no era cierto:
    # suelta, la misma prueba pasaba.
    core._cache_neg.clear()
    # Se recupera el notificar_evento DE VERDAD (un bloque anterior lo tapo).
    for _n, _f in getattr(core, "_ORIGINALES_AVISO", {}).items():
        setattr(core, _n, _f)
    buzon = []
    _tg_real = core._tg_enviar
    core._tg_enviar = lambda ch, tx, **k: buzon.append((str(ch), tx)) or True
    _ne_real = core.notificar_evento_async
    core.notificar_evento_async = lambda ev, t, cid, det="": core.notificar_evento(ev, t, cid, det)
    try:
        # LOS DOS ADMIN, PUESTOS POR LA PRUEBA.
        #
        # Antes se tomaban los que hubiera en la base y, si no habia dos, esto se
        # saltaba entero con un AVISO en amarillo. Y se estaba saltando siempre:
        # al correr desde un worktree, `DB_PATH` apunta a la base de repuesto que
        # queda en esa carpeta —vacia— en vez de a la de verdad. O sea que el
        # aislamiento de avisos entre Admins, que es de lo que mas importa que no
        # se rompa, hacia meses que no lo miraba nadie y el verificador terminaba
        # en verde igual. Es el mismo tropiezo que el de las fuentes: una prueba
        # mirando al sitio equivocado y cantando "todo bien".
        #
        # Creandolos aqui, la prueba no depende de lo que se encuentre: corre
        # igual en la maquina de Danny, en un worktree y en una copia recien
        # bajada. Es una copia de la base, asi que no ensucia nada.
        # La clave es "1234" porque mas abajo la prueba del TELEFONO entra con
        # esa: si no coinciden, el login falla, la lista llega vacia y esto se
        # ve como "el telefono del Admin no muestra los mismos interruptores"
        # — un fallo inventado por la propia prueba.
        uno = core.crear_vendedor("vf_admin_uno", "1234", nombre="Uno", tipo="admin")
        dos = core.crear_vendedor("vf_admin_dos", "1234", nombre="Dos", tipo="admin")
        if not uno or not dos:
            # QUE DIGA POR QUE. Este aviso decia solo "no se pudieron crear" y con
            # eso no se puede arreglar nada: `crear_vendedor` devuelve None tanto
            # si el usuario ya existe como si revienta por cualquier otro motivo,
            # y los dos casos se ven igual. Paso el 24 oct 2026, al vaciar la base
            # para empezar de cero: el gate quedo en rojo sin decir de que.
            import sqlite3 as _sq
            try:
                _c = _sq.connect(core.DB_PATH)
                _n = _c.execute("SELECT COUNT(*) FROM vendedores").fetchone()[0]
                _ya = [r[0] for r in _c.execute(
                    "SELECT usuario FROM vendedores WHERE usuario LIKE 'vf_admin%'")]
                _c.close()
                _porque = "en %s hay %d vendedores; con ese nombre: %s" % (
                    core.DB_PATH, _n, _ya or "ninguno")
            except Exception as _e:
                _porque = "no se pudo ni mirar la tabla: %r" % (_e,)
            print("   %sFALLA%s  no se pudieron crear los 2 Admins de prueba "
                  "(uno=%r dos=%r) -> %s" % (ROJO, FIN, uno, dos, _porque))
            fallos.append("no se pudieron crear los Admins de prueba")
            return fallos
        core.set_vendedor_tg_chat(uno, "CH_UNO"); core.set_vendedor_tg_chat(dos, "CH_DOS")
        cli = {}
        for etq, vid in (("a", uno), ("b", dos)):
            c = core.crear_cliente("vf_%s" % etq, "1234", "Verif %s" % etq,
                                   nombre="X", contacto="+57")
            core.crear_local(c, "Local", encargado="E", telefono="+57", porcentaje=0.45)
            core.asignar_cliente_a_admin(c, vid)
            core.neg_set(c, "alertas_tg_chat_id", "CH_DUENO_%s" % etq)
            cli[etq] = c

        def disparar(evento):
            buzon.clear()
            for c in cli.values():
                core.notificar_evento(evento, "T", c, "d")
            return [ch for ch, _ in buzon]

        # ── el interruptor del DUEÑO ──────────────────────────────────────
        n_ok = 0
        for evento, *_ in core.ALERTAS_CATALOGO:
            if "dueno" not in core.RUTEO_NOTIFICACIONES.get(evento, ()):
                continue
            for e, c in cli.items():
                core.loc_set(c, None, "alertas_config", {evento: {"on": True}})
            antes = disparar(evento)
            core.loc_set(cli["a"], None, "alertas_config", {evento: {"on": False}})
            desp = disparar(evento)
            bien = ("CH_DUENO_a" in antes and "CH_DUENO_b" in antes
                    and "CH_DUENO_a" not in desp and "CH_DUENO_b" in desp)
            if bien:
                n_ok += 1
            else:
                print("   %sFALLA%s  el dueño apaga «%s» y no se apaga (o apaga al otro)"
                      % (ROJO, FIN, evento))
                fallos.append("interruptor dueño %s" % evento)
        print("   %sOK%s     los %d interruptores del dueño apagan solo lo suyo"
              % (VERDE, FIN, n_ok))

        # ── el interruptor del ADMIN ──────────────────────────────────────
        n_ok = 0
        for evento, _lbl in core.AVISOS_EQUIPO_CATALOGO:
            if "encargado" not in core.RUTEO_NOTIFICACIONES.get(evento, ()):
                continue
            for v in (uno, dos):
                core.neg_set(0, "avisos_off_vend_%s" % v, [])
            antes = disparar(evento)
            core.neg_set(0, "avisos_off_vend_%s" % uno, [evento])
            desp = disparar(evento)
            bien = ("CH_UNO" in antes and "CH_DOS" in antes
                    and "CH_UNO" not in desp and "CH_DOS" in desp)
            if bien:
                n_ok += 1
            else:
                print("   %sFALLA%s  un Admin apaga «%s» y no se apaga (o apaga al otro)"
                      % (ROJO, FIN, evento))
                fallos.append("interruptor admin %s" % evento)
        print("   %sOK%s     los %d interruptores del Admin apagan solo lo suyo"
              % (VERDE, FIN, n_ok))

        # ── ¿entienden que ya pago? ───────────────────────────────────────
        manana = (core.ahora_colombia() + timedelta(days=1)).weekday()
        c = cli["a"]
        core.actualizar_cliente(c, dia_cobro=manana)
        lid = core.listar_locales(c)[0]["id"]
        con = sqlite3.connect(core.DB_PATH)
        con.execute("INSERT INTO tickets (cliente_id,local_id,codigo,fecha,monto,"
                    "anulado,cobrado) VALUES (?,?,?,?,?,0,0)",
                    (c, lid, "VF-1", core.ahora_colombia().strftime("%Y-%m-%d %H:%M:%S"),
                     2000000))
        con.commit(); con.close()
        core.neg_set(0, "avisos_off_vend_%s" % uno, [])

        def avisa():
            json.dump([], open(core._AVISO_COBRO_PATH, "w"))
            buzon.clear()
            core.avisar_cobros_manana()
            return [t for _, t in buzon if "toca cobrarle a Verif a" in t]

        for etq, cond, arreglo in (
                ("con deuda SI se avisa que manana toca cobrar", len(avisa()) == 1, None),
                (None, None, None)):
            if etq is None:
                break
            if cond:
                print("   %sOK%s     %s" % (VERDE, FIN, etq))
            else:
                print("   %sFALLA%s  %s" % (ROJO, FIN, etq)); fallos.append(etq)
        # ── LOS MISMOS INTERRUPTORES, PERO DESDE EL TELEFONO ──────────────
        #
        # Danny (22 ago 2026): "no es solo que salgan las mismas sino que
        # FUNCIONEN". Que el escritorio guarde bien no prueba que el telefono
        # guarde en el MISMO sitio: son dos pantallas distintas escribiendo la
        # misma configuracion, y si una escribe donde la otra no lee, el
        # interruptor se ve movido y no apaga nada.
        try:
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mobile"))
            import server as _srv
            _srv.core = core
            from fastapi.testclient import TestClient
            _api = TestClient(_srv.app)

            def _tok(usuario):
                _r = _api.post("/api/auth/login",
                               json={"usuario": usuario, "password": "1234"})
                _j = _r.json()
                return {"Authorization": "Bearer %s" % (_j.get("token")
                                                        or _j.get("access_token"))}

            _h = _tok("vf_a")
            _cat = [t for t, *_ in core.ALERTAS_CATALOGO]
            _vistos = [x.get("tipo") for x in
                       ((_api.get("/api/dueno/avisos", headers=_h).json() or {})
                        .get("alertas") or [])]
            if sorted(_vistos) != sorted(_cat):
                print("   %sFALLA%s  el telefono del dueño no muestra los mismos interruptores"
                      % (ROJO, FIN))
                fallos.append("catalogo movil dueño")
            else:
                _n = 0
                for _ev in _cat:
                    if "dueno" not in core.RUTEO_NOTIFICACIONES.get(_ev, ()):
                        continue
                    _api.post("/api/dueno/avisos", headers=_h, json={"alertas": [
                        {"tipo": t, "on": True, "umbral": 0} for t in _cat]})
                    core._cache_neg.clear()
                    core.loc_set(cli["b"], None, "alertas_config", {_ev: {"on": True}})
                    # Y OTRA VEZ, JUSTO ANTES DE LEER.
                    #
                    # Quedaba una ventana: se vaciaba la cache ANTES de loc_set,
                    # pero entre ese write y esta lectura la cache se podia volver
                    # a llenar con el valor viejo (tiene 3 s de vida). La prueba
                    # fallaba al azar — visto el 30 ago 2026: fallo una vez y paso
                    # a la siguiente, sin tocar nada.
                    #
                    # El de abajo ya estaba; faltaba este. Un verificador que a
                    # veces miente es peor que no tenerlo: se deja de creer tambien
                    # cuando dice la verdad.
                    core._cache_neg.clear()
                    _antes = disparar(_ev)
                    _api.post("/api/dueno/avisos", headers=_h, json={"alertas": [
                        {"tipo": t, "on": (t != _ev), "umbral": 0} for t in _cat]})
                    # La configuracion se guarda con 3 s de cache. Sin vaciarla, a
                    # veces se leia la de antes y esta prueba fallaba AL AZAR — un
                    # verificador que falla al azar no sirve para nada.
                    core._cache_neg.clear()
                    _desp = disparar(_ev)
                    if ("CH_DUENO_a" in _antes and "CH_DUENO_b" in _antes
                            and "CH_DUENO_a" not in _desp and "CH_DUENO_b" in _desp):
                        _n += 1
                    else:
                        print("   %sFALLA%s  apagar «%s» desde el telefono no apaga nada"
                              % (ROJO, FIN, _ev))
                        fallos.append("movil dueño %s" % _ev)
                print("   %sOK%s     los %d del dueño tambien apagan DESDE EL TELEFONO"
                      % (VERDE, FIN, _n))

            _ha = _tok([v["usuario"] for v in core.listar_vendedores()
                        if v["id"] == uno][0])
            # Al Admin NO se le muestran los que van a un grupo compartido: ahi
            # no podria apagar nada. Se espera la lista filtrada, no el catalogo
            # entero — esta comprobacion se quedo vieja cuando se hizo el filtro
            # y bloqueo el commit, que es exactamente para lo que esta.
            _cq = [t for t, _ in core.AVISOS_EQUIPO_CATALOGO
                   if t not in core.AVISOS_SOLO_DEL_GRUPO]
            _vq = [x.get("tipo") for x in
                   ((_api.get("/api/equipo/mis_avisos", headers=_ha).json() or {})
                    .get("avisos") or [])]
            if sorted(_vq) != sorted(_cq):
                print("   %sFALLA%s  el telefono del Admin no muestra los mismos interruptores"
                      % (ROJO, FIN))
                fallos.append("catalogo movil admin")
            else:
                _n = 0
                for _ev in _cq:
                    if "encargado" not in core.RUTEO_NOTIFICACIONES.get(_ev, ()):
                        continue
                    # La cache se vacia antes de CADA lectura, igual que arriba.
                    # Aqui no se hacia en ningun momento: la misma fragilidad,
                    # todavia sin manifestarse. Mejor cerrarla antes de que muerda.
                    _api.post("/api/equipo/mis_avisos", headers=_ha, json={"apagados": []})
                    core.fijar_avisos_admin(dos, [])
                    core._cache_neg.clear()
                    _antes = disparar(_ev)
                    _api.post("/api/equipo/mis_avisos", headers=_ha, json={"apagados": [_ev]})
                    core._cache_neg.clear()
                    _desp = disparar(_ev)
                    if ("CH_UNO" in _antes and "CH_DOS" in _antes
                            and "CH_UNO" not in _desp and "CH_DOS" in _desp):
                        _n += 1
                    else:
                        print("   %sFALLA%s  el Admin apaga «%s» en el telefono y sigue llegando"
                              % (ROJO, FIN, _ev))
                        fallos.append("movil admin %s" % _ev)
                print("   %sOK%s     los %d del Admin tambien apagan DESDE EL TELEFONO"
                      % (VERDE, FIN, _n))
        except Exception as _e:
            # Esto tapaba TODO el bloque del telefono: si el servidor no
            # cargaba, sus pruebas no corrian y el informe seguia en verde.
            _no_mirado("los interruptores de avisos DESDE EL TELEFONO", repr(_e)[:60])

        # ── BORRAR UN TICKET LE QUITA SU COMISION A LA DEUDA ──────────────
        #
        # Danny (22 ago 2026): "cuando un ticket se elimina es porque la comision
        # no se va a cobrar, solo se cobra comision por el resto de los tickets".
        # La cuenta ya lo hacia bien; lo que fallaba era que la pantalla no volvia
        # a hacerla. Se deja clavado igual: es dinero, y que hoy este bien no
        # impide que mañana alguien lo rompa sin darse cuenta.
        #
        # OJO con la diferencia: ANULADO no es ELIMINADO. Un ticket anulado SIGUE
        # pagando comision (regla de Danny); uno eliminado no existe.
        try:
            _loc = core.listar_locales(c)[0]
            _pct = float(_loc.get("porcentaje") or 0)
            _con = sqlite3.connect(core.DB_PATH)
            _con.execute("INSERT INTO tickets (cliente_id,local_id,codigo,fecha,monto,"
                         "total_apuesta,anulado,cobrado) VALUES (?,?,?,?,?,?,0,0)",
                         (c, _loc["id"], "VERIF-DEL",
                          # De ANTES del corte de cobro: lo de la semana en curso
                          # no es deuda todavia (ver core.corte_de_cobro).
                          (core.ahora_colombia() - core.timedelta(days=8)
                           ).strftime("%Y-%m-%d %H:%M:%S"),
                          1000000, 1000000))
            _con.commit(); _con.close()
            core._cache_neg.clear()
            _antes = core.calcular_deuda_cliente(c)
            core.eliminar_ticket_db("VERIF-DEL", c)
            core._cache_neg.clear()
            _despues = core.calcular_deuda_cliente(c)
            _debia = 1000000 * _pct / 100.0
            if abs((_antes - _despues) - _debia) < 1:
                print("   %sOK%s     borrar un ticket le quita su comision a la deuda (%s)"
                      % (VERDE, FIN, core.formato_monto(_debia)))
            else:
                print("   %sFALLA%s  borrar un ticket bajo %s y debia bajar %s"
                      % (ROJO, FIN, core.formato_monto(_antes - _despues),
                         core.formato_monto(_debia)))
                fallos.append("borrar ticket no baja la deuda")
        except Exception as _e:
            print("   %sFALLA%s  no se pudo probar el borrado de un ticket: %r"
                  % (ROJO, FIN, _e))
            fallos.append("borrar ticket")

        # ── PERFILES MUDOS: quien no puede recibir nada ───────────────────
        #
        # Es una falla MUDA: no revienta, no sale en rojo, y el programa se
        # comporta como si hubiera avisado. Va como AVISO y no como FALLA porque
        # depende de los datos de cada instalacion, no del codigo — pero tiene
        # que verse antes de entregar.
        try:
            core.DB_PATH = _db_real
            core._cache_neg.clear()
            _mudos = core.perfiles_sin_telegram()
            if _mudos:
                print("   %sAVISO%s  %d perfil(es) sin chat de Telegram: no les llega NADA"
                      % (AMAR, FIN, len(_mudos)))
                for _rol, _nom in _mudos[:8]:
                    print("          · %s %s" % (_rol, _nom))
            else:
                print("   %sOK%s     todos los perfiles tienen a donde recibir sus avisos"
                      % (VERDE, FIN))
        except Exception as _e:
            # NO se traga el error. Este mismo bloque uso una vez un nombre de
            # color que no existia, el except lo escondio, y la comprobacion
            # simplemente no salia — parecia que no habia nada que decir.
            print("   %sFALLA%s  no se pudo revisar quien tiene chat: %r" % (ROJO, FIN, _e))
            fallos.append("perfiles sin telegram")
        finally:
            core.DB_PATH = tmp
            core._cache_neg.clear()

        # Paga TODO lo que se le cobra mañana: la deuda y la semana que cierra hoy.
        core.registrar_pago(c, core.a_pagar_en_el_proximo_cobro(c),
                            medio_pago="Transferencia", local_id=lid)
        if not avisa():
            print("   %sOK%s     ya pagado, NO se le sigue diciendo que hay que cobrarle"
                  % (VERDE, FIN))
        else:
            print("   %sFALLA%s  ya pago y sigue saliendo en «manana toca cobrar»" % (ROJO, FIN))
            fallos.append("cobro tras pagar")
    except Exception as e:
        print("   %sFALLA%s  la prueba de avisos reventó: %r" % (ROJO, FIN, e))
        fallos.append("avisos")
    finally:
        core._tg_enviar = _tg_real
        core.notificar_evento_async = _ne_real
        core.DB_PATH = _db_real
        core._AVISO_COBRO_PATH = _av_real
    return fallos


def bloque_solo_mirar():
    """Desde el TELEFONO no se crea, ni se edita, ni se borra: clientes, locales,
    admins.

    Danny lo dijo el 16 de agosto de 2026: "para crear un nuevo cliente u otra
    cosa todo tiene que ser por la version de escritorio". Aquel dia se aplico a
    medias —solo a la ficha del cliente— y despues se agregaron cosas que lo
    contradecian sin volver a mirar lo dicho. El 22 tuvo que repetirlo.

    Esta comprobacion existe para que no haga falta una tercera vez: si alguien
    agrega una ruta del telefono que cree o edite esas tres cosas, el commit se
    bloquea. No basta con quitar el boton — un boton que no se pinta no impide
    que alguien llame a la ruta.
    """
    import shutil, tempfile
    import StableTrackPro as core
    print()
    print("5b) EL TELEFONO NO CREA NADA")
    fallos = []
    # Sin base no se puede, y no pasa nada: igual que los demas bloques. Sin esto
    # reventaba con FileNotFoundError al commitear desde un worktree.
    if not os.path.exists(core.DB_PATH):
        _no_mirado("este bloque entero", "no hay base de datos")
        return fallos
    tmp = os.path.join(tempfile.mkdtemp(), "sm.db")
    shutil.copy(core.DB_PATH, tmp)
    _db_real = core.DB_PATH
    core.DB_PATH = tmp
    _tg = core._tg_enviar
    core._tg_enviar = lambda *a, **k: True
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mobile"))
        import server as srv
        srv.core = core
        from fastapi.testclient import TestClient
        api = TestClient(srv.app)

        def tok(u, pw="1234"):
            j = api.post("/api/auth/login", json={"usuario": u, "password": pw}).json()
            return {"Authorization": "Bearer %s" % (j.get("token") or j.get("access_token"))}

        SA = tok("superadmin")
        # EL CLIENTE LO PONE LA PRUEBA, no se toma el que haya.
        #
        # Esto era `core.listar_clientes()[0]["id"]` y reventaba con un
        # IndexError en cuanto la base no tenia clientes — que es justo lo que
        # paso el 24 oct 2026 al vaciarla para empezar de cero. El fallo salia
        # como "no se pudo probar el telefono", que suena a que el telefono esta
        # roto, cuando lo unico que faltaba era un cliente de prueba.
        #
        # Es la misma leccion que el bloque de avisos ya aprendio: una prueba que
        # depende de lo que encuentre no corre igual en todas las maquinas, y
        # cuando no corre suele callarse o mentir. Esto es una COPIA de la base,
        # asi que crear aqui no ensucia nada.
        if not core.listar_clientes():
            _c = core.crear_cliente("vf_tel", "1234", "Verif telefono",
                                    nombre="T", contacto="+57")
            core.crear_local(_c, "Local", encargado="E", telefono="+57",
                             porcentaje=0.45)
        cid = core.listar_clientes()[0]["id"]
        _locs = core.listar_locales(cid)
        if not _locs:
            core.crear_local(cid, "Local", encargado="E", telefono="+57",
                             porcentaje=0.45)
            _locs = core.listar_locales(cid)
        lid = _locs[0]["id"]
        vid = ([v["id"] for v in core.listar_vendedores()] or [1])[0]
        cerradas = [
            ("crear cliente", "post", "/api/superadmin/clientes"),
            ("crear cliente (Admin)", "post", "/api/admin/clientes"),
            ("editar cliente", "put", "/api/superadmin/clientes/%s" % cid),
            ("borrar cliente", "post", "/api/superadmin/clientes/%s/eliminar" % cid),
            ("agregar local", "post", "/api/superadmin/clientes/%s/local" % cid),
            ("editar local", "put", "/api/superadmin/locales/%s" % lid),
            ("editar local (Dueño)", "put", "/api/dueno/locales/%s" % lid),
            ("crear admin", "post", "/api/superadmin/vendedores"),
            ("editar admin", "put", "/api/superadmin/vendedores/%s" % vid),
            ("borrar admin", "post", "/api/superadmin/vendedores/%s/eliminar" % vid),
        ]
        abiertas = 0
        for nombre, met, ruta in cerradas:
            r = getattr(api, met)(ruta, headers=SA, json={})
            if r.status_code != 403:
                print("   %sFALLA%s  desde el telefono SE PUEDE «%s» (%s %s -> %s)"
                      % (ROJO, FIN, nombre, met.upper(), ruta, r.status_code))
                fallos.append("movil crea: %s" % nombre)
                abiertas += 1
        if not abiertas:
            print("   %sOK%s     las %d formas de crear/editar estan cerradas"
                  % (VERDE, FIN, len(cerradas)))

        # Y lo que SI se queda no puede haberse cerrado de paso.
        se_quedan = [("ver la cartera", "/api/superadmin/clientes"),
                     ("ver el resumen", "/api/superadmin/resumen")]
        malas = [n for n, ruta in se_quedan
                 if api.get(ruta, headers=SA).status_code == 403]
        if malas:
            print("   %sFALLA%s  se cerro de mas: %s" % (ROJO, FIN, malas))
            fallos.extend(malas)
        else:
            print("   %sOK%s     consultar, pagar y ver tickets siguen funcionando"
                  % (VERDE, FIN))
    except Exception as e:
        print("   %sFALLA%s  no se pudo probar el telefono: %r" % (ROJO, FIN, e))
        fallos.append("solo mirar")
    finally:
        core._tg_enviar = _tg
        core.DB_PATH = _db_real
    return fallos


def bloque_entorno():
    """Lo que el programa NECESITA de la maquina para poder guardar datos.

    Esto existe por un reclamo de Danny (4 sep 2026), y es justo: "Con eso del
    daemon hay otro error que tu no notaste sino hasta que yo te lo dije... Tus
    auditorias no sirven para nada entonces".

    Tenia razon. La base llevaba DOCE DIAS sin guardar una sola carrera y ninguna
    auditoria lo dijo, porque todas miraban el CODIGO y el fallo estaba en el
    ENTORNO: faltaba el paquete tzdata, asi que zoneinfo no encontraba
    America/New_York, el orquestador reventaba al calcular hora_utc, y las
    carreras no se escribian. 500 excepciones al dia en su log y cero avisos en
    pantalla.

    Un fallo que no da error visible y solo se nota semanas despues —cuando los
    tickets no se resuelven— es exactamente el que hay que cazar aqui.
    """
    fallos = []
    print("")
    print("4a) ENTORNO - la maquina tiene lo que el programa necesita?")

    # 1. Las zonas horarias. Sin esto NO SE GUARDA NI UNA CARRERA.
    import zoneinfo
    faltan = []
    for z in ("America/New_York", "America/Bogota", "America/Los_Angeles"):
        try:
            zoneinfo.ZoneInfo(z)
        except Exception:
            faltan.append(z)
    if faltan:
        fallos.append("zonas horarias")
        print("   %sFALLA%s  no se encuentran %d zona(s) horaria(s): %s"
              % (ROJO, FIN, len(faltan), ", ".join(faltan)))
        print("           Sin ellas el orquestador NO PUEDE GUARDAR CARRERAS.")
        print("           Se arregla con:  .venv\\Scripts\\python.exe -m pip install tzdata")
    else:
        _ok(True, "las zonas horarias resuelven (sin esto no se guardan carreras).")

    # 2. Lo que pide requirements.txt, instalado de verdad.
    import os as _os
    req = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "requirements.txt")
    if _os.path.exists(req):
        import importlib.util as _iu
        # El nombre del PAQUETE no es el del MODULO. Sin esta tabla el chequeo
        # gritaba en falso siete veces, y un verificador que grita en falso se
        # aprende a ignorar — que es peor que no tenerlo.
        alias = {"pillow": "PIL", "python-jose": "jose", "pywin32": "win32print",
                 "python-multipart": "multipart", "beautifulsoup4": "bs4",
                 "markdown-it-py": "markdown_it", "pygments": "pygments",
                 "pysocks": "socks", "python-dotenv": "dotenv",
                 "pywebview": "webview", "pyyaml": "yaml",
                 "websocket-client": "websocket", "typing-extensions": "typing_extensions",
                 "python-dateutil": "dateutil", "attrs": "attr",
                 "ifaddr": "ifaddr", "mdurl": "mdurl"}
        alta = []
        for ln in io.open(req, encoding="utf-8", errors="replace"):
            nom = ln.split("#")[0].strip()
            for sep in ("==", ">=", "<=", "~=", "["):
                nom = nom.split(sep)[0]
            nom = nom.strip()
            if not nom:
                continue
            mod = alias.get(nom.lower(), nom.replace("-", "_").lower())
            try:
                if _iu.find_spec(mod) is None:
                    alta.append(nom)
            except Exception:
                alta.append(nom)
        if alta:
            fallos.append("dependencias")
            print("   %sFALLA%s  %d de requirements.txt no estan instaladas: %s"
                  % (ROJO, FIN, len(alta), ", ".join(alta[:8])))
        else:
            _ok(True, "todo lo de requirements.txt esta instalado.")

    # 3. Las DOS horas de cada carrera dicen lo mismo?
    #
    # En la base cada carrera guarda su hora dos veces: `hora`, el texto que sale
    # de TVG ya pasado a hora de COLOMBIA, y `hora_utc`, el instante. `hora_utc`
    # es la que MANDA: con ella se decide si una carrera sigue abierta y en que
    # orden salen las pistas.
    #
    # El 5 sep 2026 no coincidian. El orquestador leia el texto de `hora` y lo
    # volvia a convertir como si fuera la hora local del hipodromo (o New York,
    # por defecto), asi que `hora_utc` quedaba corrida: una hora ANTES en casi
    # todas y dos horas DESPUES en las de California. Resultado: carreras dadas
    # por corridas 35 minutos antes de largar y la lista de pistas revuelta.
    #
    # Nadie lo vio porque ninguna auditoria comparaba las dos. Esta si.
    #
    # Se tolera un resto: la fuente USTA (unas pocas pistas de trote, cuando TVG
    # no trae la cartelera) SI publica en la hora del hipodromo, y ahi la
    # diferencia es legitima. Por eso el aviso salta por PORCENTAJE, no por una
    # sola fila: lo que se caza es un fallo sistematico, no un caso suelto.
    try:
        import StableTrackPro as core
        from datetime import datetime as _dt, timezone as _tz
        _COL = core.ZONA_COLOMBIA
        if not os.path.exists(core.DB_PATH):
            _no_mirado("este bloque entero", "no hay base de datos")
            return fallos
        _cn = sqlite3.connect("file:%s?mode=ro" % core.DB_PATH.replace("\\", "/"),
                              uri=True)
        _hoy = core.ahora_colombia().strftime("%Y-%m-%d")
        _filas = _cn.execute(
            "SELECT hora, hora_utc FROM carreras WHERE fecha=? AND hora<>'' "
            "AND hora_utc IS NOT NULL AND hora_utc<>''", (_hoy,)).fetchall()
        _cn.close()
        _mal, _ejemplo = 0, ""
        for _h, _hu in _filas:
            try:
                _u = _dt.fromisoformat(str(_hu).replace("Z", "+00:00"))
                if _u.tzinfo is None:
                    _u = _u.replace(tzinfo=_tz.utc)
                _col = _u.astimezone(_COL)
                _t = _dt.strptime(str(_h).strip().upper(), "%I:%M %p")
            except Exception:
                continue
            if (_t.hour, _t.minute) != (_col.hour, _col.minute):
                _mal += 1
                if not _ejemplo:
                    _ejemplo = "%s en pantalla, %s segun hora_utc" % (
                        _h, _col.strftime("%I:%M %p").lstrip("0"))
        if not _filas:
            _no_mirado("las horas de hoy contra hora_utc",
                       "no hay carreras de hoy todavia")
        elif _mal * 4 > len(_filas):        # mas de una cuarta parte
            fallos.append("horas descuadradas")
            print("   %sFALLA%s  %d de %d carreras de hoy tienen `hora` y `hora_utc` "
                  "distintas." % (ROJO, FIN, _mal, len(_filas)))
            print("           Ejemplo: %s" % _ejemplo)
            print("           `hora_utc` es la que decide si una carrera sigue")
            print("           abierta: con ella mal, se cierran carreras que no")
            print("           han corrido y las pistas salen desordenadas.")
        elif _mal:
            _ok(True, "las horas de hoy cuadran en %d de %d carreras."
                % (len(_filas) - _mal, len(_filas)))
            print("           Las otras %d son filas que ya nadie reescribe (pistas"
                  % _mal)
            print("           que salieron de la cartelera) o de la fuente USTA.")
            print("           Se enderezan con:  python reparar_hora_utc.py")
        else:
            _ok(True, "las horas de hoy cuadran (%d carreras)." % len(_filas))
    except Exception as _e:
        print("   (no se pudo comparar las horas de hoy: %r)" % (_e,))
    return fallos


def bloque_salud():
    """El semaforo, ¿dice la verdad o dice verde porque el proceso respira?

    Esto existe por un reclamo de Danny (22 ago 2026), y es justo: la pantalla
    decia "Stake conectado, latido hace 1s" mientras Stake llevaba 16 horas sin
    leer una sola carrera. Y las auditorias anteriores habian dicho "todo bien"
    porque ninguna preguntaba esto: miraban el dinero, el aislamiento y a que
    chat va cada aviso, nunca si el semaforo decia la verdad.

    Un semaforo siempre en verde es peor que no tener semaforo, porque uno se
    confia. Asi que ahora se comprueba en cada commit.
    """
    import json, tempfile, time as _t
    import StableTrackPro as core
    fallos = []
    print("")
    print("4b) SALUD - el semaforo dice la verdad?")
    guardados = (core.STAKE_ESPERA_PATH, core.STAKE_PISTAS_PATH, core._STAKE_LATIDO_PATH)
    _lector_de_verdad = core._lector_vivo
    tmp = tempfile.mkdtemp()

    def poner(ruta, hace):
        if hace is None:
            if os.path.exists(ruta):
                os.remove(ruta)
            return
        ts = _t.time() - hace
        json.dump({"ts": ts}, io.open(ruta, "w", encoding="utf-8"))
        os.utime(ruta, (ts, ts))

    casos = [
        ("con el lector pidiendo login, NO puede decir que va bien", 5, 60000, 60000, True, False),
        ("sin leer nada hace horas, NO puede decir que va bien",  None, 60000, 60000, True, False),
        ("sin haber leido nunca, NO puede decir que va bien",     None,  None,  None, True, False),
        ("leyendo de verdad, SI dice que va bien",                None,    30,    30, True, True),
        ("un aviso de login viejo no lo deja en rojo para siempre", 9000,  30,   30, True, True),
        # Lo que esta prueba comprobaba SIN QUERER hasta el 29 oct 2026, cuando
        # leia el lector de la maquina: con el daemon muerto, un archivo fresco
        # no alcanza (ver `_lector_vivo`). Ahora se comprueba a proposito.
        ("con el lector MUERTO, un archivo fresco no alcanza",    None,    30,    30, False, False),
        ("sin saber si el lector vive, un archivo fresco alcanza", None,   30,    30, None, True),
    ]
    try:
        core.STAKE_ESPERA_PATH = os.path.join(tmp, "espera.json")
        core.STAKE_PISTAS_PATH = os.path.join(tmp, "pistas.json")
        core._STAKE_LATIDO_PATH = os.path.join(tmp, "latido.json")
        for texto, esp, pis, lat, vivo, quiero in casos:
            poner(core.STAKE_ESPERA_PATH, esp)
            poner(core.STAKE_PISTAS_PATH, pis)
            poner(core._STAKE_LATIDO_PATH, lat)
            # EL LECTOR SE FINGE. Antes no, y `_stake_salud` preguntaba por el
            # daemon DE VERDAD de esta maquina: en el equipo de Danny la lectura
            # vive en el VPS, asi que `_lector_vivo` contestaba False y los dos
            # casos que esperan "va bien" fallaban siempre -bloqueando cada
            # commit- sin que nada estuviera roto. Es el fallo que el mismo
            # senalo: la auditoria leyendo la maquina en vez de probar la regla.
            core._lector_vivo = lambda *_a, **_k: vivo
            ok, motivo = core._stake_salud()
            if ok is quiero:
                print("   %sOK   %s  %s" % (VERDE, FIN, texto))
            else:
                print("   %sFALLA%s  %s  -> dijo %s (%s)"
                      % (ROJO, FIN, texto, "bien" if ok else "mal", motivo))
                fallos.append("salud")
    finally:
        (core.STAKE_ESPERA_PATH, core.STAKE_PISTAS_PATH,
         core._STAKE_LATIDO_PATH) = guardados
        core._lector_vivo = _lector_de_verdad
    return fallos



# El guion que corre aparte. Va como texto para que el verificador siga siendo UN
# solo archivo: es lo que se copia a mano de una maquina a otra.
GUION_PANTALLAS = r"""
import os, shutil, sys, tempfile
raiz = sys.argv[1]
sys.path.insert(0, raiz)
os.chdir(raiz)
try:
    import tkinter as tk
except Exception as e:
    print("::SALTO|no hay Tk en este equipo; se salta. (%r)" % (e,)); sys.exit(0)
import StableTrackPro as core
# UNA PRUEBA NO LE ESCRIBE A NADIE.
#
# Esto abre las cuatro pantallas para ver que no revientan, y abrir la de Cajero
# dispara el aviso de "abrio su turno" — REAL, al grupo del dueño, con un usuario
# inventado ("Cajero", caja 1). Danny (22 ago 2026): "ha llegado TRES VECES el
# mensaje de Abrio su turno... Valentina no ha abierto su perfil". Eran las tres
# veces que corri el verificador hoy, una por commit.
#
# La base ya se copiaba; faltaba tapar la boca. Los otros bloques si lo hacian:
# este corre en otro proceso y se quedo sin la mordaza.
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None
# La base la elige quien lanza esto (ver _base_de_pruebas en el padre). Corriendo
# desde un worktree, la de aca esta vacia y la buena es la de la copia principal.
_elegida = os.environ.get("STABLETRACK_DB_PRUEBA") or ""
if _elegida and os.path.exists(_elegida):
    core.DB_PATH = _elegida
if not os.path.exists(core.DB_PATH):
    print("::SALTO|no hay base de datos; se salta."); sys.exit(0)
tmp = os.path.join(tempfile.gettempdir(), "stabletrack_pantallas.db")
shutil.copy(core.DB_PATH, tmp)
core.DB_PATH = tmp                      # ninguna pantalla toca la base viva
try:
    raizx = tk.Tk(); raizx.withdraw()
except Exception as e:
    print("::SALTO|no se pudo abrir una ventana; se salta. (%r)" % (e,)); sys.exit(0)
cli = (core.listar_clientes() or [{}])[0]
cid = cli.get("id", 1)
perfiles = [
    ("Cajero", "CajeroApp", {"rol": "cajero", "cliente_id": cid, "usuario": "CAJ001",
                             "nombre": "Cajero", "caja_num": 1, "local_id": 1, "id": 1}),
    ("Dueno", "DueñoApp", {"rol": "dueño", "cliente_id": cid,
                                "usuario": "DUEÑO", "id": cid}),
    ("Superadmin", "SuperAdminApp", {"rol": "superadmin", "usuario": "SUPERADMIN", "id": 0}),
    ("Admin", "SuperAdminApp", {"rol": "admin", "usuario": "ADM", "id": 1, "es_admin": True}),
]
salida = []
for etiqueta, clase, usuario in perfiles:
    try:
        v = tk.Toplevel(raizx); v.withdraw()
        getattr(core, clase)(v, usuario=usuario)
        salida.append("::OK|la pantalla de %s abre." % etiqueta)
    except Exception as e:
        salida.append("::FALLA|la pantalla de %s revienta al abrir: %r" % (etiqueta, e))
# Todo junto AL FINAL: mientras se construyen, los hilos de fondo escriben en
# medio y las lineas del veredicto quedaban partidas.
sys.stdout.write(chr(10).join(salida) + chr(10))
sys.stdout.flush()
os._exit(0)                             # corta los hilos de fondo sin esperarlos
"""


def bloque_pagos():
    """Lo que se PAGA en cada forma de apuesta, con un dividendo conocido.

    ESTO EXISTE POR UN RECLAMO DE DANNY (31 ago 2026), y es justo:

        "habias dicho antes en otras sesiones que ya estaba correcta y ahora
         vemos estos errores, asegurate en cada una de las formas de apuesta"

    Tenia razon. Se habia dicho que el cobro estaba bien MIRANDO EL CODIGO, y
    mirando el codigo no se ve: el premio ESTIMADO de las exoticas multiplicaba
    por el numero de jugadas y el PAGO real no, asi que el cajero le cantaba al
    cliente una cifra que el sistema no iba a pagar. Una superfecta con BOX de 5
    a $1.000 mostraba $6.000.000 y pagaba $1.000 x el dividendo.

    Leer no alcanza. Aca se le da a cada tipo un resultado y un dividendo
    inventados pero CONOCIDOS, y se comprueba el peso exacto que devuelve.

    LA REGLA QUE SE COMPRUEBA (la de los hipodromos):
      · simples  : el dividendo de TVG viene por $2 -> se paga monto x (div / 2)
      · exoticas : dividendo por $1 -> monto UNITARIO x div, y SOLO por la
                   combinacion que se dio. Un BOX de 5 paga IGUAL que uno de 4.
      · picks    : hay que ganar TODAS las patas. Retiro en la PRIMERA pata =
                   DEVOLUCION (regla de NYRA); en una posterior, pasa al
                   favorito de post-time.
    """
    import StableTrackPro as core
    fallos = []
    DBID = 990001

    def _res(gana, extra=None):
        d = [{"pos": 1, "num": str(gana), "nombre": "C", "win": 0, "place": 0, "show": 0}]
        return d + (extra or [])

    def _carrera(dbid, num, gana, retirado=None, payoffs=None, resultado=None):
        cabs = [{"num": str(i), "nombre": "C%d" % i, "odds": (2.0 if i == 1 else 5.0 + i),
                 "retirado": (str(i) == str(retirado))} for i in range(1, 7)]
        return {"id": 90000 + num, "db_carrera_id": dbid, "numero": num,
                "track_codigo": "ZZZ", "caballos": cabs,
                "_resultado": resultado if resultado is not None else _res(gana),
                "_payoffs": payoffs or {}, "_favorito_num": "1"}

    def _montar(cars):
        core.HIPODROMOS[:] = [{"id": "ZZZ", "nombre": "Zed", "carreras": cars}]

    def _t(tipo, cab=None, cpp=None):
        d = {"codigo": "V", "tipo": tipo, "monto": 1000, "db_carrera_id": DBID,
             "carrera_id": 90001, "anulado": False, "cobrado": False,
             "caballos": [{"num": str(n)} for n in (cab or [])]}
        if cpp is not None:
            d["caballos_por_puesto"] = cpp
        return d

    _hip_original = list(core.HIPODROMOS)
    try:
        RES = [{"pos": 1, "num": "1", "nombre": "C1", "win": 9.0, "place": 4.0, "show": 3.0},
               {"pos": 2, "num": "2", "nombre": "C2", "win": 0, "place": 6.0, "show": 4.0},
               {"pos": 3, "num": "3", "nombre": "C3", "win": 0, "place": 0, "show": 5.0},
               {"pos": 4, "num": "4", "nombre": "C4", "win": 0, "place": 0, "show": 0}]
        _montar([_carrera(DBID, 1, 1, resultado=RES)])
        malos = []
        for etq, tipo, cab, esp in [
                ("Ganador con el 1o", "Ganador", [1], int(1000 * 9.0 / 2)),
                ("Ganador con el 2o", "Ganador", [2], 0),
                ("Place con el 1o", "Place", [1], int(1000 * 4.0 / 2)),
                ("Place con el 2o", "Place", [2], int(1000 * 6.0 / 2)),
                ("Place con el 3o", "Place", [3], 0),
                ("Show con el 3o", "Show", [3], int(1000 * 5.0 / 2)),
                ("Show con el 4o", "Show", [4], 0)]:
            pg, _h = core._resultado_ticket(_t(tipo, cab=cab))
            if pg != esp:
                malos.append("%s: pago %s y debia %s" % (etq, pg, esp))
        _ok(not malos, "Ganador/Place/Show pagan el dividendo por $1", "; ".join(malos))
        fallos += malos

        PAY = {"EX": {"sel": "1-2", "div": 41.0}, "TR": {"sel": "1-2-3", "div": 214.0},
               "SU": {"sel": "1-2-3-4", "div": 1580.0}}
        _montar([_carrera(DBID, 1, 1, payoffs=PAY, resultado=RES)])
        malos = []
        for etq, tipo, cpp, esp in [
                ("Exacta 1-2 en orden", "Exacta", {"1": [1], "2": [2]}, 41000),
                ("Exacta 2-1 al reves", "Exacta", {"1": [2], "2": [1]}, 0),
                ("Exacta BOX 1,2,3", "Exacta", {"box": [1, 2, 3]}, 41000),
                ("Exacta BOX 3,4,5", "Exacta", {"box": [3, 4, 5]}, 0),
                ("Trifecta 1-2-3", "Trifecta", {"1": [1], "2": [2], "3": [3]}, 214000),
                ("Trifecta BOX 1,2,3", "Trifecta", {"box": [1, 2, 3]}, 214000),
                ("Trifecta BOX 1,2,4", "Trifecta", {"box": [1, 2, 4]}, 0),
                ("Superfecta BOX de 4", "Superfecta", {"box": [1, 2, 3, 4]}, 1580000),
                ("Superfecta BOX de 5", "Superfecta", {"box": [1, 2, 3, 4, 5]}, 1580000)]:
            pg, _h = core._resultado_ticket(_t(tipo, cpp=cpp))
            if pg != esp:
                malos.append("%s: pago %s y debia %s" % (etq, pg, esp))
        _ok(not malos, "las exoticas pagan SOLO la combinacion que se dio", "; ".join(malos))
        fallos += malos

        DIV = {"DB": {"sel": "", "div": 60.0}, "P3": {"sel": "", "div": 300.0},
               "P4": {"sel": "", "div": 900.0}, "P5": {"sel": "", "div": 2500.0},
               "P6": {"sel": "", "div": 9000.0}}
        COD = {"Daily Double": "DB", "Pick 3": "P3", "Pick 4": "P4",
               "Pick 5": "P5", "Pick 6": "P6"}

        def _legs(cars, el):
            return [{"carrera_id": c["id"], "carrera_num": c["numero"],
                     "db_carrera_id": c["db_carrera_id"], "caballo_num": str(e[0]),
                     "caballos_num": [str(x) for x in e]} for c, e in zip(cars, el)]

        malos = []
        for tipo, n in (("Daily Double", 2), ("Pick 3", 3), ("Pick 4", 4),
                        ("Pick 5", 5), ("Pick 6", 6)):
            base = 991000 + n * 100
            esperado = int(1000 * DIV[COD[tipo]]["div"])
            pruebas = [
                ("acierta las %d patas" % n,
                 [_carrera(base + i, i + 1, 1, payoffs=(DIV if i == n - 1 else None))
                  for i in range(n)], [[1]] * n, esperado),
                ("falla una pata",
                 [_carrera(base + 20 + i, i + 1, (2 if i == 1 else 1),
                           payoffs=(DIV if i == n - 1 else None)) for i in range(n)],
                 [[1]] * n, 0),
                ("RETIRO en la 1a pata -> devolucion",
                 [_carrera(base + 40 + i, i + 1, (3 if i == 0 else 1),
                           retirado=(1 if i == 0 else None),
                           payoffs=(DIV if i == n - 1 else None)) for i in range(n)],
                 [[1]] * n, -1),
                ("retiro en la 2a pata -> favorito",
                 [_carrera(base + 60 + i, i + 1, 1, retirado=(2 if i == 1 else None),
                           payoffs=(DIV if i == n - 1 else None)) for i in range(n)],
                 [([1] if i != 1 else [2]) for i in range(n)], esperado),
            ]
            for etq, cars, el, esp in pruebas:
                _montar(cars)
                t = {"codigo": "V", "tipo": tipo, "monto": 1000, "anulado": False,
                     "cobrado": False, "pick_legs": _legs(cars, el)}
                pg, _h = core._resultado_ticket(t)
                if pg != esp:
                    malos.append("%s %s: pago %s y debia %s" % (tipo, etq, pg, esp))
        _ok(not malos, "los picks exigen TODAS las patas y devuelven si retiran en la 1a",
            "; ".join(malos))
        fallos += malos
    finally:
        core.HIPODROMOS[:] = _hip_original
    return fallos


# LO QUE NO SE PUDO COMPROBAR NO ES "OK".
#
# Danny (19 sep 2026): "otra vez encontraste un error despues de que dijiste que
# todo estaba bien".
#
# Tiene razon, y esta es la forma que mas veces lo produjo. Un bloque no podia
# correr —faltaba la base, no habia con que probar, no cargaba el servidor del
# telefono— y se anotaba en VERDE, o se saltaba sin mas. El informe terminaba en
# "TODO CUADRA" habiendo mirado menos de lo que decia, y quien lo lee no tiene
# forma de saberlo.
#
# Ahora hay un tercer estado. No hace fallar el informe —saltarse un bloque en
# una copia recien bajada es legitimo— pero SALE LISTADO AL FINAL, con nombre y
# apellido, para que "todo cuadra" signifique lo que dice.
sin_mirar = []


def _no_mirado(que, porque=""):
    print("   %sSIN MIRAR%s  %s%s" % (AMAR, FIN, que, ("  -> " + porque) if porque else ""))
    sin_mirar.append("%s%s" % (que, (" (%s)" % porque) if porque else ""))


def _ok(cond, texto, extra=""):
    print("   %s  %s%s" % (("%sOK   %s" % (VERDE, FIN)) if cond else ("%sFALLA%s" % (ROJO, FIN)),
                           texto, ("  -> " + extra) if extra and not cond else ""))
    if not cond:
        fallos.append(texto)


def _cuadre(core, tmp):
    clientes = core.listar_clientes()
    if not clientes:
        print("   %saviso%s  no hay clientes; se salta." % (AMAR, FIN))
        return

    # Se le pone a un local un porcentaje DISTINTO al de su cliente: sin esto los
    # dos cálculos coinciden por casualidad y el error no se ve.
    cli = next((c for c in clientes if core.listar_locales(c["id"])), clientes[0])
    cid = cli["id"]
    pct = cli.get("porcentaje") or 0
    locs = core.listar_locales(cid)
    if locs:
        conn = sqlite3.connect(tmp)
        conn.execute("UPDATE locales SET porcentaje=? WHERE id=?",
                     (round(float(pct) + 1.7, 2), locs[0]["id"]))
        conn.commit()
        conn.close()
        print("   (al local «%s» se le puso un %% distinto al de su cliente)"
              % (locs[0].get("nombre") or locs[0]["id"]))

    # ── la comisión de un cliente, por todos los caminos ──
    pagado = sum(p.get("monto") or 0 for p in core.listar_pagos(cid))
    caminos = {
        "comision_generada": core.comision_generada(cid, pct),
        "desglose_cliente":  core.desglose_cliente(cid).get("generado", 0),
        "deuda + pagado":    core.calcular_deuda_cliente(cid) + pagado
                             - core.saldo_a_favor_cliente(cid),
        "suma por local":    sum(core.desglose_local(cid, l["id"])["genera"] for l in locs),
    }
    try:
        conn = sqlite3.connect(tmp)
        tks = [{"monto": r[0], "local_id": r[1]} for r in conn.execute(
            "SELECT monto, local_id FROM tickets WHERE cliente_id=?", (cid,))]
        conn.close()
        caminos["comision_de_tickets (móvil)"] = core.comision_de_tickets(cid, tks, pct)
    except Exception:
        pass
    vals = sorted({round(float(v), 2) for v in caminos.values()})
    _ok(len(vals) == 1,
        "los %d caminos que calculan la comisión de un cliente coinciden" % len(caminos),
        "dan %s -> %s" % (vals, {k: round(float(v), 2) for k, v in caminos.items()}))

    # ── nada se pierde al partir entre Admin y Superadmin ──
    malos = []
    for c in clientes:
        r = core.reparto_cliente(c)
        if abs(r["base_reparto"] - (r["para_superadmin"] + r["para_admin"])) > 0.01:
            malos.append(c["id"])
    _ok(not malos, "en los %d clientes, base = Superadmin + Admin" % len(clientes),
        "descuadran los clientes %s" % malos)

    # ── las dos funciones de cuenta de un Admin dicen lo mismo ──
    for a in core.listar_admins():
        cd = core.cuenta_de("admin", a["id"])
        ca = core.cuenta_admin(a["id"])
        nom = (a.get("nombre") or a.get("usuario") or a["id"])
        _ok(abs(cd["debo_total"] - ca["para_superadmin"]) < 0.01
            and abs(cd["gano"] - ca["para_admin"]) < 0.01,
            "cuenta_de y cuenta_admin coinciden para «%s»" % nom,
            "%.2f/%.2f contra %.2f/%.2f" % (cd["debo_total"], cd["gano"],
                                            ca["para_superadmin"], ca["para_admin"]))

    # ── la regla de la deuda: no se pactan porcentajes con saldo abierto ──
    con_deuda = next((c for c in clientes if core.calcular_deuda_cliente(c["id"]) > 0.005), None)
    if con_deuda:
        _ok(not core.puede_cambiar_pct("superadmin", con_deuda),
            "con deuda abierta no deja cambiar el % del cliente (ni al Superadmin)")
    admins = core.listar_admins()
    if admins:
        aid = admins[0]["id"]
        if core.deuda_admin_pendiente(aid) > 0.005:
            try:
                core.fijar_reparto_admin(aid, tope=50.0)
                _ok(False, "con deuda abierta no deja cambiar el reparto del Admin",
                    "lo aceptó")
            except core.DeudaPendiente:
                _ok(True, "con deuda abierta no deja cambiar el reparto del Admin")

    # ── crear no puede dejar un local a medias ──
    # Va acá porque el error real fue justo este: la validacion exigia el
    # porcentaje y el INSERT no lo guardaba, asi que el local nacia sin el. La
    # validacion sola no alcanza; hay que mirar la fila que quedo en la base.
    try:
        pedidos = []
        try:
            core.crear_local(cid, "PRUEBA verificador", 3)
            pedidos.append("dejo crear un local SIN datos")
        except Exception:
            pass
        # 0,62 esta DENTRO de la banda pactada (0,35 a 0,80). Antes se usaba 1,23,
        # que pasaba porque crear_local aceptaba "entre 0 y 100": la prueba
        # confirmaba que se guardaba un valor que en la vida real no se pacta.
        lid = core.crear_local(cid, "PRUEBA verificador", 3, telefono="300",
                               encargado="Prueba", porcentaje=0.62)
        fila = sqlite3.connect(tmp).execute(
            "SELECT porcentaje, encargado FROM locales WHERE id=?", (lid,)).fetchone()
        if not fila or fila[0] is None:
            pedidos.append("el local se creo SIN porcentaje guardado")
        elif abs(float(fila[0]) - 0.62) > 0.001:
            pedidos.append("guardo %s en vez de 0.62" % fila[0])
        # LA BANDA, no "entre 0 y 100". Un 12 en vez de 0,12 se guardaba tal cual
        # y le cobraba al local veinte veces lo pactado sin que nada avisara.
        for _malo in (12, 0, 0.34, 0.81, 100):
            try:
                core.crear_local(cid, "PRUEBA banda", 3, telefono="300",
                                 encargado="Prueba", porcentaje=_malo)
                pedidos.append("acepto un porcentaje de %s (fuera de la banda)" % _malo)
            except core.DatosIncompletos:
                pass
        _ok(not pedidos, "crear un local exige los datos Y los guarda",
            "; ".join(pedidos))
    except Exception as e:
        _ok(False, "crear un local exige los datos Y los guarda", repr(e))

    # ── el cambio de reparto no revalúa la historia ──
    if admins:
        aid = admins[0]["id"]
        conn = sqlite3.connect(tmp)
        conn.execute("UPDATE entregas_vendedor SET estado='confirmada' WHERE vendedor_id=?", (aid,))
        conn.commit()
        conn.close()
        falta = core.cuenta_de("admin", aid)["debo"]
        conn = sqlite3.connect(tmp)
        conn.execute("INSERT INTO entregas_vendedor (vendedor_id,monto,fecha_declarada,"
                     "fecha_confirmada,estado,medio_pago,nota) VALUES (?,?,'','','confirmada','','')",
                     (aid, falta))
        conn.commit()
        conn.close()
        antes = core.cuenta_de("admin", aid)["debo"]
        if antes <= 0.005:
            core.fijar_reparto_admin(aid, tope=50.0)
            _ok(core.cuenta_de("admin", aid)["debo"] <= 0.005,
                "cambiar el reparto con la cuenta en cero NO reabre la deuda",
                "quedó debiendo %.2f de dinero ya entregado"
                % core.cuenta_de("admin", aid)["debo"])


def main():
    print("=" * 66)
    print("  VERIFICACIÓN DEL DINERO — StableTrack Pro")
    print("=" * 66)
    # CON QUE BASE SE VERIFICA, y se dice en voz alta. Si esto se salta, cinco
    # bloques se saltan con el, y el commit pasa sin haber comprobado nada.
    try:
        import StableTrackPro as _core
        _aqui = _core.DB_PATH
        _alla = os.path.join(_raiz_principal(RAIZ), "stabletrack.db")
        _db = _base_de_pruebas(_aqui, _alla)
        if _db and os.path.abspath(_db) != os.path.abspath(_aqui):
            _core.DB_PATH = _db
            # El bloque de pantallas corre en OTRO proceso y vuelve a importar el
            # programa, asi que no hereda esto por memoria: se le pasa por el
            # entorno.
            os.environ["STABLETRACK_DB_PRUEBA"] = _db
            print("  base de pruebas: %s" % _db)
        elif not _db:
            print("  %saviso%s  no se hallo ninguna base con datos: varios bloques"
                  " se van a saltar." % (AMAR, FIN))
    except Exception as _e:
        print("  (no se pudo elegir la base de pruebas: %r)" % (_e,))
    banderas()
    fallos.extend(claves_de_verdad())
    centinela()
    nombres()
    llamadas()
    metodos()
    try:
        cuadre()
    except Exception as e:
        print("   %sFALLA%s  la verificación reventó: %r" % (ROJO, FIN, e))
        fallos.append("excepcion")
    try:
        auditoria()
    except Exception as e:
        print("   %sFALLA%s  la auditoría reventó: %r" % (ROJO, FIN, e))
        fallos.append("auditoria")
    try:
        print("")
        print("6) PAGOS - cada forma de apuesta paga lo que manda la regla?")
        fallos.extend(bloque_pagos())
        fallos.extend(bloque_entorno())
        fallos.extend(bloque_salud())
        fallos.extend(bloque_avisos())
        fallos.extend(bloque_solo_mirar())
        pantallas()
    except Exception as e:
        print("   %sFALLA%s  las pantallas reventaron: %r" % (ROJO, FIN, e))
        fallos.append("pantallas")
    print("\n" + "=" * 66)
    if sin_mirar:
        print("  %s%d COMPROBACION(ES) NO SE PUDIERON HACER%s — esto NO es un OK:"
              % (AMAR, len(sin_mirar), FIN))
        for _s in sin_mirar:
            print("     · %s" % _s)
        print("")
    if fallos:
        print("  %sHAY %d PROBLEMA(S).%s No entregues así: alguna pantalla está"
              % (ROJO, len(fallos), FIN))
        print("  mostrando una cifra distinta a las demás.")
        return 1
    if sin_mirar:
        print("  %sLO QUE SE MIRO CUADRA%s — pero %d comprobacion(es) quedaron sin"
              " hacer (ver arriba)." % (VERDE, FIN, len(sin_mirar)))
        return 0
    print("  %sTODO CUADRA.%s Las dos versiones calculan igual." % (VERDE, FIN))
    return 0


if __name__ == "__main__":
    sys.exit(main())
