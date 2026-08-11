import sys, json
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session
from bs4 import BeautifulSoup

s = _get_session()

# URL 1 — devolvió JSON directamente
r1 = s.get("https://www.drf.com/results/resultDetails/id/LRL/country/USA/date/2026-06-19", timeout=15)
print("=== URL1 (completo) ===")
print(r1.text[:2000])
print()

# URL 2 — second format
r2 = s.get("https://www.drf.com/results/resultDetails/track/LRL/date/2026-06-19", timeout=15)
print("=== URL2 content-type:", r2.headers.get("content-type",""))
bs2 = BeautifulSoup(r2.text, "lxml")

# Buscar JSON embebido en la pagina
import re
scripts = bs2.find_all("script")
for sc in scripts:
    t = sc.get_text()
    if "race" in t.lower() and len(t) > 50:
        print("SCRIPT:", t[:500])
        print("---")

# Buscar datos directos
text = bs2.get_text(" ", strip=True)
idx = text.lower().find("race 3")
if idx >= 0:
    print("RACE 3 DATA:", text[idx:idx+300])
else:
    print("No race 3 en URL2. Primeros 500 chars:")
    print(text[:500])
