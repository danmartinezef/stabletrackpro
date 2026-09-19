"""
Carga carreras de Woodbine desde TVG (results + upcoming).
Se usa cuando HRN no tiene entries para WO.
"""
import sys, sqlite3, requests, json
from datetime import date
sys.path.insert(0, 'stabletrack_scraper')
from scraper_equibase import _TVG_GRAPHQL, _TVG_HEADERS, _get_session
from orquestador import init_db, _upsert_hipodromo, _upsert_carrera, _upsert_mercados, _upsert_participante
from config import DB_NAME

QUERY_ALL = """
query getTrackRaces($wagerProfile: String, $raceFilters: RaceListFilter) {
  races(profile: $wagerProfile, filter: $raceFilters) {
    number
    postTime
    distance
    surface { defaultCondition }
    status { code }
    results {
      runners {
        biNumber runnerName finishPosition winPayoff placePayoff showPayoff
      }
      payoffs {
        wagerType { code }
        selections { selection payoutAmount }
      }
    }
  }
}
"""

def load_wo():
    fecha = date.today().isoformat()
    payload = {
        "operationName": "getTrackRaces",
        "variables": {
            "wagerProfile": "PORT-Generic",
            "raceFilters": {"trackCode": "WO", "allRaceClasses": True},
        },
        "query": QUERY_ALL,
    }
    s = _get_session()
    r = s.post(_TVG_GRAPHQL, json=payload, headers=_TVG_HEADERS, timeout=15)
    data = r.json()

    if "errors" in data:
        print("TVG error:", data["errors"])
        return

    races = data.get("data", {}).get("races") or []
    if not races:
        print("No hay carreras de WO en TVG hoy")
        return

    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA foreign_keys=ON")
    init_db(conn)

    id_hip = _upsert_hipodromo(conn, "WO", "Woodbine", "CA")
    markets = {"win": True, "place": True, "show": True, "exacta": True, "trifecta": True, "superfecta": True}

    for race in races:
        num = int(race.get("number") or 0)
        if not num:
            continue

        # postTime viene como "HH:MM" o timestamp - normalizar a HH:MM
        post = race.get("postTime") or ""
        if "T" in post:
            post = post.split("T")[1][:5]

        dist = race.get("distance") or ""
        surf = (race.get("surface") or {}).get("defaultCondition") or ""
        status = (race.get("status") or {}).get("code") or ""

        id_car = _upsert_carrera(conn, id_hip, fecha, num, post, dist, surf)
        _upsert_mercados(conn, id_car, markets)

        # Insertar participantes desde results.runners si la carrera ya corrió
        res_runners = (race.get("results") or {}).get("runners") or []
        for rn in res_runners:
            pos = rn.get("finishPosition") or 99
            _upsert_participante(conn, id_car, {
                "numero": rn.get("biNumber") or rn.get("runnerNumber") or pos,
                "nombre": rn.get("runnerName") or "",
                "jinete": "",
                "entrenador": "",
                "peso": "",
                "odds": str(round(float(rn.get("winPayoff") or 0) / 2, 2)) if rn.get("winPayoff") else "",
            })

        n_cab = len(res_runners)
        print(f"  C{num} {post} {dist} {surf} [{status}] — {n_cab} caballos")

    conn.commit()
    conn.close()
    print(f"\nWoodbine: {len(races)} carreras cargadas en DB para {fecha}")

if __name__ == "__main__":
    load_wo()
