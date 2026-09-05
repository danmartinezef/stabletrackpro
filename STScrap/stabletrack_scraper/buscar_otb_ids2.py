"""Escanea IDs OTB para encontrar los tracks harness faltantes."""
import requests
from datetime import date

HOY = date.today().strftime("%Y%m%d")
SES = requests.Session()
SES.headers["User-Agent"] = "Mozilla/5.0"

BUSCAR = ["monticello","oak grove","plainridge","running aces","scioto","saratoga harness","georgian"]

print(f"Escaneando OTB para fecha {HOY}...\n")
encontrados = {}

for id_ in range(1, 300):
    url = f"https://json.offtrackbetting.com/tracks/v2/{id_}/{HOY}.json"
    try:
        r = SES.get(url, timeout=4)
        if r.status_code == 200 and len(r.content) > 20:
            data = r.json()
            if data and isinstance(data, list):
                nombre = (data[0].get("trackName") or "").strip()
                for k in BUSCAR:
                    if k in nombre.lower():
                        print(f"  ENCONTRADO ID={id_} -> '{nombre}'")
                        encontrados[id_] = nombre
                        break
    except Exception:
        pass

print(f"\nTotal encontrados: {len(encontrados)}")
for id_, nom in encontrados.items():
    print(f"  {id_}: {nom}")
