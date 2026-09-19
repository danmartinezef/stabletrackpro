"""
Suma 1 hora a Churchill Downs (y tracks KY/OH/IN) para deshacer la doble resta.
Primera corrida habia restado 1h correctamente pero el script corrio dos veces.
"""
import sqlite3
import sys
from datetime import datetime, timedelta

sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from config import DB_NAME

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
        dt_corr = dt + timedelta(hours=1)
        nueva_hora = dt_corr.strftime("%H:%M")
        conn.execute("UPDATE carreras SET hora=? WHERE id=?", (nueva_hora, row["id"]))
        actualizados += 1
        print(f"  {row['codigo']} id={row['id']}: {hora_str} -> {nueva_hora}")
    except Exception as e:
        print(f"  ERROR {row['codigo']} id={row['id']}: {e}")

conn.commit()
conn.close()
print(f"Total revertidos: {actualizados} carreras para {hoy}")
print("Ahora corriendo fix correcto (-1h)...")

# Ahora aplicar el -1h correcto (una sola vez)
conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

rows = conn.execute("""
    SELECT c.id, c.hora, h.codigo
    FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo = h.id
    WHERE c.fecha = ?
""", (hoy,)).fetchall()

corregidos = 0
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
        corregidos += 1
        print(f"  {row['codigo']} id={row['id']}: {hora_str} -> {nueva_hora}")
    except Exception as e:
        print(f"  ERROR {row['codigo']} id={row['id']}: {e}")

conn.commit()
conn.close()
print(f"Total corregidos: {corregidos} carreras para {hoy}")
