import sys, re, json
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session

s = _get_session()

# El SPA de TVG a veces embebe estado inicial en el HTML
r = s.get("https://www.tvg.com/api/service/v2/racetracks?activeDate=2026-06-19",
          timeout=20, headers={"x-requested-with": "XMLHttpRequest"})

html = r.text
print(f"Tamaño: {len(html)} chars")

# Buscar estado inicial embebido
for pattern in [
    r'window\.__INITIAL_STATE__\s*=\s*({.+?});',
    r'window\.APP_DATA\s*=\s*({.+?});',
    r'"races":\[.{0,2000}?"winner"',
    r'"raceNumber":\d+.*?"result"',
    r'"LRL".*?"winner"',
]:
    m = re.search(pattern, html, re.DOTALL)
    if m:
        print(f"\nPATTERN FOUND [{pattern[:40]}]:")
        print(m.group(0)[:500])

# Buscar cualquier JSON con datos de carrera
json_blocks = re.findall(r'\{[^{}]*"raceNumber"[^{}]*\}', html)
if json_blocks:
    print(f"\nJSON blocks con raceNumber ({len(json_blocks)}):")
    for b in json_blocks[:3]:
        print(" ", b[:200])

# Buscar resultado LRL
if "LRL" in html:
    idx = html.find("LRL")
    print(f"\nContexto LRL: {html[max(0,idx-50):idx+200]}")
else:
    print("\nLRL no encontrado en HTML")
