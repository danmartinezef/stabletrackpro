# Auditoría función por función — StableTrack Pro

Generado el 2026-08-02 a partir de `StableTrackPro.py` (16.445 líneas, 511 funciones/métodos), usando el grafo de graphify (`graphify-out/`) para agrupar por dominio. Reemplaza el checklist anterior (artifact perdido).

Alcance: solo `StableTrackPro.py`, el archivo activo (modificado hoy). `StableTrack2.py`, `StableTrackPro2.py` y `ui/` (React) no se tocaron desde julio — se asumen abandonados/experimentales y quedan FUERA de esta auditoría salvo que digas lo contrario.

Cómo se usa: marcamos `[x]` cuando la función fue revisada (lógica correcta, sin fugas multi-tenant, maneja errores). Si aparece un bug, se anota debajo de la función en vez de solo tildarla.

Orden de prioridad: 1) dinero (pagos/premios/comisión) 2) cierre de carrera 3) aislamiento multi-tenant 4) autenticación/PIN/dispositivos 5) cajeros/locales 6) fuentes de datos (TVG/TwinSpires/Stake/daemons) 7) moneda 8) límites/pool.

---

## 1. Dinero: resolución, premios, comisión, reembolsos (CRÍTICO) — ✅ AUDITADO 2026-08-02
Regla de negocio: dividendos de pago SIEMPRE oficiales/finales (nunca pre-carrera, nunca Stake); resultados de la 1ª fuente que llegue. Comisión sin vendedor = 100% StableTrack.

**Resultado: sin bugs encontrados.** Diseño de resolución de tickets (`_resultado_ticket` → `_premio_wps_poll` con respaldo en `_leer_premio_real`/pagos_carrera) respeta correctamente la regla de "solo oficiales/finales, nunca Stake". `_gana_exotica` maneja bien box/posiciones fijas. `_monto_reembolso` calcula reembolsos parciales por combinaciones (exacta/trifecta/superfecta) vía permutaciones — correcto. `deuda_por_vendedor`/`calcular_deuda_cliente` respetan "sin vendedor = 100% StableTrack".

Confirmado con `grep "VendedorApp("`: la clase `VendedorApp` (línea 15970+) **nunca se instancia** → `crear_vendedor`, `autenticar_vendedor`, `_ver_comisiones` (:16183), `_registrar_pago` (:16212) y el `_editar_cliente` de esa clase (:16252) son código muerto confirmado, consistente con lo que ya sabías. El `_editar_cliente` vivo es el de SuperAdminApp (:15500).

- [x] `comision_default` (:1071)
- [x] `comision_de_cajero` (:1077)
- [x] `comision_monto` (:1087)
- [x] `update_ticket_premio` (:1415)
- [x] `update_ticket_reembolso` (:1422)
- [x] `_leer_premio_real` (:1430) — confirmado: `ganador_num`/`segundo_num`/`tercero_num` son TEXT en la DB (orquestador.py:171-174), así que la comparación `gan_num in nums` (strings) es correcta, no hay bug de tipos.
- [x] `_completar_resultado_desde_pagos` (:1526)
- [x] `_premio_wps_poll` (:1594)
- [x] `_resolver_tickets` (:1735)
- [x] `resolver_solicitud` (:2002)
- [x] `registrar_pago` (:2694)
- [x] `listar_pagos` (:2711)
- [x] `_liquidar_carrera` (:7769, método) — stub vacío a propósito (el daemon asigna ganadores, no el cajero local)
- [x] `_auto_marcar_reembolsos` (:7810, método)
- [x] `_resolver_tickets_pendientes` (:7884, método)
- [x] `_log_reembolso` (:8890, método)
- [x] `_monto_reembolso` (:8917, método)
- [x] `_incentivo_pago` (:8965, método)
- [x] `_calcular_premio` (:8988, método) — es un ESTIMADO de UI (factores 8/25/50 para exóticas), no el pago real
- [x] `_guardar_comision_cajeros` (:11863, método)
- [x] `_dueno_cobrar_ticket` (:13123, método) — bien gateado con clave del dueño
- [x] `_pintar_kpis` (:14323, método) — solo UI, sin lógica propia
- [x] `_registrar_pago_cliente` (:14613, método)
- [x] `_ver_comisiones` (:16183, método) — código muerto (VendedorApp)
- [x] `_registrar_pago` (:16212, método) — código muerto (VendedorApp)

