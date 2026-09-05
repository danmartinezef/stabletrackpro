# StableTrack Pro — Scraper Agregador

Sistema de scraping para carteleras de hipódromos USA, tipos de apuesta y scratches en tiempo real.

## Estructura

```
stabletrack_scraper/
├── config.py            — Configuración global
├── scraper_equibase.py  — Cartelera y scratches (Equibase)
├── scraper_betfair.py   — Tipos de apuesta (Oddschecker/defaults)
├── orquestador.py       — Carga diaria completa
├── micro_pulso.py       — Detección de scratches cada 10 min
├── requirements.txt     — Dependencias Python
├── programar_tareas.bat — Task Scheduler automático
├── stabletrack.db       — Base de datos SQLite (generada al ejecutar)
└── data/                — JSONs por hipódromo (generados al ejecutar)
```

## Instalación

```bash
cd stabletrack_scraper
pip install -r requirements.txt
```

## Uso manual

```bash
# Carga diaria completa
python orquestador.py

# Micro-pulso de scratches
python micro_pulso.py
```

## Automatización (Windows)

Ejecutar `programar_tareas.bat` como Administrador:
- Carga diaria: 5:00 AM todos los días
- Micro-pulso: cada 10 minutos

## Hipódromos soportados

| Código | Nombre              |
|--------|---------------------|
| GP     | Gulfstream Park     |
| CD     | Churchill Downs     |
| SA     | Santa Anita Park    |
| BEL    | Belmont Park        |
| SAR    | Saratoga            |

## Tablas SQLite

- **hipodromos** — catálogo de pistas
- **carreras** — carreras por fecha
- **participantes** — caballos, jinetes, entrenadores, flag `retirado`
- **mercados** — win/place/show/exacta/trifecta/superfecta por carrera

## Logs

- `scratches_log.txt` — historial de scratches detectados
