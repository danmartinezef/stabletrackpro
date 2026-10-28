#!/usr/bin/env bash
# Monta StableTrack Pro en un VPS NUEVO a partir del paquete que deja
# llevar_servidor.py. Se corre EN EL VPS NUEVO, como root (o con sudo):
#
#     sudo bash montar_desde_mudanza.sh /root/mudanza.tgz
#
# Danny (28 oct 2026): "debes dejar esto listo para poder migrarlo a otro
# servidor de VPS sin tener que volver a conectar cable por cable".
#
# Que hace, en orden:
#   1. Instala lo del sistema: Python con venv, Xvfb (pantalla de mentira para
#      el Chrome de Stake), Google Chrome, sqlite3 y Caddy (el HTTPS).
#   2. Crea el usuario `stabletrack` y pone el programa en /home/stabletrack/st
#      con su base, su estado y el perfil de Chrome (la sesion de Stake).
#   3. Arma el entorno de Python con las MISMAS librerias del servidor viejo.
#   4. Instala los servicios con las rutas nuevas y los prende.
#   5. Pone el Caddyfile. El certificado HTTPS sale solo en cuanto el dominio
#      apunte a esta IP.
#
# No toca el DNS: eso se cambia a mano donde se compro el dominio (ver el
# final de llevar_servidor.py, que lo dice paso a paso).
set -euo pipefail

PAQUETE="${1:-/root/mudanza.tgz}"
USUARIO="stabletrack"
CASA="/home/$USUARIO"
VIEJA_CASA="/home/azureuser"

[ "$(id -u)" -eq 0 ] || { echo "Correlo como root: sudo bash $0 $PAQUETE"; exit 1; }
[ -f "$PAQUETE" ] || { echo "No encuentro el paquete $PAQUETE"; exit 1; }

echo ">>> 1/6 Lo del sistema"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-venv python3-pip xvfb sqlite3 curl ca-certificates \
                   debian-keyring debian-archive-keyring apt-transport-https gnupg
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

echo ">>> 2/6 El usuario y los archivos"
id "$USUARIO" >/dev/null 2>&1 || useradd -m -s /bin/bash "$USUARIO"
TMP=$(mktemp -d)
tar -xzf "$PAQUETE" -C "$TMP"
# Si ya habia algo montado, se guarda aparte en vez de pisarlo.
[ -d "$CASA/st" ] && mv "$CASA/st" "$CASA/st.antes_$(date +%Y%m%d_%H%M%S)"
mv "$TMP/st" "$CASA/st"
mkdir -p "$CASA/.stabletrackpro"
cp -a "$TMP/stabletrackpro/." "$CASA/.stabletrackpro/" 2>/dev/null || true
chown -R "$USUARIO:$USUARIO" "$CASA"

echo ">>> 3/6 El entorno de Python (las mismas librerias del viejo)"
sudo -u "$USUARIO" python3 -m venv "$CASA/venv"
sudo -u "$USUARIO" "$CASA/venv/bin/pip" install --upgrade pip
sudo -u "$USUARIO" "$CASA/venv/bin/pip" install -r "$TMP/requisitos.txt"

echo ">>> 4/6 Los servicios"
for f in "$TMP"/systemd/*; do
  n=$(basename "$f")
  # Las rutas y el usuario del viejo, cambiados por los nuevos.
  sed -e "s#$VIEJA_CASA#$CASA#g" -e "s#^User=azureuser#User=$USUARIO#" "$f" > "/etc/systemd/system/$n"
done
systemctl daemon-reload
for s in stabletrack st-resultados st-stake st-twinspires; do
  [ -f "/etc/systemd/system/$s.service" ] && systemctl enable --now "$s.service"
done
[ -f /etc/systemd/system/podar-respaldos.timer ] && systemctl enable --now podar-respaldos.timer

if [ -d "$TMP/elburro" ]; then
  echo ">>> 5/6 El Burro Majestic"
  id elburro >/dev/null 2>&1 || useradd -r -m -d /opt/elburro -s /usr/sbin/nologin elburro
  [ -d /opt/elburro ] && [ "$(ls -A /opt/elburro 2>/dev/null)" ] && mv /opt/elburro "/opt/elburro.antes_$(date +%Y%m%d_%H%M%S)"
  mv "$TMP/elburro" /opt/elburro
  rm -rf /opt/elburro/venv
  python3 -m venv /opt/elburro/venv
  [ -f /opt/elburro/requirements.txt ] && /opt/elburro/venv/bin/pip install -r /opt/elburro/requirements.txt
  [ -f "$TMP/elburro_requisitos.txt" ] && /opt/elburro/venv/bin/pip install -r "$TMP/elburro_requisitos.txt"
  chown -R elburro:elburro /opt/elburro
  [ -f /etc/systemd/system/elburro.service ] && systemctl daemon-reload && systemctl enable --now elburro.service
else
  echo ">>> 5/6 (sin El Burro en el paquete)"
fi

echo ">>> 6/6 El HTTPS"
cp "$TMP/Caddyfile" /etc/caddy/Caddyfile
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy 2>/dev/null || true
systemctl enable caddy && systemctl reload caddy || systemctl restart caddy

rm -rf "$TMP"
sleep 15
echo
echo "================ COMO QUEDO ================"
for s in stabletrack st-resultados st-stake st-twinspires caddy; do
  printf "  %-15s %s\n" "$s" "$(systemctl is-active $s.service 2>/dev/null || echo no)"
done
printf "  %-15s HTTP %s\n" "programa" "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8100/)"
echo
echo "Falta, a mano:"
echo "  1. Cambiar el DNS de stabletrackpro.com (y www, y elburromajestic.com) a la IP de este VPS."
echo "  2. Cuando el dominio apunte aca, Caddy saca el certificado solo (puede tardar unos minutos)."
echo "  3. Stake: si pide entrar o pasar Cloudflare, se hace una vez a mano (ver VPS/MONTAR_VPS.md)."
echo "  4. Apagar los servicios del VPS viejo para que no queden dos vigilando."
