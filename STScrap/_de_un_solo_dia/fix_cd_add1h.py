import sqlite3, sys
from datetime import datetime, timedelta
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from config import DB_NAME

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row
hoy = datetime.now().strftime("%Y-%m-%d")

rows = conn.execute("""
    SELECT c.id, c.hora, h.codigo FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo=h.id
    WHERE c.fecha=? AND h.codigo IN ('CD','KEE','KD','TRI','HOL','HOO','IND')
    ORDER BY h.codigo, c.id
""", (hoy,)).fetchall()

for r in rows:
    try:
        dt = datetime.strptime(f"{hoy} {r['hora']}", "%Y-%m-%d %H:%M")
        nueva = (dt + timedelta(hours=1)).strftime("%H:%M")
        conn.execute("UPDATE carreras SET hora=? WHERE id=?", (nueva, r["id"]))
        print(f"{r['codigo']} id={r['id']}: {r['hora']} -> {nueva}")
    except Exception as e:
        print(f"ERROR {r['codigo']} id={r['id']}: {e}")

conn.commit()
conn.close()
print("Listo.")
