# Pendientes — StableTrack Pro

Lo que falta por arreglar, en orden. Se va tachando a medida que se cierra.
Cada punto dice **qué pasó** (con las palabras de Danny cuando las hay) y **qué
hay que hacer**, para poder retomarlo sin releer toda la conversación.

Última actualización: 19 de septiembre de 2026.

---

## Limpieza del 19 de septiembre — lo que se quitó y lo que quedó

Danny: *"ubica codigo muerto, funciones rotas o todo lo que haya quedado sin
revisar antes"*. Se barrieron 1.469 definiciones descontando lo que llama el
framework. Resultado y decisiones, para no repetir el barrido:

**Fuera** (no las llamaba nadie): `_distancia_str`, `_mapear_caballos_api` —que
además *inventaba odds al azar* si la fuente no las traía—, `_aplicar_pct_viejo`,
el bloque del rol Vendedor en el servidor del teléfono, `rutas.py` entero —nadie
lo importaba y mandaba definir `STABLETRACK_SCRAP`, una variable que no lee
nadie—, `off_server.py` (Flask, que ni está instalado), el `daemon_resultados.py`
de la raíz (el que corre es el de STScrap) y `_fetch_racing_reference`, que pedía
datos a un sitio que no es ninguna de nuestras fuentes.

**Enganchada**: `pistas_forzadas_sin_stake` existía desde el 17 de septiembre y
no la llamaba nadie. Ahora sale en la salud: avisa cuándo la lista manual de
"pistas sin Stake" contradice lo que Stake está mostrando hoy.

**Arreglado**: `ClaveIn` estaba definida tres veces con dos formas distintas, y
funcionaba por el orden de los endpoints; un bloque de siete líneas pegado dos
veces; y dos consultas caras que se hacían y se tiraban.

**Archivados en `STScrap/_de_un_solo_dia/`**: 71 guiones sueltos de tres meses de
depurar. Ninguno lo usa el sistema y ninguno está citado en la documentación,
pero **21 escriben en la base** y vivían junto al orquestador con nombres que
parecen herramientas. Ver el `LEEME.md` de esa carpeta.

> Nota de historial: por un cruce con el gancho de pre-commit, esa limpieza y el
> archivado de los 71 guiones quedaron en **un solo commit** (`7daf0eb`) cuyo
> mensaje sólo describe la primera mitad. El detalle del archivado está en el
> `LEEME.md` de la carpeta.

**Lo que se dejó a propósito**, porque decidirlo necesita contexto del scraper:
`get_caballos_otb` y `get_all_bet_types_for_track` (lectores que funcionan y no
usa nadie) y `_parse_chart_text` de harness, que se llama a sí mismo "fallback"
y no está enganchado a ninguna caída. Y ~40 variables locales que se calculan y
no se usan, repartidas por `StableTrackPro.py`: son ruido, no fallos.

---

## Por hacer

### 1. ~~El Pick de $72.000~~ — RESUELTO el 15 de septiembre
`CAJ001-0094` · Pick 4 · Downs at Albuquerque · 13 ago 2026 · carreras 6 a 9.

**Perdió de verdad**: en la carrera 7 se jugó el caballo 3 y ganó el 1. El
resultado "perdedor" era correcto y no hay nada que pagar. Con eso, los 18 Pick
mal marcados quedan comprobados: 0 ganaron, 18 perdieron, 0 dudosos.

Por qué no se pudo el 4 de septiembre: **la pista estaba guardada dos veces**.

    id=12     ALB  "Albuquerque Downs"     263 carreras, 19 jun → 16 ago
    id=59872  ABQ  "Downs at Albuquerque"  107 carreras, 14 ago → 11 sep

Es la misma, renombrada el 14 de agosto. El ticket apunta al nombre nuevo y sus
carreras están bajo el viejo, así que `revisar_picks.py` —que buscaba por nombre
exacto— no las encontraba. Ahora compara las PALABRAS del nombre, y si más de una
pista encaja y las dos corrieron ese día, no elige: deja el ticket dudoso. Aquí se
decide si se le paga a alguien, y ante la duda no se adivina.

### 1b. La misma pista guardada dos veces — COMPROBADO cuáles
De los 394 hipódromos, 8 grupos tienen el mismo nombre. **No son todos
duplicados**, y confundirlos habría sido peor que dejarlos:

