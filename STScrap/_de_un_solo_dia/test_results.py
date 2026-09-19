import sys
sys.path.insert(0, r"C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper")
import scraper_equibase as eq

fecha = "2026-06-19"
codigo = "LRL"

print(f"Buscando resultados de {codigo} para {fecha}...")
resultados = eq.get_results(fecha, codigo)
if not resultados:
    print("  HRN no tiene resultados aun para LRL.")
else:
    for r in resultados:
        print(f"  Carrera {r['numero_carrera']}: ganador #{r.get('ganador_num')} {r.get('ganador_nombre')} | WIN ${r.get('pago_win')} | PLACE ${r.get('pago_place')} | SHOW ${r.get('pago_show')}")
