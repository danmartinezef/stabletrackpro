"""
Llama directamente a la GraphQL API de TVG sin Playwright.
Busca el query que devuelve los pagos (winner, win $, place $, show $).
"""
import sys, json, requests
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")

GRAPHQL_URL = "https://api.tvg.com/cosmo/v1/graphql"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Content-Type": "application/json",
    "Accept": "application/json",
    "Origin": "https://www.tvg.com",
    "Referer": "https://www.tvg.com/",
}

s = requests.Session()
s.headers.update(HEADERS)

# Test 1: getRacesMtpStatus — ya sabemos que devuelve status RO para LRL
query1 = {
    "operationName": "getRacesMtpStatus",
    "variables": {
        "filterBy": {"status": ["O", "SK", "IC"], "allRaceClasses": True, "startIn": 60},
        "sortBy": {"byPostTime": "ASC"},
        "filterByRO": {"allRaceClasses": True, "status": ["RO"]},
        "sortByRO": {"byPostTime": "DESC"},
        "pageRO": {"results": 30, "current": 0},
        "wagerProfile": "PORT-Generic"
    },
    "query": """query getRacesMtpStatus($wagerProfile: String, $sortBy: RaceListSort, $filterBy: RaceListFilter, $filterByRO: RaceListFilter, $pageRO: Pagination, $sortByRO: RaceListSort) {
  raceDate
  resultsRaces: races(filter: $filterByRO, profile: $wagerProfile, sort: $sortByRO, page: $pageRO) {
    id
    tvgRaceId
    number
    trackCode
    trackName
    postTime
    status { code }
    winnerRunnerNumber
    results {
      runners {
        biNumber
        runnerNumber
        runnerName
        finishPosition
        payouts { amount type }
      }
    }
  }
}"""
}

r = s.post(GRAPHQL_URL, json=query1, timeout=15)
print(f"Status: {r.status_code}")
try:
    data = r.json()
    races = data.get("data", {}).get("resultsRaces", [])
    print(f"Carreras con resultado (RO): {len(races)}")
    # Filtrar LRL
    lrl = [rc for rc in races if rc.get("trackCode") == "LRL"]
    print(f"LRL races: {len(lrl)}")
    for rc in lrl:
        print(f"  LRL C{rc['number']}: {json.dumps(rc, indent=2)[:500]}")
except Exception as e:
    print(f"Error parsing: {e}")
    print(r.text[:500])
