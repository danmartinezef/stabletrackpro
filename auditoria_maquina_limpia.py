#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Prueba el programa COMO LO VIVE UN DESCONOCIDO: base vacia, sin configuracion.

POR QUE EXISTE. Danny, 23 oct 2026: "No entiendo como no viste ninguna de estas
fallas las 60 veces que te dije que hicieras auditorias para ver cosas que
estuvieran fallando o no estuvieran bien conectadas o funcionando mal".

Tenia razon, y el motivo es concreto: TODAS las auditorias anteriores leen la
base de datos de produccion -de hecho una tiene un comentario, "la base MAS DE
AFUERA", puesto a proposito para que siempre encuentre la llena- y cada una se
escribio justo despues de un cambio, para comprobar ESE cambio. O sea que
probaban el codigo recien tocado en la unica maquina donde ya funcionaba.

Los tres fallos que aparecieron ese dia solo existen con la base VACIA:

  · `init_db()` reventaba con "no such table: main.carreras" y el programa NO
    ARRANCABA en un computador nuevo.
  · Ningun codigo de activacion podia funcionar: se buscaba en la base local,
    que esta vacia, asi que el codigo bueno tambien decia "invalido".
  · Un codigo mal teclado reventaba con AttributeError en vez de avisar, y
    Tkinter se tragaba el error: el boton no hacia nada.

Ninguna auditoria habia creado nunca una base vacia. Esta si.

QUE MIRA, Y EN QUE ORDEN
  1. Que el programa arranque de cero (base vacia, sin config).
  2. Que las entradas MALAS se contesten, no revienten.
  3. Que no haya funciones que devuelven un valor fijo sin hacer nada (habia un
     `return False` con el comentario "todavia NO hay endpoint configurado", y
     nadie lo miro en meses).
  4. Que las puertas del servidor esten cerradas sin llave.
  5. Que un cambio hecho en el SERVIDOR lo obedezca la caja.

Lo que necesita red se SALTA si no hay servidor, y lo dice.

