#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Lleva StableTrack Pro COMPLETO de un VPS a otro. Se corre desde tu PC.

Danny (28 oct 2026): "Al final de todo debes dejar esto listo para poder
migrarlo a otro servidor de VPS sin tener que volver a conectar cable por cable
como hemos tenido que hacer ahora mismo".
Danny (18 nov 2026): "Quiero que este de solo pasarlo y ya".

SON DOS PASOS, para no perder ni un ticket:

  1) MONTAR (con el viejo andando, sin cortar nada):
       python VPS/mudanza/llevar_servidor.py --nuevo root@IP-NUEVA --llave-nuevo C:\\ruta\\llave.pem
     Lleva TODO y deja el nuevo andando igual que el viejo: el mismo usuario
     (azureuser), las mismas carpetas y TU MISMA LLAVE de siempre, asi que
     publicar_en_el_vps.py, traer_respaldo.ps1 y todo lo demas sigue igual.
     Escribe solo la IP nueva en VPS/servidor.txt.

  2) PASAR (el dia del cambio, de noche, sin carreras vendiendose):
       python VPS/mudanza/llevar_servidor.py --final
     Para el viejo, le copia al nuevo la base y el estado DEL ULTIMO MINUTO
     (lo vendido entre el paso 1 y el 2 no se pierde), lo arranca, y dice que
     cambiar en el DNS. Mientras el DNS cambia, las cajas guardan lo suyo y lo
     suben solas cuando llegan al nuevo (cola_sincronizacion).

