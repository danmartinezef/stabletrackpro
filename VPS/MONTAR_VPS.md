# Montar el servidor móvil en el VPS

> ## MUDARSE A OTRO VPS (lo rápido)
>
> Danny (18 nov 2026): *"Quiero que esté de solo pasarlo y ya"*.
>
> **El VPS nuevo:** Ubuntu 24.04, **en Estados Unidos** (TVG, TwinSpires y NYRA
> se leen desde una IP de EE.UU.), 2 núcleos, **8 GB de RAM** (el Chrome de
> Stake usa hasta 3,5 GB) y 30 GB de disco. Entra una vez por SSH para tener su
> llave `.pem`.
>
> 1. **Montar** (con el viejo andando, no se corta nada):
>
>        python VPS\mudanza\llevar_servidor.py --nuevo root@IP-NUEVA --llave-nuevo C:\ruta\llave-nueva.pem
>
>    Deja el nuevo IDÉNTICO: mismo usuario `azureuser`, mismas carpetas y la
>    llave de siempre (`stabletrack_key.pem`). Prende solo los lectores y la
>    pantalla de Fuentes, para pasar ahí el Cloudflare de Stake si lo pide.
>    Escribe la IP nueva en `VPS\servidor.txt`.
> 2. **Pasar** (de noche, sin carreras vendiéndose):
>
>        python VPS\mudanza\llevar_servidor.py --final
>
>    Para el viejo, copia al nuevo la base y el estado de ese minuto, prende el
>    nuevo y deja el viejo apagado.
> 3. **DNS** (en IONOS, donde está el dominio): el registro A de
>    `stabletrackpro.com`, `www`, `stabletrackpro.store`, `www` y
>    `elburromajestic.com`, `www`, a la IP nueva. Las cajas y los teléfonos usan
>    el **dominio**: se van solos. El certificado HTTPS sale solo.
> 4. En `plan_vps.json` del nuevo, la fecha de vencimiento del plan nuevo (si no,
>    el vigilante avisa del plan viejo).
>
> Lo demás de este documento es cómo se montó la primera vez, a mano.

> ## OJO: este documento está escrito para Ubuntu, y el sistema NO está decidido
>
> Danny (18 sep 2026): *"¿Por qué en Linux? ¿El VPS no era en Windows?"*.
>
> Tiene razón en preguntarlo: **nadie lo decidió**. Escribí esta carpeta el 10 de
> agosto de 2026 dando por hecho Ubuntu, sin consultarlo, y la lista de cambios
> del final existe **entera** por esa suposición.
>
> **La recomendación hoy es Windows**, y no por comodidad: el programa es nativo
> de Windows, así que los scrapers correrían en la configuración exacta que ya
> está probada en la máquina de Danny —el mismo Chrome, el mismo
> `undetected-chromedriver`, Kasada pasándolo—. En Linux hay que montarle una
> pantalla virtual a Chrome y volver a averiguar si Kasada lo acepta. Y los dos
> candados que impiden que corran DOS lectores a la vez —la forma del problema
> que costó las IPs— ya existen en Windows y en Linux habría que rehacerlos.
>
> A cambio, Windows cuesta más (la licencia, como recargo mensual del proveedor)
> y trae una trampa conocida: Chrome necesita un escritorio activo, y al cerrar
> Escritorio Remoto la sesión se bloquea. Tiene solución, pero hay que saberlo.
>
> **Cuando se compre la máquina, reescribir esto para el sistema que sea.** Todo
> lo de abajo sigue valiendo si al final es Linux.

Todo esto se hace **una sola vez**. Después, el servidor arranca solo.

Lo que queda al final: los usuarios entran a `https://movil.tudominio.com` desde
el teléfono, todo cifrado, y el programa no se puede tocar de ninguna otra forma.

---

## Antes de empezar hacen falta dos cosas

1. Un **VPS con Ubuntu** (el más barato alcanza de sobra).
2. Un **dominio** apuntando a la dirección IP del VPS (un registro `A`). Puede
   ser un subdominio, por ejemplo `movil.tudominio.com`.

---

## 1. Crear el usuario del programa

No se corre nada como `root`: si algún día hubiera una falla, que no tenga
permiso para tocar el resto del servidor.

```bash
sudo adduser --system --group --home /opt/stabletrack stabletrack
```

## 2. Subir el programa

Desde tu computadora, con la carpeta del proyecto:

```bash
scp -r StableTrackPro.py mobile stabletrack.db root@LA-IP-DEL-VPS:/opt/stabletrack/
```

Y en el VPS:

```bash
sudo chown -R stabletrack:stabletrack /opt/stabletrack
```