| pista | veredicto | prueba |
|---|---|---|
| Albuquerque `ALB`/`ABQ` | **la misma** | 20 carreras del mismo día y número con **los mismos caballos**, 0 distintas |
| Emerald `EMD`/`A47` | **distintas** | 14 carreras del mismo día y número, **ni un caballo en común** — Emerald Downs (EE.UU.) y Emerald (Australia) |
| Newcastle `E2D`/`L05` | distintas | una en Inglaterra, otra en Australia |
| Belmont `BEL`/`A12` | distintas | EE.UU. vs Australia; horas UTC incompatibles |
| Hastings `HAS`/`HTN` | distintas | Canadá vs Nueva Zelanda |
| Canterbury `CBY`/`A22` | sin decidir | Canterbury Park (Minnesota) vs Canterbury; no comparten día |
| Mildura `AU2`/`S36` | probables | sólo existe una Mildura, pero no comparten día: sin prueba |
| Mountaineer `MNR`/(sin código) | probables | la segunda tiene 1 carrera y ni un caballo |

**Sólo Albuquerque está probada.** Juntarlas con
`herramientas_unificar_hipodromos.py` mueve carreras entre hipódromos —datos
ligados a dinero— así que espera tu visto bueno.

Y el fondo sigue abierto: cuando la fuente le cambia el nombre a una pista, el
programa **crea un hipódromo nuevo** en vez de reconocerla, y le parte la
historia en dos. Lo que NO se puede hacer es juntarlas por parecido de nombre:
Emerald es la prueba de que eso habría mezclado dos pistas reales.

### 1c. Se decidía sobre plata sin dejar prueba — ARREGLADO el 16 de septiembre
El resultado de un ticket se lee del feed **en vivo** de TVG
(`_premio_wps_poll` → `carrera["_resultado"]`), que vive en la memoria del
proceso. Al cerrar la app, se esfuma.

De 283 tickets ya resueltos, **105 no tenían el resultado guardado en ningún
lado**. Entre ellos `CAJ001-0279/0280/0281`, $72.000 del 2 de septiembre, sobre
una carrera de "Mountaineer" que en la base **no tiene ni un caballo ni una
hora**. Están marcados perdedor y no había forma de comprobarlo.

Arreglado: nueva columna `tickets.prueba_resultado`. En el instante en que se
decide se guarda el orden de llegada, los dividendos, de qué fuente salieron y
cuándo. No cambia ninguna decisión; la deja demostrable. Se escribe una sola
vez: lo que se vio al decidir no se reescribe.

Lo comprueba `auditoria_prueba_resultado.py` (13 comprobaciones, sobre una copia
de la base).

**Ojo con esto para el futuro**: la columna no aparecía aunque estuviera en la
lista de migraciones. `init_db()` se salta todas si `PRAGMA user_version`
coincide. Hay que subir `ESQUEMA_VERSION` (ahora 9) o la migración no llega a
ninguna instalación que ya exista. El propio código lo advierte desde el 30 de
agosto.

Queda sin resolver, y no es de programación: los 105 tickets viejos **no se
pueden reconstruir**. La prueba de esos no existe. Empieza a haberla desde hoy.

### 1d. ~~Seis tickets ganadores marcados perdedor~~ — CORREGIDOS el 16 de septiembre
Comprobados uno a uno contra el resultado guardado y a mano:

| ticket | fecha | carrera | jugó | ganó | debía pagar |
|---|---|---|---|---|---|
| `CAJ001-0183` | 20 ago | Evangeline Downs c8 | el 2 | **el 2** | $238.000 |
| `CAJ001-0185` | 20 ago | Evangeline Downs c8 | el 2 | **el 2** | $119.000 |
| `CAJ001-0187` | 20 ago | Evangeline Downs c8 | el 2 | **el 2** | $2.380.000 |
| `CAJ001-0078` | 13 ago | Evangeline Downs c5 | exacta 2 con 5-6 | **2-6** | $15.600 |
| `CAJ001-0264` | 22 ago | Saratoga c11 | el 4 | **el 4** | $87.400 |
| `CAJ001-0265` | 22 ago | Saratoga c11 | el 4 | **el 4** | $19.420 |

**$2.859.420 en total.** Son tickets de tus pruebas (caja de Valentina), así que
no hay nadie esperando su plata — pero el camino por el que se marcaron mal era
el de verdad.

Danny (16 sep): *"ESTE PROGRAMA NO ESTA FUNCIONANDO TODAVIA, TODO SON PRUEBAS...
CORRE EL REPARADOR Y ASEGURATE COMO SEA DE QUE ESTAS COSAS NO VUELVAN A PASAR"*.

**Los seis están corregidos** (`corregir_veredictos.py --aplicar`, con copia de
seguridad antes). Ninguno estaba cobrado. Y ya no dependen de que alguien mire:
el servidor repasa los veredictos cada 10 minutos.

