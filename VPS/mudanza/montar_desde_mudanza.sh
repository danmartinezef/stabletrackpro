#!/usr/bin/env bash
# Monta StableTrack Pro en un VPS NUEVO a partir del paquete que deja
# llevar_servidor.py. Se corre EN EL VPS NUEVO, como root (o con sudo):
#
#     sudo bash montar_desde_mudanza.sh /tmp/mudanza.tgz /tmp/llave_de_siempre.pub
#
# Danny (18 nov 2026): "Quiero que este de solo pasarlo y ya". Por eso el nuevo
# queda IDENTICO al viejo: el mismo usuario (azureuser), las mismas carpetas y
# la misma llave de Danny. Nada que cambie de ruta, nada que reconectar.
#
#   1. Lo del sistema: Python, Xvfb y Chrome (Stake), la pantalla de Fuentes
#      (x11vnc + noVNC), sqlite3 y Caddy (el HTTPS).
#   2. El usuario azureuser con sudo y la llave de siempre.
#   3. El programa con su base, su estado y el perfil de Chrome de Stake.
#   4. El entorno de Python con las MISMAS librerias del viejo.
#   5. Todos los servicios, prendidos.
#   6. El Burro, la pagina de la tienda y el Caddyfile.
set -euo pipefail

PAQUETE="${1:-/tmp/mudanza.tgz}"
LLAVE_PUB="${2:-}"
USUARIO="azureuser"
CASA="/home/$USUARIO"
SERVICIOS="stabletrack st-resultados st-stake st-twinspires st-nyra st-red-cierres st-vigilante st-pantalla st-pantalla-web vigilante-plan"

[ "$(id -u)" -eq 0 ] || { echo "Correlo como root: sudo bash $0 $PAQUETE"; exit 1; }
[ -f "$PAQUETE" ] || { echo "No encuentro el paquete $PAQUETE"; exit 1; }

echo ">>> 1/6 Lo del sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip python3-tk xvfb sqlite3 curl ca-certificates \
                   debian-keyring debian-archive-keyring apt-transport-https gnupg \
                   x11vnc novnc websockify python3-websockify
if ! command -v google-chrome-stable >/dev/null; then
  curl -fsSL -o /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
  apt-get install -y /tmp/chrome.deb
fi
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y && apt-get install -y caddy
fi
# La hora del sistema en UTC, igual que el viejo: el programa convierte a
# Colombia el solo (ahora_colombia).
timedatectl set-timezone UTC || true

echo ">>> 2/6 El usuario, con sudo y la llave de siempre"
id "$USUARIO" >/dev/null 2>&1 || useradd -m -s /bin/bash "$USUARIO"
echo "$USUARIO ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/90-$USUARIO
chmod 440 /etc/sudoers.d/90-$USUARIO
if [ -n "$LLAVE_PUB" ] && [ -f "$LLAVE_PUB" ]; then
  mkdir -p "$CASA/.ssh"
  touch "$CASA/.ssh/authorized_keys"
  grep -qxF "$(cat "$LLAVE_PUB")" "$CASA/.ssh/authorized_keys" || cat "$LLAVE_PUB" >> "$CASA/.ssh/authorized_keys"
  chmod 700 "$CASA/.ssh"; chmod 600 "$CASA/.ssh/authorized_keys"
fi

echo ">>> 3/6 Los archivos"
TMP=$(mktemp -d)
tar -xzf "$PAQUETE" -C "$TMP"
[ -d "$CASA/st" ] && mv "$CASA/st" "$CASA/st.antes_$(date +%Y%m%d_%H%M%S)"
mv "$TMP/st" "$CASA/st"
mkdir -p "$CASA/.stabletrackpro"
cp -a "$TMP/stabletrackpro/." "$CASA/.stabletrackpro/" 2>/dev/null || true
# El perfil de Chrome de Stake viaja con su candado de "en uso" del viejo: con
# el, Chrome creeria que ya hay otro abierto y no arrancaria.
rm -f "$CASA"/st/stabletrack_stake_chrome/Singleton* 2>/dev/null || true
chown -R "$USUARIO:$USUARIO" "$CASA"