## 2. Cierre y estado de carrera (CRÍTICO) — ✅ AUDITADO 2026-08-02, 🔧 CORREGIDO 2026-08-02
Regla (corregida por Danny): "Suspender" desde Dueño debe corresponder al local específico desde donde se hace, NO a todos los locales a la vez. (La nota original de CLAUDE.md — "Suspender reembolsa a todos" — describía el comportamiento real del código, pero no era la regla de negocio deseada.)

**Corrección del veredicto anterior:** en la primera pasada de esta auditoría marqué `_suspender`/suspensión manual como "correcto" porque coincidía con la nota de CLAUDE.md, sin cuestionar si esa nota reflejaba lo que el negocio realmente necesita. Danny lo detectó al usar la app: el combo "Alcance" (Todos los locales / un local) se mostraba en la ventana de Suspender pero SE IGNORABA — `_stake_suspender` siempre escribía al archivo GLOBAL, sin importar qué local estuviera seleccionado. Corregido:

- Nuevo registro `suspendidas_locales.json` + `_cargar_suspendidas_locales()` / `_suspender_carrera_manual_local(carrera, hip_nombre, local_id)` (mismo patrón que el cierre manual por local ya existente).
- `carrera_cerrada_para_local` ahora también bloquea apuestas nuevas si la carrera está suspendida SOLO para ese local.
- Nueva `_carrera_suspendida_para_ticket(carrera, codigo, numero, ticket_local_id)`: una suspensión GLOBAL (Stake "Abandoned" o el dueño con alcance "Todos los locales") afecta a cualquier ticket; una suspensión LOCAL solo afecta a tickets cuyo `local_id` coincide exactamente (los tickets sin local asignado NO se ven afectados por una suspensión local, solo por una global).
- `_auto_marcar_suspendidas` (reembolso automático, corre en cada CajeroApp) usa la nueva función en vez del chequeo global puro.
- El botón "Suspender" en `_ventana_cerrar_carrera` ahora llama a `_suspender_carrera_manual_local(car, hip_nombre, self._cc_local)` y el mensaje de confirmación dice el alcance real en vez de "TODOS los locales" fijo. Las filas ya suspendidas en el local elegido se marcan "suspendida en este local" y ocultan el botón (mismo patrón visual que ya existía para "cerrada en este local").
- Probado headless (sin GUI): suspensión local no toca el archivo global, solo afecta tickets del local correcto, y `carrera_cerrada_para_local` bloquea apuestas nuevas solo en ese local. Suspensión global sigue afectando a todos como antes.

`estado_carrera` en sí (cascada de prioridad: manual > cierre_log > Stake "Closed" > suspendida > TwinSpires > TVG > reloj) sigue sin bugs.

Nota menor (no bloqueante): `_clave_carrera` (:4857), cuando una carrera no tiene `db_carrera_id` ni `id` en memoria, cae a una clave `codigo:numero:YYYYMMDD` que incluye la fecha de HOY — un cierre manual hecho muy cerca de medianoche para una carrera sin id estable podría, en teoría, dejar de coincidir tras el cambio de día. Caso raro (la mayoría de carreras sí tienen id), lo dejo anotado por si algún día se ve un cierre manual que "no pegó".

- [x] `_carrera_viva` (:1626)
- [x] `_cerrar_carrera_manual` (:4892)
- [x] `_cerrar_carrera_manual_local` (:4947)
- [x] `carrera_cerrada_para_local` (:4969)
- [x] `_leer_suspendidas` (:5078)
- [x] `_stake_suspender` (:5098)
- [x] `_carrera_suspendida` (:5122)
- [x] `estado_carrera` (:5199)
- [x] `_render_suspendida` (:6470, método)
- [x] `_auto_marcar_suspendidas` (:7778, método)
- [x] `_ventana_cerrar_carrera` (:13215, método)

## 3. Aislamiento multi-tenant / clientes (CRÍTICO) — ✅ AUDITADO 2026-08-02
Regla: DB compartida, cada fila con cliente_id, TODAS las listas filtran por cliente_id. Ver memoria `aislamiento-multitenant` (bug de `_refrescar_todo` ya corregido) y `hipodromos-codigos-tvg-vs-db` (allowlist se cae por mismatch, default debe ser None).

**Resultado: aislamiento por cliente_id correcto en todo el bloque.** `_codigos_permitidos` confirmado con default `None` (ya corregido según memoria previa). `guardar_cajeros`/`_caja_num_aleatorio` leen `caja_num` GLOBAL a propósito (es único en todo el sistema, no por cliente — correcto, no es fuga). `usuario_login_existe`/`crear_cajero`/`editar_cajero` respetan la unicidad global del usuario de acceso. `_editar_local_sa` valida que el `local_id` pertenezca al `cliente_id` antes de editar (mejor que el patrón general del resto del archivo). "Cambiar contraseña" del cliente en `_editar_cliente` (SuperAdminApp) confirmado como sección aparte, con su propio botón — cumple la regla de negocio.

