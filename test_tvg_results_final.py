"""
Consulta directa a TVG GraphQL para obtener resultados y pagos de carreras completadas (status=RO).
No requiere Playwright ni autenticación.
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

def get_tvg_results(track_code: str) -> list[dict]:
    """
    Obtiene resultados de todas las carreras completadas (RO) de un hipódromo hoy.
    Devuelve lista de dicts con ganador y pagos.
    """
    query = {
        "operationName": "getTrackResults",
        "variables": {
            "wagerProfile": "PORT-Generic",
            "raceFilters": {
                "trackCode": track_code,
                "allRaceClasses": True,
                "status": ["RO"]
            },
            "sortBy": {"byRaceNumber": "ASC"},
        },
        "query": """
        query getTrackResults($wagerProfile: String, $raceFilters: RaceListFilter, $sortBy: RaceListSort) {
          races(profile: $wagerProfile, filter: $raceFilters, sort: $sortBy) {
            id
            number
            trackCode
            postTime
            status { code }
            results {
              winningTime
              runners {
                biNumber
                runnerNumber
                runnerName
                finishPosition
                winPayoff
                placePayoff
                showPayoff
                finishStatus
              }
              payoffs {
                wagerType { name code }
                wagerAmount
                selections {
                  selection
                  payoutAmount
                }
              }
            }
          }
        }
        """
    }

    r = s.post(GRAPHQL_URL, json=query, timeout=15)
    if r.status_code != 200:
        print(f"Error {r.status_code}: {r.text[:200]}")
        return []

    data = r.json()
    if "errors" in data:
        print(f"GraphQL errors: {data['errors']}")
        return []

    races = data.get("data", {}).get("races", []) or []
    resultados = []

    for race in races:
        results = race.get("results") or {}
        runners = results.get("runners") or []
        if not runners:
            continue

        # Encontrar el ganador (finishPosition=1)
        ganador = next((r for r in runners if r.get("finishPosition") == 1), None)
        if not ganador:
            # Ordenar por finishPosition
            runners_sorted = sorted(runners, key=lambda x: x.get("finishPosition") or 99)
            ganador = runners_sorted[0] if runners_sorted else None

        if not ganador:
            continue

        # Segundo y tercero
        segundo = next((r for r in runners if r.get("finishPosition") == 2), None)
        tercero = next((r for r in runners if r.get("finishPosition") == 3), None)

        resultados.append({
            "numero_carrera": int(race["number"]),
            "ganador_num":    str(ganador.get("biNumber") or ganador.get("runnerNumber", "")),
            "ganador_nombre": ganador.get("runnerName", ""),
            "segundo_num":    str(segundo["biNumber"]) if segundo else "",
            "tercero_num":    str(tercero["biNumber"]) if tercero else "",
            "pago_win":       float(ganador.get("winPayoff") or 0) / 2,
            "pago_place":     float(ganador.get("placePayoff") or 0) / 2,
            "pago_show":      float(ganador.get("showPayoff") or 0) / 2,
        })

    return resultados


# TEST con LRL
print("=== Resultados LRL desde TVG API ===")
resultados = get_tvg_results("LRL")
if not resultados:
    print("Sin resultados (o error)")
else:
    for r in resultados:
        print(f"  C{r['numero_carrera']}: #{r['ganador_num']} {r['ganador_nombre']} | WIN ${r['pago_win']} PLACE ${r['pago_place']} SHOW ${r['pago_show']}")
