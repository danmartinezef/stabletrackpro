import sqlite3
from config import DB_NAME, LISTA_HIPODROMOS

conn = sqlite3.connect(DB_NAME)
conn.row_factory = sqlite3.Row

# Tracks en DB hoy
rows = conn.execute("""
    SELECT h.codigo, h.nombre, COUNT(DISTINCT c.id) as carreras, COUNT(p.id) as participantes
    FROM hipodromos h
    JOIN carreras c ON c.id_hipodromo=h.id
    LEFT JOIN participantes p ON p.id_carrera=c.id
    WHERE c.fecha=date('now','localtime')
    GROUP BY h.id ORDER BY h.nombre
""").fetchall()

en_db_hoy = {r["codigo"] for r in rows}

print(f"{'COD':<6} {'NOMBRE':<36} {'C':>2} {'P':>4}  EN_LISTA")
print("-"*60)
for r in rows:
    en_lista = "SI" if r["codigo"] in LISTA_HIPODROMOS else "NO-LISTA"
    print(f"{r['codigo']:<6} {r['nombre'][:35]:<36} {r['carreras']:>2} {r['participantes']:>4}  {en_lista}")

print(f"\nTotal tracks con carreras hoy: {len(rows)}")
conn.close()