## 3. Instalar lo que el programa necesita

```bash
sudo apt update && sudo apt install -y python3-venv
sudo -u stabletrack python3 -m venv /opt/stabletrack/.venv
sudo -u stabletrack /opt/stabletrack/.venv/bin/pip install fastapi uvicorn python-jose[cryptography]
```

## 4. Prender el servidor

```bash
sudo cp /opt/stabletrack/VPS/stabletrack-movil.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now stabletrack-movil
systemctl status stabletrack-movil
```

Tiene que decir **active (running)**.

## 5. Poner el HTTPS

```bash
sudo apt install -y caddy
sudo cp /opt/stabletrack/VPS/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile      # cambiar movil.tudominio.com por el tuyo
sudo systemctl restart caddy
```

Caddy consigue el certificado solo, en unos segundos. No hay que renovarlo nunca.

## 6. Cerrar todo lo demás

Que solo se pueda entrar por el candado (443) y por la consola (22):

```bash
sudo ufw allow 22
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
```

El puerto 8100 **no se abre**: el servidor solo escucha puertas adentro y nadie
de internet lo alcanza directo.

---

## Comprobar que quedó bien

```bash
curl -I https://movil.tudominio.com
```

Tiene que responder `200` y traer la línea `strict-transport-security`.

Y esto **NO** tiene que contestar (esa es la gracia):

```bash
curl --max-time 5 http://LA-IP-DEL-VPS:8100
```

---

## Cómo se maneja después

| Qué querés hacer | Comando |
|---|---|
| Ver si está prendido | `systemctl status stabletrack-movil` |
| Ver qué está pasando | `journalctl -u stabletrack-movil -f` |
| Reiniciarlo | `sudo systemctl restart stabletrack-movil` |
| Actualizar el programa | subir los archivos y reiniciarlo |

---

## Las dos claves del servidor

**La que firma las sesiones.** Si se pierde, todos tienen que volver a entrar —
nada más. Si querés fijarla vos, generala así y pegala en el archivo del
servicio:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

**La del Superadmin.** En una instalación nueva se sortea sola en el primer
intento de entrar, y queda anotada en un archivo dentro de la carpeta de datos:

```bash
sudo -u stabletrack cat /opt/stabletrack/.clave_inicial_superadmin.txt
```

Se entra con esa, se cambia desde *Mi cuenta*, y después se borra ese archivo.
Si subiste tu base de datos de siempre, esto no aplica: la clave es la tuya.

---

## Qué protege cada cosa

| Medida | De qué protege |
|---|---|
| HTTPS con Caddy | Que alguien en el WiFi lea las claves al vuelo |
| Servidor solo puertas adentro | Que se lo alcance sin cifrar por el 8100 |
| Cortafuegos | Que quede algún otro puerto abierto por descuido |
| Freno a los intentos | Que prueben claves hasta acertar |
| Sesión de 2 días donde hay dinero | Que un teléfono robado sirva mucho tiempo |
| Usuario aparte y `ProtectSystem` | Que una falla del programa alcance el resto |

---

## Después de montarlo: los dos pasos que no se ven

El VPS puede quedar andando y **todo parecer bien** aunque falten estos dos.
Nada falla, no sale ningún error — simplemente cada caja sigue trabajando por su
cuenta, lenta, como antes. Por eso van acá y no en una nota al pie.

### 1. Apuntar cada caja al servidor (esto es lo que la hace rápida)

En **cada computadora** donde corra el programa: entrar como Dueño →
**Configuración** → llenar:

| Campo | Qué va |
|---|---|
| Servidor central | `https://movil.tudominio.com` (tu dominio, el mismo del Caddyfile) |
| Clave del servidor | la que uses para que solo tus cajas puedan pedirle datos |

**Por qué importa.** Hoy cada caja le pregunta lo mismo a TVG y espera **4,6
segundos** al abrir. Con cinco cajas son cinco consultas idénticas. El servidor lo
resuelve **una sola vez** y contesta en **~84 ms**. Además desaparece que dos cajas
vean estados distintos en el mismo instante.

Si lo dejás vacío, esa caja le sigue preguntando directo a TVG. Funciona igual que
siempre — solo que lenta. Es a prueba de olvidos, pero no se avisa solo.

### 2. Abrir el receptor de Stake (solo si vas a leer Stake desde el VPS)

Stake no tiene API: el aviso de *"esta carrera cerró"* llega desde un Chrome con
Stake abierto, por la red interna del equipo. Mientras ese Chrome esté en la misma
máquina que el programa, **no hay que tocar nada**.

