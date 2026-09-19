"""Recarga OGR en la DB con los datos corregidos (overnight-only, nombres sin pedigree)."""
import sys, logging, sqlite3
logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
sys.path.insert(0, '.')
from datetime import date
import scraper_harness as h
from orquestador import _upsert_hipodromo, _upsert_carrera, _upsert_participante, DB_NAME

hoy = date.today().isoformat()
conn = sqlite3.connect(DB_NAME)
conn.execute("PRAGMA journal_mode=WAL")

# Obtener id del hipodromo OGR
id_hip = conn.execute("SELECT id FROM hipodromos WHERE codigo='OGR'").fetchone()
if not id_hip:
    print("OGR no está en DB de hipodromos — nada que borrar")
    id_hip = _upsert_hipodromo(conn, 'OGR', 'Oak Grove Racing', 'USA')
else:
    id_hip = id_hip[0]

# Borrar carreras antiguas de OGR de hoy (y sus participantes via CASCADE o manual)
carr_ids = [r[0] for r in conn.execute(
    "SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=?", (id_hip, hoy)
).fetchall()]

if carr_ids:
    ph = ','.join('?' * len(carr_ids))
    conn.execute(f"DELETE FROM participantes WHERE id_carrera IN ({ph})", carr_ids)
    conn.execute("DELETE FROM carreras WHERE id_hipodromo=? AND fecha=?", (id_hip, hoy))
    conn.commit()
    print(f"Eliminadas {len(carr_ids)} carreras antiguas de OGR para {hoy}")
else:
    print(f"No había carreras de OGR en DB para {hoy}")

# Re-scrape OGR
carreras = h.get_entries(hoy, 'OGR')
print(f"Scraper devuelve {len(carreras)} carreras")

for c in carreras:
    num = int(c.get("numero_carrera") or 0)
    if not num:
        continue
    id_car = _upsert_carrera(
        conn, id_hip, hoy, num,
        c.get("hora", ""),
        c.get("distancia", ""),
        c.get("superficie", ""),
    )
    for cab in c.get("caballos", []):
        _upsert_participante(conn, id_car, cab)

conn.commit()
conn.close()
print(f"OGR recargado correctamente con {len(carreras)} carreras overnight")
