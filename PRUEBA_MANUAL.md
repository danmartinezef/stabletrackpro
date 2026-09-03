# Prueba manual — StableTrack Pro

Lista para revisar a mano. Marca cada casilla al confirmarla.
Lo que yo ya comprobé por código va anotado como *(verificado)* — igual conviene
que lo veas con tus ojos, porque yo compruebo que **funcione**, no que **se vea
bien** ni que **tenga sentido para quien lo usa**.

Lo que está **roto y ya lo sé** va marcado como **⛔ ROTO** dentro del perfil
donde te lo vas a encontrar, no en una lista aparte. Si algo dice ⛔ y falla, no
hace falta que me lo reportes: ya está anotado. Repórtame lo demás.

## Antes de empezar

**1. Reinicia el servidor móvil** para que tome los últimos cambios:

```bash
.venv/Scripts/python.exe mobile/server.py
```

**2. ⛔ El orquestador no está en el VPS.** Lo saqué del Cajero (abrir caja tenía
que ser instantáneo) y lo puse en `mobile/server.py`, pero **eso está solo en esta
computadora**. No hay remoto en git: el código sube a mano, según tu propio
`VPS/MONTAR_VPS.md`:

```bash
scp -r StableTrackPro.py mobile stabletrack.db root@LA-IP-DEL-VPS:/opt/stabletrack/
```

Hasta que lo subas y reinicies el servicio, **la reparación automática de tickets
huérfanos cada 20 minutos no corre en ninguna parte** — ni en el Cajero (se la
quité) ni en el VPS (no ha llegado). Las pruebas de resolución automática de la
sección 5 no van a pasar hasta entonces.

**Credenciales de prueba** (todas con clave `1234`):

| Perfil | Usuario | Local |
|---|---|---|
| Superadmin | `SUPERADMIN` | — |
| Admin | `adminuno` · `admindos` | — |
| Vendedor | `luisvg` · `vendedoruno` | — |
| Dueño | `DUEÑO` | Grupo Majestic |
| Cajero | `CAJ001` (Valentina) · `CAJ002` (Daniela) | W Play |
| Cajero | `CAJNORTE` (Mariana) | **W Play Norte** |

`CAJNORTE` lo creé para que puedas probar cajeros en **dos locales a la vez**, que
antes no se podía: W Play Norte no tenía ninguno. Su caja es la **8111**.

---

## 1. SUPERADMIN — computadora

### Lista principal
- [ ] Las columnas están alineadas: encabezado y filas coinciden
      *(verificado: 0 de 8 desalineadas, medido a 1366 y a 1600 px)*
- [ ] **Sobra espacio a la derecha de los botones de acciones.** Es conocido y
      **no se va a arreglar**: no me lo reportes. Para quitarlo hay que ensanchar
      esa columna a 427 px, y entonces la fila deja de caber en una pantalla de
      1366. Está medido y escrito en el código. Prefiero alineado y con hueco.
- [ ] Ningún texto sale cortado a la mitad; los largos terminan en «…»
- [ ] Se ve el vendedor de cada cliente, **con apellido**
- [ ] El 0,45% aparece **una sola vez arriba**, no en cada fila
- [ ] El scroll es delgado y del mismo estilo que el resto del programa
- [ ] Los períodos Hoy / Ayer / Semana / Mes / Total cambian los números

### Cliente
- [ ] **Agregar**: pide todos los datos, incluido el **día de cobro**
- [ ] **No** pide porcentaje ni número de locales
- [ ] **Info**: muestra los 12 datos y los locales **contados**, no escritos
- [ ] **Editar**: guarda y **NO borra el día de cobro** ni el margen del vendedor
- [ ] **Pago**: baja la deuda al instante
- [ ] **Transferir**: los tres destinos y dice cómo quedó *(verificado)*
- [ ] **Código**: uno por local
- [ ] **Tickets**, **Inhabilitar**, **Eliminar** (pide clave)

