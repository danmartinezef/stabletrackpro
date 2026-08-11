import requests, sys
sys.path.insert(0, '.')

# 1. Chequear TVG
TVG_GQL = "https://api.tvg.com/cosmo/v1/graphql"
HDR = {"Content-Type":"application/json","Accept":"application/json","Origin":"https://www.tvg.com","Referer":"https://www.tvg.com/"}
q = """{ races(profile:"PORT-Generic", filter:{allRaceClasses:true}) { track{code name} status{code} } }"""
r = requests.post(TVG_GQL, json={"query":q}, headers=HDR, timeout=10)
races = (r.json().get("data") or {}).get("races") or []
tvg_tracks = {}
for rc in races:
    t = rc.get("track") or {}
    code = t.get("code","")
    if code:
        tvg_tracks[code] = t.get("name","")

print("=== TVG tracks activos ahora ===")
for k,v in sorted(tvg_tracks.items()):
    print(f"  {k}: {v}")

print()
print("Buscando Gulfstream y Laurel en TVG:")
for k,v in tvg_tracks.items():
    if "gulf" in v.lower() or "laurel" in v.lower() or k in ("GP","LRL","GUL","LAU"):
        print(f"  ENCONTRADO: {k} = {v}")
print(f"Total tracks TVG: {len(tvg_tracks)}")

# 2. Chequear HRN directamente para GP y LRL
print()
print("=== Verificando HRN para GP y LRL ===")
from datetime import date
HOY = date.today().isoformat()
import scraper_equibase as eq
for cod in ["GP", "LRL", "GP2", "GUL"]:
    slug = eq._HRN_SLUGS.get(cod)
    if not slug:
        print(f"  {cod}: sin slug en _HRN_SLUGS")
        continue
    url = f"https://entries.horseracingnation.com/entries/{slug}"
    try:
        r2 = requests.get(url, headers={"User-Agent":"Mozilla/5.0"}, timeout=10)
        print(f"  {cod} ({slug}): HTTP {r2.status_code} — {len(r2.text)} chars")
        if r2.status_code == 200:
            # buscar fecha de hoy
            d = date.today()
            fecha_fmt = f"{d.month}/{d.day}/{d.year}"
            if fecha_fmt in r2.text or HOY in r2.text:
                print(f"    => Tiene datos de hoy ({HOY})")
            else:
                print(f"    => NO tiene datos de hoy")
                # Ver que fechas hay
                import re
                fechas = re.findall(r'\d{1,2}/\d{1,2}/\d{4}', r2.text)[:5]
                print(f"    => Fechas encontradas: {fechas}")
    except Exception as e:
        print(f"  {cod}: ERROR {e}")

# 3. OTB - ver si GP aparece
print()
print("=== OTB check para GP ===")
from scraper_otb import OTB_IDS
gp_otb = OTB_IDS.get("GP")
print(f"  GP OTB ID: {gp_otb}")
if gp_otb:
    r3 = requests.get(f"https://www.offtrackbetting.com/tracks/{gp_otb}.html",
                      headers={"User-Agent":"Mozilla/5.0"}, timeout=10, allow_redirects=True)
    print(f"  OTB GP URL status: {r3.status_code}")
    if "today" in r3.text.lower() or HOY in r3.text:
        print("  => Tiene datos de hoy en OTB")
    else:
        print("  => No encontrado en OTB para hoy")
