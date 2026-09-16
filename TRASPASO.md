# Traspaso — StableTrack Pro

Documento para retomar el proyecto en un chat nuevo. Léelo entero antes de tocar
nada. Al final está el prompt que Danny puede pegar para arrancar.

Escrito el 5 de septiembre de 2026.

---

## 1. Qué es esto

**StableTrack Pro** es un punto de venta de apuestas de caballos. Dos piezas:

- **`StableTrackPro.py`** — la aplicación de escritorio, Python + Tkinter. Es un
  archivo único y muy grande (~33.000 líneas). Ahí viven los cuatro perfiles y
  toda la lógica de dinero.
- **`mobile/server.py` + `mobile/static/app.js`** — la versión de teléfono
  (FastAPI + una página web). El servidor móvil **además hospeda el orquestador**,
  que resuelve tickets solos cada 20 minutos.

Base de datos: **`stabletrack.db`** (SQLite). Tablas que importan: `tickets`,
`carreras`, `hipodromos`, `participantes`, `pagos_carrera`, `cajeros`, `locales`,
`clientes`, `cuadres_caja`.

Los lectores de datos externos viven **fuera del repo**, en
`C:\Users\valen05\Desktop\STScrap\` (otro repo git aparte). Ahí están el
orquestador, los daemons de TwinSpires/Stake y los scrapers.

### Los cuatro perfiles

| Perfil | Qué hace |
|---|---|
| **Cajero** | vende tickets, cobra, anula, cierra caja |
| **Dueño** | ve sus locales y cajeros, cierra/suspende carreras, configura, cobra |
| **Admin** | lleva una