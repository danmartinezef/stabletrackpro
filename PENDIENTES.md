# Pendientes — StableTrack Pro

Lo que falta por arreglar, en orden. Se va tachando a medida que se cierra.
Cada punto dice **qué pasó** (con las palabras de Danny cuando las hay) y **qué
hay que hacer**, para poder retomarlo sin releer toda la conversación.

Última actualización: 4 de septiembre de 2026.

---

## En curso

### 1. TwinSpires: bloqueo de IP por martillar
**Qué pasa.** El daemon relanza Chrome cada ~2 minutos, 24/7, dejando 6-8 Chrome
huérfanos cada vuelta. Su log: HTTP falla 3 veces → arranca Chrome → pasa Kasada
→ la petición devuelve HTML de bloqueo en vez de JSON → 3 fallos → reinicia. Ese
bucle es lo que convierte un bloqueo blando en una lista negra. Van dos IPs.

**Qué hacer.** Espera creciente en vez de reintento fijo; al detectar bloqueo,
pausa larga (horas, no segundos); matar los Chrome huérfanos. **No** rotar IPs ni
mejorar el disfraz: eso es lo que agrava el bloqueo.

**Pendiente de fondo:** conseguir un feed con licencia. Depender de raspar el
sitio de otro es un riesgo estructural para un sistema que mueve dinero — hoy es
una IP bloqueada, mañana un cambio de formato silencioso (ya pasó con `tzdata` y
con las horas de Hoosier).

---

## Por hacer

### 2. Telegram: dijo "suspendida DESPUÉS de correr" y no era verdad
> "Llegó un mensaje a telegram erróneo diciendo que las carreras de del mar
> suspendidas las suspendí después de correr... las suspendí antes y eso es un
> error también."

Mirar `_suspension_despues_de_correr`: está decidiendo mal si la carrera ya había
corrido. Un aviso que acusa de algo que no pasó es peor que no avisar.

### 3. Telegram: un mensaje por carrera al suspender la pista entera
> "me parece absurdo que te mande una por una si las suspendes todas a la vez,
> debería decir que se suspenden todas y ya."

Ya existe una regla de "jornada caída" que manda UN solo mensaje
(`_avisar_suspendida`), pero no se está aplicando cuando la suspensión es manual
desde el Dueño. Averiguar por qué y hacer que un "suspender todo" mande uno solo.

### 4. Telegram: los mensajes no se entienden de un vistazo
> "los mensajes son un poco confusos porque no tienen títulos claros o emojis
> para ayudarse."

Revisar TODOS los avisos: título corto y claro arriba, emoji que diga de qué tipo
es, y el detalle debajo. Que se sepa qué pasó sin leer el párrafo entero.

### 5. El Pick 5 de CAJNORTE quedó como `perdedor` sin explicación
Ticket `CAJ003-0005`. Según el código debería estar ABIERTO: hay un solo sitio que
escribe "perdedor" y exige que las cinco patas tengan resultado; la 8 y la 9 no
han corrido. **No se ha encontrado la línea que lo escribió.**

Además sus patas se perdieron (se vendió antes de que existiera la columna
`pick_legs`). Se pueden reconstruir a mano —Penn National 5 a 9, los cinco
caballos están en el ticket— y devolverlo a pendiente. **Falta que Danny lo
autorice**, porque es tocar un ticket.

### 6. La regla de los Pick con patas anuladas no es la de los hipódromos
Hoy: 1 o 2 patas anuladas → se dan por acertadas; 3 o más → reembolso total.

La parte de "cuenta como acertada" sí es la convención real (*all win*). El
umbral de 3 es invención nuestra: en los hipódromos la decisión depende de **si
la secuencia ya había arrancado**, no de cuántas patas se cayeron. Con la regla
actual, dos patas caídas antes de empezar pagan un pick que en el hipódromo se
habría devuelto. **Decisión de negocio: la toma Danny.**

### 7. El plegado del móvil no está probado a dedo
La lista de cerrar/suspender plegada en el móvil (Dueño y Admin/Superadmin) se
validó cargando el `app.js` en un navegador —parsea entero— y revisando el
código, pero no se pudo pulsar de verdad como el de escritorio. Confirmar al
probarlo.

### 8. Antes de entregar: `EXIGIR_IMPRESORA` en `True`
Hoy está en `False` a propósito para poder probar sin impresora. En `False` el
cajero puede sacar tickets que nadie se lleva. El verificador lo avisa en cada
corrida.

### 9. Faltan chats de Telegram
Los Admin Luis Vega (`luisvg`) y Valentina Ochoa (`valocho`) no tienen chat de
Telegram: no les llega **nada**. Lo avisa el verificador.

---

## Cerrado hoy (4 sep 2026)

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