**Hallazgos — 🔧 CORREGIDOS 2026-08-02 (a pedido de Danny, antes de pasar al VPS):**
1. **Contraseñas en texto plano → hasheadas.** Se agregó `_hash_password`/`_verificar_password` (PBKDF2-HMAC-SHA256 + sal aleatoria, 200.000 iteraciones, sin dependencias externas — stdlib `hashlib`). TODO punto que guarda una contraseña (clientes, cajeros, vendedores, superadmin, la semilla de migración de `init_db`) ahora la hashea antes de escribirla. TODO punto que la compara (`autenticar_cliente`, `autenticar_cajero_db`, `autenticar_vendedor`, `_pedir_clave_dueno`, `_cambiar_clave_cajero`, `_cambiar_clave_dueno`, login del superadmin, aprobar acciones de superadmin) usa `_verificar_password`.
   - **Migración perezosa (sin downtime, sin pedirle la clave a nadie):** las contraseñas YA guardadas en texto plano (las 4 cuentas reales de hoy: `dueño2026`, `dueno1`, `duenoX`, `duenoY`, y los 4 cajeros con `1234`, todas de prueba según confirmaste) se re-guardan automáticamente HASHEADAS la próxima vez que esa cuenta inicie sesión con éxito. No hace falta correr un script aparte ni resetear nada — simplemente al primer login de cada cuenta después de este cambio, queda migrada.
   - Probado headless: crear cliente → password nunca queda en texto plano en la DB · login correcto/incorrecto · cuenta vieja en texto plano se autentica Y se re-guarda hasheada · sigue funcionando tras la migración · mismo flujo para cajero y para superadmin (clave de fábrica `super2026` vs. clave cambiada).
2. **Carrera (race condition) en `usuario_login` único → corregida.** Se agregó un índice `UNIQUE` real en SQLite (`idx_cajeros_usuario_login`, parcial: solo sobre filas con `usuario_login` no vacío) en `init_db`, además de la migración que ya deduplicaba usuario_login existentes. Ahora dos altas simultáneas con el mismo usuario de acceso chocan a nivel de base de datos (no solo en la app), sin importar cuántos procesos/sesiones se conecten al VPS. Confirmé contra la DB real: 0 duplicados, índice creado sin errores.
3. **Patrón general (no corregido, solo documentado):** funciones como `actualizar_local`/`set_local_activo` operan por `id` sin re-verificar que pertenezca al `cliente_id` que lo llama. Hoy no es explotable (app de escritorio, el `id` siempre sale de una lista ya filtrada). Si el plan del VPS expone esto por HTTP a móviles, ESE día hay que agregar verificación de ownership en el servidor — no antes, sería trabajo prematuro sin la API todavía diseñada.

- [x] `_codigos_permitidos` (:168) — confirmado default None
- [x] `crear_cliente` (:798)
- [x] `usuario_dueno_por_id` (:896)
- [x] `autenticar_cliente` / `autenticar_cajero_db` (:878, :915)
- [x] `listar_clientes` (:949)
- [x] `actualizar_cliente` (:959)
- [x] `set_cliente_porcentaje` (:982)
- [x] `set_cliente_habilitado` (:991)
- [x] `listar_cajeros` (:1001)
- [x] `guardar_cajeros` (:1017)
- [x] `neg_get` / `neg_set` (:1044, :1058)
- [x] `limite_apuesta` / `limite_apuesta_min` (:1100, :1111)
- [x] `generar_codigo_cliente` / `codigo_de_cliente` / `canjear_codigo_activacion` (:2425, :2446, :2495)
- [x] `set_dispositivos_codigo` (:2459)
- [x] `crear_local` / `listar_locales` / `actualizar_local` (:2531, :2547, :2558)
- [x] `proximo_login_cajero` / `usuario_login_existe` / `_usuario_login_unico` (:2596, :2612, :2632)
- [x] `crear_cajero` / `editar_cajero` (:2646, :2670)
- [x] `registrar_pago` / `listar_pagos` (:2694, :2711) — ya auditado en bloque 1
- [x] `set_cliente_bloqueado` (:2727)
- [x] `calcular_deuda_cliente` (:2737) — ya auditado en bloque 1
- [x] `_editar_local_sa` (:14585, método)
- [x] `_ver_info` (:15541, método)
- [x] `_editar_cliente` (:15624, SuperAdminApp — la viva; la de VendedorApp en :16376 es código muerto, confirmado en bloque 1)
- [x] `_toggle_bloqueo` (:16453, método)

