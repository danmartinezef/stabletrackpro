import sys, logging
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, '.')
from datetime import date
import scraper_harness as h

HOY = date.today().isoformat()
carreras = h.get_entries(HOY, "PGR")
print(f"PGR: {len(carreras)} carreras")
for c in carreras:
    print(f"  C{c['numero_carrera']} {c['hora']} [{c['superficie']}]: {len(c['caballos'])} caballos")
    for cab in c["caballos"]:
        print(f"    PP{cab['numero']} {cab['nombre']}")