**La causa**: `_carrera_viva` caía al `carrera_id` volátil cuando el ticket sí
sabía su `db_carrera_id` pero esa carrera no estaba cargada en memoria. El id
volátil (90xxx) se reasigna en cada recarga, así que apuntaba a **otra carrera
cualquiera** — que sí tenía resultado. El programa contestaba "hay resultado" con
toda seguridad, no encontraba el caballo del ticket ahí, y ponía perdedor. En
silencio y sin dejar rastro.

Ahora, si el ticket sabe su carrera y no está cargada, devuelve `None` y el
resultado sale de `pagos_carrera`, que es el oficial **de su carrera**. Lo
comprueba la prueba 7 de `auditoria_prueba_resultado.py`.

Y `reparar_tickets_huerfanos.py` vuelve a enlazar los tickets viejos con su
carrera: 76 de 94, y de esos 73 ya se pudieron comprobar (70 bien, 3 mal — tres
de los seis de arriba).

### 1e. ~~El orquestador fallaba hace un día y nadie se enteraba~~ — ARREGLADO el 16 de septiembre
En `mobile/movil_api.log`, cada 20 minutos desde el 15 sep a las 22:18:

    [WARNING] Orquestador fallo: codigo 3221225786

`3221225786` es `0xC000013A` = `STATUS_CONTROL_C_EXIT`: al proceso lo mataron con
un evento de consola. Moría **un segundo** después de arrancar — alcanzaba a
escribir "INICIO CARGA DIARIA" y ahí se quedaba.

**La causa: compartía la consola del servidor.** `subprocess.run` sin banderas
deja al hijo en el grupo de procesos del padre, así que cualquier Ctrl+C o cierre
de consola que le llegue al servidor se lo lleva por delante — y el vigilante
mata árboles con `taskkill /T`.

Se comprobó **antes** de tocar nada: lanzado a mano desde una consola normal, con
el mismo python y el mismo archivo, llegó a la pista 35 de 46 y terminó con
código 0. El orquestador nunca estuvo roto; lo que fallaba era cómo se lanzaba.

Arreglado con `CREATE_NEW_PROCESS_GROUP` (lo saca del grupo del padre) y
`CREATE_NO_WINDOW` (sin ventana negra en la cara del cajero). Comprobado
**después**: tras reiniciar, el orquestador del servidor pasó de morir al segundo
a ir por la pista 6 de 46 sin un solo aviso de fallo.

Eso explica además los solapados: el servidor lo daba por muerto, esperaba 20
minutos y lanzaba otro mientras el anterior seguía trabajando.

**Y las dos mitades del blindaje, para que no vuelva a pasar callado:**

1. **Cerrojo en el propio orquestador** (`_tomar_cerrojo`, dentro de
   `carga_diaria`). Va ahí y no en quien lo llama, porque es el único punto por
   el que pasan los **dos** programadores que existen: el servidor cada 20
   minutos, y `daemon_resultados.py:1288` a las 10:00 y 14:00. Si ya hay una
   carga andando, la segunda se salta.

   Y si el dueño del cerrojo murió de golpe, el nuevo se lo queda **enseguida**:
   esperar 45 minutos por un cerrojo de un muerto es dejar el sistema sin
   cartelera para nada. (Ojo: para preguntar si un proceso vive **no** se usa
   `os.kill(pid, 0)` — en Windows eso no pregunta, *mata*.)

2. **Un fallo repetido avisa** (`_anotar_orquestador`). A la tercera seguida —una
   hora—, una sola vez por racha, y otro aviso al recuperarse. No a la primera:
   las fuentes se caen un rato todos los días y un aviso que suena siempre se
   aprende a ignorar en una semana.

Lo comprueba `auditoria_avisos.py` (16 comprobaciones): las dos formas de que un
aviso no sirva —no sonar y sonar siempre— y que dos cargas no se pisen.

Los dos programadores se quedan a propósito: con el cerrojo ya no se estorban, y
si uno se cae el otro sigue trayendo la cartelera.

### 2. ~~Las pantallas sin probar a dedo~~ — CERRADO
Lo que responde al telefono (`mobile/server.py`) sí está bien cubierto:
`auditoria_seguridad` le pega por HTTP, `auditoria_sincronia` comprueba que lo
que se cambia en un lado se vea en el otro, y `bloque_solo_mirar` verifica que
desde el teléfono no se pueda crear ni editar.

**Probado a dedo, los tres perfiles que existen en el teléfono:**

| Perfil | Secciones | Botones de dentro | Resultado |
|---|---|---|---|
| Superadmin | 9 | 13 | apareció que «Mi cuenta» no se dibujaba |
| Dueño | 6 | 19 | sin errores |
| Admin | 8 | 13 | sin errores |

El fallo del Superadmin —`tarjetaMisAvisosHtml` no existía, y con eso la pantalla
entera moría— se arregló y se comprobó en los dos perfiles que la usan. La lista
plegada de cerrar carreras también se probó desplegándola de verdad.