echo ">>> 4/6 El entorno de Python (las mismas librerias del viejo)"
sudo -u "$USUARIO" python3 -m venv "$CASA/venv"
sudo -u "$USUARIO" "$CASA/venv/bin/pip" install --upgrade pip
sudo -u "$USUARIO" "$CASA/venv/bin/pip" install -r "$TMP/requisitos.txt"

echo ">>> 5/6 Los servicios"
cp "$TMP"/systemd/* /etc/systemd/system/
systemctl daemon-reload
# Todos quedan habilitados, pero AHORA solo se prenden los LECTORES y la
# pantalla de Fuentes (para pasar ahi el Cloudflare de Stake antes de
# cambiarse). El servidor, los resultados, el vigilante y El Burro se prenden
# en el paso final: con dos servidores prendidos a la vez, los dueños
# recibirian cada aviso dos veces.
for s in $SERVICIOS; do
  [ -f "/etc/systemd/system/$s.service" ] && systemctl enable "$s.service"
done
for s in st-stake st-twinspires st-nyra st-pantalla st-pantalla-web; do
  [ -f "/etc/systemd/system/$s.service" ] && systemctl start "$s.service"
done
[ -f /etc/systemd/system/podar-respaldos.timer ] && systemctl enable --now podar-respaldos.timer
# El guardian (avisa por Telegram si un programa del servidor se apaga), 21 nov 2026.
[ -f /etc/systemd/system/st-guardian.timer ] && systemctl enable --now st-guardian.timer
[ -f /etc/systemd/system/vigilante-plan.timer ] && systemctl enable vigilante-plan.timer

if [ -d "$TMP/elburro" ]; then
  echo "    El Burro Majestic"
  id elburro >/dev/null 2>&1 || useradd -r -m -d /opt/elburro -s /usr/sbin/nologin elburro
  [ -d /opt/elburro ] && [ "$(ls -A /opt/elburro 2>/dev/null)" ] && mv /opt/elburro "/opt/elburro.antes_$(date +%Y%m%d_%H%M%S)"
  mv "$TMP/elburro" /opt/elburro
  rm -rf /opt/elburro/venv
  python3 -m venv /opt/elburro/venv
  [ -f /opt/elburro/requirements.txt ] && /opt/elburro/venv/bin/pip install -r /opt/elburro/requirements.txt
  [ -f "$TMP/elburro_requisitos.txt" ] && /opt/elburro/venv/bin/pip install -r "$TMP/elburro_requisitos.txt"
  chown -R elburro:elburro /opt/elburro
  [ -f /etc/systemd/system/elburro.service ] && systemctl daemon-reload && systemctl enable elburro.service
fi

echo ">>> 6/6 La tienda y el HTTPS"
if [ -d "$TMP/store" ]; then
  mkdir -p /var/www && rm -rf /var/www/store && mv "$TMP/store" /var/www/store
fi
cp "$TMP/Caddyfile" /etc/caddy/Caddyfile
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy 2>/dev/null || true
systemctl enable caddy && (systemctl reload caddy || systemctl restart caddy)

rm -rf "$TMP"
sleep 15
echo
echo "================ COMO QUEDO ================"
for s in $SERVICIOS elburro caddy; do
  printf "  %-16s %s\n" "$s" "$(systemctl is-active $s.service 2>/dev/null || echo no)"
done
# El servidor no se prende hasta el paso final: se comprueba que ARRANCARIA
# (que esten todas las librerias y que el programa compile).
if sudo -u "$USUARIO" "$CASA/venv/bin/python" -c "import fastapi, uvicorn, websocket, undetected_chromedriver, requests" \
   && sudo -u "$USUARIO" "$CASA/venv/bin/python" -m py_compile "$CASA/st/StableTrackPro.py" "$CASA/st/mobile/server.py"; then
  echo "  programa         listo para arrancar en el paso final"
else
  echo "  programa         FALTA ALGO: no arrancaria"; exit 1
fi
