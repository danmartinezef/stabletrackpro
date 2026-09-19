"""Carga carreras de Woodbine (WO) para hoy usando el pipeline del orquestador."""
import sys, sqlite3, json
from datetime import date
from pathlib import Path

sys.path.insert(0, 'stabletrack_scraper')
import scraper_equibase as equibase
import scraper_betfair as betfair
from orquestador import (
    init_db, _upsert_hipodromo, _upsert_carrera,
    _upsert_participante, _upsert_mercados, log
)
from config import DB_NAME, DATA_DIR, NOMBRE_HIPODROMOS

fecha = date.today().isoformat()
codigo = "WO"
nombre = NOMBRE_HIPODROMOS.get(codigo, "Woodbine")

conn = sqlite3.connect(DB_NAME)
conn.execute("PRAGMA foreign_keys=ON")
init_db(conn)

id_hip = _upsert_hipodromo(conn, codigo, nombre, "CA")
carreras = equibase.get_entries(fecha, codigo)
if not carreras:
    print(f"Sin carreras para {codigo} hoy")
    sys.exit(0)

markets = betfair.get_markets(codigo, fecha)
track_json = []
for carrera in carreras:
    num = int(carrera.get("numero_carrera") or 0)
    if not num:
        continue
    id_car = _upsert_carrera(conn, id_hip, fecha, num,
                             carrera.get("hora", ""),
                             carrera.get("distancia", ""),
                             carrera.get("superficie", ""))
    _upsert_mercados(conn, id_car, markets)
    for cab in (carrera.get("caballos") or []):
        _upsert_participante(conn, id_car, cab)
    track_json.append(carrera)
    print(f"  C{num} {carrera.get('hora','')} — {len(carrera.get('caballos',[]))} caballos")

conn.commit()
conn.close()

Path(DATA_DIR).mkdir(exist_ok=True)
(Path(DATA_DIR) / f"{codigo}_{fecha}.json").write_text(
    json.dumps(track_json, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"\nWoodbine: {len(carreras)} carreras cargadas para {fecha}")
