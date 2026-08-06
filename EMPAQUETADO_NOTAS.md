# Empaquetado de StableTrack Pro — Notas

Guía para generar el ejecutable (.exe) y lo que falta resolver para poder
distribuirlo a otras máquinas.

## Cómo compilar (rápido)

1. Doble clic en **`build_stabletrack.bat`** (o desde consola):
   ```
   .venv\Scripts\python.exe -m PyInstaller --noconfirm StableTrackPro.spec
   ```
2. El resultado queda en **`dist\StableTrackPro\StableTrackPro.exe`**.
3. Para instalarlo en otra PC: copiar **toda la carpeta** `dist\StableTrackPro`.

## Qué YA está resuelto

- **Datos persistentes junto al .exe.** El código detecta si está empaquetado
  (`sys.frozen`) y guarda la DB y los JSON/heartbeats en la carpeta del ejecutable,
  no en la carpeta temporal. Por eso se usa modo **ONEDIR** (carpeta), no `--onefile`.
- **La base de datos se crea sola** la primera vez (`init_db()`). No hay que copiar
  ninguna DB; si copias una `stabletrack.db` existente, la usa.
- **Icono** incluido (`iconostabletrack.ico`) y aplicado a la ventana y al .exe.
- **Moneda fija por versión.** Se define en la constante `MONEDA_BUILD` (arriba del
  archivo, en el bloque `MONEDAS`). Para una versión de otro país, cambia esa
  constante ("COP", "CLP", "USD", "EUR", "VES") y vuelve a compilar.
- **HTTP**: `requests` y `curl_cffi` se declaran como `hiddenimports` en el `.spec`
  (se importan de forma dinámica). `reportlab` es opcional (hay un generador de PDF
  interno de respaldo).

## LO QUE FALTA / OJO antes de distribuir  ⚠️

El punto grande pendiente es el **daemon de resultados / orquestador**, que es un
proceso Python SEPARADO:

- En `StableTrackPro.py`, el arranque del orquestador usa una **ruta HARDCODEADA**:
  `C:\Users\ASUS\Desktop\STScrap\stabletrack_scraper\orquestador.py`, y busca un
  `python.exe` instalado en el sistema. Esto **NO funcionará** en otra máquina tal
  cual (esa ruta no existe y puede no haber Python instalado).
- Para distribuir de verdad hay que decidir una de estas opciones:
  1. **Empaquetar también el daemon** (`daemon_resultados.py` / `orquestador.py`)
     como su propio .exe con PyInstaller e invocarlo por ruta relativa a la carpeta
     del programa (no hardcodeada).
  2. O mover el daemon a un **VPS** (ver pendientes del proyecto) y que la app solo
     lo consuma por HTTP.
- Mientras eso no se resuelva, el .exe **abre y funciona la interfaz**, pero la parte
  de resultados automáticos dependerá de que el daemon exista en esa ruta.

## Checklist al probar el .exe

- [ ] Abre sin consola negra y muestra el login.
- [ ] Entra como superadmin / dueño / cajero.
- [ ] Se crea `stabletrack.db` y los `.json` **junto al .exe** (no se pierden al reiniciar).
- [ ] Registrar un ticket, cobrar/anular con PIN.
- [ ] Revisar que la moneda mostrada sea la de `MONEDA_BUILD`.
- [ ] (Con daemon disponible) llegan resultados/dividendos.

## Notas técnicas

- **No usar `--onefile`**: rompe la persistencia de datos (carpeta temporal).
- **UPX desactivado** en el `.spec` para evitar falsos positivos de antivirus.
- Si al abrir falla el HTTP, verificar que `curl_cffi` quedó incluido; si no, la app
  cae a `requests` automáticamente.
