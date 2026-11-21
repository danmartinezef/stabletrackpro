#!/usr/bin/env bash
# ============================================================================
#  SUBE EL BURRO AL SERVIDOR, Y SI ALGO SALE MAL LO DEJA COMO ESTABA.
#
#  Se corre desde esta maquina, en Git Bash:
#      bash "herramientas/subir_al_vps.sh"
#
#  QUE HACE, EN ORDEN
#    1. Empaqueta el codigo de aqui (solo `app` y `herramientas`).
#    2. Lo sube al servidor.
#    3. ALLA: guarda una copia de lo que hay ahora -codigo y base de datos-
#       antes de tocar nada.
#    4. Pone el codigo nuevo y reinicia el servicio.
#    5. Comprueba que la pantalla de entrar conteste 200.
#    6. SI NO CONTESTA, devuelve el codigo viejo y reinicia otra vez. El sitio
#       vuelve a como estaba, y en la pantalla sale que paso.
#
#  QUE NO TOCA
#    La base de datos, la carpeta `datos`, el entorno de Python, Caddy, el
#    archivo `.env` ni nada de StableTrackPro. Solo copia archivos de
#    programa.
#
#  EL .env NO VIAJA, A PROPOSITO
#    Ahi viven las llaves -el token del bot- y las rutas, que en Windows y en
#    Linux no son las mismas: subir el de casa romperia el servidor. Pero SI
#    se avisa si alla no hay ninguno, porque sin el no hay Telegram y eso se
#    descubre tarde: el dia que termina una carrera y no llega el mensaje.
#
#  CUANTO SE CAE
#    Lo que tarda el reinicio: dos o tres segundos. En ese momento, quien
#    este mirando la pagina ve un error de Caddy; al recargar, entra.
# ============================================================================
set -u

LLAVE="${LLAVE:-C:\\Users\\valen05\\.ssh\\stabletrack_key.pem}"
SERVIDOR="${SERVIDOR:-azureuser@3.22.192.168}"   # AWS desde el 20 nov 2026 (antes Azure 20.55.34.81)
SITIO="${SITIO:-https://elburromajestic.com}"
DONDE="/opt/elburro"

aqui="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$aqui" || { echo "No encuentro la carpeta del proyecto."; exit 1; }

if [ ! -d app ] || [ ! -d herramientas ]; then
  echo "Esto no parece la carpeta de El Burro: no veo app/ ni herramientas/."
  exit 1
fi

echo
echo "  Subiendo El Burro a $SERVIDOR"
echo "  Desde: $aqui"
echo

# ── 1. Empaquetar ───────────────────────────────────────────────────────────
# Sin los __pycache__: son archivos que Python genera solos y que, si viajan,
# pueden quedar mas nuevos que el codigo y hacer creer que no cambio nada.
paquete="$(mktemp -t elburro-XXXXXX.tar.gz)"
tar --exclude='__pycache__' --exclude='*.pyc' -czf "$paquete" app herramientas requirements.txt || {
  echo "No pude empaquetar."; exit 1; }
echo "  Paquete listo ($(du -h "$paquete" | cut -f1))"

# ── 2. Subir ────────────────────────────────────────────────────────────────
scp -i "$LLAVE" -o ConnectTimeout=20 "$paquete" "$SERVIDOR:/tmp/elburro_nuevo.tar.gz" || {
  echo "No pude subir el paquete. ¿Esta bien la llave y la direccion?"; exit 1; }
rm -f "$paquete"
echo "  Subido"

# ── 3 a 6. Alla ─────────────────────────────────────────────────────────────
ssh -i "$LLAVE" -o ConnectTimeout=20 "$SERVIDOR" "SITIO='$SITIO' DONDE='$DONDE' bash -s" <<'ALLA'
set -u
sello="$(date +%Y%m%d_%H%M%S)"
respaldo="/opt/elburro_respaldos/$sello"

echo "  --- En el servidor ---"
sudo mkdir -p "$respaldo"

# LA COPIA DE SEGURIDAD VA PRIMERO. Si esto falla, no se toca nada mas: mejor
# no actualizar que actualizar sin red debajo.
sudo tar -czf "$respaldo/codigo.tar.gz" -C "$DONDE" app herramientas requirements.txt || {
  echo "  No pude guardar copia del codigo. No toco nada."; exit 1; }
