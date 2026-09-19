import sys
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session, _HRN_SLUGS
from bs4 import BeautifulSoup

fecha = "2026-06-19"
codigo = "LRL"
slug = _HRN_SLUGS[codigo]
url = f"https://entries.horseracingnation.com/entries-results/{slug}/{fecha}/"
print("URL:", url)

r = _get_session().get(url, timeout=25)
print("Status:", r.status_code)

bs = BeautifulSoup(r.text, "lxml")

# Guardar HTML completo para inspeccion
with open(r"C:\Users\ASUS\Desktop\STScrap\lrl_raw.html", "w", encoding="utf-8") as f:
    f.write(r.text)
print("HTML guardado en lrl_raw.html")

# Mostrar primeros bloques de carrera
import re
race_blocks = bs.find_all("div", class_=re.compile(r"my-5|race-card|race-block", re.I))
print(f"\nBloques encontrados con selectores principales: {len(race_blocks)}")

# Mostrar texto de los primeros 2 bloques para entender estructura
for i, b in enumerate(race_blocks[:2]):
    print(f"\n--- Bloque {i+1} ---")
    print(b.get_text(" ", strip=True)[:600])
    print("\nTablas en bloque:", len(b.find_all("table")))
    for t in b.find_all("table"):
        print("  Table class:", t.get("class"))
        rows = t.find_all("tr")
        for row in rows[:5]:
            cols = row.find_all(["td","th"])
            print("    ROW:", [c.get_text(strip=True)[:30] for c in cols])
