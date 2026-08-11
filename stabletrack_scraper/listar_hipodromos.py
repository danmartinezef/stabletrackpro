import sqlite3
from config import DB_NAME, LISTA_HIPODROMOS
from scraper_equibase import _HRN_SLUGS
from scraper_otb import OTB_IDS

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT codigo, nombre, pais FROM hipodromos ORDER BY pais, nombre").fetchall()
conn.close()

print(f"Total en DB: {len(rows)}")
print(f"Total en LISTA_HIPODROMOS (config): {len(LISTA_HIPODROMOS)}")
print()

print(f"{'COD':<7} {'NOMBRE':<36} {'PAIS':<4}  HRN  OTB")
print("-" * 65)
for r in rows:
    cod   = r["codigo"]
    nom   = r["nombre"]
    pais  = r["pais"]
    hrn   = "SI" if cod in _HRN_SLUGS else "--"
    otb   = "SI" if cod in OTB_IDS    else "--"
    print(f"{cod:<7} {nom[:35]:<36} {pais:<4}  {hrn}   {otb}")

# Códigos en LISTA_HIPODROMOS pero NO en DB
en_db = {r["codigo"] for r in rows}
faltantes = [c for c in LISTA_HIPODROMOS if c not in en_db]
if faltantes:
    print(f"\nEn config pero NO en DB: {faltantes}")
