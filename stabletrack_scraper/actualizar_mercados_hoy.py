"""
Actualiza mercados del día con los tipos de apuesta reales de OTB
(detectados de los dividendos de carreras ya finalizadas).
Ejecutar una vez por día después de que corran las primeras carreras.
El micro_pulso también lo hace automáticamente en adelante.
"""
import sqlite3, sys, os
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
from config import DB_NAME
from scraper_otb import OTB_IDS, _fetch_otb, _BET_MAP, _num

HOY = date.today().isoformat()

_TIPO_A_COL = {
    "Ganador": "win", "Place": "place", "Show": "show",
    "Exacta": "exacta", "Trifecta": "trifecta", "Superfecta": "superfecta",
    "Daily Double": "daily_double", "Pick 3": "pick3",
    "Pick 4": "pick4", "Pick 5": "pick5", "Pick 6": "pick6",
}

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

tracks_hoy = conn.execute("""
    SELECT DISTINCT h.codigo, h.nombre
    FROM hipodromos h
    JOIN carreras c ON c.id_hipodromo = h.id
    WHERE c.fecha = ?
""", (HOY,)).fetchall()

total_actualizados = 0

for track in tracks_hoy:
    codigo = track['codigo']
    otb_id = OTB_IDS.get(codigo)
    if not otb_id:
        continue

    events = _fetch_otb(otb_id, HOY)
    if not events:
        continue

    # Union de todos los tipos encontrados en dividendos de hoy
    tipos_union: set[str] = set()
    for ev in events:
        divs = (ev.get("results") or {}).get("dividends") or []
        for d in divs:
            nombre = _BET_MAP.get(d.get("betType", "").upper())
            if nombre:
                tipos_union.add(nombre)
        finishers = (ev.get("results") or {}).get("finisher") or []
        if finishers:
            tipos_union.update(["Ganador", "Place", "Show"])

    if not tipos_union:
        continue

    cols_a_activar = [_TIPO_A_COL[t] for t in tipos_union if t in _TIPO_A_COL]
    if not cols_a_activar:
        continue

    set_clause = ", ".join(f"{col} = 1" for col in cols_a_activar)

    # Actualizar mercados de todas las carreras de este track hoy
    result = conn.execute(f"""
        UPDATE mercados SET {set_clause}
        WHERE id_carrera IN (
            SELECT c.id FROM carreras c
            JOIN hipodromos h ON h.id = c.id_hipodromo
            WHERE h.codigo = ? AND c.fecha = ?
        )
    """, (codigo, HOY))
    conn.commit()

    if result.rowcount > 0:
        total_actualizados += result.rowcount
        print(f"  ✓ {track['nombre']:<30} ({codigo})  tipos: {sorted(tipos_union)}")
    else:
        print(f"  · {track['nombre']:<30} ({codigo})  sin carreras en mercados")

conn.close()
print(f"\nTotal carreras actualizadas: {total_actualizados}")