No hay Cajero en el teléfono: la caja vende desde el escritorio.

Se vuelve a probar con `probar_telefono.pyw`, que levanta un servidor aparte
contra una copia de la base y da un pase de sesión para entrar sin contraseña.

La caja de escritorio **sí** se probó a mano (Danny, en otra conversación), y
además `auditoria_botones.py` pulsa sus 1.129 botones en los cuatro perfiles sin
que reviente ninguno. Así que este punto queda cerrado.

Que la prueba manual de Danny no estuviera escrita en ninguna parte hizo que se
diera por no probada durante días: **las pruebas a mano conviene anotarlas aquí**,
o se pierden entre conversaciones.

### 3. ~~Feed de datos con licencia~~ — DESCARTADO. No se vuelve a proponer.
**Decidido por Danny, y no es una decisión abierta.** 16 sep 2026:

> *"¿cuántas veces hemos dicho que eso de licencias no lo quiero porque el
> objetivo es precisamente que sea GRATIS de usar?"*

El objetivo del producto es que **usarlo no cueste**. Un feed de pago mete un
costo fijo por cliente y rompe eso. No hay nada que evaluar, ni precios que
pedir, ni "ya que estamos".

Esto estuvo escrito aquí como *"queda pendiente decidir entre pagar un feed o
exprimir más las fuentes gratis"*, y por eso volvía a salir en cada repaso. La
redacción era el problema: lo que estaba decidido parecía una pregunta abierta.

**El camino es el otro: exprimir las fuentes gratis.** Y funciona — el 16 sep
Stake pasó de cubrir 1 pista a cubrir 38 arreglando dos fallos de lectura, sin
pagarle a nadie. Ahí es donde se busca, siempre (ver 3b).

Lo único que sigue descartado por separado: saltarse la protección anti-bot de
TwinSpires. Eso no es una cuestión de dinero — es evadir el control de
seguridad de un tercero que ya bloqueó dos IPs, y no se hace.

Lo que **sí** queda de aquel análisis, porque es real y no cuesta nada: raspar
se rompe solo. Ya pasó con `tzdata` (doce días sin guardar una carrera) y con
las horas de Hoosier. La respuesta a eso no es pagar: es que cuando se rompa,
**el programa avise** en vez de callarse. Eso es lo que se estuvo construyendo
todo el 16 de septiembre.

### 3b. Que Stake cubra más pistas
La investigación de "Stake está vivo pero Salud no lo refleja" quedó **cerrada el
15 de septiembre**: Salud lo refleja bien. Dice *"leyendo y observando · último
cierre real hace 0 min"* aunque `stake_latido.json` siga congelado desde el 21 de
agosto, porque `_stake_salud()` mira si HUBO LECTURA, no el latido.

Y ese latido muerto no le importa a nadie: es el del *userscript* del navegador,
que no se usa desde entonces. El vigilante que reinicia el daemon usa otro
(`stake_daemon.hb`, fresco), y la salud toma la edad MENOR de las dos vías, así
que el daemon lo cubre.

**MEDIDO DE NUEVO el 17 de septiembre, y el número de arriba estaba mal.**
Decía "unas tres pistas por jornada" desde el 15 de septiembre y lo repetí sin
volver a medir. Hoy:

    pistas que corren                     50
    que Stake está mostrando              65
    de las nuestras, cubiertas por Stake  30
    que cierran lento AHORA                2   (TwinSpires cubre el resto)

**Y EL LECTOR SE QUEDABA EN LA PRIMERA PANTALLA** (arreglado el 17 sep). El
calendario de Stake carga las pistas al bajar, y el lector solo miraba lo que ya
estaba en el documento. Danny: *"hacia abajo estan todas las demas"*. Ademas la
pagina no scrollea en la ventana sino dentro de un div, asi que el primer
intento de arreglo tampoco llegaba al fondo.

Ahora baja por el contenedor de verdad hasta que ni crece ni aparece nada nuevo:

    antes    65 carreras
    ahora   424 carreras en 46 pistas

Comprobado que llega la cartelera ENTERA y no un pedazo: las carteleras mas
largas del barrido —Palermo 14, Hoosier Park 14— son exactamente las que esas
pistas corren hoy segun nuestra base.

Lo que sí estaba roto era la lista manual `pistas_sin_stake` de la
configuración: escrita el 6 de septiembre con FE, DED, GEO y PGR, decidía ANTES
que la lectura en vivo. Once días después Stake muestra Plainridge en su
calendario y la lista seguía diciendo que no. Danny (17 sep): *"en vez de leer
las disponibles y agregarlas, supones desde una lista de otro día"*.

