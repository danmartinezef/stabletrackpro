# -*- coding: utf-8 -*-
"""UN SERVIDOR DE PRUEBAS DEL TELEFONO, QUE NO TOCA NADA DE VERDAD.

Danny (6 sep 2026): "prueba lo del telefono".

Las PANTALLAS del telefono (`mobile/static/app.js`) nunca se han probado a dedo:
solo se cargo el archivo en un navegador para ver que parsea. El servidor que
las atiende si esta cubierto —auditoria_seguridad, auditoria_sincronia y
bloque_solo_mirar le pegan por HTTP— pero nadie ha pulsado un boton alli.

Probarlo contra el servidor de verdad seria una mala idea, y lo se por haberlo
hecho: el 6 sep 2026 una auditoria mia suspendio de verdad la carrera 8 de
Kentucky Downs y le llego el aviso a Danny por Telegram. Asi que esto levanta un
servidor APARTE:

  · otro puerto (8123), para no pisar al de produccion;
  · una COPIA de la base, asi que cobrar, anular o suspender no toca nada;
  · sin Telegram: los avisos se tragan;
  · y los archivos de estado compartidos —suspensiones, cierres, avisos ya
    mandados— desviados a una carpeta temporal, que es la parte que se me olvido
    la primera vez. Copiar la base NO ALCANZA: las suspensiones viven en un JSON
    al lado del programa, no en la base.

Ademas imprime un TOKEN de sesion listo para pegar, para poder entrar sin
contrasena de nadie. Es el mismo camino que ya usa auditoria_seguridad: se firma
un pase con la clave del propio servidor. No hace falta —ni se pide— la clave de
ningun usuario.

    python probar_telefono.pyw            superadmin
    python probar_telefono.pyw dueno      el dueno del primer cliente
"""
import json
import os
import shutil
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "mobile"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PUERTO = 8123

import StableTrackPro as core

# ── La base: una COPIA ──────────────────────────────────────────────────────
_corral = os.path.join(tempfile.gettempdir(), "stabletrack_prueba_telefono")
os.makedirs(_corral, exist_ok=True)
_db = os.path.join(_corral, "stabletrack.db")
shutil.copy(core.DB_PATH, _db)
core.DB_PATH = _db

# ── Ni un mensaje a nadie ───────────────────────────────────────────────────
core._tg_enviar = lambda *a, **k: None
core.notificar_evento = lambda *a, **k: None
core.notificar_evento_async = lambda *a, **k: None

# ── Y los archivos de estado, tambien a la carpeta de mentira ───────────────
for _n in ("_SUSPENDIDAS_LOCALES_PATH", "_CIERRES_LOCALES_PATH",
           "_CIERRES_MANUALES_PATH", "_AVISADOS_PATH", "_SUSP_ARCHIVO",
           "_CAIDAS_FUENTES_PATH", "MULTI_FUENTE_OFF_PATH"):
    _v = getattr(core, _n, None)
    if isinstance(_v, str):
        setattr(core, _n, os.path.join(_corral, os.path.basename(_v)))
for _n in ("_avisado_suspendida", "_avisado_hipodromo"):
    _o = getattr(core, _n, None)
    if _o is not None and hasattr(_o, "_cache"):
        _o._cache, _o._mtime = {}, None

import server as srv
srv.core = core

# ── La jornada, para que las pantallas tengan algo que mostrar ──────────────
try:
    _h, _e = core._cargar_cartelera()
    core.HIPODROMOS = _h or []
except Exception:
    core.HIPODROMOS = []


def _sesion(rol):
    """Un pase de sesion firmado por el propio servidor, como el que da el login."""
    cli = (core.listar_clientes() or [{}])[0]
    cid = cli.get("id", 1)
    if rol == "dueno":
        # EL ROL LLEVA ENE. El servidor compara `u.get("rol") != "dueño"` con la
        # letra, y un login de verdad devuelve "dueño" (server.py:557). Poniendo
        # "dueno" a secas el pase se firma bien pero el servidor contesta 403 y la
        # pantalla vuelve al login — parece un fallo del programa y es del arnes.
        datos = {"sub": cli.get("usuario", "dueno"), "rol": "dueño", "cliente_id": cid}
        nombre = cli.get("nombre_negocio") or "Dueño"
    else:
        datos = {"sub": "SUPERADMIN", "rol": "superadmin"}
        nombre = "Superadmin"
    return {"token": srv._crear_token(datos), "rol": datos["rol"],
            "usuario": datos["sub"], "nombre": nombre,
            "cliente_id": datos.get("cliente_id")}


if __name__ == "__main__":
    rol = (sys.argv[1] if len(sys.argv) > 1 else "superadmin").strip().lower()
    ses = _sesion(rol)
    print("=" * 70)
    print("  SERVIDOR DE PRUEBAS DEL TELEFONO — no toca nada de verdad")
    print("=" * 70)
    print("  base de datos : %s  (copia)" % _db)
    print("  estado        : %s  (carpeta de mentira)" % _corral)
    print("  jornada       : %d pistas" % len(core.HIPODROMOS or []))
    print("  direccion     : http://127.0.0.1:%d" % PUERTO)
    print("")
    print("  Para entrar sin contrasena, pegar esto en la consola del navegador:")
    print("")
    print('    localStorage.setItem("st_sesion", %s); location.reload()'
          % json.dumps(json.dumps(ses)))
    print("")
    print("=" * 70)
    sys.stdout.flush()
    import uvicorn
    uvicorn.run(srv.app, host="127.0.0.1", port=PUERTO, log_level="warning")
