# Los ganchos de git

Aquí vive el `pre-commit`, el que corre `verificar_dinero.py` y
`verificar_pantalla.py` antes de dejar guardar un cambio que toque el dinero.

## Por qué está aquí y no en `.git/hooks/`

Porque `.git/` **no se versiona**. El hook vivía sólo ahí, así que:

- en un clon nuevo no existe, y las verificaciones **no corren** sin que nadie
  se entere — se guarda cualquier cosa y parece que pasó los controles;
- si alguien lo mejora, la mejora se queda en su máquina;
- y si el disco se pierde, se pierde con él.

Para un sistema que mueve dinero, un control que existe en una sola máquina y
que nadie ve en el repositorio es casi lo mismo que no tenerlo.

## Cómo se enciende

Una vez por cada copia del repositorio:

    git config core.hooksPath .githooks

Con eso git busca los ganchos aquí en vez de en `.git/hooks/`, y se actualizan
solos al hacer `git pull` como cualquier otro archivo.

Para comprobar que quedó puesto:

    git config --get core.hooksPath

## Si alguna vez estorba

    git commit --no-verify

Pero conviene mirar primero qué está avisando: el 6 de septiembre de 2026 el
hook bloqueó un guardado y resultó que **el equivocado era él** — buscaba el
`.venv` relativo al directorio actual, y desde un worktree no lo encontraba y
caía a un Python del sistema sin librerías, inventándose dos fallos. Un
verificador que grita en falso se aprende a ignorar, y ése es el peor final
posible para un control.

## La copia vieja de `.git/hooks/pre-commit`

Sigue ahí, con el mismo contenido. **Ya no es la que manda** en la copia
principal: desde que `core.hooksPath` apunta aquí, git usa ésta.

Conviene borrarla, por dos motivos:

1. Quien la edite creyendo que arregla algo estará editando un archivo muerto.
2. Tener el mismo control en dos sitios es como no saber cuál corre.

    rm .git/hooks/pre-commit

Un matiz antes de borrarla: los **worktrees** (las copias de trabajo que se
crean aparte) traen su propia configuración apuntando a `.git/hooks`, así que
un commit hecho desde uno de ellos se quedaría sin verificar. Si se trabaja con
worktrees, o se les pone también `core.hooksPath .githooks`, o se deja en
`.git/hooks/pre-commit` un puente de dos líneas:

    #!/bin/sh
    exec "$(git rev-parse --show-toplevel)/.githooks/pre-commit" "$@"
