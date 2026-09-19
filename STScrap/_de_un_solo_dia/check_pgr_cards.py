"""Ver todos los race cards disponibles para PGR hoy en trackcards.aspx"""
import sys, re, html as _html, requests, logging
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, '.')
from datetime import date
from bs4 import BeautifulSoup
import scraper_harness as h

HOY = date.today().isoformat()
hoy = date.today()
fecha_str = f"{hoy.month}/{hoy.day}/{hoy.year}"

ses = requests.Session()
ses.headers.update(h._HDR)

r0 = ses.get(h._BASE, timeout=15)
bs0 = BeautifulSoup(r0.text, "lxml")

r1 = ses.post(h._BASE, data={
    **h._vs(bs0),
    "__EVENTTARGET": "ctl00$ctl00$cphContentArea$cphContentArea$lnkbtnsearchtrack_pm",
    "__EVENTARGUMENT": "",
    "ctl00$ctl00$cphContentArea$cphContentArea$ddlsearchtrack_pm": "PRc",
}, timeout=15)
bs1 = BeautifulSoup(r1.text, "lxml")

print(f"trackcards URL: {r1.url}")

# Buscar TODOS los links con fecha de hoy (puede haber múltiples cards)
print(f"\nBuscando links con fecha {fecha_str}:")
found = []
for a in bs1.find_all("a", href=True):
    txt = a.get_text(strip=True)
    href = _html.unescape(a["href"])
    if fecha_str in txt or fecha_str in href:
        m = re.search(r"__doPostBack\('([^']+lnkbtnrace_card\d+[^']*)'", href)
        target = m.group(1) if m else None
        print(f"  Link: '{txt}' → target: {target}")
        found.append((txt, target))

# También buscar por texto de la página completa
print(f"\nTodos los race card links en la página:")
raw = _html.unescape(str(bs1))
for m in re.finditer(r"__doPostBack\('([^']*lnkbtnrace_card\d+[^']*)'[^)]*\)([^<]{0,100})", raw):
    print(f"  Target: {m.group(1)[:80]} | Texto cercano: {m.group(2)[:50]}")
