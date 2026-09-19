import sqlite3
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')

# Eliminar carreras y participantes de PPO (id=78) y PM (id=79)
for hip_id in (78, 79):
    car_ids = [r[0] for r in conn.execute("SELECT id FROM carreras WHERE id_hipodromo=?", (hip_id,)).fetchall()]
    if car_ids:
        placeholders = ",".join("?" * len(car_ids))
        conn.execute(f"DELETE FROM participantes WHERE id_carrera IN ({placeholders})", car_ids)
        conn.execute(f"DELETE FROM pagos_carrera WHERE id_carrera IN ({placeholders})", car_ids)
        conn.execute(f"DELETE FROM carreras WHERE id_hipodromo=?", (hip_id,))
    conn.execute("DELETE FROM hipodromos WHERE id=?", (hip_id,))
    print(f"Eliminado hipodromo id={hip_id} y sus {len(car_ids)} carreras")

# Agregar Woodbine si no existe
exists = conn.execute("SELECT id FROM hipodromos WHERE codigo='WO'").fetchone()
if not exists:
    conn.execute("INSERT INTO hipodromos (codigo, nombre, pais) VALUES ('WO', 'Woodbine', 'CA')")
    print("Woodbine agregado a hipodromos")
else:
    print("Woodbine ya existe, id=", exists[0])

conn.commit()
conn.close()
print("Listo.")
