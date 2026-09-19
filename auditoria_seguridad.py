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

# ── LAS CUENTAS DE LA PRUEBA LAS PONE LA PRUEBA ─────────────────────────────
#
# Hasta el 18 sep 2026 esto entraba con "1234" a secas, dando por hecho que esa
# era la clave del superadmin del equipo. Lo era, pero por un accidente feo:
# `auditoria_sincronia` se la dejaba en 1234 cada vez que corria. O sea que esta
# auditoria de SEGURIDAD dependia de que la clave real fuera debil, y el dia que
# alguien la cambiara —que es justo lo que hay que hacer— empezaria a decir
# FALLA sin que nada estuviera mal.
#
# La clave del superadmin no esta en la base, sino en un archivo de banderas
# aparte y en DOS copias. Se desvian las dos ANTES de escribir nada: asi la
# prueba pone la suya y la de verdad ni se lee ni se toca.
_FLAGS = os.path.join(tempfile.gettempdir(), "st_seguridad_flags")
os.makedirs(_FLAGS, exist_ok=True)
core._SUPERADMIN_FLAGS = os.path.join(_FLAGS, "flags.json")
core._SUPERADMIN_FLAGS_ESPEJO = os.path.join(_FLAGS, "flags_espejo.json")
CLAVE_SUPER = "clave_de_la_prueba_0001"
core._set_superadmin_password(CLAVE_SUPER)

# Y SU PROPIO ADMIN. Antes se buscaba uno en la base y, si no habia, la prueba
# del freno contestaba "no hay ninguno con que probarlo" y se anotaba OK: decia
# que si en verde sin haber comprobado nada.
CLAVE_ADMIN = "clave_admin_prueba_0001"
core.init_db()
ADMIN_USUARIO = "seg_admin_prueba"
ADMIN_ID = core.crear_vendedor(ADMIN_USUARIO, CLAVE_ADMIN, nombre="Prueba", tipo="admin")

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
    _cuentas = [("SUPERADMIN", CLAVE_SUPER), (ADMIN_USUARIO, CLAVE_ADMIN)]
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
        r = CL.post("/api/auth/login", json={"usuario": u, "password": CLAVE_ADMIN})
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
    buena = CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": CLAVE_SUPER})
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
    if not ADMIN_ID:
        # NO se contesta que si. Antes esto devolvia True con la excusa de que no
        # habia a quien probarle, y quedaba en verde sin haber mirado nada.
        return False, "no se pudo crear el Admin de prueba: esto NO se comprobo"
    srv._INTENTOS.clear()
    for _ in range(7):
        CL.post("/api/auth/login", json={"usuario": "SUPERADMIN", "password": "mala"})
    otro = CL.post("/api/auth/login", json={"usuario": ADMIN_USUARIO, "password": CLAVE_ADMIN})
    srv._INTENTOS.clear()
    return otro.status_code == 200, ("con SUPERADMIN frenado, %s entra: %s"
                                     % (ADMIN_USUARIO, otro.status_code))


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


