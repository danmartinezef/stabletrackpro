"""
Busca fuentes alternativas de resultados para IND (Indiana Grand) y PRX (Parx).
Prueba Equibase, DRF, Xpressbet y otras ADW que publican resultados rápido.
"""
import requests, json, time
from datetime import date

HOY = date.today().isoformat()
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
S   = requests.Session()
S.headers.update(HDR)

def probe(nombre, fn):
    t0 = time.time()
    try:
        result = fn()
        ms = int((time.time()-t0)*1000)
        print(f"  [{ms}ms] {nombre}: {result}")
    except Exception as e:
        print(f"  [ERR] {nombre}: {e}")

print("=== Fuentes para IND (Indiana Grand / Horseshoe Indianapolis) ===\n")

# 1. TVG con diferentes track codes para IND
for code in ["IND", "HOI", "HID", "HIND", "HINDY"]:
    def f(c=code):
        GQL = "https://api.tvg.com/cosmo/v1/graphql"
        Q   = """query { races(profile: "PORT-Generic", filter: {trackCode: "%s", allRaceClasses: true, status: ["RO"]}) { number results { runners { finishPosition runnerNumber winPayoff } } } }""" % c
        r = requests.post(GQL, json={"query": Q}, headers={"Content-Type":"application/json","Accept":"application/json","Origin":"https://www.tvg.com","Referer":"https://www.tvg.com/"}, timeout=8)
        races = (r.json().get("data") or {}).get("races") or []
        return f"code={c} → {len(races)} carreras RO"
    probe(f"TVG code={code}", f)

# 2. Xpressbet results
def xpressbet_ind():
    r = S.get("https://www.xpressbet.com/api/results?date=%s&track=IND" % HOY, timeout=8)
    return f"HTTP {r.status_code} len={len(r.text)}"
probe("Xpressbet IND", xpressbet_ind)

# 3. TwinSpires
def twinspires_ind():
    r = S.get("https://www.twinspires.com/racing/results?trackCode=IND&date=%s" % HOY, timeout=8)
    return f"HTTP {r.status_code} len={len(r.text)}"
probe("TwinSpires IND", twinspires_ind)

# 4. Equibase.com results page
def equibase_ind():
    r = S.get("https://www.equibase.com/static/entry/IND%s-USA-EQB.html" % HOY.replace("-",""), timeout=10)
    return f"HTTP {r.status_code} len={len(r.text)}"
probe("Equibase IND", equibase_ind)

# 5. AmWest / BetAmerica
def amwest_ind():
    r = S.get("https://www.betchoices.com/races/results?track=IND&date=%s" % HOY, timeout=8)
    return f"HTTP {r.status_code} len={len(r.text)}"
probe("BetChoices IND", amwest_ind)

print("\n=== Fuentes para PRX (Parx Racing) ===\n")

for code in ["PRX", "PHA", "PARX"]:
    def f(c=code):
        GQL = "https://api.tvg.com/cosmo/v1/graphql"
        Q   = """query { races(profile: "PORT-Generic", filter: {trackCode: "%s", allRaceClasses: true, status: ["RO"]}) { number results { runners { finishPosition runnerNumber winPayoff } } } }""" % c
        r = requests.post(GQL, json={"query": Q}, headers={"Content-Type":"application/json","Accept":"application/json","Origin":"https://www.tvg.com","Referer":"https://www.tvg.com/"}, timeout=8)
        races = (r.json().get("data") or {}).get("races") or []
        return f"code={c} → {len(races)} carreras RO"
    probe(f"TVG code={code}", f)

def xpressbet_prx():
    r = S.get("https://www.xpressbet.com/api/results?date=%s&track=PRX" % HOY, timeout=8)
    return f"HTTP {r.status_code} len={len(r.text)}"
probe("Xpressbet PRX", xpressbet_prx)

def equibase_prx():
    r = S.get("https://www.equibase.com/static/entry/PRX%s-USA-EQB.html" % HOY.replace("-",""), timeout=10)
    return f"HTTP {r.status_code} len={len(r.text)}"
probe("Equibase PRX", equibase_prx)

# 6. OTB check si tienen otros IDs
print("\n=== OTB IDs alternativos para IND/PRX ===\n")
from scraper_otb import OTB_IDS, _fetch_otb
print(f"  IND en OTB_IDS: {OTB_IDS.get('IND')}")
print(f"  PRX en OTB_IDS: {OTB_IDS.get('PRX')}")
print(f"  PHA en OTB_IDS: {OTB_IDS.get('PHA')}")

# Explorar OTB con IDs cercanos al de IND si existe
otb_ind = OTB_IDS.get("IND")
if otb_ind:
    def otb_check():
        evs = _fetch_otb(otb_ind, HOY) or []
        with_result = sum(1 for e in evs if (e.get("results") or {}).get("finisher"))
        return f"id={otb_ind} → {with_result}/{len(evs)} con resultado"
    probe("OTB IND", otb_check)
