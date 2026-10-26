#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Construye StableTrack Pro para entregar: produccion y DEMO.

Danny (24 oct 2026): "vas a terminar el programa para empaquetar y subirlo a
poder ser descargado desde la pagina o instalado directamente con un archivo en
un pendrive y vas a dejar una version DEMO donde no exija la impresora para
poder seguir haciendo pruebas".

QUE DEJA, en `entregas/`:

    StableTrackPro-<version>.zip        <- produccion. Es el que se publica en
                                           la pagina y el que /api/version
                                           ofrece para descargar.
    StableTrackPro-<version>-DEMO.zip   <- igual, pero sin exigir impresora.
    StableTrackPro-<version>/           <- la carpeta suelta, por si se quiere
                                           copiar a mano.

UN SOLO ARCHIVO PARA EL PENDRIVE. El zip ES ese archivo: se copia al pendrive,
se descomprime en el computador del cliente y se abre `StableTrackPro.exe`.
Dentro va `INSTALAR.txt` con esos tres pasos escritos.

POR QUE UN ZIP Y NO UN .EXE DE UN SOLO ARCHIVO. PyInstaller puede hacer un
ejecutable unico (`--onefile`), y seria mas bonito, pero se descomprime en una
carpeta temporal que Windows borra al cerrar: la base de datos y la
configuracion del cliente se perderian cada vez. Esta escrito en
EMPAQUETADO_NOTAS.md desde agosto y sigue siendo verdad. Un instalador de
verdad (tipo Inno Setup) seria la otra opcion, pero no esta instalado en esta
maquina y añadir una herramienta mas para ahorrar un doble clic no lo vale.

QUE DISTINGUE A LA DEMO. Solo `build_info.py`, que este guion escribe antes de
cada compilacion:

    DEMO = False  ->  sin impresora NO se emite un ticket
    DEMO = True   ->  se puede emitir sin impresora, y TODAS las ventanas
                      dicen "VERSION DEMO" en el titulo

