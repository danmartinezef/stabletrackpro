"""
Busca los IDs de OTB para los nuevos tracks harness.
"""
import requests, json
from datetime import date

HOY = date.today().strftime("%Y-%m-%d")
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0.0.0",
       "Accept": "application/json"}

BUSCAR = {
    "georgian":    "Georgian Downs",
    "monticello":  "Monticello Raceway",
    "oak grove":   "Oak Grove Racing",
    "plainridge":  "Plainridge Park",
    "running aces":"Running Aces",
    "scioto":      "Scioto Downs",
    "saratoga har":"Saratoga Harness",
}

# OTB lista de venues
url = f"https://www.offtrackbetting.com/api/racing/events?date={HOY}"
try:
    r = requests.get(url, headers=HDR, timeout=12)
    print(f"OTB API events: HTTP {r.status_code}")
    if r.status_code == 200:
        data = r.json()
        venues = data if isinstance(data, list) else data.get("venues", data.get("events", []))
        print(f"Venues: {len(venues)}")
        for v in venues:
            nom = (v.get("name") or v.get("venue") or "").lower()
            for key, nombre in BUSCAR.items():
                if key in nom:
                    print(f"  ENCONTRADO: {nombre} -> {v}")
                    break
    else:
        print(r.text[:500])
except Exception as e:
    print(f"Error: {e}")

# Intentar endpoint alternativo
print("\nProbando endpoint alternativo...")
url2 = "https://www.offtrackbetting.com/api/venues"
try:
    r2 = requests.get(url2, headers=HDR, timeout=12)
    print(f"HTTP {r2.status_code}")
    if r2.status_code == 200:
        print(r2.text[:1000])
except Exception as e:
    print(f"Error: {e}")
