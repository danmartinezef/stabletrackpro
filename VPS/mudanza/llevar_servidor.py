#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Lleva StableTrack Pro COMPLETO de un VPS a otro. Se corre desde tu PC.

Danny (28 oct 2026): "Al final de todo debes dejar esto listo para poder
migrarlo a otro servidor de VPS sin tener que volver a conectar cable por cable
como hemos tenido que hacer ahora mismo".

    python VPS/mudanza/llevar_servidor.py --nuevo root@IP-NUEVA --llave-nuevo C:\\ruta\\llave.pem
    python VPS/mudanza/llevar_servidor.py --nuevo root@IP-NUEVA --llave-nuevo ... --sin-elburro

QUE HACE
  1. En el VPS VIEJO arma un paquete con todo lo que hace falta:
       - el programa, la base (copiada en caliente con la copia de sqlite, sin
         parar nada: queda entera aunque se este escribiendo), el estado de los
         lectores y el perfil de Chrome de Stake (su sesion);
       - ~/.stabletrackpro (la configuracion y las llaves del servidor);
       - los servicios de systemd, el Caddyfile y la lista exacta de librerias;
       - El Burro Majestic, salvo que se pida --sin-elburro.
     Deja fuera lo que no hace falta llevarse: las copias de respaldo viejas
     (se lleva solo la mas reciente), los .antes, las ANTES_*.db y los
     __pycache__.
  2. Lo baja a tu PC (queda en entregas/mudanza/, por si algo sale mal).
  3. Lo sube al VPS NUEVO junto con montar_desde_mudanza.sh y lo corre.
  4. Dice lo que falta hacer a mano: cambiar el DNS y apagar el viejo.

