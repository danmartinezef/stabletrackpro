import json, requests
GRAPHQL_URL = "https://api.tvg.com/cosmo/v1/graphql"
HEADERS = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
           "Origin": "https://www.tvg.com", "Referer": "https://www.tvg.com/"}
s = requests.Session()
s.headers.update(HEADERS)

for tipo in ["PayoffSelection", "PastPayoffSelection"]:
    r = s.post(GRAPHQL_URL, json={"query": f'{{ __type(name: "{tipo}") {{ name fields {{ name type {{ name kind ofType {{ name }} }} }} }} }}'}, timeout=10)
    data = r.json()
    t = data.get("data", {}).get("__type")
    if t:
        print(f"\n{tipo}:")
        for f in (t.get("fields") or []):
            print(f"  - {f['name']}: {f['type'].get('name') or f['type'].get('ofType', {}).get('name')}")
    else:
        print(f"\n{tipo}: NOT FOUND")
