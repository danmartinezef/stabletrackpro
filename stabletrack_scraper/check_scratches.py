"""Diagnóstico del sistema de scratches."""
import sys, os, requests, time
sys.path.insert(0, os.path.dirname(__file__))
from datetime import date
import scraper_equibase as eq

HOY = date.today().isoformat()
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

print(f"=== 1. Página dedicada HRN scratches ===")
s = requests.Session()
s.headers.update(HDR)

urls = [
    "https://entries.horseracingnation.com/entries/scratches",
    f"https://entries.horseracingnation.com/entries/scratches/{HOY}",
]
for url in urls:
    t0 = time.time()
    r = s.get(url, timeout=15)
    ms = int((time.time()-t0)*1000)
    print(f"  {url}")
    print(f"  HTTP {r.status_code}  {len(r.text)} bytes  {ms}ms")
    if r.status_code == 200 and len(r.text) > 500:
        # Buscar indicios de caballos scratch
        text = r.text
        has_scratch = "scratch" in text.lower()
        has_table = "<table" in text.lower() or "tr>" in text.lower()
        print(f"  Contiene 'scratch': {has_scratch}  Contiene tabla: {has_table}")
        # Mostrar fragmento relevante
        idx = text.lower().find("scratch")
        if idx > 0:
            print(f"  Contexto: ...{text[max(0,idx-50):idx+150]}...")
    print()

print(f"=== 2. TVG scratches/entries ===")
# TVG también expone withdrawals/scratches en su GraphQL
GQL = "https://api.tvg.com/cosmo/v1/graphql"
GHDR = {"Content-Type":"application/json","Accept":"application/json","Origin":"https://www.tvg.com","Referer":"https://www.tvg.com/"}

# Query para scratches en carreras de hoy
Q = """
query {
  races(profile: "PORT-Generic", filter: {allRaceClasses: true, status: ["O","IC"]}) {
    number
    track { code }
    runners {
      scratched
      runnerId
      runnerNumber
      runnerName
    }
  }
}
"""
t0 = time.time()
r2 = requests.post(GQL, json={"query": Q}, headers=GHDR, timeout=12)
ms = int((time.time()-t0)*1000)
print(f"  HTTP {r2.status_code}  {ms}ms")
if r2.status_code == 200:
    data = r2.json()
    races = (data.get("data") or {}).get("races") or []
    print(f"  Carreras activas con runners: {len(races)}")
    total_scratched = 0
    for rc in races:
        runners = rc.get("runners") or []
        scratched = [rr for rr in runners if rr.get("scratched")]
        if scratched:
            track = (rc.get("track") or {}).get("code","?")
            num = rc.get("number","?")
            for rr in scratched:
                print(f"  SCRATCH: {track} C{num} #{rr.get('runnerNumber')} {rr.get('runnerName')}")
                total_scratched += 1
    print(f"  Total scratches en TVG ahora: {total_scratched}")
    if total_scratched == 0:
        print("  (carreras activas ya terminadas, no habrá scratches en O/IC)")
        # Verificar si el campo existe en la respuesta
        if races:
            first_runners = races[0].get("runners") or []
            if first_runners:
                print(f"  Campos disponibles en runner: {list(first_runners[0].keys())}")

print(f"\n=== 3. Verificar participantes marcados retirados en DB ===")
import sqlite3
from config import DB_NAME
conn = sqlite3.connect(DB_NAME)
n_ret = conn.execute("SELECT COUNT(*) FROM participantes WHERE retirado=1").fetchone()[0]
n_tot = conn.execute("SELECT COUNT(*) FROM participantes").fetchone()[0]
print(f"  Retirados en DB: {n_ret} de {n_tot} total")

# Ver si algún participante de hoy tiene retirado=1
ret_hoy = conn.execute("""
    SELECT h.codigo, c.numero, p.numero_caballo, p.nombre_caballo
    FROM participantes p
    JOIN carreras c ON c.id = p.id_carrera
    JOIN hipodromos h ON h.id = c.id_hipodromo
    WHERE p.retirado = 1 AND c.fecha = ?
""", (HOY,)).fetchall()
print(f"  Retirados HOY: {len(ret_hoy)}")
conn.close()
