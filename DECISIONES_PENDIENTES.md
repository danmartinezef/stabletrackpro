# Decisiones tomadas

Anotado el 2026-08-09. Aplicado el 2026-08-10.

---

## 1. Se elimina el rol VENDEDOR — HECHO

Quedan cuatro: **Superadmin → Admin → Dueño → Cajero**.

La jerarquía pasa a ser de un solo nivel: el Superadmin tiene Admins, y los
Admins tienen clientes. Nadie más cuelga de nadie.

Lo que se quitó, además de la clase `VendedorApp`:

| Dónde | Qué |
|---|---|
| Computadora | La opción «🤝 Vendedor» del botón Agregar |
| Computadora | El botón «Mis vendedores» del Admin (ya no tiene equipo) |
| Computadora | «Equipo» del Superadmin pasa a llamarse «Admins», lista plana |
| Computadora | La columna VENDEDOR de la tabla de clientes |
| Computadora | «Convertir en Admin» y «Reasignar admin» |
| Computadora | La clase muerta `AdminApp` (162 líneas, no la abría nadie) |
| Teléfono | La pestaña «Equipo» del Admin |
| Teléfono | 5 pantallas del Vendedor + 7 funciones sueltas |
| Teléfono | Los cuadros «Vendedores», «Me deben mis vendedores» y «Pagos de mis vendedores por confirmar» |
| Servidor | 18 rutas `/api/vendedor/` + 6 de gestión de vendedores |

Dos cosas que estaban rotas y salieron a la luz al barrer:

1. **El cliente colgaba de un vendedor borrado.** Al eliminar las filas de los
   vendedores, los clientes conservaron el número: no aparecían en la cartera de
   ningún Admin y su comisión no se le sumaba a nadie. Se agregó una migración
   (`ESQUEMA_VERSION = 2`) que los suelta.
2. **«Directo del superadmin» no funcionaba.** Sacar a un cliente de su Admin
   contestaba "El cliente ya está con ese vendedor" y no movía nada — en las dos
   versiones. Se podía meter un cliente bajo un Admin pero no sacarlo.

---

## 2. El porcentaje cambia

**Antes:** 0,45% al cliente, y el reparto dependía de si el cliente era directo
del Admin (66,66% / 33,33%) o traído por un vendedor (50% / 50%).

**Ahora:**

1. Se le cobra **0,55%** al cliente.
2. De ese 0,55%: **66,66% para el Superadmin, 33,33% para el Admin**.
   Un solo reparto — al no haber vendedores, desaparece el tramo del 50%.
3. Los clientes **directos del Superadmin**: conserva el **100%**.

Ejemplo con $1.000.000 apostado (0,55% = $5.500):

| Tipo de cliente | Superadmin | Admin |
|---|---|---|
| De un Admin | $3.666 | $1.834 |
| Directo del Superadmin | $5.500 | — |

---

## 3. Lo que falta decidir

**El tramo del 15%.** Hoy existe un tope: pasados los 10 clientes directos (o 25
por vendedor), la parte del Superadmin baja al 15% "por los derechos del
programa". Con el Vendedor eliminado, el tope de 25 ya no aplica.

→ **¿Sigue existiendo el tope de 10 clientes directos por Admin, con 15%
   del 11 en adelante? ¿O el 66,66/33,33 vale para todos sin importar cuántos?**

**Qué pasa con los 12 clientes que hoy tienen vendedor.** Al desaparecer el rol
pasarían a ser directos de su Admin. Los de Luis Vega, que no tiene Admin,
quedarían directos del Superadmin. Confirmar que es lo que se quiere.

**El margen que hoy cobra el vendedor** (0,15% típico) desaparece: el cliente
pasa de pagar 0,60% a pagar 0,55%. Confirmar que es intencional y no que ese
margen deba heredarlo alguien.

---

## 4. Dónde se cambia

Los porcentajes viven en **un solo lugar** de `StableTrackPro.py`, justo para
esto:

```python
PCT_STABLETRACK_DEFAULT = 0.45     # → 0.55
LIMITE_CLIENTES_DIRECTOS = 10
LIMITE_CLIENTES_VENDEDOR = 25      # → desaparece
REPARTO_DIRECTO_TOPE   = 66.66
REPARTO_VENDEDOR_TOPE  = 50.00     # → desaparece
REPARTO_EXCEDENTE      = 15.00     # → ¿sigue?
```

Cambiar esas líneas recalcula todo el programa, las dos versiones.

**Ojo:** los clientes ya creados tienen su porcentaje guardado en la base. Hay
que migrarlos a 0,55%, no solo cambiar la constante.

---

## 5. Seguridad — HECHO el 2026-08-10

Lo que ya estaba bien: contraseñas con PBKDF2-SHA256 y sal, consultas
parametrizadas, alcance por rol verificado en el servidor, y la clave de firma
fuera del código.

Lo que se arregló ahora:

1. **Clave de fábrica del Superadmin, escrita en el código** (`super2026`).
   Era lo más grave y no estaba en la lista: cualquiera con una copia del
   programa sabía la clave de toda instalación nueva. Se quitó. Ahora la primera
   clave se sortea al azar y queda anotada en un archivo aparte, para leerla una
   vez y cambiarla. Igual con el Dueño del rescate de bases viejas.
2. **CORS abierto** → cerrado. La pantalla la sirve el mismo servidor, así que no
   hace falta permiso para nadie de afuera. Se puede abrir a dominios puntuales
   con `STABLETRACK_ORIGENES`.
3. **Sin límite de intentos** → 5 libres, después espera de 1, 5, 15 y 60
   minutos. Se cuenta por usuario **y** dirección, para que nadie pueda dejar
   afuera a otro fallando su login a propósito.
4. **Sesiones de 14 días** → Superadmin y Admin 2 días, Dueño 7.
5. **HTTPS** → carpeta `VPS/` con el Caddyfile, el servicio y el paso a paso.
   Detrás del proxy el servidor escucha solo en 127.0.0.1: desde internet no se
   lo alcanza sin cifrar.

También: comparación de claves en tiempo constante, cabeceras de seguridad
(nosniff, DENY, referrer, permisos, HSTS) y el proceso encerrado en el VPS.

Probado con 11 pruebas automáticas, más las auditorías de paridad y sincronía.

---

## 6. Mejora de estructura (no urgente)

128 rutas en el móvil, pero solo ~96 acciones distintas: **32 rutas repetidas**
entre ramas de rol (`/api/superadmin/cobranza` y `/api/admin/cobranza` hacen lo
mismo con distinto alcance).

Es la causa de fondo de que agregar una función se olvidara en un rol u otro.
Lo correcto: **una ruta por acción**, y que el servidor recorte según quién
entró — la pieza que hace falta (`clientes_visibles`) ya existe.

No bloquea nada hoy. Cuesta al agregar funciones, no al correr el programa.
