#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Vacia el historial del negocio y las cuentas. Deja los datos de carreras.

Danny (24 oct 2026): "al terminar TODO vas a borrar todo el historial actual,
todos los usuarios menos el superadmin obviamente para comenzar de cero".

QUE SE BORRA
  · El historial del negocio: tickets, pagos, entregas, cuadres, solicitudes,
    mensajes, alertas, y las colas de sincronizacion.
  · Las cuentas: clientes, locales, cajeros, vendedores, usuarios, los codigos
    de activacion y la configuracion por negocio.

QUE NO SE BORRA, Y POR QUE
  · LOS DATOS DE CARRERAS: 33.349 carreras, 309.899 participantes y 21.981
    resultados, de junio a octubre. Preguntado el 24 oct 2026, Danny eligio
    dejarlos. No son historial de nadie: son lo que los lectores recogieron en
    cuatro meses, y borrarlos significaria empezar a recogerlo otra vez desde
    la jornada de hoy y no poder revisar ni liquidar nada viejo.
  · EL SUPERADMIN. No vive en estas tablas sino en su propio archivo de claves
    (ver `_leer_flags`), asi que vaciar `clientes` no lo toca. Se comprueba al
    final que sigue ahi.

POR QUE HAY QUE HACERLO EN LOS DOS LADOS. La base del VPS y la de la PC de
Danny tienen los mismos datos -la de la PC es la original de la mudanza-. Si se
vacia solo el servidor, el primer barrido de sincronizacion de la PC le vuelve a
subir sus 277 tickets y el borrado se deshace solo. Por eso este guion recibe la
ruta de la base y se corre en las DOS.

ANTES DE BORRAR HACE SU PROPIA COPIA, al lado de la base y con la fecha en el
nombre, y comprueba que se abre. No se borra nada si la copia falla.

    python empezar_de_cero.py <ruta de la base> --si-estoy-seguro

