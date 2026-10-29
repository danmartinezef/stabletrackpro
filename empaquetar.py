#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Construye StableTrack Pro para entregar.

Danny (24 oct 2026): "vas a terminar el programa para empaquetar y subirlo a
poder ser descargado desde la pagina o instalado directamente con un archivo en
un pendrive".

QUE DEJA, en `entregas/`:

    StableTrackPro-<version>.zip             <- el programa. Es el que baja la
                                                actualizacion automatica.
    StableTrackPro-<version>-Instalador.exe  <- lo que baja la pagina y va al
                                                pendrive: lleva el zip dentro.
    StableTrackPro-<version>/                <- la carpeta suelta.

Y la carpeta «StableTrackPro Instalador» para el pendrive.

POR QUE EL PROGRAMA NO ES UN .EXE DE UN SOLO ARCHIVO. PyInstaller puede hacer un
ejecutable unico (`--onefile`), pero se descomprime en una carpeta temporal que
Windows borra al cerrar: la base de datos y la configuracion del cliente se
perderian cada vez. Esta escrito en EMPAQUETADO_NOTAS.md. El instalador si es de
un solo archivo: solo copia el programa a su carpeta y se cierra.

Se compila:   .venv\\Scripts\\python.exe empaquetar.py
"""

import os
import shutil
import subprocess
import sys
import zipfile

_AQUI = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
SALIDA = os.path.join(_AQUI, "entregas")

# LA VERSION. Tiene que poder compararse con la que ya esta publicada, porque el
# servidor publica SIEMPRE la de numero mas alto y no la mas reciente (ver el
# LEEME de mobile/actualizaciones). Se sube a mano al cambiar algo que el
# cliente deba recibir.
def _version_del_programa():
    """La de VERSION_APP en StableTrackPro.py. Antes habia un numero aparte aca
    y se quedo en 1.1.7 con el programa ya en 1.1.8: se publica la de alla."""
    import re
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "StableTrackPro.py"), encoding="utf-8") as f:
        return re.search(r'^VERSION_APP = "([^"]+)"', f.read(), re.M).group(1)


VERSION = _version_del_programa()


def paso(txt):
    print("\n>>> %s" % txt, flush=True)


def correr(args, titulo, cwd=None):
    print("    %s" % " ".join(args[-3:]), flush=True)
    r = subprocess.run(args, cwd=cwd or _AQUI, capture_output=True, text=True)
    if r.returncode != 0:
        print("\nFALLO: %s" % titulo)
        print((r.stdout or "")[-2500:])
        print((r.stderr or "")[-2500:])
        sys.exit(1)
    return r


def leeme(destino):
    """Las instrucciones van DENTRO del paquete, no en un correo aparte.

    El tutorial y la politica de datos salen de textos_cliente.py, que es lo
    MISMO que muestra la ventana de entrada: un solo texto, en todos lados."""
    import textos_cliente as tx
    # UNA SOLA VEZ cada documento. Antes iban tambien un INSTALAR.txt que
    # repetia el tutorial y, en el pendrive, otra copia de los dos al lado.
    for nombre, texto in (("COMO_INSTALAR_Y_USAR.txt", tx.guia_completa()),
                          ("POLITICA_DE_DATOS_PERSONALES.txt", tx.politica_texto())):
        with open(os.path.join(destino, nombre), "w", encoding="utf-8") as f:
            f.write(texto)


def comprimir(carpeta, zip_destino, raiz="StableTrackPro"):
    """Un zip con la carpeta dentro, para que al descomprimir no se desparrame.

    La carpeta de dentro se llama solo "StableTrackPro": el numero de version no
    le dice nada al cliente. El nombre del zip si lo lleva, porque es con lo que
    el servidor sabe cual es el mas nuevo."""
    with zipfile.ZipFile(zip_destino, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for base, _dirs, archivos in os.walk(carpeta):
            for a in archivos:
                completo = os.path.join(base, a)
                rel = os.path.relpath(completo, carpeta)
                dentro = os.path.join(raiz, rel) if raiz else rel
                z.write(completo, dentro)
    return os.path.getsize(zip_destino)


# Donde se arma la copia LIMPIA que se compila (ver ocultar_fuentes.py).
CLIENTE = os.path.join(_AQUI, "_cliente")


def preparar_copia_limpia():
    """El .exe se compila desde una copia de los modulos SIN el nombre de las
    fuentes, no desde el codigo de trabajo. Danny (26 oct 2026): que alguien que
    saque el codigo del .exe no pueda ver de donde salen los datos.

    Si en la copia queda UNA sola fuente nombrada, no se empaqueta."""
    import ocultar_fuentes as of
    shutil.rmtree(CLIENTE, ignore_errors=True)
    os.makedirs(CLIENTE)
    textos = {}
    for n in of.MODULOS:
        with open(os.path.join(_AQUI, n), encoding="utf-8") as f:
            textos[n] = f.read()
    limpios, tabla = of.limpiar(textos)
    for n, t in limpios.items():
        resto = of.quedan_fuentes(n, t)
        if resto:
            print("FALLO: en la copia limpia de %s queda: %s" % (n, resto[:5]))
            sys.exit(1)
        with open(os.path.join(CLIENTE, n), "w", encoding="utf-8") as f:
            f.write(t)
    for n in ("StableTrackPro.spec", "iconostabletrack.ico"):
        shutil.copy2(os.path.join(_AQUI, n), CLIENTE)
    print("    copia limpia: %d nombres cambiados, ninguna fuente a la vista" % len(tabla))


def construir():
    paso("Compilando la version %s" % VERSION)
    for d in ("build", "dist"):
        shutil.rmtree(os.path.join(CLIENTE, d), ignore_errors=True)
    correr([PY, "-m", "PyInstaller", "--noconfirm", "StableTrackPro.spec"],
           "compilar", cwd=CLIENTE)

    hecho = os.path.join(CLIENTE, "dist", "StableTrackPro")
    if not os.path.isfile(os.path.join(hecho, "StableTrackPro.exe")):
        print("FALLO: no se genero StableTrackPro.exe")
        sys.exit(1)

    nombre = "StableTrackPro-%s" % VERSION
    destino = os.path.join(SALIDA, nombre)
    shutil.rmtree(destino, ignore_errors=True)
    shutil.move(hecho, destino)
    leeme(destino)

    zip_final = destino + ".zip"
    if os.path.exists(zip_final):
        os.remove(zip_final)
    peso = comprimir(destino, zip_final)
    print("    %s  (%.1f MB)" % (os.path.basename(zip_final), peso / 1048576.0))
    construir_instalador(zip_final)
    return zip_final


# Lo que ve la persona.
NOMBRE_INSTALADOR = "Instalar StableTrack Pro.exe"


def archivo_instalador():
    """En entregas/ y en el servidor lleva la version, como el zip."""
    return "StableTrackPro-%s-Instalador.exe" % VERSION


def construir_instalador(zip_final):
    """«Instalar StableTrack Pro.exe»: UN archivo con el programa dentro, que
    muestra los términos, instala con un botón y deja el icono en el escritorio.

    Danny (27 oct 2026): "ahi deberia es salir un cuadro de instalacion como el
    de cualquier otro software". Ver instalador.py. Lleva dentro el MISMO zip
    que baja la actualizacion automatica, asi que instalar y actualizar dejan
    exactamente el mismo programa."""
    import json
    d = os.path.join(CLIENTE, "instalador")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    shutil.copy2(zip_final, os.path.join(d, "payload.zip"))
    shutil.copy2(os.path.join(_AQUI, "instalador.py"), d)
    # Los textos de la copia LIMPIA (la misma que va en el programa)
    shutil.copy2(os.path.join(CLIENTE, "textos_cliente.py"), d)
    shutil.copy2(os.path.join(_AQUI, "iconostabletrack.ico"), os.path.join(d, "icono.ico"))
    with open(os.path.join(d, "documentos.json"), "w", encoding="utf-8") as f:
        json.dump(documentos_del_instalador(), f, ensure_ascii=False)
    with open(os.path.join(d, "instalador_info.json"), "w", encoding="utf-8") as f:
        json.dump({"nombre": "StableTrack Pro", "version": VERSION,
                   "exe": "StableTrackPro.exe", "clave": "StableTrackPro"}, f)
    nombre = NOMBRE_INSTALADOR[:-4]
    correr([PY, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
            "--name", nombre, "--icon", "icono.ico",
            "--add-data", "payload.zip;.", "--add-data", "instalador_info.json;.",
            "--add-data", "icono.ico;.", "--add-data", "documentos.json;.",
            "--hidden-import", "textos_cliente",
            "--distpath", "dist", "--workpath", "build", "--specpath", ".",
            "instalador.py"], "armar el instalador", cwd=d)
    hecho = os.path.join(d, "dist", nombre + ".exe")
    if not os.path.isfile(hecho):
        print("FALLO: no salio el instalador")
        sys.exit(1)
    final = os.path.join(SALIDA, archivo_instalador())
    shutil.move(hecho, final)
    print("    %s  (%.1f MB)" % (os.path.basename(final), os.path.getsize(final) / 1048576.0))
    return final


# LA CARPETA DEL PENDRIVE. Danny (26 oct 2026): "una carpeta que vas a meter
# dentro de stabletrack que incluya el programa para guardar la carpeta en un
# pendrive y yo poder instalarlo manualmente". Se copia ENTERA al pendrive.
PENDRIVE = os.path.join(_AQUI, "StableTrackPro Instalador")


# Lo que va al lado del instalador, con nombres que se entienden.
GUIA = "LÉAME - Cómo instalar y primeros pasos.txt"
TERMINOS = "Términos y condiciones.txt"
POLITICA = "Política de datos personales.txt"


def documentos_del_instalador():
    """{nombre: texto} de lo que acompaña al instalador. Danny (27 oct 2026):
    "ese exe deberia estar dentro de una carpeta zip que explica como
    instalarlo y por que sale eso... y que diga todo lo primero que hay que
    hacer". Salen de textos_cliente.py, lo mismo que muestra el programa."""
    import textos_cliente as tx
    return {GUIA: tx.guia_completa(), TERMINOS: tx.terminos_texto(),
            POLITICA: tx.politica_texto()}


