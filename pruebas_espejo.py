# -*- coding: utf-8 -*-
"""El espejo no puede tirar un ticket nuevo que reusa el codigo de uno borrado.

Reproduce lo que paso en el equipo de Danny el 29 oct 2026: 14 tickets en Azure
y 0 en el espejo, con el cursor al dia.
"""
import importlib.util as iu
import os
import shutil
import sqlite3
import sys
import tempfile

APP = r"C:\Users\valen05\Desktop\stabletrack\StableTrackPro.py"
sys.path.insert(0, os.path.dirname(APP))
spec = iu.spec_from_file_location("STP", APP)
core = iu.module_from_spec(spec)
spec.loader.exec_module(core)

base = tempfile.mkdtemp(prefix="esp_")
core.DB_PATH = os.path.join(base, "stabletrack_servidor.db")
core.ESPEJO_PATH = core.DB_PATH
core.init_db()

mal = 0


def ver(que, ok, detalle=""):
    global mal
    print(("  BIEN  " if ok else "  MAL   ") + que + (("  -> " + detalle) if detalle else ""),
          flush=True)
    if not ok:
        mal += 1


def tickets_en_el_espejo():
    c = sqlite3.connect(core.DB_PATH)
    try:
        return [(r[0], r[1], r[2]) for r in c.execute(
            "SELECT cliente_id, codigo, cambio FROM tickets ORDER BY cambio")]
    finally:
        c.close()


def un_ticket(cliente_id, codigo, cambio, monto):
    return {"cliente_id": cliente_id, "codigo": codigo, "cambio": cambio,
            "monto": monto, "fecha": "2026-10-29 00:31", "local_id": 5,
            "anulado": 0, "cobrado": 0}


# ══ EL CASO DE DANNY ════════════════════════════════════════════════════
# Una sola tanda con las bajas VIEJAS (cambio 74-77) y las altas NUEVAS
# (78-82) que reusan los mismos codigos. Es exactamente lo que devolvio
# /api/escritorio/espejo en su equipo.
tanda = {
    "ok": True,
    "tablas": {},
    "tickets": [un_ticket(4, "CAJ001-0002", 78, 20000),
                un_ticket(4, "CAJ001-0003", 79, 300000),
                un_ticket(4, "CAJ001-0004", 82, 20000)],
    "borrados": [{"cliente_id": 4, "codigo": "CAJ001-0002", "cambio": 75},
                 {"cliente_id": 4, "codigo": "CAJ001-0003", "cambio": 76},
                 {"cliente_id": 4, "codigo": "CAJ001-0004", "cambio": 77}],
    "hasta": 82, "mas": False,
}
cursor = core._aplicar_espejo(tanda)
hay = tickets_en_el_espejo()
ver("los 3 tickets nuevos SOBREVIVEN a las bajas viejas (%d de 3)" % len(hay),
    len(hay) == 3, repr(hay))
ver("y el cursor avanza igual (%s)" % cursor, cursor == 82)
c = sqlite3.connect(core.DB_PATH)
vendido = c.execute("SELECT COALESCE(SUM(monto),0) FROM tickets").fetchone()[0]
c.close()
ver("lo vendido deja de ser 0 (%s)" % vendido, vendido == 340000)

# ══ Y UNA BAJA DE VERDAD SIGUE BORRANDO ═════════════════════════════════
# Si la baja es POSTERIOR al alta, tiene que matarla: anular un ticket tiene
# que llegar al panel.
core._aplicar_espejo({"ok": True, "tablas": {}, "tickets": [],
                      "borrados": [{"cliente_id": 4, "codigo": "CAJ001-0003",
                                    "cambio": 95}],
                      "hasta": 95, "mas": False})
hay = tickets_en_el_espejo()
ver("una baja POSTERIOR si borra su ticket (quedan %d de 3)" % len(hay),
    len(hay) == 2 and all(cod != "CAJ001-0003" for _, cod, _ in hay), repr(hay))

# ══ SIN EL DATO `cambio`, SE BORRA COMO ANTES ═══════════════════════════
# Un servidor viejo no manda `cambio`. Ahi no hay con que decidir y lo
# correcto es obedecer la baja.
core._aplicar_espejo({"ok": True, "tablas": {}, "tickets": [],
                      "borrados": [{"cliente_id": 4, "codigo": "CAJ001-0004"}],
                      "hasta": 96, "mas": False})
hay = tickets_en_el_espejo()
ver("sin `cambio` la baja se obedece (quedan %d de 2)" % len(hay),
    len(hay) == 1 and hay[0][1] == "CAJ001-0002", repr(hay))

# ══ EL ESPEJO VIEJO SE REHACE SOLO ══════════════════════════════════════
# Un espejo hecho con la logica vieja quedo vacio CON EL CURSOR AL DIA. Al
# cambiar la version dentro de «quien», se vacia y se vuelve a bajar entero.
core._SESION_CENTRAL.rol = "superadmin"
core._SESION_CENTRAL.cliente_id = None
core._SESION_CENTRAL.admin_id = None
c = sqlite3.connect(core.DB_PATH)
c.execute("CREATE TABLE IF NOT EXISTS espejo_estado (clave TEXT PRIMARY KEY, valor TEXT)")
c.execute("INSERT OR REPLACE INTO espejo_estado VALUES ('quien', 'superadmin::')")
c.execute("INSERT OR REPLACE INTO espejo_estado VALUES ('cambio', '94')")
c.commit()
c.close()
core._espejo_de_quien()
c = sqlite3.connect(core.DB_PATH)
quedo = dict(c.execute("SELECT clave, valor FROM espejo_estado").fetchall())
n = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
c.close()
ver("el espejo de la logica VIEJA se vacia (cursor %r)" % quedo.get("cambio"),
    quedo.get("cambio") is None and n == 0, repr(quedo))
ver("y queda marcado con la version nueva (%r)" % quedo.get("quien"),
    str(quedo.get("quien") or "").startswith("v2|"))

# ══ Y EL DE LA VERSION NUEVA NO SE TOCA ═════════════════════════════════
core._aplicar_espejo({"ok": True, "tablas": {},
                      "tickets": [un_ticket(4, "CAJ001-0009", 99, 50000)],
                      "borrados": [], "hasta": 99, "mas": False})
core._espejo_de_quien()
c = sqlite3.connect(core.DB_PATH)
n = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
cur = c.execute("SELECT valor FROM espejo_estado WHERE clave='cambio'").fetchone()
c.close()
ver("un espejo ya al dia NO se vacia otra vez (%d ticket, cursor %s)"
    % (n, cur[0] if cur else None), n == 1 and cur and cur[0] == "99")

shutil.rmtree(base, ignore_errors=True)
print("\n%s" % ("TODO BIEN" if not mal else "%d FALLARON" % mal))
sys.exit(1 if mal else 0)
