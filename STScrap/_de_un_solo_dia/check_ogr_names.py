import sys, logging
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, '.')
import scraper_harness as h
from datetime import date

carreras = h.get_entries(date.today().isoformat(), 'OGR')
if carreras:
    for c in carreras[:3]:
        print(f"C{c['numero_carrera']}:")
        for cab in c['caballos'][:3]:
            print(f"  PP{cab['numero']} | [{cab['nombre']}]")
else:
    print("Sin carreras")