# LO QUE VA EN EL PENDRIVE, NUMERADO. Danny (29 oct 2026) pidio un minitutorial
# "y demas documentos". Los nombres llevan numero porque en un pendrive los
# archivos salen por orden alfabetico: sin el, «Terminos y condiciones» quedaba
# antes que el LEEME y el minitutorial en medio, y quien lo abre no sabe por
# donde empezar. Con el numero, el orden ES la instruccion.
#
# Va aparte de `documentos_del_instalador` a proposito: esa lista es la que el
# INSTALADOR deja dentro del computador, y ahi los numeros no vienen a cuento.
def documentos_del_pendrive():
    import textos_cliente as tx
    return {"1 - EMPIEZA AQUI (4 pasos).txt":                     tx.minitutorial(),
            "2 - LEEME - Como instalar y primeros pasos.txt":      tx.guia_completa(),
            "3 - Terminos y condiciones.txt":                     tx.terminos_texto(),
            "4 - Politica de datos personales.txt":               tx.politica_texto()}


def _carpeta_con_instalador(destino):
    """El instalador y sus tres documentos, y nada mas. Se abre el instalador y
    listo: ya no hay que copiar ninguna carpeta (Danny, 27 oct 2026). Lo mismo
    va, comprimido, en el zip que baja la pagina."""
    shutil.rmtree(destino, ignore_errors=True)
    if os.path.exists(destino):
        # Algo tiene abierto el instalador viejo (el instalador mismo corriendo, o
        # la carpeta abierta): se dice claro, en vez de dejarla a medias.
        print("FALLO: no se pudo vaciar %s. Cierra el instalador si esta abierto "
              "y vuelve a correr esto." % destino)
        sys.exit(1)
    os.makedirs(destino)
    shutil.copy2(os.path.join(SALIDA, archivo_instalador()),
                 os.path.join(destino, NOMBRE_INSTALADOR))
    for nombre, texto in documentos_del_pendrive().items():
        # \r\n: el Bloc de notas viejo de Windows muestra todo en una linea si no
        with open(os.path.join(destino, nombre), "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(texto)
    # SIN ZIP. Danny (27 oct 2026): al zip "le das click y te da dos opciones,
    # ejecutar o extraer, y deberia es abrir instantaneamente". La pagina da el
    # .exe directo; la guia, los terminos y la politica van DENTRO del
    # instalador (los deja junto al programa y en el menu Inicio).
    return destino


def armar_pendrive():
    """La carpeta del pendrive: «Instalar StableTrack Pro.exe» y los dos
    documentos. Es el mismo instalador que se baja de la pagina."""
    shutil.rmtree(os.path.join(_AQUI, "PARA_EL_PENDRIVE"), ignore_errors=True)  # el nombre viejo
    return _carpeta_con_instalador(PENDRIVE)


def main():
    os.makedirs(SALIDA, exist_ok=True)
    hechos = []
    paso("La copia limpia que va dentro del .exe")
    preparar_copia_limpia()
    try:
        hechos.append(construir())
    finally:
        shutil.rmtree(os.path.join(_AQUI, "build"), ignore_errors=True)
        # Ni la copia limpia se queda: es solo para compilar.
        shutil.rmtree(CLIENTE, ignore_errors=True)

    paso("La carpeta del pendrive: %s" % armar_pendrive())

    paso("Listo. En entregas/:")
    for z in hechos:
        print("    %s" % os.path.basename(z))
    print("\nPara publicarlo en la pagina:")
    print("    python publicar_en_el_vps.py")
    print("\nPara el pendrive: la carpeta  StableTrackPro Instalador  entera. Dentro va")
    print("el instalador con su guia, los terminos y la politica de datos.")


if __name__ == "__main__":
    main()
