# Para el chat de StableTrackPro

Voy a montar en el mismo VPS un segundo sistema, aparte de StableTrackPro, y
necesito que me digas los **requisitos mínimos del servidor para tener los dos
corriendo a la vez, 24 horas al día**, sin que uno le quite recursos al otro.

Lo que sigue son las necesidades medidas del sistema nuevo. Súmalas a lo que
tú ya sabes que consume StableTrackPro y dame el mínimo conjunto: **vCPU, RAM,
disco y ancho de banda**, más lo que haga falta de sistema operativo y
configuración. Si crees que el mínimo deja poco margen, dime también el tamaño
que recomiendas y por qué.

---

## El sistema nuevo: "El Burro Majestic"

Es una web de pollas hípicas. No tiene nada que ver con StableTrackPro ni
comparte base de datos con él: son dos programas independientes que sólo
coinciden en la máquina.

**Qué es por dentro**

- Python 3.12+ con FastAPI, servido por uvicorn (un solo proceso).
- Base de datos SQLite, en un archivo.
- Las pantallas se arman en el servidor (Jinja2). No hay Node, ni build, ni
  servidor web aparte: uvicorn atiende directo.
- Escucha en el **puerto 8010**.
- Genera PDF con WeasyPrint, dentro del mismo proceso (en Linux no necesita
  navegador; necesita las librerías del sistema de Pango/Cairo).
- **No abre ningún navegador, nunca.** Esto es importante porque es la
  diferencia principal con StableTrackPro: el scraping del programa de
  carreras lo hace con peticiones HTTP normales contra HTML público, sin
  Chrome, sin Selenium y sin undetected-chromedriver.

**Qué hace y cada cuánto**

- Cada 3 horas lee el programa de carreras de los próximos 4 días: unas
  **60 peticiones HTTPS** a un solo sitio, que tardan 2–4 minutos en total y
  consumen muy poca CPU (es esperar red, no calcular).
- El resto del tiempo sólo atiende a la gente que entra por la web: en el peor
  momento, **15 o 20 personas a la vez** durante la media hora antes de que
  largue una carrera. Fuera de eso está prácticamente parado.
- Manda mensajes por la API de Telegram después de cada carrera, con un PDF
  adjunto.
- Calcular los resultados de una jornada es cosa de milisegundos.

**Lo que midió el sistema corriendo**

| | |
|---|---|
| RAM en reposo, proceso recién arrancado | **107 MB** |
| RAM trabajando (con gente entrando y el scraping andando) | ~120–140 MB |
| Picos al generar un PDF | +50–100 MB durante unos segundos |
| Código del programa | 0,8 MB |
| Entorno de Python con sus librerías | ~102 MB |
| Base de datos, hoy | 208 KB |
| Crecimiento de la base | ~1 MB por cada 1.000 jugadas |
| Programa de carreras leído (caché en disco, 4 días) | ~940 KB |
| CPU en reposo | prácticamente 0 |
| CPU al entrar alguien | un pico de ~0,2 s por login (cifrado de la clave,
  PBKDF2 con 260.000 vueltas) |

**Lo que necesita del servidor**

- Salida a internet por HTTPS hacia dos destinos: el sitio del programa de
  carreras y la API de Telegram.
- Entrada por el puerto 8010 (o detrás de un proxy inverso, si ya tienes uno
  montado para StableTrackPro: dímelo y lo pongo así).
- Que el proceso arranque solo al encender la máquina y se levante si se cae
  (systemd).
- Zona horaria del sistema en UTC; el programa convierte las horas él mismo.
- Respaldo del archivo de la base de datos.

**Lo que NO necesita**

- Ni navegador, ni Chrome, ni display virtual.
- Ni base de datos aparte (PostgreSQL, MySQL): SQLite basta y sobra para
  decenas de jugadas por fin de semana.
- Ni Redis, ni colas, ni nada externo.
- No tiene procesos vigilando en segundo plano todo el día como los daemons de
  StableTrackPro: sólo una tarea que se despierta cada 3 horas dentro del mismo
  proceso.

---

## Lo que te pido

Con esos números más lo que consume StableTrackPro —sus daemons, sus
navegadores abiertos, su base de datos y sus respaldos— dime:

1. **vCPU, RAM y disco mínimos** para tener los dos corriendo a la vez sin que
   el sistema empiece a usar disco como memoria.
2. Qué tamaño **recomiendas** por encima de ese mínimo, y cuánto margen deja.
3. Si hay algún choque entre los dos que yo no esté viendo: puertos, versiones
   de Python, librerías del sistema, horarios en que los dos se ponen a
   trabajar a la vez.
4. Qué conviene para el disco: cuánto va a crecer cada uno al año entre bases
   de datos, respaldos y archivos temporales.

Un dato que te sirve: el servidor donde están corriendo ahora los dos tiene
**7,8 GB de RAM**, y con StableTrackPro encendido más el navegador del usuario
va al 91% de uso. El Burro, de esos, se lleva 107 MB.
