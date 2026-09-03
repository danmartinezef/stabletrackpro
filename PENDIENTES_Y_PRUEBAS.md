# Pendientes y prueba manual — StableTrack Pro

Generado 2026-08-02, después de cerrar la auditoría de los 8 bloques críticos (ver [AUDITORIA_FUNCIONES.md](AUDITORIA_FUNCIONES.md)) y un barrido estático final (pyflakes + chequeos de AST) que no encontró bugs nuevos.

## Barrido final (2026-08-02)

- `pyflakes` sobre `StableTrackPro.py`: sin errores de nombres indefinidos ni imports rotos. Solo "ruido" inofensivo (variables/imports sin usar, típico en un archivo de 16k líneas que evolucionó mucho) — nada que cause un bug.
- Escaneo de AST por claves duplicadas en diccionarios: limpio (confirma que la de `_MULTI_A_NUESTRO` era la única).
- Escaneo de AST por argumentos por defecto mutables (bug clásico de Python): limpio.
- Sin `except:` desnudos en todo el archivo (todos especifican `except Exception:` o más específico) — no se traga `KeyboardInterrupt`/`SystemExit` por accidente.
- Prueba en vivo: levanté la app real, inicié sesión como dueño (cuenta de prueba, contraseña en texto plano → confirmé que migra sola al hash sin que se note), cargó el Resumen general sin errores en consola.