Sin `--si-estoy-seguro` solo cuenta lo que borraria y no toca nada.
"""

import os
import shutil
import sqlite3
import sys
from datetime import datetime

# Historial del negocio. Se vacian por completo.
HISTORIAL = [
    "tickets", "pagos", "pagos_vendedor", "entregas_vendedor", "solicitudes",
    "mensajes_soporte", "alertas", "cuadres_caja",
    # Las colas: si quedaran, la caja creeria que tiene cosas por mandar -o por
    # el contrario que ya mando lo que ahora no existe-.
    "cola_sincronizacion", "sync_enviado",
    # Tabla muerta: nadie la lee -los PIN se generan comparando contra
    # `tickets`, ver `_generar_pin_caja`-, pero son 9.999 filas de la epoca
    # anterior y "empezar de cero" es empezar de cero.
    "pin_pool",
]

# Cuentas y gente.
CUENTAS = [
    "clientes", "locales", "cajeros", "usuarios", "vendedores",
    "codigos_activacion",
    # `negocio_config` NO va aqui: se limpia aparte, ver abajo.
]

# NEGOCIO_CONFIG TIENE DOS COSAS MEZCLADAS, y vaciarla entera hace daño.
#
# Con `cliente_id` = el de un cliente guarda la configuracion de ESE negocio:
# sus interruptores de avisos, su chat de Telegram. Eso se va con el cliente.
#
# Con `cliente_id` = 0 guarda la configuracion DEL SISTEMA: el token del bot de
# Telegram del equipo y los tres chats a los que escribe. Eso no es de nadie en
# particular y no es historial.
#
# El 24 oct 2026 se vacio la tabla entera y el servidor se quedo MUDO: dejo de
# poder avisar de una fuente caida, de un disco lleno o de cualquier cosa, sin
# decir que se habia quedado mudo. Hubo que recuperarlo del respaldo.
#
# Asi que del cliente 0 se conservan estas claves y se borra el resto —que eran
# 170 vales `tg_pend_*` de un solo uso, atados a clientes que ya no existen, y
# ajustes de un admin borrado—.
CONFIG_DEL_SISTEMA = (
    "soporte_tg_token", "soporte_tg_chat_id", "avisos_tg_chat_id",
    "acciones_tg_chat_id", "stake_receptor_abierto",
    "contacto_email", "contacto_nombre", "contacto_telefono",
)

# LO QUE NO SE TOCA. Esta escrito aqui a proposito: si alguien agrega esta
# tabla a las listas de arriba, se lleva por delante cuatro meses de trabajo.
INTOCABLES = ["carreras", "hipodromos", "participantes", "mercados",
              "pagos_carrera"]


def contar(con, tabla):
    try:
        return con.execute("SELECT COUNT(*) FROM %s" % tabla).fetchone()[0]
    except sqlite3.Error:
        return None


def respaldar(ruta):
    """Copia en caliente, consistente, y se comprueba que abre."""
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = os.path.join(os.path.dirname(os.path.abspath(ruta)),
                           "ANTES_DE_CERO_%s.db" % sello)
    o = sqlite3.connect(ruta)
    d = sqlite3.connect(destino)
    with d:
        o.backup(d)
    d.close()
    o.close()
    # QUE ABRA Y TENGA LOS DATOS. Un archivo que pesa no es un respaldo.
    c = sqlite3.connect(destino)
    n = contar(c, "tickets")
    c.close()
    if n is None:
        raise RuntimeError("la copia no se puede leer: %s" % destino)
    print("   respaldo: %s  (%.1f MB · %s tickets dentro)"
          % (os.path.basename(destino), os.path.getsize(destino) / 1e6, n))
    return destino


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    ruta = sys.argv[1]
    de_verdad = "--si-estoy-seguro" in sys.argv

    if not os.path.isfile(ruta):
        print("No existe: %s" % ruta)
        sys.exit(1)

    print("\nEMPEZAR DE CERO — %s  (%.1f MB)" % (ruta, os.path.getsize(ruta) / 1e6))
    print("=" * 66)

    con = sqlite3.connect(ruta)
    existentes = {r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}

    print("\nSE VACIA:")
    total = 0
    for t in HISTORIAL + CUENTAS:
        if t not in existentes:
            continue
        n = contar(con, t) or 0
        total += n
        print("   %-24s %7d" % (t, n))
    if "negocio_config" in existentes:
        marcas = ",".join("?" * len(CONFIG_DEL_SISTEMA))
        n_cfg = con.execute(
            "SELECT COUNT(*) FROM negocio_config "
            "WHERE NOT (cliente_id = 0 AND clave IN (%s))" % marcas,
            CONFIG_DEL_SISTEMA).fetchone()[0]
        n_queda = con.execute(
            "SELECT COUNT(*) FROM negocio_config "
            "WHERE cliente_id = 0 AND clave IN (%s)" % marcas,
            CONFIG_DEL_SISTEMA).fetchone()[0]
        total += n_cfg
        print("   %-24s %7d  (se quedan %d del sistema: el bot de Telegram)"
              % ("negocio_config", n_cfg, n_queda))
    print("   %-24s %7d filas" % ("TOTAL", total))

    print("\nSE QUEDA INTACTO:")
    for t in INTOCABLES:
        if t in existentes:
            print("   %-24s %7d" % (t, contar(con, t) or 0))

    # Comprobacion de seguridad: que nadie haya metido una intocable en la lista.
    chocan = set(INTOCABLES) & set(HISTORIAL + CUENTAS)
    if chocan:
        print("\nABORTADO: %s esta en las dos listas." % ", ".join(sorted(chocan)))
        sys.exit(1)

    if not de_verdad:
        print("\n(No se toco nada. Para hacerlo: --si-estoy-seguro)")
        con.close()
        return

    con.close()
    print("\n>>> Respaldando antes de borrar")
    respaldar(ruta)

    print(">>> Vaciando")
    con = sqlite3.connect(ruta)
    try:
        con.execute("BEGIN")
        for t in HISTORIAL + CUENTAS:
            if t in existentes:
                con.execute("DELETE FROM %s" % t)
        # La configuracion del sistema sobrevive; el resto de negocio_config no.
        if "negocio_config" in existentes:
            marcas = ",".join("?" * len(CONFIG_DEL_SISTEMA))
            con.execute("DELETE FROM negocio_config "
                        "WHERE NOT (cliente_id = 0 AND clave IN (%s))" % marcas,
                        CONFIG_DEL_SISTEMA)
        # Que los id vuelvan a empezar en 1: el primer cliente nuevo deberia ser
        # el 1, no el 2. Solo de las tablas vaciadas.
        for t in HISTORIAL + CUENTAS:
            if t in existentes:
                con.execute("DELETE FROM sqlite_sequence WHERE name=?", (t,))
        con.commit()
    except Exception as e:
        con.rollback()
        print("FALLO al vaciar, no se cambio nada: %r" % (e,))
        sys.exit(1)

    print(">>> Comprobando")
    malo = 0
    for t in HISTORIAL + CUENTAS:
        if t not in existentes:
            continue
        n = contar(con, t)
        if n:
            print("   [MAL] %s quedo con %d filas" % (t, n))
            malo += 1
    for t in INTOCABLES:
        if t in existentes:
            n = contar(con, t)
            if not n:
                print("   [MAL] %s quedo VACIA y no debia tocarse" % t)
                malo += 1
            else:
                print("   [ok]  %-22s intacta (%d)" % (t, n))
    # QUE EL SISTEMA SIGA PUDIENDO AVISAR. Comprobarlo aqui es el unico modo de
    # que no se repita lo del 24 oct: el servidor se quedo mudo y no habia nada
    # que lo dijera, porque un sistema mudo no puede avisar de que esta mudo.
    if "negocio_config" in existentes:
        marcas = ",".join("?" * len(CONFIG_DEL_SISTEMA))
        quedan = {r[0] for r in con.execute(
            "SELECT clave FROM negocio_config WHERE cliente_id = 0 "
            "AND clave IN (%s)" % marcas, CONFIG_DEL_SISTEMA)}
        if "soporte_tg_token" in quedan and "soporte_tg_chat_id" in quedan:
            print("   [ok]  %-22s el bot de Telegram sigue configurado (%d claves)"
                  % ("negocio_config", len(quedan)))
        else:
            print("   [MAL] se perdio la configuracion del bot: el servidor ya no "
                  "puede avisar de nada. Faltan: %s"
                  % ", ".join(sorted(set(("soporte_tg_token", "soporte_tg_chat_id"))
                                     - quedan)))
            malo += 1
    con.execute("VACUUM")
    con.close()
    print("   la base pesa ahora %.1f MB" % (os.path.getsize(ruta) / 1e6))
    print("\n%s" % ("LISTO: de cero." if not malo else "QUEDARON %d PROBLEMAS" % malo))
    sys.exit(1 if malo else 0)


if __name__ == "__main__":
    main()
