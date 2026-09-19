import sys, requests
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session

s = _get_session()

tests = [
    ("Equibase-entry", "https://www.equibase.com/static/entry/LRL062026USA-EQB.html"),
    ("TVG-API",        "https://www.tvg.com/api/service/v2/racetracks/LRL/races?activeDate=2026-06-19"),
    ("DRF",            "https://www.drf.com/results/racelist/LRL/2026-06-19"),
    ("TwinSpires",     "https://www.twinspires.com/north-america/tracks/lrl/races?date=2026-06-19"),
    ("DraftKings",     "https://racing.draftkings.com/api/race-card/v1/races?trackCode=LRL&date=2026-06-19"),
]

for nombre, url in tests:
    try:
        r = s.get(url, timeout=12)
        bloqueado = any(x in r.text for x in ["Pardon", "bot", "blocked", "Access Denied"])
        print(f"{r.status_code} [{nombre}] bot={bloqueado}")
        if r.status_code == 200 and not bloqueado:
            print(f"  >>> {r.text[:300]}")
    except Exception as e:
        print(f"ERR [{nombre}] {str(e)[:80]}")

print("DONE")
