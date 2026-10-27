#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Comprueba que los paquetes de `entregas/` son lo que dicen ser.

POR QUE EXISTE. Lo que se entrega no es el codigo: es un .exe compilado, un zip
y un instalador. Esto abre esos archivos y mira lo que de verdad traen: que no
lleven datos de nadie, que no se vea ninguna fuente ni dentro del .exe, y que el
instalador del pendrive sea el mismo que baja la pagina.

Es la leccion del 23 oct 2026 aplicada: Danny pregunto como no habia visto
fallos en sesenta auditorias, y la respuesta era que probaban el codigo en la
maquina donde ya funcionaba, nunca el producto que se entrega.

Se corre:   python auditoria_entregables.py
"""

import os
import sys
import zipfile

_AQUI = os.path.dirname(os.path.abspath(__file__))
ENTREGAS = os.path.join(_AQUI, "entregas")

_fallos = []


def bien(q, det=""):
    print(u"   [ok]    %s%s" % (q, ("  -- %s" % det) if det else ""))


def mal(q, det=""):
    _fallos.append(q)
    print(u"   [MAL]   %s%s" % (q, ("  -- %s" % det) if det else ""))


def check(q, cond, det=""):
    bien(q, det) if cond else mal(q, det)
    return cond


def _exe_de(carpeta):
    return os.path.join(carpeta, "StableTrackPro.exe")


def fuentes_dentro_del_exe(carpeta):
    """Saca el codigo del .exe COMO LO HARIA CUALQUIERA (con el lector publico
    de PyInstaller) y busca el nombre de las fuentes en lo que queda.

    Danny (26 oct 2026): que alguien con conocimientos tecnicos no pueda ver de
    donde salen los datos. Antes de ocultar_fuentes.py, el .exe publicado traia
    235 textos asi. Devuelve (lista de lo encontrado, error o None)."""
    import marshal, zlib
    try:
        from PyInstaller.archive.readers import CArchiveReader
        import ocultar_fuentes as of
    except Exception as e:
        return [], "no se pudo abrir el lector: %r" % (e,)
    try:
        car = CArchiveReader(_exe_de(carpeta))
        codigos = []
        crudo = car.extract("StableTrackPro")
        try:
            codigos.append(marshal.loads(crudo))
        except Exception:
            codigos.append(marshal.loads(zlib.decompress(crudo)))
        pyz = car.open_embedded_archive("PYZ.pyz")
        for m in of.MODULOS:
            nombre = m[:-3]
            if nombre != "StableTrackPro" and nombre in pyz.toc:
                codigos.append(pyz.extract(nombre))
        vistas = sorted({t for co in codigos for t in of._textos_del_bytecode(co)
                         if of.FUENTE.search(t)})
        return vistas, None
    except Exception as e:
        return [], "no se pudo leer el .exe por dentro: %r" % (e,)


print(u"\nAUDITORIA DE LOS PAQUETES QUE SE ENTREGAN")
print(u"=" * 62)

if not os.path.isdir(ENTREGAS):
    print(u"   No hay carpeta entregas/. Corre primero:  python empaquetar.py")
    sys.stdout.flush()
    sys.exit(0)

paquetes = sorted(d for d in os.listdir(ENTREGAS)
                  if os.path.isdir(os.path.join(ENTREGAS, d)))
if not paquetes:
    print(u"   entregas/ esta vacia. Corre primero:  python empaquetar.py")
    sys.stdout.flush()
    sys.exit(0)

for nombre in paquetes:
    carpeta = os.path.join(ENTREGAS, nombre)
    print(u"\n%s" % nombre)

    exe = _exe_de(carpeta)
    check(u"tiene el ejecutable", os.path.isfile(exe))

    # Los datos del cliente viven junto al .exe: si el paquete viene con una
    # base de datos dentro, se le estaria entregando la de otro.
    for prohibido in ("stabletrack.db", "config.json", "clave_movil.txt",
                      "errores.log"):
        check(u"NO lleva %s dentro" % prohibido,
              not os.path.isfile(os.path.join(carpeta, prohibido)))

    for doc in ("COMO_INSTALAR_Y_USAR.txt", "POLITICA_DE_DATOS_PERSONALES.txt"):
        check(u"lleva %s" % doc, os.path.isfile(os.path.join(carpeta, doc)))
    # NINGUNA FUENTE A LA VISTA (Danny, 26 oct 2026): ni en los documentos que lee
    # el cliente ni en los nombres de lo que trae.
    import re as _re
    _fuentes = _re.compile(r"TVG|Stake|TwinSpires|Equibase|Racing ?Post|Oddschecker", _re.I)
    for doc in ("COMO_INSTALAR_Y_USAR.txt", "POLITICA_DE_DATOS_PERSONALES.txt"):
        _r = os.path.join(carpeta, doc)
        if os.path.isfile(_r):
            check(u"%s no nombra ninguna fuente" % doc,
                  not _fuentes.search(open(_r, encoding="utf-8").read()))
    check(u"ningun archivo de primer nivel nombra una fuente",
          not [a for a in os.listdir(carpeta) if _fuentes.search(a)])
    _zip = carpeta + ".zip"
    if os.path.isfile(_zip):
        import zipfile as _zf
        with _zf.ZipFile(_zip) as _z:
            _raices = {n.split("/")[0] for n in _z.namelist()}
        check(u"dentro del zip la carpeta se llama StableTrackPro, sin version",
              _raices == {"StableTrackPro"}, sorted(_raices))
    _vistas, _err_dentro = fuentes_dentro_del_exe(carpeta)
    check(u"dentro del .exe (sacando su codigo) no se nombra ninguna fuente",
          _err_dentro is None and not _vistas,
          _err_dentro or ("%d textos, p. ej. %r" % (len(_vistas), _vistas[0][:60]) if _vistas else ""))

    txt = os.path.join(carpeta, "COMO_INSTALAR_Y_USAR.txt")
    if os.path.isfile(txt):
        cuerpo = open(txt, encoding="utf-8").read()
        check(u"las instrucciones hablan del codigo de activacion",
              "CÓDIGO DE ACTIVACIÓN" in cuerpo.upper())

# EL INSTALADOR (27 oct 2026): el pendrive lleva «Instalar StableTrack Pro.exe»
# y los documentos, y nada mas; en entregas/ esta el mismo, con la version en el
# nombre, para subirlo a la pagina.
print(u"\nLos instaladores")
for _carp, _inst in (("StableTrackPro Instalador", "Instalar StableTrack Pro.exe"),):
    _c = os.path.join(os.path.dirname(os.path.abspath(__file__)), _carp)
    if not os.path.isdir(_c):
        continue
    _ruta = os.path.join(_c, _inst)
    check(u"%s trae %s" % (_carp, _inst), os.path.isfile(_ruta))
    check(u"%s no trae nada mas que el instalador y los documentos" % _carp,
          sorted(os.listdir(_c)) == sorted([_inst, "LÉAME - Cómo instalar y primeros pasos.txt",
                                            "Términos y condiciones.txt",
                                            "Política de datos personales.txt"]),
          sorted(os.listdir(_c)))
    _gemelo = [f for f in os.listdir(ENTREGAS) if f.endswith("-Instalador.exe")]
    if os.path.isfile(_ruta) and _gemelo:
        _a = open(_ruta, "rb").read()
        _b = open(os.path.join(ENTREGAS, sorted(_gemelo)[-1]), "rb").read()
        check(u"%s es el mismo de entregas/ (%s)" % (_inst, sorted(_gemelo)[-1]), _a == _b)
    _guia = os.path.join(_c, "LÉAME - Cómo instalar y primeros pasos.txt")
    if os.path.isfile(_guia):
        _g = open(_guia, encoding="utf-8-sig").read()
        for _tema, _frase in ((u"explica el aviso de Windows", "Windows protegió"),
                              (u"explica los equipos y los cajeros", "CUÁNTOS EQUIPOS"),
                              (u"explica el cobro del lunes", "La cuenta va de lunes a domingo"),
                              (u"explica el porcentaje", "EL PORCENTAJE")):
            check(u"la guía %s" % _tema, _frase in _g)
        check(u"la guía no nombra ninguna fuente",
              not __import__("re").search(r"(?i)tvg|stake|twin ?spires|equibase", _g))

print(u"\n" + u"=" * 62)

if _fallos:
    print(u"%d COSA(S) MAL:" % len(_fallos))
    for f in _fallos:
        print(u"   - %s" % f)
else:
    print(u"Los paquetes son lo que dicen ser.")
print(u"\nLO QUE ESTO NO VE: si el programa funciona al abrirlo en otro Windows.")
print(u"Eso solo se sabe abriendolo; la lista esta en EMPAQUETADO_NOTAS.md.")
sys.stdout.flush()
sys.exit(1 if _fallos else 0)
