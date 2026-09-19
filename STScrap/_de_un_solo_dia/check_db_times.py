import sqlite3, sys
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from config import DB_NAME
conn = sqlite3.connect(DB_NAME)
hoy = "2026-06-19"
rows = conn.execute(
    "SELECT h.codigo, c.numero, c.hora FROM carreras c "
    "JOIN hipodromos h ON c.id_hipodromo=h.id "
    "WHERE c.fecha=? ORDER BY h.codigo, c.numero",
    (hoy,)
).fetchall()
for r in rows:
    print(r[0].ljust(6) + "C" + str(r[1]).rjust(2) + " " + str(r[2]))
conn.close()
