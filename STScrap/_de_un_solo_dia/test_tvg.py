import sys, json
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session

s = _get_session()

# Ver exactamente qué devuelve TVG
r = s.get(
    "https://www.tvg.com/api/service/v2/racetracks/LRL/races?activeDate=2026-06-19",
    timeout=15,
    headers={"x-requested-with": "XMLHttpRequest", "Accept": "application/json"}
)
print("Status:", r.status_code)
print("Content-Type:", r.headers.get("content-type",""))
print("Body:", r.text[:1000])
print()

# Intentar tambien el endpoint de resultados de TVG
r2 = s.get(
    "https://www.tvg.com/api/service/v2/results?trackAbbr=LRL&raceDate=20260619&raceNumber=3",
    timeout=15,
    headers={"x-requested-with": "XMLHttpRequest", "Accept": "application/json"}
)
print("Status2:", r2.status_code)
print("Body2:", r2.text[:500])

# Intentar el endpoint de racetracks sin parametros
r3 = s.get("https://www.tvg.com/api/service/v2/racetracks?activeDate=2026-06-19", timeout=15,
           headers={"x-requested-with": "XMLHttpRequest"})
print("Status3:", r3.status_code, "len:", len(r3.text))
if r3.status_code == 200:
    try:
        data = json.loads(r3.text)
        print("Tipo:", type(data))
        if isinstance(data, list):
            for t in data[:5]:
                print(" ", t.get("trackAbbr","?"), t.get("trackName","?"))
        elif isinstance(data, dict):
            print(list(data.keys())[:10])
    except:
        print("No JSON:", r3.text[:200])
