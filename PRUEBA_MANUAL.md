# Prueba manual — StableTrack Pro

Lista para revisar a mano. Marca cada casilla al confirmarla.
Lo que yo ya comprobé por código va anotado como *(verificado)* — igual conviene
que lo veas con tus ojos, porque yo compruebo que **funcione**, no que **se vea
bien** ni que **tenga sentido para quien lo usa**.

Si algo está roto y ya lo sé, va marcado **⛔ ROTO** dentro del perfil donde te lo
vas a encontrar, nunca en una lista aparte al final: cuando estás probando un
perfil concreto, una lista al final no te sirve de nada.

**Ahora mismo no queda ningún ⛔**: los dos que había —el orquestador y no poder
crear cajeros en el segundo local— están arreglados y comprobados. Lo único que
no hace falta que reportes es el hueco a la derecha de los botones (Superadmin),
que es conocido y no se va a arreglar.

## Antes de empezar

**1. Reinicia el servidor móvil** para que tome los últimos cambios:

```bash
.venv/Scripts/python.exe mobile/server.py
```

**2. Con ese servidor arriba, el orquestador ya está corriendo.** Lo saqué del
Cajero —abrir una caja tenía que ser instantáneo— y lo puse en `mobile/server.py`,
que arranca su hilo cada 20 minutos. **No hace falta ningún VPS**: corre en esta
computadora con el comando de arriba *(verificado en el log real:
`Orquestador: jornada actualizada`)*.

El VPS, el día que lo tengas, será solo **dónde vive ese mismo proceso** — se
sube con `scp` según `VPS/MONTAR_VPS.md` y no cambia nada de esto.

> Si cierras el servidor mientras el orquestador está a media vuelta, verás en
> `mobile/movil_api.log` un `Orquestador fallo: codigo 143` (o parecido). **No es
> un fallo**: es el proceso hijo muriendo con su padre. No me lo reportes.

**Credenciales de prueba** — comprobadas una por una entrando de verdad, no
copiadas de la versión anterior de esta lista:

| Perfil | Usuario | Clave | Local |
|---|---|---|---|
| Superadmin | `SUPERADMIN` | la tuya | — |
| Admin | `luisvg` (Luis Vega) | `1234` | — |
| Admin | `valocho` (Valentina Ochoa) | `1234` | — |
| Dueño | `DUEÑO` | `1234` | Grupo Majestic |
| Cajero | `CAJ001` (Valentina) · `CAJ002` (Daniela) | `1234` | W Play |
| Cajero | `CAJNORTE` (Mariana) | `1234` | **W Play Norte** |

> **No hay perfil Vendedor.** Las dos únicas cuentas que existen aparte del dueño
> son `luisvg` y `valocho`, y las dos están como **admin**: `autenticar_vendedor`
> las rechaza. En la base no hay ni una fila de tipo vendedor. La versión anterior
> de esta lista traía `adminuno`, `admindos` y `vendedoruno`, que **no existen**.
>
> La clave del Superadmin no la pongo porque no pude leerla, y se sortea al azar
> en la primera instalación. Usa la tuya.

`CAJNORTE` (Mariana) lo creé para que puedas probar cajeros en **dos locales a la
vez**, que antes no se podía: W Play Norte no tenía ninguno, y resultó que era
**imposible** crearle uno. Ese fallo ya está arreglado (ver el perfil Dueño), y
Mariana está creada con la función de verdad del programa, no a mano.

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
- [ ] La columna **ADMIN** muestra el de cada cliente, **con apellido**
- [ ] El 0,45% aparece **una sola vez arriba**, no en cada fila
- [ ] El scroll es delgado y del mismo estilo que el resto del programa
- [ ] Los períodos Hoy / Ayer / Semana / Mes / Total cambian los números

### Cliente
- [ ] **Agregar**: pide todos los datos, incluido el **día de cobro**
- [ ] **No** pide porcentaje ni número de locales
- [ ] **Info**: muestra los 12 datos y los locales **contados**, no escritos
- [ ] **Editar**: guarda y **NO borra el día de cobro** ni el margen del admin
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
- [ ] Agregar Admin (el botón de Vendedor sigue ahí; hoy no se usa ninguno)
- [ ] Al tocar un admin: sus clientes, lo que le deben, lo que debe entregar
- [ ] Editar sus datos
- [ ] **Convertir en Admin** y **Reasignar admin**
- [ ] Eliminar (pide clave)

### Resto
- [ ] **Cobranza**: confirmar un pago que reportó un admin
- [ ] **Avisos**: aprobar y rechazar una solicitud
- [ ] **Soporte**: responder y «dar por resuelta»
- [ ] **Salud**: estado de TVG, TwinSpires, Stake y el daemon

---

## 2. ADMIN — computadora  (`luisvg` o `valocho`)

Igual que el Superadmin **pero acotado**. Lo importante es lo que **NO** debe poder:

- [ ] Solo ve **sus** clientes *(hoy hay UN cliente, Grupo Majestic, y ningún
      vendedor; el «4 y 2» que decía antes esta lista ya no es cierto)*
- [ ] **NO** aparece el botón **Transferir** *(verificado)*
- [ ] **NO** puede crear Admins
- [ ] **NO** puede convertir un vendedor en Admin ni reasignarlo
- [ ] Sí puede: crear clientes, editar, cobrar, inhabilitar
- [ ] Reportar su pago al Superadmin y que quede **pendiente** hasta que confirmes
- [ ] Sus columnas también alinean *(verificado: es la misma pantalla que la del
      Superadmin, con una columna menos)*

