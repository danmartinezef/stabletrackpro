#!/usr/bin/env bash
# ABRE LA PAGINA DE FUENTES EN INTERNET.
#
# Danny (30 oct 2026): "hagamos lo que dijiste de un enlace... debe servir para
# arreglar todas las fuentes, no solo stake"  +  "el usuario y clave para entrar
# a arreglar ahi debe ser la misma de SUPERADMIN".
#
# NO PIDE NINGUNA CONTRASENA NUEVA. La puerta la guarda el propio programa con el
# usuario y la clave del Superadmin (ver /fuentes en mobile/server.py), asi que
# aqui no hay ninguna credencial que inventar. La primera version de este script
# si pedia una contrasena aparte; se quito al cambiarlo por la del Superadmin.
#
# QUE ABRE:
#     https://stabletrackpro.com/fuentes            el estado de todas
#     https://stabletrackpro.com/fuentes/pantalla/  la pantalla del servidor
#
# LA PANTALLA VA CON forward_auth. Un WebSocket -el del VNC- no pasa por el
# codigo de Python, asi que Caddy tiene que preguntar ANTES si quien llama ya
# entro: le pregunta a /fuentes/autorizado, que contesta 200 o 401. Sin eso la
# direccion de la pantalla seria publica, y detras de ella esta la sesion de las
# fuentes.
#
# El VNC y su puente siguen escuchando SOLO en 127.0.0.1: desde internet no se
# llega a ellos, se llega por aqui.
#
# Se corre en el servidor:   bash ~/st/VPS/abrir_pagina_fuentes.sh
set -euo pipefail

CADDYFILE=/etc/caddy/Caddyfile

BLOQUE=$(cat <<'BLOQ'

	# -- La pagina de Fuentes (ver VPS/abrir_pagina_fuentes.sh) --------------
	# El estado de todas las fuentes, y la pantalla del servidor para la que
	# necesite que una persona pase una verificacion o entre.
	#
	# Entra con el usuario y la clave del SUPERADMIN: eso lo comprueba el
	# programa. La pantalla va con forward_auth porque su WebSocket no pasa
	# por el programa, asi que Caddy pregunta antes si ya entro.
	# EL WEBSOCKET DE LA PANTALLA VA AL PROGRAMA, y va PRIMERO porque es la
	# ruta mas concreta. Medido el 30 oct 2026: con forward_auth delante, el
	# puente recibia la peticion SIN las cabeceras del upgrade y contestaba
	# "404 File not found" en vez de abrir el WebSocket. El programa lo
	# atiende el mismo y comprueba la cookie del Superadmin; de ahi habla con
	# el VNC por TCP.
	handle /fuentes/pantalla/websockify {
		reverse_proxy 127.0.0.1:8100
	}
	# Los ARCHIVOS de noVNC si salen del puente. Son javascript publico, pero
	# igual se pide haber entrado: no hay motivo para servirlos a cualquiera.
	handle_path /fuentes/pantalla/* {
		forward_auth 127.0.0.1:8100 {
			uri /fuentes/autorizado
			copy_headers Cookie
		}
		reverse_proxy 127.0.0.1:6080
	}
	handle /fuentes* {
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
echo "LISTO:  https://stabletrackpro.com/fuentes"
echo "        entra con tu usuario y clave de SUPERADMIN"