### Tickets
- [ ] No queda ningún ticket **sin resolver** *(verificado: 0 de 280)*
- [ ] Verás **106 tickets sin carrera enlazada**. Es normal y no es un fallo:
      son viejos, todos tienen resultado (93 perdedores, 12 vencidos, 1 ganador)
      y se resolvieron por otra vía antes de que existiera el enlace

### Equipo
- [ ] Agregar Vendedor **y** Admin
- [ ] Al tocar un vendedor: sus clientes, lo que le deben, lo que debe entregar
- [ ] Editar sus datos
- [ ] **Convertir en Admin** y **Reasignar admin**
- [ ] Eliminar (pide clave)

### Resto
- [ ] **Cobranza**: confirmar un pago que reportó un vendedor
- [ ] **Avisos**: aprobar y rechazar una solicitud
- [ ] **Soporte**: responder y «dar por resuelta»
- [ ] **Salud**: estado de TVG, TwinSpires, Stake y el daemon

---

## 2. ADMIN — computadora  (`adminuno`)

Igual que el Superadmin **pero acotado**. Lo importante es lo que **NO** debe poder:

- [ ] Solo ve **sus** clientes y **sus** vendedores *(verificado: 4 y 2)*
- [ ] **NO** aparece el botón **Transferir** *(verificado)*
- [ ] **NO** puede crear Admins
- [ ] **NO** puede convertir un vendedor en Admin ni reasignarlo
- [ ] Sí puede: crear vendedores y clientes, editar, cobrar, inhabilitar
- [ ] Reportar su pago al Superadmin y que quede **pendiente** hasta que confirmes
- [ ] Sus columnas también alinean *(verificado: es la misma pantalla que la del
      Superadmin, con una columna menos)*

---

## 3. VENDEDOR — computadora  (`luisvg`)

- [ ] Escribe **su ganancia**, no el total; debajo muestra cuánto paga el cliente
- [ ] Al escribir `0,15` el cliente queda en **0,60%** *(verificado)*
- [ ] Editar un cliente **no** le borra su propio margen
- [ ] Crear cliente con todos los datos y el día de cobro
- [ ] Crear un local a un cliente suyo
- [ ] Reportar su pago a StableTrack
- [ ] **NO** ve clientes de otros vendedores
- [ ] **NO** puede generar códigos de activación ni eliminar tickets

---

## 4. DUEÑO — computadora  (`DUEÑO`)

- [ ] **Abre rápido**: los botones aparecen enseguida *(verificado: 1,77 s → 0,69 s)*
- [ ] Al pulsar algo **no se queda pegado**
- [ ] **Configuración**: la tarjeta de impresora **tiene contenido**, no está vacía
- [ ] Un solo botón de guardar para toda la página
- [ ] «Imprimir una prueba» saca papel
- [ ] Historial: filtros por período **y por rango de fechas** (Desde / Hasta)
- [ ] Cierres: descargar el PDF
- [ ] Hipódromos permitidos: verde = permitido, gris = apagado
- [ ] Soporte: escribir a Marce y escalar a una persona

### Cajeros — aquí está el fallo gordo

- [ ] Crear, editar y bloquear un cajero **en W Play** (el local que ya tiene)

- [ ] **⛔ ROTO — crear un cajero en el SEGUNDO local (W Play Norte).**
      Hoy es **imposible**, y no avisa: el botón no hace nada visible.
      Por eso W Play Norte estaba sin cajeros y tuve que meter a Mariana a mano.

      La causa: los cajeros se numeran **por local** (a propósito, porque así los
      llamas tú — el primero de cada local es CAJ001), pero la tabla tiene la
      clave primaria en `(cliente_id, login)`, o sea **por cliente**. El CAJ001
      del segundo local choca con el del primero:
      `UNIQUE constraint failed: cajeros.cliente_id, cajeros.login`.
      Y `crear_cajero` se traga la excepción y devuelve `None` sin dar motivo.

      **No lo arreglé todavía y quiero tu visto bueno**, porque el arreglo bueno
      —que el login pueda repetirse entre locales— toca **8 consultas** que dan
      por hecho que `(cliente_id, login)` es único, y entre ellas están *cambiar
      la clave*, *activar/desactivar* y **borrar**. Mal hecho, cambiarle la clave
      a un CAJ001 se la cambiaría a los dos, y borrar uno borraría dos. Eso se
      hace con calma y con pruebas, no la víspera de una prueba manual.

