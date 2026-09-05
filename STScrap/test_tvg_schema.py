"""
Introspección del schema GraphQL de TVG para descubrir campos de resultados/pagos
"""
import json, requests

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

# 1. Introspección: buscar tipos relacionados con resultados
intro_query = {
    "query": """
    {
      __schema {
        types {
          name
          fields {
            name
            type { name kind ofType { name } }
          }
        }
      }
    }
    """
}

r = s.post(GRAPHQL_URL, json=intro_query, timeout=20)
print(f"Introspection status: {r.status_code}")

if r.status_code == 200:
    data = r.json()
    types = data.get("data", {}).get("__schema", {}).get("types", [])
    print(f"Total types: {len(types)}")

    # Buscar tipos con "result" o "payout" en el nombre
    for t in types:
        name = t.get("name", "")
        if any(k in name.lower() for k in ["result", "payout", "winner", "wps", "finish"]):
            print(f"\nTIPO: {name}")
            fields = t.get("fields") or []
            for f in fields:
                print(f"  - {f['name']}: {f['type'].get('name') or f['type'].get('ofType', {}).get('name')}")

    # Buscar campos en el tipo Race que tengan resultado
    for t in types:
        if t.get("name") == "Race":
            print(f"\n=== TIPO Race (todos sus campos) ===")
            for f in (t.get("fields") or []):
                print(f"  - {f['name']}: {f['type'].get('name') or f['type']}")
else:
    print(r.text[:500])
