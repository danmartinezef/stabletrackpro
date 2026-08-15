# Manejo del dinero — documento de referencia

> Entregado por Danny el 16 ago 2026. Es la especificación contra la que hay que
> auditar el programa. **No se aplica sin verificar antes**: Danny pidió
> explícitamente investigar si de verdad funciona así y compararlo con lo que hace
> el programa hoy, ANTES de tocar nada.

## Principio contable general

La banca registra sus ganancias y pérdidas reales.

- Apostador **PIERDE** → la banca se queda el dinero: registro **+monto**.
- Apostador **GANA** → la banca paga las **ganancias NETAS** (no devuelve el monto
  apostado, porque ese dinero nunca fue suyo): registro **−ganancia neta**.
- **REEMBOLSO** (scratch, cancelación) → ni ganancia ni pérdida: **$0 / "REEMBOLSADO"**.
- **PENDIENTE / ABIERTO / ANULADO** → no se registra nada.

## 1. Simples (Win, Place, Show)

| Caso | Registro |
|---|---|
| Ganador | −(ganancia neta + incentivos) |
| Perdedor | +monto apostado |
| Scratch | $0 / REEMBOLSADO |
| Carrera cancelada | $0 / REEMBOLSADO |
| Dead heat | Ganador. El premio se divide entre los empatados (según regla del hipódromo) o se paga completo. Registro −(ganancia neta) |

## 2. Exóticas de una carrera (Exacta, Trifecta, Superfecta, Quinella, Super High Five)

- **Ganador:** −(ganancia neta + incentivos). **Perdedor:** +monto.
- **Scratch de UN caballo:** se reembolsa **solo la combinación** que lo incluía.
  Las demás combinaciones del mismo ticket siguen vigentes.
- **Scratch de TODOS:** reembolso total.
- **No quedan suficientes caballos** (ej. Trifecta con menos de 4): cancelación y
  reembolso total de todos los tickets de ese tipo en esa carrera.
- **Dead heat:** todos los empatados cuentan como ganadores; se pagan TODAS las
  combinaciones ganadoras que incluyan a cualquiera.

## 3. Daily Double

- Ganador: −(neta + incentivos). Perdedor: +monto.
- **Scratch en la 1ª carrera (antes de que corra):** reembolso total.
- **Scratch en la 2ª (con la 1ª ya corrida):** NO hay reembolso. Si acertó la
  primera → **consolación** (parimutuel). Si no → perdedor.

## 4. Pick 3

- **Scratch antes de la 1ª:** reembolso total.
- **Scratch en 2ª o 3ª — jurisdicciones con consolación** (NY, FL, KY, CA):
  consolación si acierta las otras dos. **NO recibe favorito.**
- **Scratch en cualquiera — jurisdicciones con favorito** (TX, PA, AR, IL, Canadá):
  recibe el **favorito de post-time** y se resuelve con esa sustitución.

## 5. Pick 4, 5 y 6

- **Scratch en cualquier carrera:** NO hay reembolso. Se sustituye por el
  **favorito de post-time**. Si el ticket ya tenía al favorito y se retira otro,
  el favorito se **añade como selección extra** (no reemplaza al existente).

### Pick 6 — reglas de pago

- 80% del pool neto diario → premio mayor (6 aciertos).
- 20% → consolación (5 aciertos).
- Si nadie acierta los 6: **25%** se paga a los de más aciertos, **75% carryover**.
- El último día de reunión se paga todo el acumulado obligatoriamente.
- El carryover es un **pasivo** hasta que se pague.

## 6. Cancelación de carrera en multi-carrera

- **Antes de la 1ª:** reembolso total.
- **Después de empezada:**
  - Pick 3 → se paga por las carreras que sí corrieron.
  - Pick 4 → 1 o 2 canceladas: pago a los de más aciertos. 3 o más: reembolso total.
  - Pick 5 y 6 → más de 3 corridas: pago a los que acierten las corridas.
    3 o menos: reembolso total.

## 7. Cambio de superficie (turf → dirt) sin aviso

Se declara **"ALL WIN"**: todos los tickets reciben al ganador de esa carrera.

## 8. Dead heat en multi-carrera

Todos los empatados en 1º cuentan como ganadores en esa pata.

## 9. Cálculo de la consolación

**No es un parlay, es parimutuel:**

1. Se forma el pozo de consolación (ej. 20% del neto en Pick 6).
2. Se deduce el **takeout**.
3. El pozo neto se divide entre el total apostado en las combinaciones ganadoras
   de la consolación.
4. Se aplica **breakage** (redondeo a la baja).
5. Se multiplica por el monto apostado de cada ticket.

## 10. Incentivos y bonos del local

Se **suman** al monto negativo del pago. Neta $24.000 + incentivo $600 → −$24.600.

## 11. Tickets no reclamados

Al emitir el ticket ganador la banca ya asumió el pasivo (−ganancia neta). Al
expirar (normalmente 60 días) ese pasivo se convierte en ingreso. En el resumen
debe aparecer **"NO RECLAMADO"** con su monto.

## 12. Indicadores que debe mostrar el resumen

Emitidos · Anulados · Cobrados/pagados · Total apostado · Total pagado (−) ·
Total reembolsado · **EN CAJA = apostado − pagado − reembolsado** · Cobrados
(cantidad y monto) · Reembolsados · Pendientes · Por reembolsar · **No reclamado** ·
Perdedores (cantidad y monto +) · Abiertos · Anulados.