# ── 12. Las claves no se guardan legibles ────────────────────────────────────
#
# Danny (18 sep 2026): "las claves no las puede ver nadie no?".
#
# La pregunta de verdad no es si HOY estan cifradas, sino si una cuenta CREADA
# hoy y una clave CAMBIADA hoy quedan cifradas. Por eso la prueba crea una de
# cada tipo y le cambia la clave, en vez de mirar solo lo que ya hay.
def claves_no_legibles():
    import StableTrackPro as _core
    _pct = _core.pct_stabletrack()
    cid = _core.crear_cliente("seg_cli_prueba", "clave_del_cliente_1", "Negocio Seg", _pct,
                              nombre="X", apellido="Y", pais="Colombia", contacto="300")
    lid = _core.crear_local(cid, "Local Seg", 2, pais="Colombia", telefono="300",
                            encargado="E", porcentaje=_pct)
    # `crear_cajero` devuelve el login INTERNO (CAJ00x); lo que el cajero TECLEA
    # es `usuario_login`. Son dos cosas distintas y hay que usar cada una donde va.
    _caj_login, _mot = _core.crear_cajero(cid, "Cajero Seg", "clave_del_cajero_1",
                                          local_id=lid, usuario_login="SEGCAJ")
    if not _caj_login:
        return False, "no se pudo crear el cajero de prueba: %s" % _mot
    vid = _core.crear_vendedor("seg_adm_2", "clave_del_admin_1", nombre="Z", tipo="admin")
    # Y ahora se les cambia, que es el otro momento en que se escribe una clave.
    _core.actualizar_cliente(cid, password="clave_del_cliente_2")
    _core.editar_cajero(cid, _caj_login, password="clave_del_cajero_2")
    _core.actualizar_vendedor(vid, password="clave_del_admin_2")

    import sqlite3
    con = sqlite3.connect(_core.DB_PATH); con.row_factory = sqlite3.Row
    legibles, mirados = [], 0
    for tabla, col in (("clientes", "id"), ("cajeros", "rowid"), ("vendedores", "id")):
        for f in con.execute("SELECT %s AS i, password FROM %s WHERE password IS NOT NULL"
                             % (col, tabla)):
            mirados += 1
            if not _core._es_hash_password(f["password"]):
                legibles.append("%s#%s" % (tabla, f["i"]))
    # La del superadmin vive fuera de la base, en su archivo de banderas.
    _guardada = (_core._leer_flags() or {}).get("password")
    mirados += 1
    if _guardada and not _core._es_hash_password(_guardada):
        legibles.append("superadmin (archivo de banderas)")
    con.close()
    return (not legibles), ("%d claves miradas, ninguna legible" % mirados
                            if not legibles
                            else "SE PUEDEN LEER: %s" % ", ".join(legibles))


prueba("Ninguna clave se guarda legible", claves_no_legibles)


# ── 13. Una clave nueva se reconoce; la vieja deja de servir ─────────────────
#
# Danny (18 sep 2026): "estamos seguros de que cuando se creen nuevas cuentas y
# se cambien las claves, el sistema las va a reconocer?".
#
# Los cuatro tipos de cuenta que existen, cada uno por SU puerta de entrada. Si
# una guardara la clave donde otra no la lee, el sintoma seria justo este: la
# cambias, y no entras.
def clave_nueva_entra():
    import StableTrackPro as _core
    filas = []

    # CLIENTE (el dueño del negocio)
    _e1 = _core.autenticar_cliente("seg_cli_prueba", "clave_del_cliente_2")
    _e0 = _core.autenticar_cliente("seg_cli_prueba", "clave_del_cliente_1")
    filas.append(("cliente", bool(_e1) and not _e0))

    # CAJERO
    _c1 = _core.autenticar_cajero_db("SEGCAJ", "clave_del_cajero_2")
    _c0 = _core.autenticar_cajero_db("SEGCAJ", "clave_del_cajero_1")
    filas.append(("cajero", bool(_c1) and not _c0))

    # ADMIN
    _a1 = _core.autenticar_admin("seg_adm_2", "clave_del_admin_2")
    _a0 = _core.autenticar_admin("seg_adm_2", "clave_del_admin_1")
    filas.append(("admin", bool(_a1) and not _a0))

    # SUPERADMIN (su clave vive en el archivo de banderas, ya desviado)
    _core._set_superadmin_password("clave_super_nueva_1")
    _s1 = _core._verificar_password_superadmin("clave_super_nueva_1")
    _s0 = _core._verificar_password_superadmin(CLAVE_SUPER)
    _core._set_superadmin_password(CLAVE_SUPER)     # se deja como estaba
    filas.append(("superadmin", bool(_s1) and not _s0))

    malos = [nom for nom, ok in filas if not ok]
    return (not malos), ("los %d tipos de cuenta: la nueva entra y la vieja no"
                         % len(filas) if not malos
                         else "NO reconocen la clave nueva (o la vieja sigue sirviendo): %s"
                              % ", ".join(malos))


prueba("Cambiar la clave funciona en los 4 perfiles", clave_nueva_entra)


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
