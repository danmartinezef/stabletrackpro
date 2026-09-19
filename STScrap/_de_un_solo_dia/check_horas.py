import sqlite3, sys
sys.path.insert(0, '.')
from config import DB_NAME
from datetime import date
HOY = date.today().isoformat()
conn = sqlite3.connect(DB_NAME)
cols = conn.execute("PRAGMA table_info(carreras)").fetchall()
print("Columnas carreras:", [c[1] for c in cols])
rows = conn.execute(
    "SELECT h.codigo, c.numero, c.hora FROM carreras c JOIN hipodromos h ON h.id=c.id_hipodromo WHERE c.fecha=? AND h.codigo IN ('HAR','HOO','YON','SCI') ORDER BY h.codigo, c.numero",
    (HOY,)
).fetchall()
conn.close()
print()
prev = None
for cod, num, hora in rows:
    if cod != prev:
        print(f"\n{cod}:")
        prev = cod
    print(f"  C{num}: [{hora}]")
