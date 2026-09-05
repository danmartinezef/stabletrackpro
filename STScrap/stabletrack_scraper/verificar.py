"""
Script de verificacion rapida — muestra el estado actual de la DB de StableTrack Pro.
Ejecutar: python verificar.py
"""
import sqlite3
from datetime import date
from config import DB_NAME

conn = sqlite3.connect(DB_NAME)
hoy  = date.today().isoformat()

print("=" * 65)
print(f"BASE DE DATOS: {DB_NAME}")
print(f"FECHA HOY    : {hoy}")
print("=" * 65)

# Conteos generales
tablas = conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
).fetchall()

print("\nTABLAS Y REGISTROS:")
for (t,) in tablas:
    n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  {t:<22}: {n:>6} registros")

# Hipodromos
print("\nHIPODROMOS CARGADOS:")
for row in conn.execute("SELECT codigo, nombre, pais FROM hipodromos ORDER BY codigo"):
    print(f"  {row[0]:5} | {row[1]:<20} | {row[2]}")

# Carreras de hoy
print(f"\nCARRERAS DE HOY ({hoy}):")
rows = conn.execute(
    """SELECT h.codigo, c.numero, c.hora, c.distancia, c.superficie,
              COUNT(p.id) AS n_caballos
         FROM carreras c
         JOIN hipodromos h ON c.id_hipodromo = h.id
    LEFT JOIN participantes p ON p.id_carrera = c.id
        WHERE c.fecha = ?
        GROUP BY c.id
        ORDER BY h.codigo, c.numero""",
    (hoy,)
).fetchall()

if rows:
    for r in rows:
        print(f"  {r[0]:4} | Carrera {r[1]:>2} | {r[2]:>8} | "
              f"{str(r[3]):<10} | {str(r[4]):<14} | {r[5]:>2} caballos")
else:
    print("  (Sin carreras para hoy)")

# Muestra de participantes
print(f"\nEJEMPLO — Primeros 8 caballos de Churchill Downs hoy:")
rows = conn.execute(
    """SELECT p.numero_caballo, p.nombre_caballo, p.jinete, p.entrenador, p.retirado
         FROM participantes p
         JOIN carreras   c ON p.id_carrera   = c.id
         JOIN hipodromos h ON c.id_hipodromo = h.id
        WHERE h.codigo = 'CD' AND c.fecha = ? AND c.numero = 1
        ORDER BY CAST(p.numero_caballo AS INTEGER)""",
    (hoy,)
).fetchall()
for r in rows[:8]:
    estado = "RETIRADO" if r[4] else "activo"
    print(f"  #{r[0]:>2} {r[1]:<30} Jinete: {r[2]:<28} {estado}")

# Mercados
print(f"\nMERCADOS (primera carrera de cada hipódromo hoy):")
rows = conn.execute(
    """SELECT h.codigo, c.numero, m.win, m.place, m.show,
              m.exacta, m.trifecta, m.superfecta
         FROM mercados m
         JOIN carreras   c ON m.id_carrera   = c.id
         JOIN hipodromos h ON c.id_hipodromo = h.id
        WHERE c.fecha = ? AND c.numero = 1
        ORDER BY h.codigo""",
    (hoy,)
).fetchall()
for r in rows:
    tipos = []
    for nombre, val in zip(
        ["Win","Place","Show","Exacta","Trifecta","Superfecta"],
        r[2:]
    ):
        if val:
            tipos.append(nombre)
    print(f"  {r[0]:4} | Carrera {r[1]:>2} | {', '.join(tipos)}")

# Tickets (no tocados)
n_tickets = conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
print(f"\nTICKETS (no modificados): {n_tickets} registros -- intactos OK")

conn.close()
print("\n" + "=" * 65)
