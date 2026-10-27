"""Auditoría de sincronía: ¿lo que cambio en una versión se ve en la otra?

Las dos versiones son el MISMO programa con distinto diseño: comparten la base y
las funciones del núcleo. Esta prueba lo verifica de la única forma que sirve —
cambiando algo por un lado y leyéndolo por el otro.

Cada caso hace lo mismo:
    1. escribe por la versión A
    2. lee por la versión B
    3. deshace el cambio

Trabaja sobre una COPIA de la base, así que no toca nada real.

Uso:  python auditoria_sincronia.py
"""

import os
import shutil
import sys
import tempfile

# LA CONSOLA DE WINDOWS VIENE EN cp1252 Y NO SABE ESCRIBIR UNA FLECHA.
#
# El informe final revienta con UnicodeEncodeError en la fila del pago, que trae
# un "→". Y como revienta A MITAD de la tabla, las filas que van despues NO SE
# IMPRIMEN NUNCA: "Cambiar el margen del vendedor" y "Crear un cliente" llevaban
# sin verse quien sabe cuanto. Una auditoria que se calla justo las ultimas
# pruebas es peor que no tenerla.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "mobile"))

import StableTrackPro as core  # noqa: E402

# Se trabaja sobre una copia: una auditoría no debe poder dañar datos reales.
_COPIA = os.path.join(tempfile.gettempdir(), "st_auditoria_sincronia.db")
shutil.copy(core.DB_PATH, _COPIA)
core.DB_PATH = _COPIA