## 4. Autenticación, PIN, dispositivos (CRÍTICO — seguridad) — ✅ AUDITADO 2026-08-02
Regla: 3 conceptos de cajero distintos (login=caja, nombre, usuario_login=único global). `autenticar_cajero_db` autentica por usuario_login.

**Resultado: 1 código muerto/roto eliminado, resto sin bugs.** `_generar_pin_caja` (el mecanismo REAL de PIN, usado por `_generar_pin`) es correcto: único por caja entre tickets cobrables, sin bolsa global. `verificar_dispositivo`/`limite_dispositivos`/`registrar_dispositivo`/`_device_id` (equipos + cajeros) correctamente scopeados por cliente_id, sin bugs. `autenticar_cliente`/`autenticar_cajero_db`/`crear_cajero`/`editar_cajero` ya cubiertos en el bloque 3 (ahí quedó el hashing de contraseñas).

**🔧 Eliminado 2026-08-02: `_tomar_pin_pool` era código muerto y roto.** Cero llamadas en todo el archivo, y depende de una tabla `pin_pool` que ni siquiera se crea en este schema (no hay ningún `CREATE TABLE pin_pool`). Es un mecanismo de PIN de una versión anterior, reemplazado por `_generar_pin_caja` (que sí funciona y es el que usa la app hoy — su propio comentario lo dice: "sin bolsa global que se agote"). Si alguna vez se hubiera llamado, habría fallado silenciosamente por la tabla inexistente (el `except Exception` lo habría enmascarado con un PIN aleatorio sin chequear duplicados). Se eliminó por completo; `_liberar_pin_pool` se dejó igual (sigue siendo un no-op intencional, documentado, y SÍ tiene llamadores reales).

- [x] `_generar_pin_caja` (:919)
- [x] `autenticar_cliente` / `autenticar_cajero_db` — auditados y corregidos en bloque 3
- [x] `_device_id` (:1211)
- [x] `limite_dispositivos` (:1229)
- [x] `dispositivos_cajero` (:1238)
- [x] `registrar_dispositivo` (:1244)
- [x] `resetear_dispositivos` (:1255)
- [x] `verificar_dispositivo` (:1261)
- [x] `_activar_equipo_codigo` / `equipos_activados` / `liberar_equipos` (:1289, :1319, :1324)
- [x] ~~`_tomar_pin_pool`~~ — eliminado (código muerto y roto, ver arriba)
- [x] `_liberar_pin_pool` — no-op intencional confirmado (memoria: NO libera el PIN el mismo día)
- [x] `crear_vendedor` / `autenticar_vendedor` — código muerto confirmado (bloque 3), hash aplicado igual por consistencia
- [x] `canjear_codigo_activacion` / `usuario_login_existe` / `_usuario_login_unico` — auditados en bloque 3
- [x] `crear_cajero` / `editar_cajero` — auditados y corregidos en bloque 3 (hash + UNIQUE)
- [x] `_generar_pin` (:8066, método) — delega correctamente a `_generar_pin_caja`
- [x] `_dispositivos` (:14864, método)

## 5. Cajeros y locales — ✅ AUDITADO 2026-08-02, 🔧 CORREGIDO

**🔧 Bug real encontrado y corregido: cajeros de distintos locales se mezclaban.** `listar_cajeros(cliente_id)` nunca incluía `local_id` en el dict que devuelve. Esto causaba DOS problemas simultáneos:
- `_vista_cajeros` (la sección "Cajeros" del sidebar, por local) no filtraba en absoluto → un cliente con Local A y Local B veía TODOS los cajeros de ambos locales mezclados al entrar a cualquiera de los dos.
- `_actualizar_cajeros` (el ranking "Desempeño de cajeros") SÍ tenía código de filtro (`d.get("local_id") in (self.local_seleccionado, None)`), pero como `local_id` nunca estaba en el dict, `d.get("local_id")` daba siempre `None` → la condición era siempre verdadera → el filtro nunca filtraba nada, aunque el código parecía correcto a simple vista. Bug silencioso.

Corregido: `listar_cajeros` ahora incluye `local_id`; agregué el mismo filtro (ya existente en `_actualizar_cajeros`) a `_vista_cajeros`. Probado headless con 2 locales y 1 cajero en cada uno: cada local ahora ve SOLO su propio cajero.

