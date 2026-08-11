"""Diagnostica qué tracks de HRN no están en DB hoy y por qué."""
import sqlite3, sys
sys.path.insert(0, '.')
from config import DB_NAME, LISTA_HIPODROMOS
import scraper_equibase as eq
from datetime import date

HOY = date.today().isoformat()
conn = sqlite3.connect(DB_NAME)

# Tracks en DB hoy
en_db = {r[0] for r in conn.execute(
    "SELECT h.codigo FROM hipodromos h JOIN carreras c ON c.id_hipodromo=h.id WHERE c.fecha=? GROUP BY h.id",
    (HOY,)
).fetchall()}

# Tracks que HRN tiene hoy
hrn_tracks = eq.get_tracks()
hrn_codigos = {t["codigo"] for t in hrn_tracks}

print(f"DB hoy: {sorted(en_db)}")
print(f"\nEn HRN pero NO en DB hoy ({len(hrn_codigos - en_db)}):")
for t in hrn_tracks:
    c = t["codigo"]
    if c not in en_db:
        en_lista = "EN_LISTA" if c in LISTA_HIPODROMOS else "FALTA_EN_LISTA"
        print(f"  {c:6} {t['nombre']:30} [{en_lista}]")

print(f"\nTVG codes sin mapear (de check_tvg):")
tvg_a_nuestro = {
    "PHI": "PRX", "FP": "FMT", "ASN": "ASD", "IJN": "IND",
    "GEO": "GEO", "MR": "MNT", "OGM": "OGR", "PRC": "PGR",
    "RUN": "RNA", "SCD": "SCI", "STG": "SGH",
}
tvg_active = ["ASN","FL","FP","GEO","GPX","HAR","HOO","IJN","IJP","LAD","LRX","MNR","OGM","PID","PRC","RUN","SCD","YON","POC","TDN"]
for tvg_code in tvg_active:
    nuestro = tvg_a_nuestro.get(tvg_code, tvg_code)
    en_db_str = "EN_DB" if nuestro in en_db else "NO_DB"
    en_lista_str = "EN_LISTA" if nuestro in LISTA_HIPODROMOS else "FALTA_LISTA"
    print(f"  TVG:{tvg_code:6} -> {nuestro:6} [{en_db_str}] [{en_lista_str}]")

conn.close()
