import sys; sys.path.insert(0, 'stabletrack_scraper')
import scraper_equibase as e
from datetime import date

entries = e.get_entries(date.today().isoformat(), 'WO')
print('Entries WO desde HRN:', len(entries) if entries else 0)

r = e._get_tvg_results('WO')
print('TVG WO resultados:', len(r))
for x in r:
    print(f"  C{x['numero_carrera']} {x['ganador_nombre']} win={x['pago_win']}")
