"""
Verifica exactamente qué devuelve TVG en el campo scratched de los runners,
y compara contra lo que tenemos en DB.
"""
import requests, sqlite3, sys, os
from datetime import date
sys.path.insert(0, os.path.dirname(__file__))
from config import DB_NAME

HOY  = date.today().isoformat()
GQL  = "https://api.tvg.com/cosmo/v1/graphql"
HDR  = {"Content-Type":"application/json","Accept":"application/json",
        "Origin":"https://www.tvg.com","Referer":"https://www.tvg.com/"}

# 1. Consultar TVG con runners para TODAS las carreras (no solo O/IC)
Q_TODOS = """
query {
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number
    status { code }
    track { code }
    runners {
      runnerNumber
      runnerName
      scratched
    }
  }
}
"""

print("Consultando TVG (todos los status, con runners)...")
r = requests.post(GQL, json={"query": Q_TODOS}, headers=HDR, timeout=12)
print(f"HTTP {r.status_code}")
races = (r.json().get("data") or {}).get("races") or []
print(f"Carreras devueltas: {len(races)}")

# Contar runners con campo scratched disponible
con_campo  = 0
scratched_tvg = []
for rc in races:
    runners = rc.get("runners") or []
    track   = (rc.get("track") or {}).get("code","?")
    num     = rc.get("number","?")
    st      = (rc.get("status") or {}).get("code","?")
    for rr in runners:
        if "scratched" in rr:
            con_campo += 1
        if rr.get("scratched"):
            scratched_tvg.append({
                "track": track, "carrera": num,
                "num_cab": rr.get("runnerNumber"),
                "nombre": rr.get("runnerName"),
                "status": st,
            })

print(f"Runners con campo 'scratched' disponible: {con_campo}")
print(f"Runners marcados scratched=True en TVG: {len(scratched_tvg)}")

if scratched_tvg:
    print("\nDetalle scratches en TVG:")
    for s in scratched_tvg:
        print(f"  {s['track']} C{s['carrera']} #{s['num_cab']} {s['nombre']}  (status={s['status']})")
else:
    print("\nNingún runner marcado como scratched en TVG ahora.")
    print("(Normal si ya no hay carreras activas hoy — verificar mañana en la mañana)")

# Mostrar estructura de un runner para ver todos los campos disponibles
if races:
    for rc in races:
        runners = rc.get("runners") or []
        if runners:
            print(f"\nEjemplo de campos en un runner de {(rc.get('track') or {}).get('code')} C{rc.get('number')}:")
            print(f"  {list(runners[0].keys())}")
            break

# 2. Verificar DB: participantes retirados vs total
conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row
total = conn.execute("SELECT COUNT(*) FROM participantes WHERE id_carrera IN (SELECT id FROM carreras WHERE fecha=?)", (HOY,)).fetchone()[0]
ret   = conn.execute("""
    SELECT COUNT(*) FROM participantes p
    JOIN carreras c ON c.id=p.id_carrera
    WHERE c.fecha=? AND p.retirado=1
""", (HOY,)).fetchone()[0]
print(f"\nDB hoy: {ret} retirados de {total} participantes")

# 3. Verificar log del daemon para ver si procesó scratches
print("\nUltimas lineas del log del daemon:")
from pathlib import Path
log_path = Path(__file__).parent / "logs" / "daemon_resultados.log"
if log_path.exists():
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    scratch_lines = [l for l in lines if "SCRATCH" in l or "scratch" in l.lower()]
    if scratch_lines:
        for l in scratch_lines[-10:]:
            print(f"  {l}")
    else:
        print("  (ninguna linea con 'scratch' en el log)")
conn.close()