Ahora la lectura en vivo manda: la lista solo puede apartar una pista que Stake
NO esté mostrando, y cuando la contradice se dice en el log y en
`pistas_forzadas_sin_stake()` para poder borrarla.

### 3d. Las carreras huérfanas se quedan con la hora vieja
Cuando TVG saca una pista de la cartelera del día (o le quita una carrera), esa
fila ya no la vuelve a tocar nadie: se queda con la `hora_utc` que tuviera. El 5
sep eran 147 carreras de 22 pistas; se corrigieron con `reparar_hora_utc.py`.

Falta decidir si eso debe correr solo una vez al día en vez de a mano.

### 3e-bis. El VPS todavía no despliega los scrapers — DOCUMENTADO el 18 de septiembre
`VPS/MONTAR_VPS.md` ya lleva los colectores: en qué país poner el VPS (EE.UU.
por TVG y TwinSpires; Stake por su proxy aparte), Chrome de verdad con pantalla
virtual para Kasada, la entrada a mano de Stake una sola vez por VNC, y `tzdata`
—sin el cual el orquestador no guarda ninguna carrera—.

Y al final del documento está **la lista de lo que hay que cambiar en el código
cuando exista la máquina**: los dos candados de instancia única son de Windows y
en Linux no existen (sin ellos corren DOS lectores a la vez, que es la forma del
problema que costó las IPs), `_pid_existe`, los barridos de chromedriver, y
`_enviar_ticket_central`, que sigue vacío.

Falta probarlo sobre una máquina de verdad: está escrito, no comprobado.

### 3e. ~~Ninguna copia del historial sale de este disco~~ — HECHO el 16 de septiembre
Subido a **`github.com/danmartinezef/stabletrackpro`**, privado. 515 commits,
219 archivos. Tres meses de historial dejaron de vivir en un solo disco.

Se revisó antes de subir, sobre el historial ENTERO y no sólo sobre lo de hoy:
ni el token de Telegram, ni contraseñas en el código, ni la base real. Y se
sacaron tres cosas que se habían colado — `tickets_borrados_*.json` (lleva PIN y
montos), `suspendidas_locales.json` y `twinspires_salud.json` (estado vivo que
estaba versionado).

Para respaldar de aquí en adelante: `git push`.

Esto además desbloquea el 3e-bis: desplegar al VPS pasa a ser `git clone` y
luego `git pull`, en vez de copiar archivos a mano.

### 4. Antes de entregar: `EXIGIR_IMPRESORA` en `True`
Hoy esta en `False` a proposito para poder probar sin impresora. En `False` el
cajero puede sacar tickets que nadie se lleva. El verificador lo avisa siempre.

### 5. Faltan chats de Telegram
Los Admin Luis Vega (`luisvg`) y Valentina Ochoa (`valocho`) no tienen chat de
Telegram: no les llega **nada**. Lo avisa el verificador.

---

## Cerrado el 11 de septiembre de 2026

- **Confirmado lo de los retrasos.** Danny: "necesito que me confirmes que los
  horarios se actualizan como en las fuentes cuando hay carreras muy muy
  retrasadas". Sí se actualizan: probado con 20 minutos, 2 horas y 6 horas, y en
  los tres casos se adopta la hora nueva, se recalcula la apertura, la hora que
  se VE cambia, el retraso se propaga a las carreras siguientes y la carrera
  sigue ABIERTA. No hay tope que corte. Un adelanto también se recoge, y el orden
  de la cartelera no se rompe. `auditoria_retrasos.py`, 17 comprobaciones.

- **El arreglo del ruido aguantó cinco días**: 34 MB en total (7 MB/día) frente
  al gigabyte diario de antes.

- **La arquitectura aguantó sola cinco días.** La tarea programada levantó el
  vigilante, y el vigilante mantuvo vivo el servidor y sus colectores sin que
  nadie abriera un perfil. Es exactamente lo que se buscaba.

- **`medir_fuentes.py` rehecho.** Danny: "no entiendo qué tan difícil puede ser
  simplemente ponerle un timestamp a cuando cada uno cambia de estado". Tenía
  razón. Ahora no usa ninguna marca ajena: mira los tres archivos cada segundo y
  apunta su propio reloj. Falta correrlo con una caja abierta y carreras
  cerrando — sin app abierta no hay dato de TVG, porque su sondeo vive en el
  proceso de la caja.

- El arreglo de la configuración (que se borraba sola) **llevaba cinco días sin
  llegar a master**: estaba sólo en la rama. Por eso `servidor_central` volvió a
  aparecer vacío. Ya está mergeado y puesto.

---

## Cerrado el 6 de septiembre de 2026 (tarde) — la auditoría