QUE SE LLEVA: el programa, la base (copia de sqlite, entera aunque se este
escribiendo), el estado de los lectores, el perfil de Chrome de Stake (su
sesion), ~/.stabletrackpro (configuracion y llaves del servidor), TODOS los
servicios (servidor, resultados, Stake, TwinSpires, NYRA, la pantalla de Fuentes,
el vigilante del plan y la poda de respaldos), el Caddyfile, la pagina
stabletrackpro.store, la lista exacta de librerias y El Burro Majestic (salvo
--sin-elburro). Deja fuera las copias de respaldo viejas (solo la ultima), los
.antes, las ANTES_*.db y los __pycache__.
"""
import argparse
import os
import subprocess
import sys
import time

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZ = os.path.dirname(os.path.dirname(_AQUI))
_SERVIDOR_TXT = os.path.join(os.path.dirname(_AQUI), "servidor.txt")
LLAVE = r"C:\Users\valen05\.ssh\stabletrack_key.pem"
SERVICIOS = ["stabletrack", "st-resultados", "st-stake", "st-twinspires", "st-nyra", "st-red-cierres", "st-vigilante",
             "st-pantalla", "st-pantalla-web", "vigilante-plan"]
try:
    VIEJO = open(_SERVIDOR_TXT, encoding="utf-8").read().split()[0].strip() or "azureuser@20.55.34.81"
except Exception:
    VIEJO = "azureuser@20.55.34.81"


def correr(args, que, entrada=None):
    print(">>> " + que, flush=True)
    r = subprocess.run(args, input=entrada)
    if r.returncode != 0:
        print("\nNO SE PUDO: %s (codigo %d). No se siguio con nada mas." % (que, r.returncode))
        sys.exit(1)


def ssh(llave, destino, comando):
    return ["ssh", "-i", llave, "-o", "StrictHostKeyChecking=accept-new", destino, comando]


ARMAR = r'''
set -e
cd /home/azureuser
rm -rf /tmp/mudanza && mkdir -p /tmp/mudanza/pkg
python3 - <<'PY'
import sqlite3
src = sqlite3.connect("/home/azureuser/st/stabletrack.db")
dst = sqlite3.connect("/tmp/mudanza/stabletrack.db")
src.backup(dst); dst.close(); src.close()
PY
tar -C /home/azureuser -cf /tmp/mudanza/st.tar \
    --exclude='st/respaldos' --exclude='*/__pycache__' --exclude='st/*.antes*' \
    --exclude='*.antes_*' --exclude='st/ANTES_*.db' --exclude='st/stabletrack.db' \
    --exclude='st/stabletrack.db-*' --warning=no-file-changed st || [ $? -eq 1 ]
tar -C /tmp/mudanza/pkg -xf /tmp/mudanza/st.tar && rm /tmp/mudanza/st.tar
mv /tmp/mudanza/stabletrack.db /tmp/mudanza/pkg/st/stabletrack.db
mkdir -p /tmp/mudanza/pkg/st/respaldos
ULT=$(ls -t /home/azureuser/st/respaldos/stabletrack_*.db.gz 2>/dev/null | head -1 || true)
[ -n "$ULT" ] && cp "$ULT" /tmp/mudanza/pkg/st/respaldos/
mkdir -p /tmp/mudanza/pkg/stabletrackpro && cp -a /home/azureuser/.stabletrackpro/. /tmp/mudanza/pkg/stabletrackpro/
/home/azureuser/venv/bin/pip freeze > /tmp/mudanza/pkg/requisitos.txt
mkdir -p /tmp/mudanza/pkg/systemd
for s in SERVICIOS podar-respaldos st-guardian; do
  for ext in service timer; do
    [ -f /etc/systemd/system/$s.$ext ] && cp /etc/systemd/system/$s.$ext /tmp/mudanza/pkg/systemd/
  done
done
cp /etc/caddy/Caddyfile /tmp/mudanza/pkg/Caddyfile
[ -d /var/www/store ] && cp -a /var/www/store /tmp/mudanza/pkg/store
if [ "$CON_ELBURRO" = "1" ] && [ -d /opt/elburro ]; then
  sudo tar -C /opt -cf /tmp/mudanza/elburro.tar --exclude='elburro/venv' --exclude='*/__pycache__' --warning=no-file-changed elburro || [ $? -eq 1 ]
  tar -C /tmp/mudanza/pkg -xf /tmp/mudanza/elburro.tar && rm /tmp/mudanza/elburro.tar
  sudo /opt/elburro/venv/bin/pip freeze > /tmp/mudanza/pkg/elburro_requisitos.txt 2>/dev/null || true
  sudo cp /etc/systemd/system/elburro.service /tmp/mudanza/pkg/systemd/ 2>/dev/null || true
fi
sudo chown -R "$(id -u):$(id -g)" /tmp/mudanza
tar -C /tmp/mudanza/pkg -czf /tmp/mudanza.tgz .
rm -rf /tmp/mudanza
ls -la /tmp/mudanza.tgz
'''.replace("SERVICIOS", " ".join(SERVICIOS))

# EL PASO FINAL: el viejo se para (nadie escribe), y se toma la base y el
# estado de ese momento. Va lo que cambia minuto a minuto, no el programa.
FINAL_VIEJO = r'''
set -e
sudo systemctl stop vigilante-plan.timer SERVICIOS 2>/dev/null || true
if [ "$CON_ELBURRO" = "1" ]; then sudo systemctl stop elburro 2>/dev/null || true; fi
rm -rf /tmp/final && mkdir -p /tmp/final/st
python3 - <<'PY'
import sqlite3
src = sqlite3.connect("/home/azureuser/st/stabletrack.db")
dst = sqlite3.connect("/tmp/final/st/stabletrack.db")
src.backup(dst); dst.close(); src.close()
PY
cd /home/azureuser/st
cp -a *.json /tmp/final/st/ 2>/dev/null || true
[ -d registro_cierres ] && cp -a registro_cierres /tmp/final/st/
cp -a /home/azureuser/.stabletrackpro /tmp/final/stabletrackpro
if [ "$CON_ELBURRO" = "1" ] && [ -d /opt/elburro ]; then
  sudo tar -C /opt -cf /tmp/final/elburro.tar --exclude='elburro/venv' --exclude='*/__pycache__' elburro
fi
sudo chown -R "$(id -u):$(id -g)" /tmp/final
tar -C /tmp/final -czf /tmp/final.tgz .
rm -rf /tmp/final
'''.replace("SERVICIOS", " ".join(SERVICIOS))

FINAL_NUEVO = r'''
set -e
sudo systemctl stop SERVICIOS 2>/dev/null || true
T=$(mktemp -d); tar -xzf /tmp/final.tgz -C $T
cp -a $T/st/. /home/azureuser/st/
rm -f /home/azureuser/st/stabletrack.db-wal /home/azureuser/st/stabletrack.db-shm
cp -a $T/stabletrackpro/. /home/azureuser/.stabletrackpro/
chown -R azureuser:azureuser /home/azureuser/st /home/azureuser/.stabletrackpro
if [ -f $T/elburro.tar ]; then
  sudo systemctl stop elburro 2>/dev/null || true
  sudo tar -C /opt -xf $T/elburro.tar && sudo chown -R elburro:elburro /opt/elburro
  sudo systemctl start elburro
fi
rm -rf $T /tmp/final.tgz
sudo systemctl start SERVICIOS
[ -f /etc/systemd/system/elburro.service ] && sudo systemctl start elburro || true
[ -f /etc/systemd/system/vigilante-plan.timer ] && sudo systemctl start vigilante-plan.timer || true
sleep 20
for s in SERVICIOS caddy; do printf "  %-16s %s\n" $s "$(systemctl is-active $s)"; done
'''.replace("SERVICIOS", " ".join(SERVICIOS))


def montar(a):
    carpeta = os.path.join(_RAIZ, "entregas", "mudanza")
    os.makedirs(carpeta, exist_ok=True)
    local = os.path.join(carpeta, "mudanza_%s.tgz" % time.strftime("%Y%m%d_%H%M%S"))
    armar = os.path.join(carpeta, "armar_mudanza.sh")
    with open(armar, "w", encoding="utf-8", newline="\n") as f:
        f.write(ARMAR)
    # TU MISMA LLAVE en el nuevo: la parte publica de stabletrack_key.pem.
    pub = os.path.join(carpeta, "llave_de_siempre.pub")
    r = subprocess.run(["ssh-keygen", "-y", "-f", a.llave_viejo], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.startswith("ssh-"):
        print("NO SE PUDO leer la llave %s" % a.llave_viejo); sys.exit(1)
    with open(pub, "w", encoding="utf-8", newline="\n") as f:
        f.write(r.stdout.strip() + "\n")

    correr(["scp", "-i", a.llave_viejo, armar, "%s:/tmp/armar_mudanza.sh" % a.viejo],
           "Subir el armador al VPS viejo")
    correr(ssh(a.llave_viejo, a.viejo, "CON_ELBURRO=%s bash /tmp/armar_mudanza.sh && "
               "rm -f /tmp/armar_mudanza.sh" % ("0" if a.sin_elburro else "1")),
           "Armar el paquete en el VPS viejo (sin parar nada)")
    correr(["scp", "-i", a.llave_viejo, "%s:/tmp/mudanza.tgz" % a.viejo, local],
           "Bajarlo a este PC (%s)" % local)
    correr(ssh(a.llave_viejo, a.viejo, "rm -f /tmp/mudanza.tgz"), "Borrar el paquete del viejo")
    correr(["scp", "-i", a.llave_nuevo, "-o", "StrictHostKeyChecking=accept-new", local, pub,
            os.path.join(_AQUI, "montar_desde_mudanza.sh"), "%s:/tmp/" % a.nuevo],
           "Subirlo al VPS nuevo")
    correr(ssh(a.llave_nuevo, a.nuevo,
               "sudo bash /tmp/montar_desde_mudanza.sh /tmp/%s /tmp/llave_de_siempre.pub"
               % os.path.basename(local)),
           "Montarlo en el VPS nuevo")
    ip_nueva = a.nuevo.split("@")[-1]
    correr(ssh(a.llave_viejo, "azureuser@" + ip_nueva, "echo entra con tu llave de siempre"),
           "Comprobar que el nuevo abre con tu llave de siempre")
    # VPS/servidor.txt: de aca lo sacan publicar_en_el_vps.py, traer_respaldo.ps1
    # y el paso final. Se guarda el viejo en la linea 3 para el --final.
    with open(_SERVIDOR_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write("azureuser@%s\n/home/azureuser/st\n%s\n" % (ip_nueva, a.viejo))
    print("""
