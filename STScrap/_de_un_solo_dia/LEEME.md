# Guiones de un solo día

Aquí están los 71 guiones sueltos que quedaron de tres meses de depurar:
`check_*`, `test_*`, `fix_*`, `debug_*`, `reload_*`, `dump_*`…

**Ninguno forma parte del sistema.** Se comprobó antes de moverlos: no los llama
el programa, ni el servidor, ni los daemons, ni el orquestador, y no están
citados en ninguna documentación.

## Por qué se movieron aquí y no se borraron

Se borran solos con `git`, que guarda todo. Lo que había que quitar de en medio
era otra cosa: **21 de ellos ESCRIBEN en la base de datos** —`fix_tz_cd.py`,
`fix_duplicates.py`, `fix_hips_db.py`, `reload_harness.py`, `load_wo_today.py`…—
y estaban en la misma carpeta que el código que sí corre, con nombres que parecen
herramientas del sistema. Correr uno por equivocación no da error: cambia datos.

Ya pasó algo de esa familia el 16 de septiembre de 2026, cuando un reparador
escrito para una tarde cruzó doce combinaciones de exóticas al "arreglarlas".

## Si alguna vez hace falta uno

Casi todos esperan estar en su carpeta original —importan `scraper_otb`,
`orquestador` y compañía por el nombre—, así que desde aquí no arrancan. Para
usar uno: cópialo de vuelta a `STScrap/` o a `STScrap/stabletrack_scraper/`,
míralo entero antes de correrlo, y vuélvelo a sacar al terminar.

Y si uno resulta ser útil de verdad más de una vez, deja de ser de un solo día:
merece un nombre que diga lo que hace y una línea en la documentación.
