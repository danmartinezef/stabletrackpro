import sys, requests, json
sys.path.insert(0, 'stabletrack_scraper')
from scraper_equibase import _TVG_GRAPHQL, _TVG_HEADERS, _get_session

QUERY = """
query getTrackRaces($wagerProfile: String, $raceFilters: RaceListFilter) {
  races(profile: $wagerProfile, filter: $raceFilters) {
    number
    postTime
    distance
    surface { defaultCondition }
    status { code }
    runners {
      biNumber
      runnerNumber
      runnerName
      scratched
    }
    results {
      runners { biNumber runnerName finishPosition winPayoff }
    }
  }
}
"""

payload = {
    "operationName": "getTrackRaces",
    "variables": {
        "wagerProfile": "PORT-Generic",
        "raceFilters": {"trackCode": "WO", "allRaceClasses": True},
    },
    "query": QUERY,
}

s = _get_session()
r = s.post(_TVG_GRAPHQL, json=payload, headers=_TVG_HEADERS, timeout=15)
data = r.json()

if "errors" in data:
    print("Errors:", json.dumps(data["errors"], indent=2))
else:
    races = data.get("data", {}).get("races", [])
    print(f"Total carreras WO en TVG: {len(races)}")
    for race in races:
        runners = race.get("runners") or []
        res_runners = (race.get("results") or {}).get("runners") or []
        surf = (race.get("surface") or {}).get("defaultCondition", "")
        print(f"  C{race['number']} postTime={race.get('postTime')} status={race.get('status',{}).get('code')} dist={race.get('distance')} surf={surf}  runners={len(runners)} results={len(res_runners)}")