- **Se pulsó cada botón de cada perfil.** 1.129 en total entre los cuatro,
  contando los de las ventanas de dentro. **Ninguno revienta.** El arnés
  (`auditoria_botones.py`) construye los perfiles sin login, sobre una copia de
  la base y con los avisos y los archivos de estado desviados a una carpeta
  temporal.

- **`/api/cartelera`**: el servidor central ya reparte la jornada. 4,6 s la
  primera vez, 0,23 s despues. Falta encenderlo en Configuración → "Servidor
  central" = `http://127.0.0.1:8100`.

- **El cartel de carrera suspendida dice POR QUÉ** (mínimo de caballos con los
  números, a mano por una persona, o la canceló el hipódromo).

- **Un ticket con la fecha ilegible desaparecía del historial y del PDF.** Hoy
  no pasa —los 313 tickets usan el mismo formato— pero ahora falla al revés:
  se muestra igual y queda anotado. Y `auditoria_informes.py` comprueba lo que
  Danny pidió: los dos días del rango van completos, no falta ninguno, y el PDF
  sale de la misma lista que la pantalla.

- **LAS SIETE AUDITORÍAS VOLVIERON A SERVIR.** Este es el hallazgo de fondo:
  cinco de siete reventaban a mitad **y terminaban en 0**, así que pasaban
  mientras fallaban. Por eso el error de las horas vivió semanas con las
  auditorías en verde apuntándole.

  · `cierre`    — reventaba en la sección de los avisos (un `set` que dejó de
                  serlo). Y su resultado **cambiaba con la hora del día**:
                  simulaba "Stake caído" tapando sólo uno de los dos caminos por
                  los que el programa se entera de que Stake está vivo.
  · `pick`      — encadenaba cuatro raíces de Tk; la caché de fuentes queda
                  atada a la primera. No era fallo del programa: la app crea una
                  sola raíz en toda su vida.
  · `paridad`   — moría en Admin, comparaba contra un escritorio vacío, y
                  reportaba cinco huecos que no eran: crear está prohibido en el
                  teléfono a propósito, "w play norte" es el nombre de un local,
                  y "alertas" allí se llama "Avisos".
  · `sincronia` — acusaba al programa de no sincronizar lo que está prohibido
                  sincronizar, y su informe reventaba en la fila del pago, así
                  que las dos últimas pruebas no se veían nunca.
  · y todas     — devuelven 1 cuando fallan.

  Estado final, contra el sistema en marcha: **las siete en verde**.

- **Y dos defectos de los propios verificadores**, uno serio:
  `verificar_pantalla.py` abría el Cajero contra la base viva y sin amordazar
  Telegram — el reclamo del 22 ago, arreglado en un sitio y no en el otro. Y al
  guardar desde un worktree no se verificaba nada: cinco bloques se saltaban y
  el commit pasaba igual.

---

## Cerrado el 6 de septiembre de 2026

- **Abrir un perfil ya no prende el sistema; lo prende la máquina.** Danny: "los
  scrapers deben ir es dentro del servidor principal, no deben tener nada que ver
  con los perfiles como tal porque no estan atados a que alguien inicie sesion
  sino a que el servidor este prendido".

  Era al revés: el Cajero levantaba al abrir el daemon de resultados, el de
  TwinSpires (a los 25 s), el de Stake (a los 30 s) y el propio servidor móvil. En
  el árbol de procesos, el servidor central colgaba de una ventana de
  StableTrackPro. Se comprobó en vivo lo que eso cuesta: entre las 00:15 y las
  13:14 el orquestador no corrió **ni una vez**, porque nadie había entrado.

  Ahora:

      tarea programada (al iniciar sesión)
        └── servidor_movil.pyw          vigilante
              └── mobile/server.py      servidor central
                    ├── orquestador.py
                    ├── daemon_twinspires.py
                    ├── daemon_stake.py
                    └── daemon_resultados.py

  Es la misma forma que tendrá en el VPS, donde systemd hace de vigilante sobre
  ese mismo `server.py`.

  El sondeo de TVG **no** se movió: ese sí es de cada caja, vive dentro de su
  proceso y mantiene su propia pantalla al día.

  Y los perfiles no se quedan callados: si el servidor lleva tres minutos sin
  contestar, la app relanza **su vigilante** y avisa al equipo (uno por hora como
  mucho). Arreglarlo en silencio escondería que la tarea programada dejó de
  funcionar.

