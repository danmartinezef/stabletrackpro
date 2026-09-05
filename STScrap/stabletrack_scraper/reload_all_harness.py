"""Recarga TODOS los tracks USTA harness con el codigo corregido (overnight-only, nombres limpios)."""
import sys, logging, sqlite3
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, '.')
from datetime import date
import scraper_harness as h
from orquestador import _upsert_hipodromo, _upsert_carrera, _upsert_participante, DB_NAME
from config import NOMBRE_HIPODROMOS

USTA_TRACKS = list(h.NUESTRO_A_USTA.keys())  # YON, HOO, HAR, SCI, PGR, POC, SGH, MNT, OGR, RNA, GEO
hoy = date.today().isoformat()

conn = sqlite3.connect(DB_NAME)
conn.execute("PRAGMA journal_mode=WAL")

print(f"Recargando {len(USTA_TRACKS)} tracks USTA para {hoy}...")

for codigo in USTA_TRACKS:
    nombre = NOMBRE_HIPODROMOS.get(codigo, codigo)
    id_hip = conn.execute("SELECT id FROM hipodromos WHERE codigo=?", (codigo,)).fetchone()
    if not id_hip:
        id_hip = _upsert_hipodromo(conn, codigo, nombre, 'USA')
    else:
        id_hip = id_hip[0]

    # Borrar carreras viejas de hoy
    carr_ids = [r[0] for r in conn.execute(
        "SELECT id FROM carreras WHERE id_hipodromo=? AND fecha=?", (id_hip, hoy)
    ).fetchall()]
    if carr_ids:
        ph = ','.join('?'*len(carr_ids))
        conn.execute(f"DELETE FROM participantes WHERE id_carrera IN ({ph})", carr_ids)
        conn.execute("DELETE FROM carreras WHERE id_hipodromo=? AND fecha=?", (id_hip, hoy))
        conn.commit()

    # Re-scrape
    carreras = h.get_entries(hoy, codigo)
    if not carreras:
        print(f"  {codigo:6} | sin datos")
        continue

    for c in carreras:
        num = int(c.get("numero_carrera") or 0)
        if not num:
            continue
        id_car = _upsert_carrera(conn, id_hip, hoy, num, c.get("hora",""), c.get("distancia",""), c.get("superficie",""))
        for cab in c.get("caballos", []):
            _upsert_participante(conn, id_car, cab)
    conn.commit()
    print(f"  {codigo:6} | {len(carreras):2} carreras | {carreras[0]['hora']} - {carreras[-1]['hora']}")

conn.close()
print("Listo.")
