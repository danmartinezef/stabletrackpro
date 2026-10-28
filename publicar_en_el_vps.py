#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Sube el paquete de PRODUCCION al servidor, para que se pueda descargar.

Danny (24 oct 2026): "vas a terminar el programa para empaquetar y subirlo a
poder ser descargado desde la pagina".

QUE HACE
  1. Busca en `entregas/` el zip de produccion de version mas alta.
  2. Lo sube a `~/st/mobile/actualizaciones/` del VPS.
  3. Pregunta a /api/version y comprueba que el servidor ya lo ofrece.
  4. Comprueba que se puede descargar de verdad (que el enlace no da error).

NO SE BORRA LO ANTERIOR. El servidor publica la version MAS ALTA, no la mas
reciente, asi que dejar las viejas no hace retroceder a nadie y permite volver
atras si una version sale mal.

Se corre:   python publicar_en_el_vps.py
"""

import json
import os
import re
import subprocess
import sys
import urllib.request

_AQUI = os.path.dirname(os.path.abspath(__file__))
ENTREGAS = os.path.join(_AQUI, "entregas")

LLAVE = r"C:\Users\valen05\.ssh\stabletrack_key.pem"
# EL SERVIDOR SALE DE VPS/servidor.txt: linea 1 = usuario@IP, linea 2 (opcional)
# = la carpeta del programa alla. Al mudarse a otro VPS se cambia ahi y nada
# mas (ver VPS/mudanza/llevar_servidor.py).
try:
    _srv = [l.strip() for l in open(os.path.join(_AQUI, "VPS", "servidor.txt"),
                                     encoding="utf-8") if l.strip()]
except Exception:
    _srv = []
SERVIDOR = _srv[0] if _srv else "azureuser@20.55.34.81"
_carpeta = _srv[1] if len(_srv) > 1 else "/home/%s/st" % SERVIDOR.split("@")[0]
DESTINO = _carpeta.rstrip("/") + "/mobile/actualizaciones"
PAGINA = "https://stabletrackpro.com"


def fallar(txt):
    print("\nFALLO: %s" % txt)
    sys.exit(1)


def el_paquete_de_produccion():
    if not os.path.isdir(ENTREGAS):
        fallar("no hay carpeta entregas/. Corre primero:  python empaquetar.py")
    mejor = None
    for nom in os.listdir(ENTREGAS):
        m = re.fullmatch(r"StableTrackPro-(\d+(?:\.\d+)*)\.zip", nom)
        if not m:
            continue
        clave = tuple(int(x) for x in m.group(1).split("."))
        if mejor is None or clave > mejor[0]:
            mejor = (clave, m.group(1), nom)
    if not mejor:
        fallar("en entregas/ no hay ningun StableTrackPro-<version>.zip. "
               "Corre primero:  python empaquetar.py")
    return mejor[1], os.path.join(ENTREGAS, mejor[2]), mejor[2]


def correr(args, que):
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        print((r.stdout or "")[-1200:])
        print((r.stderr or "")[-1200:])
        fallar(que)
    return r


def main():
    version, ruta, nombre = el_paquete_de_produccion()
    mb = os.path.getsize(ruta) / 1048576.0
    print(">>> Subiendo %s  (%.1f MB)" % (nombre, mb))

    correr(["scp", "-i", LLAVE, "-o", "StrictHostKeyChecking=no",
            ruta, "%s:%s/%s" % (SERVIDOR, DESTINO, nombre)],
           "no se pudo subir el paquete")

    # QUE LLEGO ENTERO, no solo que llego: un zip truncado pesa y no sirve.
    # Se comprueba con el zipfile de Python y NO con `unzip`, que no esta
    # instalado en el VPS -el primer intento fallo por eso y el zip estaba
    # perfecto, o sea que la comprobacion mentia-.
    guion = (
        "import zipfile, os, sys;"
        "r=os.path.join(%r, %r);"
        "z=zipfile.ZipFile(r);"
        "malo=z.testzip();"
        "sys.exit('roto en %%s' %% malo) if malo else None;"
        "print(os.path.getsize(r))" % (DESTINO, nombre))
    r = correr(["ssh", "-i", LLAVE, "-o", "StrictHostKeyChecking=no", SERVIDOR,
                "python3 -c " + json.dumps(guion)],
               "el zip llego roto o no se pudo comprobar")
    alla = int((r.stdout or "0").strip() or 0)
    aqui = os.path.getsize(ruta)
    if alla != aqui:
        fallar("el tamaño no coincide: aqui %d, alla %d" % (aqui, alla))
    print("    llego entero y se abre bien (%d bytes)" % alla)

    # EL INSTALADOR de la misma version: es lo que ofrece la pagina.
    inst = "StableTrackPro-%s-Instalador.exe" % version
    ruta_inst = os.path.join(ENTREGAS, inst)
    if not os.path.isfile(ruta_inst):
        fallar("falta %s en entregas/: corre primero  python empaquetar.py" % inst)
    print(">>> Subiendo %s  (%.1f MB)" % (inst, os.path.getsize(ruta_inst) / 1048576.0))
    correr(["scp", "-i", LLAVE, "-o", "StrictHostKeyChecking=no",
            ruta_inst, "%s:%s/%s" % (SERVIDOR, DESTINO, inst)],
           "no se pudo subir el instalador")
    r = correr(["ssh", "-i", LLAVE, "-o", "StrictHostKeyChecking=no", SERVIDOR,
                "stat -c %%s %s/%s" % (DESTINO, inst)], "no se pudo comprobar el instalador")
    if int((r.stdout or "0").strip() or 0) != os.path.getsize(ruta_inst):
        fallar("el instalador no llego entero")
    print("    llego entero")

    print(">>> Comprobando que el servidor lo ofrezca")
    with urllib.request.urlopen(PAGINA + "/api/version", timeout=30) as resp:
        v = json.loads(resp.read().decode("utf-8"))
    print("    /api/version dice: %s" % v)
    if v.get("version") != version:
        fallar("el servidor publica %r y subimos %r" % (v.get("version"), version))
    if v.get("instalador_bytes") != os.path.getsize(ruta_inst):
        fallar("la pagina no ofrece el instalador nuevo: %r" % v.get("instalador_url"))

    print(">>> Comprobando que se pueda DESCARGAR")
    # SE PIDEN SOLO LOS PRIMEROS BYTES, y se comprueba el TAMAÑO que declara el
    # servidor. Bajar los 27 MB enteros en cada publicacion tardaba dos minutos
    # y medio desde aqui -el enlace va a 200 KB/s- y una vez se corto a mitad,
    # diciendo "fallo la publicacion" cuando el servidor estaba perfecto: medido
    # desde el propio VPS, la descarga completa tarda 0,24 s. Una comprobacion
    # que falla por la conexion de quien la corre no comprueba nada.
    pedido = urllib.request.Request("%s/api/descargar/%s" % (PAGINA, v["archivo"]))
    pedido.add_header("Range", "bytes=0-65535")
    try:
        with urllib.request.urlopen(pedido, timeout=60) as resp:
            cabeceras = dict(resp.headers)
            trozo = resp.read(65536)
            codigo = resp.status
    except Exception as e:
        fallar("no se pudo empezar a descargar: %r" % (e,))

    if not trozo:
        fallar("el servidor no entrego ni un byte")
    if not trozo.startswith(b"PK"):
        fallar("lo que entrega no es un zip (empieza por %r)" % trozo[:4])

    # Con Range contesta 206 y el total va en Content-Range; sin Range, 200 y el
    # total es el Content-Length.
    total = None
    rango = cabeceras.get("Content-Range") or ""
    if codigo == 206 and "/" in rango:
        total = int(rango.rsplit("/", 1)[1])
    elif codigo == 200:
        total = int(cabeceras.get("Content-Length") or 0)
    if total != aqui:
        fallar("el servidor dice que pesa %s y el paquete pesa %d" % (total, aqui))
    print("    el servidor lo entrega y declara los %d bytes correctos "
          "(HTTP %s)" % (total, codigo))

    print("\nPUBLICADO. En un computador, stabletrackpro.com ya ofrece la "
          "version %s para descargar." % version)


if __name__ == "__main__":
    main()
