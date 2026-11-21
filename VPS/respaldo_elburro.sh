#!/bin/bash
# Copia consistente de la base de El Burro en /tmp/$1 (gz), para que la baje el PC de Danny.
set -e
N="$1"
sudo python3 -c "import sqlite3;s=sqlite3.connect(\"/opt/elburro/datos/burro.db\");d=sqlite3.connect(\"/tmp/$N.db\");s.backup(d);d.close();s.close()"
sudo gzip -c "/tmp/$N.db" > "/tmp/$N"
sudo rm -f "/tmp/$N.db"
chmod 644 "/tmp/$N"
gzip -t "/tmp/$N" && echo BIEN
