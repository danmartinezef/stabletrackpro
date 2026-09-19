import requests

TVG_GQL = "https://api.tvg.com/cosmo/v1/graphql"
TVG_HDR = {"Content-Type": "application/json", "Accept": "application/json",
           "Origin": "https://www.tvg.com", "Referer": "https://www.tvg.com/"}

TVG_STATUS_Q = """
query {
  races(profile: "PORT-Generic", filter: {allRaceClasses: true}) {
    number mtp
    status { code }
    track { code }
  }
}
"""

r = requests.post(TVG_GQL, json={"query": TVG_STATUS_Q}, headers=TVG_HDR, timeout=10)
print(f"Status: {r.status_code}")
j = r.json()
races = (j.get("data") or {}).get("races") or []
print(f"Total races TVG: {len(races)}")
tracks = {}
for rc in races:
    t = rc.get("track") or {}
    st = (rc.get("status") or {}).get("code", "")
    code = t.get("code", "")
    if code:
        tracks.setdefault(code, set()).add(st)

print(f"Tracks ({len(tracks)}):")
for code, sts in sorted(tracks.items()):
    print(f"  {code:6} [{','.join(sorted(sts))}]")