---

## 3. DUEÑO — computadora  (`DUEÑO`)

- [ ] **Abre rápido**: los botones aparecen enseguida *(verificado: 1,77 s → 0,69 s)*
- [ ] Al pulsar algo **no se queda pegado**
- [ ] **Configuración**: la tarjeta de impresora **tiene contenido**, no está vacía
- [ ] Un solo botón de guardar para toda la página
- [ ] «Imprimir una prueba» saca papel
- [ ] Historial: filtros por período **y por rango de fechas** (Desde / Hasta)
- [ ] Cierres: descargar el PDF
- [ ] Hipódromos permitidos: verde = permitido, gris = apagado
- [ ] Soporte: escribir a Marce y escalar a una persona

### Cajeros — aquí estaba el fallo gordo (arreglado el 2 sep)

- [ ] Crear, editar y bloquear un cajero **en W Play** (el local que ya tiene)

- [ ] **Crear un cajero en el SEGUNDO local (W Play Norte).** Hasta hoy era
      **imposible** y el botón no hacía nada visible: por eso W Play Norte llevaba
      meses sin ninguno. *(verificado: se crean dos seguidos sin problema)*

      Al crearlo **te pide el «usuario de acceso» y lo eliges tú**. Es lo que el
      cajero teclea para entrar y no puede repetirse. El número que sale impreso
      en el ticket se asigna solo.

- [ ] Prueba a poner un usuario **que ya exista**: debe negarse y **decir por qué**
      *(verificado: «El usuario de acceso «CAJNORTE» ya lo usa otro cajero.»)*.
      Antes ponía «¿usuario de acceso repetido?» adivinando, y cuando la causa era
      otra te enseñaba una razón falsa
- [ ] Comprobar que **Mariana aparece** en la lista de cajeros, bajo W Play Norte
- [ ] Editarle el nombre y la comisión, y que **no le toque nada a Valentina ni a
      Daniela** (son del otro local)
      *(verificado: cambiarle la clave a una no toca la de la otra, y borrar una
      no se lleva a ninguna más)*

---

## 4. CAJERO — computadora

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
> Requiere que **`mobile/server.py` esté corriendo** (paso 1). No requiere VPS.
> El ciclo es de 20 minutos: si acabas de arrancarlo, dale ese margen.

- [ ] Un ticket cuya carrera ya tiene resultado **se resuelve solo**, sin que nadie
      abra el Cajero
- [ ] Un ticket que nazca sin carrera enlazada **se enlaza solo** en menos de 20
      minutos, sin que haya que acordarse de nada
- [ ] Y al revés: **abrir una caja es instantáneo**, porque ya no arrastra el
      orquestador en el arranque

---

## 5. TELÉFONO — los mismos 3 perfiles

La regla: **todo lo que hay en la computadora debe estar en el teléfono**, salvo
los topes de pool y el perfil Cajero. Son Superadmin, Admin y Dueño: el perfil
Vendedor ya no existe.

### Superadmin y Admin
- [ ] El Admin tiene **9 pestañas** *(verificado)*
- [ ] Períodos en el Resumen
- [ ] Botón de reportar pago **en el Resumen**, que pregunta **primero quién pagó** *(verificado)*
- [ ] Al tocar un admin **se abre otra pantalla**, no una tarjeta encima
- [ ] Si tocas varios, **no se apilan**
- [ ] Editar cliente y admin
- [ ] Agregar local desde la ficha del cliente
- [ ] Cierre en PDF
- [ ] El Admin **no** ve Transferir ni crear Admin
- [ ] **Conectar tu Telegram** en Mi cuenta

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

## 6. El dinero — lo más importante

- [ ] Un admin se queda su parte y entrega la tuya *(verificado)*
- [ ] *(El reparto del vendedor —cobra el total y entrega el 0,45%— sigue en el
      código pero **no se puede probar**: no hay ninguna cuenta de vendedor.
      Si alguna vez creas una, esta línea vuelve.)*
- [ ] Tus clientes directos: **te queda el 100%**
- [ ] Al reportar un pago, la deuda baja en **todas** las pantallas
- [ ] El porcentaje **no se puede editar en ningún lado** *(verificado)*
- [ ] Confirmar el pago de un admin baja lo que debe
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

## 7. Telegram

- [ ] El chat de soporte de un cliente llega **solo a su encargado**
- [ ] La solicitud de borrar un ticket, igual
- [ ] Un admin recibe avisos **solo de sus clientes**
- [ ] El aviso de cobro llega **el día anterior**, con el monto y a quién
  *(esto tarda un día en verse — el vigilante corre desde las 9 a.m.)*

---

## 8. Respaldo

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
2. **Dónde** — «Cobranza, al tocar un admin»
3. **Qué esperabas y qué pasó** — «debía abrir su ficha, se quedó en blanco»
4. Una captura, si es algo que se ve

Lo único que no hace falta reportar es el hueco a la derecha de los botones del
Superadmin, y el `Orquestador fallo: codigo 143` al cerrar el servidor. Todo lo
demás sí: ahora mismo no hay ningún ⛔ pendiente.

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
