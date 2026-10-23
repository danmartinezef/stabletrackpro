#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Vigila que los tickets sigan pudiendo subir de la caja al servidor central.

POR QUE EXISTE. Hasta el 23 oct 2026 esto no funcionaba y nadie se habia dado
cuenta: `_enviar_ticket_central()` era un stub con `return False`, cada ticket
reintentaba cinco veces contra un endpoint que no existia y quedaba 'fallido'.
Habia 403 asi. Del lado del servidor no se veia la produccion de ningun local
-y la produccion es sobre lo que se cobra la comision-.

Lo que vigila esta auditoria NO es que el tubo funcione hoy (eso se prueba
mandando un ticket de verdad). Vigila las tres formas en que puede volver a
romperse en silencio:

  1. QUE LOS DOS EXTREMOS SE SEPAREN. La lista de campos que manda la caja y la
     lista que guarda el servidor estan escritas en dos archivos distintos. El
     dia que alguien agregue una columna a tickets y la ponga en uno solo, ese
     dato deja de llegar y nada avisa.
  2. QUE VUELVA EL STUB. Un `return False` suelto convierte el tubo en un
     desague sin que ninguna prueba se queje.
  3. QUE SE VUELVA A RENDIR. Lo de "cinco intentos y a la basura" perdia los
     tickets de un local que pasara un dia sin internet.