Con el VPS deja de ser así: el Chrome queda en el servidor y el programa en el
local. Entonces, como Superadmin → **Configuración** → *Receptor de Stake*:

1. **Generar una llave** (el botón la crea; no la inventes a mano).
2. Marcar *«Recibir el aviso de Stake desde otra máquina»*.
3. Guardar y **reiniciar** el programa.
4. Poner esa misma llave en el complemento del navegador.

**Sin llave no se abre**, por mucho que marques la casilla — y está bien que sea
así: quien conozca la dirección podría mandar *«carrera cerrada»* falsos y cerrar
carreras que no son suyas. Eso es dinero.

---

# Los colectores en el VPS (TVG, TwinSpires y Stake)

Todo lo de arriba monta la **app y el servidor del teléfono**. Los tres lectores
de fuentes son otra cosa y hasta hoy no estaban en este documento. Van aquí.

## Antes de nada: en qué país poner el VPS

**En Estados Unidos.** TVG y TwinSpires son sitios estadounidenses; desde fuera
responden peor o directamente no responden. Esa decisión se toma al comprar el
VPS y después no se cambia sin rehacerlo, así que es lo primero.

**Stake es al revés**: no abre desde varios países. Por eso su Chrome —y solo el
suyo— sale por un proxy aparte, que se configura en `stake_proxy.txt` (una línea,
por ejemplo `socks5://usuario:clave@ip:puerto`). El resto del VPS sigue saliendo
por la conexión de Estados Unidos. No hace falta una VPN en el servidor entero: se
mezclarían las dos cosas y se rompería TwinSpires para arreglar Stake.

## Qué hay que configurar *en* TwinSpires

**Nada.** No hay cuenta, ni clave, ni API que pedir: el lector abre la misma
página pública que abrirías tú y lee la lista de carreras. Lo que hay que
configurar es **el VPS**, para que TwinSpires lo trate como a un navegador normal.

Son tres cosas, y una de ellas es la que costó las IPs:

### 1. Chrome de verdad, con pantalla de mentira

TwinSpires está detrás de Kasada, que descarta a un navegador «sin cabeza» en
cuanto lo ve. El lector usa `undetected-chromedriver` y una ventana real fuera de
la pantalla. En un servidor sin monitor eso se resuelve con una pantalla virtual:

```bash
sudo apt update && sudo apt install -y xvfb fonts-liberation libnss3 libgbm1
# Chrome de Google, no Chromium: `undetected-chromedriver` se apoya en el
# Chrome real, y con Kasada de por medio no conviene cambiarlo por un parecido.
wget -q https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install -y ./google-chrome-stable_current_amd64.deb
```

(Si `apt` se queja de alguna librería de sonido, el nombre cambia entre versiones
de Ubuntu — `libasound2` o `libasound2t64`. Instalar la que exista; el navegador
no va a reproducir nada, pero no arranca sin ella.)

Y el servicio se arranca dentro de `xvfb-run`, que le inventa una pantalla:

```
ExecStart=/usr/bin/xvfb-run -a /opt/stabletrack/.venv/bin/python STScrap/daemon_twinspires.py
```

Correrlo con `--headless` a secas es lo que **no** hay que hacer, por más que
parezca lo natural en un servidor.

### 2. El ritmo, que ya está puesto y no hay que tocar

`INTERVALO = 1.0`: una consulta por segundo, que es lo que permite cerrar una
carrera casi al instante. Está medido como el mínimo seguro. Subirlo no hace el
sistema más prudente, lo hace más lento.

### 3. Lo que de verdad costó las IPs — y que no se repita

Lo dice el propio código, en `daemon_twinspires.py`:

> *Lo que costó dos IPs no fue «reintentar»: fue levantar un CHROME NUEVO cada
> dos minutos y machacar el sitio sin parar.*

O sea: **no fue usar el programa, fue una versión vieja que abría un navegador
nuevo una y otra vez.** Eso ya está arreglado — hoy, cuando TwinSpires bloquea, el
lector cierra Chrome y se aparta 2, 5, 15, 30 minutos y hasta una hora, y si la IP
cambia vuelve al instante. La IP del VPS es fija, así que en el servidor ese
"vuelve al instante" no va a saltar nunca: se sube la escalera y ya.

Lo que hay que vigilar en el VPS, entonces, es **que no quede más de un lector
corriendo**. En Windows eso lo garantiza un candado del sistema operativo que en
Linux no existe (ver la lista de abajo). Dos lectores a la vez son dos Chrome
pidiendo lo mismo, que es justo la forma del problema que costó las IPs.

## Stake: una vez hay que entrar a mano

