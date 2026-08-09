# Prueba manual — StableTrack Pro

Lista para revisar a mano. Marca cada casilla al confirmarla.
Lo que yo ya comprobé por código va anotado como *(verificado)* — igual conviene
que lo veas con tus ojos, porque yo compruebo que **funcione**, no que **se vea
bien** ni que **tenga sentido para quien lo usa**.

**Antes de empezar:** cierra el servidor móvil y vuelve a abrirlo, para que tome
los últimos cambios.

```bash
.venv/Scripts/python.exe mobile/server.py
```

**Credenciales de prueba** (todas con clave `1234`):

| Perfil | Usuario |
|---|---|
| Superadmin | `SUPERADMIN` |
| Admin | `adminuno` · `admindos` |
| Vendedor | `luisvg` · `vendedoruno` |
| Dueño | `DUEÑO` |
| Cajero | `CAJ001` |

---

## 1. SUPERADMIN — computadora

### Lista principal
- [ ] Las columnas están alineadas: encabezado y filas coinciden *(verificado)*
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
- [ ] Cajeros: crear, editar, bloquear
- [ ] Hipódromos permitidos: verde = permitido, gris = apagado
- [ ] Soporte: escribir a Marce y escalar a una persona

---

## 5. CAJERO — computadora  (`CAJ001`)

- [ ] Emitir un ticket sencillo y uno combinado
- [ ] Sale por la impresora térmica
- [ ] Cobrar, anular, reimprimir
- [ ] **CIERRE DE CAJA (PDF)**
- [ ] **IMPRIMIR CIERRE** ← lo nuevo. Revisa en el papel:
  - [ ] El nombre del negocio y el local
  - [ ] La hora exacta de emisión
  - [ ] **Todos** los estados con su conteo y su monto
  - [ ] «DEBE HABER EN CAJA» destacado
  - [ ] «Puede salir aún» si quedan premios sin cobrar
  - [ ] Renglones en blanco para Contado y Diferencia
  - [ ] Que **entre en el ancho del papel** sin cortarse ← esto solo se ve imprimiendo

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
- [ ] **Conectar tu Telegram** en Mi cuenta ← lo nuevo
- [ ] **NO** tiene cierre en PDF

### Dueño
- [ ] Historial con **rango de fechas**
- [ ] Cierre en PDF
- [ ] Conectar Telegram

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

---

## Cómo reportarme un fallo

Con esto me alcanza para encontrarlo sin adivinar:

1. **Perfil y versión** — «Admin, en el teléfono»
2. **Dónde** — «Cobranza, al tocar un vendedor»
3. **Qué esperabas y qué pasó** — «debía abrir su ficha, se quedó en blanco»
4. Una captura, si es algo que se ve

---

## Lo que YO ya comprobé por código

- Los 5 perfiles abren, y **206 botones de escritorio y 90 del móvil tienen su
  acción conectada** — ninguno suelto
- Paridad computadora ↔ teléfono: **0 huecos** sobre 59 botones
- El reparto de dinero cuadra en los dos niveles, sin un peso de diferencia
- El respaldo se puede **restaurar**: integridad ok y los mismos registros
- No queda ninguna definición duplicada en el archivo

Lo que **no** puedo comprobar yo y por eso está en tu lista: cómo se ve, si el
papel entra en la impresora, si los textos se entienden, y si el flujo tiene
sentido para quien lo va a usar todos los días.
