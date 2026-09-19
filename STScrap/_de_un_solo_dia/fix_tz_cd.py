"""
Corrige horas de Churchill Downs (y otros tracks KY/OH/IN) en la DB.
Fueron scrapeados con America/Chicago (CDT=UTC-5=COT, sin conversión),
pero son America/New_York (EDT=UTC-4), así que deben restar 1 hora.
"""
import sqlite3
import sys
from datetime import datetime, timedelta

sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from config import DB_NAME

# Tracks afectados: Eastern time que se guardaron como Central (sin -1h)
TRACKS_AFECTADOS = {"CD", "KEE", "KD", "TRI", "HOL", "HOO", "IND"}

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

hoy = datetime.now().strftime("%Y-%m-%d")

rows = conn.execute("""
    SELECT c.id, c.hora, h.codigo
    FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo = h.id
    WHERE c.fecha = ?
""", (hoy,)).fetchall()

actualizados = 0
for row in rows:
    if row["codigo"] not in TRACKS_AFECTADOS:
        continue
    hora_str = row["hora"]
    if not hora_str:
        continue
    try:
        dt = datetime.strptime(f"{hoy} {hora_str}", "%Y-%m-%d %H:%M")
        dt_corr = dt - timedelta(hours=1)
        nueva_hora = dt_corr.strftime("%H:%M")
        conn.execute("UPDATE carreras SET hora=? WHERE id=?", (nueva_hora, row["id"]))
        print(f"  {row['codigo']} id={row['id']}: {hora_str} -> {nueva_hora}")
        actualizados += 1
    except Exception as e:
        print(f"  ERROR {row['codigo']} id={row['id']}: {e}")

conn.commit()
conn.close()
print(f"\nTotal corregidos: {actualizados} carreras para {hoy}")
