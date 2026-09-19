"""Borrar y recargar carreras de harness con horas correctas."""
import sqlite3, sys, logging
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, '.')
from config import DB_NAME, NOMBRE_HIPODROMOS
from datetime import date
import scraper_harness as harness
import orquestador as orq

HOY = date.today().isoformat()
HARNESS = list(harness.NUESTRO_A_USTA.keys())

conn = sqlite3.connect(DB_NAME, timeout=30)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA foreign_keys=ON")

# Borrar carreras actuales de harness (los caballos se borran en cascada)
for cod in HARNESS:
    hip = conn.execute("SELECT id FROM hipodromos WHERE codigo=?", (cod,)).fetchone()
    if hip:
        # Borrar participantes primero, luego carreras
        conn.execute(
            "DELETE FROM participantes WHERE id_carrera IN (SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=?)",
            (hip[0], HOY)
        )
        deleted = conn.execute(
            "DELETE FROM carreras WHERE id_hipodromo=? AND fecha=?", (hip[0], HOY)
        ).rowcount
        if deleted:
            print(f"{cod}: {deleted} carreras borradas")
conn.commit()

# Recargar
orq.init_db(conn)
for cod in HARNESS:
    carreras = harness.get_entries(HOY, cod)
    if not carreras:
        print(f"{cod}: sin entries")
        continue
    nombre = NOMBRE_HIPODROMOS.get(cod, cod)
    id_hip = orq._upsert_hipodromo(conn, cod, nombre, "USA")
    n_c = n_cab = 0
    for car in carreras:
        id_car = orq._upsert_carrera(conn, id_hip, HOY,
            car.get("numero_carrera", 0),
            car.get("hora", ""),
            car.get("distancia", ""),
            car.get("superficie", ""),
        )
        for cab in car.get("caballos", []):
            orq._upsert_participante(conn, id_car, cab)
            n_cab += 1
        n_c += 1
    conn.commit()
    print(f"{cod}: {n_c} carreras / {n_cab} caballos")

# Mostrar horas para HAR y YON
print("\n=== Horas guardadas ===")
for cod in ["HAR", "HOO", "YON", "SCI"]:
    rows = conn.execute(
        "SELECT c.numero, c.hora, c.superficie FROM carreras c JOIN hipodromos h ON h.id=c.id_hipodromo WHERE c.fecha=? AND h.codigo=? ORDER BY c.numero",
        (HOY, cod)
    ).fetchall()
    if rows:
        print(f"\n{cod}:")
        for num, hora, sup in rows:
            print(f"  C{num}: {hora or '[vacía]'} ({sup})")
conn.close()
