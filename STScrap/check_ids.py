import sqlite3
conn = sqlite3.connect(r"C:\Users\ASUS\Desktop\stabletrack\stabletrack.db")
conn.row_factory = sqlite3.Row

# Ver carrera con id 90097
car = conn.execute("SELECT * FROM carreras WHERE id=90097").fetchone()
print("Carrera id=90097:", dict(car) if car else "NO EXISTE")

# Ver rango de IDs en carreras
mn, mx, cnt = conn.execute("SELECT MIN(id), MAX(id), COUNT(*) FROM carreras").fetchone()
print(f"\nCarreras: min_id={mn}, max_id={mx}, total={cnt}")

# Ver estructura de la tabla carreras
cols = conn.execute("PRAGMA table_info(carreras)").fetchall()
print("\nColumnas de carreras:")
for c in cols:
    print(f"  {c['name']} {c['type']}")

# Ver algunas carreras de LRL hoy
rows = conn.execute("""
    SELECT c.id, c.numero, c.hora, h.codigo FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo=h.id
    WHERE h.codigo='LRL' AND c.fecha='2026-06-19'
    ORDER BY c.numero
""").fetchall()
print("\nCarreras LRL hoy:")
for r in rows:
    print(f"  id={r['id']} C{r['numero']} {r['hora']}")

# Ver tickets recientes y sus carrera_ids
tickets = conn.execute("SELECT codigo, carrera_id, hipodromo FROM tickets ORDER BY id DESC LIMIT 5").fetchall()
print("\nUltimos tickets:")
for t in tickets:
    print(f"  {t['codigo']} carrera_id={t['carrera_id']} hip={t['hipodromo']}")