Se corre a mano:  python auditoria_maquina_limpia.py
"""

import ast
import json
import os
import sys
import tempfile

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)

_fallos, _avisos, _saltos = [], [], []


def bien(q, det=""):
    print(u"   [ok]    %s%s" % (q, ("  -- %s" % det) if det else ""))


def mal(q, det=""):
    _fallos.append(q)
    print(u"   [MAL]   %s%s" % (q, ("  -- %s" % det) if det else ""))


def ojo(q, det=""):
    _avisos.append(q)
    print(u"   [aviso] %s%s" % (q, ("  -- %s" % det) if det else ""))


def salto(q, det=""):
    _saltos.append(q)
    print(u"   [salta] %s%s" % (q, ("  -- %s" % det) if det else ""))


def check(q, cond, det=""):
    bien(q, det) if cond else mal(q, det)
    return cond


print(u"\nAUDITORIA DE MAQUINA LIMPIA — el programa visto por un desconocido")
print(u"=" * 70)

# ── 1. Arrancar de cero ─────────────────────────────────────────────────────
print(u"\n1. ARRANCA EN UN COMPUTADOR RECIEN INSTALADO")
_tmp = tempfile.mkdtemp(prefix="st_limpia_")
try:
    import StableTrackPro as core
except Exception as e:
    mal(u"ni se puede importar el programa", repr(e)[:160])
    sys.stdout.flush()
    sys.exit(1)

# NO se toca la base real: todo pasa en una carpeta temporal.
_db_real, _cfg_real = core.DB_PATH, core.CONFIG_PATH
core.DB_PATH = os.path.join(_tmp, "stabletrack.db")
core.CONFIG_PATH = os.path.join(_tmp, "config.json")

arranco = False
try:
    core.init_db()
    arranco = True
    bien(u"init_db() crea la base de cero sin reventar")
except Exception as e:
    mal(u"init_db() revienta en una base vacia", repr(e)[:160])

if arranco:
    import sqlite3
    cn = sqlite3.connect(core.DB_PATH)
    tablas = {r[0] for r in cn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    # Las tablas que el CAJERO escribe tienen que existir aunque el scraper no
    # haya corrido nunca: el scraper vive en el VPS y no viaja con el cliente.
    for t in ("tickets", "clientes", "locales", "carreras", "hipodromos",
              "codigos_activacion"):
        check(u"existe la tabla %s" % t, t in tablas)
    # `carreras` necesita `estado`: el cajero lo escribe al enlazar una carrera.
    if "carreras" in tablas:
        cols = {r[1] for r in cn.execute("PRAGMA table_info(carreras)")}
        check(u"carreras tiene la columna estado, que el cajero escribe",
              "estado" in cols, ", ".join(sorted(cols)))
    cn.close()

# ── 2. Entradas malas ───────────────────────────────────────────────────────
print(u"\n2. LAS ENTRADAS MALAS SE CONTESTAN, NO REVIENTAN")
if arranco:
    pruebas = [
        (u"un codigo de activacion que no existe", "NOEXISTE9"),
        (u"un codigo vacio", ""),
        (u"un codigo con espacios", "   "),
        (u"un codigo rarisimo", "';DROP TABLE clientes;--"),
    ]
    for etiqueta, valor in pruebas:
        try:
            r = core.validar_codigo_activacion(valor)
            check(u"%s devuelve 'no existe'" % etiqueta, r is None, repr(r)[:60])
        except Exception as e:
            mal(u"%s REVIENTA" % etiqueta, repr(e)[:120])
else:
    salto(u"no se pudo arrancar; no hay nada que probar")

# ── 3. Funciones que no hacen nada ──────────────────────────────────────────
print(u"\n3. NO HAY FUNCIONES DEJADAS A MEDIAS")
#
# `_enviar_ticket_central` era exactamente esto: `return False` y un comentario
# diciendo "todavia NO hay endpoint configurado. Cuando exista la URL /
# credenciales del servidor, implementar aqui el POST". Nadie lo miro en meses,
# y mientras tanto ningun ticket de ningun local llego nunca al servidor.
_PISTAS = ("todavia no", "todavía no", "por implementar", "implementar aqui",
           "implementar aquí", "pendiente", "stub", "todo:", "fixme")
_sospechosas = []
for _archivo in ("StableTrackPro.py", os.path.join("mobile", "server.py")):
    _ruta = os.path.join(_AQUI, _archivo)
    if not os.path.isfile(_ruta):
        continue
    _txt = open(_ruta, encoding="utf-8").read()
    for _n in ast.walk(ast.parse(_txt)):
        if not isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        cuerpo = list(_n.body)
        doc = ast.get_docstring(_n) or ""
        if cuerpo and isinstance(cuerpo[0], ast.Expr) and \
                isinstance(getattr(cuerpo[0], "value", None), ast.Constant):
            cuerpo = cuerpo[1:]
        # Una sola instruccion, y es devolver una constante.
        if len(cuerpo) == 1 and isinstance(cuerpo[0], ast.Return) and \
                isinstance(cuerpo[0].value, ast.Constant):
            texto = (doc + " " + (_n.name or "")).lower()
            if any(p in texto for p in _PISTAS):
                _sospechosas.append("%s:%d %s()" % (_archivo, _n.lineno, _n.name))
if _sospechosas:
    mal(u"hay %d funcion(es) que solo devuelven un valor fijo y admiten estar "
        u"sin hacer" % len(_sospechosas), "; ".join(_sospechosas[:4]))
else:
    bien(u"ninguna funcion dice estar a medias y devolver un valor fijo")

# ── 4. Las puertas del servidor ─────────────────────────────────────────────
print(u"\n4. EL SERVIDOR NO ATIENDE A CUALQUIERA")
core.CONFIG_PATH = _cfg_real          # para leer la direccion real, si la hay
_url = ""
try:
    _url = (core._cargar_config().get("servidor_central") or "").strip().rstrip("/")
except Exception:
    _url = ""
_url = _url or getattr(core, "SERVIDOR_CENTRAL_POR_DEFECTO", "")

if not _url:
    salto(u"no hay servidor configurado")
else:
    import urllib.request
    import urllib.error

    def _pedir(ruta, metodo="GET", cuerpo=None, token=None):
        p = urllib.request.Request(_url + ruta, method=metodo,
                                   data=(json.dumps(cuerpo).encode() if cuerpo else None))
        if cuerpo:
            p.add_header("Content-Type", "application/json")
        if token:
            p.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(p, timeout=20) as r:
                return r.status, json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            return e.code, None
        except Exception as e:
            return -1, repr(e)[:80]

    cod, _ = _pedir("/api/cartelera")
    if cod == -1:
        salto(u"no se pudo hablar con %s" % _url)
    else:
        check(u"la cartelera NO se entrega sin llave", cod == 401, "HTTP %s" % cod)
        cod2, _ = _pedir("/api/caja/tickets", "POST", {"tickets": []})
        check(u"no se aceptan tickets sin llave", cod2 == 401, "HTTP %s" % cod2)
        cod3, _ = _pedir("/api/caja/estado?cliente_id=1")
        check(u"no se dice el estado de una cuenta sin llave", cod3 == 401,
              "HTTP %s" % cod3)
        # La activacion SI es publica a proposito -una caja nueva no tiene
        # llave todavia-, pero un codigo inventado tiene que rebotar.
        cod4, _ = _pedir("/api/activar", "POST", {"codigo": "NOEXISTE9"})
        check(u"un codigo inventado no activa nada", cod4 in (404, 429),
              "HTTP %s" % cod4)

# ── 5. Lo que se cambia en el servidor, la caja lo obedece ──────────────────
print(u"\n5. UN CAMBIO EN EL SERVIDOR LLEGA A LA CAJA")
#
# Esto es lo que faltaba del todo: los botones "deshabilitar" y "eliminar"
# cambiaban la base del servidor y la caja no se enteraba nunca, porque leia
# `habilitado` de su propia base y no volvia a preguntar despues de activarse.
for _f in ("_vigilar_habilitacion", "cuenta_apagada", "_fijar_habilitado_local"):
    check(u"existe %s()" % _f, hasattr(core, _f))

_g = getattr(core, "DIAS_GRACIA_SIN_SERVIDOR", None)
if _g is None:
    mal(u"no hay plazo de gracia definido")
elif not (1 <= _g <= 30):
    ojo(u"el plazo de gracia son %s dias; revisar si es lo pactado" % _g)
else:
    bien(u"hay plazo de gracia sin servidor: %d dias" % _g)

# Que el freno este puesto donde se vende, no solo en el login: una caja abierta
# todo el dia no vuelve a pasar por el login hasta mañana.
_src = open(os.path.join(_AQUI, "StableTrackPro.py"), encoding="utf-8").read()
_emision = None
for _n in ast.walk(ast.parse(_src)):
    if isinstance(_n, ast.FunctionDef) and _n.name == "_procesar_emision":
        _emision = _n
if _emision is None:
    ojo(u"no se encontro _procesar_emision; no se pudo comprobar el freno")
else:
    check(u"al EMITIR se comprueba que la cuenta este al dia",
          "cuenta_apagada" in ast.dump(_emision))

# Y que el pulso de 30 s de verdad lo llame.
check(u"el pulso de 30 s pregunta por la habilitacion",
      "_vigilar_habilitacion" in _src.split("self._sync_tick = 0")[-1][:400]
      if "self._sync_tick = 0" in _src else False)

# ── Resultado ───────────────────────────────────────────────────────────────
core.DB_PATH, core.CONFIG_PATH = _db_real, _cfg_real
try:
    import shutil
    shutil.rmtree(_tmp, ignore_errors=True)
except Exception:
    pass

print(u"\n" + u"=" * 70)
if _fallos:
    print(u"%d COSA(S) MAL:" % len(_fallos))
    for f in _fallos:
        print(u"   - %s" % f)
else:
    print(u"Nada roto de lo que esta auditoria sabe mirar.")
for etiqueta, lista in ((u"aviso(s)", _avisos), (u"saltado(s)", _saltos)):
    if lista:
        print(u"%d %s:" % (len(lista), etiqueta))
        for x in lista:
            print(u"   - %s" % x)
print(u"\nLO QUE ESTA AUDITORIA NO VE: si una pantalla se ve mal, si una cifra")
print(u"esta equivocada (eso es verificar_dinero.py) ni nada que necesite que")
print(u"alguien mire. Solo comprueba que el programa SIRVA en una maquina que")
print(u"no es la de Danny, que es justo lo que ninguna auditoria miraba.")
sys.stdout.flush()
sys.exit(1 if _fallos else 0)