NO TOCA EL VIEJO salvo para armar el paquete en /tmp, que se borra al final. El
viejo sigue funcionando hasta que el DNS apunte al nuevo.
"""
import argparse
import os
import subprocess
import sys
import time

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.dirname(os.path.dirname(_AQUI))
LLAVE_VIEJO = r"C:\Users\valen05\.ssh\stabletrack_key.pem"
# El servidor de hoy sale de VPS/servidor.txt (una linea: usuario@IP), el mismo
# archivo que usan publicar_en_el_vps.py y traer_respaldo.ps1.
try:
    VIEJO = open(os.path.join(os.path.dirname(_AQUI), "servidor.txt"),
                 encoding="utf-8").read().strip() or "azureuser@20.55.34.81"
except Exception:
    VIEJO = "azureuser@20.55.34.81"


def correr(args, que):
    print(">>> " + que, flush=True)
    r = subprocess.run(args)
    if r.returncode != 0:
        print("\nNO SE PUDO: %s (codigo %d). No se siguio con nada mas." % (que, r.returncode))
        sys.exit(1)


def ssh(llave, destino, comando):
    return ["ssh", "-i", llave, "-o", "StrictHostKeyChecking=accept-new", destino, comando]


ARMAR = r'''
set -e
cd /home/azureuser
rm -rf /tmp/mudanza && mkdir -p /tmp/mudanza/systemd
# La base, entera aunque se este usando: la copia de sqlite (no un cp).
python3 - <<'PY'
import sqlite3
src = sqlite3.connect("/home/azureuser/st/stabletrack.db")
dst = sqlite3.connect("/tmp/mudanza/stabletrack.db")
src.backup(dst); dst.close(); src.close()
PY
tar -C /home/azureuser -cf /tmp/mudanza/st.tar \
    --exclude='st/respaldos' --exclude='*/__pycache__' --exclude='st/*.antes*' \
    --exclude='st/ANTES_*.db' --exclude='st/stabletrack.db' --exclude='st/stabletrack.db-*' \
    --exclude='st/mobile/actualizaciones/StableTrackPro-1.0*' st
mkdir -p /tmp/mudanza/pkg && tar -C /tmp/mudanza/pkg -xf /tmp/mudanza/st.tar && rm /tmp/mudanza/st.tar
mv /tmp/mudanza/stabletrack.db /tmp/mudanza/pkg/st/stabletrack.db
mkdir -p /tmp/mudanza/pkg/st/respaldos
ULT=$(ls -t /home/azureuser/st/respaldos/stabletrack_*.db.gz 2>/dev/null | head -1 || true)
[ -n "$ULT" ] && cp "$ULT" /tmp/mudanza/pkg/st/respaldos/
mkdir -p /tmp/mudanza/pkg/stabletrackpro && cp -a /home/azureuser/.stabletrackpro/. /tmp/mudanza/pkg/stabletrackpro/
/home/azureuser/venv/bin/pip freeze > /tmp/mudanza/pkg/requisitos.txt
mkdir -p /tmp/mudanza/pkg/systemd
for s in stabletrack st-resultados st-stake st-twinspires podar-respaldos; do
  for ext in service timer; do
    [ -f /etc/systemd/system/$s.$ext ] && cp /etc/systemd/system/$s.$ext /tmp/mudanza/pkg/systemd/
  done
done
cp /etc/caddy/Caddyfile /tmp/mudanza/pkg/Caddyfile
if [ "$CON_ELBURRO" = "1" ] && [ -d /opt/elburro ]; then
  sudo tar -C /opt -cf /tmp/mudanza/elburro.tar --exclude='elburro/venv' --exclude='*/__pycache__' elburro
  tar -C /tmp/mudanza/pkg -xf /tmp/mudanza/elburro.tar && rm /tmp/mudanza/elburro.tar
  sudo /opt/elburro/venv/bin/pip freeze > /tmp/mudanza/pkg/elburro_requisitos.txt 2>/dev/null || true
  cp /etc/systemd/system/elburro.service /tmp/mudanza/pkg/systemd/ 2>/dev/null || true
fi
tar -C /tmp/mudanza/pkg -czf /tmp/mudanza.tgz .
rm -rf /tmp/mudanza
ls -la /tmp/mudanza.tgz
'''


def main():
    ap = argparse.ArgumentParser(description="Lleva StableTrack Pro a otro VPS.")
    ap.add_argument("--nuevo", required=True, help="usuario@IP del VPS nuevo (root o con sudo)")
    ap.add_argument("--llave-nuevo", required=True, help="llave .pem del VPS nuevo")
    ap.add_argument("--viejo", default=VIEJO)
    ap.add_argument("--llave-viejo", default=LLAVE_VIEJO)
    ap.add_argument("--sin-elburro", action="store_true", help="no llevar El Burro Majestic")
    a = ap.parse_args()

    carpeta = os.path.join(_RAIZ, "entregas", "mudanza")
    os.makedirs(carpeta, exist_ok=True)
    local = os.path.join(carpeta, "mudanza_%s.tgz" % time.strftime("%Y%m%d_%H%M%S"))

    armar = os.path.join(carpeta, "armar_mudanza.sh")
    with open(armar, "w", encoding="utf-8", newline="\n") as f:
        f.write(ARMAR)
    correr(["scp", "-i", a.llave_viejo, armar, "%s:/tmp/armar_mudanza.sh" % a.viejo],
           "Subir el armador al VPS viejo")
    correr(ssh(a.llave_viejo, a.viejo, "CON_ELBURRO=%s bash /tmp/armar_mudanza.sh && "
               "rm -f /tmp/armar_mudanza.sh" % ("0" if a.sin_elburro else "1")),
           "Armar el paquete en el VPS viejo")
    correr(["scp", "-i", a.llave_viejo, "%s:/tmp/mudanza.tgz" % a.viejo, local],
           "Bajarlo a este PC (%s)" % local)
    correr(ssh(a.llave_viejo, a.viejo, "rm -f /tmp/mudanza.tgz"), "Borrar el paquete del viejo")
    correr(["scp", "-i", a.llave_nuevo, "-o", "StrictHostKeyChecking=accept-new", local,
            os.path.join(_AQUI, "montar_desde_mudanza.sh"), "%s:/tmp/" % a.nuevo],
           "Subirlo al VPS nuevo")
    correr(ssh(a.llave_nuevo, a.nuevo,
               "sudo bash /tmp/montar_desde_mudanza.sh /tmp/%s" % os.path.basename(local)),
           "Montarlo en el VPS nuevo")

    ip_nueva = a.nuevo.split("@")[-1]
    print("""
================================================================
  LISTO EN EL VPS NUEVO (%s). FALTA, A MANO:

  1. DNS: donde compraste el dominio, cambia el registro A de
     stabletrackpro.com y de www.stabletrackpro.com (y de
     elburromajestic.com si lo llevaste) a %s.
     Las cajas y los telefonos usan el DOMINIO, no la IP: en cuanto el DNS
     cambie, se van solos al servidor nuevo. No hay que tocar ninguna caja.

  2. Espera a que https://stabletrackpro.com abra (el certificado sale solo).

  3. Apaga el viejo para que no queden dos servidores vigilando y avisando:
       ssh %s "sudo systemctl disable --now stabletrack st-resultados st-stake st-twinspires"

  4. Cambia la IP en VPS/servidor.txt (la usan publicar_en_el_vps.py y
     traer_respaldo.ps1 para subir versiones y bajar respaldos).

  El paquete queda en %s por si hay que repetir.
================================================================
""" % (ip_nueva, ip_nueva, a.viejo, local))


if __name__ == "__main__":
    main()
