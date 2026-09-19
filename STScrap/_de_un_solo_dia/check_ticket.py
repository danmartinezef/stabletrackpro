import sqlite3, json
conn = sqlite3.connect(r"C:\Users\ASUS\Desktop\stabletrack\stabletrack.db")
conn.row_factory = sqlite3.Row

# Ticket CAJ001-0055
t = conn.execute("SELECT * FROM tickets WHERE codigo='CAJ001-0055'").fetchone()
if t:
    print("TICKET:")
    for k in t.keys():
        print(f"  {k}: {t[k]}")
    print(f"\n  caballos parsed: {json.loads(t['caballos'])}")
else:
    print("Ticket no encontrado")

print()
# Carrera LRL C3
car = conn.execute("""
    SELECT c.id, c.numero, c.hora, c.fecha, h.codigo FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo=h.id
    WHERE h.codigo='LRL' AND c.numero=3 AND c.fecha='2026-06-19'
""").fetchone()
if car:
    print("CARRERA LRL C3:")
    for k in car.keys():
        print(f"  {k}: {car[k]}")

    # Pago carrera
    pago = conn.execute("SELECT * FROM pagos_carrera WHERE id_carrera=?", (car["id"],)).fetchone()
    if pago:
        print("\nPAGO_CARRERA:")
        for k in pago.keys():
            print(f"  {k}: {pago[k]}")
    else:
        print("\nNo hay pago_carrera todavia")
else:
    print("Carrera LRL C3 no encontrada")