Se corre a mano:  python auditoria_sincronizacion.py
"""

import ast
import os
import re
import sqlite3
import sys

_AQUI = os.path.dirname(os.path.abspath(__file__))
CORE  = os.path.join(_AQUI, "StableTrackPro.py")
SERV  = os.path.join(_AQUI, "mobile", "server.py")

_fallos = []
_avisos = []


def bien(que):
    print(u"   [ok]    %s" % que)


def mal(que, detalle=""):
    _fallos.append(que)
    print(u"   [MAL]   %s%s" % (que, (u"  -- %s" % detalle) if detalle else ""))


def ojo(que, detalle=""):
    _avisos.append(que)
    print(u"   [aviso] %s%s" % (que, (u"  -- %s" % detalle) if detalle else ""))


def _tupla_de(ruta, nombre):
    """Lee una tupla de textos del archivo, con el arbol de sintaxis y no con
    una expresion regular: una regex aqui casaria tambien con el ejemplo que
    aparece dentro de un comentario, que ya paso en este proyecto."""
    arbol = ast.parse(open(ruta, encoding="utf-8").read())
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Assign):
            for destino in nodo.targets:
                if isinstance(destino, ast.Name) and destino.id == nombre:
                    try:
                        return tuple(ast.literal_eval(nodo.value))
                    except Exception:
                        return None
    return None


def _funcion(ruta, nombre):
    arbol = ast.parse(open(ruta, encoding="utf-8").read())
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.FunctionDef) and nodo.name == nombre:
            return nodo
    return None


def _base_de_datos():
    """La base MAS DE AFUERA. Una auditoria que lea una copia vieja dentro de un
    worktree contesta sobre datos que no son los que usa nadie; ya paso."""
    carpeta = _AQUI
    encontrada = None
    for _ in range(6):
        posible = os.path.join(carpeta, "stabletrack.db")
        if os.path.isfile(posible):
            encontrada = posible
        padre = os.path.dirname(carpeta)
        if padre == carpeta:
            break
        carpeta = padre
    return encontrada


print(u"\nAUDITORIA DE LA SUBIDA DE TICKETS AL SERVIDOR CENTRAL")
print(u"=" * 62)

# ── 1. Los dos extremos del tubo ────────────────────────────────────────────
print(u"\n1. LOS DOS EXTREMOS MANDAN Y GUARDAN LO MISMO")
caja = _tupla_de(CORE, "_SYNC_CAMPOS")
serv = _tupla_de(SERV, "_CAMPOS_TICKET")

if not caja:
    mal(u"la caja no tiene _SYNC_CAMPOS", CORE)
elif not serv:
    mal(u"el servidor no tiene _CAMPOS_TICKET", SERV)
else:
    bien(u"la caja manda %d campos; el servidor guarda %d" % (len(caja), len(serv)))
    solo_caja = [c for c in caja if c not in serv]
    solo_serv = [c for c in serv if c not in caja]
    if solo_caja:
        mal(u"la caja manda campos que el servidor TIRA", ", ".join(solo_caja))
    if solo_serv:
        mal(u"el servidor espera campos que la caja NO manda", ", ".join(solo_serv))
    if not solo_caja and not solo_serv:
        bien(u"las dos listas coinciden exactamente")
    if list(caja) != list(serv):
        ojo(u"coinciden pero en distinto orden (no rompe nada, confunde al leer)")

# ── 2. Esas columnas existen de verdad ──────────────────────────────────────
print(u"\n2. ESOS CAMPOS EXISTEN EN LA TABLA tickets")
db = _base_de_datos()
if not db:
    ojo(u"no se encontro ninguna stabletrack.db; no se pudo comprobar")
elif not caja:
    ojo(u"sin lista de campos, no hay nada que comprobar")
else:
    con = sqlite3.connect(db)
    cols = set(r[1] for r in con.execute("PRAGMA table_info(tickets)"))
    con.close()
    faltan = [c for c in caja if c not in cols]
    if faltan:
        mal(u"se mandan campos que la tabla no tiene", ", ".join(faltan))
    else:
        bien(u"las %d columnas existen en %s" % (len(caja), os.path.basename(db)))

# ── 3. Que no haya vuelto el stub ───────────────────────────────────────────
print(u"\n3. LA FUNCION QUE MANDA NO ES UN ADORNO")
fn = _funcion(CORE, "_enviar_ticket_central")
if not fn:
    mal(u"no existe _enviar_ticket_central")
else:
    # Se cuenta el arbol ENTERO, no las instrucciones de primer nivel: el
    # cuerpo real es un solo `try`, asi que contar lo de arriba daba "1" y
    # parecia un stub justo cuando no lo era.
    cuerpo = [n for n in fn.body if not isinstance(n, ast.Expr)
              or not isinstance(getattr(n, "value", None), ast.Constant)]
    hondo = sum(1 for _ in ast.walk(fn))
    if len(cuerpo) == 1 and isinstance(cuerpo[0], ast.Return):
        mal(u"volvio a ser un stub: lo unico que hace es devolver un valor")
    else:
        bien(u"tiene cuerpo de verdad (%d nodos de codigo)" % hondo)
    texto = ast.dump(fn)
    if "urlopen" not in texto and "_enviar_lote_central" not in texto:
        mal(u"no sale a la red por ningun lado")
    else:
        bien(u"sale a la red")

# ── 4. Que no se rinda ──────────────────────────────────────────────────────
print(u"\n4. NO SE RINDE CON LOS TICKETS QUE NO PUDO MANDAR")
src_core = open(CORE, encoding="utf-8").read()
fn_barrido = _funcion(CORE, "_procesar_cola_sincronizacion")
if not fn_barrido:
    mal(u"no existe el barrido _procesar_cola_sincronizacion")
else:
    trozo = ast.dump(fn_barrido)
    if "fallido" in trozo:
        mal(u"el barrido vuelve a marcar tickets como 'fallido' y abandonarlos")
    else:
        bien(u"ningun ticket se marca como perdido")
    if "_huella_ticket" not in trozo:
        mal(u"el barrido ya no compara huellas: un cambio puede escaparse")
    else:
        bien(u"compara huellas, asi que detecta cambios sin que nadie le avise")

# ── 5. La puerta del servidor esta cerrada ──────────────────────────────────
print(u"\n5. EL SERVIDOR NO RECIBE TICKETS DE CUALQUIERA")
fn_rec = _funcion(SERV, "recibir_tickets")
if not fn_rec:
    mal(u"no existe el endpoint que recibe tickets")
else:
    if "_token_central_ok" not in ast.dump(fn_rec):
        mal(u"recibe tickets SIN comprobar la llave: cualquiera puede escribir")
    else:
        bien(u"exige la llave del servidor central antes de escribir nada")

# ── 6. Y la cartelera tampoco esta abierta de par en par ────────────────────
print(u"\n6. LA CARTELERA NO SE ENTREGA A CUALQUIERA")
fn_tok = _funcion(SERV, "_token_central_ok")
if not fn_tok:
    mal(u"no existe _token_central_ok")
else:
    bien(u"existe el control de llave")
    ojo(u"si no hay llave configurada, el codigo deja pasar a todos; "
        u"comprobar que el servidor TENGA llave puesta")

# ── Resultado ───────────────────────────────────────────────────────────────
print(u"\n" + u"=" * 62)
if _fallos:
    print(u"%d COSA(S) MAL:" % len(_fallos))
    for f in _fallos:
        print(u"   - %s" % f)
else:
    print(u"Nada roto de lo que esta auditoria sabe mirar.")
if _avisos:
    print(u"%d aviso(s):" % len(_avisos))
    for a in _avisos:
        print(u"   - %s" % a)
print(u"\nOJO: esto lee el CODIGO. Que el tubo funcione de verdad hoy solo se")
print(u"prueba mandando un ticket y mirando si llego.")
sys.stdout.flush()
sys.exit(1 if _fallos else 0)
