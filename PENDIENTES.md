# Pendientes — StableTrack Pro

Lo que falta por arreglar, en orden. Se va tachando a medida que se cierra.
Cada punto dice **qué pasó** (con las palabras de Danny cuando las hay) y **qué
hay que hacer**, para poder retomarlo sin releer toda la conversación.

Última actualización: 4 de septiembre de 2026.

---

## Por hacer

### 1. Reparar los 18 tickets de Pick mal marcados
Los DOS daemons que los marcaban `perdedor` a ciegas ya estan arreglados
(`d48ee16`), pero **los 18 tickets siguen mal en la base**: 18 de 18 Pick de toda
la historia figuran como perdedor, cero ganadores.

Hay que volver a resolverlos con la logica buena. Se puede: `carrera_nombre`
guarda el tramo ("#5 a #9 - Pick 5") y `caballos` guarda un caballo por pata en
orden, asi que las patas se reconstruyen aunque se vendieran antes de que
existiera la columna `pick_legs`.

**Falta que Danny lo autorice**: es tocar tickets, y alguno puede pasar a ganador
y haber que pagarlo. Se hara con respaldo previo y con la lista exacta de que
cambia en cada uno, antes de escribir nada.

### 2. Repasar el texto de los avisos que quedan
Los 25 tipos de aviso ya entran con titulo (emoji + categoria + negocio) y con el
detalle separado. Falta repasar el TEXTO de cada uno: los de suspension se
limpiaron, los demas conservan la redaccion que tenian y alguno puede quedar con
el emoji repetido o con una frase poco clara. Repasarlos viendo mensajes reales.

### 3. El plegado del movil no esta probado a dedo
La lista de cerrar/suspender plegada en el movil (Dueno y Admin/Superadmin) se
valido cargando el `app.js` en un navegador —parsea entero— y revisando el
codigo, pero no se pudo pulsar de verdad como el de escritorio.

### 4. Feed de datos con licencia
Depender de raspar el sitio de otro es un riesgo estructural para un sistema que
mueve dinero: hoy es una IP bloqueada, manana un cambio de formato silencioso.
Ya paso con `tzdata` (doce dias sin guardar una carrera) y con las horas de
Hoosier. El daemon ya no martillea, pero eso solo evita empeorarlo.

### 5. Antes de entregar: `EXIGIR_IMPRESORA` en `True`
Hoy esta en `False` a proposito para poder probar sin impresora. En `False` el
cajero puede sacar tickets que nadie se lleva. El verificador lo avisa siempre.

### 6. Faltan chats de Telegram
Los Admin Luis Vega (`luisvg`) y Valentina Ochoa (`valocho`) no tienen chat de
Telegram: no les llega **nada**. Lo avisa el verificador.

---

## Cerrado hoy (4 sep 2026)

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