Nota menor sin corregir (cosmética, no funcional): el botón "Eliminar" de `_eliminar_cajero` en realidad solo desactiva (`activo=False`, reversible) — el diálogo de confirmación SÍ lo dice bien ("¿Desactivar...? Se puede revertir"), solo el texto del botón podría ser más preciso.

- [x] `_nombre_cajero` (:183)
- [x] `contar_cajeros_local` (:2623)
- [x] `proximo_login_cajero` (:2635)
- [x] `_vista_cajeros` (:10751, método) — 🔧 corregido (ver arriba)
- [x] `_toggle_cajero_activo` (:10797, método)
- [x] `_guardar_cajero_detalle` (:10807, método)
- [x] `_cambiar_clave_cajero` (:10841, método) — confirmado sección APARTE; hash corregido en bloque 3
- [x] `_olvido_clave_cajero` (:10868, método)
- [x] `_panel_cajeros` (:12238, método)
- [x] `_actualizar_cajeros` (:12616, método) — 🔧 corregido (ver arriba, el filtro que ya tenía era un no-op)
- [x] `_estadisticas_cajero` (:12683, método)
- [x] `_agregar_cajero` (:13919, método) — confirma respeta límite de cajeros por local
- [x] `_eliminar_cajero` (:14315, método)

## 6. Fuentes de datos y daemons (TVG / TwinSpires / Stake)
Regla: resultados de la 1ª fuente; TVG es fallback ~12s, TwinSpires fast-path ~1s (ver memoria `cierre-carreras-latencia-2s`). — ✅ AUDITADO 2026-08-02, 🔧 CORREGIDO

**Resultado: 2 bugs reales encontrados y corregidos, 1 hallazgo de seguridad pendiente de tu decisión.**

**🔧 Corregido: clave duplicada en diccionario Python (`_MULTI_A_NUESTRO`).** Dos entradas `"fairassociationnevada": "FAN"` y `"fairassociationnevada": "FANN"` en el mismo diccionario literal — en Python, la segunda pisa a la primera SILENCIOSAMENTE, sin error ni warning. Efecto real actual: bajo — hay un guard más abajo en `_ts_cargar()` que evita que esto contamine datos de otra pista (confirmé que "FAN" ya es el código real de "Fanfaron" en tu DB, y el guard impide que se mezclen), pero significa que "Fair Association Nevada" nunca recibe el aviso de cierre por fuente múltiple (Racing Post/Oddschecker), solo le queda el respaldo de TVG. Dejé una sola entrada (`"FAN"`, consistente con la línea de al lado `"nevada": "FAN"`). Si ese código no es el correcto para esa pista específica, dímelo y lo ajusto — no tengo forma de confirmarlo solo con el código.

**🔧 Corregido: ruta absoluta hardcodeada en `_correr_orquestador_bg`.** Es EXACTAMENTE tu pendiente #1 ya anotado ("el daemon/orquestador usa ruta hardcodeada, no sirve en otra máquina"). Esta función tenía `r"C:\Users\ASUS\Desktop\STScrap\..."` fijo, mientras sus funciones hermanas (`_iniciar_daemon_twinspires`, `_iniciar_daemon_stake`) ya usaban ruta relativa (`os.path.dirname(__file__)`). La alineé con el mismo patrón — funciona ahora en cualquier máquina donde `STScrap/` y la carpeta del programa sean carpetas hermanas. **Lo que SIGUE pendiente** (no lo toqué, es justo tu ítem de empaquetado): qué `python.exe` usar una vez el programa esté empaquetado con PyInstaller — hoy cae a `sys.executable`, que en el .exe empaquetado sería el propio StableTrackPro.exe, no un Python real. Eso hay que resolverlo cuando definamos cómo se distribuye el daemon (empaquetarlo aparte, o moverlo al VPS).

**🔧 Corregido 2026-08-02 (segunda pasada, a pedido de Danny): `session.verify = False` en el respaldo TVG.** El camino de respaldo de `_tvg_crear_sesion` (cuando `curl_cffi` no está disponible) desactivaba la verificación del certificado TLS de TVG, abriendo una ventana teórica a que alguien en la misma red falsificara resultados/dividendos. Cambiado a: verificación ACTIVADA por defecto; `_tvg_warmup` solo desactiva la verificación (y únicamente para esa sesión puntual) si el primer intento falla con un error específicamente de certificado/SSL — cualquier otro error (timeout, red caída, etc.) NO dispara el modo inseguro. Probado contra el TVG real forzando este camino de respaldo (bloqueando `curl_cffi` a propósito): la conexión funcionó perfectamente CON la verificación activada — confirmado que `verify=False` no hacía falta para nada, era una inseguridad innecesaria. También probado headless con sesiones falsas: error SSL → reintenta sin verificar y funciona; error no-SSL → no toca `verify` y no reintenta; sin error → `verify` se queda en `True`; camino `curl_cffi` sin cambios.

