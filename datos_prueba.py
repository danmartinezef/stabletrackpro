"""Datos de PRUEBA para ver el programa funcionando de verdad.

Sin apuestas cargadas, todas las pantallas de dinero muestran $0 y no se puede
comprobar nada: ni las comisiones, ni las deudas, ni el reparto entre Superadmin,
Admin y Vendedor. Este archivo llena esos huecos.

Qué hace:
  · Reparte tickets entre TODOS los clientes de prueba, con montos distintos para
    que cada nivel de la jerarquía muestre números diferentes y comparables.
  · Registra algunos pagos de clientes y algunas entregas hacia arriba, unas ya
    confirmadas y otras pendientes, para que se vea el ciclo completo.

Qué NO hace:
  · No toca a los clientes reales. Solo trabaja con los que se llaman "PRUEBA…"
    más los tres de la cartera de Luis, que ya eran de prueba. Grupo Majestic
    queda intacto.

Uso:
    python datos_prueba.py            # carga los datos
    python datos_prueba.py --limpiar  # borra SOLO lo que creó este archivo
"""

import random
import sqlite3
import sys
from datetime import datetime, timedelta

import StableTrackPro as core

# Marca con la que se firma todo lo que crea este archivo, para poder borrarlo
# después sin arrastrar nada real.
PREFIJO = "PRB-"

HIPODROMOS = ["GULFSTREAM PARK", "AQUEDUCT", "SANTA ANITA", "WOODBINE", "TAMPA BAY"]
TIPOS = ["Ganador", "Exacta", "Trifecta", "Place"]

# Clientes de prueba: los que llevan "PRUEBA" en el nombre y los tres viejos de
# la cartera de Luis, que también eran de prueba.
NOMBRES_VIEJOS_DE_PRUEBA = {"Prueba", "teta", "lulo"}


def _es_de_prueba(cli) -> bool:
    nombre = (cli.get("nombre_negocio") or "").strip()
    return nombre.upper().startswith("PRUEBA") or nombre in NOMBRES_VIEJOS_DE_PRUEBA


def clientes_de_prueba():
    return [c for c in core.listar_clientes() if _es_de_prueba(c)]


def limpiar():
    """Borra únicamente los tickets y pagos que creó este archivo."""
    conn = sqlite3.connect(core.DB_PATH, timeout=60)
    n_t = conn.execute("DELETE FROM tickets WHERE codigo LIKE ?", (PREFIJO + "%",)).rowcount
    n_p = conn.execute("DELETE FROM pagos WHERE nota LIKE ?", ("%[datos de prueba]%",)).rowcount
    conn.commit()
    conn.close()
    print(f"Borrados {n_t} tickets y {n_p} pagos de prueba.")


def _asegurar_vendedores_por_admin(minimo=2):
    """Que cada Admin tenga al menos `minimo` vendedores.

    Con uno solo no se nota si una pantalla mezcla carteras: hacen falta dos para
    ver que cada vendedor muestra lo suyo y nada más.
    """
    creados = 0
    for a in core.listar_admins():
        faltan = minimo - len(core.vendedores_de_admin(a["id"]))
        for i in range(max(0, faltan)):
            nom = (a.get("nombre") or a["usuario"]).replace("PRUEBA ", "")
            usuario = f"vend{a['id']}x{i}"
            # El admin se pasa a `crear_vendedor`, NO con actualizar_vendedor:
            # esa función solo acepta datos personales y descarta admin_id en
            # silencio, así que el vendedor quedaba creado pero sin Admin.
            vid = core.crear_vendedor(usuario, "1234", f"PRUEBA Vend {i+2} de {nom}",
                                      apellido="Prueba", pais="Colombia",
                                      admin_id=a["id"])
            if not vid:
                continue
            creados += 1
    if creados:
        print(f"Creados {creados} vendedores para que cada Admin tenga al menos {minimo}.")


def _asegurar_cartera():
    """Que NINGÚN vendedor ni admin quede sin clientes.

    Un vendedor sin cartera hace que todas sus pantallas salgan en cero, y así no
    hay forma de ver si funcionan. A cada uno que esté vacío se le crea un cliente
    de prueba, con su local, para que todos los perfiles tengan algo que mostrar.
    """
    creados = 0
    for v in core.listar_vendedores():
        es_admin = (v.get("tipo") or "") == "admin"
        # Un Admin no es vendedor de sí mismo: sus clientes propios van SIN
        # vendedor y colgando de él. Si se le pusiera como su propio vendedor,
        # el cliente contaría en el cupo de "traídos por vendedor" (50%) en vez
        # del de directos (66,66%) y el reparto saldría mal.
        ya_tiene = (core.clientes_visibles("admin", v["id"]) if es_admin
                    else core.clientes_de_vendedor(v["id"]))
        if ya_tiene:
            continue
        nom = (v.get("nombre") or v["usuario"]).strip()
        margen = 0.0 if es_admin else (0.15, 0.20, 0.25)[creados % 3]
        cid = core.crear_cliente(
            f"prb{v['id']}", "1234", f"PRUEBA Cliente de {nom}",
            core.pct_total_desde_margen(margen),
            nombre="Cliente", apellido="De Prueba", pais="Colombia",
            num_locales=1, num_cajas=2,
            vendedor_id=(0 if es_admin else v["id"]),
            dia_cobro=creados % 7)
        if cid is None:                      # ya existía de una corrida anterior
            continue
        core.crear_local(cid, "Local Principal", 2)
        admin_destino = v["id"] if es_admin else v.get("admin_id")
        if admin_destino:
            core.asignar_cliente_a_admin(cid, admin_destino)
        creados += 1
    if creados:
        print(f"Creados {creados} clientes para vendedores que estaban sin cartera.")


