import sqlite3, json
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')
conn.row_factory = sqlite3.Row

tickets = conn.execute("""
    SELECT t.codigo, t.hipodromo, t.carrera_nombre, t.tipo, t.caballos,
           t.monto, t.resultado, t.premio, t.carrera_id,
           pc.ganador_num, pc.pago_win,
           c.id as cid, c.numero as cnum, c.fecha as cfecha,
           h.codigo as hcod
    FROM tickets t
    LEFT JOIN carreras c ON t.carrera_id = c.id
    LEFT JOIN hipodromos h ON c.id_hipodromo = h.id
    LEFT JOIN pagos_carrera pc ON c.id = pc.id_carrera
    WHERE t.anulado = 0
    ORDER BY t.id
""").fetchall()

print(f"Total tickets: {len(tickets)}\n")
print(f"{'Codigo':<15} {'Hipodromo':<15} {'Carrera':<20} {'Tipo':<10} {'Resultado':<12} {'Premio':>8}  {'carrera_id':>10}  {'pagos?':>6}  {'carrera en DB?':>14}")
print("-"*120)
for t in tickets:
    tiene_pago = "SI" if t["ganador_num"] else "NO"
    carrera_ok = "SI" if t["cid"] else "NO"
    print(f"{t['codigo']:<15} {t['hipodromo']:<15} {t['carrera_nombre']:<20} {t['tipo']:<10} {t['resultado'] or 'pendiente':<12} {t['premio'] or 0:>8}  {t['carrera_id']:>10}  {tiene_pago:>6}  {carrera_ok:>14}")

print("\n--- Tickets SIN resultado y con carrera ya finalizada ---")
pendientes = [t for t in tickets if t['resultado'] not in ('ganador','perdedor')]
print(f"Pendientes totales: {len(pendientes)}")
for t in pendientes:
    tiene_pago = "SI" if t["ganador_num"] else "NO"
    carrera_ok = "SI" if t["cid"] else "NO"
    print(f"  {t['codigo']}: {t['hipodromo']} {t['carrera_nombre']} | pagos_carrera={tiene_pago} | carrera en DB={carrera_ok} | carrera_id={t['carrera_id']}")
