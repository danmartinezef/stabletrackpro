"""
Consulta status de carreras desde TVG con el query correcto que ya usa el scraper.
"""
import requests, json
from datetime import datetime, date

GQL = "https://api.tvg.com/cosmo/v1/graphql"
HEADERS = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
HOY = date.today().isoformat()

# Query que usa el scraper actual (copiado de scraper_equibase)
QUERY = """
query {
  raceList(filter: { startDate: "%s", endDate: "%s" }) {
    races {
      id
      number
      postTime
      status
      mtp
      track {
        code
        name
      }
    }
  }
}
""" % (HOY, HOY)

try:
    r = requests.post(GQL, json={"query": QUERY}, headers=HEADERS, timeout=15)
    print(f"HTTP {r.status_code}")
    data = r.json()
    # Explorar estructura
    print(json.dumps(list(data.keys()), indent=2))
    races_data = data.get("data") or {}
    print("Keys en data:", list(races_data.keys()))

    # Intentar diferentes paths
    for key in races_data:
        val = races_data[key]
        if isinstance(val, list):
            print(f"  {key}: lista de {len(val)} items")
            if val:
                print(f"    Primer item: {json.dumps(val[0], default=str)[:200]}")
        elif isinstance(val, dict):
            print(f"  {key}: dict con keys {list(val.keys())[:5]}")
except Exception as e:
    print(f"Error: {e}")
    import traceback; traceback.print_exc()
