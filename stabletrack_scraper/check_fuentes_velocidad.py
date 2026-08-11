"""
Compara velocidad de fuentes de resultados para las carreras ya finalizadas hoy.
Mide cuánto tardó cada fuente en tener el resultado vs hora programada.
"""
import sqlite3, sys, os, time, requests
from datetime import datetime, date

sys.path.insert(0, os.path.dirname(__file__))
from config import DB_NAME
import scraper_equibase as eq
from scraper_otb import _fetch_otb, OTB_IDS, _BET_MAP, _num

HOY   = date.today().isoformat()
AHORA = datetime.now()

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

# Carreras de hoy con resultado ya guardado
carreras = conn.execute("""
    SELECT h.codigo, h.nombre, c.numero, c.hora, c.id,
           p.ganador_num, p.pago_win, p.fecha_resultado
    FROM pagos_carrera p
    JOIN carreras c ON c.id = p.id_carrera
    JOIN hipodromos h ON h.id = c.id_hipodromo
    WHERE c.fecha = ? AND p.fecha_resultado IS NOT NULL
    ORDER BY h.codigo, c.numero
""", (HOY,)).fetchall()
conn.close()

print(f"Hora: {AHORA.strftime('%H:%M:%S')}  |  Carreras con resultado hoy: {len(carreras)}\n")

# Agrupamos por track
tracks_hoy = {}
for r in carreras:
    cod = r['codigo']
    if cod not in tracks_hoy:
        tracks_hoy[cod] = {"nombre": r["nombre"], "carreras": []}
    tracks_hoy[cod]["carreras"].append(dict(r))

# Para cada track, consulta TVG ahora y ve cuántas devuelve
print(f"{'TRACK':<6} {'N_DB':>5}  {'TVG_AHORA':>9}  {'OTB_AHORA':>9}  NOTAS")
print("-" * 60)

for cod, info in sorted(tracks_hoy.items()):
    n_db = len(info["carreras"])

    # TVG ahora
    t0 = time.time()
    try:
        tvg_res = eq._get_tvg_results(cod)
        tvg_n   = len(tvg_res)
        tvg_ms  = int((time.time()-t0)*1000)
        tvg_str = f"{tvg_n}/{n_db} ({tvg_ms}ms)"
    except Exception as e:
        tvg_str = f"ERR: {e}"
        tvg_n   = 0

    # OTB ahora
    otb_id = OTB_IDS.get(cod)
    if otb_id:
        t0 = time.time()
        try:
            evs   = _fetch_otb(otb_id, HOY) or []
            otb_n = sum(1 for ev in evs if (ev.get("results") or {}).get("finisher"))
            otb_ms = int((time.time()-t0)*1000)
            otb_str = f"{otb_n}/{n_db} ({otb_ms}ms)"
        except Exception as e:
            otb_str = f"ERR"
            otb_n   = 0
    else:
        otb_str = "sin ID"
        otb_n   = 0

    # Nota
    nota = ""
    if tvg_n < n_db and otb_n < n_db:
        nota = "⚠ AMBAS FUENTES INCOMPLETAS"
    elif tvg_n >= n_db:
        nota = "✓ TVG completo"
    elif otb_n >= n_db:
        nota = "✓ OTB completo"

    print(f"{cod:<6} {n_db:>5}  {tvg_str:>9}  {otb_str:>9}  {nota}")