**Conclusión: no encontré bugs nuevos.** Lo único que salió del barrido es una función incompleta (no un bug, ver pendiente #6 abajo).

---

## Integración de Telegram (armada 2026-08-02)

Bot creado: `@StableTrackProBot` ("StableTrack Nots"). Grupo del equipo: **"StableTrack Soporte"** (chat_id `-5513679122`). Token y chat_id ya quedaron guardados en la DB compartida (`neg_set(0, ...)`) — funciona para todos los clientes sin tocar cada instalación. Confirmado en vivo: llegaron los 2 mensajes de prueba al grupo.

**Arquitectura (según lo que definiste):**
- **Grupo del equipo** (`soporte_tg_chat_id`, compartido): mensajes de soporte de clientes, solicitudes de restablecer clave, solicitudes de eliminar ticket, y — nuevo — avisos de caída de Stake/TVG/TwinSpires. Nadie más que tu equipo ve esto.
- **Chat privado por cliente** (`alertas_tg_chat_id`, uno por cliente_id): cada dueño conecta el suyo desde "Mi Cuenta → Conectar mi Telegram" (ya existía). Ahí le llegan SUS PROPIAS notificaciones — nadie más ve el chat de otro cliente. Si un dueño no lo conectó todavía, esos mensajes caen de respaldo al grupo del equipo (con su nombre de negocio en el prefijo, para que sepan de quién es).

**Lo que construí hoy (nuevo, no existía):**
1. **Aviso de caída de fuentes al equipo, una sola vez por caída.** `_chequear_caidas_fuentes()` revisa TVG/TwinSpires/Stake (Stake solo si está configurado) cada ~20-60s (desde el watchdog de Dueño y de Cajero). Usa un archivo compartido para no duplicar avisos aunque haya varias ventanas abiertas, y se resetea solo al recuperarse para volver a avisar en la próxima caída. Va SOLO al grupo del equipo, nunca a un cliente.
2. **Notificación al cliente de CADA acción que cambia su configuración.** Generalicé `_log_accion_dueno` (ya existía para cobrar/anular/cerrar carrera) y agregué `_notificar_accion` para todo lo demás. Quedó instrumentado: crear/editar/desactivar cajero, cambiar o restablecer clave de cajero, guardar topes de pool, guardar límites de apuesta (mínimo/máximo), crear/editar local, editar datos de "Mi Cuenta", cambiar contraseña propia, guardar ajustes del sistema, guardar incentivo, comisión por cajero, configuración de alertas, y hipódromos permitidos. Cada una escribe al log local (`acciones_dueno.log`) Y al Telegram privado del cliente.
3. **Aviso al cliente cuando el equipo responde su chat de soporte** — antes solo se veía si abría la app; ahora también le llega a su Telegram.

Probado headless: el push de acciones funciona y cae en el log correcto; el dedup de avisos de caída no repite mientras sigue caído y vuelve a avisar tras una nueva caída.

**Ojo con esto (documentado a propósito, no lo tengo cómo probar sin tu Telegram):**
- Tuvimos que desactivar el "modo privacidad" del bot (`/setprivacy` en BotFather) para que pudiera leer mensajes normales del grupo. Si alguna vez recreás el bot o lo cambiás, hay que repetir ese paso o el sistema de respuestas del equipo no va a funcionar.
- La conexión del chat PRIVADO de cada dueño (`_conectar_telegram_alertas`) es un flujo que ya existía en el código pero nunca lo probamos en vivo con una cuenta real — está en el checklist de abajo.

**Corrección 2026-08-02 (misma sesión):** la alerta "📡 Caída de datos (TVG/daemon)" que existía como opción configurable POR CLIENTE en "Alertas que quieres recibir" se eliminó por completo (catálogo + evaluador) — contradecía la regla de "solo al superadmin". Ese aviso ahora vive únicamente en `_chequear_caidas_fuentes`.

---

## Función nueva: suspensión automática por pocos caballos (2026-08-02)

A pedido de Danny: muchas bancas no aceptan apuestas si a una carrera le quedan muy pocos caballos (desventaja matemática para el negocio). Se agregó en **Configuración** (columna derecha, tarjeta "🐎 Suspensión automática por pocos caballos") un campo numérico: si una carrera ABIERTA se queda con ese número de caballos ACTIVOS o menos (descontando retiros, se revisa en cada tick, igual que los retiros normales), se suspende sola para **todos los locales del negocio** (un solo valor, no por local — así se definió) y se reembolsan sus tickets, usando el mismo mecanismo de suspensión ya existente. 0 o vacío = desactivado (default). Avisa por Telegram al chat privado del dueño (o al grupo del equipo de respaldo) cada vez que se dispara, sin repetir el aviso mientras la carrera siga suspendida.

Nuevas piezas: `_chequear_min_caballos(cliente_id)` (corre en el tick de Dueño y Cajero), `_cliente_tg_push` (empuja al Telegram de un cliente específico desde fuera de una instancia de DueñoApp), guardado en `min_caballos_suspender` (negocio_config). Probado headless: desactivado no hace nada; con el umbral cruzado suspende y avisa una vez; no repite el aviso en el siguiente chequeo.

**Para probarlo en vivo:** hay que reiniciar la app (el proceso que está corriendo desde antes no tiene este código cargado). Requiere una carrera real con pocos caballos para verlo disparar solo — más fácil de probar bajando el umbral alto (p. ej. 8) contra cualquier carrera con campo chico.

---

## Bugs encontrados probando en vivo (2026-08-02, reportados por Danny)

1. **Chat de soporte con "Siempre encima" no se podía cerrar.** Causa: casi todas las ventanas de la app usan `grab_set()` (modal) — si una de esas (p.ej. "Hipódromos permitidos") seguía abierta detrás, Tkinter bloqueaba la interacción con CUALQUIER otra ventana de la app, incluido el cierre del chat, sin importar que estuviera "siempre encima". Corregido: el chat ahora libera cualquier grab ajeno al togglear "siempre encima" o al cerrarse, y se agregó un botón "✕ Cerrar" explícito además de la X del sistema.
2. **La app se sentía "pegada" unos segundos al navegar.** Causa real encontrada: `load_tickets()` cargaba y parseaba TODOS los tickets de TODOS los clientes de la tabla completa, y se llamaba DOS veces por cada navegación. Hoy casi no se nota (hay pocos tickets), pero iba a empeorar mucho en el VPS compartido entre varios clientes. Corregido: ahora filtra por cliente_id directo en el SQL; se creó `_max_ticket_id()` (consulta liviana) para el correlativo de tickets, que sigue siendo global a propósito (dos clientes no pueden repetir id).
3. **Marce seguía respondiendo con las preguntas frecuentes después de escalar a una persona.** Causa: el estado "escalado" se derivaba de que ya existiera un mensaje marcado como tal en la tabla — si el dueño escalaba SIN haber escrito nada antes, no había ninguna fila que marcar y el estado nunca quedaba guardado (aunque la pantalla ya dijera "Estás con el equipo"). Corregido: el estado de escalado ahora es un flag propio, independiente de los mensajes. Además, a pedido tuyo: si ya está escalado, cualquier mensaje del cliente recibe una respuesta fija ("tu mensaje ya está con nuestro equipo..."), nunca vuelve a las preguntas frecuentes; y si Marce no encuentra respuesta, ahora dice directamente que toque "Hablar con una persona" (antes era más ambiguo, "si quieres..."). De paso, se corrigió que `borrar_mensajes_soporte` (arranca el chat limpio en cada login) ya NO borra una conversación escalada — antes lo hacía, perdiendo el contexto que necesita el superadmin.

Los 3 probados headless de punta a punta.

---

## Bugs y mejoras (2026-08-03, reportados por Danny)

1. **Filtro "Personalizado" era redundante con las fechas Desde/Hasta.** En el historial de Dueño (y ya estaba corregido antes en Cajero), rellenar las fechas no hacía nada a menos que ADEMÁS se seleccionara manualmente el radio "Personalizado". Corregido: se eliminó la opción "Personalizado" de la lista de períodos; ahora poner Desde/Hasta siempre tiene efecto inmediato, sin radio adicional. Confirmado que ningún otro filtro de historial en el archivo (resumen, cierres, tickets de superadmin) tenía este mismo patrón.
2. **Filtro "Estado" en Cajero usaba un `OptionMenu` feo y le faltaban estados** (como "Reembolso"). Corregido: ahora es un `ttk.Combobox` de flecha como los demás, con los 7 estados reales (`_estado_ticket_display`: Abierto, Pendiente, Cobrado, Perdedor, Reembolso, Suspendida, Anulado). Se encontró el mismo problema en el historial de Dueño y se corrigió igual — y de paso se encontró un bug real ahí: el filtro "Perdedores" comparaba contra `"GANADO"` (mayúsculas), que nunca coincide con el valor real guardado `"ganador"` (minúsculas), dejando que tickets ganadores sin cobrar se filtraran como perdedores. Ya corregido en ambos perfiles.
3. **Filtro de Hipódromo mostraba TODOS los hipódromos, no solo los permitidos del cliente.** Pasaba en el historial de Dueño (usaba la lista global `HIPODROMOS` sin filtrar) y en el mismo filtro que se había agregado a Cajero (sin respetar el override por cajero). Corregido en ambos: ahora se filtra por `hipodromos_permitidos` del cliente (Cajero además respeta el override individual del cajero vía `_codigos_permitidos`).
4. **Cifras sin separador de miles.** El campo de monto de la apuesta en Cajero mostraba los dígitos crudos mientras se escribía (`1000000` en vez de `1.000.000`) — ahora se formatea en vivo, tecla por tecla, preservando la posición del cursor si corriges en medio del número. Se encontró el mismo hueco en Configuración de Dueño: los límites de apuesta (mínimo/máximo por ticket) y los topes de pool por hipódromo/carrera se guardaban y volvían a mostrar como números crudos al abrir la pantalla (el guardado ya "adivinaba" que podían venir con punto y lo quitaba, pero nunca se ponía al mostrarlos — inconsistencia que ya existía). Se creó un helper reusable (`_wire_miles_vivo` + `_formato_miles`, usa el separador real de la moneda del build) y se aplicó a los 4 campos. `min_caballos_suspender` se dejó sin formatear a propósito porque es un conteo chico (2-8 caballos), no una cifra de dinero.

Todo probado headless (formato en vivo con inserción en medio del texto) y compilado sin errores.

5. **Glitch del sidebar de Dueño al abrir un local.** Causa real: `_refrescar_sidebar_locales()` destruye y recrea los sub-ítems del local (Cierres, Cajeros, Hipódromos, Historial, Cerrar carrera) cada vez que navegás, lo que empuja hacia abajo la sección GESTIÓN (Mi Cuenta/Configuración/Alertas/Soporte) dentro del mismo panel. Tkinter reubica esos widgets en el próximo "idle loop", no al instante — si el clic siguiente (p.ej. sobre "Alertas") llega antes de que termine ese reacomodo, el clic no hacía nada la primera vez ("se quedaba pegado"). Corregido: se fuerza `update_idletasks()` justo después de reconstruir la lista de locales, para que el layout quede resuelto antes de que la app vuelva a aceptar clics. Además, el nombre del local seleccionado ahora se muestra en **negrita** para distinguirlo de las opciones desplegadas debajo.
6. **Borrado completo de un ticket (para revertir un error grave de un cajero) — ya existía y funciona de punta a punta, no hizo falta construir nada nuevo.** Lo verifiqué con una prueba headless real: el dueño abre el ticket → botón "🗑 Solicitar eliminación al superadmin" (pide SU clave) → queda en la bandeja de notificaciones del superadmin → el superadmin aprueba (pide SU clave, la del superadmin) → se borra el ticket de la base. Como la comisión/deuda del cliente (`calcular_deuda_cliente`) se calcula EN VIVO sumando los tickets existentes (no queda un número "congelado" en ningún cierre), borrar el ticket revierte la comisión automáticamente — no hace falta ningún paso extra para eso. Probé exactamente el caso que mencionaste (ticket de $1.000.000 al 10% → deuda $100.000 → tras borrar, deuda $0) y funcionó tal cual.

---

## Bugs y mejoras (2026-08-03, segunda tanda)

1. **Historial de Dueño sin filas alternas.** Ahora usa los mismos colores que Cajero (naranja claro `#FFF2E0` / naranja un poco más oscuro `#FCD9A8`), sin tocar los colores de texto por estado (cobrado/anulado/perdedor/etc.) que ya tenía.
2. **Historial de Dueño no mostraba qué cajero hizo cada ticket** (sí se podía FILTRAR por cajero, pero la tabla no lo mostraba). Se agregó la columna "CAJERO".
3. **Cierres con "Semana"/"Mes"/"Todo"/"Rango" no desglosaba por día.** Antes mostraba una sola fila por caja sumando TODO el período, sin ver qué pasó cada día. Ahora, para cualquier período que no sea "Hoy" o "Ayer", la tabla se convierte en un Treeview con columna "Fecha" (una fila por día × caja, más reciente arriba) y las mismas filas alternas en naranja de los historiales; la fila TOTAL queda siempre al final, resaltada en azul. Para "Hoy"/"Ayer" se ve igual que antes (una fila por caja) pero también con el estilo Treeview nuevo.
4. **Buscar ticket por los últimos 4 números del código** — ya funcionaba, tanto en Cajero como en Dueño: el buscador hace coincidencia de substring contra el código completo (`"CAJ001-0004"`), así que escribir `0004` ya lo encuentra sin cambios. No hizo falta tocar nada.
5. **Numeración de código de ticket compartida entre negocios sin relación — corregido de raíz (migración de base de datos).** Danny señaló, con razón, que dos negocios que no tienen nada que ver no deberían "chocar" por tener el mismo número de ticket, y que ya existe `caja_num` (un ID aleatorio de 4 dígitos único en TODO el sistema) que podría servir para esto. Investigando a fondo encontré el problema real: `tickets.codigo` tenía una restricción `UNIQUE` GLOBAL en la base de datos (para toda la tabla, no por cliente) — por eso el correlativo se compartía entre negocios, no por elección sino porque la propia base lo exigía. Como ningún negocio se compara nunca con otro en ninguna pantalla (todo ya filtra por `cliente_id`), esa restricción estaba mal planteada. Se migró la tabla `tickets` (con backup previo del `.db` real) para que `codigo` sea único **por negocio** (`UNIQUE(cliente_id, codigo)`) en vez de único global. Ahora cada caja numera de verdad desde el ticket #1, sin depender de si otro negocio, sin ninguna relación, ya usó ese mismo nombre de caja. Se corrigió también `eliminar_ticket_db` para que filtre por cliente_id (ya no alcanza con el código solo, porque dos negocios pueden compartir el mismo texto de código). Migración probada primero en una copia de la base real (integridad de datos, comportamiento del índice viejo/nuevo, colisión correcta solo dentro del mismo cliente, y que correr `init_db()` dos veces no la repite ni rompe nada) y luego aplicada a la base real con el mismo resultado.

Todo compilado sin errores y verificado con pruebas headless reales contra la base real (antes y después de la migración).

---

## Bugs y mejoras (2026-08-03, tercera tanda — a pedido de Danny)

1. **Nuevo estado de ticket: VENCIDO.** Los tickets GANADORES que nadie fue a cobrar dentro del plazo (`horas_cobro`, 24h por defecto) se quedaban para siempre como "pendiente de cobro", bloqueando su PIN sin necesidad. Se creó `_chequear_tickets_vencidos(cliente_id)` (corre en cada tick de Dueño y Cajero, igual que `_chequear_min_caballos`): pasado el plazo, el ticket pasa a `resultado='vencido'`. El dinero apostado YA estaba contado como ingreso de la caja desde que se emitió (nunca se sumó como "pagado" porque no se cobró), así que no hace falta mover plata — solo se deja de mostrar como pendiente y se libera su PIN (la consulta de PINs libres ahora excluye también 'vencido', igual que 'perdedor'). Se agregó "Vencido" a `_estado_ticket_display` y a los filtros de Estado de Cajero y Dueño. Probado headless de punta a punta (ticket con fecha vieja → se marca vencido → su PIN se libera).
2. **PDF de "Cierre de caja" — resultó estar realmente ROTO, no solo incompleto.** Al revisar el código encontré que la función `_exportar_cierre_caja_pdf` estaba CORTADA a la mitad (terminaba justo después del título "RESUMEN DEL DIA", sin escribir ningún número, sin la tabla de tickets, y sin siquiera guardar el archivo — `p.save(ruta)` nunca se ejecutaba). O sea que el botón "📊 CIERRE DE CAJA" pedía dónde guardar y luego no generaba nada. Lo completé: ahora sí se imprimen los conteos (emitidos, cobrados, pendientes, perdedores, vencidos, anulados) y los montos (apostado, anulado, pagado, utilidad) en dos columnas, más la tabla de detalle de tickets del día (con el mismo estilo de cabecera azul y filas alternas que ya estaba diseñado pero nunca se usaba), y ahora sí se guarda el PDF. Probado headless generando un PDF real con tickets de prueba (incluido uno "vencido") y verificando su contenido byte a byte.
3. **Cajeros: "Eliminar" era un duplicado de "Desactivar", ahora sí borra de verdad.** El botón "Eliminar" en la lista de cajeros de Dueño llamaba a una función que en realidad solo hacía `activo=False` (exactamente lo mismo que "Desactivar"). Se creó `eliminar_cajero_db(cliente_id, login)` (borra el cajero de la tabla `cajeros`; sus tickets ya emitidos NO se tocan, quedan en el historial) y se conectó el botón "🗑 Eliminar" a un borrado real y permanente que primero pide confirmación (con aviso claro de que no se puede deshacer) y luego la clave del dueño. "Desactivar" se mantiene igual que siempre (reversible, sin pedir clave).
4. **Superadmin: "Bloquear" era redundante con "Deshabilitar" — se quitó y se agregó "Eliminar" real.** Encontré que existían DOS mecanismos casi iguales para lo mismo (`habilitado` y `bloqueado`, ambos bloqueaban el login), lo que generaba justo la confusión que notaste. En la lista de clientes de Superadmin: se quitó el botón "Bloquear/Desbloquear"; "Deshabilitar" se renombró a "Inhabilitar" (temporal, reversible, como ya funcionaba); se agregó "🗑 Eliminar" (permanente) que pide confirmación + la clave del superadmin y borra TODO lo del cliente (tickets, cajeros, locales, pagos, solicitudes, alertas, mensajes de soporte, configuración) con `eliminar_cliente_db`. Igual para los locales dentro de cada cliente: se agregó "🗑 Eliminar" junto al ya existente "Habilitar/Desactivar" — borra el local con `eliminar_local_db` (sus cajeros quedan sin local asignado, no se borran; sus tickets quedan en el historial). *(No toqué el botón "Bloquear" del perfil Vendedor — es una pantalla distinta que no mencionaste; si quieres que lo revise también, dime.)*
5. **Clientes de prueba eliminados.** Con backup previo (`stabletrack.db.backup_pre_borrado_test_...`), se borraron `dueno1`, `duenoX` y `duenoY` (los 3 con local "Mi Local") usando el nuevo `eliminar_cliente_db`. Solo queda `Grupo Majestic` (cliente real) en la base.

Todo compilado sin errores; los borrados permanentes (cajero, local, cliente) se probaron headless con datos sintéticos antes de tocar la base real, confirmando que cada uno borra exactamente lo que debe y nada más (p.ej. borrar un cajero no toca sus tickets históricos; borrar un local libera sus cajeros en vez de borrarlos).

---

## Retoques visuales sueltos (2026-08-03)

- **"Hipódromos permitidos"**: los botones (pills) eran grandes pero el nombre del hipódromo se veía chico (`f_pequena`, 9pt). Se subió a `f_normal_bold` (10pt, negrita) tanto en la lista principal como en el sub-popup "Restringir por cajero", que usa el mismo estilo de pill.

---

## Auditoría completa del sistema (2026-08-04, previo a versión móvil)

Pedido de Danny antes de empezar con la versión móvil. Se hizo en 4 partes:

**1. Estático:** `py_compile` limpio. `pyflakes` solo encontró "ruido" cosmético (variables/imports sin usar) — nada funcional. Escaneo de AST: sin claves duplicadas en diccionarios, sin argumentos por defecto mutables, sin `except` desnudos.

**2. Lógica de negocio crítica (prueba real, con datos sintéticos aislados y limpiados después):** 14 verificaciones, todas OK — dos clientes con el mismo nombre de caja no chocan en `codigo`; PIN se genera bien para ambos; deuda de cliente se calcula y se paga bien y el aislamiento entre clientes es real (pagarle a uno no afecta al otro); deuda de vendedor se calcula y se paga bien; un ticket vencido pasa solo a "vencido"; el hasheo de contraseñas funciona (hash real, verifica bien, rechaza clave incorrecta); borrar un cliente completo no toca los datos del otro cliente.

**3. Estructura del archivo:** 14 clases, todas en el orden esperado, sin señales de truncamiento pese a las +1200 líneas agregadas esta sesión (16.700 → 17.933).

**4. Hallazgo real (no crítico, esperado):** el cajero CAJ002 de Grupo Majestic todavía tiene su clave vieja sin hashear — es normal, la migración es "perezosa" (se hashea sola la próxima vez que ese cajero inicie sesión), simplemente no ha entrado desde que se armó el hasheo esta sesión. No requiere acción.

**⚠️ Hallazgo arquitectónico importante para la versión móvil:** `hipodromos_permitidos`, `horas_cobro`, límites de monto y otros ajustes de Configuración **viven en un archivo local (`config.json`) de ESTA máquina, no en la base de datos por cliente**. Hoy no importa porque solo hay un cliente real (Grupo Majestic) en una sola máquina. Pero un móvil necesita hablar con ALGO remoto (una API/VPS), y ese servidor remoto no puede leer un archivo que vive en el disco de esta PC — necesitaría, como mínimo, que esos ajustes se muevan a la base de datos (con `neg_get`/`neg_set`, que ya existe y ya se usa para otras cosas por cliente) antes de que el móvil pueda mostrar/editar Configuración de forma confiable. Esto es lo mismo que ya está anotado como pendiente del "VPS central" — la auditoría solo confirma que es un bloqueador real para el móvil, no algo que se pueda posponer indefinidamente si el móvil va a tocar Configuración.

**Lo que NO se verificó (no es que esté mal, es que no se puede confirmar sin probarlo en vivo):** quedan 49 ítems sin marcar en el checklist manual de abajo — la mayoría de los cambios de esta sesión (separador de miles, arreglo del sidebar, los 3 historiales, PDF de cierre de caja, borrado de cajero/cliente/local, perfil Vendedor/Beacon, pago a vendedores, rendimiento de Dueño, y todo lo de Stake) están probados headless/con datos sintéticos, pero no clickeados en la app real por Danny todavía. Antes de dar el sistema por "100% confirmado", valdría la pena repasar ese checklist con la app abierta.

**Conclusión:** no se encontró ningún bug real de negocio, seguridad o integridad de datos. El único punto que de verdad hay que resolver antes de avanzar en serio con el móvil es sacar la configuración del archivo local y llevarla a la base de datos — todo lo demás está en condiciones de seguir.

---

## Daemon autónomo de Stake — activado y con un bug real corregido (2026-08-04)

**Se activó `daemon_stake.py`** (Chrome propio y oculto, sin depender de que tengas Stake abierto en tu navegador) — ya estaba construido, solo faltaba el archivo `stake_url.txt` que lo enciende. Quedó corriendo en segundo plano.

**Bug real encontrado y corregido probando en vivo:** el daemon corre desde esta máquina, que tiene la VPN de Estados Unidos activa (la misma que necesitan TVG/TwinSpires). Stake, al ver una IP de EEUU, redirige la página a la versión en **ESPAÑOL** (`stake.com/es/...`) — confirmado en vivo, el texto de una carrera cerrada decía literalmente **"cerrado"**, no "closed". El código original del daemon solo buscaba la palabra en inglés, así que nunca iba a detectar ningún cierre corriendo desde EEUU. Se corrigió el regex para que también reconozca "cerrado/cerrada" y las variantes en español de "abandonada" — probado en vivo contra la página real de Stake confirmando que el texto en español efectivamente coincide ahora.

**Nota para el futuro:** si más adelante se agrega un proxy de otro país (Japón, como usás vos manualmente) para evitar el bloqueo regional de EEUU, la página podría mostrarse en OTRO idioma todavía (ej. japonés) y habría que sumar esas palabras también — quedó documentado en el propio código para que no se repita el mismo problema.

**Pendiente de confirmar:** el daemon quedó corriendo con el arreglo aplicado, pero no llegué a ver un cierre real completo de punta a punta con la corrección puesta (la carrera de prueba ya había pasado a "resultado" cuando terminé de probar). Falta confirmar con el cierre de la próxima carrera que `stake_cerradas.json` se actualice solo, sin el userscript ni nada más corriendo.

**Segundo bug real, encontrado por Danny en "Salud de conexión":** la ventana seguía diciendo "sin latido" para Stake aunque el daemon estuviera vivo y hubiera cerrado una carrera real hace minutos. Causa: el latido que armé (`_stake_registrar_latido`) solo se actualiza cuando el userscript manda un POST al receptor HTTP local — pero **el daemon autónomo no pasa por ahí**, escribe directo a disco desde su propio Chrome, y tiene su PROPIO archivo de heartbeat (`stake_daemon.hb`, el mismo que ya usaba el watchdog para reiniciarlo si se cuelga). O sea que armé el latido mirando solo una de las dos vías, sin darme cuenta de que eran caminos separados. Corregido: `_stake_ultimo_latido_hace()` ahora revisa los dos archivos y toma el más reciente de cualquiera de las dos fuentes. Probado headless: con solo el latido del daemon (sin nada del userscript) ya lo detecta bien; con las dos fuentes activas, toma la más nueva.

**Comparación TVG vs. Stake (hipódromos de hoy) — con corrección:** al comparar a pedido de Danny, mi primer resultado tenía un error real (no le quitaba los guiones al nombre de Stake antes de comparar, así que "Finger Lakes" nunca coincidía con "finger-lakes"). Corregido y verificado con la lista de harness que Danny confirmó en vivo. De 41 hipódromos de TVG hoy, solo 16 de verdad no están en Stake, y de esos, solo 6 están en la lista de hipódromos permitidos del negocio (Monticello Raceway, Pocono Downs, Georgian Downs, Saratoga Harness, Scioto Downs, Horseshoe P3 Turf) — para esos, el sistema ya cierra automático por TwinSpires/TVG sin ningún hueco (comportamiento de base, no es algo nuevo).

**Confirmado (auditoría de filtros de hipódromo):** Danny pidió que en todo filtro por hipódromo solo salgan los que están activos/permitidos, no todos. Revisé "Cerrar carrera", "Topes de pool y exposición", y los dos historiales — los 4 YA filtran correctamente por `hipodromos_permitidos`. Si Danny sigue viendo hipódromos desactivados en alguna pantalla, es casi seguro que la app corriendo es una instancia vieja sin los cambios de esta sesión — pendiente confirmar tras reiniciar la app.

---

## Cierre de sesión + cliente nuevo + Stake (2026-08-04)

1. **Solo Dueño preguntaba "¿Cerrar sesión?" al cerrar.** Cajero, Superadmin y Vendedor cerraban sesión directo, sin confirmar nada. Se agregó el mismo `messagebox.askyesno("Confirmar", "¿Cerrar sesión?", ...)` a los 4 perfiles. *(Nota: esto es sobre el botón "Cerrar sesión" de adentro de cada app — el botón X de la ventana del sistema operativo tampoco pregunta en ningún perfil, eso no se tocó porque no fue lo que pediste; avisame si también querés eso.)*
2. **"Nuevo cliente" (pantalla de Vendedor) pedía un campo "Contacto" redundante.** Ya se pedían Nombre y Apellido del dueño (eso ya ES su contacto), y cada local tiene su propio "Encargado" que se pone después al editarlo — un tercer campo de "contacto" genérico al crear el cliente no aportaba nada y confundía. Se quitó del formulario de creación (el campo sigue existiendo en la base para quien ya lo tenía cargado, solo se dejó de pedir en este formulario puntual).
3. **Cuenta de prueba de Vendedor creada:** `luisvg` / `1234`. Al intentar crearla encontré que **ya existía** — la creaste vos mismo hoy probando la pantalla "Nuevo referido" (Nombre: Luis, Apellido: Vega, País: Colombia). Confirmé que entra bien como Vendedor con esas credenciales — buena señal, la función ya la probaste en vivo con éxito antes de que yo tocara nada.
4. **Stake: encontré la causa técnica real de por qué no llegaba nada, y la arreglé.** El receptor local (puerto 8080) SÍ estaba vivo y respondiendo — el problema nunca fue que la app no estuviera corriendo. Le faltaba un header HTTP: `Access-Control-Allow-Private-Network`. Chrome (y navegadores basados en Chromium) exigen ese header además del CORS normal cuando una página en un dominio PÚBLICO (https://stake.com) intenta mandarle algo a una dirección PRIVADA/loopback (http://127.0.0.1:8080) — sin él, el navegador bloquea la petición en silencio, sin ningún error visible en la página. Esto encaja perfecto con "funcionaba antes (hay señales del 1 de agosto), dejó de funcionar solo": Chrome viene endureciendo esta política progresivamente, así que una actualización silenciosa del navegador pudo haber roto esto de un día para otro sin que vos ni el userscript cambiaran nada. Ya se agregó el header — falta reiniciar la app para que tome efecto y confirmar en vivo.
5. **Además, tenías razón en un problema de diseño aparte: Stake no debería depender de que ya esté cerrando una carrera para verse "conectado".** TVG y TwinSpires muestran su salud por un LATIDO continuo (el daemon escribe un archivo cada pocos segundos sin importar si hay una carrera cerrando o no); Stake, en cambio, solo tenía señal cuando de verdad cerraba una carrera — si no había ninguna corriendo, se veía "sin conexión" aunque el userscript estuviera perfectamente activo. Se agregó el mismo mecanismo de latido para Stake: el receptor ahora guarda por separado "último latido" (cualquier POST del userscript, incluido uno periódico dedicado) de "último cierre real". La ventana "Salud de conexión" ahora dice "✓ conectado y observando" con base en el latido, no en si hubo un cierre real recientemente. **Falta un paso que no puedo hacer yo:** el userscript (vive solo en tu navegador, no en este proyecto) tiene que mandar un POST periódico cada ~15-20s con `{"tipo":"heartbeat"}` mientras la pestaña de Stake esté abierta. Pásame el código del userscript (o dame acceso a él) y te agrego esa parte también; mientras tanto, el sistema sigue funcionando igual que antes (un cierre real también cuenta como latido), solo que no vas a ver "conectado" entre carreras hasta que el userscript mande ese ping.

Todo compilado y probado headless (latido vs. señal real quedan separados correctamente; un cierre real también actualiza el latido; el header PNA aparece en las respuestas del receptor).

6. **Corrección:** el pedido de "crear luisvg" era para un CLIENTE de prueba asociado a ese vendedor, no para el vendedor mismo (ese ya existía). Se creó `cliente_luisvg` / `1234` ("Cliente de Prueba (luisvg)"), con local propio, asociado a `luisvg` con 10% de comisión — confirmado que aparece en la lista de clientes propios del vendedor.
7. **"Salud de conexión" no cabía en la ventana por defecto — el texto no se ajustaba al tamaño.** Los textos de cada fila no tenían `wraplength`, así que una línea larga (sobre todo la de Stake) se salía del ancho de la ventana en vez de partirse sola, obligando a agrandarla mucho para leer completo. Ahora cada fila recalcula su `wraplength` en cada cambio de tamaño de la ventana (`<Configure>`), así que el texto siempre se ajusta al ancho real, sea cual sea el tamaño de la ventana. Probado headless: el wraplength efectivamente se achica/agranda según el tamaño de la ventana.
8. **Aclaración sobre "nunca llegó ni un latido" en Stake:** eso es lo esperado ahora mismo, no un bug nuevo — el mecanismo de latido recién se agregó hoy y el userscript todavía no manda ese ping (sigue pendiente que lo compartas para agregarlo). Un cierre real de carrera también cuenta como latido, así que en cuanto cierre la primera carrera del día debería aparecer algo ahí, aunque siga sin verse "conectado todo el tiempo" hasta que el userscript tenga el ping periódico.

---

## Historial de tickets de Superadmin + rendimiento de Dueño (2026-08-03)

1. **Historial de Superadmin ("Tickets — [cliente]") — reconstruido para igualar a los de Cajero/Dueño.** Danny notó que las cabeceras no alineaban con los datos, que faltaban filas alternas en naranja, y que faltaban filtros y el ID de caja. Encontré la causa exacta del desalineado: `tree.heading(...)` no le pasaba ningún `anchor`, así que ttk la centraba SIEMPRE por defecto, sin importar que la columna de datos estuviera a la izquierda o a la derecha — ahora cada cabecera usa el mismo `anchor` que su columna. Se agregó: filas alternas en naranja (mismos colores que los demás historiales), filtros de Estado (con los 8 estados reales, incluido "Vencido"), Tipo, Hipódromo (armado con los hipódromos que de verdad aparecen en el historial de ESE cliente, ya que no hay una lista de "permitidos" guardada por cliente en la base — vive en un archivo local por instalación) y Cajero, más Desde/Hasta que manda sobre el período si se llena. Se agregó la columna "ID CAJA" (el `caja_num` de 4 dígitos). Probado headless: cabeceras alineadas, filas alternando par/impar, y los 3 filtros nuevos (Cajero/Estado/Hipódromo) filtrando correctamente.
2. **Historial de Dueño**: se agregó la misma columna "ID CAJA" (antes solo tenía el nombre del cajero, ahora también su ID de 4 dígitos) y se le agregó color al estado "Vencido" que había quedado sin colorear desde que se creó ese estado más temprano hoy.
3. **Demora al abrir el perfil de Dueño — encontrada y reducida a la mitad.** Investigué la secuencia real de arranque y encontré que `load_tickets()` (carga TODOS los tickets del cliente desde la base y les hace `json.loads` a cada uno) se llamaba **4 veces** antes de que la ventana quedara usable: una carga inicial en `__init__` que nunca se usaba para nada (nada entre ahí y el refresco real necesitaba esos datos), y otra carga completa "de más" porque `_construir_ui()` ya dispara su propio refresco forzado internamente (vía `_ir_a(...)`) y el código todavía intentaba refrescar por su cuenta después. Se quitó la carga inicial redundante y la llamada duplicada — quedaron las 2 llamadas que sí hacen falta (el refresco real, y el chequeo del primer tick de los 5 segundos que sigue corriendo después). Probado headless contando las llamadas reales antes/después: bajó de 4 a 2. Con pocos tickets no se nota tanto, pero con el catálogo real de un cliente activo debería notarse la diferencia — quedó pendiente confirmar en vivo si el arranque se siente más rápido.

Todo compilado sin errores.

---

## Perfil Vendedor / Beacon (2026-08-03, a pedido de Danny)

Danny no sabía que este perfil existía — con razón: investigué y **la pantalla de login nunca intentaba autenticar un vendedor** (`autenticar_vendedor` existía pero nadie la llamaba), y `_lanzar_por_rol` ni siquiera tenía una rama para `rol == "vendedor"`. Además encontré que "crear vendedor" en Superadmin ya no pedía contraseña — había un comentario explícito: *"El vendedor NO entra al sistema... la contraseña ya no se pide"*. O sea que lo que hoy se llama "Vendedor" en el código ya era, en la práctica, exactamente lo que Danny describió como **"Beacon"**: un referido externo sin acceso al sistema.

**Diseño acordado:** una sola tabla (`vendedores`) y una sola lógica de comisión por cliente referido para los dos casos, diferenciados por un campo nuevo `tipo`:
- **Beacon** (`tipo='beacon'`, default — así quedan los registros viejos): sin clave real, sin login. Es lo que ya existía.
- **Vendedor** (`tipo='vendedor'`): persona de la empresa, con usuario+clave reales puestos directamente por el Superadmin al crearlo (igual que un Cajero — sin código de activación, eso es solo para Dueños). Entra por el login normal, ve solo sus propios clientes referidos, puede cambiar su propia clave ("🔑 Mi clave" en su pantalla).

**Lo que construí:**
1. Migración: columna `tipo` en `vendedores` (default `'beacon'`, compatibilidad automática con lo que ya existía).
2. `crear_vendedor(...)` ahora recibe `tipo` y exige clave real solo si `tipo='vendedor'` (un Beacon sigue guardando un placeholder que nunca sirve para entrar).
3. `autenticar_vendedor` ahora exige explícitamente `tipo='vendedor'` (un Beacon no puede entrar ni por accidente, aunque alguien adivinara el placeholder).
4. Login conectado: se agregó el 4to intento de autenticación (Superadmin → Dueño → Cajero → **Vendedor**) y la ruta en `_lanzar_por_rol`.
5. Pantalla "Nuevo referido" en Superadmin: ahora elegís Beacon o Vendedor con un radio button; el campo de clave solo se habilita (y se exige) si elegís Vendedor.
   - **2 bugs visuales que Danny encontró probándolo en vivo, ya corregidos:** (a) la ventana salía diminuta, mostrando solo el título — la causa real era un `pady=(10, 0)` (una tupla) pasado por error al *constructor* de un Frame en vez de a su `.pack()`, lo que tiraba una excepción y cortaba la construcción de la ventana a la mitad; también le faltaba el centrado/tamaño explícito que sí tienen los demás diálogos del programa, así que se agregó igual. (b) Al elegir "Vendedor" aparecía una fila nueva (la clave) que empujaba el botón "CREAR" fuera del área visible, porque el tamaño de la ventana se calculaba una sola vez con "Beacon" (sin esa fila) y no se volvía a ajustar. Ahora esa fila queda siempre reservada en el layout — solo se habilita/deshabilita el campo, nunca cambia el tamaño de la ventana. También se renombró la pantalla y el botón que la abre de "Vendedores"/"NUEVO VENDEDOR" a "Referidos"/"NUEVO REFERIDO" para que sea consistente, y la lista ahora marca cada fila como VENDEDOR o BEACON.
6. **Mismo arreglo que en Superadmin**, aplicado a la pantalla del Vendedor: se quitó "Bloquear/Desbloquear" (mismo problema redundante), se dejó "Habilitar/Inhabilitar" (temporal, reversible). **A propósito NO se agregó "Eliminar"** — confirmaste que un Vendedor (persona de la empresa) no debe poder borrar permanentemente ni un cliente ni un ticket; eso queda exclusivo para ti.
7. Se agregó "🔑 Mi clave" para que el vendedor cambie su propia contraseña (pide la actual + la nueva dos veces).
8. Se borraron las 6 cuentas de prueba (`vend1`, `vendX`, `vendY`, `vSmoke`, `vSmoke2`, `vSmoke3`) — con backup previo.

Probado headless: un Beacon rechazado con cualquier clave que se le pruebe; un Vendedor entra solo con su clave correcta y falla con cualquier otra; cambiar la clave del vendedor invalida la vieja; un registro "viejo" sin `tipo` explícito sigue comportándose como Beacon automáticamente (no rompe nada de lo que ya había).

**Importante para cuando lo pruebes en vivo:** como no había ningún Vendedor real (los 6 que había eran de prueba y ya se borraron), vas a tener que crear uno nuevo desde Superadmin → "Nuevo referido" → elegir "Vendedor" → ponerle usuario y clave vos mismo, y pasársela a esa persona.

---

## Pendientes

1. **Empaquetado** — falta ejecutar/probar `StableTrackPro.spec` + `build_stabletrack.bat`. La ruta del daemon (`_correr_orquestador_bg`) ya se corrigió hoy para ser relativa, pero falta resolver qué `python.exe` usa el orquestador una vez el programa esté empaquetado con PyInstaller (hoy cae a `sys.executable`, que sería el propio .exe empaquetado, no un Python real).
2. **VPS central** — montar el servidor que corra la API HTTP + el daemon de resultados compartido. Incluye armar ahí un **daemon autónomo de Stake** (headless, sin depender de que alguien tenga Stake.com abierto en un navegador) — hoy la señal de Stake solo llega si el sitio está abierto manualmente, así que se desactivó el aviso automático por Telegram de "Stake caído" (avisaba todo el tiempo por algo normal); queda solo visible en "Salud de conexión" del superadmin para revisión manual.
   - **Confirmado en vivo (2026-08-03):** el receptor (puerto 8080) no respondía y la última señal real era del 1 de agosto — Danny confirmó que abrió la app varias veces y siguió igual. Causa de fondo: hoy el userscript (en el navegador con Stake abierto) y la app de StableTrack Pro TIENEN que estar en la MISMA máquina física, porque la señal viaja por `localhost` (127.0.0.1:8080), no por internet — si Stake está abierto en otro dispositivo/VPS distinto de donde corre la app, la señal nunca llega, sin ningún error visible. Esto es exactamente lo que el daemon autónomo de Stake en el VPS debe resolver de raíz: que nadie tenga que tener un navegador con Stake abierto en ningún lado. **Recordar arreglarlo ahí cuando se monte el VPS.**
3. **Móvil con control** — perfil de Dueño desde el teléfono.
4. ~~Limpiar cuentas de prueba antes de producción.~~ **Hecho (2026-08-03):** se borraron `dueno1`, `duenoX`, `duenoY` con `eliminar_cliente_db` (con backup previo). Solo queda `Grupo Majestic` (real).
5. **Auditar las ~350 funciones restantes** (UI pura, impresión/PDF, chat de soporte, alertas) — bajo riesgo de bug de negocio, quedaron fuera de este pase a propósito. Se puede retomar con `graphify query`.
6. ~~PDF de "Cierre de caja" incompleto~~ **Hecho (2026-08-03):** resultó estar más roto de lo que parecía (la función estaba cortada a la mitad, ni siquiera guardaba el archivo) — completado y probado, ver detalle arriba.
7. ~~Detalle cosmético: botón "Eliminar" de un cajero~~ **Hecho (2026-08-03):** ahora sí elimina de verdad (con clave del dueño); "Desactivar" sigue igual, reversible.
8. **Los arreglos multi-local (suspender por local, cajeros por local) están probados con datos simulados, no con un cliente real de más de un local** — hoy en la DB real ningún cliente tiene más de 1 local, así que nunca se ejecutó ese camino con datos reales. Cuando tengas o crees un cliente con 2+ locales, vale la pena confirmarlo en vivo (está en el checklist de abajo).
9. ~~Botón "Bloquear" del perfil Vendedor~~ **Hecho (2026-08-03):** se corrigió igual que en Superadmin, ver sección "Perfil Vendedor / Beacon" arriba.
10. **Nadie ha creado todavía un Vendedor real** — el perfil ya funciona pero no hay ninguna cuenta (las 6 que había eran de prueba y se borraron). Hay que crear uno real desde Superadmin para probarlo en vivo.
11. ~~"Deuda a vendedores/beacons" solo informativa, sin poder marcar como pagado~~ **Hecho (2026-08-03):** se agregó tabla `pagos_vendedor` (misma idea que `pagos`, pero en la dirección contraria — lo que NOSOTROS le pagamos a un referido, no lo que un cliente nos paga) y `registrar_pago_vendedor()`. `deuda_por_vendedor()` ahora resta lo ya pagado (`generado - pagado`); un vendedor completamente pagado deja de aparecer en la lista, igual que antes pasaba con "debemos > 0". Se agregó el botón "💵 Pago" en cada fila de "Deuda a vendedores", con el mismo diálogo que ya existía para clientes (monto + nota opcional). Probado headless: generado/pagado/debemos calculan bien, un pago parcial descuenta correctamente, pagar el resto hace que el vendedor desaparezca de la lista, y las dos ventanas (lista + diálogo de pago) se construyen sin errores.

---

## Checklist de prueba manual

Marca cada uno mientras lo pruebas. **Ordenado por perfil**, no por fecha: cuando
estás sentado probando el Dueño, una lista ordenada por sesión no te sirve.

Lo que yo ya comprobé por código va como *(verificado)* — aun así conviene que lo
veas, porque yo compruebo que **funcione**, no que **se vea bien** ni que **tenga
sentido para quien lo usa**.

Si algo está roto y ya lo sé, va marcado **⛔ ROTO** en el perfil donde te lo vas a
encontrar. **Ahora mismo no queda ninguno**: los dos que había —el orquestador
colgado del Cajero y no poder crear cajeros en el segundo local— están arreglados
y comprobados (2 sep 2026).

### Antes de empezar

**1. Levanta el servidor móvil**, que además es quien corre el orquestador:

```bash
.venv/Scripts/python.exe mobile/server.py
```

**2. Con eso el orquestador ya está corriendo.** Se sacó del Cajero —abrir una caja
tenía que ser instantáneo— y vive en `mobile/server.py`, en su hilo, cada 20
minutos. **No hace falta ningún VPS**: corre en esta computadora *(verificado en el
log real: `Orquestador: jornada actualizada`)*. El VPS, el día que lo tengas, será
solo dónde vive ese mismo proceso.

> Si cierras el servidor a media vuelta verás en `mobile/movil_api.log` un
> `Orquestador fallo: codigo 143`. **No es un fallo**: es el proceso hijo muriendo
> con su padre. No lo reportes.

**Credenciales** — comprobadas una por una entrando de verdad:

| Perfil | Usuario | Clave | Local |
|---|---|---|---|
| Superadmin | `SUPERADMIN` | la tuya | — |
| Admin | `luisvg` (Luis Vega) | `1234` | — |
| Admin | `valocho` (Valentina Ochoa) | `1234` | — |
| Dueño | `DUEÑO` | `1234` | Grupo Majestic |
| Cajero | `CAJ001` (Valentina) · `CAJ002` (Daniela) | `1234` | W Play |
| Cajero | `CAJNORTE` (Mariana) | `1234` | **W Play Norte** |

> **No hay perfil Vendedor.** `luisvg` y `valocho` son las dos únicas cuentas
> aparte del dueño y las dos son **admin**: `autenticar_vendedor` las rechaza, y en
> la base no hay ni una fila de tipo vendedor. Los puntos que hablaban de crear y
> probar un Vendedor quedan abajo, en «No se puede probar hoy».
>
> La clave del Superadmin no la escribo: no pude leerla y se sortea al azar en la
> instalación.

`CAJNORTE` (Mariana) la creé para poder probar **cajeros en dos locales a la vez**,
que hasta el 2 sep era imposible: W Play Norte no tenía ninguno y resultó que no se
podía crear.

---

### 1. SUPERADMIN — computadora

**Lista principal**
- [ ] Las columnas están alineadas: encabezado y filas coinciden *(verificado: 0 de
      8 desalineadas, medido a 1366 y a 1600 px)*
- [ ] **Sobra espacio a la derecha de los botones de acciones.** Conocido y **no se
      va a arreglar**: no lo reportes. Quitarlo obliga a ensanchar esa columna a
      427 px, y entonces la fila no cabe en 1366. Está medido y escrito en el código
- [ ] Ningún texto sale cortado a la mitad; los largos terminan en «…»
- [ ] La columna **ADMIN** muestra el de cada cliente, **con apellido**
- [ ] El 0,45% aparece **una sola vez arriba**, no en cada fila
- [ ] El scroll es delgado y del mismo estilo que el resto del programa
- [ ] Los períodos Hoy / Ayer / Semana / Mes / Total cambian los números

**Cliente**
- [ ] **Agregar**: pide todos los datos, incluido el **día de cobro**; **no** pide
      porcentaje ni número de locales
- [ ] **Info**: muestra los 12 datos y los locales **contados**, no escritos
- [ ] **Editar**: guarda y **NO borra el día de cobro** ni el margen del admin
- [ ] **Pago**: baja la deuda al instante
- [ ] **Transferir**: los tres destinos y dice cómo quedó *(verificado)*
- [ ] **Código**: uno por local
- [ ] Crear un cliente nuevo, generar su código de activación y **activar un
      dispositivo** con ese código
- [ ] Ficha de cliente: registrar un pago, inhabilitar y volver a habilitar
- [ ] **Eliminar** un cliente/local de prueba — pide la clave, borra todo, y
      «Inhabilitar» sigue siendo reversible (ya no aparece «Bloquear»)

**Tickets**
- [ ] No queda ningún ticket **sin resolver** *(verificado: 0 de 280)*
- [ ] Verás **106 tickets sin carrera enlazada**: es normal, no es un fallo. Son
      viejos, todos con resultado (93 perdedores, 12 vencidos, 1 ganador), resueltos
      por otra vía antes de que existiera el enlace
- [ ] **Historial** (botón «Ver tickets» de un cliente): las cabeceras alinean con
      los datos, se ven filas alternas en naranja, y funcionan los filtros de
      Estado / Tipo / Hipódromo / Cajero / Desde / Hasta
- [ ] **Aprobar un borrado de ticket** que pidió el Dueño: campana de notificaciones
      → aprobar con la clave de superadmin → el ticket desaparece del historial y la
      deuda/comisión del cliente baja lo correspondiente *(cuidado: no se deshace)*

**Equipo**
- [ ] Agregar Admin (el botón de Vendedor sigue ahí; hoy no se usa)
- [ ] Al tocar un admin: sus clientes, lo que le deben, lo que debe entregar
- [ ] Editar sus datos
- [ ] **Convertir en Admin** y **Reasignar admin**
- [ ] Eliminar (pide clave)
- [ ] **Pagar a un referido** desde «Deuda a vendedores» (botón «💵 Pago» en su
      fila): la deuda baja lo correspondiente y, si le pagas todo, desaparece de la
      lista

**Resto**
- [ ] **Cobranza**: confirmar un pago que reportó un admin
- [ ] **Avisos**: aprobar y rechazar una solicitud
- [ ] **Soporte**: responder y «dar por resuelta»
- [ ] **Salud**: estado de TVG, TwinSpires, Stake y el daemon

---

### 2. ADMIN — computadora  (`luisvg` o `valocho`)

Igual que el Superadmin **pero acotado**. Lo importante es lo que **NO** debe poder:

- [ ] Solo ve **sus** clientes *(hoy hay UN cliente, Grupo Majestic, y ningún
      vendedor; el «4 y 2» que decía esta lista antes ya no es cierto)*
- [ ] **NO** aparece el botón **Transferir** *(verificado)*
- [ ] **NO** puede crear Admins
- [ ] **NO** puede convertir un vendedor en Admin ni reasignarlo
- [ ] Sí puede: crear clientes, editar, cobrar, inhabilitar
- [ ] Reportar su pago al Superadmin y que quede **pendiente** hasta que confirmes
- [ ] Sus columnas también alinean *(verificado: misma pantalla que la del
      Superadmin, con una columna menos)*

---

### 3. DUEÑO — computadora  (`DUEÑO`)

**Arranque y navegación**
- [ ] **Abre rápido**: los botones aparecen enseguida *(verificado: 1,77 s → 0,69 s)*
- [ ] Al pulsar algo **no se queda pegado**. En concreto: abrir un local y hacer
      clic rápido en «Alertas» justo después — ya no debe pegarse la primera vez, y
      el nombre del local abierto se ve en negrita

**Cajeros** — aquí estaba el fallo gordo (arreglado el 2 sep)
- [ ] Crear, editar y bloquear un cajero **en W Play** (el local que ya tenía)
- [ ] **Crear un cajero en el SEGUNDO local (W Play Norte).** Hasta el 2 sep era
      **imposible** y el botón no hacía nada visible: por eso W Play Norte llevaba
      meses sin ninguno *(verificado: se crean dos seguidos sin problema)*.
      Al crearlo **te pide el «usuario de acceso» y lo eliges tú**: es lo que el
      cajero teclea para entrar y no puede repetirse. El número que sale impreso en
      el ticket se asigna solo
- [ ] Poner un usuario **que ya exista**: debe negarse y **decir por qué**
      *(verificado: «El usuario de acceso «CAJNORTE» ya lo usa otro cajero.»)*.
      Antes ponía «¿usuario de acceso repetido?» adivinando, y cuando la causa era
      otra te enseñaba una razón falsa
- [ ] La contraseña **no se guarda en texto plano**: opcionalmente
      `sqlite3 stabletrack.db "SELECT password FROM cajeros"` y confirmar que
      empieza por `pbkdf2_sha256$`
- [ ] El **PIN de cobro** funciona
- [ ] **Lista «Cajeros» por local**: entrar a W Play debe mostrar solo a Valentina y
      Daniela; entrar a W Play Norte, solo a Mariana
- [ ] **Ranking «Desempeño de cajeros»**: mismo chequeo, solo los del local abierto
- [ ] Editarle el nombre y la comisión a Mariana y que **no le toque nada a
      Valentina ni a Daniela** *(verificado: cambiar la clave de una no toca la de
      la otra, y borrar una no se lleva a ninguna más)*
- [ ] **Eliminar un cajero de prueba**: pide la clave, desaparece de la lista, y sus
      tickets viejos siguen en el historial

**Carreras y locales**
- [ ] **«Cerrar carrera» con alcance «Todos los locales»**: cierra/suspende para
      todo el negocio, como siempre
- [ ] **«Cerrar carrera» con alcance de UN local**: cerrarla solo en W Play — W Play
      Norte debe **seguir aceptándola**. La fila muestra «cerrada/suspendida en este
      local» y oculta el botón correspondiente
- [ ] **Reembolso tras suspender por local**: se reembolsan **solo** los tickets de
      W Play, y los de Mariana en W Play Norte **no se tocan**
- [ ] Esa decisión **sobrevive a cerrar y abrir** el programa *(se guarda en
      `suspendidas_locales.json`; si ese archivo se pierde las suspensiones se
      olvidan **en silencio** y esos tickets se resolverían como normales — por eso
      no se borra ni se saca de git)*
- [ ] **Suspensión automática por pocos caballos**: fijar un umbral alto (p. ej. 8)
      en Configuración y buscar una carrera real con ese campo o menos — debe
      suspenderse sola, reembolsar sus tickets y avisar por Telegram **una sola
      vez**. Con el umbral en 0, ninguna carrera debe suspenderse por esto

**Topes de pool e hipódromos**
- [ ] **«Topes de pool y exposición»** desde Hipódromos: se abre DENTRO de la misma
      ventana y «← Volver a Hipódromos» regresa a la lista sin cerrarla
- [ ] **Buscador** dentro de Topes de pool: filtra por nombre correctamente
- [ ] **Guardar un tope con el buscador activo**: NO debe borrar los topes de los
      hipódromos ocultos por el filtro
- [ ] **Apostado / Posible pago / Posible pérdida** reflejan solo la actividad de
      HOY (no deben salir montos si hoy no vendiste nada)
- [ ] **Un tope bajo bloquea apuestas**: fijarlo a un hipódromo con carreras abiertas
      hoy y apostar desde el cajero hasta pasarlo — debe bloquear con el mensaje
      correcto, y **no** activarse por tickets de otros días
- [ ] **Hipódromos permitidos**: verde = permitido, gris = apagado
- [ ] **Límites de apuesta y Topes de pool**: abrir con valores guardados y ver que
      salen con punto de miles (ej. «50.000»), y que se editan y guardan sin error

**Configuración, historial y cierres**
- [ ] La tarjeta de impresora **tiene contenido**, no está vacía
- [ ] Un solo botón de guardar para toda la página
- [ ] «Imprimir una prueba» saca papel
- [ ] **Historial**: filtros por período **y por rango de fechas** (Desde / Hasta),
      ya no aparece «Personalizado» en Período, el filtro Estado tiene los 7 estados
      con flecha, e Hipódromo solo lista los permitidos del cliente
- [ ] **Historial**: aparece la columna **ID CAJA** junto al nombre del cajero
- [ ] Los **dos locales** se ven por separado en Historial y en Cierres
- [ ] **Cierres**: descargar el PDF
- [ ] **Cierres con «Semana»**: aparece la columna Fecha con el desglose día por día
      y el TOTAL al final en azul
- [ ] **Solicitar el borrado de un ticket** al superadmin (pide tu clave de dueño)

**Soporte**
- [ ] Escribir a Marce y escalar a una persona
- [ ] Activar «Siempre encima», abrir otra ventana (p. ej. «Hipódromos permitidos»)
      SIN cerrarla, y confirmar que el chat **sí se puede cerrar** («✕ Cerrar» o la
      X del sistema)
- [ ] Escalar a una persona **sin escribir nada antes** y luego escribir: Marce NO
      debe volver con las preguntas frecuentes, debe salir la respuesta fija de «ya
      está con el equipo»
- [ ] Cerrar sesión y volver a entrar con una conversación escalada pendiente — el
      chat **no** debe borrarse

---

### 4. CAJERO — computadora

**Con `CAJ001` (Valentina — W Play)**
- [ ] Emitir un ticket sencillo y uno combinado
- [ ] Emitir una exótica (Exacta / Trifecta): verificar el cálculo de jugadas y el
      premio estimado
- [ ] Sale por la impresora térmica
- [ ] Cobrar, anular, reimprimir
- [ ] **Escribir un monto** (ej. «1000000») se ve como «1.000.000» mientras se
      escribe, no dígitos crudos
- [ ] **Historial**: sin «Personalizado» en Período, los 7 estados con flecha, y solo
      los hipódromos permitidos de ese cajero
- [ ] **CIERRE DE CAJA (PDF)**: genera de verdad, con sus números y la tabla de
      tickets
- [ ] **IMPRIMIR CIERRE** — revisa en el papel:
  - [ ] El nombre del negocio y el local
  - [ ] La hora exacta de emisión
  - [ ] **Todos** los estados con su conteo y su monto
  - [ ] «DEBE HABER EN CAJA» destacado
  - [ ] «Puede salir aún» si quedan premios sin cobrar
  - [ ] Renglones en blanco para Contado y Diferencia
  - [ ] Que **entre en el ancho del papel** sin cortarse ← esto solo se ve imprimiendo

**Con `CAJNORTE` (Mariana — W Play Norte)** ← lo que antes no se podía probar
- [ ] **Abre rápido.** Se le quitó el orquestador al arranque justamente por esto:
      antes cargaba lentísimo, y al cliente real eso no le puede pasar
- [ ] Entra con `CAJNORTE` / `1234` *(verificado: entra, y la clave mala se rechaza)*
- [ ] En el ticket impreso sale **W Play Norte** y su caja, no W Play
- [ ] Su **cierre de caja incluye solo sus tickets**, no los de Valentina ni Daniela
- [ ] Abrir las dos cajas **a la vez** y que ninguna vea los tickets de la otra

**Resolución de tickets**
> Requiere `mobile/server.py` corriendo (paso 1). No requiere VPS. El ciclo es de
> 20 minutos: si acabas de arrancarlo, dale ese margen.

- [ ] Una carrera reciente cierra y se resuelve sola (ganador/perdedor) **sin que
      nadie abra el Cajero**
- [ ] Un ticket que nazca sin carrera enlazada **se enlaza solo** en menos de 20
      minutos, sin que haya que acordarse de nada
- [ ] **Un caballo se retira** (scratch) antes de la carrera: su ticket se marca
      reembolso automáticamente
- [ ] **Ticket vencido**: dejar un ganador sin cobrar más de 24 h (o bajar
      `horas_cobro` en Configuración para probarlo rápido) — pasa a VENCIDO solo, su
      PIN se puede reusar, y aparece en el filtro Estado → Vencido

---

### 5. TELÉFONO — los mismos 3 perfiles

La regla: **todo lo que hay en la computadora debe estar en el teléfono**, salvo los
topes de pool y el perfil Cajero. Son Superadmin, Admin y Dueño.

**Superadmin y Admin**
- [ ] El Admin tiene **9 pestañas** *(verificado)*
- [ ] Períodos en el Resumen
- [ ] Botón de reportar pago **en el Resumen**, que pregunta **primero quién pagó**
      *(verificado)*
- [ ] Al tocar un admin **se abre otra pantalla**, no una tarjeta encima
- [ ] Si tocas varios, **no se apilan**
- [ ] Editar cliente y admin
- [ ] Agregar local desde la ficha del cliente
- [ ] Cierre en PDF
- [ ] El Admin **no** ve Transferir ni crear Admin
- [ ] **Conectar tu Telegram** en Mi cuenta

**Dueño**
- [ ] Historial con **rango de fechas**
- [ ] Cierre en PDF
- [ ] Conectar Telegram
- [ ] Los **dos locales** aparecen y se pueden mirar por separado

**En todos**
- [ ] Ningún «liquidación»: siempre dice **pagos**
- [ ] Ningún texto en argentino
- [ ] Los porcentajes con dos decimales, nunca `0.1499999`

---

### 6. El dinero — lo más importante

- [ ] Un admin se queda su parte y entrega la tuya *(verificado)*
- [ ] Tus clientes directos: **te queda el 100%**
- [ ] Al reportar un pago, la deuda baja en **todas** las pantallas
- [ ] El porcentaje **no se puede editar en ningún lado** *(verificado)*
- [ ] Confirmar el pago de un admin baja lo que debe
- [ ] La deuda de W Play más la de W Play Norte **da exactamente** la del cliente
      *(verificado por código; ahora que los dos locales tienen cajero se puede ver
      con tickets de verdad)*

---

### 7. Telegram

- [ ] El chat de soporte de un cliente llega **solo a su encargado**
- [ ] La solicitud de borrar un ticket, igual
- [ ] Un admin recibe avisos **solo de sus clientes**
- [ ] El aviso de cobro llega **el día anterior**, con el monto y a quién *(tarda un
      día en verse — el vigilante corre desde las 9 a.m.)*
- [ ] **Conectar el Telegram privado de un dueño real** («Mi Cuenta → Conectar mi
      Telegram»): detecta el chat_id y a partir de ahí las notificaciones le llegan
      **a él**, no al grupo del equipo. Este flujo nunca se probó en vivo
- [ ] Hacer una acción de configuración (crear cajero, guardar un tope, cambiar un
      límite) con su Telegram conectado — le llega el aviso a **su** chat privado
- [ ] La misma acción **sin** conectarlo — cae de respaldo al grupo del equipo, con
      el nombre del negocio en el mensaje
- [ ] **Responder un mensaje de soporte desde el grupo del equipo** (citando el
      mensaje del bot) — le llega al chat privado del cliente, o al respaldo
- [ ] **Provocar una caída real** (cerrar el daemon de TwinSpires a mano) y esperar
      el aviso al grupo: debe llegar **una sola vez**, no repetirse mientras siga
      caído, y avisar otra vez si se cae de nuevo tras recuperarse
- [ ] «Caída de datos (TVG/daemon)» **ya no aparece** como opción en «Alertas que
      quieres recibir» del dueño

---

### 8. Sistema, arranque y respaldo

- [ ] **Login** con una cuenta de dueño existente cuya contraseña siga en texto
      plano — debe funcionar igual que siempre y migrar sola, sin pedir nada nuevo
- [ ] **Cambiar contraseña** (dueño, cajero y superadmin por separado): sigue
      pidiendo la clave actual y funcionando en su sección aparte
- [ ] **Reiniciar la app** y confirmar que los daemons (TwinSpires / Stake /
      Resultados) vuelven a levantar solos **sin duplicarse**
- [ ] Existe la carpeta `respaldos/` con el archivo del día
- [ ] Pesa unos 3 MB *(verificado: la base de 7,1 MB queda en 3,2)*
- [ ] **Espacio en disco**: llegaste a 7 MB libres y eso **rompe el programa**
      (SQLite no puede escribir). Se vació la carpeta temporal —2,5 GB de basura— y
      ahora hay 8 GB. `Descargas` (34,9 GB) y `AppData` (25,1 GB) siguen ahí: eso es
      tuyo y no se toca
- [ ] *(Opcional)* Cortar internet un momento para que TVG falle: la app no debe
      caerse y debe recuperarse sola

---

### No se puede probar hoy

No están rotos: es que falta la cuenta o el dato con el que probarlos.

- [ ] ~~Crear un **Vendedor** real desde Superadmin y entrar con sus credenciales~~
      — **el perfil Vendedor ya no se usa.** El código sigue soportándolo, pero no
      hay ni una cuenta y las dos que existen (`luisvg`, `valocho`) son admin
- [ ] ~~Crear un **Beacon** y confirmar que NO puede entrar por el login~~ — mismo
      motivo
- [ ] ~~El reparto del vendedor: cobra el total y entrega el 0,45%~~ — sigue en el
      código, pero sin cuenta de vendedor no se puede ejecutar. Si alguna vez creas
      una, estos tres vuelven
- [ ] ~~Que las 4 cuentas de dueño de prueba no salgan mezcladas con clientes
      reales en el panel de superadmin~~ — **ya no existen**: en la base queda UN
      solo cliente, Grupo Majestic. El punto se cumplió por vaciado, no por
      arreglo

---

### Cómo reportarme un fallo

Con esto me alcanza para encontrarlo sin adivinar:

1. **Perfil y dónde** — «Dueño, en Cajeros del segundo local»
2. **Qué esperabas y qué pasó** — «debía crearlo, no hizo nada»
3. Una captura, si es algo que se ve

Lo único que no hace falta reportar: el hueco a la derecha de los botones del
Superadmin, y el `Orquestador fallo: codigo 143` al cerrar el servidor.

---

### Lo que YO ya comprobé por código

- Los 5 perfiles abren, y **206 botones de escritorio y 90 del móvil tienen su
  acción conectada** — ninguno suelto
- Paridad computadora ↔ teléfono: **0 huecos** sobre 59 botones
- El reparto de dinero cuadra en los dos niveles, sin un peso de diferencia
- El respaldo se puede **restaurar**: integridad ok y los mismos registros
- Columnas alineadas: **0 de 8 desalineadas** a 1366 y a 1600 px
- Tickets: **0 sin resolver** de 280
- Crear cajeros en el segundo local, y que editar o borrar uno no toque a los otros
- `CAJNORTE` entra con `1234`, y la clave incorrecta se rechaza

**Y esto es lo que NO estaba comprobando, que es de donde salen los fallos.** El
orquestador colgado del Cajero, las columnas corridas y no poder crear un cajero en
el segundo local **los encontraste tú usando el programa, no yo leyendo el código**.
Mis repasos eran de lectura, y esos fallos solo existen cuando algo se **ejecuta** o
se **mide**. El de los cajeros salió porque intenté crear uno de verdad.

Lo que sigo sin poder comprobar yo, y por eso está en tu lista: cómo se ve, si el
papel entra en la impresora, si los textos se entienden, y si el flujo tiene sentido
para quien lo va a usar todos los días.

## App móvil — primera versión (2026-08-04)

Se construyó una primera versión de la **app web móvil** (Dueño, Superadmin y Vendedor — el Cajero NUNCA entra desde el teléfono, ni con clave real).

### Qué se construyó

- `mobile/server.py` — servidor (FastAPI) que reutiliza toda la lógica de `StableTrackPro.py` (no se duplicó ni una fórmula). Login separado con token de 2 semanas. El login de Cajero **no existe** en este servidor — está estructuralmente excluido, no solo bloqueado por rol.
- `mobile/static/` — la app en sí (HTML/CSS/JS, sin instalar nada aparte): pantallas de Resumen, Historial, Cierres, Cajeros y Mi cuenta para Dueño; Clientes, Deuda a vendedores y Salud de conexión para Superadmin; Resumen y Mis clientes para Vendedor. Mismos colores y estilo que el programa de escritorio, con barra de pestañas abajo (como cualquier app de celular).
- Se instalaron las librerías necesarias (`fastapi`, `uvicorn`, `python-jose`, etc.) dentro del mismo `.venv` del proyecto — no afecta nada del programa de escritorio.
- Probado de punta a punta con datos reales: login y las 5 pestañas de Dueño, las 2 de Vendedor, rechazo correcto de Superadmin con clave mala, y — el punto más importante — **una clave real de Cajero fue rechazada correctamente** por el login móvil.

### Cómo probarlo (por ahora, sin VPS)

El servidor corre en la misma PC que ya tiene el programa. Por ahora es local: para entrar desde el teléfono, el celular tiene que estar en el mismo WiFi que la PC, y se entra escribiendo la IP de la PC en el navegador del teléfono (algo como `http://10.2.0.2:8100`, la IP exacta la imprime el servidor al arrancar).

Más adelante, cuando se mueva a un VPS, esto se vuelve una dirección normal de internet (sin depender del WiFi) — no hace falta reescribir nada de lo ya hecho para ese cambio.

### Falta por construir (no es un bug, es lo que sigue)

- [ ] Pantallas de **acción** (no solo de ver): registrar pago, crear/editar cliente o cajero, cambiar contraseña, generar código, aprobar solicitudes de eliminar ticket — hoy la app móvil solo muestra información, no permite hacer cambios todavía.
- [ ] Configuración, Alertas y Soporte del Dueño en la versión móvil.
- [ ] Ficha de cliente, dispositivos y notificaciones del Superadmin en la versión móvil.
- [ ] Ícono real de la app (hoy es un ícono placeholder básico).
- [ ] Probar de verdad desde un teléfono físico (hasta ahora se probó por navegador en la PC).

### Pendiente arquitectónico (antes del VPS, no antes de probar hoy)

`hipodromos_permitidos`, límites y otros ajustes hoy viven en un archivo local `config.json` en la PC, no en la base de datos por cliente. Para un VPS con varios clientes reales eso hay que moverlo a la base de datos — no bloquea nada de lo de hoy (todo corre local, un solo negocio real por ahora), pero hay que resolverlo antes de subir esto a un servidor compartido.

### Checklist de auditoría manual completa

Se armó una checklist interactiva con todo lo construido en el proyecto hasta ahora (Cajero, Dueño, Superadmin, Vendedor/Beacon, multi-negocio, Stake/TVG/TwinSpires, y la app móvil nueva) para ir marcando a mano qué se probó y qué falta: https://claude.ai/code/artifact/d46a2384-9396-4833-9d0c-77f6198391e6 — el progreso se guarda solo en el dispositivo donde se abra.

## Segunda tanda de la app móvil + colores del historial (2026-08-04, tarde)

### Bugs corregidos

- **Login de Superadmin rechazaba la clave correcta desde el celular**: el usuario "SUPERADMIN" se comparaba exigiendo mayúsculas exactas, igual que el escritorio, pero en el teclado del celular (con autocapitalize apagado a propósito) es fácil escribir "superadmin" en minúscula. Ahora la comparación del usuario del Superadmin ignora mayúsculas/minúsculas SOLO en el login móvil.
- **Colores del estado en TODOS los historiales estaban al revés**: "Perdedor" (el cliente pierde, plata a favor del negocio) se mostraba en rojo, y el ganador esperando cobro (plata que debemos) en verde — exactamente al revés de lo útil. Corregido en los 3 historiales de escritorio (Cajero, Dueño, Superadmin) y en la app móvil:
  - 🟢 **Perdedor** = verde (bueno para el negocio)
  - 🔴 **Pendiente de cobro** (ganó, no se le ha pagado) = rojo (plata que debemos)
  - ⚫ **Abierto** (la carrera todavía no se resolvió) = negro/neutro
  - Cobrado = azul, Reembolso = naranja, Suspendida = ámbar, Vencido = gris, Anulado = gris — sin cambios.
- **Cierre de caja (PDF) no indicaba de qué local era**: el nombre de archivo y el encabezado solo decían "cierre_2026-08-04.pdf" / "CIERRE DE CAJA". Ahora, si la caja pertenece a un local, el archivo se llama `cierre_NombreDelLocal_2026-08-04.pdf`, el encabezado del PDF dice "CIERRE DE CAJA — NombreDelLocal", y el campo "Sede:" ya no queda en blanco.

### Nuevo en la app móvil (perfil Dueño)

- **Cerrar / Suspender carrera** (pestaña "Carreras" nueva): lista las carreras del día por hipódromo (solo los permitidos), con buscador por hipódromo o número, y botones Cerrar/Suspender que piden la contraseña del dueño — igual que en el escritorio. El alcance (todos los locales o uno específico) se elige arriba.
- **Cobrar / Anular / Solicitar eliminación de un ticket**: al tocar un ticket en el Historial se abre su detalle con estos 3 botones (según el estado), cada uno pide la contraseña del dueño antes de ejecutar.
- **Selector de local**: ahora aparece en Resumen, Historial, Cierres, Cajeros y Carreras cuando el negocio tiene más de un local — antes solo estaba en Historial.
- **Filtros completos en Historial**: se agregaron Tipo, Hipódromo, Cajero y Desde/Hasta (antes solo había Estado y buscador).
- **Cierres con selector de período** (Hoy / 7 días / 30 días / Todo) en vez de quedar fijo en 7 días.
- **Resumen**: ahora también muestra tickets vencidos y reembolsados del día (antes solo emitidos/anulados).
- **Número de carrera visible** en el historial (móvil y los 3 historiales de escritorio) — antes no se veía en ningún lado.

### Confirmado con Danny

- La comisión que se le cobra al **cliente (dueño)** es la que se le aplica a cada ticket que emite (`porcentaje` del cliente × monto apostado, sumado ticket por ticket) — confirmado, así funciona (`calcular_deuda_cliente`).
- La comisión de los **vendedores/beacons** es sobre el TOTAL apostado por todos sus clientes referidos combinados (`referido_pct` del cliente × lo apostado por ese cliente, sumado entre todos los clientes de ese vendedor) — confirmado, así funciona (`deuda_por_vendedor`).

### Pendiente / nota para más adelante

- El ícono placeholder de la app móvil (`mobile/static/icon.svg`, el cuadro azul con 🏇) **es el ícono definitivo** que se usará al empaquetar todo — no hay que rediseñarlo después, solo reutilizarlo.

## Filtro de hipódromo en Historial móvil + caché (2026-08-04, noche)

- **Reportado por Danny**: al filtrar por "Indianapolis" no salía ningún ticket, y notó que no aparecían todos los hipódromos activos del día en el desplegable.
- **Verificado con tus datos reales** (sin tocar nada): el filtro por "Horseshoe Indianapolis" SÍ trae los 8 tickets correctos cuando se prueba directo — el motor de filtrado en sí está bien.
- **Encontrado y corregido**: el desplegable de hipódromos del Historial solo se armaba con los hipódromos que YA tenían algún ticket (5 en tu cuenta), no con todos los que están activos hoy. Ahora combina ambas fuentes — pasó de mostrar 5 a mostrar 18 hipódromos.
- **Corregido también** (posible causa de que pareciera "no traer nada" con una versión vieja de la app en el celular): el servidor ahora le dice al navegador del celular que nunca guarde en caché los archivos de la app — así cada actualización se ve al instante, sin tener que borrar caché a mano.
- **IP de la PC cambió otra vez**: ahora es `192.168.18.37` (antes 192.168.20.27) — cambia cada vez que se reinicia el router. Se agregó una regla de firewall (`New-NetFirewallRule ... -LocalPort 8100`) para que Windows no bloquee la conexión desde el celular sin importar qué Python la sirva.

## Carreras cerrables: solo mostrar las que siguen abiertas (2026-08-04, noche)

- **Reportado por Danny**: en "Carreras" (móvil) salían TODAS las carreras del rango horario, incluidas las que ya habían cerrado — debían salir solo las abiertas.
- **Causa real**: el servidor móvil corre en un PROCESO APARTE del programa de escritorio, así que no tiene en memoria la lista viva de hipódromos que llena el scraper de TVG — sin eso, no podía saber cuáles ya habían cerrado por Stake o TwinSpires.
- **Arreglado**: se reimplementó la detección de cierre (Stake, TwinSpires/multi-fuente, cierre manual, y respaldo por reloj a los 25 min de la hora programada) leyendo directamente los mismos archivos compartidos que usan esos daemons, sin depender de esa lista en memoria. Probado contra tus datos reales: pasó de mostrar 63+ carreras del rango horario a solo las 63 realmente abiertas ahora mismo (ej. Finger Lakes bajó de 8 a solo la 6, 7 y 8, que son las que no han corrido).

## Corrección urgente: Carreras no mostraba nada (2026-08-04, noche)

- **Causa**: al agregar las funciones de detección de cierre real (cambio anterior), la conexión entre la dirección `/api/dueno/carreras_cerrables` y su función quedó pegada por error a una función auxiliar interna en vez de a la función correcta — typeo mío al insertar código, dejaba la pantalla completamente vacía.
- **Corregido y verificado en vivo**: vuelve a traer las carreras abiertas normalmente (probado contra tu cuenta real: 12 hipódromos con carreras abiertas ahora mismo).
- **Además**: si de verdad no queda ninguna carrera abierta (no por un filtro de búsqueda), ahora aparece el mensaje "✓ No hay carreras abiertas en este momento" en vez de una pantalla en blanco o un mensaje de error de búsqueda.

## Bug crítico de fecha (UTC vs local) + PDF de cierre en móvil (2026-08-04, madrugada)

- **Causa real de "siguen saliendo todas las carreras" y "The Meadows sale sin haber corrido"**: las consultas del servidor móvil usaban `date('now')` de SQLite, que es la fecha en UTC. Justo pasada la medianoche UTC (que acá todavía es la tarde/noche del día anterior), esa fecha ya no coincidía con la fecha LOCAL que usa el resto del programa para guardar las carreras del día — la consulta buscaba el día equivocado. Corregido: ahora usa la fecha local de la PC, igual que el resto del sistema.
- **Sobre "The Meadows"**: confirmado que la base de datos SÍ tiene 4 carreras cargadas hoy para The Meadows (10:36–11:06 AM), pero con un patrón raro (muy juntas, muy pocas) comparado con un día normal (10-16 carreras) — parece un dato parcial/viejo del scraper, no algo que inventó el filtro. No se investigó más a fondo el porqué (queda pendiente si vuelve a pasar) — el filtro por horario ya lo excluye igual porque quedó muy en el pasado.
- **Nuevo: botón "📥 Descargar cierre (PDF)"** en la pantalla de Cierres del móvil — genera un PDF con el mismo período/local que se esté viendo (resumen + detalle por caja), con el mismo diseño y colores que el PDF del escritorio. Probado contra datos reales.

## Pregunta de Danny: ¿lee cualquier impresora?

Revisado el código de impresión (`_enviar_a_impresora`, `StableTrackPro.py` línea ~9413). Usa 3 métodos en orden:
1. **Driver de Windows** — busca una impresora YA INSTALADA cuyo nombre contenga literalmente "Xprinter 58IIH". Si el nombre es distinto, no la encuentra.
2. **USB directo (ESC/POS)** — primero prueba una lista de modelos Xprinter conocidos (por ID de fabricante), pero si no encuentra ninguno, cae a un respaldo genérico que busca CUALQUIER impresora USB que se identifique como clase "impresora" — esto sí podría reconocer otras marcas de impresoras térmicas, pero no está garantizado (depende de que el modelo respete el estándar).
3. **PDF de respaldo** — si ninguno de los dos anteriores funciona, genera un PDF de 58mm que hay que imprimir a mano (no es automático).

**Conclusión honesta**: no está garantizado que funcione "sin tocar nada" con una impresora de otra marca — está afinado para la Xprinter que probaste. Si vas a usar otro modelo/marca en otro local, lo más seguro es probarlo primero con un ticket de prueba antes de ponerlo en producción. Si me decís qué modelo pensás usar, reviso si ya está en la lista o hay que agregarlo.

## Impresora configurable + dirección fija por nombre (2026-08-05, madrugada)

- **Impresora**: antes el nombre de la impresora estaba fijo en el código ("Xprinter 58IIH"). Ahora hay un campo nuevo en **Configuración → Ajustes del sistema → "Nombre de la impresora"**: se pone el nombre (o parte de él) tal como aparece en Windows → Impresoras y escáneres, y el ticket sale ahí — así cada caja/local puede tener una impresora distinta sin tocar código. Si el campo queda vacío, sigue usando "Xprinter 58IIH" por defecto (no rompe lo que ya funciona).
  - **Ojo — pendiente de aclarar con Danny**: esto cubre el método "impresora instalada por nombre" (el primero de los 3 que prueba el sistema). El método USB directo (ESC/POS) sigue limitado a una lista de modelos conocidos + un respaldo genérico para cualquier impresora USB que se anuncie como clase "impresora" — no se tocó, porque ese camino no depende de un nombre configurable sino del hardware en sí.
- **IP de la PC que cambia todo el tiempo**: se agregó `stabletrack.local` (protocolo mDNS/Bonjour, igual al que usan las impresoras de red y los Chromecast) — en teoría, entrando a `http://stabletrack.local:8100` desde el celular ya no hace falta buscar la IP nunca más, sin importar cuántas veces cambie. **No se pudo verificar 100% desde esta misma PC** (una limitación normal de probar multicast contra uno mismo, no significa que esté roto) — hay que probarlo directo desde el celular. Si no conecta así, puede faltar una regla de firewall más (UDP 5353, mDNS) — mismo patrón que la de TCP 8100 de antes.
  - Alternativa más robusta a futuro: reservar la IP de esta PC en el router (IP fija por MAC) — eso sí es 100% infalible dentro de esta misma red, pero hay que entrar al router a configurarlo (fuera de lo que yo puedo hacer).
- **Mockup del ticket impreso**: armado con el formato EXACTO línea por línea (58mm, 32 columnas) que usa el sistema real, con dos ejemplos (apuesta simple y exacta con 3 jugadas): https://claude.ai/code/artifact/1875c44b-f8ef-4389-8719-a4d33b15cc49

## Paridad completa Superadmin y Vendedor en móvil (2026-08-05, madrugada)

Se completaron ambos perfiles en la app móvil para que tengan las mismas funciones que en la computadora (antes solo mostraban listas, sin poder hacer nada).

### Superadmin — nuevo en móvil
- **Clientes**: crear cliente (con generación automática del código de activación), editar datos, habilitar/inhabilitar, eliminar permanente (pide clave), registrar pago, generar código adicional, ver tickets/historial de cualquier cliente con buscador.
- **Vendedores** (antes "Deuda vend."): ahora es gestión completa — crear referido (Beacon o Vendedor), editar, habilitar/inhabilitar, eliminar (pide clave), pagar comisión. La deuda sigue visible en cada fila.
- **Avisos** (pestaña nueva): bandeja de notificaciones — aprobar/rechazar solicitudes de eliminar ticket y de resetear contraseña, igual que en escritorio.
- **Mi cuenta** (pestaña nueva): cambiar la contraseña de superadmin.

### Vendedor — nuevo en móvil
- **Mis clientes**: crear cliente nuevo (crea también su local principal), generar código de activación adicional, registrar pago, habilitar/inhabilitar.
- **Mi cuenta** (pestaña nueva): cambiar mi propia contraseña.

### Otros ajustes de esta tanda
- **Login de Superadmin "clave incorrecta" en el celular**: se blindó el campo de contraseña contra autocorrección/autocapitalización del teclado del celular (`autocapitalize="off" autocorrect="off" spellcheck="false"`) — un candidato real para el problema, además de la corrección de mayúsculas del usuario ya aplicada antes.
- **"Ojito" para ver la contraseña**: agregado en el login y en el modal de confirmación (pedido explícito de Danny — "a veces no estoy seguro de si la estoy escribiendo mal").

### Probado
Todo se probó de punta a punta contra el servidor real (crear/editar/habilitar/pagar/generar código/eliminar, para cliente y vendedor; aprobar/rechazar notificaciones; cambio de contraseña) usando cuentas de prueba temporales creadas y borradas en esta sesión — no se tocó ningún dato real ni la contraseña real de superadmin.

### Pendiente / no cubierto en esta tanda
- Gestión de **dispositivos activados** por cliente (ver/revocar) — no se agregó todavía.
- El formulario de "Nuevo cliente" en móvil es más compacto que el de escritorio (le faltan campos secundarios como "medios de pago" y "notas" en la pantalla, aunque el backend ya los soporta si se quieren agregar).

## Cierres: todos los estados + sección de Notas (2026-08-05)

- **Cierres (móvil, tarjeta y PDF)** ahora muestra TODOS los estados posibles con tickets (Abierto, Pendiente, Cobrado, Perdedor, Reembolso, Suspendida, Vencido, Anulado) — antes en la tarjeta solo se veían los números de apostado/pagado/utilidad, y en el PDF solo "Cobrados" y "Anulados".
- **Sección "📝 Notas" nueva** al final de Cierres (tarjeta y PDF): por ahora muestra tickets que se eliminaron definitivamente durante el período (con fecha) — son la única acción que hace que un ticket desaparezca sin dejar ningún rastro en los números, así que si no se avisa ahí, se pierde esa información. Solo aparece si hubo alguno; si no, no se muestra nada.
- **Límite de dispositivos**: se confirmó (no había que corregir nada) que ya solo se aplica al perfil Cajero — el login de Dueño, Vendedor y Superadmin nunca pasa por el chequeo `verificar_dispositivo`.

## Investigando: clave de Superadmin y mDNS (2026-08-05)

- **Clave de Superadmin**: se confirmó que el archivo `.superadmin_flags.json` (guarda la clave si se cambió alguna vez) existe desde el 27 de julio y se modificó por última vez el 2 de agosto — es decir, la clave YA fue cambiada hace tiempo, antes de esta sesión. No se encontró ningún .exe compilado ni otra copia del programa — Danny corre el mismo `StableTrackPro.py` que edito yo. Sigue sin explicarse del todo por qué el escritorio deja entrar con "super2026" si la clave guardada no es esa — pendiente de una prueba puntual de Danny (cerrar sesión y volver a escribirla desde cero) para aclararlo del todo.
- **mDNS (`stabletrack.local`)**: la regla de firewall ya se agregó pero sigue sin conectar. La red WiFi de esta PC está categorizada como "Público" en Windows, lo que restringe más el descubrimiento por la red — cambiarla a "Privado" es el siguiente paso a probar (no lo hice yo, requiere confirmación).

## Clave de Superadmin restablecida a super2026 (2026-08-05)

Danny confirmó que nunca cambió la clave y que siempre fue "super2026". Se restableció directamente (pedido explícito) — verificado que ahora `super2026` funciona correctamente tanto en escritorio como en el celular. No se tocó ningún otro dato guardado (se preservó `debug_cierre_log`).

## Selector de local + Resumen de Superadmin (2026-08-05)

- **"En Dueño no hay nada que deje escoger el local"**: la causa era que el selector de local se escondía cuando el negocio tenía UN SOLO local (tu caso: solo "W Play") — no era que faltara, es que nunca lo llegabas a ver. Ahora se muestra siempre, tengas 1 local o varios, en Resumen/Historial/Cierres/Carreras.
- **Superadmin: elegir cliente y después su local**: agregado — dentro de "Ver tickets" de un cliente ahora aparece el selector de local de ESE cliente para filtrar.
- **Superadmin: pestaña "Resumen" nueva** (primera pestaña) — antes el móvil iba directo a la lista de clientes sin ningún panel general. Ahora muestra los mismos números que el panel principal de escritorio: clientes activos/total, tickets, apostado, tu comisión, **deuda total que te deben**, y **lo que le debemos a los vendedores**.

## Vendedor completo + seguridad de claves + pagos con fecha real (2026-08-05)

### Vendedor — funciones que faltaban en el móvil (ya agregadas)
- **Ver comisiones** (apostado total, % , generado, historial de pagos de ese cliente).
- **Editar cliente** (nombre del local, nombre, apellido, país, % comisión, contacto).
- Ya existía: crear cliente, generar código, registrar pago, habilitar/inhabilitar, cambiar mi propia clave.

### 🔒 Seguridad: se eliminó "cambiar contraseña del cliente"
Danny reportó que esto es un error de seguridad — una vez entregada la cuenta, ni el vendedor ni el superadmin deben poder tomarle la clave a un cliente sin que él lo pida. **Se eliminó por completo**, en las 4 partes donde existía: SuperAdminApp y VendedorApp de escritorio, y lo que yo mismo había agregado hoy en el móvil (Vendedor). El único camino que queda es el flujo de "olvidé mi clave" (el cliente pide, el superadmin aprueba, se le avisa a él).

### "Generar código" corregido — ahora es estable
Confirmado el error: antes cada clic generaba un código NUEVO (en vez de reusar el existente y solo ajustar la cantidad de dispositivos). Corregido en escritorio (Vendedor) y en móvil (Superadmin y Vendedor) — probado: pedirlo dos veces seguidas da el MISMO código.

### Pagos: fecha real + medio de pago + historial (MÓVIL — escritorio pendiente)
- El campo "Periodo" (texto libre) se reemplazó por una **fecha real** (calendario o escrita a mano) en el formulario de registrar pago, tanto para Superadmin como para Vendedor.
- Se agregó el campo **"Medio de pago"** (Efectivo/Transferencia/Zelle/Pago móvil/Otro).
- Se agregó la base de datos (`medio_pago` en las tablas `pagos` y `pagos_vendedor`, migración automática).
- **Pestaña nueva "💵 Pagos"** en Superadmin (todos los clientes) y en Vendedor (solo los suyos) — historial completo con fecha, cliente, monto, medio de pago y nota.
- **Pendiente**: esto mismo (fecha real + medio de pago + historial) todavía NO está en la versión de escritorio — los diálogos de "Registrar pago" ahí siguen con el campo "Periodo" viejo. Queda para la próxima tanda.

### Investigado (respuestas, sin cambios de código todavía)
- **Límite de dispositivos del Cajero**: por defecto es 0 = SIN LÍMITE (no 1), a menos que el dueño lo configure manualmente en Configuración. Si Danny quiere que sea SIEMPRE 1 dispositivo por defecto (no opcional), hay que cambiar el valor por defecto — pendiente de confirmación.

### Pendiente (pedido, no alcanzado todavía)
- ~~Clientes de Vendedor deben verse con drill-down a sus locales~~ → **HECHO**, ver sección "Vendedor: clientes con sus locales específicos" más abajo.
- ~~Corregir la tabla de escritorio de Vendedor/Superadmin~~ → **HECHO**, ver sección de tablas más abajo.

## Pagos con fecha real en escritorio + tablas mejoradas + locales por cliente (2026-08-05)

### Pagos con fecha real + medio de pago — ahora también en escritorio
- Los 3 diálogos de "Registrar pago" (Superadmin→cliente, Superadmin→vendedor, Vendedor→cliente) reemplazaron el campo "Periodo" (texto libre) por una **fecha real** con selector de calendario (📅, popup propio sin dependencias) + escritura manual, y agregaron **"Medio de pago"** (Efectivo/Transferencia/Zelle/Pago móvil/Otro).
- **Historial de pagos en escritorio**: nuevo, en Superadmin (clic en la tarjeta "Deuda total" del panel principal) y en Vendedor (botón "💵 Historial de pagos" arriba) — tabla con fecha, cliente, monto, medio de pago y nota, filas alternas en naranja.

### Tablas de Vendedor y Superadmin — filas alternas + separación + botones que ya no se cortan
- Ambas tablas de clientes ahora tienen **filas alternas de color** para diferenciar un cliente del siguiente de un vistazo, con una línea de separación más marcada entre filas.
- **Vendedor**: los 5 botones de acciones se partieron en 2 líneas cortas (antes una sola línea se salía del borde de la ventana, como mostró la captura).
- **Clic en el nombre del cliente → ver sus locales**: agregado en Vendedor (Superadmin ya lo tenía, con flecha ▸/▾ para desplegar).

### Móvil: Vendedor también puede ver los locales de un cliente
Botón nuevo "🏢 Ver locales" en el detalle de cliente del Vendedor (móvil) — mismo criterio que ya tenía Superadmin.

### Nota (ya superada)
En su momento el drill-down solo listaba los locales sin funciones propias. Eso quedó completado después — ver "Vendedor: clientes con sus locales específicos" más abajo.

## Límite de dispositivos por defecto = 1 (2026-08-05)

Aclarado el malentendido: son dos cosas distintas — el "número de dispositivos" que se configura en Superadmin/Vendedor al crear un cliente es cuántas CAJAS puede tener (CAJ001, CAJ002...), no cuántos dispositivos puede usar UNA sola caja a la vez. Esto último (`limite_dispositivos`) por defecto era 0 = sin límite. Cambiado a **1 por defecto** — una caja ya no puede abrirse en dos dispositivos a la vez a menos que el dueño lo autorice explícitamente. Verificado antes de aplicar: ningún cajero real tenía más de 1 dispositivo activo, así que no se bloqueó a nadie.

## Orden de columnas de TODOS los historiales (2026-08-05)

Pedido de Danny: el número de carrera no puede quedar de último. Orden nuevo, aplicado en **todos los historiales de todos los perfiles**:

**Hipódromo → Apuesta → Carrera → Monto → Estado**

(las columnas de identificación —código, PIN, cajero, ID caja, fecha— siguen adelante de ese bloque, como estaban).

- **Cajero (escritorio)**: reordenado; "TIPO" pasó a llamarse **"APUESTA"**.
- **Dueño (escritorio)**: reordenado y además se **agregó la columna HIPÓDROMO**, que antes ni existía en ese historial.
- **Superadmin (escritorio)**: reordenado (carrera pasó de antes a después de la apuesta).
- **Móvil — Historial del Dueño** y **Móvil — Ver tickets de Superadmin**: la línea de detalle de cada ticket ahora dice `Cajero · Hipódromo · Apuesta · Carrera #N` (antes la carrera iba al final, después del hipódromo, y no se mostraba el tipo de apuesta).
- **Detalle de un ticket (móvil)**: mismo orden.

Sobre el nombre de la columna: Danny sugirió "Caballos apostados" pero pidió buscar otro nombre. Se dejó **"Apuesta"** porque esa columna no muestra caballos sino el TIPO de jugada (Ganador, Exacta, Trifecta, Pick 4…); los caballos ya salen en el detalle del ticket y en el PDF.

## Vendedor: clientes con sus locales específicos (2026-08-05)

Pedido: "los clientes en Vendedor también deben verse en la lista como el cliente general y al presionarlo abre los locales que tiene ese cliente y sus propias funciones específicas de ese local. Esto en ambas versiones del programa."

### Escritorio (VendedorApp)
- El nombre del cliente ahora tiene **flecha ▸/▾**: al hacer clic se **despliegan sus locales debajo**, en vez de abrir una ventana aparte (mismo comportamiento que ya tenía Superadmin).
- Cada local muestra **sus propios números**: cantidad de tickets, apostado y comisión generada por ese local (antes solo se veía el total del cliente).
- Cada local tiene **sus propias acciones**: `Info` (ficha completa del local), `✏ Editar local` (nombre, encargado, dirección, ciudad, país, teléfono, email, límite de cajeros) y `Activar/Desactivar`.
- El vendedor **no** puede eliminar locales (eso queda solo en Superadmin, que pide clave) ni tocar claves de nadie.
- Si un cliente tiene tickets viejos sin local asignado, aparece un renglón "Sin local asignado" solo informativo (sin botones, porque no hay un local real que editar).

### Móvil
- Nuevo endpoint enriquecido `GET /api/vendedor/clientes/{cid}/locales`: además de los datos del local devuelve `tickets`, `apostado`, `comision` y el `%` — los mismos números del escritorio.
- Nuevos endpoints `PUT /api/vendedor/locales/{lid}` (editar) y `POST /api/vendedor/locales/{lid}/activo` (activar/desactivar). Ambos validan que el local sea de un cliente **de ese vendedor**; si no, responden 403.
- En la app: "🏢 Ver locales" ahora lista los locales con sus números, y **al tocar un local se abre su propia ficha** con sus acciones (activar/desactivar, editar local) — igual que el desplegable de la computadora.

## Auditoría de la versión de teléfono (2026-08-05)

Probado en vivo contra datos reales (Grupo Majestic, cliente_id=1) y la cuenta de prueba `luisvg`.

### Lo que SÍ está verificado funcionando
- Los 3 perfiles entran y navegan sin errores de consola ni del servidor.
- **Aislamiento por rol probado**: un Dueño pidiendo endpoints de Superadmin o Vendedor recibe **403**; un Vendedor pidiendo los de Dueño o Superadmin, **403**; sin token, **401**. No hay filtración entre perfiles.
- Endpoints nuevos de locales del Vendedor: editar (200), activar/desactivar (200), nombre vacío rechazado (400), local de otro vendedor rechazado (403). Los datos de prueba se revirtieron.
- Historial con el orden nuevo de columnas, Cierres con desglose por estado, Carreras cerrables, Resumen: todos cargando bien.

### Arreglado durante la auditoría
- **Filas del historial descuadradas**: cuando la línea `Cajero · Hipódromo · Apuesta · Carrera #N` era larga, se partía y **empujaba el chip de estado** fuera de su sitio. Ahora el texto envuelve en su propia columna y el chip queda fijo arriba a la derecha.
- **Guion suelto en la ficha del local** cuando no tenía ciudad ni encargado: esa línea ahora simplemente no se muestra.
- **`.dict()` de Pydantic (deprecado)** en 4 endpoints → cambiado a `model_dump()`. Ya salía warning en el log y en Pydantic 3 habría roto los formularios de editar cliente/vendedor/local.

### Lo que le FALTA al teléfono (comparado con la computadora)

**Perfil Dueño — es el más incompleto.** En la PC el Dueño tiene 5 secciones por local + 4 de gestión; en el teléfono tiene 6 pestañas y faltan:
1. **Hipódromos permitidos** — no se puede restringir en qué pistas apuestan los cajeros. En la PC es una función central del control de riesgo.
2. **Configuración** — topes de pool por hipódromo y por carrera, límites de apuesta, incentivo al jugador, impresora. Nada de esto se toca desde el teléfono.
3. **Alertas** — la campana con los avisos del negocio (topes alcanzados, caídas de conexión, cajeros) no existe en móvil.
4. **Soporte** — el chat con el equipo no está.
5. **Gestión de cajeros**: en móvil la pestaña Cajeros es **solo de lectura**. En la PC el Dueño puede crear, editar, cambiar clave, activar/desactivar y eliminar cajeros.
6. **Agregar / editar locales** — no está.
7. **Cambiar su propia clave** — Superadmin y Vendedor sí pueden desde el teléfono; el Dueño **no**. Es una inconsistencia clara.

**Perfil Superadmin** — bastante completo. Falta: gestión de dispositivos por cliente (el botón "🖥 Dispositivos" de la PC) y eliminar locales.

**Perfil Vendedor** — el más parejo con la PC después de los cambios de hoy. No le falta nada relevante.

### Recomendación de prioridad
1. **Cambiar clave del Dueño** (5 min, cierra una inconsistencia obvia).
2. **Alertas del Dueño** — es lo que más se consulta desde el teléfono estando fuera del local.
3. **Gestión de cajeros del Dueño** (crear / activar / desactivar / clave) — lo segundo más pedido en la práctica.
4. **Hipódromos permitidos** y **topes/límites** — son de riesgo, y poder tocarlos desde el teléfono estando fuera vale mucho.
5. Configuración completa y Soporte pueden quedar solo en la PC sin drama.

### Nota de diseño y flujo
El diseño general está bien y es coherente: mismos colores del escritorio, chips de estado con el criterio de Danny (verde = a favor, rojo = se debe), filas alternas naranja en historiales, barra inferior clara y objetivos táctiles grandes. Un patrón a vigilar: las fichas de detalle se **apilan** (cliente → local → formulario) y cada una se cierra por su cuenta; con 3 niveles abiertos hay que cerrar 3 veces. Funciona, pero si se agregan más niveles conviene pasar a una navegación con "atrás" real.

## Dueño completo en el teléfono + Configuración rehecha (2026-08-05)

### Configuración de escritorio — un solo botón de guardar
- **Antes**: cada tarjeta tenía su propio «Guardar» (5 botones). Había que pulsar cinco veces, era fácil perder cambios de una tarjeta al guardar otra, y al agregarle el campo de impresora a «Ajustes del sistema» su botón dejó de caber (se ve en la captura de Danny).
- **Ahora**: un único **«💾 GUARDAR TODA LA CONFIGURACIÓN»** abajo de la página, fijo con `side="bottom"` para que nunca deje de caber por más que crezcan las tarjetas. Cada tarjeta se validó por separado (`_aplicar_incentivo`, `_aplicar_sistema`, `_aplicar_limites`, `_aplicar_min_caballos`, `_aplicar_alertas`): si una falla, se avisa y no se sigue.
- **«Mis locales» ya es una tarjeta** como todas las demás (antes era un botón azul suelto entre tarjetas y rompía la consistencia).

### Cambio de clave unificado en TODO el programa
Regla: **clave actual una vez + clave nueva dos veces, y las dos nuevas deben coincidir.**
- Ya lo cumplían: Dueño (Mi Cuenta), Cajero (cambio normal), Superadmin (escritorio), Vendedor (escritorio).
- **Faltaban y se arreglaron**: el «olvidó su clave» del cajero (Dueño) y el «restablecer contraseña» del cliente (Superadmin), que pedían la nueva UNA sola vez. Ahora usan `_pedir_clave_nueva()`, un diálogo reutilizable nuevo.
- **Móvil**: Superadmin y Vendedor pedían la nueva una sola vez. Ahora los tres perfiles usan `formClaveHtml()` / `leerClaveForm()`, con las mismas validaciones.

### El Dueño ahora tiene en el teléfono lo mismo que en la computadora
Pestañas nuevas: **Hipódromos, Ajustes, Soporte** (más lo agregado en Cajeros y Mi cuenta).
- **Cambiar su propia clave** — antes solo Superadmin y Vendedor podían; era una inconsistencia.
- **Editar sus locales** — nombre, encargado, dirección, ciudad, país, teléfono, email. **NO puede crear locales**: eso sigue siendo solo del Superadmin, y el límite de cajeros tampoco se toca desde acá.
- **Gestión de cajeros completa** — crear, editar, activar/desactivar, cambiar su clave (confirmando con la del dueño) y eliminar (pide clave). Respeta el tope de cajeros del local igual que el escritorio.
- **Hipódromos permitidos** — agrupados por país, con «Todos» / «Ninguno». Mismo criterio que el escritorio: si quedan todos marcados se guarda «sin restricción» para que también entren pistas del feed en vivo.
- **Configuración** — incentivo, límites de apuesta por ticket, suspensión automática por pocos caballos, horas para cobrar, minutos de cierre sin internet, alertas y topes de pool (por hipódromo y por carrera). Un solo botón de guardar, igual que en la computadora. **El nombre de la impresora NO está a propósito**: depende de la PC de cada caja.
- **Soporte** — el chat con el flujo real del escritorio: primero contesta **Marce** (el asistente), y solo si el dueño toca «🙋 Hablar con una persona» la conversación **escala al Superadmin** y se avisa por Telegram. En el Superadmin se agregó la pestaña **Soporte** para ver y responder esas conversaciones.

Las alertas no tienen pantalla propia en el móvil **a propósito**: llegan por Telegram, y desde Ajustes se configura cuáles querés recibir.

### Todo comparte los mismos datos
Son el MISMO programa: el móvil importa `StableTrackPro` y usa sus funciones (`_cargar_config`, `neg_get/neg_set`, `crear_cajero`, `actualizar_local`…). Verificado en vivo: se guardó desde el teléfono y el escritorio leyó exactamente lo mismo.

### Detalle de diseño arreglado
El Dueño pasó de 6 a 9 secciones y no entraban en la barra de abajo de un teléfono. La barra ahora **se desplaza en horizontal** (`min-width` por pestaña) en vez de apretar los textos hasta volverlos ilegibles.

### Pruebas hechas en vivo
- Los 3 archivos compilan; sin errores de consola ni del servidor.
- Validaciones que cortan bien: mínimo > máximo (400), suspensión negativa (400), clave actual incorrecta (400), local ajeno (403), mensaje vacío (400), contraseña de cajero corta (400), tope de cajeros del local alcanzado (400 con mensaje claro).
- Guardado de Configuración desde el teléfono → el escritorio lee los valores nuevos, y **el nombre de la impresora quedó intacto**. Todos los valores originales de Danny se restauraron después de probar.
- Cajero creado, editado, desactivado y eliminado en la cuenta de prueba; sin residuos.
- Chat de soporte de punta a punta: Marce responde solo → el Superadmin todavía NO lo ve → el dueño escala → el Superadmin lo ve con 1 sin leer → responde → el dueño ve todo el hilo. Datos de prueba borrados.

## Ruteo de notificaciones por rol + recuperación de clave sin depender del proveedor (2026-08-05)

### CORRECCIÓN a lo que dije antes
Afirmé que el código de activación no servía para recuperar la cuenta. **Es falso.** `validar_codigo_activacion` NO quema un código ligado a un cliente: el dueño entra con él y va directo a Mi Cuenta a cambiar su clave. Ya era autoservicio. La notificación al proveedor solo aparece cuando el dueño **no tiene el código a mano** — que era exactamente lo que Danny sospechaba.

### Fuga de datos corregida (lo más importante)
`_alerta_tg_push` mandaba las alertas del dueño a SU Telegram, pero **si no lo tenía conectado caía al chat del equipo**. Resultado: todo dueño sin Telegram volcaba su operación diaria (anulaciones, cierres, suspensiones, cambios de ajustes) en el chat del proveedor. Ruido para el equipo y, peor, datos operativos del cliente donde no correspondían. **Ese respaldo se eliminó** en escritorio y en móvil: si el dueño no conectó Telegram, el aviso se queda en su app.

### Un solo lugar decide a dónde va cada aviso
Antes cada notificación decidía por su cuenta y todo terminaba en el mismo chat. Ahora hay `notificar_evento(evento, texto, cliente_id, detalle)` con una tabla explícita (`RUTEO_NOTIFICACIONES`) y cuatro destinos:

| Evento | Dueño | Vendedor del cliente | SA Acciones | SA Avisos |
|---|:---:|:---:|:---:|:---:|
| Acciones de cajero / dueño, alertas del negocio | ✅ | — | — | — |
| Solicitud de eliminar ticket / reset de clave | ✅ | — | ✅ | — |
| Cliente pidió hablar con una persona | — | — | ✅ | — |
| Pago registrado, cliente nuevo, cambio de estado | — | ✅ | ✅ | — |
| Caída de TVG / Stake / TwinSpires | — | — | — | ✅ |

Los grupos de **ACCIONES** y **AVISOS** se configuran en Superadmin → Configuración. Si se dejan vacíos, todo cae en el grupo de siempre (compatibilidad).

### Telegram para vendedores, solo sus clientes
Cada vendedor conecta el suyo desde su panel («📱 Conectar Telegram»), con el mismo auto-servicio del dueño. Se guarda como `vendedor_tg_{id}` en la config global, sin tocar el esquema de la base. El ruteo usa `_vendedor_de_cliente()` para mandarle **únicamente** eventos de sus propios clientes.

### Recuperación de clave sin depender del proveedor
El login ahora ofrece tres caminos, en orden:
1. **Entrar con mi código** de activación (ya existía) → autoservicio.
2. **📱 Perdí mi código — mandarme uno por Telegram** (nuevo) → código de 6 dígitos de un solo uso al Telegram del propio dueño, vence en 15 minutos, y cambia la clave ahí mismo. Cierra el caso que hoy caía en manos de Danny.
3. Pedir ayuda al proveedor → último recurso, y ahora va al chat de ACCIONES.

El código **se quema aunque el intento falle**, para que uno filtrado no se pueda reintentar. Sin Telegram conectado no hay autoservicio (no se puede: no hay a dónde mandarlo).

### El cajero ya puede pedir su restablecimiento
Nuevo «👤 Soy CAJERO — avisarle a mi dueño» en el login. Le crea una alerta al **DUEÑO** (no al proveedor) y le llega a su Telegram. El dueño se la restablece en el momento desde su panel. Antes el cajero tenía que pedírselo en persona: si el dueño no estaba en el local, la caja quedaba parada.

### Pruebas hechas
- Ciclo completo del código de recuperación: se crea y envía, rechaza el incorrecto, acepta el correcto, rechaza el vencido, se quema tras un intento fallido, y sin Telegram conectado no se genera.
- Ruteo verificado evento por evento: cada uno llega **solo** a los destinos de la tabla.
- Aislamiento por vendedor verificado: un pago de SU cliente le llega; el de un cliente ajeno **no**.

### Decisión de Danny sobre el código de activación
**No vence y no se gasta.** El cliente cuida su código; lo único que manda es el número de equipos simultáneos. Si cambia de computadora tiene que poder entrar con el mismo código — lo que pasa es que **el equipo viejo se cierra**.

## Desalojo de dispositivos: entra el nuevo, se cierra el viejo (2026-08-05)

### El comportamiento estaba al revés
Al llegar al límite, el sistema **rechazaba al equipo nuevo** ("pide al dueño que libere un dispositivo"). En la práctica eso significa que cambiar de computadora dejaba al cliente afuera hasta que alguien liberara el cupo a mano. Ahora **entra el nuevo y sale el más viejo** (el que lleva más tiempo sin usarse).

Aplica a los dos límites:
- **Caja de cajero** (`verificar_dispositivo`) — una caja abierta en otro equipo cierra la primera.
- **Equipo activado con el código** (`_activar_equipo_codigo`) — cambiar de PC funciona sin llamar a nadie.

### El desalojado se entera y sabe por qué
Antes una sesión podía cerrarse sin explicación. Ahora se deja una marca (`marcar_desalojo`) y cada app la revisa **cada 15 segundos**:
- **Cajero** → `_vigilar_desalojo`
- **Dueño** → `_vigilar_desalojo_dueno`

Al detectarla muestra el motivo con el **nombre del equipo y la hora** ("Tu caja «CAJ001» se abrió en otro dispositivo (DESKTOP-XXX) el 05/08 a las 14:59… Si no fuiste vos, avisale al dueño") y cierra la sesión llevando al login. Es una salida **forzada**: no se usa `_cerrar_sesion()` porque ese pregunta "¿Cerrar sesión?" y acá no hay nada que decidir. El motivo se consume una sola vez, así que no reaparece.

### Pruebas hechas
- PC vieja entra → PC nueva entra con la misma caja → la nueva queda activa, la vieja recibe el mensaje con nombre y hora, y el aviso no se repite. La nueva no se desaloja a sí misma.
- Lo mismo con el código de activación: el equipo B entra donde antes era rechazado.
- Verificado al final que los datos reales de Danny quedaron intactos: sus 2 cajeros, su dispositivo real registrado, incentivo en 600, impresora sin tocar y ningún desalojo pendiente.

## Auditoría de lo hecho hoy (2026-08-05)

Revisión de todo lo del día buscando fallas reales. Se encontraron **4 defectos y 1 hueco**; los 4 defectos quedaron corregidos.

### 1. El ruteo nuevo NO estaba conectado en el móvil (el más importante)
Se construyó `notificar_evento` y se cableó en el escritorio, pero el móvil seguía mandando sus avisos al chat único de antes. Resultado: **la misma acción notificaba distinto según el dispositivo** — justo lo contrario del requisito de que las dos versiones se comporten igual. Corregido: la solicitud de eliminar ticket y la escalada de soporte del móvil ahora pasan por `core.notificar_evento_async`, igual que el escritorio. Verificado: ambos llegan a ACCIONES.

### 2. `_soporte_tg_push` definido dos veces en mobile/server.py
La segunda definición (agregada hoy) pisaba en silencio a la primera. No rompía nada porque hacían casi lo mismo, pero es el tipo de duplicado que muerde después. Eliminada la duplicada; ya no quedan funciones repetidas en el archivo.

### 3. Doble diálogo de error al guardar Configuración
`_recoger_alertas_cfg(strict=True)` ya mostraba su propio mensaje, y el guardado de la página mostraba OTRO por el error devuelto: dos ventanas para un solo problema. Se le agregó `avisar=False` para que el guardado global muestre uno solo.

### 4. Código muerto en `dueno_editar_local`
Un `if/else` donde ambas ramas hacían exactamente lo mismo. Reemplazado por la línea que corresponde, con el motivo explicado.

### 5. HUECO (no corregido): el móvil no tiene recuperación de contraseña
Hoy se le agregaron al login de escritorio los tres caminos (código de activación → código por Telegram → pedir ayuda). **El login del móvil no tiene ninguno.** Un dueño que olvide su clave y solo tenga el teléfono a mano sigue dependiendo del proveedor — que es exactamente lo que se quiso evitar. Queda pendiente.

### Verificaciones que SÍ pasaron
- Los 3 archivos compilan; sin duplicados de funciones.
- Todas las funciones y métodos nuevos existen de verdad (verificado por reflexión, no por lectura): las 17 de módulo y los 13 métodos de clase.
- Las dependencias en runtime de los helpers nuevos existen (`RoundedButton`, colores, `_hash_password`, `secrets.randbelow`).
- Los temporizadores de vigilancia **no se apilan**: el sidebar del Dueño se construye una sola vez y el del Cajero está en `__init__`.
- Endpoints del móvil respondiendo 200, y el 403 de local ajeno sigue cortando.
- Orden de columnas correcto en los 3 historiales de escritorio.
- Datos reales intactos: incentivo 600, impresora sin tocar, 2 cajeros, sin desalojos pendientes, sin restricción de hipódromos.

### Riesgos asumidos a propósito (no son defectos)
- **Ventana de 15s** entre que se desaloja un equipo y esa pantalla se entera. Decisión de Danny: quien comparte su clave se hace cargo.
- **El dueño recibe notificación de su propia solicitud** de eliminar ticket. Es deliberado: le sirve de acuse de recibo.
- **`registrar_pago` notifica siempre**, incluso cuando lo registra el propio vendedor. Ruido menor; se puede filtrar si molesta.

## Impresora: de campo decorativo a selección real (2026-08-05)

### El defecto
El campo "Nombre de la impresora" que se agregó a Configuración **no hacía nada**. `_imprimir_win32` usaba una constante fija en el código (`_PRINTER_NAME = "Xprinter 58IIH"`) y jamás leía `impresora_nombre`. Se guardaba el valor y nadie lo miraba. Encima era el campo que descuadró la tarjeta en la captura de Danny.

Consecuencia real: **solo el modelo con el que se probó entraba por el camino del driver de Windows.** Un cliente con otra marca caía siempre al respaldo por USB directo o al PDF.

### Lo que se hizo
- **`listar_impresoras_windows()`** — las impresoras instaladas en ESE equipo.
- **`resolver_impresora()`** — decide cuál usar: (1) la que eligió el usuario, por coincidencia de texto; (2) si no eligió, **busca sola una térmica** por palabras conocidas del nombre (xprinter, pos-58, tm-t, 3nstar, zjiang, bixolon…); (3) si no hay, `None` y se cae a USB directo → PDF, como antes.
- **`imprimir_win32()` a nivel de módulo** — se sacó del mixin del cajero para poder compartirla. El mixin ahora delega ahí, así que hay **una sola** implementación de ESC/POS.
- **Configuración**: el campo de texto se reemplazó por un **desplegable con las impresoras reales** de ese equipo, más un botón **"🖨 Imprimir una prueba"** y un renglón que dice cuál se está usando ahora mismo.
- La impresora salió de la tarjeta "Ajustes del sistema" y tiene la **suya propia**: todo lo demás en esa pantalla es del NEGOCIO (compartido por todas las cajas), pero la impresora es de la MÁQUINA. Vive en `config.json`, que está en `%APPDATA%` de cada equipo.

### Bug encontrado durante la propia implementación
`_probar_impresora` (en DueñoApp) llamaba a `self._enviar_a_impresora`, que vive en `TicketManagerMixin` — un mixin que **DueñoApp no hereda**. Compilaba perfecto y habría reventado con AttributeError al primer clic. Por eso se extrajo `imprimir_win32()` a nivel de módulo.

### Pruebas (contra las impresoras reales de este equipo)
Las 4 instaladas se listan bien, y la resolución acierta en los 7 casos:

| Caso | Resultado |
|---|---|
| Sin configurar (automático) | Xprinter 58IIH ✅ auto-detectada |
| Nombre parcial ("Xprinter") | Xprinter 58IIH ✅ |
| Otras mayúsculas | Xprinter 58IIH ✅ |
| Eligió "Microsoft Print to PDF" a propósito | se respeta ✅ |
| Configurada pero ya no existe | cae al automático ✅ (no deja de imprimir) |
| Equipo sin ninguna térmica | None → PDF ✅ |
| Equipo sin impresoras | None → PDF ✅ |

Config de Danny restaurada al terminar.

### Nota de alcance
El desplegable muestra las impresoras **de la máquina donde se abre Configuración**. Si el dueño lo abre en su PC, configura la de su PC — no la de las cajas. Cada caja se configura en su propia máquina, que es como tiene que ser. Por eso mismo este ajuste **no está en la versión de teléfono**: desde el celular no se puede elegir la impresora de otra computadora.

## Móvil: filtros del historial y de hipódromos (2026-08-05)

### 1. El historial no filtraba por fecha (bug real)
Solo había dos campos sueltos "desde" y "hasta". Al poner una fecha en "desde" seguían saliendo **todos los tickets posteriores** — que es lo que se veía como "no filtra". Además abría mostrando la historia completa del negocio en vez del día corriente.

Ahora:
- **Chips de período**: Hoy · Ayer · 7 días · 30 días · Todo. Abre en **Hoy**.
- Cada período es un **rango cerrado** (desde Y hasta), no un "desde" abierto. "Ayer" es solo ayer.
- **Un día exacto** con el selector de fecha: manda sobre los chips y filtra ese día y nada más. Al volver a tocar un chip, el día se limpia solo.
- **Vacío explicado**: dice de qué período no hay tickets ("No hay tickets de hoy"), en vez de un "sin tickets" que dejaba dudando si el filtro andaba.
- `fechaLocal()` usa la fecha **local**, no `toISOString()`: este último devuelve la fecha UTC y de noche adelantaba un día, así que "Hoy" habría mostrado los de mañana.

Verificado en vivo con datos reales: Hoy 4 · Ayer 13 · 7 días 22 · 30 días 22 · Todo 22. Día exacto de ayer → 13. Día sin tickets → mensaje correcto.

### 2. Hipódromos: buscador y filtro por país
176 pistas en una lista plana sin forma de buscar. Se agregó **buscador** (por nombre o código) y **filtro por país**, con el conteo por país en cada tarjeta.

**Detalle de diseño importante**: el marcado ahora vive en memoria (un `Set`), no en los checkboxes del DOM. Si viviera en el DOM, filtrar repinta la lista y **se perdería lo tildado**. Verificado: se marca una pista, se cambia la búsqueda dos veces y al volver sigue marcada.

### 3b. Cada hipódromo se ve VERDE o GRIS (como en la computadora)
Las casillas de tildar se reemplazaron por **filas de color**: verde con ✔ cuando la pista está permitida, gris con ✕ cuando está desactivada — el mismo lenguaje visual que el escritorio ("Verde = se aceptan apuestas. Gris = desactivado"). Se toca **la fila entera** para prender/apagar, que en un teléfono es mucho más fácil de acertar que una casilla chiquita.

### 3. Los botones Todos / Ninguno ahora muestran su estado
Hacían la acción pero se veían siempre igual. Ahora reflejan el estado actual:
- **Todos en verde** cuando están las 176
- **Ninguno en rojo** cuando no hay ninguna
- Los dos en gris cuando es una selección parcial, con el texto "N de 176 pistas permitidas"

Y cuando no hay ninguna avisa: "⚠ No hay ninguna pista permitida: los cajeros no podrán apostar".

Config real sin tocar al terminar (`hipodromos_permitidos = None`).

## Móvil: topes fuera, y el Vendedor completo (2026-08-05)

### 1. Topes de pool: fuera del teléfono
Son por hipódromo Y por carrera; en una pantalla chica resultaban demasiado enredados. Se quitó la sección y el endpoint `POST /api/dueno/topes_pool`. **Los topes que ya estén puestos siguen aplicándose igual** — solo se editan desde la computadora. Si hay alguno, Ajustes lo informa ("Tenés N tope(s) puestos y siguen aplicándose") para que nadie crea que se perdieron.

### 2. "Ya cobrado" no se movía al registrar un pago — eran DOS deudas distintas
No era un dato que faltaba: el móvil mostraba **la deuda equivocada**.

| Deuda | Baja con | Tabla |
|---|---|---|
| Lo que los CLIENTES le deben a StableTrack | el pago que registra el vendedor | `pagos` |
| Lo que StableTrack le debe AL VENDEDOR | cuando le pagan a él | `pagos_vendedor` |

El resumen móvil mostraba **solo la segunda**, así que registrar el pago de un cliente no movía nada — y con razón. El escritorio, en cambio, muestra la primera. O sea que además **no coincidían entre versiones**.

Ahora el resumen tiene dos bloques separados y rotulados: *"Cobranza a mis clientes — baja cuando registrás el pago de un cliente"* y *"Mi comisión con StableTrack — baja cuando StableTrack te paga a vos"*.

### 3. Deuda cliente por cliente
`GET /api/vendedor/clientes` ahora devuelve la deuda de cada uno, y la lista la muestra bajo el nombre: ámbar si debe, verde si está al día.

**Encontrado de paso**: una deuda negativa (pagó de más) se mostraba como "Debe $-560.000", que no significa nada. Ahora dice **"A favor $560.000"** en verde, y el KPI cambia de rótulo a "Saldo a favor de ellos".

### 4. Mi cuenta del Vendedor: usuario y contacto editables
Antes solo se podía cambiar la contraseña. Nuevos `GET/PUT /api/vendedor/cuenta` con usuario, nombre, apellido, teléfono, email y país. Valida que el usuario no quede vacío ni sea uno reservado. La clave sigue en su sección aparte con el formato de siempre.

### 5. Medio de pago: campo libre, no lista cerrada
Ninguna lista cubre lo que se usa de verdad (bancos locales, billeteras, cripto, pagos partidos) y la opción "Otro" perdía justo el dato que importa. Ahora se **escribe libre**, con sugerencias que no obligan (Efectivo, Transferencia, Zelle, Pago móvil, Nequi, Daviplata, Binance, PayPal).

Aplicado a **las dos versiones**: en el móvil con `<input list=…>` y en el escritorio quitando `state="readonly"` de los 3 combos. Verificado que un texto arbitrario se guarda tal cual: *"Banco Falabella cuenta de mi primo"*.

### Pruebas
Resumen, lista con deuda, cuenta (guardar, restaurar, y los dos rechazos de usuario inválido), medio de pago libre guardado literal, y `topes_pool` respondiendo 405 porque ya no existe. Datos de prueba borrados; la cuenta del vendedor quedó como estaba.

### Nota
Quedó un pago de prueba de $560.000 en **Cliente de Prueba (luisvg)**, registrado desde el móvil durante las pruebas de Danny. Por eso ese cliente aparece con saldo a favor. **No se borró** porque es data suya de prueba: si quiere, se elimina en un segundo. El cliente real (Grupo Majestic) no fue tocado — su deuda sigue en $12.749,99.

## Reparto de comisiones: modelo nuevo (2026-08-05)

### Cómo funciona el negocio (definido por Danny)
- StableTrack cobra un **porcentaje fijo del 4.5%** de lo apostado (configurable).
- El vendedor le vende al cliente a un **porcentaje TOTAL más alto** (ej. 7%) y lo carga en el perfil del cliente.
- Su margen es la diferencia: 7% − 4.5% = **2.5%**.
- **Cobra el vendedor**: le cobra al cliente el total, se queda con su margen y le entrega a StableTrack su 4.5%.
- El vendedor **declara** la entrega; el superadmin **confirma** que recibió el monto correcto. Recién ahí baja la deuda.
- Al superadmin solo le interesa su 4.5%; lo que el vendedor cargue por encima es asunto suyo.

### BUG GRAVE que había en el cálculo
`deuda_por_vendedor()` tomaba `referido_pct` como porcentaje **de lo apostado**, sin ninguna relación con lo que pagaba el cliente. En la base había un cliente con `porcentaje=5` y `referido_pct=10`: el sistema decía que al vendedor le tocaban $10 por cada $100 apostados **cuando el cliente solo pagaba $5**. Le pagaba al vendedor el doble de lo que entraba. El cliente real tenía `referido_pct=20` con `porcentaje=4.5`.

`deuda_por_vendedor()` quedó marcada como OBSOLETA y ya no la usa ninguna pantalla.

### Una sola fuente para todos los números
Antes cada pantalla calculaba la plata por su cuenta y no coincidían entre sí. Ahora hay **una sola**: `desglose_cliente()`. Devuelve apostado, los tres porcentajes, lo que genera cada parte, lo cobrado y lo que falta. `cuenta_vendedor()` agrega eso por vendedor.

### El saldo a favor ya no existe
`calcular_deuda_cliente()` ahora hace `max(0, generado − pagado)`. Si el cliente pagó de más, la deuda es **cero** y el excedente queda en "cobrado". Arreglado en la raíz, así que vale para las 12 pantallas que la usan sin tocarlas una por una. Se eliminó el texto "A favor" que se había puesto antes.

### Entregas: declarar y confirmar
Tabla nueva `entregas_vendedor`. El vendedor declara (queda `declarada`), el superadmin confirma (`confirmada`) o rechaza. La deuda del vendedor = 4.5% de lo apostado por sus clientes − entregas **confirmadas**. Una entrega declarada no baja nada hasta que se confirme.

### Pantallas
- **Móvil Vendedor** — resumen en 3 pasos que siguen la plata: *1 le cobro a mis clientes · 2 lo que me queda a mí · 3 lo que le entrego a StableTrack*, con el botón "💸 Ya entregué mi parte" y su historial de entregas con estado.
- **Móvil Superadmin** — pestaña nueva **🧾 Cobranza**: entregas por confirmar arriba (✓/✕), total de su 4.5%, estado por vendedor, y **cliente por cliente** con el % total desglosado, cuánto es suyo, cuánto del vendedor, la deuda y lo ya cobrado.
- **Escritorio Vendedor** — columna de % ahora muestra `total (ST+mío)`, "MI MARGEN" y "ME DEBEN"; barra de resumen con lo que le debe a StableTrack; botón "💸 Entregar a StableTrack".
- **Escritorio Superadmin** — la ventana de deuda a vendedores se rehízo: ahora es cobranza (lo que le tienen que entregar) con las entregas pendientes de confirmar arriba.

### Flujo viejo retirado
StableTrack ya no le paga al vendedor (era la dirección contraria). El botón "Pagar comisión" del móvil se reemplazó por "🧾 Ver lo que me tiene que entregar", y en escritorio el pago a vendedor quedó sin acceso desde la interfaz.

### Pruebas
- Desglose verificado contra datos reales: Grupo Majestic 4.5% total → todo a StableTrack; cliente de prueba 5% → 4.5% ST + 0.5% vendedor.
- Ciclo completo de entrega: declarar → el superadmin la ve pendiente → confirmar → baja la deuda y desaparece de pendientes. Monto 0 y negativo rechazados.
- Deuda negativa: `calcular_deuda_cliente(1000000)` pasó de −560.000 a **0**, con los 560.000 visibles en "cobrado".
- Pantallas móviles verificadas en vivo; datos de prueba borrados.

### Confirmado por Danny
La deuda del vendedor **se calcula sobre lo que el cliente le debe** (que sale de lo apostado), no sobre lo que ya le cobró. Queda como está implementado.

### Limpieza de `referido_pct` (hecha)
Era el campo del modelo viejo, el que calculaba mal. Tenía 20 en el cliente real y 10 en el de prueba — números que ya no significaban nada y que solo se prestaban a confusión al mirar la tabla.

- **Se quitó de los tres lugares de la interfaz**: crear cliente, editar cliente y la ficha de información del Superadmin.
- En la ficha, en vez del campo muerto ahora se muestra el reparto **calculado**: `% que paga` → `mi parte` (con su monto) → `del vendedor` (con su monto). Un dato real en lugar de uno que nadie mantenía.
- Se pusieron en **0** los valores viejos de la base.
- La **columna se conservó** (no se borró de la tabla): borrarla obliga a recrear la tabla en SQLite y no aporta nada, mientras que dejarla en 0 no molesta a nadie. `referido_por` (quién recomendó al cliente) **sí se mantiene**: es informativo y sigue sirviendo.

Verificado que el desglose no cambió al limpiar el campo, justamente porque ya no dependía de él.

## Lenguaje de producto + restos del modelo viejo (2026-08-05)

### Las etiquetas estaban escritas en la voz de Danny, no en voz de producto
Cosas como "Me deben", "Lo que me queda a mí", "Ya entregué mi parte", "Un vendedor dice que ya te entregó" o "le debemos". Se reemplazaron por terminología de aplicación:

| Antes | Ahora |
|---|---|
| Me deben | Por cobrar |
| Lo que me queda a mí | Mi comisión |
| Lo que le entrego a StableTrack | Liquidación con StableTrack |
| Ya entregué mi parte | Registrar liquidación |
| Mis entregas | Historial de liquidaciones |
| ESPERANDO CONFIRMACIÓN | PENDIENTE |
| Entregas por confirmar | Liquidaciones pendientes |
| ✓ Recibí | ✓ Confirmar |
| A vendedores (les debemos) | Por liquidar (vendedores) |
| Me tiene que entregar | Ver liquidaciones |
| ME TIENEN QUE ENTREGAR | TOTAL POR LIQUIDAR |
| MI MARGEN / ME DEBEN (columnas) | COMISIÓN / POR COBRAR |

Aplicado en móvil y escritorio. **Regla para adelante**: la interfaz habla en lenguaje de producto, no repitiendo las palabras con las que Danny describe lo que quiere.

### Se quitó "le debemos a los vendedores"
Era del modelo viejo. La tarjeta del panel del Superadmin ahora dice **"Por liquidar"** y suma lo que falta que cada vendedor liquide. También se eliminó:
- El diálogo de escritorio "Registrar pago a vendedor" (40 líneas) — ya no tenía acceso desde ninguna pantalla.
- El endpoint móvil `POST /api/superadmin/vendedores/{vid}/pago` (verificado: responde 405).
- El campo "% del recomendador" del formulario de cliente en el móvil (en escritorio ya se había quitado).

### Los "beacons" ya no existen
Todos son **vendedores** y todos entran al sistema con usuario y clave. Se eliminó el selector de tipo (escritorio y móvil), los textos "Vendedores y beacons", "Nuevo referido", "Eliminar referido" y la etiqueta de tipo en la lista. La columna `tipo` queda en la base sin uso en la interfaz.

### La comisión de StableTrack es FIJA
`desglose_cliente` ya **no recorta** la comisión de StableTrack cuando un cliente quedó cargado por debajo del 4.5% (antes hacía `min(4.5, total)`, o sea que cobraba menos). Ahora siempre toma el 4.5% y el margen del vendedor da 0. Se agregó `pct_bajo_minimo` para poder detectar y corregir esos casos.

Verificado: cliente al 3% → StableTrack sigue tomando 4.5%, vendedor 0%, marcado como bajo mínimo.

### Comprobado tras los cambios
Los tres archivos compilan y los 10 endpoints de dinero responden 200; el de pagar al vendedor responde 405 porque ya no existe. Pantallas del Superadmin verificadas en vivo con la terminología nueva.

## Auditoría de código muerto y conexiones (2026-08-05)

Nueve comprobaciones automáticas sobre los tres archivos.

### BUG REAL encontrado: una llamada a una función que no existía
`mobile/server.py` llamaba a `core._alerta_tg_push(...)`, pero **esa función no existe** a nivel de módulo en el escritorio — se llama `_cliente_tg_push`. Lo introduje al quitar el respaldo al chat del equipo.

Gravedad: **toda alerta disparada desde el teléfono reventaba con AttributeError**. Y como los envíos van en un hilo aparte con `try/except`, **fallaba en silencio**: nadie se enteraba de que las alertas del móvil no llegaban nunca. Compilaba perfecto.

Corregido con un alias explícito `_alerta_tg_push = _cliente_tg_push` y verificado que el push ahora sí llega.

### Código muerto eliminado
Toda la cadena del modelo viejo de comisiones, que además calculaba **cifras equivocadas**: `deuda_por_vendedor`, `total_deuda_vendedores`, `registrar_pago_vendedor` y `listar_pagos_vendedor`. Se borraron en vez de dejarlas "por si acaso" justamente para que nadie las llame y saque números mal. También el endpoint `POST /api/superadmin/pct`, que no llamaba nadie (el 4.5% es fijo).

### Resultados limpios
| Comprobación | Resultado |
|---|---|
| Funciones JS sin usar | ninguna |
| Definiciones duplicadas (los 3 archivos) | ninguna |
| Rutas de API duplicadas | ninguna |
| Vistas en TABS sin RENDER | ninguna |
| Endpoints que el frontend no llama | ninguno (tras borrar `/pct`) |
| IDs del DOM inexistentes | ninguno (4 eran generados por `htmlSelectorLocal`) |

### Comprobación de las 15 funciones muertas (a pedido de Danny)
Se verificaron contra **todos** los archivos del proyecto (`StableTrackPro.py`, `mobile/server.py`, `daemon_resultados.py`, `StableTrack2.py`, `StableTrackPro2.py`, el scraper, el JS, el HTML y los `.bat`), no solo los tres de siempre. También se buscaron llamadas dinámicas.

- **`StableTrack2.py` y `StableTrackPro2.py` no se importan en ningún lado**: son copias viejas. Lo que aparezca ahí no cuenta.
- El único `getattr` con nombre variable recorre una tupla fija de tres campos de contraseña — ninguna de las 15.
- **Confirmado: las 15 están muertas en el código vivo.**

Pero al revisar **qué hacía cada una**, apareció un problema real:

#### La escalada de soporte era PERMANENTE (corregido)
`escalar_soporte()` pone la bandera en True. La única función que la devuelve a False es `desescalar_soporte()`… **que no la llamaba nadie**. Y `borrar_mensajes_soporte()` justamente se niega a limpiar el hilo si está escalado.

Consecuencia: **un cliente que alguna vez pidió hablar con una persona quedaba escalado para siempre.** Marce no volvía a atenderlo nunca y *todos* sus mensajes futuros caían directo en el chat del equipo, aunque fueran preguntas que el asistente resuelve solo. Justo lo contrario de reducir la carga del superadmin.

Corregido con **"✓ Dar por resuelta"** en las dos versiones (móvil: `POST /api/superadmin/soporte/{cid}/cerrar`; escritorio: botón en la ventana de soporte). Al usarlo se desescala, se limpia el hilo y el cliente vuelve al asistente automático.

Probado el ciclo completo: arranca con Marce → escala → el superadmin responde → da por resuelta → **el siguiente mensaje lo vuelve a atender Marce y no llega al chat del equipo**.

#### Clasificación del resto
| Función | Veredicto |
|---|---|
| `_seleccionar_local` | Duplicado superado: el cambio de local lo hace `_ir_a()`. Borrable. |
| `_guardar_comision_cajeros` | Duplicado superado: la comisión por cajero se guarda por otra vía (línea 12202). Borrable. |
| `_config_soporte_tg` | Duplicado superado: el bot lo configura el **superadmin**, no el dueño. Mejor que siga muerta. |
| `_guardar_limite_apuesta` | Versión vieja y más limitada de `_aplicar_limites`. Borrable. |
| `set_cliente_bloqueado` | El flag `bloqueado` **se lee** (cuenta de clientes activos) pero **nadie lo escribe nunca**: capacidad a medio construir, siempre en 0. No molesta. |
| `canjear_codigo_activacion` | No existe el auto-registro con código: al cliente lo crea el superadmin o el vendedor. |
| `contar_clientes`, `set_cliente_porcentaje`, `guardar_cajeros`, `generar_codigo_activacion`, `_cargar_desde_db`, `_prepoblar_cerradas_db`, `_tvg_lista_pistas`, `_toast`, `_mostrar_estado` | Sobras sin efecto. Borrables. |

### Código muerto PREEXISTENTE (no se tocó)
Quedan 15 funciones/métodos sin usar que **no son de los cambios de estas sesiones**: `contar_clientes`, `set_cliente_porcentaje`, `guardar_cajeros`, `desescalar_soporte`, `generar_codigo_activacion`, `canjear_codigo_activacion`, `set_cliente_bloqueado`, `_cargar_desde_db`, `_prepoblar_cerradas_db`, `_tvg_lista_pistas`, `_toast`, y los métodos `DueñoApp._config_soporte_tg`, `_guardar_limite_apuesta`, `_guardar_comision_cajeros`, `_seleccionar_local`, `_mostrar_estado`.

**No se borraron a propósito**: son código que no escribí en estas sesiones y no puedo abrir la GUI para comprobar que nada los llame por vía indirecta. Borrar 15 funciones sin poder probarlas es riesgo puro sin beneficio para el usuario. Quedan listadas para decidirlo con calma.

Dato interesante de esa lista: **`canjear_codigo_activacion` está muerta**, o sea que hoy no existe el auto-registro de un cliente con un código — el cliente lo crea el superadmin o el vendedor, y el código sirve para activar equipos de una cuenta que ya existe.

## Corrección del porcentaje + verificación real de la GUI (2026-08-06)

### El porcentaje era 0,45%, no 4,5%
Danny corrigió el dato. `PCT_STABLETRACK_DEFAULT` pasó de `4.5` a `0.45`. Era un error de **10x** en el cálculo de toda la comisión.

### Sí, se aplica sobre el monto de cada ticket
Comprobado numéricamente: aplicar el porcentaje ticket por ticket y sumar da **exactamente lo mismo** que sumar los montos y aplicarlo una vez (`a·p + b·p = (a+b)·p`). Con 10 tickets de $100.000 al 0,45%, ambos caminos dan $4.500. Solo entran los tickets **no anulados**.

### Bajar el porcentaje destapó un error que estaba oculto
Con el 4,5%, un cliente **sin vendedor** como Grupo Majestic (que paga justo 4,5%) daba margen de vendedor = 0, así que no se notaba nada. Al bajar el fijo a 0,45%, el sistema empezó a asignar **4,05% ($11.475) a un vendedor que no existe**.

Corregido: **si el cliente no tiene vendedor, TODO lo que paga es de StableTrack**. El porcentaje fijo es el piso que queda cuando un vendedor trajo al cliente; sin vendedor no hay margen que repartir.

| Cliente | Antes del arreglo | Ahora |
|---|---|---|
| Grupo Majestic (sin vendedor) | StableTrack $1.275 · "vendedor" $11.475 | **StableTrack $12.750** · vendedor $0 |
| Cliente de Prueba (vendedor Luis) | StableTrack $4.500 · Luis $55.500 | igual (correcto) |

### Copias viejas eliminadas
`StableTrack2.py` (jul 18) y `StableTrackPro2.py` (jul 29) borrados con autorización de Danny. Verificado antes: **ningún código los importaba ni los referenciaba** — solo aparecían en documentos. **Aviso: el proyecto no está bajo control de versiones, así que el borrado es definitivo.**

### Sí se podía verificar la interfaz de escritorio
Dije que no podía abrir la GUI. **Se podía**: construyendo las ventanas con Tkinter en modo oculto (`root.withdraw()`), que ejercita todo el código de armado sin mostrar nada. Se verificaron **27 pantallas** y **todas construyen sin un solo error**:

- **Superadmin (7)**: liquidaciones de vendedores, mensajes de soporte (con el botón nuevo), historial de pagos, configuración, ver tickets, ficha de cliente, editar cliente.
- **Vendedor (9)**: la app entera con las columnas nuevas, liquidación con StableTrack, historial de pagos, ver comisiones, editar cliente, desplegar locales, ficha de local, editar local, cambiar clave.
- **Dueño (11)**: la app entera, Configuración rediseñada, Mi Cuenta, Alertas, Soporte, Resumen, Cierres, Cajeros, Historial reordenado, Hipódromos permitidos, Mis locales, Notificaciones.

Además se ejercitó **la lógica de guardado real** de la Configuración rediseñada: guardó incentivo, horas, límites y suspensión automática de una sola vez; el nombre de impresora quedó intacto; y la validación de mínimo > máximo cortó como corresponde. Todo restaurado después.

## 0,45% aplicado en TODO (2026-08-06)

Danny confirmó que el porcentaje correcto es **0,45%** y que había que aplicarlo a todo, incluidos los datos de prueba.

### Valores por defecto corregidos (14 lugares)
Todos los `5.0` / `"5"` que quedaban como porcentaje inicial eran del mismo error de escala. Ahora un cliente o vendedor nuevo arranca en **0,45%** en las dos versiones: `crear_cliente`, `crear_vendedor`, los dos generadores de código, los 3 formularios de escritorio y los 4 puntos del móvil (modelos + formularios).

### Datos existentes actualizados
Los dos clientes pasaron de 4,5% y 5% a **0,45%**. Grupo Majestic: sobre $283.333 apostados, la comisión pasó de $12.750 a **$1.275**.

### BUG GRAVE que casi se escapa: el programa no arrancaba
Al poner `porcentaje=PCT_STABLETRACK_DEFAULT` como valor por defecto de `crear_cliente()` (línea 1138), la constante estaba definida **mucho más abajo** (línea 3366). Python evalúa los valores por defecto **al importar**, así que reventaba con `NameError` y **el programa entero no abría**.

`py_compile` pasaba sin problema — solo revisa sintaxis. Se detectó porque después de compilar **siempre se importa de verdad**, no solo se compila. La constante se movió arriba de todo, junto a `SUPER_ADMIN`.

Es un buen recordatorio: **compilar no es probar**.

### Verificado después del cambio
- Las 3 apps de escritorio levantan sin errores, más Configuración e Historial.
- El móvil: Cobranza muestra 0,45% y $1.275; el resumen del vendedor, coherente.
- El escritorio y el móvil muestran exactamente los mismos números.

## Confirmación: alcance de la tabla ya estaba correcto
Danny aclaró que en Superadmin el arreglo debía ser SOLO alternar colores de fila (nada más), y en Vendedor todo lo demás (botones en 2 líneas, clic en cliente, etc.). Revisado: así quedó aplicado — en Superadmin únicamente se tocó el color de fila y el grosor del separador, sin tocar botones ni estructura (que ya estaban bien ahí).

## 2026-08-06 — Control de dinero por jerarquía, ruteo por encargado y lag del Dueño

### Arreglado y verificado
- **Lag del perfil Dueño (regresión).** `_listar_procesos_cmdline()` levanta PowerShell
  (~0,7 s medidos, más en máquina cargada). Se llamaba SIN hilo al abrir el perfil y
  hasta 3 veces seguidas en el watchdog cada 20 s. Ahora se cachea 15 s y el arranque
  de daemons va en hilo aparte. Arranque de DueñoApp: **1,77 s → 0,69 s**.
- **Tarjeta de impresora vacía.** La explicación vivía solo dentro de la rama
  "hay impresoras": si Windows no reportaba ninguna, la tarjeta quedaba muda. Ahora
  el texto se muestra siempre y las consultas van en try. Probado forzando 0 impresoras.
- **Soporte y solicitudes → SOLO al encargado directo.** Antes todo caía en un chat
  compartido del equipo. Nuevo `encargado_de_cliente()` / `chat_encargado()`:
  vendedor → admin → superadmin. Aplicado en escritorio Y móvil.
- **`RUTEO_NOTIFICACIONES` con destinos por nombre** en vez de tuplas de 4 booleanos.

### Núcleo nuevo (lo leen las dos versiones)
- `clientes_visibles(rol, actor_id)` — alcance único: superadmin todo, admin lo suyo
  y lo de sus vendedores, vendedor solo lo suyo.
- `cuenta_de(rol, actor_id)` — gano / debo (y a quién) / por cobrar.
- `desglose_local(cliente_id, local_id)` — producción y pago por local.
- `dia_cobro` también por LOCAL (migración aditiva).
- `avisar_cobros_manana()` reescrita: avisa al encargado, con monto y a quién.

### FALTA (nada de esto está en pantalla todavía)
1. **Perfil Vendedor** — Danny insiste en que está mal. El núcleo ya da los números
   correctos; faltan las pantallas.
2. Perfil Admin (escritorio y móvil).
3. Panel de cobranza del Superadmin: qué debe entregar cada Vendedor y cada Admin.
4. Día de cobro en el formulario de cliente Y de local, en ambas versiones.
5. Enganchar `avisar_cobros_manana()` — está escrita pero NADIE la llama.

### 2026-08-06 (cont.) — Migraciones y el porcentaje del Vendedor

**Migraciones (solo superadmin, con candado real).** `_exigir_superadmin(rol)` va
como parámetro obligatorio de cada función, no como chequeo en la pantalla, para que
ninguna pantalla nueva ni el servidor móvil puedan saltárselo por olvido. Probado que
admin, vendedor y dueño quedan bloqueados.
- `transferir_cliente(cid, admin_destino, rol)` — entre Admins.
- `transferir_cliente_a_vendedor(cid, vend_destino, rol)` — entre Vendedores.
- `transferir_vendedor(vid, admin_destino, rol)` — se lleva TODOS sus clientes.
- Invariante: un cliente con vendedor cuenta SIEMPRE para el Admin de ese vendedor
  (`_alinear_admin_de_cliente`). Sin eso, dos Admins cobrarían por el mismo cliente.
- Todo se renumera en origen y destino, así que el reparto se readapta solo.
- `condiciones_de_cliente(cid)` da el antes/después para mostrarlo sin recalcular.

**El porcentaje del Vendedor (el bug que Danny reportó tres veces).**
Dos fallas distintas, las dos mías:
1. *Decía 0%* — el móvil recibía `porcentaje` y lo guardaba como TOTAL. El vendedor
   escribía 0,15 pensando "cobro 0,15 por encima" y el cliente quedaba pagando 0,15%
   en total; el margen daba negativo y se recortaba a 0. Arreglado en desktop hace
   sesiones, NUNCA en móvil. Ahora crear y editar reciben `margen` y guardan
   `pct_total_desde_margen(margen)`.
2. *Decía 0.1499999999999999* — todos los porcentajes del móvil se pintaban en crudo.
   Nueva función `pct()` y los 12 sitios pasan por ella. En escritorio había un
   `:.1f` que convertía 0,45% en 0,5%.
- Dato reparado: "Cliente de Prueba (luisvg)" estaba en 0,15% → 0,60%.
- Superadmin ya no manda `porcentaje` al crear ni editar: es el fijo.
- `/api/config/comision` sirve el fijo al teléfono (no queda escrito a mano).

**Apellido**: `_nombre_vendedor()` devuelve nombre + apellido, y los 3 sitios que
armaban el nombre por su cuenta ahora la usan.
