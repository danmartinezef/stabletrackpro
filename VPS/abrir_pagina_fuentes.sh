#!/usr/bin/env bash
# ABRE LA PAGINA DE FUENTES EN INTERNET, CON TU CONTRASEÑA.
#
# Danny (30 oct 2026): "hagamos lo que dijiste de un enlace... debe servir para
# arreglar todas las fuentes, no solo stake".
#
# Esto es lo ULTIMO que falta, y lo corres TU porque pide una contraseña y esa la
# eliges tu: yo no debo inventarla ni verla. El script la pide, la convierte en
# un hash (ni Caddy guarda la contraseña en claro) y abre la ruta.
#
# QUE ABRE, exactamente:
#     https://stabletrackpro.com/fuentes            el estado de todas
#     https://stabletrackpro.com/fuentes/pantalla/  la pantalla del servidor
# Las dos piden usuario y contraseña ANTES de llegar al programa.
#
# QUE NO ABRE: el VNC y el puente siguen escuchando solo en 127.0.0.1. A ellos no
# se llega desde internet; se llega por aqui, y aqui hay contraseña. Sin eso,
# esto seria la sesion de las fuentes abierta a cualquiera.
#
# Se corre EN EL SERVIDOR:
#     bash ~/st/VPS/abrir_pagina_fuentes.sh
# Para cambiar la contraseña despues, se vuelve a correr.
set -euo pipefail

CADDYFILE=/etc/caddy/Caddyfile
USUARIO="${1:-danny}"

echo "=== Pagina de Fuentes ==="
echo
echo "Usuario: $USUARIO    (para otro:  bash $0 otro_usuario)"
echo
echo "Ahora escribe la contraseña que quieras para esa pagina."
echo "No se ve al escribirla y no queda guardada en ningun sitio en claro."
echo

HASH="$(caddy hash-password)"
if [ -z "$HASH" ]; then
  echo "FALLO: no se genero el hash. No se toco nada."
  exit 1
fi

BLOQUE=$(cat <<BLOQ

	# -- La pagina de Fuentes (ver VPS/abrir_pagina_fuentes.sh) --------------
	# El estado de todas las fuentes, y la pantalla del servidor para la que
	# necesite que una persona pase una verificacion o entre. Con contrasena:
	# detras de esto esta la sesion de las fuentes.
	handle_path /fuentes/pantalla/* {
		basic_auth {
			$USUARIO $HASH
		}
		reverse_proxy 127.0.0.1:6080
	}
	handle /fuentes* {
		basic_auth {
			$USUARIO $HASH
		}
		reverse_proxy 127.0.0.1:8100
	}
BLOQ
)

sudo cp "$CADDYFILE" "$CADDYFILE.antes-fuentes-$(date +%Y%m%d_%H%M)"
echo "Respaldo del Caddyfile hecho."

sudo /home/azureuser/venv/bin/python - "$CADDYFILE" "$BLOQUE" <<'PY'
import io, sys
ruta, bloque = sys.argv[1], sys.argv[2]
s = io.open(ruta, encoding="utf-8").read()
marca = "# -- La pagina de Fuentes"
if marca in s:
    ini = s.index(marca)
    fin = s.index("\n\t}", s.index("handle /fuentes*", ini)) + len("\n\t}")
    s = s[:ini].rstrip("\n\t ") + s[fin:]
    print("   (se quito el bloque anterior)")
ancla = "\treverse_proxy 127.0.0.1:8100"
i = s.index(ancla) + len(ancla)
s = s[:i] + "\n" + bloque + s[i:]
io.open(ruta, "w", encoding="utf-8").write(s)
print("   bloque puesto en el Caddyfile")
PY

echo "Comprobando que el Caddyfile sea valido..."
if ! sudo caddy validate --config "$CADDYFILE" >/dev/null 2>&1; then
  echo "FALLO: el Caddyfile quedo mal. Se vuelve al de antes y no se cambia nada."
  sudo cp "$(ls -t $CADDYFILE.antes-fuentes-* | head -1)" "$CADDYFILE"
  exit 1
fi
sudo systemctl reload caddy
echo
echo "LISTO. Entra desde cualquier navegador, incluido el telefono:"
echo
echo "    https://stabletrackpro.com/fuentes"
echo
echo "Te va a pedir el usuario ($USUARIO) y la contrasena que acabas de poner."
