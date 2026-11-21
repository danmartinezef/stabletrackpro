"""Manda por Telegram (grupo del equipo) el texto que llega en base64 como argumento."""
import sys, base64
sys.path.insert(0, "/home/azureuser/st")
import os; os.chdir("/home/azureuser/st")
import StableTrackPro as core
core.notificar_evento("sistema", base64.b64decode(sys.argv[1]).decode("utf-8"))
print("MANDADO")
