import sqlite3
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')
conn.row_factory = sqlite3.Row

tickets = conn.execute("""
    SELECT t.codigo, t.hipodromo, t.carrera_nombre, t.resultado, t.carrera_id, t.fecha
    FROM tickets t
    WHERE t.anulado = 0 AND t.resultado NOT IN ('ganador','perdedor')
    ORDER BY t.id
""").fetchall()

print(f"Tickets pendientes: {len(tickets)}\n")
for t in tickets:
    print(f"  {t['codigo']:<15} {t['fecha'] or 'sin-fecha'}  {t['hipodromo']:<20} {t['carrera_nombre']:<30} carrera_id={t['carrera_id']}")
