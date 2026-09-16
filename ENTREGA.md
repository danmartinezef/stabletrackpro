# StableTrack Pro — traspaso de contexto

Este archivo existe para que otra sesión de Claude pueda retomar el trabajo sin
releer meses de conversación. Léelo entero antes de tocar nada.

Escrito el 5 de septiembre de 2026.

---

## 1. Qué es esto

Un punto de venta de apuestas hípicas para locales físicos en Colombia. Dos
piezas:

- **`StableTrackPro.py`** — el programa de escritorio. Python + Tkinter, un solo
  archivo de ~33.000 líneas. Contiene los cuatro perfiles y toda la lógica de
  dinero. Base de datos SQLite (`stabletrack.db`).
- **`mobile/server.py`** + **`mobile/static/app.js`** — versión web para el
  teléfono (FastAPI). **Solo consulta y cobra: no crea ni edita nada.**

Los datos de carreras vienen de un proyecto hermano en
`C:\Users\valen05\Desktop\STScrap` (repo git aparte), que raspa TVG, TwinSpires,
Stake, USTA y Equibase.

### Los cuatro perfiles

| Perfil | Qué hace |
|---|---|
| **Cajero** | vende tickets, cobra, anula, cierra caja |
| **Dueño** | dueño del negocio: locales, cajeros, historial, configuración |
| **Admin** | vendedor con cartera de clientes; cobra su comisión |
| **Superadmin** | el dueño del sistema (Danny). Ve todo, cobra a todos |

### Con quién trabajas

**Danny** (`luisdanielsava02@gmail.com`). No es programador de oficio pero
entiende el sistema a fondo y **prueba a mano**: abre el programa, hace clic y
reporta lo que ve. Habla español de Colombia.

---

## 2. Cómo trabajar aquí (esto importa más que el código)

### Reglas que Danny puso y hay que respetar

1. **Reinicia el sistema después de cada cambio que necesite reinicio.** Él prueba
   a mano; si no reinicias, mira la versión vieja y reporta como fallo algo que ya
   arreglaste. Es la queja que más ha repetido.

2. **Verifica antes de entregar.** Hay dos verificadores y hay que correr los dos:
   ```
   .venv/Scripts/python.exe verificar_dinero.py
   .venv/Scripts/python.exe verificar_pantalla.py --rapido
   ```
   Han cazado varias regresiones mías. **Úsalos siempre con el Python del `.venv`**,
   no con el del sistema: el del sistema no tiene `tzdata` y da falsos fallos.

3. **No afirmes nada sin medirlo.** Danny detecta enseguida cuando algo suena a
   suposición, y con razón: varias veces he dicho "esto está arreglado" sin
   comprobarlo y estaba mal. Si no lo mediste, dilo.

4. **Los commits van en español**, explicando *qué pasaba* y *por qué*, con las
   palabras textuales de Danny cuando las hay. Mira los últimos commits: ese es el
   estándar.

5. **Los comentarios en el código explican el porqué**, no el qué. Cuando arregles
   algo, deja escrito qué estaba mal y por qué la solución es esa.

### Cómo arrancar el programa

```
Start-Process "C:\Users\valen05\Desktop\stabletrack\ABRIR StableTrack.bat"
Start-Process "C:\Users\valen05\Desktop\stabletrack\ABRIR StableTrack (segunda ventana).bat"
```

Son dos ventanas a propósito: hay un mutex de instancia única, y la segunda usa
`--segunda-ventana` para poder abrir dos perfiles a la vez en la misma máquina.
Danny no tiene un segundo computador.

### Logins (verificados contra la base)

| Perfil | Usuario | Clave | Local |
|---|---|---|---|
| Superadmin | `SUPERADMIN` | 1234 | — |
| Admin | `luisvg` · `valocho` | 1234 | — |
| Dueño | `DUEÑO` | 1234 | Grupo Majestic |
| Cajero | `CAJ001` (Valentina) · `CAJ002` (Daniela) | 1234 | W Play |
| Cajero | `CAJNORTE` (Mariana) | 1234 | **W Play Norte** |

**Ojo con Mariana:** en la base su `login` es `CAJ003` (lo que sale en el código
del ticket) pero su `usuario_login` es `CAJNORTE` (lo que se teclea para entrar).
Son campos distintos, no un error.

### Escribir parches

Los *heredoc* de bash fallan con texto en español acentuado. Escribe los scripts
de parcheo como archivo con la herramienta Write y luego ejecút