Stake pide pasar un Cloudflare e iniciar sesión. Eso se hace **una sola vez** y
después la sesión queda guardada en el perfil del navegador; de ahí en adelante
entra solo y oculto.

En un servidor sin pantalla hace falta verlo esa primera vez. Lo más simple:

```bash
sudo apt install -y x11vnc
xvfb-run -a --server-args="-screen 0 1280x800x24" \
  /opt/stabletrack/.venv/bin/python STScrap/daemon_stake.py
# en otra terminal, para poder mirar esa pantalla:
x11vnc -display :99 -localhost -nopw
# y desde tu computadora:  ssh -L 5900:localhost:5900 root@LA-IP
```

Te conectas con cualquier visor VNC a `localhost:5900`, pasas el Cloudflare,
inicias sesión, y ya no hace falta repetirlo. **El túnel `ssh -L` importa**: sin
`-localhost` estarías abriendo tu sesión de Stake a todo internet.

## Las zonas horarias

```bash
sudo -u stabletrack /opt/stabletrack/.venv/bin/pip install tzdata
```

Sin esto el orquestador **no guarda ninguna carrera**. Es una línea y es el tipo
de fallo que no parece un fallo: el sistema arranca bien y la cartelera queda
vacía.

---

# Lo que hay que cambiar en el programa cuando exista el VPS

Esta es la lista para cuando Danny pase el acceso. Lo de arriba es configuración;
esto es código, y hay que tocarlo sí o sí.

## Lo que no existe en Linux

| Dónde | Qué usa hoy | Con qué hay que reemplazarlo |
|---|---|---|
| `daemon_twinspires.py` · `_adquirir_instancia_unica` | MUTEX del kernel de Windows | Un candado de archivo (`fcntl.flock`). **Sin esto corren dos lectores a la vez**, que es la forma del problema que costó las IPs |
| `daemon_stake.py` · `_adquirir_instancia_unica` | lo mismo | lo mismo |
| `daemon_stake.py` · `_chromedrivers_huerfanos` | PowerShell + `Win32_Process` | `pkill -f` sobre la ruta del perfil |
| `daemon_twinspires.py` · los PIDs de Chrome | PowerShell | igual |
| `daemon_stake.py` · `_mostrar_chrome` / `_ocultar_chrome` | `SW_RESTORE`, `SetForegroundWindow` | No aplica: en el VPS se mira por VNC. Que no reviente al no encontrarlas |
| `orquestador.py` · `_pid_existe` | `OpenProcess` de Windows | `os.kill(pid, 0)` — que en Linux **sí** es seguro (en Windows mata el proceso, por eso está así) |
| `mobile/server.py` · `_liberar_puerto` | `netstat -ano` + `taskkill` | `ss -lptn` + `kill`, o dejarlo en manos de systemd (que ya garantiza un solo proceso) |
| `StableTrackPro.py` · `os.startfile` | abrir el PDF al generarlo | No aplica en el servidor: la app de escritorio no corre ahí |

Ninguno de esos revienta en silencio: todos tienen un `try/except` que los deja
pasar. Pero «no revienta» no es «funciona» — los dos candados de instancia única,
si fallan, **dejan correr duplicados**, y eso es lo caro.

## Lo que hay que cambiar de sitio

- **`_enviar_ticket_central` está vacío.** Hoy devuelve `False` siempre: es un
  hueco a propósito, esperando la dirección del servidor. Cuando exista el VPS
  hay que escribir ahí el envío de verdad.
- **Los 392 tickets en cola están marcados `fallido`.** Pasaron de 5 intentos, y
  el reintento solo recoge los `pendiente`: tal como está, **el VPS se enciende y
  esos 392 se quedan donde están**. Hay que devolverlos a la cola.
- **La tarea programada de Windows pasa a ser `systemd`.** Hoy el vigilante
  (`servidor_movil.pyw`) lo lanza el inicio de sesión de Windows; en el VPS lo
  hace `stabletrack-movil.service` con `Restart=always`, que además lo levanta si
  se cae.
- **Cada caja apuntando al servidor** (Configuración → Servidor central), y el
  **receptor de Stake** con su llave. Los dos están explicados arriba y ninguno
  avisa si se olvida: el sistema sigue funcionando, solo que lento y cada caja por
  su cuenta.

## Antes de entregar, que no depende del VPS

- `EXIGIR_IMPRESORA` en `True` (hoy está en `False` para poder probar sin
  impresora; en `False` se pueden emitir tickets que nadie imprime).
- Decidir las tres pistas duplicadas: Mildura, Canterbury y Mountaineer.
- Conectar el Telegram de los dos Admin (`python conectar_telegram.py luisvg` y
  `valocho`): hoy no les llega nada.
