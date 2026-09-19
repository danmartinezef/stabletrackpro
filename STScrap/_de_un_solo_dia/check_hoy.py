import sqlite3, sys
sys.path.insert(0, 'stabletrack_scraper')
conn = sqlite3.connect(r'C:\Users\ASUS\Desktop\stabletrack\stabletrack.db')
conn.row_factory = sqlite3.Row

# Carreras de HOY para hipodromos con tickets pendientes
tracks_hoy = ['CDX', 'CD', 'BEL', 'TP', 'TDN', 'GP', 'GPW', 'LRL']
hoy = '2026-06-19'

print("=== Carreras en DB para hoy ===")
rows = conn.execute("""
    SELECT h.codigo, h.nombre, c.numero, c.hora, c.id,
           (SELECT COUNT(*) FROM pagos_carrera pc WHERE pc.id_carrera=c.id) as tiene_pago
    FROM carreras c
    JOIN hipodromos h ON c.id_hipodromo = h.id
    WHERE c.fecha = ?
    ORDER BY h.codigo, c.numero
""", (hoy,)).fetchall()

for r in rows:
    print(f"  {r['codigo']:<6} {r['nombre']:<20} C{r['numero']}  hora={r['hora']}  id={r['id']}  pagos={'SI' if r['tiene_pago'] else 'NO'}")

# Tickets pendientes de hoy por hipodromo
print("\n=== Tickets pendientes de HOY ===")
tickets_hoy = conn.execute("""
    SELECT codigo, hipodromo, carrera_nombre, carrera_id
    FROM tickets
    WHERE fecha LIKE '2026-06-19%' AND anulado=0 AND resultado NOT IN ('ganador','perdedor')
    ORDER BY id
""").fetchall()
for t in tickets_hoy:
    print(f"  {t['codigo']:<15} {t['hipodromo']:<20} {t['carrera_nombre']:<30} carrera_id={t['carrera_id']}")

# TVG results para tracks activos hoy
print("\n=== Resultados TVG disponibles ahora ===")
from scraper_equibase import _get_tvg_results
for codigo in ['CDX', 'CD', 'BEL', 'TP', 'TDN', 'LRL']:
    r = _get_tvg_results(codigo)
    if r:
        print(f"  {codigo}: {len(r)} carreras con resultado - " + ", ".join(f"C{x['numero_carrera']}({x['ganador_num']})" for x in r))
    else:
        print(f"  {codigo}: sin resultados")
