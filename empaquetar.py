#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Construye StableTrack Pro para entregar (ya no hay version DEMO: ver main).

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
Dentro van `COMO_INSTALAR_Y_USAR.txt` y la politica de datos, una sola vez.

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
    aviso_demo = ("ESTA ES LA VERSION DEMO: deja emitir sin impresora, para probar.\n"
                  "NO se le entrega a un cliente.\n\n" if demo else "")
    # UNA SOLA VEZ cada documento. Antes iban tambien un INSTALAR.txt que
    # repetia el tutorial y, en el pendrive, otra copia de los dos al lado.
    for nombre, texto in (("COMO_INSTALAR_Y_USAR.txt", aviso_demo + tx.guia_completa()),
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


def construir(demo: bool):
    etiqueta = "DEMO" if demo else "PRODUCCION"
    paso("Compilando la version de %s" % etiqueta)
    escribir_build_info(demo)
    shutil.copy2(os.path.join(_AQUI, "build_info.py"), CLIENTE)
    # dist/ y build/ se reusan entre las dos compilaciones, asi que se limpian:
    # si no, la demo podria quedarse con el build_info de la otra.
    for d in ("build", "dist"):
        shutil.rmtree(os.path.join(CLIENTE, d), ignore_errors=True)
    correr([PY, "-m", "PyInstaller", "--noconfirm", "StableTrackPro.spec"],
           "compilar %s" % etiqueta, cwd=CLIENTE)

    hecho = os.path.join(CLIENTE, "dist", "StableTrackPro")
    if not os.path.isfile(os.path.join(hecho, "StableTrackPro.exe")):
        print("FALLO: no se genero StableTrackPro.exe")
        sys.exit(1)

    nombre = "StableTrackPro-%s%s" % (VERSION, "-DEMO" if demo else "")
    destino = os.path.join(SALIDA, nombre)
    shutil.rmtree(destino, ignore_errors=True)
    shutil.move(hecho, destino)
    if demo:
        # QUE SE VEA DE LEJOS: "StableTrackPro DEMO.exe". Dos carpetas con el
        # mismo .exe y nadie sabe cual entregar.
        os.rename(os.path.join(destino, "StableTrackPro.exe"),
                  os.path.join(destino, "StableTrackPro DEMO.exe"))
    leeme(destino, demo)

    zip_final = destino + ".zip"
    if os.path.exists(zip_final):
        os.remove(zip_final)
    peso = comprimir(destino, zip_final, "StableTrackPro DEMO" if demo else "StableTrackPro")
    print("    %s  (%.1f MB)" % (os.path.basename(zip_final), peso / 1048576.0))
    construir_instalador(zip_final, demo)
    return zip_final


def nombre_instalador(demo):
    """Lo que ve la persona: «Instalar StableTrack Pro.exe»."""
    return "Instalar StableTrack Pro%s.exe" % (" DEMO" if demo else "")


def archivo_instalador(demo):
    """En entregas/ y en el servidor lleva la version, como el zip."""
    return "StableTrackPro-%s%s-Instalador.exe" % (VERSION, "-DEMO" if demo else "")


def construir_instalador(zip_final, demo):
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
        json.dump(documentos_del_instalador(demo), f, ensure_ascii=False)
    with open(os.path.join(d, "instalador_info.json"), "w", encoding="utf-8") as f:
        json.dump({"nombre": "StableTrack Pro" + (" DEMO" if demo else ""),
                   "version": VERSION, "demo": demo,
                   "exe": "StableTrackPro DEMO.exe" if demo else "StableTrackPro.exe",
                   "clave": "StableTrackProDEMO" if demo else "StableTrackPro"}, f)
    nombre = nombre_instalador(demo)[:-4]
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
    final = os.path.join(SALIDA, archivo_instalador(demo))
    shutil.move(hecho, final)
    print("    %s  (%.1f MB)" % (os.path.basename(final), os.path.getsize(final) / 1048576.0))
    return final


# LA CARPETA DEL PENDRIVE. Danny (26 oct 2026): "una carpeta que vas a meter
# dentro de stabletrack que incluya el programa para guardar la carpeta en un
# pendrive y yo poder instalarlo manualmente". Se copia ENTERA al pendrive.
PENDRIVE = os.path.join(_AQUI, "StableTrackPro Instalador")


# La DEMO, aparte y con su nombre a la vista: es la que usa Danny para probar
# sin impresora, y no se puede confundir con la que se entrega.
DEMO_SUELTA = os.path.join(_AQUI, "StableTrackPro DEMO")


# Lo que va al lado del instalador, con nombres que se entienden.
GUIA = "LÉAME - Cómo instalar y primeros pasos.txt"
TERMINOS = "Términos y condiciones.txt"
POLITICA = "Política de datos personales.txt"


def documentos_del_instalador(demo):
    """{nombre: texto} de lo que acompaña al instalador. Danny (27 oct 2026):
    "ese exe deberia estar dentro de una carpeta zip que explica como
    instalarlo y por que sale eso... y que diga todo lo primero que hay que
    hacer". Salen de textos_cliente.py, lo mismo que muestra el programa."""
    import textos_cliente as tx
    aviso = ("ESTA ES LA VERSION DEMO: deja emitir sin impresora, para probar.\n"
             "NO se le entrega a un cliente.\n\n" if demo else "")
    return {GUIA: aviso + tx.guia_completa(), TERMINOS: tx.terminos_texto(),
            POLITICA: tx.politica_texto()}


def archivo_zip_instalador(demo):
    return "StableTrackPro-%s%s-Instalador.zip" % (VERSION, "-DEMO" if demo else "")


def _carpeta_con_instalador(destino, carpeta_paquete, demo):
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
    shutil.copy2(os.path.join(SALIDA, archivo_instalador(demo)),
                 os.path.join(destino, nombre_instalador(demo)))
    for nombre, texto in documentos_del_instalador(demo).items():
        # \r\n: el Bloc de notas viejo de Windows muestra todo en una linea si no
        with open(os.path.join(destino, nombre), "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(texto)
    # SIN ZIP. Danny (27 oct 2026): al zip "le das click y te da dos opciones,
    # ejecutar o extraer, y deberia es abrir instantaneamente". La pagina da el
    # .exe directo; la guia, los terminos y la politica van DENTRO del
    # instalador (los deja junto al programa y en el menu Inicio).
    return destino


def armar_pendrive(carpeta_produccion):
    """La carpeta del pendrive: «Instalar StableTrack Pro.exe» y los dos
    documentos. Es el mismo instalador que se baja de la pagina."""
    shutil.rmtree(os.path.join(_AQUI, "PARA_EL_PENDRIVE"), ignore_errors=True)  # el nombre viejo
    return _carpeta_con_instalador(PENDRIVE, carpeta_produccion, False)


def armar_demo_suelta(carpeta_demo):
    return _carpeta_con_instalador(DEMO_SUELTA, carpeta_demo, True)


def main():
    # SIN VERSION DEMO. Danny (27 oct 2026): "en vez de existir una version de
    # demo, vas a crear un cliente falso que se llama CLIENTE DEMO... Borra la
    # version demo con su carpeta y todo y dejemos solo la version real". La
    # DEMO usaba el MISMO servidor que la real: lo que se cambiaba en su
    # Superadmin cambiaba en el de verdad. Se prueba con la real.
    os.makedirs(SALIDA, exist_ok=True)
    shutil.rmtree(DEMO_SUELTA, ignore_errors=True)
    for _f in os.listdir(SALIDA):
        if "-DEMO" in _f:
            _r = os.path.join(SALIDA, _f)
            shutil.rmtree(_r, ignore_errors=True) if os.path.isdir(_r) else os.remove(_r)
    hechos = []
    paso("La copia limpia que va dentro del .exe")
    preparar_copia_limpia()
    try:
        hechos.append(construir(demo=False))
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
        # Ni la copia limpia se queda: es solo para compilar.
        shutil.rmtree(CLIENTE, ignore_errors=True)

    produccion = os.path.join(SALIDA, "StableTrackPro-%s" % VERSION)
    paso("La carpeta del pendrive: %s" % armar_pendrive(produccion))

    paso("Listo. En entregas/:")
    for z in hechos:
        print("    %s" % os.path.basename(z))
    print("\nPara publicarlo en la pagina:")
    print("    python publicar_en_el_vps.py")
    print("\nPara el pendrive: la carpeta  StableTrackPro Instalador  entera. Dentro va")
    print("el instalador con su guia, los terminos y la politica de datos.")


if __name__ == "__main__":
    main()