# LA CLAVE DEL SUPERADMIN NO ESTA EN LA BASE.
#
# Vive en un archivo de banderas aparte, y en DOS copias: una en %APPDATA% y otra
# al lado del programa. Copiar la base, entonces, no la protege de nada: hasta hoy
# esta prueba cambiaba la clave DE VERDAD y al terminar la "devolvia" a "1234",
# que es un valor que se invento la prueba. O sea que cada vez que alguien corria
# la auditoria, la clave del superadmin del equipo quedaba en 1234 — y quedo.
# Encontrado el 18 sep 2026.
#
# Desviadas las dos, la prueba escribe en su propia carpeta y la clave real ni se
# lee ni se toca.
_FLAGS = os.path.join(tempfile.gettempdir(), "st_sincronia_flags")
os.makedirs(_FLAGS, exist_ok=True)
core._SUPERADMIN_FLAGS = os.path.join(_FLAGS, "flags.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_FLAGS, "flags_espejo.json")
# La clave de partida la pone la prueba en SU archivo, en vez de dar por hecha
# la de nadie.
CLAVE_BASE = "clave_de_la_prueba_0001"
core._set_superadmin_password(CLAVE_BASE)

import server as srv  # noqa: E402
srv.core.DB_PATH = _COPIA

from fastapi.testclient import TestClient  # noqa: E402

CL = TestClient(srv.app)
RESULTADOS = []


def _tok(datos):
    return {"Authorization": "Bearer " + srv._crear_token(datos)}


def caso(nombre, escribe_en, lee_en, fn):
    """Corre un caso y anota si el cambio cruzó de una versión a la otra."""
    try:
        ok, detalle = fn()
    except Exception as e:
        ok, detalle = False, f"{type(e).__name__}: {e}"
    RESULTADOS.append((ok, nombre, escribe_en, lee_en, detalle))


def main():
    core.init_db()
    sa = _tok({"sub": "SUPERADMIN", "rol": "superadmin"})
    cid = next(c["id"] for c in core.listar_clientes())
    vend = next((v for v in core.listar_vendedores()
                 if (v.get("tipo") or "") != "admin"), None)

    # ── La contraseña del superadmin ─────────────────────────────────────────
    def clave_movil_a_pc():
        anterior = CLAVE_BASE
        r = CL.post("/api/superadmin/clave",
                    json={"actual": anterior, "nueva": "prueba9876"}, headers=sa)
        if r.status_code != 200:
            return False, f"el móvil no dejó cambiarla ({r.status_code})"
        vale = core._verificar_password_superadmin("prueba9876")
        vieja = core._verificar_password_superadmin(anterior)
        CL.post("/api/superadmin/clave",
                json={"actual": "prueba9876", "nueva": anterior}, headers=_tok(
                    {"sub": "SUPERADMIN", "rol": "superadmin"}))
        return (vale and not vieja), ("la computadora acepta la nueva y rechaza la vieja"
                                      if vale and not vieja else
                                      f"nueva={vale} vieja_sigue={vieja}")

    def clave_pc_a_movil():
        core._set_superadmin_password("otra4321")
        r = CL.post("/api/auth/login",
                    json={"usuario": "SUPERADMIN", "password": "otra4321"})
        viejo = CL.post("/api/auth/login",
                        json={"usuario": "SUPERADMIN", "password": CLAVE_BASE})
        core._set_superadmin_password(CLAVE_BASE)
        return (r.status_code == 200 and viejo.status_code != 200), \
               f"nueva={r.status_code} vieja={viejo.status_code}"

    caso("Cambiar la clave del superadmin", "teléfono", "computadora", clave_movil_a_pc)
    caso("Cambiar la clave del superadmin", "computadora", "teléfono", clave_pc_a_movil)

    # ── Datos de un cliente ──────────────────────────────────────────────────
    #
    # DESDE EL TELEFONO NO SE EDITA UN CLIENTE, Y ESO ES LO CORRECTO.
    #
    # Esta prueba comprobaba que editarlo desde el telefono se viera en la
    # computadora. Pero el 16 ago 2026 Danny pidio lo contrario —"para crear un
    # nuevo cliente u otra cosa todo tiene que ser por la version de escritorio"—
    # y `PUT /api/superadmin/clientes/{id}` entro en SOLO_DESDE_LA_COMPUTADORA.
    #
    # La prueba no se actualizo, y como tampoco miraba el codigo de respuesta,
    # llevaba desde entonces acusando al programa de no sincronizar cuando lo que
    # pasaba es que la regla funcionaba. Eso es peor que un fallo: una auditoria
    # que acusa en falso se aprende a ignorar. Ahora comprueba lo que debe.
    def cliente_movil_a_pc():
        antes = next(x for x in core.listar_clientes() if x["id"] == cid)
        r = CL.put(f"/api/superadmin/clientes/{cid}",
                   json={"contacto": "SINCRO-111", "dia_cobro": 3}, headers=sa)
        c = next(x for x in core.listar_clientes() if x["id"] == cid)
        sin_tocar = (c.get("contacto") == antes.get("contacto")
                     and c.get("dia_cobro") == antes.get("dia_cobro"))
        return (r.status_code == 403 and sin_tocar), \
               f"responde {r.status_code} y no cambio nada" if sin_tocar \
               else f"responde {r.status_code} pero CAMBIO el cliente"

    def cliente_pc_a_movil():
        core.actualizar_cliente(cid, contacto="SINCRO-222", dia_cobro=5)
        j = CL.get(f"/api/superadmin/clientes/{cid}", headers=sa).json()
        return (j.get("contacto") == "SINCRO-222" and j.get("dia_cobro") == 5), \
               f"contacto={j.get('contacto')} dia={j.get('dia_cobro')}"

    caso("Editar un cliente: el teléfono NO puede", "teléfono", "—", cliente_movil_a_pc)
    caso("Editar los datos de un cliente", "computadora", "teléfono", cliente_pc_a_movil)

    # ── Un pago ──────────────────────────────────────────────────────────────
    def pago_movil_a_pc():
        # SE MIRA QUE EL PAGO LLEGUE, NO QUE LA DEUDA BAJE.
        #
        # Esto exigia que la deuda bajara 100 al pagar 100. Con el cliente en
        # deuda 0 —que es lo normal en una base recien copiada— no hay nada que
        # bajar: el pago se registra igual y la deuda se queda en 0, porque nadie
        # puede deber menos que nada. La prueba fallaba por eso, no porque algo
        # estuviera roto, y encima nunca se veia: el informe reventaba justo en
        # esta fila, por la flecha del texto.
        #
        # Lo que esta prueba tiene que comprobar es SINCRONIA: que un pago hecho
        # desde el telefono lo vea la computadora. Eso vale con deuda o sin ella.
        antes_n = len(core.listar_pagos(cid))
        antes_deuda = core.calcular_deuda_cliente(cid)
        CL.post(f"/api/superadmin/clientes/{cid}/pago",
                json={"monto": 100, "medio_pago": "Prueba", "fecha": ""}, headers=sa)
        despues = core.listar_pagos(cid)
        despues_deuda = core.calcular_deuda_cliente(cid)
        llego = len(despues) > antes_n
        # Y si HABIA deuda, ademas tiene que haber bajado lo que se pago (o
        # haberse quedado en cero, si se pago de mas).
        baja_ok = True
        if antes_deuda > 0:
            esperado = max(0.0, antes_deuda - 100)
            baja_ok = abs(despues_deuda - esperado) < 1
        return (llego and baja_ok), \
            (f"la computadora ve {len(despues)} pago(s); deuda {antes_deuda:.0f} -> "
             f"{despues_deuda:.0f}")

    def pago_pc_a_movil():
        core.registrar_pago(cid, 50, nota="[sincronia]", medio_pago="Prueba")
        j = CL.get("/api/superadmin/pagos?buscar=Prueba", headers=sa).json()
        return len(j) >= 2, f"el teléfono ve {len(j)} pagos"

    caso("Registrar un pago de un cliente", "teléfono", "computadora", pago_movil_a_pc)
    caso("Registrar un pago de un cliente", "computadora", "teléfono", pago_pc_a_movil)

    # ── Habilitar / inhabilitar ──────────────────────────────────────────────
    def estado_movil_a_pc():
        # Sin clave el servidor no inhabilita (como en la computadora); con ella si.
        sin = CL.post(f"/api/superadmin/clientes/{cid}/habilitado",
                      json={"habilitado": False}, headers=sa)
        if sin.status_code != 400:
            return False, "inhabilito SIN pedir la clave (HTTP %s)" % sin.status_code
        CL.post(f"/api/superadmin/clientes/{cid}/habilitado",
                json={"habilitado": False, "password": CLAVE_BASE}, headers=sa)
        c = next(x for x in core.listar_clientes() if x["id"] == cid)
        core.set_cliente_habilitado(cid, True)
        return not c.get("habilitado", 1), f"habilitado={c.get('habilitado')}"

    def estado_pc_a_movil():
        core.set_cliente_habilitado(cid, False)
        j = CL.get(f"/api/superadmin/clientes/{cid}", headers=sa).json()
        core.set_cliente_habilitado(cid, True)
        return not j.get("habilitado"), f"habilitado={j.get('habilitado')}"

    caso("Inhabilitar un cliente", "teléfono", "computadora", estado_movil_a_pc)
    caso("Inhabilitar un cliente", "computadora", "teléfono", estado_pc_a_movil)

    # ── El margen del vendedor ───────────────────────────────────────────────
    if vend:
        cli_v = next((c for c in core.clientes_de_vendedor(vend["id"])), None)
        if cli_v:
            tv = _tok({"sub": vend["usuario"], "rol": "vendedor",
                       "vendedor_id": vend["id"]})

            def margen_movil_a_pc():
                CL.put(f"/api/vendedor/clientes/{cli_v['id']}",
                       json={"margen": 0.33}, headers=tv)
                d = core.desglose_cliente(cli_v["id"])
                return abs(d["pct_vendedor"] - 0.33) < 0.01, \
                    f"total {d['pct_total']:.2f}% = {d['pct_stabletrack']:.2f}% + {d['pct_vendedor']:.2f}%"

            def margen_pc_a_movil():
                core.actualizar_cliente(cli_v["id"],
                                        porcentaje=core.pct_total_desde_margen(0.22))
                j = CL.get("/api/vendedor/clientes", headers=tv).json()
                fila = next((x for x in j if x["id"] == cli_v["id"]), {})
                return abs(fila.get("pct_vendedor", 0) - 0.22) < 0.01, \
                    f"el teléfono ve margen {fila.get('pct_vendedor')}%"

            caso("Cambiar el margen del vendedor", "teléfono", "computadora", margen_movil_a_pc)
            caso("Cambiar el margen del vendedor", "computadora", "teléfono", margen_pc_a_movil)

    # ── Crear un cliente ─────────────────────────────────────────────────────
    #
    # Igual que editar: `POST /api/superadmin/clientes` esta cerrado al telefono
    # desde el 16 ago 2026. Esta prueba esperaba un 200 y daba por fallo el 403,
    # que es la respuesta correcta. Ademas nunca se veia: el informe reventaba
    # dos filas antes, en la del pago.
    def crear_movil_a_pc():
        r = CL.post("/api/superadmin/clientes",
                    json={"usuario": "sincro_test", "password": "1234",
                          "nombre_negocio": "SINCRO Prueba", "dia_cobro": 2}, headers=sa)
        nuevo = next((c for c in core.listar_clientes()
                      if c["usuario"] == "sincro_test"), None)
        return (r.status_code == 403 and nuevo is None), \
               f"responde {r.status_code}" + (" pero LO CREO" if nuevo else " y no creo nada")

    caso("Crear un cliente: el teléfono NO puede", "teléfono", "—", crear_movil_a_pc)

    # ── Informe ──────────────────────────────────────────────────────────────
    print()
    print(f"{'QUÉ SE CAMBIA':<34}{'SE ESCRIBE EN':<14}{'SE LEE EN':<14}")
    print("-" * 78)
    fallos = 0
    for ok, nombre, a, b, det in RESULTADOS:
        marca = "OK  " if ok else "FALLA"
        if not ok:
            fallos += 1
        print(f"{nombre[:33]:<34}{a:<14}{b:<14}{marca}  {det}")
    print("-" * 78)
    print(f"{len(RESULTADOS)} pruebas · {fallos} fallaron")
    if not fallos:
        print("Todo lo que se cambia en una versión se ve en la otra.")
    return 1 if fallos else 0


if __name__ == "__main__":
    # DEVOLVER 1 SI ALGO FALLA. Antes `main()` no devolvia nada y el proceso
    # terminaba en 0 pasara lo que pasara — incluso reventando a mitad del
    # informe. Metida en cualquier comprobacion automatica, esta auditoria
    # pasaba mientras fallaba.
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
