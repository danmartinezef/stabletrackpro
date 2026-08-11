import scraper_equibase as eq
tracks = eq.get_tracks()
print(f"HRN tiene {len(tracks)} tracks disponibles hoy:")
for t in tracks:
    print(f"  {t['codigo']:6} {t['nombre']}")
