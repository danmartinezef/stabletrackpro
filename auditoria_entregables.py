#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Comprueba que los paquetes de `entregas/` son lo que dicen ser.

POR QUE EXISTE. Hay dos carpetas de 27 MB con el mismo nombre de programa y la
unica diferencia entre ellas es un archivo de tres lineas que se genera al
compilar. Equivocarse es facil y el error es caro en los dos sentidos:

  · entregar la DEMO a un cliente -> vende sin impresora, y el apostador se
    queda sin el ticket en la mano.
  · dar a Danny la de produccion para probar -> no puede emitir nada y parece
    que el programa esta roto.

Mirar la carpeta no lo dice: los dos .exe pesan igual y se llaman igual. Asi
que esto ENTRA al ejecutable, encuentra el modulo `build_info` que quedo dentro
y lee lo que de verdad trae.

Es la leccion del 23 oct 2026 aplicada: Danny pregunto como no habia visto
fallos en sesenta auditorias, y la respuesta era que probaban el codigo en la
maquina donde ya funcionaba, nunca el producto que se entrega.

Se corre:   python auditoria_entregables.py
"""

import marshal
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
    """El .exe de la carpeta: StableTrackPro.exe, o StableTrackPro DEMO.exe."""
    for n in ("StableTrackPro.exe", "StableTrackPro DEMO.exe"):
        if os.path.isfile(os.path.join(carpeta, n)):
            return os.path.join(carpeta, n)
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


def build_info_del_exe(carpeta):
    """Lo que trae `build_info` DENTRO del ejecutable compilado.

    En PyInstaller 6 el PYZ NO es un archivo aparte: va embebido en el .exe -se
    busco un `*.pyz` en la carpeta y no hay ninguno-. Hay que abrir el archivo
    contenedor del ejecutable, sacar de ahi el "PYZ.pyz", y de ese el modulo.
    Se ejecuta en un diccionario vacio: lo que quede ahi es exactamente lo que
    leera el programa al arrancar.
    """
    exe = _exe_de(carpeta)
    if not os.path.isfile(exe):
        return None, "no hay StableTrackPro.exe"
    try:
        from PyInstaller.archive.readers import CArchiveReader
    except Exception as e:
        return None, "hace falta PyInstaller para leer el .exe: %r" % (e,)
    try:
        contenedor = CArchiveReader(exe)
        pyz = contenedor.open_embedded_archive("PYZ.pyz")
        crudo = pyz.extract("build_info")
        # Segun la version devuelve el code object, o (tipo, datos).
        if isinstance(crudo, tuple):
            crudo = crudo[1]
        if isinstance(crudo, (bytes, bytearray)):
            crudo = marshal.loads(crudo)
        ns = {}
        exec(crudo, ns)
        return ns, ""
    except Exception as e:
        return None, "no se pudo leer build_info de dentro del .exe: %r" % (e,)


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

vistos = {}
for nombre in paquetes:
    carpeta = os.path.join(ENTREGAS, nombre)
    es_demo_por_nombre = nombre.upper().endswith("-DEMO")
    print(u"\n%s   (%s por el nombre)"
          % (nombre, "DEMO" if es_demo_por_nombre else "produccion"))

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
        _esperada = "StableTrackPro DEMO" if es_demo_por_nombre else "StableTrackPro"
        check(u"dentro del zip la carpeta se llama %s, sin version" % _esperada,
              _raices == {_esperada}, sorted(_raices))
    check(u"el .exe dice DEMO si es la demo, y no lo dice si no",
          ("DEMO" in os.path.basename(_exe_de(carpeta))) == es_demo_por_nombre,
          os.path.basename(_exe_de(carpeta)))
    _vistas, _err_dentro = fuentes_dentro_del_exe(carpeta)
    check(u"dentro del .exe (sacando su codigo) no se nombra ninguna fuente",
          _err_dentro is None and not _vistas,
          _err_dentro or ("%d textos, p. ej. %r" % (len(_vistas), _vistas[0][:60]) if _vistas else ""))

    info, err = build_info_del_exe(carpeta)
    if info is None:
        mal(u"no se pudo leer que version es", err)
        continue

    demo = bool(info.get("DEMO"))
    vistos[nombre] = demo
    check(u"lo que trae DENTRO coincide con el nombre",
          demo == es_demo_por_nombre,
          "dentro dice DEMO=%s" % demo)
    check(u"trae version", bool(info.get("VERSION")), info.get("VERSION"))

    # Y lo que de verdad importa de la distincion.
    if demo:
        bien(u"es DEMO: deja emitir sin impresora (NO entregar a un cliente)")
    else:
        bien(u"es de produccion: sin impresora NO emite")

    txt = os.path.join(carpeta, "COMO_INSTALAR_Y_USAR.txt")
    if os.path.isfile(txt):
        cuerpo = open(txt, encoding="utf-8").read()
        check(u"las instrucciones dicen si es demo o no",
              ("DEMO" in cuerpo) == demo)
        check(u"las instrucciones hablan del codigo de activacion",
              "CÓDIGO DE ACTIVACIÓN" in cuerpo.upper())

# EL INSTALADOR (27 oct 2026): el pendrive y la DEMO llevan «Instalar StableTrack
# Pro.exe» y los dos documentos, y nada mas; en entregas/ esta el mismo, con la
# version en el nombre, para subirlo a la pagina.
print(u"\nLos instaladores")
for _carp, _inst, _demo in (("StableTrackPro Instalador", "Instalar StableTrack Pro.exe", False),
                            ("StableTrackPro DEMO", "Instalar StableTrack Pro DEMO.exe", True)):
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
    _gemelo = [f for f in os.listdir(ENTREGAS)
               if f.endswith(("-DEMO-Instalador.exe" if _demo else "-Instalador.exe"))
               and ("-DEMO-" in f) == _demo]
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
# Que no haya dos paquetes iguales: si las dos compilaciones salieron con el
# mismo DEMO, una de las dos no es lo que dice y nadie lo notaria mirando.
if len(vistos) >= 2 and len(set(vistos.values())) == 1:
    mal(u"TODOS los paquetes son lo mismo (DEMO=%s): una compilacion salio mal"
        % list(vistos.values())[0])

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
