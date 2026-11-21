"""Guardian permanente del servidor (AWS). Cada 2 min: si un programa queda apagado dos
revisiones seguidas, aviso claro por Telegram (una vez); y otro cuando vuelve."""
import sys, os, json, subprocess
sys.path.insert(0, "/home/azureuser/st"); os.chdir("/home/azureuser/st")
EST = "/home/azureuser/vigilancia/guardian_estado.json"
NOM = {"stabletrack": "el servidor central (sin él, las cajas no reciben cierres ni resultados)",
       "st-resultados": "el lector de resultados (sin él, los tickets no se resuelven)",
       "st-nyra": "el lector de NYRA", "st-stake": "el lector de Stake",
       "st-twinspires": "el lector de TwinSpires", "st-red-cierres": "la red de cierres de respaldo",
       "elburro": "El Burro Majestic", "caddy": "el portero de las páginas (sin él no abre ninguna página)"}
os.makedirs(os.path.dirname(EST), exist_ok=True)
try:
    est = json.load(open(EST))
except Exception:
    est = {}


def avisar(t):
    import StableTrackPro as core
    core.notificar_evento("sistema", t)


for s, nom in NOM.items():
    ok = subprocess.run(["systemctl", "is-active", s], capture_output=True, text=True).stdout.strip() == "active"
    e = est.setdefault(s, {"malas": 0, "avisado": False})
    if ok:
        if e["avisado"]:
            avisar("✅ YA VOLVIÓ\nVolvió a funcionar " + nom + ".")
        e["malas"], e["avisado"] = 0, False
        continue
    e["malas"] += 1
    if e["malas"] >= 2 and not e["avisado"]:
        avisar("🚨 PROGRAMA DEL SERVIDOR APAGADO\nEstá apagado " + nom + " desde hace unos 4 minutos. "
               "El servidor intenta prenderlo solo; si en unos minutos no llega el aviso de que volvió, hay que revisarlo.")
        e["avisado"] = True
json.dump(est, open(EST, "w"))
