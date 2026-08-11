"""
Consulta el status en vivo de las carreras desde TVG.
Detecta: MTP (minutos para correr), OFF (corriendo), resultados oficiales.
"""
import requests, json
from datetime import datetime

GQL = "https://api.tvg.com/cosmo/v1/graphql"
HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0",
}

QUERY = """
query RaceStatus {
  races(filter: { onlyFuture: false }) {
    id
    number
    postTime
    status { code name }
    track { code name }
    mtp
  }
}
"""

try:
    r = requests.post(GQL, json={"query": QUERY}, headers=HEADERS, timeout=15)
    data = r.json()
    races = (data.get("data") or {}).get("races") or []
except Exception as e:
    print(f"Error: {e}")
    races = []

print(f"Hora: {datetime.now().strftime('%H:%M:%S')}")
print(f"Total carreras en TVG: {len(races)}")
print()

# Mostrar todos los status codes disponibles
status_codes = {}
for rc in races:
    st = (rc.get("status") or {})
    code = st.get("code") or "?"
    name = st.get("name") or "?"
    status_codes[code] = name

print("Status codes vistos:")
for code, name in sorted(status_codes.items()):
    count = sum(1 for rc in races if (rc.get("status") or {}).get("code") == code)
    print(f"  {code:<6} = {name:<30} ({count} carreras)")

print()
print("Carreras activas (MTP < 30 o status OFF/RO):")
print(f"  {'TRACK':<6} {'C#':<4} {'HORA':<8} {'MTP':>5} {'STATUS'}")
print(f"  {'-'*50}")
for rc in races:
    mtp   = rc.get("mtp")
    st    = (rc.get("status") or {}).get("code") or "?"
    track = (rc.get("track") or {}).get("code") or "?"
    num   = rc.get("number") or "?"
    post  = rc.get("postTime") or ""
    # Mostrar si MTP <= 30 o status no es futuro
    if mtp is not None and (mtp <= 30 or st in ("O", "OFF", "RO", "RES", "SK")):
        print(f"  {track:<6} {num:<4} {post[11:16] if len(post)>16 else post:<8} {str(mtp):>5} {st}")
