# Empaquetado de StableTrack Pro — Notas

Guía para generar el ejecutable (.exe) y lo que falta resolver para poder
distribuirlo a otras máquinas.

## Cómo compilar (rápido)

**Desde el 24 oct 2026 no se compila a mano.** Un solo comando deja las dos
versiones listas para entregar:

```
.venv\Scripts\python.exe empaquetar.py
```

Deja en `entregas/`:

| archivo | qué es |
|---|---|
| `StableTrackPro-<version>.zip` | **producción**. Exige impresora. Es el que se publica y el que va al pendrive. |
| `StableTrackPro-<version>-DEMO.zip` | igual pero **sin exigir impresora**, para probar. Todas sus ventanas dicen "VERSIÓN DEMO". No se entrega a un cliente. |

Lo único que las distingue es `build_info.py`, que el guion escribe antes de
cada compilación y borra al terminar. **No se edita `EXIGIR_IMPRESORA` a mano**:
vale `not ES_DEMO`, y el gate del dinero avisa si alguien vuelve a ponerle un
valor fijo.

Después, para que se pueda descargar de la página:

```
.venv\Scripts\python.exe publicar_en_el_vps.py
```

Sube sólo el de producción (la demo no: el servidor sólo mira nombres con
números, y "1.0.0-DEMO" no lo es), comprueba que llegó entero, que
`/api/version` ya lo anuncia y que el servidor lo entrega con el tamaño
correcto.

Y para comprobar que los paquetes son lo que dicen ser —entrar al `.exe` y leer
qué versión trae dentro, porque las dos carpetas pesan igual y se llaman igual:

```
.venv\Scripts\python.exe auditoria_entregables.py
```

### A mano, si hace falta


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

**Actualizado el 23 oct 2026.** Lo que decía antes esta sección —que el daemon
de resultados tenía una ruta escrita a mano y había que empaquetarlo— ya no
aplica: se tomó la opción 2, el daemon vive en el VPS y la app solo lo consume
por HTTP.

Lo que se encontró y se arregló ese día, probando una instalación limpia:

- **El programa no arrancaba en una máquina nueva.** `init_db()` creaba un
  índice sobre `carreras`, y esa tabla la creaba SOLO el orquestador
  (`SCHEMA_SQL`), que ya no viaja con el cliente. Reventaba con
  `no such table: main.carreras`. Ahora el cajero crea `hipodromos` y
  `carreras`, que son las dos en las que escribe.
- **Ningún código de activación podía funcionar.** La activación era toda
  local: buscaba el código y el cliente en la base de la propia máquina, que
  en una instalación nueva está vacía. Cualquier código, incluido el bueno,
  decía "Código inválido". Ahora se pregunta a `/api/activar` en el servidor.
- **Un código mal tecleado no decía nada.** `validar_codigo_activacion`
  reventaba con `AttributeError` en vez de devolver `None`, y Tkinter se tragaba
  el error: el botón ACTIVAR no hacía nada.

### Lo que el instalador NO tiene que llevar

- **Ninguna base de datos.** Se crea sola y se llena al activarse.
- **Ningún secreto.** La llave del servidor central llega sola con la
  activación. El que instala escribe UNA cosa: su código.
- **STScrap.** El scraper vive en el VPS.

### Lo único que la compilación tiene que saber

`SERVIDOR_CENTRAL_POR_DEFECTO` en `StableTrackPro.py`
(hoy `https://stabletrackpro.com`). Es la dirección a la que pregunta una caja
recién instalada, antes de poder configurar nada. Si se compila para otro
servidor, se cambia ahí.

## Checklist al probar el .exe

- [ ] **En una máquina LIMPIA** (sin `stabletrack.db` y sin config):
      abre, y el código de activación del cliente entra a la primera.
- [ ] Tras activar, en `config.json` aparecen `servidor_central` y
      `servidor_central_token` SIN que nadie los escriba.
- [ ] Un código mal tecleado dice "Código inválido", no se queda mudo.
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
