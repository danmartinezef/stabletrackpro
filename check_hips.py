import sqlite3
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')
conn.row_factory = sqlite3.Row

print("=== Hipodromos con carreras HOY ===")
rows = conn.execute("""
    SELECT h.id, h.codigo, h.nombre, COUNT(c.id) as n
    FROM hipodromos h
    JOIN carreras c ON c.id_hipodromo = h.id
    WHERE c.fecha = date('now')
    GROUP BY h.id ORDER BY h.nombre
""").fetchall()
for r in rows:
    print(f"  id={r['id']} codigo={r['codigo']:<6} nombre={r['nombre']}  ({r['n']} carreras)")

print()
print("=== TODOS los hipodromos en tabla ===")
rows2 = conn.execute("SELECT id, codigo, nombre FROM hipodromos ORDER BY nombre").fetchall()
for r in rows2:
    print(f"  id={r['id']} codigo={r['codigo']:<6} nombre={r['nombre']}")