================================================================
  EL NUEVO (%s) YA ESTA MONTADO Y ANDANDO. El viejo sigue atendiendo.

  Cuando quieras pasarte (de noche, sin carreras vendiendose):
      python VPS/mudanza/llevar_servidor.py --final
================================================================
""" % ip_nueva)


def final(a):
    try:
        lineas = [l.strip() for l in open(_SERVIDOR_TXT, encoding="utf-8") if l.strip()]
    except Exception:
        lineas = []
    if len(lineas) < 3:
        print("Primero hay que montar el nuevo (paso 1): VPS/servidor.txt no dice cual es el viejo.")
        sys.exit(1)
    nuevo, viejo = lineas[0], lineas[2]
    carpeta = os.path.join(_RAIZ, "entregas", "mudanza")
    os.makedirs(carpeta, exist_ok=True)
    local = os.path.join(carpeta, "final_%s.tgz" % time.strftime("%Y%m%d_%H%M%S"))
    elb = "0" if a.sin_elburro else "1"
    correr(ssh(a.llave_viejo, viejo, "CON_ELBURRO=%s bash -s" % elb),
           "Parar el viejo y tomar la base de este minuto", entrada=FINAL_VIEJO.encode())
    correr(["scp", "-i", a.llave_viejo, "%s:/tmp/final.tgz" % viejo, local], "Bajarla a este PC")
    correr(["scp", "-i", a.llave_viejo, local, "%s:/tmp/final.tgz" % nuevo], "Subirla al nuevo")
    correr(ssh(a.llave_viejo, nuevo, "bash -s"), "Ponerla en el nuevo y arrancarlo",
           entrada=FINAL_NUEVO.encode())
    # El viejo no vuelve a arrancar solo si se reinicia: que no queden dos.
    correr(ssh(a.llave_viejo, viejo, "sudo systemctl disable vigilante-plan.timer podar-respaldos.timer %s %s 2>/dev/null; rm -f /tmp/final.tgz; true"
               % (" ".join(SERVICIOS), "elburro" if elb == "1" else "")),
           "Dejar el viejo apagado")
    with open(_SERVIDOR_TXT, "w", encoding="utf-8", newline="\n") as f:
        f.write("%s\n/home/azureuser/st\n" % nuevo)
    ip = nuevo.split("@")[-1]
    print("""
