# El Burro Majestic — Fase 1 (núcleo y backend)

Sistema de pollas hípicas. **Independiente de StableTrackPro**: base de datos
propia, puerto propio, carpeta propia. Lo único que comparte es que *lee* el
programa de carreras que los scrapers de StableTrackPro ya traen.

---

## 1. Ponerlo a andar en Windows (4 comandos)

Desde `ElBurroMajesticPolla`:

```bash
py -m venv .venv
```

```bash
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```bash
copy .env.example .env
```

```bash
.venv\Scripts\python.exe herramientas\crear_admin.py danny "Luis Daniel Sava" +584120000000 Venezuela
```

El último comando imprime la clave del administrador **una sola vez**. Apúntala.

### Aquí nadie se registra solo

Las cuentas las crea el administrador, porque esta polla es entre gente
conocida: si cualquiera pudiera registrarse, habría que adivinar quién es cada
usuario nuevo antes de cobrarle. El camino es éste:

1. **Tú creas la cuenta** en *Usuarios → + Crear usuario*, con sus datos. El
   sistema te da un **código de activación** (`UHBY-4G68`), hecho con letras y
   números que no se confunden al dictarlos: ni O con 0 ni I con 1.
2. **Se lo pasas** por WhatsApp o se lo dictas.
3. **Esa persona entra** en *Es mi primera vez*, escribe el código y **su**
   clave, dos veces. Desde entonces entra con su usuario y esa clave.
4. De ahí en adelante, lo único que puede cambiar de su cuenta es **la clave**
   (poniendo la anterior, en *Mi clave*). Sus datos los corriges tú.

**Nadie conoce la clave de nadie, ni tú.** Sólo se guarda el hash.

### Si se le olvida la clave

Pulsa **«Se me olvidó mi clave»** en la pantalla de entrar. Te llega la
petición —a la pantalla de administrar y a tu Telegram, con su teléfono— y tú
pulsas **Reiniciar su clave** en su ficha. La cuenta se queda sin clave y esa
persona **vuelve a entrar con el mismo código de siempre**, como el primer día,
y escribe una nueva.

Lo importante: **no se rehace la cuenta**. Sus pollas, sus puntos y sus
victorias siguen donde estaban. Y tú nunca le inventas una clave ni se la
mandas por ningún lado.

### El administrador no juega

El que confirma los pagos, carga los resultados y reparte el monto no puede
estar compitiendo por él. Así que el administrador **no tiene "Mis pollas" ni
puede jugar para sí mismo**, y la regla está en la API, no sólo en la pantalla.

Lo que **sí** puede es **llenarle pollas a otro**: al que llamó por teléfono,
al que no se maneja con la web. Se hace desde **Usuarios**:

1. Lo buscas (por nombre, usuario, teléfono o país).
2. **Editar** le corrige los datos, o **Llenarle una polla** abre las jugadas.
3. Sale **una polla** lista para llenar y, abajo, **+ Agregar otra polla**: las
   que quiera, todas de una vez. Cada una avisa si está completa o repetida
   antes de guardar.

Las pollas quedan a nombre del jugador — él paga, él cobra y él sale en la
tabla. Del admin sólo queda el rastro de que las cargó él (columna
`llenada_por` y una línea en el aviso de Telegram), porque el día que alguien
diga "yo no jugué eso", la respuesta tiene que estar guardada.

Para jugar tú, hazte un usuario de jugador aparte:

```bash
.venv\Scripts\python.exe herramientas\crear_jugador.py DannySava "Luis Daniel Sava" +584120000000 Venezuela
```

Los demás jugadores se registran solos desde la pantalla de entrar; esto es
para los que no se manejan con la web.

### Arrancar el servidor

```bash
.venv\Scripts\python.exe -m uvicorn app.main:aplicacion --reload --port 8010
```

Y abrir:

| | |
|---|---|
| **http://127.0.0.1:8010/** | la web: jugadores y administrador |
| http://127.0.0.1:8010/docs | la API entera, para probarla a mano |
| http://127.0.0.1:8010/api/salud | si falta algo, se ve aquí |

La primera vez te registras desde la misma pantalla de entrar. El administrador
lo creas con el comando de arriba.

Para ver si está todo en su sitio: **http://127.0.0.1:8010/api/salud**.

---

## 2. La prueba que decide si funciona

```bash
.venv\Scripts\python.exe herramientas\prueba_extremo_a_extremo.py
```

Juega una jornada entera contra la API de verdad y comprueba **75 cosas**: el
empate en la meta, la carrera cancelada, la polla duplicada, el caballo
retirado, el reparto del pozo hasta el último centavo, los 10 minutos de pagos,
el borrado con clave y el informe. Usa su propia base (`datos/prueba.db`), **apaga Telegram** (correr las pruebas
no puede mandarle mensajes de verdad al grupo) y no toca nada más.

Hoy pasan las 75. Si algún día una falla, dice cuál y por qué.

### Ver cómo queda la hoja sin esperar a una jornada real

```bash
.venv\Scripts\python.exe herramientas\hoja_de_ejemplo.py
```

Arma una jornada de mentira con 27 jugadores y 36 pollas (varios juegan más
de una, dos no tienen el pago confirmado), un
empate en la meta, una carrera cancelada y tres con retirados, y deja
`salidas/ejemplo.html` y su PDF. Sirve para discutir el diseño.

---

## 3. El PDF

El informe se imprime por dos vías, y el sistema elige solo:

| | |
|---|---|
| **WeasyPrint** | lo que vamos a usar en el VPS (en Linux se instala con `apt` y queda) |
| **Edge o Chrome ocultos** | lo que se usa **hoy en este Windows** |

En Windows, WeasyPrint necesita las librerías de GTK3, que no vienen con `pip`
(probado: `cannot load library 'gobject-2.0-0'`). Como Windows ya trae Edge, el
PDF **sale igual hoy**, sin instalar nada: los dos imprimen el mismo HTML con el
mismo CSS.

Si algún día prefieres WeasyPrint también en Windows, hay que instalar el
*GTK3 Runtime Environment* para Win64 y reiniciar. No hace falta para nada más.

Los PDF se guardan en `salidas/`.

---

## 4. Qué se toma de StableTrackPro

**Nada se copia ni se duplica: se lee.** El Burro no scrapea; los tres daemons
de StableTrackPro ya miran TVG, Stake y TwinSpires todo el día, y montar un
cuarto sería pedir la misma página dos veces y arriesgarse a que las dos
pantallas digan cosas distintas.

### Lo que se lee de la base `stabletrack.db` (modo **solo lectura**)

| Tabla | Para qué |
|---|---|
| `hipodromos` | la lista de pistas para elegir la de la jornada |
| `carreras` | el programa del día, con `hora_utc` ya calculada |
| `participantes` | los caballos, con `retirado` en vivo |
| `pagos_carrera` | el resultado, con la columna `empate` para los *dead heats* |

Archivo que lo hace: [`app/programa.py`](app/programa.py). Se abre con
`mode=ro`: el propio SQLite rechaza cualquier escritura, así que El Burro no
puede corromper la base del negocio ni por accidente.

### Lo que se reusa como código

| De StableTrackPro | Para qué en El Burro |
|---|---|
| `STScrap/stabletrack_scraper/config.py` → `TIMEZONE_HIPODROMOS`, `ZONA_POR_PAIS`, `zona_de_pista()` | la zona horaria de cada pista. **Se importa, no se copia**, para que las dos sigan diciendo lo mismo |
| `empates.py` | el formato de los empates: `{"1": 1, "5": 1, "2": 3}`. El Burro guarda igual |
| `vocabulario_fuentes.py` | las palabras de carrera suspendida, por si algún día se lee la fuente directa |
| `vigilante_fuentes.pyw` | el molde del vigilante, para la Fase 3 |
| `LOGICA_DINERO_REFERENCIA.md` | la regla de que el dinero se **agrega**, no se sobrescribe |

### Quién manda en cada cosa (regla de StableTrackPro, se respeta igual)

- **Carrera suspendida** → TVG y Stake. **TwinSpires no**: ahí ponen resultados
  inventados en vez de marcar la carrera como suspendida.
- **Caballo retirado** → TVG, y nadie más.

Como El Burro lee la base **ya consolidada**, esa decisión viene tomada por
quien corresponde. Por eso se lee la base y no las fuentes.

### Si la base de StableTrackPro no está

No pasa nada: `/api/salud` lo dice, y el admin crea la jornada a mano mandando
`carreras_manuales`. La prueba de extremo a extremo usa justamente ese camino.

---

## 5. Las reglas, y dónde vive cada una

| Regla | Archivo |
|---|---|
| 1º = 5, 2º = 3, 3º = 1 | `app/config.py` (`PUNTOS_POR_PUESTO`) |
| Empate: cobran los dos, y no existe el 2º puesto | `app/puntos.py` |
| Carrera cancelada = 0 para todos | `app/puntos.py` |
| Caballo retirado = 0, pero la jugada queda | `app/puntos.py` |
| Polla duplicada = bloqueada | `app/modelos.py` (índice único) + `app/jugadas.py` |
| Cierre = salida de la 1ª de las 6 + 10 min, en hora del hipódromo | `app/jugadas.py` |
| Pozo todo al 1º; empate = partes iguales y +1 victoria | `app/puntos.py` + `app/rutas/jornadas.py` |
| Web en hora local, PDF en hora de Venezuela | `app/horas.py` + `app/vista.py` |
| Pagos: 10 min sin clave; borrar pide clave siempre | `app/rutas/admin.py` |
| La hoja pública sólo muestra a quien pagó y se confirmó | `app/vista.py` (`publico=True`) |
| En la tabla va el usuario, no el nombre real | `app/vista.py` |
| El empate se marca en su propia carrera | `app/vista.py` + la plantilla |
| El pozo sólo lo cobra quien pagó | `app/rutas/jornadas.py` → `calcular` |
| Sin cuota en la hoja (el pozo no se calcula con ella) | `app/vista.py` |
| La hoja y la pantalla son la MISMA tabla | `app/plantillas/_hoja.html` |
| Un solo juego de estilos para el PDF y la web | `app/plantillas/estilos.css` |
| Sellado: no hay ruta para modificar una polla | *(a propósito: no existe)* |

### Dos cosas que decidí y conviene que mires

1. **Los 10 minutos de gracia** los entendí como que la polla se sigue
   aceptando hasta 10 minutos **después** de la salida de la primera. Si querías
   que cerrara 10 minutos **antes**, es cambiar un signo en
   `app/jugadas.py` → `limite_utc`.

2. **El pozo sólo lo cobra quien pagó.** Es la consecuencia de que la hoja
   pública sólo muestre a los que pagaron: si al que no pagó no se le muestra,
   tampoco puede llevarse el monto. `calcular` deja fuera a los no confirmados
   y los devuelve en `dejadas_fuera_por_pago`, con nombre, mientras todavía se
   puede confirmar y volver a calcular. Si querías que el que no pagó igual
   pudiera ganar, es quitar un `True` en `app/rutas/jornadas.py`.

3. **La duplicidad es global por jornada**: la misma combinación de 6 caballos
   no se puede repetir, la juegue quien la juegue (ni el mismo jugador dos
   veces). Si la idea era que sólo se bloqueara *por jugador*, se cambia el
   índice único de `app/modelos.py`.

---

### La hoja es pública, y eso cambia qué lleva

La hoja que se manda al grupo lleva **sólo a quien pagó y el admin confirmó**.
Quien no pagó no aparece: ni su nombre, ni sus caballos, ni un cartel de
"NO PAGADO" al lado. Esa lista sale en la pantalla del administrador, que es
donde sirve para cobrar. El estado del pago **ni siquiera viaja** en los datos
de la hoja pública: lo que no se manda no se puede filtrar.

Por lo mismo, la hoja dice **participantes**, no "pollas", y **no lleva la
cuota**: el pozo no se calcula con ella, así que ponerla al lado sólo invita a
sumar lo que no se suma.

---

## 6. Lo que todavía NO está (y es a propósito)

Ya no falta nada de las tres fases. Lo que viene después es el VPS.

> **Sobre el token del bot que me pasaste por chat:** quedó escrito en una
> conversación, así que conviene **revocarlo en @BotFather y generar uno nuevo**
> antes de la Fase 3. El nuevo va en `.env`, que no se sube al repo.

---

## 5.bis Las pantallas, de un vistazo

| Jugador | Administrador |
|---|---|
| **Jornadas** — las que hay, y jugar | **Jornadas** — las mismas, y *aquí se crea* una nueva |
| **Mis pollas** — lo que tiene en juego | **Usuarios** — buscar, editar, llenarle pollas |
| **Historial** — lo que jugó y cómo le fue | **Historial** — todas, con lo cobrado y quién ganó |
| **Mi clave** | **Administrar** — la salud del sistema |
| 🔔 **Campana** | 🔔 **Campana** |

Las dos las usa la misma web, y **en el teléfono funciona igual**: no hay una
app aparte ni hay que instalar nada, se entra por el navegador. La tabla, que
es lo único que no cabe en una pantalla estrecha, se desliza de lado en vez de
encogerse.

### La campana

Es distinta de Telegram y las dos hacen falta: Telegram le llega al admin al
teléfono aunque no entre; la campana vive dentro y es de cada quien.

**Al administrador** le avisa cuando alguien sella una polla (con lo que hay
que cobrarle y un enlace para confirmarlo), cuando alguien cancela y cuando a
alguien se le olvida la clave. **Al jugador**, cuando le confirman el pago
—*ya estás en la tabla*—, cuando se abre una jornada, cuando salen los
resultados y cuando gana.

### "Por confirmar", no "no pagado"

Casi siempre la plata ya la mandaron y lo que falta es que tú la veas. Poner
"NO PAGADO" al lado del nombre de alguien que acaba de transferir es acusarlo
de algo que no hizo. Por eso dice **Por confirmar**, en ámbar, y en la pantalla
de Pagos hay un bloque arriba con los que faltan y un botón de un clic:
**Confirmar que pagó**. Al confirmarlo, esa persona sube a la tabla y le llega
el aviso.

### El programa, con días de antelación y sin que nadie lo pida

El programa de un día llegaba **ese mismo día**, de madrugada. Para la polla no
sirve: hay que armarla, avisar, cobrar y confirmar antes de que largue la
primera.

Ahora el scraping trae **las tres cosas juntas** —qué hipódromos corren, a qué
hora larga cada carrera y qué caballos corren en ella— y las trae con días de
antelación. La jornada del sábado se deja lista el jueves.

**No hay ningún botón que pulsar.** El servidor mira solo, al arrancar y
después cada tres horas (`app/vigilante.py`). Cuando el administrador abre
*Jornadas* y escoge la fecha, las pistas ya están en la lista con su número de
carreras; crear la jornada es escoger una y ponerle el pozo, y nace **completa,
lista para abrir**.

Si quieres mirarlo con tus propios ojos sin esperar la siguiente ronda:

```bash
.venv\Scripts\python.exe herramientas	raer_programa.py
```

Deja un archivo por día en `datos/programa/`. El motor está en
`app/traer_programa.py`, que es el mismo que usa el servidor.

> **Por qué se cambió de fuente.** La anterior vivía detrás de un reto de «no
> soy un bot»: cada tanto había que marcar una casilla a mano. Eso no es un
> sistema, es un recordatorio, y el día que nadie se acuerda no hay polla. Y
> saltarse esa casilla no lo iba a hacer yo: es justamente una comprobación de
> que al otro lado hay una persona. La fuente de ahora es HTML público, sin
> reto y sin sesión, y se lee con una petición normal — por eso tampoco hace
> falta navegador, ni los 400-700 MB que se come uno.

**Lo que esto NO trae:** los retiros de última hora. Trae los que ya estaban
publicados cuando se leyó, que es la foto del día anterior. Un caballo se puede
retirar diez minutos antes de largar, y de eso se encarga el vigilante en vivo;
en la pantalla hay además **Revisar retirados**, que vuelve a mirar las dos
cosas cuando uno quiera.

### La salud del sistema

*Administrar* ya no es un cajón de cosas: es el panel de salud, como el de
StableTrackPro. Dice lo único que hace falta saber antes de abrir una jornada:

- **¿Hay programa?** cuántas carreras hay cargadas para hoy, mañana y pasado, y
  **cuántas ya tienen sus caballos** (sin caballos no hay jornada que armar).
- **Los scrapers**, por su último latido. Un daemon callado es un daemon
  muerto, aunque el proceso siga en la lista de tareas.
- **Las fuentes**: lo que StableTrackPro ve de TVG y TwinSpires.
- **El Burro**: servidor, Telegram, avisos sin salir, tamaño de la base.

---

## 6.bis Telegram

Probado contra tu bot: los mensajes llegan a los dos chats.

```bash
.venv\Scripts\python.exe herramientas\probar_telegram.py
```

Manda un mensaje de prueba al privado y otro al grupo, y si algo falla dice el
motivo que da Telegram.

### Qué se avisa y a quién

**Al privado del administrador** (lo que lleva datos de una persona):

| Cuándo | Qué lleva |
|---|---|
| Alguien sella una polla | nombre real, usuario, teléfono, país, cuánto cobrarle y qué jugó |
| Alguien cancela su polla | los mismos datos, el motivo y cuánto devolverle |
| Se cierra la jornada | a quién le falta pagar, con teléfono, y cuánto se cobró |

**Al grupo** (lo que puede leer cualquiera):

| Cuándo | Qué lleva |
|---|---|
| Se abre la jornada | hipódromo, monto, las 6 horas en hora de Venezuela y el cierre |
| Se cierra la jornada | la hoja sellada, **en PDF** |
| **Termina cada una de las 6** | la tabla al día y quién va arriba, **con el PDF** |
| Se calculan los resultados | quién ganó, cuánto se lleva, los empates y las canceladas, **con el PDF** |

Todos los PDF llevan en la cara **la fecha y la carrera que acaba de
terminar** ("Al terminar la 3ª carrera — Carrera 7 del programa"), y lo mismo
en el nombre del archivo (`polla_2026-10-17_GP_tras-3a.pdf`). En el teléfono de
cada uno se van a juntar seis archivos del mismo día: sin eso, no se sabe cuál
es cuál.

En el grupo **no va el teléfono de nadie, ni el nombre real, ni quién no pagó**.
Es la misma línea de la hoja, y la prueba de extremo a extremo lo comprueba.

### Tres cosas que no se tocan

1. **El aviso se guarda antes de mandarlo.** Si Telegram está caído, el texto
   queda en la tabla `avisos` con el motivo del fallo, y sale después con:

   ```bash
   .venv\Scripts\python.exe herramientas
