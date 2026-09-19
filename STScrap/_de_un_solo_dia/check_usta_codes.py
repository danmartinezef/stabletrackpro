"""Verifica qué valores tienen los dropdowns de USTA para tracks."""
import requests
from bs4 import BeautifulSoup

_BASE = "https://racing.ustrotting.com/default.aspx"
_HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

r = requests.get(_BASE, headers=_HDR, timeout=15)
bs = BeautifulSoup(r.text, "lxml")

# Buscar el dropdown de track
ddl = bs.find("select", {"name": lambda n: n and "ddlsearchtrack_pm" in n})
if ddl:
    print("Opciones del dropdown de track:")
    for opt in ddl.find_all("option"):
        val = opt.get("value", "")
        txt = opt.get_text(strip=True)
        if val:
            print(f"  value='{val}' | texto='{txt}'")
else:
    print("Dropdown no encontrado")
    # Mostrar todos los selects para debug
    for s in bs.find_all("select"):
        print(f"  select name={s.get('name')}")
