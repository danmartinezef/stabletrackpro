import sys, requests, json
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
from scraper_equibase import _get_session
from bs4 import BeautifulSoup

s = _get_session()

# DRF (Daily Racing Form) - formatos posibles
urls = [
    "https://www.drf.com/results/resultDetails/id/LRL/country/USA/date/2026-06-19",
    "https://www.drf.com/results/resultDetails/track/LRL/date/2026-06-19",
    "https://www.drf.com/api/results/LRL/2026-06-19",
    "https://api.drf.com/results/LRL/2026-06-19",
    # Xpressbet
    "https://www.xpressbet.com/api/results/LRL/2026-06-19",
    "https://www.xpressbet.com/racing/results?track=LRL&date=2026-06-19",
    # DRF CDN / static results
    "https://www.drf.com/static/results/LRL/062026",
    # Amtote - maneja el tote de muchos tracks incluyendo LRL
    "https://www.amtote.com/RaceDay/GetResults?TrackCode=LRL&Date=20260619&RaceNumber=3",
    "https://results.amtote.com/RaceDay/GetResults?TrackCode=LRL&Date=20260619&RaceNumber=3",
]

for url in urls:
    try:
        r = s.get(url, timeout=10)
        ct = r.headers.get("content-type","")[:25]
        print(f"{r.status_code} {ct} | {url[25:80]}")
        if r.status_code == 200 and len(r.text) > 100:
            txt = r.text[:300]
            if not any(x in txt for x in ["<html","<!DOCTYPE","React"]):
                print(f"  >>> {txt}")
    except Exception as e:
        print(f"ERR {str(e)[:70]}")

print("DONE")
