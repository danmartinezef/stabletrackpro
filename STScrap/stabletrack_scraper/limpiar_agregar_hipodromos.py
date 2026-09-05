"""
Limpia tracks cerrados y agrega tracks faltantes (Canadá + Oaklawn).
"""
import sqlite3, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from config import DB_NAME

CERRADOS = ["ARL", "HOL", "BEU", "HAZ", "STP", "GG"]

NUEVOS = [
    # (codigo, nombre, pais)
    ("OP",  "Oaklawn Park",           "USA"),
    ("FE",  "Fort Erie",              "CA"),
    ("HAS", "Hastings Racecourse",    "CA"),
    ("ASD", "Assiniboia Downs",       "CA"),
    ("CML", "Century Mile",           "CA"),
    ("MOH", "Mohawk Park",            "CA"),
]

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

print("=== Eliminando tracks cerrados ===")
for cod in CERRADOS:
    hip = conn.execute("SELECT id, nombre FROM hipodromos WHERE codigo=?", (cod,)).fetchone()
    if not hip:
        print(f"  {cod}: no encontrado, skip")
        continue
    conn.execute("DELETE FROM participantes WHERE id_carrera IN (SELECT id FROM carreras WHERE id_hipodromo=?)", (hip["id"],))
    conn.execute("DELETE FROM mercados WHERE id_carrera IN (SELECT id FROM carreras WHERE id_hipodromo=?)", (hip["id"],))
    conn.execute("DELETE FROM pagos_carrera WHERE id_carrera IN (SELECT id FROM carreras WHERE id_hipodromo=?)", (hip["id"],))
    conn.execute("DELETE FROM carreras WHERE id_hipodromo=?", (hip["id"],))
    conn.execute("DELETE FROM hipodromos WHERE id=?", (hip["id"],))
    conn.commit()
    print(f"  {cod} ({hip['nombre']}): eliminado")

print("\n=== Agregando tracks nuevos ===")
for cod, nombre, pais in NUEVOS:
    existe = conn.execute("SELECT id FROM hipodromos WHERE codigo=?", (cod,)).fetchone()
    if existe:
        print(f"  {cod} ({nombre}): ya existe, skip")
        continue
    conn.execute(
        "INSERT INTO hipodromos (codigo, nombre, pais) VALUES (?,?,?)",
        (cod, nombre, pais)
    )
    conn.commit()
    print(f"  {cod} ({nombre}): agregado")

total = conn.execute("SELECT COUNT(*) FROM hipodromos").fetchone()[0]
conn.close()
print(f"\nTotal hipodromos en DB: {total}")
