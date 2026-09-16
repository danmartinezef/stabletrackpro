# Cuánto tarda cada fuente en cerrar una carrera

Danny (15 sep 2026): *"no entiendo qué tan difícil puede ser simplemente ponerle
un timestamp a cuándo cada uno cambia de estado y así determinar la diferencia
de tiempo"*. Eso hace `medir_fuentes.py`: mira los tres archivos de estado cada
segundo **con un solo reloj** y anota el instante en que cada fuente da una
carrera por cerrada. No usa las horas que escriben las fuentes —ahí estaba el
error de la primera versión, que llegó a decir que TwinSpires se adelantaba 185
segundos a Stake, un disparate.

    python medir_fuentes.py          # Ctrl+C para el informe

Las carreras ya cerradas al arrancar no cuentan: sólo sirven las que cierran
**durante** la medición, porque de las otras no se sabe cuándo cerraron.

## Lo medido hasta hoy

**Tanda 1 — 15 sep, 22:31 a 22:54 (2 carreras)**

    TwinSpires frente a Stake    mediana +14.1 s    rango +8.1 a +20.2
    TVG        frente a Stake    mediana +848.9 s   (una sola carrera)

**Tanda 2 — 15 sep, 22:56 a 23:44 (7 carreras)**

    TwinSpires frente a Stake    mediana +29.9 s    rango +20.2 a +43.8   (6)
    TVG        frente a Stake    mediana +15.2 s    rango -17.4 a +18.2   (7)

## Qué se puede afirmar y qué no

**Sí:** Stake llega primero. En 8 de las 9 carreras fue la primera en verlo, y
la única vez que no (Caulfield Heath, TVG 17 s antes) fue por poco. Los ~14
segundos de TwinSpires que decía Danny quedan confirmados como orden de
magnitud: la tanda 1 dio exactamente +14.1 s.

**No:** no se puede decir "TwinSpires tarda 30 segundos" ni "TVG tarda 15".
Dos motivos, y los dos importan:

1. **Son nueve carreras.** Con esa cantidad, una carrera rara mueve la mediana
   entera. TVG pasó de +849 s en la tanda 1 a +15 s en la tanda 2 — eso no es
   que TVG mejorara, es que no hay datos suficientes.
2. **Ninguna es de las que importan.** A esa hora en Colombia sólo corren
   Australia y Nueva Zelanda: Balaklava, Matamata, Canterbury, Caulfield Heath,
   Doomben, Assiniboia. Las pistas de Estados Unidos —las del negocio— corren
   de día. Una fuente puede ir bien en unas y mal en otras.

Para tener un número de verdad hay que dejar la medición corriendo **una
jornada americana completa**, no un rato de madrugada.

## Esto no cambia el orden de las fuentes

El orden es **Stake → TwinSpires → tope de 2 minutos → TVG**, y lo decidió
Danny:

> *"usamos stake principalmente y twinspires sólo para los hipódromos que no
> están en stake y con la técnica del cierre automático a los 2 minutos. TVG es
> la última opción si todo llegase a fallar."*

Que en una madrugada TVG saliera más rápida que TwinSpires no lo toca. Una
fuente de cierre no se elige sólo por rapidez: se elige por **fiabilidad**, y
TVG es la que se cae, la que hay que abrir con VPN y la que dio +849 s en la
única carrera de la tanda 1. Llegar rápido seis veces y tardar catorce minutos
la séptima es peor que llegar siempre a los treinta segundos.
