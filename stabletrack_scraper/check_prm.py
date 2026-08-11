import sqlite3, sys
from datetime import datetime, date
sys.path.insert(0, ".")
from config import DB_NAME
from scraper_equibase import get_results
from scraper_otb import get_results_otb, _fetch_otb, OTB_IDS

HOY = date.today().isoformat()

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

print(f"Hora actual: {datetime.now().strftime('%H:%M:%S')}")
print()

# Estado en DB
rows = conn.execute("""
    SELECT c.numero, c.hora, p.ganador_num, p.pago_win, p.fecha_resultado
    FROM carreras c
    JOIN hipodromos h ON h.id = c.id_hipodromo
    LEFT JOIN pagos_carrera p ON p.id_carrera = c.id
    WHERE h.codigo = 'PRM' AND c.fecha = ?
    ORDER BY c.numero
""", (HOY,)).fetchall()
conn.close()

print("=== DB (Prairie Meadows hoy) ===")
print(f"{'C#':<4} {'HORA':<7} {'GANADOR':<8} {'WIN':>7}  REGISTRADO")
for r in rows:
    gan = r['ganador_num'] or '---'
    win = f"${r['pago_win']:.2f}" if r['pago_win'] else '---'
    reg = r['fecha_resultado'] or 'PENDIENTE'
    print(f"{r['numero']:<4} {r['hora']:<7} {gan:<8} {win:>7}  {reg}")

# TVG
print("\n=== TVG (resultados de hoy) ===")
try:
    tvg = get_results(HOY, "PRM")
    for r in tvg:
        print(f"  C{r['numero_carrera']}: ganador=#{r['ganador_num']} win=${r['pago_win']:.2f}")
    if not tvg:
        print("  Sin resultados en TVG")
except Exception as e:
    print(f"  Error TVG: {e}")

# OTB raw
print("\n=== OTB raw (Prairie Meadows) ===")
otb_id = OTB_IDS.get("PRM")
events = _fetch_otb(otb_id, HOY) if otb_id else None
if events:
    for ev in events:
        num = ev.get("eventNo", {})
        if isinstance(num, dict):
            num = num.get("$numberInt") or num.get("$numberDouble") or 0
        num = int(float(str(num)))
        results = ev.get("results") or {}
        finishers = results.get("finisher") or []
        status = ev.get("status") or ev.get("raceStatus") or "?"
        if finishers:
            f1 = min(finishers, key=lambda x: float(str(x.get("finishPosition",99))))
            print(f"  C{num}: ganador=#{f1.get('programNumber')} win={f1.get('winAmount')}  status={status}")
        else:
            print(f"  C{num}: sin resultado aun  status={status}")
else:
    print(f"  Sin datos OTB (id={otb_id})")