- **Tres defectos del vigilante del servidor**, que había que arreglar antes de
  hacerlo cimiento de nada:

  · Mataba al servidor **mientras arrancaba**. Esperaba 2 segundos y el servidor
    tarda hasta 30 en importar el programa y abrir el puerto; en la vuelta
    siguiente lo daba por colgado y lo mataba. Y como sólo comprobaba una vez,
    nunca anotaba "levantado y contestando", así que el contador de caídas no se
    reiniciaba nunca y la espera entre intentos crecía sola. Ahora hay 90 s de
    gracia y se le pregunta cada dos segundos.
  · `proc.kill()` mataba sólo al padre. Desde que el servidor levanta a los
    colectores, eso dejaba hijos huérfanos corriendo — quedaron dos orquestadores
    sueltos en la primera prueba. Ahora se mata el árbol.
  · No tenía candado de instancia única. Dos vigilantes se matan el servidor
    mutuamente en bucle (ya pasó con el de TwinSpires: 37 intentos en una noche).
    Los daemons ya lo tenían; éste no.
  · Y su primera línea de registro mentía: decía "caído (el proceso murió)" en
    cada arranque, cuando simplemente todavía no había nada corriendo.

---

## Cerrado el 5 de septiembre de 2026

- **Las horas de casi toda la base estaban corridas.** Danny: "a veces algunos
  hipodromos se ponen con horas que no son, se cierran carreras que no han
  corrido o se ponen desordenadas". Los tres síntomas eran el mismo fallo.

  De cada carrera se guardan dos horas: `hora` (el texto que se ve, ya en hora de
  Colombia) y `hora_utc` (el instante). **Manda `hora_utc`**: con ella se decide
  si una carrera sigue abierta —`hora_utc` + 25 min— y en qué orden salen las
  pistas. El orquestador la calculaba leyendo el TEXTO de `hora` y volviéndolo a
  convertir como si fuera la hora local del hipódromo, o New York por defecto
  para el que no estuviera en `TIMEZONE_HIPODROMOS`. Pero ese texto YA venía en
  hora de Colombia. Resultado, según el huso de cada pista:

      Eastern y todo lo que caía en el "por defecto"   60 min ANTES
      Los Angeles / Phoenix                           120 min DESPUÉS
      Chicago                                          bien, de pura casualidad

  O sea: la mayoría se daba por corrida **35 minutos antes de largar**, las de
  California seguían abiertas **2 h 25 min de más**, y la lista salía revuelta
  porque cada pista arrastraba un error distinto —hasta tres horas entre unas y
  otras. Comprobado contra TwinSpires: Pocono Downs carrera 8 arrancó a las 2:19
  PM y en la base figuraba a la 1:14 PM.

  Arreglado en el origen: `scraper_tvg` manda ahora el instante ya hecho, tomado
  del datetime de la carrera, y el orquestador lo usa tal cual en vez de adivinar
  el huso a partir de un texto. Verificado: las 589 carreras de la pasada
  siguiente quedaron con las dos horas iguales.

- **26 hipódromos al día desaparecían de la base.** El control que rechaza una
  cartelera con las horas al revés comparaba solo la hora del reloj, sin la
  fecha. Una jornada que cruza la medianoche —11:55 PM la carrera 1, 12:36 AM la
  2— parecía imposible y se descartaba la pista ENTERA: Japón, Australia, Hong
  Kong, Suecia y casi todas las de afuera, cada dos minutos, sin que nadie las
  viera. Ahora se comparan instantes.

  Y cuando la cartelera sí está mal de verdad, ya no se tira: solo se descartaba
  buscando un respaldo que fuera de USTA no existe, así que la pista se quedaba
  sin una sola carrera. Se guarda igual y queda gritado en el log — que es la
  regla que ya estaba escrita para USTA y no se aplicaba aquí. La pasada después
  del arreglo subió de 490 a 589 carreras.

- **El verificador ahora compara las dos horas.** Ninguna auditoría lo hacía, por
  eso el fallo llevaba semanas. `verificar_dinero.py` avisa si `hora` y
  `hora_utc` dejan de decir lo mismo.

- `reparar_hora_utc.py`: endereza las filas viejas que ya nadie va a reescribir
  (ver pendiente 3d). Corrido: 147 carreras de 22 pistas.

- **El scraper entra al repositorio.** Vivía en `Desktop/STScrap`, carpeta
  hermana **con su propio repositorio git** — no estaba sin historial, como se
  dijo primero, sino en un historial aparte. Eso explicaba una rareza: los
  hashes que cita este documento (`f311771`, `c1c2ad3`, `d48ee16`) no existían
  en el repositorio de la app y quien los buscara no los encontraba.

  Se injertó entero con `git subtree`, así que su historial completo ya resuelve
  desde aquí. STScrap pasa de hermana a hija de `stabletrack/`, y con eso se
  ajustaron quince rutas relativas que además dejaron de depender de que la
  carpeta se llame "stabletrack" — suben niveles, no nombres. Eso es lo que hace
  falta para el VPS, donde será `/opt/stabletrack`.

  De paso, de 1141 archivos rastreados a 142: 993 JSON de carteleras y varios
  logs de decenas de MB salieron de seguimiento. Ese ruido era la razón de fondo
  de que un arreglo de verdad pasara desapercibido — `git status` mostraba 708
  archivos sin rastrear y 42 modificados, de los cuales sólo DOS eran código.