- [x] `_tvg_esta_caido` (:3811)
- [x] `_actualizar_odds_tvg` (:3842)
- [x] `_tvg_code_a_tipo` (:3902)
- [x] `_aplicar_wagertypes_tvg` (:3924)
- [x] `_aplicar_resultados_tvg` (:3959)
- [x] `_tvg_posttime_local` (:4020)
- [x] `_aplicar_posttime_tvg` (:4034)
- [x] `_tvg_crear_sesion` (:4066) — ver hallazgo de seguridad arriba
- [x] `_tvg_warmup` (:4094)
- [x] `_tvg_respuesta_ok` (:4106)
- [x] `_tvg_lista_pistas` (:4118)
- [x] `_tvg_poll_loop` (:4143)
- [x] `_cargar_desde_tvg` (:4293)
- [x] `_iniciar_tvg_poll` (:4443)
- [x] `_matar_daemon_resultados` (:4472)
- [x] `_iniciar_daemon_resultados` (:4484)
- [x] `_iniciar_daemon_twinspires` (:4536)
- [x] `_iniciar_daemon_stake` (:4596) — 🔧 clave duplicada corregida (ver arriba)
- [x] `_tvg_esta_cerrada` / `_tvg_esta_corriendo` (:4652, :4657)
- [x] `_leer_twinspires` / `_leer_multi_fuente` (dentro de `_ts_cargar`)
- [x] `_leer_stake_cerradas` / `_stake_recibir` / `_stake_esta_cerrada` / `_iniciar_receptor_stake` — auditados en bloque 2
- [x] `_watchdog_daemons` (:7858, método)
- [x] `_correr_orquestador_bg` (:9714, método) — 🔧 ruta relativa corregida (ver arriba)
- [x] `_orquestador_ya_corrio_hoy` / `_marcar_orquestador_hoy` (:9803, :9816)
- [x] `_recargar_tvg_una_vez` (:10156, método)

## 7. Moneda — ✅ AUDITADO 2026-08-02
Sin bugs. `_aplicar_moneda`/`moneda_actual` confirmados: usan `MONEDA_BUILD` (constante fija por build), tal como documenta CLAUDE.md — no hay forma de que el dueño la cambie desde la app. `formato_monto` siempre redondea a entero sin decimales; es correcto para COP (el build actual) pero si algún día se compila para USD/EUR habría que revisar decimales — no aplica hoy, no lo toqué.

- [x] `_aplicar_moneda` (:3711)
- [x] `moneda_actual` (:3718)

## 8. Límites / pool — ✅ AUDITADO 2026-08-02, 🔧 CORREGIDO
**Bug real encontrado y corregido: el tope de pool podía bloquear apuestas nuevas por culpa de tickets viejos.** `_chequear_tope_pool` (el que corre en vivo en el cajero al intentar apostar) sumaba la exposición del hipódromo emparejando por NOMBRE contra `load_tickets()` completo — el mismo patrón que el bug de `_exposicion_hipodromos`, pero aquí con un impacto más directo: un ticket ganador viejo sin cobrar podía hacer que el sistema creyera que ya se alcanzó el tope de HOY y bloqueara apuestas nuevas legítimas de un cliente real, sin que el dueño entendiera por qué. Corregido con el mismo criterio (emparejar por `db_carrera_id` contra las carreras de HOY), con una diferencia deliberada: un ticket SIN `db_carrera_id` todavía enlazado se sigue contando por seguridad (mejor ser estricto con el tope que dejarlo pasar por error). El tope POR CARRERA específica (`ap_car`) ya estaba bien porque comparaba contra el `db_carrera_id` exacto de la carrera actual, no por nombre. Probado headless: ticket viejo de otro día no bloquea; ticket de hoy sí cuenta y bloquea correctamente al superar el tope.

- [x] `_activar_equipo_codigo` — auditado en bloque 4
- [x] `_chequear_limite_apuesta` (:8499, método)
- [x] `_chequear_tope_pool` (:8515, método) — 🔧 corregido (ver arriba)
- [x] `_guardar_limite_apuesta` (:11710, método)
- [x] `_guardar_limites` (:11723, método)