def _normalizar_porcentajes():
    """Los clientes de prueba estaban al 7%, que no se parece en nada al negocio
    real. Se los deja en la comisión fija más un margen pequeño del vendedor, que
    es como funciona de verdad — si no, los números de prueba enseñan algo falso."""
    fijo = core.pct_stabletrack()
    for i, cli in enumerate(clientes_de_prueba()):
        margen = 0.0 if not cli.get("vendedor_id") else (0.15, 0.20, 0.25)[i % 3]
        objetivo = round(fijo + margen, 4)
        if abs(float(cli.get("porcentaje", 0) or 0) - objetivo) > 0.0001:
            core.actualizar_cliente(cli["id"], porcentaje=objetivo)


INSERT_TICKET = (
    "INSERT INTO tickets (codigo, pin, fecha, hipodromo, carrera_id, "
    "carrera_nombre, tipo, caballos, monto, premio, anulado, cobrado, "
    "cajero_nombre, cliente_id, local_id) VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?,?,?)")


def _insertar_por_tandas(filas, tam=25, intentos=40):
    """Inserta en tandas cortas, reintentando si la base está ocupada.

    Devuelve cuántas filas entraron, o None si nunca se pudo. Una sola inserción
    gigante mantiene la base tomada mucho rato y choca con el daemon de
    resultados; en tandas chicas cada intento dura un instante y encuentra hueco.
    """
    import time
    puestas = 0
    for k in range(0, len(filas), tam):
        tanda = filas[k:k + tam]
        for intento in range(intentos):
            try:
                conn = sqlite3.connect(core.DB_PATH, timeout=30)
                conn.executemany(INSERT_TICKET, tanda)
                conn.commit()
                conn.close()
                puestas += len(tanda)
                break
            except sqlite3.OperationalError:
                try:
                    conn.close()
                except Exception:
                    pass
                time.sleep(min(0.25 * (intento + 1), 3))
        else:
            return None
    return puestas


