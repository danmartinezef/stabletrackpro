import sys, requests, json
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session

s = _get_session()

# DraftKings Racing (ex-BetAmerica) - probar formatos de API
urls = [
    "https://racing.draftkings.com/api/race-card/v2/races?trackCode=LRL&date=20260619",
    "https://racing.draftkings.com/api/race-card/v1/tracks/LRL/races/2026-06-19",
    "https://racing.draftkings.com/api/results/v1/tracks/LRL?date=2026-06-19",
    "https://racing.draftkings.com/api/results/v1/LRL/2026-06-19",
    "https://racing.draftkings.com/api/v1/results?track=LRL&date=2026-06-19",
    "https://racing.draftkings.com/api/v1/tracks/LRL/results",
    "https://racing.draftkings.com/race-results/LRL/2026-06-19",
    # La pagina principal del sitio para ver la estructura
    "https://racing.draftkings.com/",
]

for url in urls:
    try:
        r = s.get(url, timeout=10)
        ct = r.headers.get("content-type", "")
        print(f"{r.status_code} {ct[:30]} | {url[35:]}")
        if r.status_code == 200:
            print(f"  >>> {r.text[:400]}")
    except Exception as e:
        print(f"ERR {str(e)[:60]}")

print("DONE")
