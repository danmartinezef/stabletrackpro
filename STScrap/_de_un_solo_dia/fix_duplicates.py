import sqlite3
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')

def eliminar_hipodromo(codigo, razon):
    row = conn.execute("SELECT id FROM hipodromos WHERE codigo=?", (codigo,)).fetchone()
    if not row:
        print(f"  {codigo}: no existe en DB, omitiendo")
        return
    hip_id = row[0]
    car_ids = [r[0] for r in conn.execute("SELECT id FROM carreras WHERE id_hipodromo=?", (hip_id,)).fetchall()]
    if car_ids:
        ph = ",".join("?" * len(car_ids))
        conn.execute(f"DELETE FROM participantes WHERE id_carrera IN ({ph})", car_ids)
        conn.execute(f"DELETE FROM pagos_carrera WHERE id_carrera IN ({ph})", car_ids)
        conn.execute("DELETE FROM carreras WHERE id_hipodromo=?", (hip_id,))
    conn.execute("DELETE FROM hipodromos WHERE id=?", (hip_id,))
    print(f"  Eliminado {codigo} (id={hip_id}): {len(car_ids)} carreras  — {razon}")

print("=== Eliminando duplicados ===")
# Parx Racing: PHA es el código antiguo (Philadelphia Park), PRX es el actual
eliminar_hipodromo("PHA", "código antiguo de Parx Racing (Philadelphia Park), el correcto es PRX")
# Sunray Park: SUNR es duplicado de SDY
eliminar_hipodromo("SUNR", "duplicado de SDY (Sunray Park)")

conn.commit()
conn.close()
print("Listo.")
