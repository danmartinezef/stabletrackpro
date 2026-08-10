"""Datos de PRUEBA para ver el programa funcionando de verdad.

Sin apuestas cargadas, todas las pantallas de dinero muestran $0 y no se puede
comprobar nada: ni las comisiones, ni las deudas, ni el reparto entre Superadmin
y Admin. Este archivo llena esos huecos.

Qué hace:
  · Le pone clientes a CADA Admin que exista, y varios directos al Superadmin.
  · Le reparte tickets a todos, con volúmenes distintos para que las listas se
    ordenen de forma visible y no queden todos con el mismo número.
  · Registra pagos de clientes y entregas de los Admins al Superadmin — unas ya
    confirmadas y otras esperando confirmación — para que se vea el ciclo entero.

Qué NO toca:
  · Los clientes reales. Solo trabaja con los que llevan "PRUEBA" en el nombre.
    Grupo Majestic y cualquier cliente de verdad quedan intactos.

Uso:
    python datos_prueba.py            # carga los datos
    python datos_prueba.py --limpiar  # borra SOLO lo que creó este archivo
"""

import random
import sqlite3
import sys
import time
from datetime import datetime, timedelta

import StableTrackPro as core

# Marca con la que se firma todo lo que crea este archivo, para poder borrarlo
# después sin arrastrar nada real.
PREFIJO = "PRB-"
NOTA_PAGO = "[datos de prueba]"

HIPODROMOS = ["GULFSTREAM PARK", "AQUEDUCT", "SANTA ANITA", "WOODBINE", "TAMPA BAY"]
TIPOS = ["Ganador", "Exacta", "Trifecta", "Place"]

# Cuántos clientes de prueba tiene cada uno.
CLIENTES_POR_ADMIN = 3
CLIENTES_DEL_SUPERADMIN = 4


def _es_de_prueba(cli) -> bool:
    return (cli.get("nombre_negocio") or "").strip().upper().startswith("PRUEBA")


def clientes_de_prueba():
    return [c for c in core.listar_clientes() if _es_de_prueba(c)]


# ── Limpieza ─────────────────────────────────────────────────────────────────
def limpiar(tambien_clientes=False):
    """Borra los tickets y pagos que creó este archivo. Con `tambien_clientes`,
    borra además los clientes de prueba y sus entregas."""
    ids = [c["id"] for c in clientes_de_prueba()]
    conn = sqlite3.connect(core.DB_PATH, timeout=60)
    n_t = conn.execute("DELETE FROM tickets WHERE codigo LIKE ?", (PREFIJO + "%",)).rowcount
    n_p = conn.execute("DELETE FROM pagos WHERE nota LIKE ?", (f"%{NOTA_PAGO}%",)).rowcount
    n_e = 0
    try:
        n_e = conn.execute("DELETE FROM entregas_vendedor WHERE nota LIKE ?",
                           (f"%{NOTA_PAGO}%",)).rowcount
    except sqlite3.OperationalError:
        pass                                   # la tabla puede no existir todavía
    conn.commit()
    conn.close()
    print(f"Borrados {n_t} tickets, {n_p} pagos y {n_e} entregas de prueba.")
    if tambien_clientes and ids:
        for cid in ids:
            core.eliminar_cliente_db(cid)
        print(f"Borrados {len(ids)} clientes de prueba.")


# ── Carteras ─────────────────────────────────────────────────────────────────
def _crear_cliente_prueba(nombre_visible, usuario, admin_id, dia_cobro):
    """Un cliente de prueba con su local y un cajero, listo para tener tickets."""
    cid = core.crear_cliente(
        usuario, "1234", f"PRUEBA {nombre_visible}",
        core.pct_stabletrack(),                # todos pagan el fijo: ya no hay margen
        nombre="Cliente", apellido="De Prueba", pais="Colombia",
        num_locales=1, num_cajas=2, dia_cobro=dia_cobro)
    if cid is None:
        return None                            # ya existía de una corrida anterior
    core.crear_local(cid, "Local Principal", 2)
    if admin_id:
        core.asignar_cliente_a_admin(cid, admin_id)
    return cid


