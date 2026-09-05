# Pendientes — StableTrack Pro

Lo que falta por arreglar, en orden. Se va tachando a medida que se cierra.
Cada punto dice **qué pasó** (con las palabras de Danny cuando las hay) y **qué
hay que hacer**, para poder retomarlo sin releer toda la conversación.

Última actualización: 4 de septiembre de 2026.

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

### 4. Antes de entregar: `EXIGIR_IMPRESORA` en `True`
Hoy esta en `False` a proposito para poder probar sin impresora. En `False` el
cajero puede sacar tickets que nadie se lleva. El verificador lo avisa siempre.

### 5. Faltan chats de Telegram
Los Admin Luis Vega (`luisvg`) y Valentina Ochoa (`valocho`) no tienen chat de
Telegram: no les llega **nada**. Lo avisa el verificador.

---

## Cerrado hoy (4 sep 2026)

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
