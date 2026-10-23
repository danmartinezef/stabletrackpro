# -*- coding: utf-8 -*-
"""¿Sirve esta maquina para StableTrack? Cuatro preguntas, cuatro respuestas.

Esto se corre EN EL SERVIDOR NUEVO (Azure, un VPS, lo que sea) ANTES de montar
nada. Tarda un minuto y contesta lo unico que de verdad decide si vale la pena:

  1. ¿Por que IP sale esta maquina, y esta en Estados Unidos?
  2. ¿TVG le contesta?           (la cartelera y los dividendos)
  3. ¿TwinSpires le contesta?    (el cierre exacto; rechaza al que no sale de EE.UU.)
  4. ¿Tiene con que correr el lector de Stake? (Chrome instalado)

Lo que NO contesta —y hay que decirlo— es si Cloudflare va a dejar pasar el
Chrome de Stake desde esta IP. Eso solo se sabe abriendo Stake a mano en el
navegador de la maquina, y es el ultimo paso.

    python probar_servidor_nuevo.py

No instala nada, no escribe nada, no toca la base. Solo mira.
"""
import json
import os
import platform
import shutil
import socket
import ssl
import sys
import urllib.request

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
_resultados = []


def _dice(ok, titulo, detalle=""):
    print("  %-5s %s" % ("OK" if ok else ("--" if ok is None else "NO"), titulo))
    if detalle:
        for ln in str(detalle).splitlines():
            print("        " + ln)
    _resultados.append((ok, titulo))


def _get(url, timeout=15, cabeceras=None):
    req = urllib.request.Request(url, headers=dict(
        {"User-Agent": _UA}, **(cabeceras or {})))
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return r.status, r.read()


print("=" * 72)
print("  ¿SIRVE ESTA MAQUINA PARA STABLETRACK?")
print("  %s · %s · %s" % (platform.system(), platform.release(), platform.machine()))
print("  python %s" % platform.python_version())
print("=" * 72)
print()

# ── 1. la IP de salida y de donde parece ────────────────────────────────────
print("1. POR DONDE SALE ESTA MAQUINA")
ip = pais = ""
try:
    _, cuerpo = _get("https://api.ipify.org", 10)
    ip = cuerpo.decode("ascii", "ignore").strip()
    _dice(True, "la IP de salida es %s" % ip)
except Exception as e:
    _dice(False, "no se pudo averiguar la IP de salida", repr(e))

if ip:
    try:
        _, cuerpo = _get("https://ipapi.co/%s/json/" % ip, 10)
        d = json.loads(cuerpo.decode("utf-8", "ignore"))
        pais = (d.get("country_code") or "").upper()
        _dice(pais == "US",
              "el pais que se ve desde fuera es %s (%s)"
              % (pais or "?", d.get("org") or d.get("asn") or "?"),
              "" if pais == "US" else
              "TwinSpires RECHAZA a quien no sale por Estados Unidos.\n"
              "Si esto no dice US, hay que cambiar la region o poner el VPN.")
    except Exception as e:
        _dice(None, "no se pudo mirar el pais de la IP", repr(e))

