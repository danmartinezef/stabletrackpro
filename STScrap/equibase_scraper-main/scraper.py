from equibase_scraper import EquibaseScraper
import json
from datetime import datetime

# Crear el scraper
scraper = EquibaseScraper()

# Fecha de hoy
fecha = datetime.now().strftime("%Y-%m-%d")

# Hipódromo (cambia GP por el código que quieras)
# GP = Gulfstream Park, CD = Churchill Downs, SA = Santa Anita
hipodromo = "GP"

print(f"Obteniendo datos de {hipodromo} para la fecha {fecha}...")

try:
    # Obtener las entradas (cartelera)
    datos = scraper.get_entries(fecha, hipodromo)
    
    # Guardar en un archivo JSON
    with open(f"{hipodromo}_{fecha}.json", "w") as archivo:
        json.dump(datos, archivo, indent=2)
    
    print(f"¡Datos guardados en {hipodromo}_{fecha}.json!")
    print(f"Se encontraron {len(datos)} carreras.")
    
except Exception as e:
    print(f"Error: {e}")
    print("Posibles causas:")
    print("- Fecha incorrecta (usa YYYY-MM-DD)")
    print("- Código de hipódromo incorrecto")
    print("- El scraper necesita configuración adicional")