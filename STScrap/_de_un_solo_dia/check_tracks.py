import sqlite3, sys, requests
sys.path.insert(0, '.')
from config import DB_NAME
from datetime import date

HOY = date.today().strftime("%Y%m%d")
HOY_ISO = date.today().isoformat()

# 1. DB hoy
conn = sqlite3.connect(DB_NAME)
rows = conn.execute("""
    SELECT h.codigo, h.nombre, COUNT(c.id) as carreras
    FROM hipodromos h JOIN carreras c ON c.id_hipodromo=h.id
    WHERE c.fecha=?
    GROUP BY h.id ORDER BY MIN(c.hora)
""", (HOY_ISO,)).fetchall()
print(f"{len(rows)} tracks en DB hoy:")
for r in rows:
    print(f"  {r[0]:6} {r[1]:30} {r[2]} carreras")

# 2. OTB disponibles hoy
print("\nOTB tracks disponibles hoy:")
ses = requests.Session()
ses.headers["User-Agent"] = "Mozilla/5.0"
encontrados = {}
for id_ in range(1, 250):
    url = f"https://json.offtrackbetting.com/tracks/v2/{id_}/{HOY}.json"
    try:
        r = ses.get(url, timeout=3)
        if r.status_code == 200 and len(r.content) > 20:
            data = r.json()
            if data and isinstance(data, list):
                nombre = (data[0].get("trackName") or "").strip()
                if nombre:
                    encontrados[id_] = nombre
    except Exception:
        pass
for id_, nom in sorted(encontrados.items()):
    print(f"  OTB-{id_:3}: {nom}")
print(f"\nTotal OTB: {len(encontrados)}")
conn.close()
