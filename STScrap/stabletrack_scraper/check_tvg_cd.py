"""Verifica qué código usa TVG para Churchill Downs ahora mismo."""
import requests, json

TVG_GQL = "https://api.tvg.com/cosmo/v1/graphql"
TVG_HDR = {
    "Content-Type": "application/json", "Accept": "application/json",
    "Origin": "https://www.tvg.com", "Referer": "https://www.tvg.com/"
}
q = """query { races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number mtp status { code } track { code name }
} }"""

r = requests.post(TVG_GQL, json={"query": q}, headers=TVG_HDR, timeout=10)
races = (r.json().get("data") or {}).get("races") or []

# Buscar tracks que contengan "CD" o "Churchill" en el nombre
print("=== Tracks con 'CD' o 'Churchill' en TVG ===")
for rc in races:
    tr = rc.get("track") or {}
    code = tr.get("code","")
    name = tr.get("name","")
    st = (rc.get("status") or {}).get("code","")
    mtp = rc.get("mtp")
    if "CD" in code.upper() or "CHUR" in name.upper():
        print(f"  code={code:6} name={name:30} race={rc.get('number'):3} status={st:3} mtp={mtp}")

print(f"\nTotal carreras en TVG: {len(races)}")
tracks = sorted({(rc.get("track") or {}).get("code","") for rc in races})
print("Tracks activos en TVG:", tracks)