================================================================
  YA ESTAS EN EL NUEVO. FALTA UNA SOLA COSA, A MANO:

  DNS: donde compraste el dominio, cambia el registro A de
     stabletrackpro.com, www.stabletrackpro.com, stabletrackpro.store,
     www.stabletrackpro.store, elburromajestic.com y www.elburromajestic.com
  a  %s

  Las cajas, los telefonos y la pagina usan el DOMINIO: en cuanto cambie, se
  van solos al nuevo. No hay que tocar ninguna caja. El certificado HTTPS
  sale solo en unos minutos.
================================================================
""" % ip)


def main():
    ap = argparse.ArgumentParser(description="Lleva StableTrack Pro a otro VPS.")
    ap.add_argument("--nuevo", help="usuario@IP del VPS nuevo (root o con sudo) — paso 1")
    ap.add_argument("--llave-nuevo", help="llave .pem del VPS nuevo — paso 1")
    ap.add_argument("--final", action="store_true", help="paso 2: pasar la base del ultimo minuto")
    ap.add_argument("--viejo", default=VIEJO)
    ap.add_argument("--llave-viejo", default=LLAVE)
    ap.add_argument("--sin-elburro", action="store_true", help="no llevar El Burro Majestic")
    a = ap.parse_args()
    if a.final:
        final(a)
    elif a.nuevo and a.llave_nuevo:
        montar(a)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