# LA BASE SE COPIA CON SQLITE, NO CON cp. Lo ultimo que se guardo vive un
# rato en otro archivo (el -wal) antes de pasar a burro.db, y copiar solo
# burro.db lo deja fuera: el 1-nov todas las copias tenian la jornada del
# sabado a medias. El servidor no tiene el programa sqlite3, pero si Python,
# y la copia de SQLite junta las dos cosas.
sudo python3 -c 'import sqlite3, sys; s = sqlite3.connect(sys.argv[1]); d = sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
    "$DONDE/datos/burro.db" "$respaldo/burro.db" \
  || { sudo cp "$DONDE/datos/burro.db"* "$respaldo/" 2>/dev/null \
       && echo "  (aviso: copie la base a mano, con su -wal al lado)"; } \
  || echo "  (aviso: no pude copiar la base; sigo igual, el codigo no la toca)"
echo "  Copia guardada en $respaldo"

# ── Poner el codigo nuevo ──────────────────────────────────────────────────
sudo tar -xzf /tmp/elburro_nuevo.tar.gz -C "$DONDE" || {
  echo "  No pude descomprimir. No reinicio."; exit 1; }
sudo chown -R elburro:elburro "$DONDE/app" "$DONDE/herramientas" "$DONDE/requirements.txt"
# Fuera los compilados viejos: si queda uno de una version anterior al lado
# de un archivo nuevo, Python puede usar el viejo.
sudo find "$DONDE/app" "$DONDE/herramientas" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null
rm -f /tmp/elburro_nuevo.tar.gz
echo "  Codigo nuevo puesto"

# ¿Tiene sus llaves? Si no, el sitio funciona pero se queda mudo.
if [ ! -f "$DONDE/.env" ]; then
  echo
  echo "  OJO: en el servidor no hay archivo .env."
  echo "  El sitio va a funcionar, pero SIN TELEGRAM: no saldra ningun aviso"
  echo "  ni ningun PDF al grupo. Hay que crearlo con el token del bot."
  echo
fi

sudo systemctl restart elburro
sleep 4

# ── Comprobar que volvio ───────────────────────────────────────────────────
# SE MIRA /entrar, NO LA RAIZ.
# La raiz contesta 303 cuando no hay sesion, porque manda a la pantalla de
# entrar: eso es que esta VIVO, no que este roto. La primera version de esto
# exigia un 200 en la raiz y deshizo una actualizacion que estaba perfecta.
bien=0
for intento in 1 2 3 4 5 6; do
  codigo="$(curl -s -o /dev/null -w '%{http_code}' --max-time 12 "$SITIO/entrar" || echo 000)"
  if [ "$codigo" = "200" ]; then bien=1; break; fi
  echo "  todavia no ($codigo), espero..."
  sleep 4
done

if [ "$bien" = "1" ]; then
  echo
  echo "  LISTO. $SITIO/entrar contesta 200."
  systemctl is-active elburro >/dev/null && echo "  El servicio esta corriendo."
  exit 0
fi

# ── Se rompio: volver atras ────────────────────────────────────────────────
echo
echo "  NO VOLVIO A LEVANTAR. Devuelvo la version de antes."
sudo tar -xzf "$respaldo/codigo.tar.gz" -C "$DONDE"
sudo chown -R elburro:elburro "$DONDE/app" "$DONDE/herramientas"
sudo find "$DONDE/app" "$DONDE/herramientas" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null
sudo systemctl restart elburro
sleep 4
codigo="$(curl -s -o /dev/null -w '%{http_code}' --max-time 12 "$SITIO/entrar" || echo 000)"
echo "  Con la version de antes, el sitio contesta: $codigo"
echo
echo "  Lo que dijo el programa al fallar:"
sudo journalctl -u elburro -n 25 --no-pager | sed 's/^/     /'
exit 1
ALLA

salida=$?
echo
if [ "$salida" = "0" ]; then
  echo "  Actualizado."
else
  echo "  NO se actualizo. El sitio quedo con la version de antes."
fi
exit "$salida"
