"""
Verifica estado actual de CD en DB y lleva las horas al valor correcto.
Correcto: CD horas en DB deben ser EDT-1h (COT).
El valor original de HRN (EDT) queda registrado abajo para verificar.
"""
import sqlite3, sys
from datetime import datetime, timedelta
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from config import DB_NAME

TRACKS = {"CD", "KEE", "KD", "TRI", "HOL", "HOO", "IND"}
conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row
hoy = datetime.now().strftime("%Y-%m-%d")

print("Estado actual en DB:")
rows = conn.execute("""
    SELECT c.id, c.hora, h.codigo FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo=h.id
    WHERE c.fecha=? AND h.codigo IN ('CD','KEE','KD','TRI','HOL','HOO','IND')
    ORDER BY h.codigo, c.id
""", (hoy,)).fetchall()
for r in rows:
    print(f"  {r['codigo']} id={r['id']} hora={r['hora']}")

print("\n¿Cuantas horas hay que sumar para llegar al valor correcto?")
print("Ejemplo: CD C1 original HRN=12:45 EDT, correcto COT=11:45")
print("Si DB tiene 10:45 → necesita +1h")
print("Si DB tiene 11:45 → ya esta correcto")
print("Si DB tiene 12:45 → necesita -1h")

conn.close()
