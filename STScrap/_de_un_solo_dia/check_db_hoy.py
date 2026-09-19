import sqlite3, sys
sys.path.insert(0, '.')
from config import DB_NAME
from datetime import date

HOY = date.today().isoformat()
conn = sqlite3.connect(DB_NAME)
rows = conn.execute("""
    SELECT h.codigo, h.nombre, COUNT(c.id) as carreras
    FROM hipodromos h JOIN carreras c ON c.id_hipodromo=h.id
    WHERE c.fecha=?
    GROUP BY h.id ORDER BY MIN(c.hora)
""", (HOY,)).fetchall()
print(f"{len(rows)} tracks en DB hoy ({HOY}):")
for r in rows:
    print(f"  {r[0]:6} {r[1]:30} {r[2]} carreras")
conn.close()
