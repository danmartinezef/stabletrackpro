import sys as _sys
# La consola de Windows es cp1252 y este informe lleva flechas y acentos: sin esto
# el guion REVENTABA a mitad de la tabla y nunca terminaba, asi que nadie veia el
# resultado. Se encontro el 31 ago 2026 al ir a leerlo.
try:
    _sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
"""Auditoría de seguridad: las medidas que protegen el programa, una por una.

Cada prueba comprueba UNA cosa concreta: que la clave vieja del código ya no
sirva, que se frene a quien prueba claves a ciegas, que una web ajena no pueda
llamarle al servidor, que una sesión vencida no abra nada, que el Admin no
alcance lo del Superadmin.

Trabaja sobre una COPIA de la base, así que no toca nada real.

Uso:  python auditoria_seguridad.py
"""
import os
import shutil
import sys
import tempfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, "mobile"))

import StableTrackPro as core  # noqa: E402

_COPIA = os.path.join(tempfile.gettempdir(), "st_auditoria_seguridad.db")
shutil.copy(core.DB_PATH, _COPIA)
core.DB_PATH = _COPIA

import server as srv  # noqa: E402
srv.core.DB_PATH = _COPIA

from fastapi.testclient import TestClient  # noqa: E402

CL = TestClient(srv.app)
R = []


def prueba(nombre, fn):
    try:
        ok, det = fn()
    except Exception as e:
        ok, det = False, f"{type(e).__name__}: {e}"
    R.append((ok, nombre, det))


# ── 1. Entran los tres perfiles del teléfono ─────────────────────────────────
def login_ok():
    salida = {}
    # Los usuarios se leen de la BASE, no escritos a mano: la prueba decia "admin"
    # y ese usuario NUNCA existio, asi que fallaba siempre por dato viejo y no por
    # un problema de verdad. Una prueba que falla siempre es una prueba que nadie
    # mira. (31 ago 2026)
    import StableTrackPro as _core
    _adm = next((v.get("usuario") for v in _core.listar_vendedores()
                 if v.get("tipo") == "admin" and v.get("usuario")), None)
    _cuentas = [("SUPERADMIN", "1234")] + ([(_adm, "1234")] if _adm else [])
    for usuario, clave in _cuentas:
        r = CL.post("/api/auth/login", json={"usuario": usuario, "password": clave})
        salida[usuario] = r.status_code
        srv._INTENTOS.clear()
    return all(v == 200 for v in salida.values()), str(salida)


prueba("Superadmin y Admin siguen entrando", login_ok)


# ── 2. El vendedor ya no puede entrar ────────────────────────────────────────
def sin_vendedor():
    """El rol vendedor se elimino el 10 ago 2026: nadie debe entrar como vendedor.

    Antes esto probaba con "luisvg", que ERA un vendedor cuando se escribio la
    prueba y hoy es un ADMIN. O sea que la prueba decia FALLA por entrar alguien
    que TIENE que poder entrar. Ahora se comprueba lo que de verdad importa: que
    ninguna cuenta reciba el rol "vendedor" al entrar. (31 ago 2026)
    """
    import StableTrackPro as _core
    malos = []
    for v in _core.listar_vendedores():
        u = v.get("usuario")
        if not u:
            continue
        r = CL.post("/api/auth/login", json={"usuario": u, "password": "1234"})
        srv._INTENTOS.clear()
        if r.status_code == 200 and (r.json() or {}).get("rol") == "vendedor":
            malos.append(u)
    return not malos, ("nadie entra como vendedor" if not malos
                       else "entran como vendedor: %s" % ", ".join(malos))


prueba("El vendedor no puede entrar", sin_vendedor)


# ── 3. La clave de fábrica ya no sirve ───────────────────────────────────────
def sin_clave_de_fabrica():
    r = CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": "super2026"})
    srv._INTENTOS.clear()
    return r.status_code == 401, f"responde {r.status_code}"


prueba("La clave vieja del código no sirve", sin_clave_de_fabrica)


# ── 4. El freno a los intentos ───────────────────────────────────────────────
def freno():
    srv._INTENTOS.clear()
    codigos = []
    for _ in range(7):
        r = CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": "mala"})
        codigos.append(r.status_code)
    ultimo = CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": "mala"})
    detalle = ultimo.json().get("detail", "")
    # Y el que ya está frenado no entra ni con la clave BUENA
    buena = CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": "1234"})
    srv._INTENTOS.clear()
    ok = (codigos[:5] == [401] * 5 and codigos[5] == 429 and buena.status_code == 429)
    return ok, f"{codigos} → «{detalle}» · con clave buena: {buena.status_code}"


prueba("Se frena tras 5 intentos fallidos", freno)


