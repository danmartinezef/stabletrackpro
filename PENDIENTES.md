# Pendientes — StableTrack Pro

Lo que falta por arreglar, en orden. Se va tachando a medida que se cierra.
Cada punto dice **qué pasó** (con las palabras de Danny cuando las hay) y **qué
hay que hacer**, para poder retomarlo sin releer toda la conversación.

Última actualización: 4 de septiembre de 2026.

---

## Por hacer

### 1. El Pick 5 de CAJNORTE quedo como `perdedor` sin explicacion
Ticket `CAJ003-0005`. Segun el codigo deberia estar ABIERTO: hay un solo sitio que
escribe "perdedor" y exige que las cinco patas tengan resultado; la 8 y la 9 no
habian corrido. **No se ha encontrado la linea que lo escribio.**

Ademas sus patas se perdieron (se vendio antes de que existiera la columna
`pick_legs`). Se pueden reconstruir a mano —Penn National 5 a 9, los cinco
caballos estan en el ticket— y devolverlo a pendiente. **Falta que Danny lo
autorice**, porque es tocar un ticket.

### 2. La regla de los Pick con patas anuladas no es la de los hipodromos
Hoy: 1 o 2 patas anuladas -> se dan por acertadas; 3 o mas -> reembolso total.

La parte de "cuenta como acertada" si es la convencion real (*all win*). El
umbral de 3 es invencion nuestra: en los hipodromos la decision depende de **si
la secuencia ya habia arrancado**, no de cuantas patas se cayeron. Con la regla
actual, dos patas caidas antes de empezar pagan un pick que en el hipodromo se
habria devuelto. **Decision de negocio: la toma Danny.**

### 3. Repasar el texto de los avisos que quedan
Los 25 tipos de aviso ya entran con titulo (emoji + categoria + negocio) y con el
detalle separado. Falta repasar el TEXTO de cada uno: los de suspension se
limpiaron, los demas conservan la redaccion que tenian y alguno puede quedar con
el emoji repetido o con una frase poco clara. Repasarlos viendo mensajes reales.

### 4. El plegado del movil no esta probado a dedo
La lista de cerrar/suspender plegada en el movil (Dueno y Admin/Superadmin) se
valido cargando el `app.js` en un navegador —parsea entero— y revisando el
codigo, pero no se pudo pulsar de verdad como el de escritorio.

### 5. Feed de datos con licencia
Depender de raspar el sitio de otro es un riesgo estructural para un sistema que
mueve dinero: hoy es una IP bloqueada, manana un cambio de formato silencioso.
Ya paso con `tzdata` (doce dias sin guardar una carrera) y con las horas de
Hoosier. El daemon ya no martillea, pero eso solo evita empeorarlo.

### 6. Antes de entregar: `EXIGIR_IMPRESORA` en `True`
Hoy esta en `False` a proposito para poder probar sin impresora. En `False` el
cajero puede sacar tickets que nadie se lleva. El verificador lo avisa siempre.

### 7. Faltan chats de Telegram
Los Admin Luis Vega (`luisvg`) y Valentina Ochoa (`valocho`) no tienen chat de
Telegram: no les llega **nada**. Lo avisa el verificador.

---

## Cerrado hoy (4 sep 2026)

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
