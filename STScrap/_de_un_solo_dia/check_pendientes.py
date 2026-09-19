"""Diagnostico de tickets pendientes de dias pasados."""
import sqlite3, sys
sys.path.insert(0, '.')
from config import DB_NAME

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

rows = conn.execute("""
    SELECT t.id, t.codigo, t.fecha, t.resultado, t.hipodromo,
           t.carrera_nombre, t.carrera_id
    FROM tickets t
    WHERE t.anulado=0 AND t.cobrado=0
      AND (t.resultado IS NULL OR t.resultado='' OR t.resultado='pendiente')
      AND date(t.fecha) < date('now','localtime')
    ORDER BY t.fecha DESC
""").fetchall()

print(f"Tickets pendientes de dias pasados: {len(rows)}\n")
for r in rows:
    car_id = r['carrera_id']
    pago = None
    car_info = None
    if car_id:
        pago = conn.execute(
            "SELECT ganador_num, pago_win FROM pagos_carrera WHERE id_carrera=?",
            (car_id,)
        ).fetchone()
        car_info = conn.execute(
            "SELECT c.fecha, c.numero, h.codigo FROM carreras c JOIN hipodromos h ON h.id=c.id_hipodromo WHERE c.id=?",
            (car_id,)
        ).fetchone()
    print(f"  #{r['id']} {r['fecha'][:10]} {r['hipodromo']} {r['carrera_nombre']}")
    print(f"    car_id={car_id} | pago_en_db={dict(pago) if pago else 'NINGUNO'}")
    if car_info:
        print(f"    carrera: {car_info['codigo']} C{car_info['numero']} fecha={car_info['fecha']}")
    print()

print("=== COBERTURA pagos_carrera ===")
for fecha in ['2026-06-24','2026-06-23','2026-06-22']:
    n = conn.execute(
        "SELECT COUNT(*) FROM pagos_carrera pc JOIN carreras c ON c.id=pc.id_carrera WHERE c.fecha=?",
        (fecha,)
    ).fetchone()[0]
    total = conn.execute(
        "SELECT COUNT(*) FROM carreras WHERE fecha=?", (fecha,)
    ).fetchone()[0]
    print(f"  {fecha}: {n}/{total} carreras con resultado")

conn.close()
