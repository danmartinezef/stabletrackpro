#!/usr/bin/env bash
# Le pone techo a los respaldos del servidor.
#
# POR QUE ESTO Y NO BORRAR HISTORIAL
# Danny (23 oct 2026) pregunto si el historial se borraba cada mes "para no
# llenar toda la memoria del VPS". Medido ese dia, el historial NO es lo que
# llena nada:
#
#     la base        30 MB  ·  33.349 carreras de cuatro meses  (~7,5 MB/mes)
#     el disco       24 GB libres de 29
#
# A ese ritmo un año son 90 MB. Borrar historial costaria no poder resolver un
# ticket viejo ni medir nada, a cambio de no ahorrar nada.
#
# Lo que SI crece sin freno son los respaldos: 14 MB al dia son 5 GB al año, y
# no habia ningun limite. Eso es lo que se poda aqui.
#
# QUE SE GUARDA
#   · los ultimos 30 dias, completos
#   · y ademas el primero de cada mes, para siempre (pesan 14 MB cada uno:
#     doce meses son 170 MB, que no es nada y permite volver a un mes concreto)
#
# Se corre solo cada dia por systemd (podar-respaldos.timer).

set -u
# Junto al script (en el servidor vive en ~/st/), no una ruta fija: asi sirve
# igual en otro VPS con otro usuario (ver VPS/mudanza).
DIR="${1:-$(cd "$(dirname "$0")" && pwd)/respaldos}"
DIAS=30

[ -d "$DIR" ] || { echo "No existe $DIR"; exit 0; }

guardados=0
borrados=0
for f in "$DIR"/*.gz; do
    [ -e "$f" ] || continue
    nombre="$(basename "$f")"
    # El primero de cada mes no se toca nunca.
    case "$nombre" in
        *-01.db.gz) guardados=$((guardados+1)); continue ;;
    esac
    # El resto, solo si es reciente.
    if [ -n "$(find "$f" -mtime +$DIAS -print -quit 2>/dev/null)" ]; then
        rm -f "$f" && borrados=$((borrados+1))
    else
        guardados=$((guardados+1))
    fi
done

total=$(ls -1 "$DIR"/*.gz 2>/dev/null | wc -l)
peso=$(du -sh "$DIR" 2>/dev/null | cut -f1)
echo "[PODA] quedan $total copias ($peso) · borradas $borrados · intactas $guardados"
