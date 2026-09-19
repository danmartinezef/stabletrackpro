"""Examina qué devuelve Equibase para IND y PRX."""
import requests
from datetime import date

HOY = date.today().isoformat().replace("-", "")
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

for cod in ["IND", "PRX"]:
    print(f"\n=== Equibase {cod} ===")

    # Entry page
    url = f"https://www.equibase.com/static/entry/{cod}{HOY}-USA-EQB.html"
    r = requests.get(url, headers=HDR, timeout=10)
    print(f"  Entry page: {r.status_code} {len(r.text)} bytes")
    # Si no es 404, mostrar primeros 300 chars
    if r.status_code == 200 and "404" not in r.text[:200]:
        print(f"  Contenido: {r.text[:300]}")

    # Chart/results page
    url2 = f"https://www.equibase.com/static/chart/{cod}{HOY}-USA-EQB.html"
    r2 = requests.get(url2, headers=HDR, timeout=10)
    print(f"  Chart page: {r2.status_code} {len(r2.text)} bytes")
    if r2.status_code == 200 and len(r2.text) > 500:
        print(f"  Contenido: {r2.text[:400]}")

    # API de resultados de Equibase
    url3 = f"https://www.equibase.com/premium/eqbPDFChartPlus.cfm?src=EQB&file={cod}{HOY}USA_EQB.pdf&type=PDF-IT"
    r3 = requests.get(url3, headers=HDR, timeout=10)
    print(f"  PDF chart: {r3.status_code} {len(r3.content)} bytes")
