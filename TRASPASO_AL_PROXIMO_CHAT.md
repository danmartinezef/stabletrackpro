# Traspaso al próximo chat — StableTrack Pro (28 oct 2026)

Este documento cuenta dónde estaba el proyecto al empezar este chat, qué se
hizo, cómo está hoy y qué falta. El próximo chat debe **leerlo entero antes de
tocar nada**, junto con la memoria
(`C:\Users\valen05\.claude\projects\C--Users-valen05-Desktop-stabletrack\memory\MEMORY.md`).

---

## 0. Reglas de trabajo con Danny (no negociables)

- **Arreglar SOLO el error concreto que nombra, buscar la causa y nada más.**
  Cada cambio de más de este chat rompió algo que funcionaba (memoria
  `solo-el-error-que-nombra`). Si ves otra cosa mal, dila y pregunta.
- Nunca reinterpretar una regla de negocio (deuda, cobro, tickets) sin
  confirmarla con él con un ejemplo.
- Probar cada arreglo **en el servidor de prueba** antes de decir que funciona,
  y decir lo que NO se probó.
- Subir a Azure / publicar / reiniciar servicios / borrar datos **solo con su
  permiso explícito en ese turno**. Siempre con respaldo antes.
- Danny prueba TODOS los perfiles (Superadmin, Admin, dueños de varios
  negocios, cajeros de varios negocios) **en el mismo PC**. El programa tiene
  que soportarlo.
- Las fechas y horas que valen son las de **Colombia**.
- Solo importan pistas de **Estados Unidos y Canadá**.
- Nunca mostrar nombres de fuentes (TVG, Stake, TwinSpires) a dueños ni cajeros.
- Nada de pago (el producto es gratis para el cliente).

---

## 1. Cómo estaba el proyecto al empezar este chat (27 oct 2026)

- El sistema ya corría desde **Azure** (VPS Ubuntu 24.04, `20.55.34.81`,
  dominio `stabletrackpro.com` con Caddy y HTTPS), versión ~1.1.14.
- Servicios en Azure: `stabletrack` (servidor central FastAPI,
  `mobile/server.py`, puerto 8100), `st-resultados` (daemon de resultados),
  `st-stake` (lector de Stake con Chrome en Xvfb), `st-twinspires` (lector de
  TwinSpires), `podar-respaldos.timer`, y aparte `elburro` (otro proyecto de
  Danny, `/opt/elburro`).
- El programa de escritorio (Tkinter, `StableTrackPro.py`, empaquetado con
  PyInstaller) trabaja contra ese servidor: la **caja** guarda una copia local
  para vender sin internet; los **paneles** (Superadmin/Admin/Dueño) usan una
  copia que se baja del servidor cada 15 s (`stabletrack_servidor.db`, "espejo").
- Problemas de ese momento: claves que "no entraban", activación de cajas con
  código, cajeros por local, horarios en UTC, y una lista larga de detalles de
  pantallas y avisos.

## 2. Lo que se hizo en este chat (resumen por tema)

**Entrada y cuentas**
- Cajeros entran con usuario y clave (el código de activación es solo del
  dueño, uno por cliente). Una caja por dispositivo; el límite de cajeros lo
  pone el Admin/Superadmin por local.
- «¿Olvidaste tu contraseña?» en computadora y teléfono: pide el usuario y
  avisa a quien corresponde (cajero→su dueño, dueño→su Admin o Superadmin,
  Admin→Superadmin, Superadmin→código por Telegram).
- **1.1.21**: el cajero se busca por su **usuario**, no por el código interno
  de la caja (CAJ001); y si un cajero de otro negocio entra en un PC, el PC
  pasa a ser caja de SU negocio (`/api/caja/cajero/abrir`).

