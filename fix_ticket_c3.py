import sqlite3, sys
sys.path.insert(0, 'stabletrack_scraper')
from config import DB_NAME
from micro_pulso import _actualizar_tickets

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

row = conn.execute("""
    SELECT pc.*, c.id as cid, c.numero, h.codigo
    FROM pagos_carrera pc
    JOIN carreras c ON pc.id_carrera = c.id
    JOIN hipodromos h ON c.id_hipodromo = h.id
    WHERE h.codigo = 'LRL' AND c.numero = 3 AND c.fecha = '2026-06-19'
""").fetchone()

if not row:
    print("No hay pagos_carrera para LRL c3")
    sys.exit(1)

print("pagos_carrera: id_carrera={} ganador_num={} pago_win={}".format(
    row["id_carrera"], row["ganador_num"], row["pago_win"]))

res = dict(row)

n = _actualizar_tickets(conn, row["id_carrera"], res, "LRL", 3)
print("Tickets actualizados:", n)

t = conn.execute("SELECT codigo, resultado, premio FROM tickets WHERE codigo='CAJ001-0055'").fetchone()
if t:
    print("Ticket CAJ001-0055: resultado={} premio={}".format(t["resultado"], t["premio"]))
conn.close()