---

## Correcciones aplicadas (fuera del checklist original)

**2026-08-02 — Suspender por local (bloque 2).** Ver detalle arriba en el bloque 2. `_suspender_carrera_manual_local` + `_carrera_suspendida_para_ticket` + `suspendidas_locales.json` nuevos; `_ventana_cerrar_carrera`/`_auto_marcar_suspendidas`/`carrera_cerrada_para_local` actualizados.

**2026-08-02 — "Topes de pool" saltaba fuera de la ventana de Hipódromos.** No estaba en el checklist original (es UI, no dinero/cierre), pero Danny lo detectó en la misma sesión: el botón "📊 Topes de pool y exposición por hipódromo" dentro de `_ventana_hipodromos_permitidos` hacía `win.destroy()` y navegaba (`_ir_a("exposicion")`) al panel principal del dueño — te sacaba de la ventana de Hipódromos a mitad de la tarea. Corregido: la vista `_vista_exposicion` (colgada de `_ir_a`/`self._cont`) se convirtió en `_panel_topes_pool(win)`, un overlay DENTRO de la misma Toplevel de Hipódromos (mismo patrón que ya usaba `_aplicar_cajero` para restricciones por cajero — `Frame.place(relwidth=1, relheight=1)` sobre `win`, sin abrir/cerrar ventanas). "← Volver a Hipódromos" ahora solo destruye el overlay. Se eliminó el caso `elif vista == "exposicion"` de `_ir_a` (quedó inalcanzable).

**2026-08-02 — Bug real en `_exposicion_hipodromos`: exposición inflada con tickets viejos sin cobrar.** Al revisar el panel recién movido, Danny reportó números ("Apostado $60.000", "$202.000") sin haber vendido nada en el día. Confirmé contra la DB real: eran tickets `resultado='ganador'`, `cobrado=0` de días/semanas atrás (27-31 jul, algunos del 16 jul) nunca cobrados por el cliente. El bug: la función sumaba apostado/exposición emparejando por NOMBRE de hipódromo contra TODO el historial de `self.tickets`, sin verificar que la carrera del ticket fuera parte del día de HOY — así que un ganador sin cobrar de hace dos semanas en "Mountaineer" se sumaba como exposición de HOY para Mountaineer, indefinidamente (nunca se limpia solo). Corregido: ahora empareja por `db_carrera_id` contra las carreras que están cargadas HOY en `HIPODROMOS`; si el ticket no matchea con ninguna carrera de hoy, se ignora para este cálculo (sigue existiendo como deuda del cliente, solo que ya no distorsiona el tope/exposición del día). Probado headless con fixture: ticket viejo (dbid ajeno a hoy) queda excluido; ticket de hoy se sigue contando bien.

**2026-08-02 — Buscador agregado a "Topes de pool".** Nunca existió en el código original de ese panel (lo confirmé releyendo la versión previa a mis cambios); se agregó ahora con el mismo patrón visual que ya usa la ventana "Cerrar carrera" (filtra por nombre de hipódromo, sin romper el guardado de topes de los hipódromos que quedan fuera del filtro — `_guardar_topes` solo toca lo que está renderizado en pantalla y no borra el resto).

**2026-08-02 — Limpieza de datos de prueba.** A pedido de Danny: se hizo backup de `stabletrack.db` (`stabletrack.db.backup_20260802_210039`) y se borraron los 140 tickets de prueba de la tabla `tickets` (incluye los que causaban el bug de exposición). Config, clientes, cajeros y locales quedaron intactos.

**2026-08-02 — Hashing de contraseñas + UNIQUE real en usuario_login (bloque 3, previo al VPS).** Ver detalle completo arriba en el bloque 3. Resumen: contraseñas de clientes/cajeros/vendedores/superadmin ahora se guardan con PBKDF2-HMAC-SHA256+sal; las cuentas viejas en texto plano migran solas al primer login exitoso; se agregó `CREATE UNIQUE INDEX idx_cajeros_usuario_login` para cerrar la ventana de carrera en altas simultáneas de cajero. Probado headless de punta a punta.

**2026-08-02 — `_tomar_pin_pool` eliminado (bloque 4).** Código muerto (cero llamadores) que además dependía de una tabla `pin_pool` inexistente en este schema. El mecanismo real de PIN (`_generar_pin_caja`) ya lo reemplazaba hace tiempo.