**Bases y copias (la fuente de la mayoría de los desastres de este chat)**
- **1.1.19**: cada entrada usa su base, cada vez (`_base_para_quien_entra`):
  cajero → base de la caja; paneles → copia del servidor. Antes se elegía una
  sola vez al abrir y se mezclaban (Majestic "desaparecía", "Sistema
  deshabilitado", tickets en la base equivocada).
- **1.1.19**: un ticket con código repetido ya no pisa otro en el servidor; la
  caja numera según el servidor (`/api/caja/ultimo_numero`) y renumera si choca.
  (Antes se perdieron 4 tickets del demo.)

**Dinero**
- La deuda es **todo lo pendiente**: generado − pagado, y sigue sumando después
  de un pago. El corte de la víspera del día de cobro solo dice qué parte ya
  estaba vencida (`cuenta_de_local`, `vencido_cliente`). Probado.
- El día de cobro del local se puede poner y cambiar (Superadmin/Admin).

**Carreras y resultados**
- Resultados del servidor a la caja cada 15 s (`/api/caja/resultados`): la caja
  en Colombia no puede preguntarle a la fuente; antes las corridas salían
  "cerradas" sin resultado y no se podía leer el premio al cobrar.
- Dentro de una pista manda el **número** de carrera, no la hora (la 13 nunca
  antes que la 12).
- Cerrar carrera incluye las de **ayer que aún no corren** (Hong Kong 5:45 am
  guardado con la fecha del día anterior).
- Suspender toda una pista (Superadmin/Admin, teléfono y computadora) con UN
  aviso y el rango de carreras.

**Avisos y Telegram**
- Aviso de caja abierta y de **cierre de caja**: los manda el servidor (la caja
  no tiene el Telegram del dueño), con «Local / Caja 001 · nombre del cajero»
  (antes salía el ID 4089 y "Cajero").
- Los avisos del panel del dueño van con SU sesión (antes con la llave de la
  caja del PC → le llegaban a otro negocio).
- El vigilante de fuentes corre **solo en Azure**; la caja ya no avisa al grupo
  técnico. La salud del escritorio se pide al servidor (`/api/caja/salud`).
- El aviso de "vigilando las fuentes" solo sale si algo cambió o el servidor
  estuvo parado > 15 min.
- TwinSpires sin carreras publicadas (madrugada) ya no cuenta como caído.

**Programa de escritorio**
- Cerrar con la X termina el proceso. Abrir varias veces durante una
  actualización ya no lanza varios instaladores (marca `instalando.marca`).
- Hipódromos: la ventana del dueño trae el **catálogo completo** del servidor
  (`/api/caja/hipodromos`, 449). Los permitidos se guardan por negocio en Azure
  (`neg_set(cliente, "hipodromos")`) y la caja los baja.
- Historial del teléfono: los filtros no vuelven a "hoy" cada 15 s.

**Servidor**
- Señales y demás rutas de la caja van comprimidas (gzip): ~7× menos tráfico.
- Kit de mudanza: `VPS/mudanza/llevar_servidor.py` + `montar_desde_mudanza.sh`
  (ver `VPS/MONTAR_VPS.md`, arriba). `VPS/servidor.txt` dice cuál es el
  servidor.

**Datos**
- A pedido de Danny: se borraron TODOS los tickets y pagos de prueba y las
  conexiones de Telegram de los clientes (no las del Superadmin ni Admins).
  Respaldos en `~/st/respaldos/antes-*.db` en Azure.

## 3. Estado HOY

| Dónde | Versión | Nota |
|---|---|---|
| Azure (servidor + página) | **1.1.23** | publicada y corriendo (28 oct, tarde) |
| `entregas/StableTrackPro-1.1.24` | **1.1.24** | la caja baja las suspensiones del teléfono aunque falle la subida — ver si ya se subió |
| PC de Danny | la que tenga | se actualiza sola al abrir (ábrelo UNA vez y espera) |

La 1.1.23 trae (sin subir): catálogo completo de hipódromos, aviso de cierre de
caja al dueño, compresión de las señales, kit de mudanza, `servidor.txt`, la
pista suspendida por su dueño en gris en la caja, y el cartel de los Pick.

Clientes de prueba en Azure: **CLIENTE DEMO** (id 3, usuario dueño `DEMO`,
cajeros DEMOCAJ/DEMOCAJ2/DEMOCAJ3, Admin Luis Vega) y **Grupo Majestic** (id 4,
dueño `burro`, cajeros `valochoa` (Valentina) y Daniela, Admin Valentina Ochoa).
Ningún cliente tiene Telegram conectado ahora (Danny los va a reconectar uno
por uno).

## 3b. Lo que Danny YA comprobó a mano, y lo que NO

**Comprobado por Danny (funciona):**
- Entrar como SUPERADMIN y como dueño DEMO desde la computadora y el teléfono
  (las fallas que vio eran clave mal escrita o sin internet; de ahí el ojito 👁).
- El ojito en los campos de clave.
- «Suspender todas» y «Cerrar todas» en el teléfono del Superadmin/Admin.
- Después de entrar bien (1.1.19), Grupo Majestic aparece y el Admin del demo
  sale como Luis Vega (no "Vendedor 1").
- Los 12 tickets del demo aparecían en el servidor (el problema era que 4
  habían quedado pisados, ya corregido y los datos borrados).
- Entendió y aceptó la diferencia: Telegram del dueño = todos sus locales;
  grupo del local = solo ese local.

**Arreglado pero SIN comprobar por Danny (hay que pedírselo):**
- valochoa (Valentina, Majestic) entra como ella y sus tickets van a burro (1.1.21).
- Aviso de caja abierta y de cierre de caja con «Local / Caja 001 · nombre»,
  al negocio correcto (1.1.19–1.1.23).
- La pista suspendida por su dueño sale gris en la caja de su cajero (1.1.23).
- El cartel de carrera suspendida dice bien qué pasa con los Pick (1.1.23):
  CUALQUIER pata suspendida devuelve el Pick entero (regla de Danny del 4 sep;
  el cálculo ya lo hacía, el cartel decía la regla vieja del "comodín").
- Lista de Hipódromos con el catálogo completo (1.1.23).
- Cerrar carrera muestra Hong Kong de madrugada (1.1.20).
- Resultados de las corridas visibles en la caja (1.1.18).
- Deuda: sigue sumando después de un pago (1.1.19).
- Salud de la computadora con el daemon de resultados en verde y sin avisos
  de la caja al grupo técnico (1.1.22).
- Día de cobro del local editable; historial del teléfono no vuelve a "hoy".
- Telegram de cada dueño/local: Danny lo va a reconectar uno por uno.

## 3c. Reglas de negocio que Danny dejó claras (28 oct 2026) — respetarlas

- **SUSPENDER una carrera es IRREVERSIBLE**: se devuelve el dinero de sus
  tickets (y los Pick que la incluyen, ver §4 sobre explorar esa regla).
- **CERRAR una carrera es REVERSIBLE**: solo deja de recibir apuestas; no se
  devuelve nada y los tickets siguen. Danny tiene que poder **volver a abrirla**
  si todavía no ha arrancado. **HOY NO EXISTE reabrir** (ni en computadora ni
  en teléfono): hay que crearlo (ver §4).
- El cartel de carrera suspendida es **uno solo**, la suspenda quien la
  suspenda (fuente, Superadmin, Admin o dueño). Desde la 1.1.23 la caja usa el
  mismo cartel para todas. Si explica qué hacer con los tickets, debe estar bien
  escrito y ordenado.
- **Eliminar por completo los incentivos/comisiones de los cajeros por tickets
  vendidos**: solo existe la venta normal. HOY TODAVÍA EXISTEN (configuración
  del dueño "incentivo", `comision_cajeros`, `comision_monto`,
  `comision_de_cajero`, la ficha del cajero muestra "comisión", el teléfono
  tiene incentivo en Configuración). Quitarlo de pantallas, cálculos, cierres
  de caja y tickets, sin romper la plata del dueño (ver §4).

## 3d. Lógica de pago de tickets — qué está comprobado

`verificar_dinero.py` (corre en cada commit) comprueba, y pasa:
- Ganador/Place/Show pagan el dividendo oficial por $1 × lo apostado.
- Las exóticas (exacta, trifecta, superfecta) pagan SOLO la combinación que se dio.
- Los Pick exigen TODAS las patas; si retiran el caballo en la 1ª pata se devuelve.
- Borrar un ticket le quita su comisión a la deuda; anular NO (sigue pagando
  comisión, regla de Danny).
- Cuadre de caja: pagado + en caja = apostado − devuelto.

Reglas en el código que NO tienen prueba automática (revisar a mano):
- Pata de Pick suspendida → se devuelve el Pick entero (`_resultado_pick`).
- Cambio de superficie después de cerrar → esa pata del Pick vale para todos
  ("all win", `_cambio_de_superficie`).
- Retiro en una pata que no es la 1ª → pasa al favorito (`_favorito_de_pata`).
- Suspensión del dueño en UN local: devuelve solo los tickets de ese local.
- Premio de la caja leído de los resultados que baja del servidor
  (`/api/caja/resultados`, 1.1.18): probado con un ganador; falta con exóticas
  y picks en vivo.

## 4. Lo que FALTA (en orden)

0. **Suspender desde el TELÉFONO del dueño no le llegaba a su cajero** —
   ARREGLADO en 1.1.24, falta que Danny lo compruebe. Lo que se vio en los
   datos: el teléfono SÍ guardó bien la suspensión en Azure (`db:…|c4`, Le Mans,
   04:22 de Colombia); la de la computadora (04:26) se escribe directo en el PC.
   La caja, cada 30 s (`_sincronizar_cierres`), primero SUBÍA sus cierres y
   después BAJABA los del servidor; si la subida fallaba (el error se tragaba)
   la bajada no se hacía. Ahora van por separado y el fallo queda en
   `errores.log` ("subir cierres/suspensiones" / "bajar ..."). Si Danny lo
   vuelve a ver, mirar ese log primero.
0b. **Crear "Reabrir carrera"** (cerrada, no suspendida; solo si no ha
   arrancado), para Superadmin/Admin (global) y dueño (sus locales), en
   computadora y teléfono. Borra la clave del cierre en
   `cierres_manuales.json` / `cierres_locales.json` y la caja la vuelve a vender.
0c. **Quitar los incentivos de cajeros** (ver §3c).

1. **Subir la 1.1.24** si todavía no está (pedir permiso). Procedimiento en §5.
2. **Telegram que no se guarda**: Danny conectó burro desde el teléfono y en
   Azure no quedó. Causa probable: el token del enlace se guarda en memoria
   (`_TOKENS_TG` en `mobile/server.py`) y se pierde si el servidor se reinicia
   entre "abrir enlace" y "Ya pulsé Start" (hoy se reinició muchas veces). Arreglo
   sugerido: en `tg_capturar`, si no está en memoria, buscar el último
   `tg_pend_*` de esa marca en `negocio_config` (cliente 0). Verificar con Danny
   conectando de nuevo.
3. **Verificar con Danny, en vivo** (nada de esto se pudo probar con carreras
   reales): valochoa entra como Valentina y sus tickets van a burro; avisos de
   apertura/cierre llegan al negocio correcto; resultados aparecen en la caja;
   Cerrar carrera muestra Hong Kong; deuda suma bien después de un pago.
4. **Kit de mudanza**: escrito y revisado, pero **nunca corrido** contra un VPS
   real. Probarlo en un VPS de prueba antes de depender de él.
5. **Respaldo fuera del disco**: la salud dice que las copias diarias están en
   el mismo disco de Azure. Existe `VPS/traer_respaldo.ps1` (tarea programada
   en el PC de Danny) — comprobar si corre y, si corre, que la salud lo sepa.
6. **Decisiones que esperan a Danny** (no hacer sin su sí):
   - unir Pagos y Cobranza en el teléfono;
   - apagar el servidor de 2 a 5 am (ahorra ~US$10–12/mes; riesgo con pistas
     de la costa oeste y Hong Kong);
   - que los paneles lean directo de Azure sin copia local.
   - **EXPLORAR (sin cambiar nada hasta que Danny decida): qué hacer con un
     Pick cuando se suspende una de sus patas.** Danny (28 oct 2026): *"no
     habíamos dicho que al dueño de la banca no le conviene eso de devolver
     todo el dinero? La verdad no estoy tan seguro de que sea lo correcto"*.
     Historia: hasta el 19 ago se devolvía; el 19 ago se pasó a "comodín" (1 o
     2 patas anuladas se dan por acertadas, 3 o más devuelven); el 4 sep Danny
     pidió "la forma que menos le cuesta al local" y se volvió a **devolver el
     Pick entero** (es lo que hace hoy el cálculo, `_resultado_pick` en
     `StableTrackPro.py`, y lo que dice el cartel desde la 1.1.23). El argumento
     de entonces está en el comentario de `_resultado_pick`: con comodín el
     local paga el dividendo publicado (no hay pozo que se reparta), y si la
     carrera SÍ corrió y solo se suspendió en un local, el apostador se lleva
     una pata regalada y cobra entero. A explorar con él: qué hacen las bancas
     de verdad, cuánto le cuesta cada opción al dueño con números de ejemplo, y
     si hay una tercera vía (p. ej. comodín solo si la carrera NO corrió en el
     hipódromo, devolución si la suspendió solo el local).
7. **Volver a exigir impresora** al terminar las pruebas:
   `MODO_PRUEBA_SIN_IMPRESORA = False` en `StableTrackPro.py`.
8. **Azure**: el crédito gratis vence ~21 nov 2026. Danny tiene que pasar a pago
   o mudarse antes (lo hace él).
9. Opcional: TwinSpires en Azure no tiene pantalla para su Chrome de respaldo
   (`st-twinspires.service` sin `xvfb-run`); hoy no hace falta porque lee por
   HTTP, pero si el sitio cambia, el respaldo no abre.
10. Actualizar la lista de pruebas (artifact
    https://claude.ai/artifact/1ti6DKzC6eLW4zCBUjgSGU) con lo de 1.1.19–1.1.23.

## 5. Cómo se trabaja (comandos)

- Código en el worktree `C:\Users\valen05\Desktop\stabletrack\.claude\worktrees\stabletrakpro-schema-init-f42070`
  (rama `claude/stabletrakpro-schema-init-f42070`); se junta a `master` en
  `C:\Users\valen05\Desktop\stabletrack` con `git merge --ff-only`. El acceso
  directo de Danny abre master.
- Commit: el hook corre `verificar_dinero.py` y `verificar_pantalla.py` (borrar
  antes `stabletrack.db` y `.superadmin_flags.json` del worktree).
- Armar: `.venv\Scripts\python.exe empaquetar.py` y `auditoria_entregables.py`
  (en master). Subir `VERSION_APP` antes.
- Subir a Azure (con permiso): respaldo de los archivos en
  `~/st/respaldos/antes-X.Y.Z-fecha/`, `scp` de `StableTrackPro.py`,
  `mobile/server.py`, `mobile/static/{app.js,index.html,style.css}` (y
  `STScrap/...` si cambió), `py_compile`, `sudo systemctl restart stabletrack`,
  comprobar `is-active` y que no haya `Traceback`. Luego
  `python publicar_en_el_vps.py`.
- Llave SSH: `C:\Users\valen05\.ssh\stabletrack_key.pem`, `azureuser@20.55.34.81`.
- Servidor de prueba local: `python VPS/mundo_de_prueba.py .` desde el worktree.
  Crea un mundo en `%TEMP%\st_mundo_de_prueba` (puerto 8124; dueños
  `dueno_a`/`clave-dueno-A` y `dueno_b`/`clave-dueno-B`; `SUPERADMIN`/
  `Clave-SA-de-prueba-1`; llaves de caja en `ids.json`; el Telegram no sale,
  se escribe en `servidor\telegram_enviado.txt`). Para que tome código nuevo:
  parar el proceso del puerto 8124, copiar `StableTrackPro.py` y
  `mobile/server.py` a `%TEMP%\st_mundo_de_prueba\servidor\` y volver a
  correrlo. Se apoya en `auditoria_servidor_y_caja.py`.
- En el PC de Danny el programa instalado está en
  `%LOCALAPPDATA%\Programs\StableTrack Pro` (base de la caja `stabletrack.db`,
  copia de paneles `stabletrack_servidor.db`), y su configuración en
  `%APPDATA%\StableTrackPro` (tiene llaves: no leerla ni mostrarla).
- Si una actualización deja la instalación a medias: cerrar el programa y copiar
  `entregas\StableTrackPro-X.Y.Z\StableTrackPro\*` encima de la instalación.