- **Los verificadores mentían de tres formas distintas**, y las tres salieron a
  la luz al intentar guardar lo anterior:

  · El hook buscaba el `.venv` relativo al directorio actual. Al guardar desde un
    worktree no lo encuentra y caía a `python` a secas —el del sistema, sin
    librerías— y entonces reportaba zonas horarias faltantes y una base que no
    abre. Dos fallos inventados, que bloquearon un guardado bueno.
  · `bloque_avisos()` y `bloque_solo_mirar()` copiaban la base sin comprobar que
    existiera y reventaban con `FileNotFoundError`, que salía como "las pantallas
    reventaron". Los demás bloques ya se saltaban solos cuando no hay base.
  · `verificar_pantalla.py` abría el Cajero, el Dueño, el Superadmin y el Admin
    **contra la base viva y sin amordazar los avisos** — exactamente el reclamo
    del 22 ago ("ha llegado TRES VECES el mensaje de Abrió su turno"), que se
    arregló en `verificar_dinero` y nunca aquí. Y como la base estaba ocupada,
    las cuatro pantallas reventaban con "database is locked" y esos reventones se
    contaban **como defectos de dimensiones**: bloqueó el guardado diciendo "son
    12 más de los 0 que había".

- **Y el hueco de fondo: al guardar desde un worktree no se verificaba nada.**
  Cinco bloques decían "no hay base de datos; se salta" y el commit pasaba igual.
  Un verificador que se salta lo importante y aun así deja pasar es peor que uno
  que grita en falso, porque el falso al menos se nota. Ahora los dos
  verificadores buscan la base en la copia principal del repositorio y dicen en
  voz alta con cuál están trabajando.

---

## Cerrado el 4 sep 2026

- Repasado el texto de los 20 avisos: sin emoji repetido, sin repetir la
  categoria ni el negocio. Dos titulos que mentian en la mitad de sus casos
  ("SOLICITUD RESUELTA" cuando se rechazaba, "FUENTE CAIDA" cuando ya habia
  vuelto) ahora sirven para los dos. — `70660ca`
- Auditados los 18 Pick mal marcados: 17 habian perdido de verdad, 0 ganadores,
  1 sin determinar. No hubo que corregir ni pagar nada. (`revisar_picks.py`)
- TODOS los Pick se marcaban PERDEDOR al correr su primera pata: micro_pulso no
  tenia rama para ellos y "perdedor" era el valor por defecto. 18 de 18. — `d48ee16`
- Regla nueva: una pata anulada DEVUELVE el ticket (antes: comodin). Es lo que
  menos le cuesta al local. Deshace la decision del 19 ago. — `02db70d`
- TwinSpires: el daemon relanzaba Chrome cada 2 min para siempre y se ganaba el
  bloqueo de IP. Ahora reconoce el bloqueo y espera (30 min a 4 h). — `631bf40`
- El aviso decia "suspendida DESPUES DE CORRER" sin pruebas: leia `cierre`, que
  seis sitios pisan con "ahora". — `1a4ae1f`
- Un mensaje por carrera al suspender la pista entera: ahora va uno solo. — `1a4ae1f`
- Los avisos no tenian titulo: los 25 tipos entran con emoji + categoria. — `1a4ae1f`
- Stake se ignoraba en casi todas las pistas (lista del daemon pisaba la del
  userscript; 1 pista en vez de 7). — `d034aa0`
- Un Pick releído de la base no se podía resolver nunca: `pick_legs` no se
  guardaba. — `d034aa0`
- El comodín del Pick solo veía las suspensiones globales, no las de un local. — `d034aa0`
- La ventana del cobro: se reescribió el molde y no se tocó ninguna de las 8
  llamadas, así que en pantalla no cambiaba nada. — `d034aa0`
- El alcance de un cierre/suspensión no se veía: ahora avisa en rojo, va en los
  botones y encabeza la confirmación. — `d034aa0`
- Los avisos de suspensión se repetían al abrir la caja (memoria por proceso). — `b892207`
- La lista para cerrar carreras salía con todas las pistas desplegadas. — `05caac7`, `d1b185e`
- Una cartelera con las horas al revés se guardaba en silencio (Hoosier). — `f311771`
- El re-scrapeo de horas de trote dejaba `hora_utc` con el valor viejo. — `c1c2ad3`
- Los interruptores de "hipódromos permitidos" no se distinguían de los botones. — `2833d89`
