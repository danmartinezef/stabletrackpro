"""
Analiza tiempos reales: hora programada vs hora del resultado.
Fuente: pagos_carrera.fecha_resultado vs carreras.hora
"""
import sqlite3
from datetime import datetime, date
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from config import DB_NAME

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

rows = conn.execute("""
    SELECT
        h.codigo,
        h.nombre,
        c.fecha,
        c.numero,
        c.hora,
        p.fecha_resultado
    FROM pagos_carrera p
    JOIN carreras c ON c.id = p.id_carrera
    JOIN hipodromos h ON h.id = c.id_hipodromo
    WHERE p.fecha_resultado IS NOT NULL
      AND c.hora IS NOT NULL
      AND h.pais = 'USA'
    ORDER BY c.fecha DESC, h.codigo, c.numero
""").fetchall()
conn.close()

print(f"Total carreras con resultado: {len(rows)}\n")

deltas = []
por_track = {}

for r in rows:
    try:
        hora_prog = datetime.strptime(f"{r['fecha']} {r['hora']}", "%Y-%m-%d %H:%M")
        hora_res  = datetime.fromisoformat(r['fecha_resultado'])
        delta_min = (hora_res - hora_prog).total_seconds() / 60
        # Filtrar outliers absurdos (>180 min o negativos que sean muy grandes)
        if -5 <= delta_min <= 180:
            deltas.append(delta_min)
            cod = r['codigo']
            if cod not in por_track:
                por_track[cod] = {"nombre": r['nombre'], "deltas": []}
            por_track[cod]["deltas"].append(delta_min)
    except Exception:
        pass

if not deltas:
    print("Sin datos suficientes.")
    sys.exit()

def stats(lst):
    lst = sorted(lst)
    n = len(lst)
    avg = sum(lst) / n
    med = lst[n // 2]
    mn  = lst[0]
    mx  = lst[-1]
    p10 = lst[max(0, int(n * 0.10))]
    p90 = lst[min(n-1, int(n * 0.90))]
    return avg, med, mn, mx, p10, p90, n

avg, med, mn, mx, p10, p90, n = stats(deltas)
print("=== GLOBAL (desde hora programada hasta resultado publicado) ===")
print(f"  Carreras analizadas : {n}")
print(f"  Promedio            : {avg:.1f} min")
print(f"  Mediana             : {med:.1f} min")
print(f"  Mínimo              : {mn:.1f} min")
print(f"  Máximo              : {mx:.1f} min")
print(f"  Percentil 10        : {p10:.1f} min  (10% de carreras resultan antes de este tiempo)")
print(f"  Percentil 90        : {p90:.1f} min  (90% de carreras resultan antes de este tiempo)")

print(f"\n=== POR HIPÓDROMO (mín 3 carreras) ===")
print(f"{'CÓDIGO':<8} {'NOMBRE':<30} {'N':>4} {'PROM':>7} {'MED':>7} {'MIN':>6} {'MAX':>6}")
print("-" * 72)
tracks_sorted = sorted(por_track.items(), key=lambda x: sum(x[1]["deltas"])/len(x[1]["deltas"]))
for cod, info in tracks_sorted:
    d = info["deltas"]
    if len(d) < 3:
        continue
    a, m, mn2, mx2, *_ = stats(d)
    print(f"{cod:<8} {info['nombre'][:30]:<30} {len(d):>4} {a:>7.1f} {m:>7.1f} {mn2:>6.1f} {mx2:>6.1f}")

# Distribución de frecuencia
print(f"\n=== DISTRIBUCIÓN (minutos desde hora programada) ===")
buckets = [(-5,5),(5,10),(10,15),(15,20),(20,25),(25,30),(30,40),(40,60),(60,120),(120,180)]
for lo, hi in buckets:
    cnt = sum(1 for d in deltas if lo <= d < hi)
    bar = "█" * (cnt * 30 // max(1, n))
    print(f"  {lo:>4} a {hi:<4} min: {cnt:>4} carreras  {bar}")