- [ ] Comprobar que **Mariana aparece** en la lista de cajeros, bajo W Play Norte
- [ ] Editarle el nombre y la comisión, y que **no le toque nada a Valentina ni a
      Daniela** (son del otro local)

---

## 5. CAJERO — computadora

### Con `CAJ001` (Valentina — W Play)
- [ ] Emitir un ticket sencillo y uno combinado
- [ ] Sale por la impresora térmica
- [ ] Cobrar, anular, reimprimir
- [ ] **CIERRE DE CAJA (PDF)**
- [ ] **IMPRIMIR CIERRE** ← revisa en el papel:
  - [ ] El nombre del negocio y el local
  - [ ] La hora exacta de emisión
  - [ ] **Todos** los estados con su conteo y su monto
  - [ ] «DEBE HABER EN CAJA» destacado
  - [ ] «Puede salir aún» si quedan premios sin cobrar
  - [ ] Renglones en blanco para Contado y Diferencia
  - [ ] Que **entre en el ancho del papel** sin cortarse ← esto solo se ve imprimiendo

### Con `CAJNORTE` (Mariana — W Play Norte) ← lo que antes no se podía probar
- [ ] **Abre rápido.** Le quité el orquestador al arranque justamente por esto:
      antes cargaba lentísimo, y al cliente real eso no le puede pasar
- [ ] Entra con `CAJNORTE` / `1234` *(verificado: entra, y la clave mala se rechaza)*
- [ ] En el ticket impreso sale **W Play Norte** y la caja **8111**, no W Play
- [ ] Su **cierre de caja incluye solo sus tickets**, no los de Valentina ni Daniela
- [ ] Abrir las dos cajas **a la vez** (Valentina y Mariana) y que ninguna vea los
      tickets de la otra
- [ ] El Dueño ve los dos locales por separado en Historial y en Cierres

### Resolución automática de tickets
> Estas dos **no van a pasar hasta que subas el servidor al VPS** (ver «Antes de
> empezar»). Si fallan y todavía no lo subiste, es por eso y no es un fallo nuevo.

- [ ] Un ticket cuya carrera ya tiene resultado **se resuelve solo**, sin que nadie
      abra el Cajero
- [ ] Un ticket que nazca sin carrera enlazada **se enlaza solo** en menos de 20
      minutos, sin que haya que acordarse de nada

---

## 6. TELÉFONO — los mismos 4 perfiles

La regla: **todo lo que hay en la computadora debe estar en el teléfono**, salvo
los topes de pool y el perfil Cajero.

### Superadmin y Admin
- [ ] El Admin tiene **9 pestañas** *(verificado)*
- [ ] Períodos en el Resumen
- [ ] Botón de reportar pago **en el Resumen**, que pregunta **primero quién pagó** *(verificado)*
- [ ] Al tocar un vendedor **se abre otra pantalla**, no una tarjeta encima
- [ ] Si tocas varios, **no se apilan**
- [ ] Editar cliente, vendedor y admin
- [ ] Agregar local desde la ficha del cliente
- [ ] Cierre en PDF
- [ ] El Admin **no** ve Transferir ni crear Admin

### Vendedor
- [ ] Escribe su ganancia y ve el total calculado
- [ ] **Conectar tu Telegram** en Mi cuenta
- [ ] **NO** tiene cierre en PDF

### Dueño
- [ ] Historial con **rango de fechas**
- [ ] Cierre en PDF
- [ ] Conectar Telegram
- [ ] Los **dos locales** aparecen y se pueden mirar por separado

### En todos
- [ ] Ningún «liquidación»: siempre dice **pagos**
- [ ] Ningún texto en argentino
- [ ] Los porcentajes con dos decimales, nunca `0.1499999`

---

## 7. El dinero — lo más importante

