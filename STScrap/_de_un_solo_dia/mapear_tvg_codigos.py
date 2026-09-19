"""
Consulta TVG hoy y mapea sus códigos contra los nuestros.
Detecta mismatches y tracks faltantes.
"""
import requests, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from config import LISTA_HIPODROMOS, NOMBRE_HIPODROMOS

GQL = "https://api.tvg.com/cosmo/v1/graphql"
HDR = {"Content-Type":"application/json","Accept":"application/json",
       "Origin":"https://www.tvg.com","Referer":"https://www.tvg.com/"}
Q = '{"query":"query { races(profile:\\"PORT-Generic\\", filter:{allRaceClasses:true}) { track { code name } } }"}'

r = requests.post(GQL, data=Q, headers=HDR, timeout=12)
races = (r.json().get("data") or {}).get("races") or []

# Tracks únicos de TVG hoy
tvg_tracks = {}
for rc in races:
    t = rc.get("track") or {}
    cod = t.get("code","")
    nom = t.get("name","")
    if cod and cod not in tvg_tracks:
        tvg_tracks[cod] = nom

# Nuestro mapa nombre->codigo
nombre_a_nuestro = {v.lower(): k for k, v in NOMBRE_HIPODROMOS.items()}

print(f"TVG tracks hoy: {len(tvg_tracks)}")
print(f"\n{'TVG_COD':<8} {'TVG_NOMBRE':<35} {'NUESTRO_COD':<12} EN_LISTA  ISSUE")
print("-"*80)

mismatches = []
faltantes   = []

for tvg_cod, tvg_nom in sorted(tvg_tracks.items()):
    # Buscar por nombre exacto o parcial
    nuestro_cod = None
    for nom_nuestro, cod_nuestro in nombre_a_nuestro.items():
        if tvg_nom.lower() in nom_nuestro or nom_nuestro in tvg_nom.lower():
            nuestro_cod = cod_nuestro
            break

    en_lista = nuestro_cod in LISTA_HIPODROMOS if nuestro_cod else False
    issue = ""

    if nuestro_cod and nuestro_cod != tvg_cod and en_lista:
        issue = f"MISMATCH (nosotros={nuestro_cod})"
        mismatches.append((tvg_cod, tvg_nom, nuestro_cod))
    elif not nuestro_cod or not en_lista:
        issue = "FALTANTE"
        faltantes.append((tvg_cod, tvg_nom))

    if issue:
        print(f"{tvg_cod:<8} {tvg_nom[:34]:<35} {(nuestro_cod or '---'):<12} {'SI' if en_lista else 'NO':<9} {issue}")

print(f"\nMismatches de código TVG vs nuestro: {len(mismatches)}")
for tvg, nom, nos in mismatches:
    print(f"  TVG={tvg} nombre='{nom}' pero nosotros usamos código '{nos}'")

print(f"\nTracks de TVG no en nuestro sistema: {len(faltantes)}")
for tvg, nom in faltantes:
    print(f"  TVG={tvg} '{nom}'")