# ── 5. El freno no deja afuera a otro usuario ────────────────────────────────
def freno_no_contagia():
    """Frenar a UNA cuenta no puede dejar afuera a las demas.

    Si el freno fuera global, cualquiera que fallara cinco veces a proposito
    dejaria al LOCAL ENTERO sin poder entrar. Eso convierte una proteccion en un
    ataque. (El usuario tambien se lee de la base: antes decia "admin", que no
    existe, y la prueba fallaba por eso — 31 ago 2026.)
    """
    import StableTrackPro as _core
    _adm = next((v.get("usuario") for v in _core.listar_vendedores()
                 if v.get("tipo") == "admin" and v.get("usuario")), None)
    if not _adm:
        return True, "no hay ningun Admin con que probarlo"
    srv._INTENTOS.clear()
    for _ in range(7):
        CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": "mala"})
    otro = CL.post("/api/auth/login", json={"usuario": _adm, "password": "1234"})
    srv._INTENTOS.clear()
    return otro.status_code == 200, f"con SUPERADMIN frenado, {_adm} entra: {otro.status_code}"


prueba("Frenar a uno no deja afuera a otro", freno_no_contagia)


# ── 6. Duración de la sesión por perfil ──────────────────────────────────────
def duraciones():
    from jose import jwt
    from datetime import datetime, timezone
    horas = {}
    for rol in ("superadmin", "admin", "dueño"):
        t = srv._crear_token({"sub": "x", "rol": rol})
        exp = jwt.decode(t, srv.SECRET_KEY, algorithms=[srv.ALGORITHM])["exp"]
        falta = datetime.fromtimestamp(exp, timezone.utc) - datetime.now(timezone.utc)
        horas[rol] = round(falta.total_seconds() / 3600)
    ok = horas["superadmin"] == 48 and horas["admin"] == 48 and horas["dueño"] == 168
    return ok, f"superadmin {horas['superadmin']}h · admin {horas['admin']}h · dueño {horas['dueño']}h"


prueba("La sesión dura menos donde hay dinero", duraciones)


# ── 7. Una sesión vencida no sirve ───────────────────────────────────────────
def sesion_vencida():
    from jose import jwt
    from datetime import datetime, timedelta, timezone
    viejo = jwt.encode({"sub": "SUPERADMIN", "rol": "superadmin",
                        "exp": datetime.now(timezone.utc) - timedelta(hours=1)},
                       srv.SECRET_KEY, algorithm=srv.ALGORITHM)
    r = CL.get("/api/superadmin/clientes", headers={"Authorization": "Bearer " + viejo})
    return r.status_code == 401, f"responde {r.status_code}"


prueba("Una sesión vencida no abre nada", sesion_vencida)


# ── 8. CORS cerrado ──────────────────────────────────────────────────────────
def cors_cerrado():
    r = CL.get("/api/config/dias", headers={"Origin": "https://sitio-cualquiera.com"})
    permitido = r.headers.get("access-control-allow-origin")
    return permitido is None, f"cabecera de permiso: {permitido!r}"


prueba("Una web ajena no puede llamar al servidor", cors_cerrado)


# ── 9. Cabeceras de seguridad ────────────────────────────────────────────────
def cabeceras():
    h = CL.get("/api/config/dias").headers
    faltan = [c for c in ("X-Content-Type-Options", "X-Frame-Options",
                          "Referrer-Policy", "Permissions-Policy") if c not in h]
    return not faltan, ("todas presentes" if not faltan else f"faltan {faltan}")


prueba("Van las instrucciones de seguridad al navegador", cabeceras)


# ── 10. Sin firma válida no se entra ─────────────────────────────────────────
def firma_ajena():
    from jose import jwt
    forjado = jwt.encode({"sub": "SUPERADMIN", "rol": "superadmin"},
                         "clave-inventada-por-un-atacante", algorithm="HS256")
    r = CL.get("/api/superadmin/clientes", headers={"Authorization": "Bearer " + forjado})
    return r.status_code == 401, f"responde {r.status_code}"


prueba("Un pase firmado por otro no entra", firma_ajena)


# ── 11. El Admin no alcanza lo del Superadmin ────────────────────────────────
def admin_no_es_superadmin():
    t = srv._crear_token({"sub": "admin", "rol": "admin", "admin_id": 1})
    r = CL.get("/api/superadmin/clientes", headers={"Authorization": "Bearer " + t})
    return r.status_code == 403, f"responde {r.status_code}"


prueba("El Admin no entra a lo del Superadmin", admin_no_es_superadmin)


print()
print(f"{'QUÉ SE PRUEBA':<48}")
print("-" * 92)
fallos = 0
for ok, nombre, det in R:
    if not ok:
        fallos += 1
    print(f"{nombre[:47]:<48}{'OK   ' if ok else 'FALLA'}  {det}")
print("-" * 92)
print(f"{len(R)} pruebas · {fallos} fallaron")

# QUE LA SALIDA DIGA LA VERDAD.
#
# Esto terminaba en 0 pasara lo que pasara. Metido en cualquier comprobacion
# automatica —el hook de pre-commit, por ejemplo— la auditoria PASABA MIENTRAS
# FALLABA. El 6 sep 2026 cinco de las siete estaban asi, y varias llevaban
# semanas reventando a mitad sin que nadie se enterara.
import sys as _sys
_sys.exit(1 if fallos else 0)