def _asegurar_carteras():
    """Que cada Admin tenga clientes, y el Superadmin varios directos.

    Si un Admin no tiene cartera, todas sus pantallas salen en cero y no hay forma
    de ver si funcionan ni de comprobar que cada uno ve LO SUYO y nada más.
    """
    creados = 0
    for a in core.listar_admins():
        nom = (a.get("nombre") or a["usuario"]).replace("PRUEBA ", "")
        # Solo se cuentan los de prueba: si el Admin ya tiene clientes reales, no
        # se toman como excusa para dejarlo sin datos con los que probar.
        ya = len([c for c in core.clientes_visibles("admin", a["id"]) if _es_de_prueba(c)])
        for i in range(ya, CLIENTES_POR_ADMIN):
            if _crear_cliente_prueba(f"{nom} · Local {i + 1}",
                                     f"prb_a{a['id']}_{i}", a["id"], i % 7):
                creados += 1

    # Los directos del Superadmin: van SIN admin_id. Son los que le dejan el 100%
    # de la comisión, así que hacen falta para ver ese caso al lado del otro.
    ya_sa = len([c for c in core.listar_clientes()
                 if _es_de_prueba(c) and not c.get("admin_id")])
    for i in range(ya_sa, CLIENTES_DEL_SUPERADMIN):
        if _crear_cliente_prueba(f"Directo Superadmin {i + 1}",
                                 f"prb_sa_{i}", None, i % 7):
            creados += 1

    if creados:
        print(f"Creados {creados} clientes de prueba.")
    # La posición de cada cliente dentro de su Admin decide qué tramo de reparto le
    # toca (66,66% hasta el décimo, 15% de ahí en adelante). Si quedó desfasada de
    # una carga vieja, los números salen mal: se renumera antes de calcular nada.
    for a in core.listar_admins():
        core.renumerar_clientes_admin(a["id"])


def _normalizar_porcentajes():
    """Todos los clientes de prueba al fijo de StableTrack. Ya no hay margen que
    sumar encima: si alguno quedó con el porcentaje viejo, los números de prueba
    enseñarían algo que no es."""
    fijo = core.pct_stabletrack()
    for cli in clientes_de_prueba():
        if abs(float(cli.get("porcentaje", 0) or 0) - fijo) > 0.0001:
            core.actualizar_cliente(cli["id"], porcentaje=fijo)


# ── Tickets ──────────────────────────────────────────────────────────────────
INSERT_TICKET = (
    "INSERT INTO tickets (codigo, pin, fecha, hipodromo, carrera_id, "
    "carrera_nombre, tipo, caballos, monto, premio, anulado, cobrado, "
    "cajero_nombre, cliente_id, local_id) VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)")


def _insertar_por_tandas(filas, tam=25, intentos=40):
    """Inserta en tandas cortas, reintentando si la base está ocupada.

    Devuelve cuántas filas entraron, o None si nunca se pudo. Una sola inserción
    gigante mantiene la base tomada mucho rato y choca con el daemon de resultados
    y con el servidor del móvil; en tandas chicas cada intento dura un instante y
    encuentra hueco.
    """
    puestas = 0
    for k in range(0, len(filas), tam):
        tanda = filas[k:k + tam]
        for intento in range(intentos):
            conn = None
            try:
                conn = sqlite3.connect(core.DB_PATH, timeout=30)
                conn.executemany(INSERT_TICKET, tanda)
                conn.commit()
                conn.close()
                puestas += len(tanda)
                break
            except sqlite3.OperationalError:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                time.sleep(min(0.25 * (intento + 1), 3))
        else:
            return None
    return puestas


def _cargar_tickets(por_cliente=14, dias=10):
    clientes = clientes_de_prueba()
    if not clientes:
        print("No hay clientes de prueba.")
        return 0
    # Se LEE todo primero y se ESCRIBE de una sola vez. Mezclar lecturas dentro del
    # bucle de escritura hacía que, con el programa abierto usando la base, la carga
    # se topara con "database is locked" a mitad.
    locales_de = {c["id"]: core.listar_locales(c["id"]) for c in clientes}

    filas = []
    for i, cli in enumerate(clientes):
        cid = cli["id"]
        locales = locales_de.get(cid) or []
        # Volumen distinto por cliente: así las listas se ordenan de forma visible.
        escala = 1 + (i % 5) * 0.6
        for n in range(por_cliente):
            # Los tres primeros de cada cliente son de HOY. Sin esto los tickets
            # caían al azar en diez días y a algún perfil no le tocaba ninguno de
            # hoy: abría el programa y veía todo en cero, que es justo lo que
            # estos datos vienen a evitar. Los demás sí se reparten hacia atrás,
            # para que los cortes de Semana y Mes muestren números distintos.
            if n < 3:
                fecha = datetime.now() - timedelta(hours=random.randint(0, 8))
            else:
                fecha = datetime.now() - timedelta(days=random.randint(1, dias),
                                                   hours=random.randint(0, 23))
            monto = round(random.randint(20, 260) * 1000 * escala, -3)
            gano = random.random() < 0.28
            premio = round(monto * random.uniform(1.6, 5.0), -3) if gano else 0
            local_id = locales[n % len(locales)]["id"] if locales else None
            filas.append(
                (f"{PREFIJO}{cid}-{n:03d}", f"{random.randint(1000, 9999)}",
                 fecha.strftime("%Y-%m-%d %H:%M:%S"),
                 random.choice(HIPODROMOS), str(random.randint(1, 10)),
                 f"Carrera {random.randint(1, 10)}", random.choice(TIPOS),
                 str(random.randint(1, 12)), monto, premio,
                 1 if (gano and random.random() < 0.7) else 0,
                 "CAJ001", cid, local_id))
    return _insertar_por_tandas(filas)