print()
print("2. ¿LE CONTESTA TVG?   (la cartelera y los dividendos salen de aqui)")
try:
    # `__typename` vale en cualquier esquema de GraphQL. Lo que se prueba aca es
    # que la maquina LLEGA a TVG y que TVG le contesta: la consulta de verdad
    # —la de la cartelera— la hace el programa. Si TVG bloqueara por pais, esto
    # no devolveria 200.
    req = urllib.request.Request(
        "https://api.tvg.com/cosmo/v1/graphql",
        data=json.dumps({"query": "{ __typename }"}).encode(),
        headers={"User-Agent": _UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        txt = r.read().decode("utf-8", "ignore")
        _codigo = r.status
    _dice(_codigo == 200 and '"data"' in txt,
          "TVG contesta (HTTP %d)" % _codigo, txt[:120])
except Exception as e:
    _dice(False, "TVG no contesta", repr(e))

print()
print("3. ¿LE CONTESTA TWINSPIRES?   (el cierre exacto de las apuestas)")
print("     Ojo: necesita `curl_cffi`. Sin el, una peticion normal se descarta")
print("     en silencio y parece que el sitio esta caido cuando no lo esta.")
try:
    from curl_cffi import requests as creq
    ses = creq.Session(impersonate="chrome124")
    r = ses.get("https://www.twinspires.com/adw/todays-tracks",
                headers={"accept": "application/json",
                         "referer": "https://www.twinspires.com/bet/todays-races"},
                timeout=25)
    cuerpo = (r.text or "")[:200]
    if r.status_code == 200 and "bm-verify" not in cuerpo:
        _dice(True, "TwinSpires contesta (HTTP 200)")
    elif r.status_code == 200:
        _dice(True, "TwinSpires contesta, pidiendo su validacion de siempre",
              "es lo normal en la primera peticion; el daemon la resuelve solo")
    else:
        _dice(False, "TwinSpires responde HTTP %d" % r.status_code,
              "403 con una IP que no sale por EE.UU. es lo esperado.\n"
              "403 saliendo por EE.UU. significa que no acepta esta IP de\n"
              "centro de datos: ahi hace falta el VPN igual que en casa.")
except ImportError:
    _dice(None, "falta curl_cffi: no se pudo probar",
          "instalalo con:  pip install curl_cffi   y vuelve a correr esto")
except Exception as e:
    _dice(False, "TwinSpires no contesta", repr(e))

print()
print("4. ¿HAY CHROME PARA EL LECTOR DE STAKE?")
_chrome = None
for ruta in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
             r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
             "/usr/bin/google-chrome", "/usr/bin/chromium-browser",
             "/usr/bin/chromium"):
    if os.path.exists(ruta):
        _chrome = ruta
        break
_chrome = _chrome or shutil.which("chrome") or shutil.which("google-chrome")
_dice(bool(_chrome), "Chrome instalado" if _chrome else "NO hay Chrome",
      _chrome or "Stake tiene Cloudflare y solo pasa con un navegador de verdad.\n"
                 "Instalalo antes de seguir.")

print()
print("5. LA MAQUINA")
try:
    if platform.system() == "Windows":
        import ctypes

        class _M(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = _M(); m.dwLength = ctypes.sizeof(_M)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        ram = m.ullTotalPhys / (1024 ** 3)
    else:
        ram = (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) / (1024 ** 3)
    nucleos = os.cpu_count() or 0
    libre = shutil.disk_usage(os.path.abspath(os.sep)).free / (1024 ** 3)
    _dice(ram >= 7.0 and nucleos >= 2,
          "%d nucleos · %.1f GB de RAM · %.0f GB libres de disco"
          % (nucleos, ram, libre),
          "" if (ram >= 7.0 and nucleos >= 2) else
          "Lo medido en la maquina de Danny: 0,51 nucleos y 2,8 GB sostenidos,\n"
          "casi todo el Chrome de Stake. Con menos de 2 nucleos y 8 GB queda\n"
          "sin aire cuando los dos sistemas trabajen a la vez.")
except Exception as e:
    _dice(None, "no se pudo medir la maquina", repr(e))

print()
print("=" * 72)
_malos = [t for ok, t in _resultados if ok is False]
_sin = [t for ok, t in _resultados if ok is None]
if not _malos and not _sin:
    print("  TODO BIEN. Falta la ultima prueba, y es a mano:")
elif _malos:
    print("  HAY %d COSA(S) QUE NO PASAN:" % len(_malos))
    for t in _malos:
        print("     · " + t)
if _sin:
    print("  %d no se pudieron comprobar (no es un OK):" % len(_sin))
    for t in _sin:
        print("     · " + t)
print()
print("  LA QUE FALTA, SIEMPRE A MANO: abre Chrome en esta maquina y entra a")
print("  https://stake.com/sports/racing/horse-racing  — si Cloudflare te deja")
print("  ver la lista de carreras, esta maquina sirve. Si se queda dando vueltas")
print("  o te pide verificacion sin fin, no sirve y mejor saberlo hoy.")
print("=" * 72)
sys.exit(1 if _malos else 0)