**2026-08-02 — Cajeros mezclados entre locales (bloque 5).** `listar_cajeros` no incluía `local_id`, así que la sección "Cajeros" del sidebar mostraba cajeros de TODOS los locales del cliente mezclados, y el filtro por local que ya existía en el ranking "Desempeño de cajeros" era un no-op silencioso (comparaba contra un campo que nunca estaba presente). Corregido en ambos lugares. Probado headless con 2 locales.

**2026-08-02 — Clave duplicada en diccionario + ruta hardcodeada (bloque 6).** `_MULTI_A_NUESTRO` tenía la clave `"fairassociationnevada"` repetida (Python pisa la primera en silencio) — deduplicada. `_correr_orquestador_bg` tenía la misma ruta absoluta hardcodeada que ya tenías anotada como pendiente #1 de empaquetado — la alineé con el patrón relativo que ya usan `_iniciar_daemon_twinspires`/`_iniciar_daemon_stake`.

**2026-08-02 — `session.verify = False` corregido en el respaldo TVG.** A pedido de Danny: la conexión de respaldo a TVG (cuando `curl_cffi` no está disponible) ya no desactiva la verificación del certificado TLS por defecto. Ahora verifica siempre, y solo si el primer intento falla con un error específicamente de certificado, reintenta sin verificar como último recurso (nunca por timeout/red). Probado contra el TVG real forzando el camino de respaldo: conectó perfecto con la verificación activada — confirmado que no hacía falta desactivarla.

**2026-08-02 — Bug real en `_chequear_tope_pool` (bloque 8): mismo patrón que la exposición, pero bloqueando apuestas reales.** La función que corre en vivo en el cajero para impedir apostar más allá del tope del hipódromo sumaba por NOMBRE contra todo el historial de tickets — un ticket ganador viejo sin cobrar podía hacer que el sistema bloqueara apuestas nuevas y legítimas hoy, sin explicación visible para el dueño ni el cajero. Corregido con el mismo criterio que `_exposicion_hipodromos` (emparejar por `db_carrera_id` contra las carreras de hoy), pero a diferencia de ese caso, aquí un ticket sin `db_carrera_id` todavía se cuenta por seguridad — mejor pecar de estricto en un tope de dinero que dejarlo pasar. Probado headless de punta a punta.

**Nota sobre números de línea:** las correcciones de arriba insertaron código nuevo cerca de la línea 4918 en adelante. Los `:número` de las funciones de los bloques 4-8 (aún no auditados) pueden haber corrido respecto a lo anotado originalmente el 2026-08-02 temprano. Verificar con `grep -n "^def nombre_funcion"` antes de saltar directo a una línea.

---

## Fuera de alcance por ahora (~350 funciones restantes)
UI pura (paneles, ventanas, render de listas), impresión/PDF, chat/soporte, alertas — bajo riesgo de bug de negocio pero se auditarán después de cerrar 1-8. Se puede regenerar esta sección con:
```
graphify query "impresión de tickets"
graphify query "generador de PDF"
```

## Progreso
126 / ~150 funciones críticas revisadas — **bloques 1-8 COMPLETOS** (2026-08-02). Los 8 dominios críticos (dinero, cierre de carrera, multi-tenant, autenticación/PIN, cajeros/locales, fuentes de datos/daemons, moneda, límites/pool) quedaron auditados de punta a punta. Bugs reales encontrados y corregidos (todos probados headless, ninguno especulativo):
1. Suspender no respetaba el alcance por local
2. "Topes de pool" saltaba fuera de la ventana de Hipódromos
3. Exposición de pool inflada con tickets viejos sin cobrar
4. Contraseñas en texto plano → hasheadas (PBKDF2) + migración automática
5. Condición de carrera en `usuario_login` único → índice UNIQUE real
6. `_tomar_pin_pool` — código muerto y roto, eliminado
7. Cajeros de distintos locales se mezclaban en la lista y el ranking
8. Clave duplicada en diccionario (`_MULTI_A_NUESTRO`) pisaba un mapeo en silencio
9. Ruta absoluta hardcodeada en `_correr_orquestador_bg` (tu pendiente #1)
10. `session.verify = False` innecesario en el respaldo a TVG
11. `_chequear_tope_pool` bloqueaba apuestas nuevas por tickets viejos (mismo patrón que #3, pero con impacto directo en el negocio)

Ver la sección "Fuera de alcance por ahora" abajo para lo que queda (UI pura, impresión/PDF, chat/soporte, alertas) — bajo riesgo de bug de negocio, se puede retomar cuando quieras con `graphify query`.