# ── Dinero: pagos de clientes y entregas de los Admins ───────────────────────
def _cargar_pagos():
    """Un pago parcial a la mitad de los clientes, para que la deuda no salga
    siempre completa y se vea la diferencia entre lo generado y lo cobrado."""
    n = 0
    for i, cli in enumerate(clientes_de_prueba()):
        if i % 2:
            continue
        debe = core.calcular_deuda_cliente(cli["id"])
        if debe <= 0:
            continue
        core.registrar_pago(cli["id"], round(debe * 0.6, -3),
                            nota=NOTA_PAGO, medio_pago="Transferencia")
        n += 1
    return n


def _cargar_entregas():
    """Entregas de cada Admin al Superadmin: una confirmada y otra esperando, para
    que se vean los dos estados en Cobranza."""
    conf = pend = 0
    for a in core.listar_admins():
        debe = core.cuenta_de("admin", a["id"])["debo"]
        if debe <= 0:
            continue
        eid = core.declarar_entrega(a["id"], round(debe * 0.5, -3),
                                    medio_pago="Efectivo", nota=NOTA_PAGO)
        if eid:
            core.confirmar_entrega(eid, True)
            conf += 1
        if core.declarar_entrega(a["id"], round(debe * 0.2, -3),
                                 medio_pago="Transferencia", nota=NOTA_PAGO):
            pend += 1
    return conf, pend


# ── Informe ──────────────────────────────────────────────────────────────────
def resumen():
    """Cómo quedó cada nivel, para comprobar a simple vista."""
    print()
    print(f"{'CLIENTE':<34}{'PAGA':>7}{'APOSTADO':>14}{'GENERA':>12}{'DEBE':>12}  LO LLEVA")
    print("-" * 100)
    for c in sorted(core.listar_clientes(),
                    key=lambda x: (x.get("nombre_negocio") or "").lower()):
        d = core.desglose_cliente(c["id"], c)
        quien = core.encargado_de_cliente(c["id"], c)[2]
        print(f"{d['nombre'][:34]:<34}{d['pct_total']:>6.2f}%"
              f"{core.formato_monto(d['apostado']):>14}"
              f"{core.formato_monto(d['generado']):>12}"
              f"{core.formato_monto(d['debe']):>12}  {quien}")
    print()
    for a in core.listar_admins():
        ca = core.cuenta_de("admin", a["id"])
        n = len(core.clientes_visibles("admin", a["id"]))
        print(f"ADMIN {(a.get('nombre') or a['usuario'])[:22]:<24} "
              f"clientes={n:<3} gana={core.formato_monto(ca['gano']):>12}  "
              f"le debe al superadmin {core.formato_monto(ca['debo'])}")
    cs = core.cuenta_de("superadmin")
    directos = len([c for c in core.listar_clientes() if not c.get("admin_id")])
    print(f"\nSUPERADMIN  directos={directos}  gana {core.formato_monto(cs['gano'])} · "
          f"por cobrar {core.formato_monto(cs['por_cobrar'])}")


def cargar():
    random.seed(20260810)          # misma semilla = mismos números en cada corrida
    _asegurar_carteras()
    _normalizar_porcentajes()
    n = _cargar_tickets()
    if n is None:
        print()
        print("=" * 62)
        print("  No se pudo escribir: la base sigue ocupada.")
        print("  Cerrá el programa o el servidor del móvil y volvé a intentar.")
        print("=" * 62)
        return
    print(f"Creados {n} tickets.")
    print(f"Registrados {_cargar_pagos()} pagos de clientes.")
    conf, pend = _cargar_entregas()
    print(f"Entregas de los Admins: {conf} confirmadas y {pend} esperando confirmación.")


if __name__ == "__main__":
    core.init_db()
    if "--limpiar" in sys.argv:
        limpiar(tambien_clientes="--todo" in sys.argv)
    else:
        limpiar()          # se parte de cero para no acumular en cada corrida
        cargar()
        resumen()