Se compila:   .venv\\Scripts\\python.exe empaquetar.py
Solo la demo: .venv\\Scripts\\python.exe empaquetar.py --solo-demo
"""

import os
import shutil
import subprocess
import sys
import zipfile
from datetime import date

_AQUI = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
SALIDA = os.path.join(_AQUI, "entregas")

# LA VERSION. Tiene que poder compararse con la que ya esta publicada, porque el
# servidor publica SIEMPRE la de numero mas alto y no la mas reciente (ver el
# LEEME de mobile/actualizaciones). Se sube a mano al cambiar algo que el
# cliente deba recibir.
VERSION = "1.1.0"   # 1.1.0: todo pasa por el servidor, llave propia por caja,
                    # politica de datos y tutorial en la ventana de entrada


def paso(txt):
    print("\n>>> %s" % txt, flush=True)


def correr(args, titulo):
    print("    %s" % " ".join(args[-3:]), flush=True)
    r = subprocess.run(args, cwd=_AQUI, capture_output=True, text=True)
    if r.returncode != 0:
        print("\nFALLO: %s" % titulo)
        print((r.stdout or "")[-2500:])
        print((r.stderr or "")[-2500:])
        sys.exit(1)
    return r


def escribir_build_info(demo: bool):
    """El unico archivo que distingue una version de la otra."""
    with open(os.path.join(_AQUI, "build_info.py"), "w", encoding="utf-8") as f:
        f.write(
            '# GENERADO POR empaquetar.py — NO editar a mano, se sobreescribe.\n'
            '#\n'
            '# Lo lee StableTrackPro.py para decidir si exige impresora. Desde el\n'
            '# codigo fuente este archivo no existe y se trabaja como DEMO.\n'
            'DEMO = %s\n'
            'VERSION = "%s"\n'
            'FECHA = "%s"\n' % (demo, VERSION, date.today().isoformat()))


def leeme(destino, demo):
    """Las instrucciones van DENTRO del paquete, no en un correo aparte.

    El tutorial y la politica de datos salen de textos_cliente.py, que es lo
    MISMO que muestra la ventana de entrada: un solo texto, en todos lados."""
    import textos_cliente as tx
    for nombre, texto in (("COMO_INSTALAR_Y_USAR.txt",
                           tx.TUTORIAL_INSTALACION + "\n\n" + tx.TUTORIAL_USO),
                          ("POLITICA_DE_DATOS_PERSONALES.txt", tx.politica_texto())):
        with open(os.path.join(destino, nombre), "w", encoding="utf-8") as f:
            f.write(texto)
    txt = (
        "StableTrack Pro %s%s\n"
        "%s\n\n"
        "COMO INSTALARLO (tres pasos)\n\n"
        "  1. Copia esta carpeta completa a donde la quieras tener.\n"
        "     Por ejemplo:  C:\\StableTrackPro\n"
        "     NO la dejes dentro del pendrive: el programa guarda sus datos\n"
        "     aqui mismo, y si el pendrive se saca se queda sin ellos.\n\n"
        "  2. Abre  StableTrackPro.exe  (doble clic).\n"
        "     Windows puede avisar que no conoce el programa: Mas informacion ->\n"
        "     Ejecutar de todas formas. Es porque el archivo no esta firmado.\n\n"
        "  3. Escribe tu CODIGO DE ACTIVACION, el que te dieron.\n"
        "     Con eso se configura solo: no hay que escribir ninguna direccion\n"
        "     ni ninguna contrasena de servidor.\n\n"
        "QUE HACE FALTA\n\n"
        "  · Internet. El programa pide la jornada al servidor y le manda lo que\n"
        "    vende. Si se queda sin internet sigue funcionando, pero hay que\n"
        "    volver a conectarlo: pasados unos dias deja de emitir.\n"
        "  · Windows 10 o mas nuevo.\n"
        "%s\n"
        "SI ALGO NO FUNCIONA\n\n"
        "  Dentro de la carpeta se va escribiendo  errores.log  (puede estar\n"
        "  oculto). Mandalo y con eso se ve que paso.\n"
        % (VERSION,
           "  —  VERSION DEMO" if demo else "",
           "=" * 60,
           ("  · Una impresora de tickets.\n"
            if not demo else
            "  · Impresora: NO hace falta. Esta es la version DEMO y deja emitir\n"
            "    sin impresora, para poder probar. NO se entrega a un cliente.\n")))
    with open(os.path.join(destino, "INSTALAR.txt"), "w", encoding="utf-8") as f:
        f.write(txt)


def comprimir(carpeta, zip_destino):
    """Un zip con la carpeta dentro, para que al descomprimir no se desparrame."""
    raiz = os.path.basename(carpeta)
    with zipfile.ZipFile(zip_destino, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for base, _dirs, archivos in os.walk(carpeta):
            for a in archivos:
                completo = os.path.join(base, a)
                dentro = os.path.join(raiz, os.path.relpath(completo, carpeta))
                z.write(completo, dentro)
    return os.path.getsize(zip_destino)


def construir(demo: bool):
    etiqueta = "DEMO" if demo else "PRODUCCION"
    paso("Compilando la version de %s" % etiqueta)
    escribir_build_info(demo)
    # dist/ y build/ se reusan entre las dos compilaciones, asi que se limpian:
    # si no, la demo podria quedarse con el build_info de la otra.
    for d in ("build", "dist"):
        shutil.rmtree(os.path.join(_AQUI, d), ignore_errors=True)
    correr([PY, "-m", "PyInstaller", "--noconfirm", "StableTrackPro.spec"],
           "compilar %s" % etiqueta)

    hecho = os.path.join(_AQUI, "dist", "StableTrackPro")
    if not os.path.isfile(os.path.join(hecho, "StableTrackPro.exe")):
        print("FALLO: no se genero StableTrackPro.exe")
        sys.exit(1)

    nombre = "StableTrackPro-%s%s" % (VERSION, "-DEMO" if demo else "")
    destino = os.path.join(SALIDA, nombre)
    shutil.rmtree(destino, ignore_errors=True)
    shutil.move(hecho, destino)
    leeme(destino, demo)

    zip_final = destino + ".zip"
    if os.path.exists(zip_final):
        os.remove(zip_final)
    peso = comprimir(destino, zip_final)
    print("    %s  (%.1f MB)" % (os.path.basename(zip_final), peso / 1048576.0))
    return zip_final


# LA CARPETA DEL PENDRIVE. Danny (26 oct 2026): "una carpeta que vas a meter
# dentro de stabletrack que incluya el programa para guardar la carpeta en un
# pendrive y yo poder instalarlo manualmente". Se copia ENTERA al pendrive.
PENDRIVE = os.path.join(_AQUI, "PARA_EL_PENDRIVE")


def armar_pendrive(carpeta_produccion):
    import textos_cliente as tx
    shutil.rmtree(PENDRIVE, ignore_errors=True)
    os.makedirs(PENDRIVE)
    shutil.copytree(carpeta_produccion,
                    os.path.join(PENDRIVE, os.path.basename(carpeta_produccion)))
    with open(os.path.join(PENDRIVE, "LEEME_PRIMERO.txt"), "w", encoding="utf-8") as f:
        f.write("StableTrack Pro %s — para instalar a mano\n%s\n\n"
                "Copie esta carpeta ENTERA al pendrive. En el computador de la caja\n"
                "siga  COMO_INSTALAR_Y_USAR.txt  (forma B, con el pendrive).\n\n"
                "Es la MISMA version que se descarga de la pagina: instalar por un\n"
                "camino o por el otro deja exactamente lo mismo.\n"
                % (VERSION, "=" * 60))
    for nombre, texto in (("COMO_INSTALAR_Y_USAR.txt",
                           tx.TUTORIAL_INSTALACION + "\n\n" + tx.TUTORIAL_USO),
                          ("POLITICA_DE_DATOS_PERSONALES.txt", tx.politica_texto())):
        with open(os.path.join(PENDRIVE, nombre), "w", encoding="utf-8") as f:
            f.write(texto)
    return PENDRIVE


def main():
    solo_demo = "--solo-demo" in sys.argv
    os.makedirs(SALIDA, exist_ok=True)
    hechos = []
    try:
        if not solo_demo:
            hechos.append(construir(demo=False))
        hechos.append(construir(demo=True))
    finally:
        # EL ARCHIVO NO SE QUEDA. Si se quedara con DEMO=True, al correr desde el
        # codigo fuente se leeria la demo de la ultima compilacion en vez de lo
        # que toca; y si se quedara con False, Danny no podria probar sin
        # impresora. Que no exista es el estado correcto del codigo fuente.
        try:
            os.remove(os.path.join(_AQUI, "build_info.py"))
        except OSError:
            pass
        shutil.rmtree(os.path.join(_AQUI, "build"), ignore_errors=True)

    if not solo_demo:
        produccion = os.path.join(SALIDA, "StableTrackPro-%s" % VERSION)
        paso("La carpeta del pendrive: %s" % armar_pendrive(produccion))

    paso("Listo. En entregas/:")
    for z in hechos:
        print("    %s" % os.path.basename(z))
    print("\nPara publicarlo en la pagina:")
    print("    python publicar_en_el_vps.py")
    print("\nPara el pendrive: copia el .zip de produccion y nada mas. Dentro va")
    print("INSTALAR.txt con los tres pasos.")


if __name__ == "__main__":
    main()
