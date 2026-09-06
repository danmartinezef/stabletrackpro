# Pendientes — StableTrack Pro

Lo que falta por arreglar, en orden. Se va tachando a medida que se cierra.
Cada punto dice **qué pasó** (con las palabras de Danny cuando las hay) y **qué
hay que hacer**, para poder retomarlo sin releer toda la conversación.

Última actualización: 6 de septiembre de 2026, de madrugada.

---

## Por hacer

### 1. Un Pick de $72.000 que no se puede resolver
`CAJ001-0094` · Pick 4 · Downs at Albuquerque · 13 ago 2026 · carreras 6 a 9.

De los 18 Pick mal marcados, 17 se comprobaron y habian perdido de verdad. Este
es el unico que **no se puede determinar**: de esa pista no quedo guardada ni una
carrera de ese dia, asi que no hay con que comprobarlo.

Los datos del ticket estan completos (19 caballos elegidos, en orden). Si el
apostador reclama, se comprueba a mano contra los resultados oficiales de
Albuquerque del 13 de agosto, carreras 6 a 9. Se puede volver a correr la
auditoria con `revisar_picks.py`.

### 2. El plegado del movil no esta probado a dedo
La lista de cerrar/suspender plegada en el movil (Dueno y Admin/Superadmin) se
valido cargando el `app.js` en un navegador —parsea entero— y revisando el
codigo, pero no se pudo pulsar de verdad como el de escritorio.

### 3. Feed de datos con licencia
Depender de raspar el sitio de otro es un riesgo estructural para un sistema que
mueve dinero: hoy es una IP bloqueada, manana un cambio de formato silencioso.
Ya paso con `tzdata` (doce dias sin guardar una carrera) y con las horas de
Hoosier. El daemon ya no martillea, pero eso solo evita empeorarlo.

Danny pidio en su lugar ver como saltarse la proteccion anti-bot de TwinSpires.
Eso no se va a hacer (evadir un control de seguridad de un tercero que ya
bloqueo dos IPs). Queda pendiente decidir entre pagar un feed o exprimir mas las
fuentes gratis que ya hay (ver punto 3b).

### 3b. Investigacion sin cerrar: Stake esta vivo, pero Salud no lo refleja bien
Medido el 4 sep por la tarde: `stake_cerradas.json` tenia 114 cierres, el ultimo
de hace 1.7 h — Stake SI esta leyendo. Lo que lleva congelado desde el 21 ago es
solo `stake_latido.json` (el heartbeat), que es una señal aparte pensada nada
mas para que el vigilante sepa si reiniciar el daemon.

`_stake_salud()` (la que alimenta la pantalla de Salud) ya sabe distinguir esto
—mira si HUBO LECTURA (`stake_pistas.json` / cierres reales), no solo el latido—
asi que en teoria Stake deberia salir bien igual. Quedo sin terminar de
confirmar en pantalla real por que Danny no lo estaba viendo asi, y sin revisar
si el propio latido muerto le importa a algo mas (el vigilante que reinicia el
daemon si usa esa fecha).

Danny tambien pidio, y sigue pendiente:
  - usar mas pistas por Stake (fuente propia, nadie la bloquea)
  - revisar por que TVG es lento y si hay una fuente mas rapida que TVG para
    cerrar las pistas que Stake NO cubre (TwinSpires es la unica hoy, y esa es
    justo la que se bloquea)

### 3c. Los colectores dependen de que alguien abra un perfil
Danny (5 sep 2026): "los scrapers deben ir es dentro del servidor principal, no
deben tener nada que ver con los perfiles como tal porque no estan atados a que
alguien inicie sesion sino a que el servidor este prendido".

Tiene razón, y el propio código ya se lo dio una vez: el 2 de septiembre se sacó
el orquestador del arranque del Cajero por ese mismo motivo
(`StableTrackPro.py`, junto a `_iniciar_daemon_stake`). Pero quedó a medias. Hoy
siguen colgando de los perfiles:

| Qué                  | Lo arranca                        |
|----------------------|-----------------------------------|
| `tvg_poll`           | Cajero, Dueño y un tercer perfil  |
| `daemon_resultados`  | Cajero y Dueño                    |
| `daemon_twinspires`  | Cajero, a los 25 s                |
| `daemon_stake`       | Cajero, a los 30 s                |
| **el servidor móvil**| Cajero y Dueño                    |

Lo último es lo más gordo: `_iniciar_servidor_movil()` se llama desde los
perfiles, así que **el servidor central es hijo de la app**. Se vio en el árbol
de procesos — el servidor y los tres daemons colgaban todos de una ventana de
StableTrackPro ya cerrada.

Falta darle la vuelta:
  1. que el servidor arranque solo al encender Windows (ya existe el vigilante
     `servidor_movil.pyw`; sólo no lo lanza nadie). Es el equivalente local del
     `stabletrack-movil.service` del VPS, y se traduce 1 a 1 cuando se monte.
  2. que sea `mobile/server.py` quien levante twinspires/stake/resultados —ya
     levanta el orquestador— y quitar esas llamadas de Cajero y Dueño.
  3. escribir `/api/cartelera`, que NO EXISTE. El lado del cliente ya está hecho
     (`_cargar_cartelera()` lo llama) y `servidor_central` ni siquiera aparece en
     `config.json`, así que hoy cada caja sale a TVG por su cuenta. Ese es el
     punto donde el servidor central deja de ser una idea.

### 3d. Las carreras huérfanas se quedan con la hora vieja
Cuando TVG saca una pista de la cartelera del día (o le quita una carrera), esa
fila ya no la vuelve a tocar nadie: se queda con la `hora_utc` que tuviera. El 5
sep eran 147 carreras de 22 pistas; se corrigieron con `reparar_hora_utc.py`.

Falta decidir si eso debe correr solo una vez al día en vez de a mano.

### 3e. Ninguna copia del historial sale de este disco
El repositorio no tiene remoto. Todo el historial —el de la app y ahora también
el del scraper— vive únicamente en `C:\Users\valen05\Desktop\stabletrack`. Un
disco muerto se lleva las dos cosas.

### 3f. El hook de pre-commit no está versionado
Vive en `.git/hooks/pre-commit`, que git no guarda. Es el que corre las dos
verificaciones antes de cada guardado, o sea la red de seguridad entera, y no
viaja con el repositorio: en un clon nuevo no existe. Habría que moverlo a una
carpeta versionada y apuntarle con `core.hooksPath`.

### 4. Antes de entregar: `EXIGIR_IMPRESORA` en `True`
Hoy esta en `False` a proposito para poder probar sin impresora. En `False` el
cajero puede sacar tickets que nadie se lleva. El verificador lo avisa siempre.

### 5. Faltan chats de Telegram
Los Admin Luis Vega (`luisvg`) y Valentina Ochoa (`valocho`) no tienen chat de
Telegram: no les llega **nada**. Lo avisa el verificador.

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
