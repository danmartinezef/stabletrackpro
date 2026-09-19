"""
Limpia nombres de caballos harness en la DB actual:
- Quita genealogía (", Sire-Dam") después de la primera coma
- Quita dígito de año de nacimiento al final (ej. "Watchfire3" → "Watchfire")
Solo afecta tracks USTA harness (MNT, OGR, PGR, RNA, SCI, SGH, HOO, HAR, YON, POC, GEO).
"""
import sqlite3, re, sys
sys.path.insert(0, '.')
from config import DB_NAME

HARNESS_TRACKS = {"MNT", "OGR", "PGR", "RNA", "SCI", "SGH", "HOO", "HAR", "YON", "POC", "GEO"}

def limpiar_nombre(nombre: str) -> str:
    if not nombre:
        return nombre
    # Quitar genealogía post-coma
    nombre = nombre.split(',')[0].strip()
    # Quitar dígito de año al final
    nombre = re.sub(r'\d+$', '', nombre).strip()
    # Quitar sufijo medicación (letra mayúscula suelta al final)
    nombre = re.sub(r'\s+[A-Z]$', '', nombre).strip()
    return nombre

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

# Obtener ids de hipódromos harness
hip_ids = conn.execute(
    f"SELECT id, codigo FROM hipodromos WHERE codigo IN ({','.join('?'*len(HARNESS_TRACKS))})",
    list(HARNESS_TRACKS)
).fetchall()

print(f"Hipódromos harness en DB: {[dict(h) for h in hip_ids]}")

cambios = 0
for hip in hip_ids:
    carr_ids = [r[0] for r in conn.execute(
        "SELECT id FROM carreras WHERE id_hipodromo=?", (hip["id"],)
    ).fetchall()]
    if not carr_ids:
        continue
    ph = ','.join('?'*len(carr_ids))
    participantes = conn.execute(
        f"SELECT id, nombre_caballo FROM participantes WHERE id_carrera IN ({ph})",
        carr_ids
    ).fetchall()
    for p in participantes:
        nombre_orig = p["nombre_caballo"] or ""
        nombre_nuevo = limpiar_nombre(nombre_orig)
        if nombre_nuevo != nombre_orig:
            conn.execute(
                "UPDATE participantes SET nombre_caballo=? WHERE id=?",
                (nombre_nuevo, p["id"])
            )
            cambios += 1
            print(f"  [{hip['codigo']}] '{nombre_orig}' -> '{nombre_nuevo}'")

conn.commit()
conn.close()
print(f"\nTotal cambios: {cambios}")