- [ ] Un vendedor cobra el total y **solo entrega el 0,45%** *(verificado)*
- [ ] Un admin se queda su parte y entrega la tuya *(verificado)*
- [ ] Tus clientes directos: **te queda el 100%**
- [ ] Al reportar un pago, la deuda baja en **todas** las pantallas
- [ ] El porcentaje **no se puede editar en ningún lado** *(verificado)*
- [ ] Confirmar el pago de un vendedor baja lo que debe
- [ ] La deuda de W Play más la de W Play Norte **da exactamente** la del cliente
      *(verificado por código; ahora que los dos locales tienen cajero se puede
      ver con tickets de verdad)*

### Suspender una carrera en UN solo local ← ahora sí se puede probar
- [ ] Suspender una carrera **solo en W Play**: se reembolsan los tickets de
      Valentina y **NO se tocan** los de Mariana en W Play Norte
- [ ] Esa decisión **sobrevive a cerrar y abrir** el programa
      *(se guarda en `suspendidas_locales.json`; si ese archivo se pierde, las
      suspensiones se olvidan **en silencio** y esos tickets se resolverían como
      normales — por eso ese archivo no se borra ni se saca de git)*

---

## 8. Telegram

- [ ] El chat de soporte de un cliente llega **solo a su encargado**
- [ ] La solicitud de borrar un ticket, igual
- [ ] Un vendedor recibe avisos **solo de sus clientes**
- [ ] El aviso de cobro llega **el día anterior**, con el monto y a quién
  *(esto tarda un día en verse — el vigilante corre desde las 9 a.m.)*

---

## 9. Respaldo

- [ ] Existe la carpeta `respaldos/` con el archivo del día
- [ ] Pesa unos 3 MB *(verificado: la base de 7,1 MB queda en 3,2)*
- [ ] **Espacio en disco**: te quedaste en 7 MB libres, y eso **rompe el programa**
      (SQLite no puede escribir). Vacié la carpeta temporal —2,5 GB de basura— y
      ahora hay 8 GB. `Descargas` (34,9 GB) y `AppData` (25,1 GB) siguen ahí:
      eso es tuyo y no lo toco

---

## Cómo reportarme un fallo

Con esto me alcanza para encontrarlo sin adivinar:

1. **Perfil y versión** — «Admin, en el teléfono»
2. **Dónde** — «Cobranza, al tocar un vendedor»
3. **Qué esperabas y qué pasó** — «debía abrir su ficha, se quedó en blanco»
4. Una captura, si es algo que se ve

No hace falta que reportes nada marcado **⛔** ni el hueco de la derecha: ya están
anotados arriba.

---

## Lo que YO ya comprobé por código

- Los 5 perfiles abren, y **206 botones de escritorio y 90 del móvil tienen su
  acción conectada** — ninguno suelto
- Paridad computadora ↔ teléfono: **0 huecos** sobre 59 botones
- El reparto de dinero cuadra en los dos niveles, sin un peso de diferencia
- El respaldo se puede **restaurar**: integridad ok y los mismos registros
- No queda ninguna definición duplicada en el archivo
- Columnas alineadas: **0 de 8 desalineadas** a 1366 y a 1600 px
- Tickets: **0 sin resolver** de 280
- `CAJNORTE` entra con `1234`, y la clave incorrecta se rechaza

### Y esto es lo que NO estaba comprobando, que es de donde salen los fallos

Los tres fallos de estos días —el orquestador colgado del Cajero, las columnas
corridas, y que no se pueda crear un cajero en el segundo local— **los encontraste
tú usando el programa, no yo leyendo el código**. El patrón es siempre el mismo:
mis repasos son de lectura, y estos fallos solo existen cuando algo se **ejecuta**
o se **mide**. Leyendo, los tres parecían correctos.

El de los cajeros salió hoy porque **intenté crear uno de verdad** en vez de mirar
la función. Esa es la diferencia entera.

Lo que sigue sin poder comprobar yo, y por eso está en tu lista: cómo se ve, si el
papel entra en la impresora, si los textos se entienden, y si el flujo tiene
sentido para quien lo va a usar todos los días.