eenviar_avisos.py
   ```

   En el VPS, eso va en una tarea programada cada 5 minutos.

2. **Telegram no puede tumbar nada.** Una polla no se deja de sellar porque un
   servidor tuvo un mal día. Los avisos salen *después* de responderle al
   jugador, y si fallan sólo se anota el fallo.

3. **El token no se escribe en ningún lado** salvo el `.env`, que no se sube.
   Hasta los mensajes de error pasan por un filtro que lo borra, porque
   Telegram devuelve la URL completa —con el token dentro— en algunos fallos
   de red.

> El `.env` de esta máquina ya quedó con tus credenciales. Recuerda que ese
> token estuvo escrito en el chat: si algún día quieres cambiarlo, lo revocas
> en @BotFather, pegas el nuevo en el `.env` y corres `reenviar_avisos.py`.

---

## 7. Cuánto va a pesar en el VPS

Lo que **medí** en esta máquina (Python 3.14, Windows), proceso de El Burro:

| | |
|---|---|
| Python pelado | 15 MB |
| El Burro arrancado (FastAPI + SQLAlchemy + SQLite) | **81 MB** |
| Después de armar 20 informes seguidos | 84 MB |
| Después de imprimir el PDF | **89 MB** (pico 89 MB) |
| Base de datos | 0,14 MB con una jornada y 5 pollas → ~**1 MB por cada 1.000 pollas** |
| CPU | ~0 salvo al calcular la jornada, que es cosa de milisegundos |

Lo que **no** medí con precisión: el navegador que imprime el PDF es un proceso
aparte que vive unos segundos; cuenta con unos **300-400 MB mientras imprime**.
No lo pude medir limpio porque tu Edge ya estaba abierto con 13 procesos. En el
VPS esto no aplica: allá imprime WeasyPrint, dentro del mismo proceso.

**Para El Burro solo** bastaría 1 vCPU y 1 GB (89 MB de uso real deja mucho
aire). Pero va a compartir VPS con
StableTrackPro, y ahí el que pesa es el otro: sus daemons abren Chrome y son
400-700 MB cada uno mientras lo tienen abierto. El Burro ya no abre ninguno.

**Recomendación para el VPS compartido: 4 vCPU y 8 GB de RAM, 80 GB de disco.**
Con 4 GB funcionaría, pero cuando los tres scrapers abran Chrome a la vez
—que pasa— el sistema empezaría a usar disco como memoria y las horas se
atrasarían, que es justo lo que no puede pasar en esto.

El Burro escucha en el **8010** y StableTrackPro en los suyos: no se pisan.
