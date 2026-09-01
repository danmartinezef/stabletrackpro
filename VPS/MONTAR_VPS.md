# Montar el servidor móvil en el VPS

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