def cargar(por_cliente=14, dias=10):
    """Reparte tickets de los últimos `dias` días entre los clientes de prueba."""
    random.seed(20260808)          # misma semilla = mismos números en cada corrida
    _asegurar_vendedores_por_admin()
    _asegurar_cartera()
    _normalizar_porcentajes()
    # La posición de cada cliente dentro de su Admin decide qué tramo de reparto
    # le toca (66,66% o 50%, y 15% pasado el tope), así que si quedó desfasada de
    # una carga vieja los números salen mal. Se renumera antes de calcular nada.
    for _a in core.listar_admins():
        core.renumerar_clientes_admin(_a["id"])
    clientes = clientes_de_prueba()
    if not clientes:
        print("No hay clientes de prueba. Créalos primero desde Superadmin.")
        return

    # Se LEE todo primero y se ESCRIBE de una sola vez. Mezclar lecturas dentro
    # del bucle de escritura hacía que, con el programa abierto usando la base, la
    # carga se topara con "database is locked" a mitad — y quedaban los tickets
    # viejos borrados y los nuevos sin crear.
    locales_de = {cli["id"]: core.listar_locales(cli["id"]) for cli in clientes}

    filas = []
    for i, cli in enumerate(clientes):
        cid = cli["id"]
        locales = locales_de.get(cid) or []
        # A cada cliente se le da un volumen distinto para que las listas se
        # ordenen de forma visible y no queden todos con el mismo número.
        escala = 1 + (i % 5) * 0.6
        for n in range(por_cliente):
            fecha = datetime.now() - timedelta(days=random.randint(0, dias),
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

    # El daemon de resultados escribe en la base todo el tiempo, así que el
    # momento exacto en que se pueda escribir no depende de nosotros. En vez de
    # rendirse al primer choque: tandas CORTAS (cada una es una transacción breve
    # que estorba poco) y reintentos con espera creciente.
    creados = _insertar_por_tandas(filas)
    if creados is None:
        print()
        print("=" * 62)
        print("  No se pudo escribir: la base sigue ocupada.")
        print("  Vuelve a intentarlo en un momento.")
        print("=" * 62)
        return

    conn.commit()
    conn.close()
    print(f"Borrados {n_t} tickets y {n_p} pagos de prueba.")


def _asegurar_vendedores_por_admin(minimo=2):
    """Que cada Admin tenga al menos `minimo` vendedores.

    Con uno solo no se nota si una pantalla mezcla carteras: hacen falta dos para
    ver que cada vendedor muestra lo suyo y nada más.
    """
    creados = 0
    for a in core.listar_admins():
        faltan = minimo - len(core.vendedores_de_admin(a["id"]))
        for i in range(max(0, faltan)):
            nom = (a.get("nombre") or a["usuario"]).replace("PRUEBA ", "")
            usuario = f"vend{a['id']}x{i}"
            # El admin se pasa a `crear_vendedor`, NO con actualizar_vendedor:
            # esa función solo acepta datos personales y descarta admin_id en
            # silencio, así que el vendedor quedaba creado pero sin Admin.
            vid = core.crear_vendedor(usuario, "1234", f"PRUEBA Vend {i+2} de {nom}",
                                      apellido="Prueba", pais="Colombia",
                                      admin_id=a["id"])
            if not vid:
                continue
            creados += 1
    if creados:
        print(f"Creados {creados} vendedores para que cada Admin tenga al menos {minimo}.")


def _asegurar_cartera():
    """Que NINGÚN vendedor ni admin quede sin clientes.

    Un vendedor sin cartera hace que todas sus pantallas salgan en cero, y así no
    hay forma de ver si funcionan. A cada uno que esté vacío se le crea un cliente
    de prueba, con su local, para que todos los perfiles tengan algo que mostrar.
    """
    creados = 0
    for v in core.listar_vendedores():
        es_admin = (v.get("tipo") or "") == "admin"
        # Un Admin no es vendedor de sí mismo: sus clientes propios van SIN
        # vendedor y colgando de él. Si se le pusiera como su propio vendedor,
        # el cliente contaría en el cupo de "traídos por vendedor" (50%) en vez
        # del de directos (66,66%) y el reparto saldría mal.
        ya_tiene = (core.clientes_visibles("admin", v["id"]) if es_admin
                    else core.clientes_de_vendedor(v["id"]))
        if ya_tiene:
            continue
        nom = (v.get("nombre") or v["usuario"]).strip()
        margen = 0.0 if es_admin else (0.15, 0.20, 0.25)[creados % 3]
        cid = core.crear_cliente(
            f"prb{v['id']}", "1234", f"PRUEBA Cliente de {nom}",
            core.pct_total_desde_margen(margen),
            nombre="Cliente", apellido="De Prueba", pais="Colombia",
            num_locales=1, num_cajas=2,
            vendedor_id=(0 if es_admin else v["id"]),
            dia_cobro=creados % 7)
        if cid is None:                      # ya existía de una corrida anterior
            continue
        core.crear_local(cid, "Local Principal", 2)
        admin_destino = v["id"] if es_admin else v.get("admin_id")
        if admin_destino:
            core.asignar_cliente_a_admin(cid, admin_destino)
        creados += 1
    if creados:
        print(f"Creados {creados} clientes para vendedores que estaban sin cartera.")


def _normalizar_porcentajes():
    """Los clientes de prueba estaban al 7%, que no se parece en nada al negocio
    real. Se los deja en la comisión fija más un margen pequeño del vendedor, que
    es como funciona de verdad — si no, los números de prueba enseñan algo falso."""
    fijo = core.pct_stabletrack()
    for i, cli in enumerate(clientes_de_prueba()):
        margen = 0.0 if not cli.get("vendedor_id") else (0.15, 0.20, 0.25)[i % 3]
        objetivo = round(fijo + margen, 4)
        if abs(float(cli.get("porcentaje", 0) or 0) - objetivo) > 0.0001:
            core.actualizar_cliente(cli["id"], porcentaje=objetivo)


def resumen():
    """Muestra cómo quedó cada nivel, para comprobar a simple vista."""
    print()
    print(f"{'CLIENTE':<28}{'PAGA':>7}{'APOSTADO':>14}{'GENERA':>12}{'DEBE':>12}  ENCARGADO")
    for c in core.listar_clientes():
        d = core.desglose_cliente(c["id"], c)
        _t, _i, quien = core.encargado_de_cliente(c["id"], c)
        print(f"{d['nombre'][:28]:<28}{d['pct_total']:>6.2f}%"
              f"{core.formato_monto(d['apostado']):>14}"
              f"{core.formato_monto(d['generado']):>12}"
              f"{core.formato_monto(d['debe']):>12}  {quien}")
    print()
    for a in core.listar_admins():
        ca = core.cuenta_admin(a["id"])
        print(f"ADMIN {a.get('nombre'):<24} clientes={ca['clientes']:<3} "
              f"gana={core.formato_monto(ca['para_admin']):>12}  "
              f"debe al superadmin={core.formato_monto(ca['debe_entregar'])}")
    cs = core.cuenta_de("superadmin")
    print(f"\nSUPERADMIN  gana {core.formato_monto(cs['gano'])} · "
          f"por cobrar {core.formato_monto(cs['por_cobrar'])}")


if __name__ == "__main__":
    core.init_db()
    if "--limpiar" in sys.argv:
        limpiar()
    else:
        limpiar()          # se parte de cero para no acumular en cada corrida
        cargar()
        resumen()
