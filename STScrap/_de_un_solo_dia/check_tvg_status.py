"""Consulta status en vivo de TVG para ver MTP y cuando cierran las apuestas."""
import requests, json
from datetime import datetime

GQL = "https://api.tvg.com/cosmo/v1/graphql"
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": "https://www.tvg.com",
    "Referer": "https://www.tvg.com/",
}

# Query para status en vivo
QUERY = """
query {
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}, sort: {byPostTime: "ASC"}) {
    number
    postTime
    mtp
    status { code name }
    track { code name }
  }
}
"""

r = requests.post(GQL, json={"query": QUERY}, headers=HEADERS, timeout=15)
print(f"HTTP {r.status_code}")
data = r.json()
races = (data.get("data") or {}).get("races") or []
print(f"Carreras: {len(races)}\n")

# Status codes encontrados
from collections import Counter
codes = Counter((rc.get("status") or {}).get("code","?") for rc in races)
print("Status codes:")
for code, cnt in codes.most_common():
    name = next(((rc.get("status") or {}).get("name","") for rc in races
                 if (rc.get("status") or {}).get("code") == code), "")
    print(f"  {code:<8} {name:<25} x{cnt}")

print(f"\nCarreras con MTP <= 20 (proximas a salir):")
print(f"  {'TRACK':<8} {'C#':<4} {'POST TIME':<20} {'MTP':>5} STATUS")
for rc in races:
    mtp = rc.get("mtp")
    st  = (rc.get("status") or {}).get("code","?")
    if mtp is not None and mtp <= 20:
        track = (rc.get("track") or {}).get("code","?")
        num   = rc.get("number","?")
        post  = rc.get("postTime","")
        print(f"  {track:<8} {str(num):<4} {post:<20} {str(mtp):>5} {st}")
