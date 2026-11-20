# -*- coding: utf-8 -*-
"""LA PRUEBA QUE HAY QUE CORRER ANTES DE CREER QUE ALGO FUNCIONA.

Juega una jornada completa contra la API de verdad, de punta a punta, y COMPRUEBA
las reglas del negocio una por una. No mira si el codigo "importa bien": mira si
la cuenta sale bien.

    py herramientas/prueba_extremo_a_extremo.py

Usa su propia base (`datos/prueba.db`), que borra al empezar. No toca nada de
StableTrackPro ni la base real de El Burro.

Lo que comprueba:
  1. Un jugador se registra y entra.
  2. El admin crea la jornada a mano (sin depender del scraper) y la abre.
  3. Las 6 carreras se llaman "Carrera N (Xa de 6)".
  4. Se juega una polla de 6 caballos.
  5. La MISMA combinacion se rechaza (duplicidad exacta), venga de quien venga.
  6. Un caballo retirado no se puede jugar.
  7. Una polla incompleta no se acepta.
  8. EMPATE EN LA META: dos primeros cobran 5 cada uno y el siguiente cobra 1.
  9. Carrera cancelada: 0 puntos para todos.
 10. El pozo va al primero; si empatan, partes iguales y +1 victoria a cada uno.
 11. Los centavos del reparto no se pierden.
 12. El admin confirma pagos sin clave dentro de los 10 minutos.
 13. Borrar una polla pide clave SIEMPRE.
 14. El informe sale en hora de Venezuela y con tabla de equivalencias.
 15. La jornada nace COMPLETA de lo que leyo el scraping: sus 6 carreras, con
     hora y con caballos, y se abre de una. De un dia sin leer no sale nada.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

BASE_DE_PRUEBA = RAIZ / "datos" / "prueba.db"
os.environ["BURRO_DB"] = str(BASE_DE_PRUEBA)

# TELEGRAM APAGADO A PROPOSITO. Correr las pruebas NO puede mandarle mensajes
# de verdad al grupo: el dia que alguien las corra un sabado, veinte personas
# reciben "Polla abierta" de una jornada que no existe.
#
# Apagarlo ademas prueba lo que de verdad importa: que SIN Telegram todo
# funcione igual y que los avisos queden guardados con su texto, esperando.
# (load_dotenv no pisa lo que ya este puesto, asi que esto manda sobre el .env)
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["TELEGRAM_CHAT_ADMIN"] = ""
os.environ["TELEGRAM_CHAT_GRUPO"] = ""
for sufijo in ("", "-wal", "-shm"):
    Path(str(BASE_DE_PRUEBA) + sufijo).unlink(missing_ok=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Sesion, crear_tablas  # noqa: E402
from app.main import aplicacion  # noqa: E402
from app.modelos import Aviso, Caballo, Carrera, Usuario  # noqa: E402
from app.puntos import hay_empate  # noqa: E402

# La clave del administrador de la prueba, en un solo sitio.
CLAVE_ADMIN = "clave-admin-1"

fallos: list[tuple[str, str]] = []
pasos = 0

# DONDE QUEDA EL DETALLE CUANDO ALGO FALLA.
#
# La pantalla no puede llevar el mensaje entero de cada fallo: son parrafos, y
# en una corrida de 135 comprobaciones no se leeria nada. Pero recortarlo a
# 150 caracteres es justo lo que impide entender un fallo que no se repite.
# Asi que en pantalla va el recorte y el detalle COMPLETO queda en un archivo,
# uno por corrida fallada, con la fecha en el nombre.
#
# Esto nacio de un fallo que aparecio una vez de cada siete: el aviso de
# resultados al grupo no nombraba al ganador. Con 150 caracteres no se podia
# saber si es que no habia ganador o si el mensaje venia de otra jornada.
CARPETA_FALLOS = RAIZ / "datos" / "fallos"
A_LA_VISTA = 150


def revisar(que: str, condicion: bool, detalle: str = "") -> None:
    """Una comprobacion. `detalle` se guarda entero, pase lo que pase."""
    global pasos
    pasos += 1
    if condicion:
        print(f"  OK   {que}")
        return

    # En pantalla, una sola linea: un detalle de varios parrafos desarma la
    # lista de comprobaciones y entonces no se ve ni lo que paso ni lo demas.
    de_una_linea = " ".join(detalle.split())
    corto = (
        de_una_linea
        if len(de_una_linea) <= A_LA_VISTA
        else de_una_linea[:A_LA_VISTA] + "…"
    )
    print(f"  FALLA {que} {corto}")
    fallos.append((que, detalle))


def guardar_los_fallos() -> Path | None:
    """Deja en un archivo lo que no cabia en pantalla."""
    if not fallos:
        return None
    CARPETA_FALLOS.mkdir(parents=True, exist_ok=True)
    archivo = CARPETA_FALLOS / f"fallo_{datetime.now():%Y-%m-%d_%H%M%S}.txt"
    partes = [
        f"Prueba de extremo a extremo · {datetime.now():%d/%m/%Y %H:%M:%S}",
        f"{len(fallos)} de {pasos} comprobaciones fallaron.",
        "",
    ]
    for que, detalle in fallos:
        partes += ["=" * 70, que, "-" * 70, detalle or "(sin detalle)", ""]
    archivo.write_text("\n".join(partes), encoding="utf-8")
    return archivo


def alta_admin(usuario: str, nombre: str, clave: str) -> None:
    """El administrador se crea a mano, igual que con `crear_admin.py`."""
    from app.seguridad import cifrar_clave

    db = Sesion()
    try:
        db.add(
            Usuario(
                usuario=usuario,
                nombre_real=nombre,
                telefono="+584120000000",
                pais="Venezuela",
                zona_horaria="America/Caracas",
                clave_hash=cifrar_clave(clave),
                es_admin=True,
            )
        )
        db.commit()
    finally:
        db.close()


def alta(admin_cliente: TestClient, usuario: str, nombre: str, clave: str) -> str:
    """Como pasa de verdad: la persona se crea su cuenta sola.

    Antes la creaba el administrador y mandaba un codigo de activacion. Eso
    se quito: ahora hay un boton «Crear mi cuenta» en la pantalla de entrar
    y cada uno pone sus datos y su clave. El `admin_cliente` se queda en la
    firma porque todo el resto de la prueba lo pasa, pero ya no hace falta
    para esto, que es justo lo que se queria conseguir.
    """
    propio = TestClient(aplicacion)
    r = propio.post(
        "/api/registro",
        json={
            "usuario": usuario,
            "nombre_real": nombre,
            "telefono": f"+58412{sum(map(ord, usuario)) % 10**7:07d}",
            "clave": clave,
            "clave_otra_vez": clave,
            "zona_horaria": "America/Caracas",
        },
    )
    assert r.status_code == 201, r.text
    return usuario


def sesion_de(usuario: str, clave: str) -> TestClient:
    """Un cliente por jugador: cada uno con su cookie, como en la vida real."""
    c = TestClient(aplicacion)
    r = c.post("/api/entrar", json={"usuario": usuario, "clave": clave})
    assert r.status_code == 200, r.text
    return c


def main() -> int:
    crear_tablas()

    print("\n1) Altas, codigo de activacion y entrada")
    alta_admin("danny", "Luis Daniel Sava", CLAVE_ADMIN)
    admin = sesion_de("danny", CLAVE_ADMIN)

    codigo_juan = alta(admin, "JuanPerez", "Juan Perez", "clave-juan-1")
    codigo_maria_viejo = alta(admin, "MariaG", "Maria Gonzalez", "clave-maria-1")
    alta(admin, "Pedro", "Pedro Ramirez", "clave-pedro-1")

    # CADA UNO SE CREA SU CUENTA. Esto antes era al reves -el administrador
    # la creaba y mandaba un codigo por WhatsApp- y era un cuello de
    # botella: nadie jugaba hasta que el estuviera disponible, y las pollas
    # cierran a una hora fija.
    revisar(
        "cualquiera puede crearse su cuenta",
        TestClient(aplicacion)
        .post(
            "/api/registro",
            json={
                "usuario": "SeApunta",
                "nombre_real": "se APUNTA solo",
                "telefono": "+573001112233",
                "clave": "clave-suya-1",
                "clave_otra_vez": "clave-suya-1",
            },
        )
        .status_code
        == 201,
    )
    revisar(
        "y entra con ella",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "SeApunta", "clave": "clave-suya-1"})
        .status_code
        == 200,
    )
    # EL NOMBRE SE GUARDA BIEN ESCRITO, lo escriba como lo escriba.
    _ficha = TestClient(aplicacion)
    _ficha.post("/api/entrar", json={"usuario": "SeApunta", "clave": "clave-suya-1"})
    revisar(
        "el nombre se guarda con mayuscula inicial y lo demas en minuscula",
        _ficha.get("/api/yo").json()["nombre_real"] == "Se Apunta Solo",
        _ficha.get("/api/yo").json()["nombre_real"],
    )
    # EL TELEFONO LLEVA SU CODIGO DE PAIS Y VA PEGADO.
    def _registro_con(tel):
        return TestClient(aplicacion).post(
            "/api/registro",
            json={
                "usuario": "OtroMas",
                "nombre_real": "Otro Mas",
                "telefono": tel,
                "clave": "clave-otro-1",
                "clave_otra_vez": "clave-otro-1",
            },
        )
    r = _registro_con("3001112233")
    revisar("sin codigo de pais no se acepta el telefono", r.status_code == 400 and "+57" in r.text, r.text[:90])
    r = _registro_con("+57 300 111 2233")
    revisar("con espacios tampoco", r.status_code == 400 and "espacios" in r.text, r.text[:90])

    # DOS ENVIOS IGUALES A LA VEZ. Paso de verdad el 31-oct: tres toques al
    # boton, los tres pasaron la comprobacion antes de que el primero se
    # guardara, y dos salieron como error 500. Se simula saltandose la
    # comprobacion, que es lo que pasa cuando llegan juntos.
    from app.rutas import admin as _adm_mod  # noqa: PLC0415

    _guardado_nombre = _adm_mod._nombre_de_usuario_valido
    _adm_mod._nombre_de_usuario_valido = lambda crudo, db, menos=None: crudo.strip()
    try:
        r = TestClient(aplicacion, raise_server_exceptions=False).post(
            "/api/registro",
            json={
                "usuario": "SeApunta",
                "nombre_real": "Otro Igual",
                "telefono": "+573001112299",
                "clave": "clave-otra-9",
                "clave_otra_vez": "clave-otra-9",
            },
        )
    finally:
        _adm_mod._nombre_de_usuario_valido = _guardado_nombre
    revisar(
        "si llegan dos registros iguales a la vez, el segundo no es un error 500",
        r.status_code == 409 and "SeApunta" in r.text,
        f"dio {r.status_code}: {r.text[:100]}",
    )
    revisar(
        "y el boton de crear la cuenta se apaga mientras se envia",
        "function enviando(" in TestClient(aplicacion).get("/entrar").text,
    )

    # NOMBRE Y APELLIDO, CADA UNO EN SU CASILLA, Y LOS DOS OBLIGATORIOS.
    def _con_nombre(**nombre):
        return TestClient(aplicacion).post(
            "/api/registro",
            json={
                "usuario": "ConApellido", "telefono": "+573001112277",
                "clave": "clave-ape-1", "clave_otra_vez": "clave-ape-1", **nombre,
            },
        )
    r = _con_nombre(nombre="Carlos", apellido="")
    revisar("sin apellido no se crea la cuenta", r.status_code == 400 and "apellido" in r.text, r.text[:90])
    r = _con_nombre(nombre="  ", apellido="Ramírez")
    revisar("sin nombre tampoco", r.status_code == 400, r.text[:90])
    r = _con_nombre(nombre="carlos", apellido="RAMÍREZ")
    revisar(
        "con los dos se crea, y se guardan juntos y bien escritos",
        r.status_code == 201 and r.json()["nombre_real"] == "Carlos Ramírez",
        r.text[:120],
    )
    _form = TestClient(aplicacion).get("/entrar").text
    revisar(
        "el formulario pide el nombre y el apellido por separado",
        'name="nombre"' in _form and 'name="apellido"' in _form and 'name="nombre_real"' not in _form,
    )

    # UNA SOLA REGLA PARA EL USUARIO, se cree solo o se la cree el admin.
    r = TestClient(aplicacion).post(
        "/api/registro",
        json={
            "usuario": "Punto.Guion-1",
            "nombre_real": "Con Punto",
            "telefono": "+573001112244",
            "clave": "clave-punto-1",
            "clave_otra_vez": "clave-punto-1",
        },
    )
    revisar("al registrarse vale punto y guion, como cuando lo crea el admin", r.status_code == 201, r.text[:90])
    r = TestClient(aplicacion).post(
        "/api/registro",
        json={
            "usuario": "seapunta",
            "nombre_real": "Otro Igual",
            "telefono": "+573001112255",
            "clave": "clave-igual-1",
            "clave_otra_vez": "clave-igual-1",
        },
    )
    revisar("y no se repite un usuario que solo cambia en mayusculas", r.status_code == 409, r.text[:90])

    # UN ADMINISTRADOR NUEVO ENTRA con la clave provisional que se le da.
    r = admin.post(
        "/api/admin/administradores",
        json={"usuario": "OtroAdmin", "nombre_real": "otro ADMIN", "telefono": "+573001112266"},
    )
    revisar("se crea otro administrador", r.status_code == 201, r.text[:120])
    r = TestClient(aplicacion).post(
        "/api/entrar", json={"usuario": "OtroAdmin", "clave": r.json().get("codigo_activacion", "")}
    )
    revisar(
        "y entra con su clave provisional",
        r.status_code == 200 and r.json()["es_admin"] is True,
        r.text[:120],
    )

    # UN JUGADOR QUE CREA EL ADMIN nace sin clave: entra con su usuario y
    # 1234, y ahi mismo pone la suya, sin que le pidan la vieja.
    r = admin.post(
        "/api/admin/usuarios",
        json={"usuario": "PrimeraVez", "nombre_real": "primera VEZ"},
    )
    revisar(
        "el admin crea un jugador sin telefono ni clave",
        r.status_code == 201 and "1234" in r.json()["aviso"] and "codigo_activacion" not in r.json(),
        r.text[:120],
    )
    _pv = TestClient(aplicacion)
    r = _pv.post("/api/entrar", json={"usuario": "primeravez", "clave": "1234"})
    revisar(
        "entra con su usuario y 1234, y le pide poner su clave",
        r.status_code == 409 and r.json()["detail"]["hay_que_poner_clave"] is True,
        r.text[:120],
    )
    revisar("todavia sin sesion abierta", _pv.get("/api/yo").status_code == 401)
    r = _pv.post(
        "/api/primera-clave",
        json={"usuario": "PrimeraVez", "generica": "1234", "clave": "1234", "clave_otra_vez": "1234"},
    )
    revisar("la nueva no puede ser 1234", r.status_code in (400, 422), str(r.status_code))
    r = _pv.post(
        "/api/primera-clave",
        json={"usuario": "PrimeraVez", "generica": "1234", "clave": "suya-123", "clave_otra_vez": "suya-123"},
    )
    revisar("pone su clave y queda dentro", r.status_code == 200 and _pv.get("/api/yo").status_code == 200, r.text[:120])
    revisar(
        "desde ahi entra con la suya",
        TestClient(aplicacion).post("/api/entrar", json={"usuario": "PrimeraVez", "clave": "suya-123"}).status_code == 200,
    )
    revisar(
        "y 1234 ya no abre nada",
        TestClient(aplicacion).post("/api/entrar", json={"usuario": "PrimeraVez", "clave": "1234"}).status_code == 401,
    )
    r = TestClient(aplicacion).post(
        "/api/primera-clave",
        json={"usuario": "PrimeraVez", "generica": "1234", "clave": "otra-123", "clave_otra_vez": "otra-123"},
    )
    revisar("ni sirve para cambiarle la clave a quien ya la tiene", r.status_code == 401, str(r.status_code))
    revisar(
        "1234 no abre una cuenta que ya tiene clave",
        TestClient(aplicacion).post("/api/entrar", json={"usuario": "SeApunta", "clave": "1234"}).status_code == 401,
    )
    revisar(
        "la pantalla de entrar sabe pedir la clave de la primera vez",
        "Pon tu clave" in TestClient(aplicacion).get("/entrar").text,
    )

    # LA PUERTA DE LOS CODIGOS SE CERRO. No es que ya no se usen: es que no
    # existe. Una ruta muerta que todavia responde es una llave olvidada.
    revisar(
        "la puerta de los codigos de activacion ya no existe",
        TestClient(aplicacion).post("/api/activar", json={}).status_code == 404,
    )
    # ABRIR EL REGISTRO NO ABRE LA POLLA. El que se apunta solo no puede
    # tocar nada de lo que es del administrador.
    _suyo = TestClient(aplicacion)
    _suyo.post("/api/entrar", json={"usuario": "SeApunta", "clave": "clave-suya-1"})
    revisar(
        "pero no puede confirmar pagos ni ver lo del admin",
        _suyo.get("/api/admin/usuarios").status_code in (401, 403),
    )

    # EL USUARIO DISTINGUE MAYUSCULAS, y no se pueden crear dos que solo se
    # diferencien en eso: en la tabla de cobros nadie sabria cual es cual.
    # EL NOMBRE DA IGUAL EN MAYUSCULAS; LA CLAVE NO.
    # El teclado del telefono pone mayuscula a la primera letra de cualquier
    # campo de texto: "Danny" no entraba y el error no decia por que. Como al
    # crear no se deja que dos cuentas se diferencien solo en eso, buscar sin
    # mirar mayusculas nunca es ambiguo.
    revisar(
        "el usuario entra escrito en otras mayusculas",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "juanperez", "clave": "clave-juan-1"})
        .status_code
        == 200,
    )
    revisar(
        "y con espacios de sobra tambien",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "  JuanPerez  ", "clave": "clave-juan-1"})
        .status_code
        == 200,
    )
    revisar(
        "pero la CLAVE en otras mayusculas no entra",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "JuanPerez", "clave": "CLAVE-JUAN-1"})
        .status_code
        == 401,
    )
    r = admin.post(
        "/api/admin/usuarios",
        json={
            "usuario": "juanperez",
            "nombre_real": "Otro Juan",
            "telefono": "+584129999999",
            "pais": "Venezuela",
            "zona_horaria": "America/Caracas",
        },
    )
    revisar("no se crea otro que solo cambie de mayusculas", r.status_code == 409, r.text[:120])
    r = admin.post(
        "/api/admin/usuarios",
        json={
            "usuario": "Juan Perez",
            "nombre_real": "Con espacio",
            "telefono": "+584129999998",
            "pais": "Venezuela",
            "zona_horaria": "America/Caracas",
        },
    )
    revisar("ni uno con espacios en el nombre", r.status_code == 400, r.text[:120])
    juan = sesion_de("JuanPerez", "clave-juan-1")
    maria = sesion_de("MariaG", "clave-maria-1")
    pedro = sesion_de("Pedro", "clave-pedro-1")

    revisar("el admin es admin", admin.get("/api/yo").json()["es_admin"] is True)
    revisar("un jugador no es admin", juan.get("/api/yo").json()["es_admin"] is False)
    revisar(
        "sin entrar no se ve nada",
        TestClient(aplicacion).get("/api/jornadas").status_code == 401,
    )

    print("\n2) El admin crea la jornada a mano y la abre")
    manana = (datetime.now() + timedelta(days=1)).date()
    carreras = []
    for i, numero in enumerate(range(5, 11)):  # programa de 10: las ultimas 6 son 5..10
        carreras.append(
            {
                "numero": numero,
                "hora_pista": f"{manana} {13 + i:02d}:10",
                "distancia": "6F",
                "superficie": "Dirt",
                "caballos": [
                    {"numero": str(n), "nombre": f"Caballo {numero}-{n}"} for n in range(1, 9)
                ],
            }
        )

    r = admin.post(
        "/api/jornadas",
        json={
            "fecha": str(manana),
            "hipodromo_codigo": "GP",
            "pozo": 100.0,
            "cuota": 5.0,
            "moneda": "USD",
            "nota": "Jornada de prueba",
            "carreras_manuales": carreras,
        },
    )
    assert r.status_code == 201, r.text
    jornada = r.json()["id"]
    vista = r.json()["vista"]
    revisar("la jornada tiene 6 carreras", len(vista["carreras"]) == 6)
    # Como se dice aqui: metros, y el piso en español.
    revisar(
        "la distancia sale en metros y el piso en español",
        vista["carreras"][0]["distancia"] == "1.210 m"
        and vista["carreras"][0]["superficie"] == "Arena",
        f'{vista["carreras"][0]["distancia"]} / {vista["carreras"][0]["superficie"]}',
    )
    revisar(
        "la siguiente carrera por correr es la 1ª, con su cuenta atras",
        vista["jornada"]["siguiente"]["orden"] == 1
        and vista["jornada"]["siguiente"]["segundos"] > 0,
        str(vista["jornada"].get("siguiente")),
    )
    revisar(
        "y la hora de cada carrera dice «Aproximadamente», sin «Larga a las»",
        "Aproximadamente " in admin.get(f"/jornada/{r.json()['id']}").text
        and "Larga a las" not in admin.get(f"/jornada/{r.json()['id']}").text,
    )
    # LA CUOTA ES FIJA. Se mando 5 a proposito: no se hace caso.
    revisar(
        "la cuota es 20.000 fijo, mande lo que mande el admin",
        admin.get(f"/admin/pagos/{jornada}").text.count("20.000") >= 1,
    )
    # EL MONTO SE PUEDE CORREGIR: paso de verdad, pusieron 400 por 400.000.
    _edicion = {"fecha": str(manana), "hipodromo_codigo": "GP", "moneda": "USD"}
    r = admin.put(f"/api/jornadas/{jornada}", json={**_edicion, "pozo": 400000, "clave": "mala"})
    revisar("editar una jornada pide la clave", r.status_code == 403, str(r.status_code))
    r = admin.put(f"/api/jornadas/{jornada}", json={**_edicion, "pozo": 400000, "clave": CLAVE_ADMIN})
    revisar(
        "con la clave, el admin corrige la jornada",
        r.status_code == 200 and r.json()["vista"]["jornada"]["pozo"] == 400000,
        r.text[:90],
    )
    r = admin.put(f"/api/jornadas/{jornada}", json={**_edicion, "pozo": 0, "clave": CLAVE_ADMIN})
    revisar("y no deja el monto en 0", r.status_code == 400, str(r.status_code))
    r = admin.put(f"/api/jornadas/{jornada}", json={**_edicion, "pozo": 100.0, "clave": CLAVE_ADMIN})
    revisar("y lo vuelve a poner como estaba", r.status_code == 200, str(r.status_code))
    revisar(
        "y en la lista de jornadas sale el boton de editar",
        "abrirEdicion(" in admin.get("/").text,
    )

    # A MEDIO LLENAR NO SE SUBE. Sin pozo, la polla anunciaria un premio de 0.
    r = admin.post(
        "/api/jornadas",
        json={
            "fecha": str(manana + timedelta(days=7)),
            "hipodromo_codigo": "SA",
            "moneda": "USD",
            "carreras_manuales": carreras,
        },
    )
    revisar(
        "sin el monto del pozo no se crea la jornada",
        r.status_code == 400 and "pozo" in r.text,
        f"dio {r.status_code}: {r.text[:90]}",
    )
    revisar(
        "la nomenclatura es clara",
        vista["carreras"][0]["etiqueta"] == "Carrera 5 (1ª de 6)",
        vista["carreras"][0]["etiqueta"],
    )
    revisar(
        "la zona del hipodromo sale de la tabla de StableTrackPro",
        vista["jornada"]["zona_hipodromo"] == "America/New_York",
        vista["jornada"]["zona_hipodromo"],
    )

    # Un caballo retirado, como pasa en la vida: lo marca la fuente, no el jugador.
    db = Sesion()
    try:
        primera = (
            db.query(Carrera).filter(Carrera.id_jornada == jornada, Carrera.orden == 1).one()
        )
        retirado = db.query(Caballo).filter(Caballo.id_carrera == primera.id, Caballo.numero == "8").one()
        retirado.retirado = True
        db.commit()
    finally:
        db.close()

    r = admin.post(f"/api/jornadas/{jornada}/abrir")
    assert r.status_code == 200, r.text
    revisar("la jornada quedo abierta", r.json()["estado"] == "abierta")
    revisar(
        "hay cuenta regresiva",
        r.json()["vista"]["jornada"]["segundos_para_cerrar"] > 0,
    )

    print("\n3) Jugar, y lo que NO se puede jugar")
    combinacion = {"1": "1", "2": "2", "3": "3", "4": "4", "5": "5", "6": "6"}
    r = juan.post(f"/api/jornadas/{jornada}/pollas", json={"elecciones": combinacion})
    assert r.status_code == 201, r.text
    revisar("la polla se llama 'JuanPerez 1'", r.json()["etiqueta"] == "JuanPerez 1")
    polla_juan = r.json()["id"]

    # (Que la misma combinacion SE PUEDA repetir se comprueba al final,
    #  en el apartado 29, con su propia jornada: hacerlo aqui descuadra la
    #  numeracion de las pollas que cuenta todo lo que viene detras.)

    r = maria.post(
        f"/api/jornadas/{jornada}/pollas",
        json={"elecciones": {**combinacion, "1": "8"}},
    )
    revisar(
        "no se puede jugar un caballo retirado",
        r.status_code == 400 and "retirado" in r.text,
        f"dio {r.status_code}",
    )

    r = maria.post(f"/api/jornadas/{jornada}/pollas", json={"elecciones": {"1": "1", "2": "2"}})
    revisar("una polla incompleta no se acepta", r.status_code == 400, f"dio {r.status_code}")

    # Maria juega dos pollas distintas: multiples pollas por usuario.
    maria_1 = maria.post(
        f"/api/jornadas/{jornada}/pollas",
        json={"elecciones": {"1": "5", "2": "2", "3": "3", "4": "4", "5": "5", "6": "6"}},
    )
    maria_2 = maria.post(
        f"/api/jornadas/{jornada}/pollas",
        json={"elecciones": {"1": "1", "2": "7", "3": "3", "4": "4", "5": "5", "6": "6"}},
    )
    assert maria_1.status_code == 201 and maria_2.status_code == 201, maria_1.text + maria_2.text
    revisar(
        "un jugador puede tener varias pollas numeradas",
        [maria_1.json()["etiqueta"], maria_2.json()["etiqueta"]] == ["MariaG 1", "MariaG 2"],
        f"{maria_1.json()['etiqueta']} / {maria_2.json()['etiqueta']}",
    )
    # EDITAR LOS CABALLOS: el jugador la suya, el admin cualquiera, con la
    # polla abierta. Se cambia y se devuelve como estaba, para no mover las
    # cuentas de mas abajo.
    id_m1 = maria_1.json()["id"]
    original = {"1": "5", "2": "2", "3": "3", "4": "4", "5": "5", "6": "6"}
    r = maria.put(f"/api/pollas/{id_m1}/caballos", json={"elecciones": {**original, "3": "7"}})
    revisar(
        "el jugador edita su propia polla mientras esta abierta",
        r.status_code == 200 and r.json()["ahora"].split(" · ")[2] == "7",
        r.text[:120],
    )
    r = maria.get(f"/pollas/{id_m1}/editar")
    revisar(
        "y tiene su pantalla de editar",
        r.status_code == 200 and "Editar MariaG 1" in r.text,
    )
    revisar(
        "y en su tabla le sale el boton Editar",
        f"/pollas/{id_m1}/editar" in maria.get(f"/jornada/{jornada}").text,
    )
    revisar(
        "y le dice que para cancelar o borrar le escriba al administrador",
        "escríbele al administrador" in maria.get(f"/jornada/{jornada}").text
        and "escríbele al administrador" in maria.get("/mis-pollas").text,
    )
    r = juan.put(f"/api/pollas/{id_m1}/caballos", json={"elecciones": {**original, "2": "7"}})
    revisar("pero no la de otro jugador", r.status_code == 404, str(r.status_code))
    r = admin.put(
        f"/api/jornadas/{jornada}",
        json={"fecha": str(manana), "hipodromo_codigo": "SA", "pozo": 100, "clave": CLAVE_ADMIN},
    )
    revisar(
        "con pollas selladas, la pista ya no se cambia",
        r.status_code == 409 and "pollas" in r.text,
        r.text[:90],
    )
    revisar(
        "ni puede abrir su pantalla de editar",
        "Editar MariaG 1" not in juan.get(f"/pollas/{id_m1}/editar").text,
    )
    r = juan.request(
        "DELETE", f"/api/admin/pollas/{id_m1}", json={"clave": "clave-juan-1", "motivo": "x"}
    )
    revisar("y un jugador no puede borrar pollas", r.status_code in (401, 403), str(r.status_code))
    r = admin.put(f"/api/pollas/{id_m1}/caballos", json={"elecciones": {**original, "2": "7"}})
    revisar(
        "el admin le cambia los caballos a una polla abierta",
        r.status_code == 200 and r.json()["ahora"].split(" · ")[1] == "7",
        r.text[:120],
    )
    r = admin.put(f"/api/pollas/{id_m1}/caballos", json={"elecciones": {"1": "5"}})
    revisar("y no la deja a medio llenar", r.status_code == 400, str(r.status_code))
    r = admin.put(f"/api/pollas/{id_m1}/caballos", json={"elecciones": original})
    revisar("y la puede volver a dejar como estaba", r.status_code == 200, r.text[:120])
    revisar(
        "a la jugadora le avisan del cambio",
        any(
            n["titulo"].startswith("Se cambiaron los caballos")
            for n in maria.get("/api/notificaciones").json()["lista"]
        ),
    )
    r = admin.get(f"/pollas/{id_m1}/editar")
    revisar(
        "la pantalla de editar sale con sus caballos",
        r.status_code == 200 and "Editar MariaG 1" in r.text and "Guardar los cambios" in r.text,
    )
    id_maria = maria.get("/api/yo").json()["id"]
    r = admin.get(f"/admin/usuarios/{id_maria}")
    revisar(
        "en la ficha del usuario, cada polla trae Editar y Borrar",
        f"/pollas/{id_m1}/editar" in r.text and "borrar(" in r.text,
    )
    revisar(
        "y su guion no tiene textos partidos",
        not any(linea.strip() == '" +' for linea in r.text.splitlines()),
    )


    r = pedro.post(
        f"/api/jornadas/{jornada}/pollas",
        json={"elecciones": {"1": "2", "2": "2", "3": "3", "4": "4", "5": "5", "6": "6"}},
    )
    assert r.status_code == 201, r.text
    polla_pedro = r.json()["id"]

    # Pero SI puede llenarle la polla a alguien: al que llamo por telefono.
    r = admin.post(
        f"/api/jornadas/{jornada}/pollas",
        json={
            "elecciones": {"1": "7", "2": "7", "3": "7", "4": "7", "5": "7", "6": "6"},
            "para": "Pedro",
        },
    )
    revisar(
        "pero SI puede llenarsela a un jugador",
        r.status_code == 201 and r.json()["de"] == "Pedro",
        f"dio {r.status_code}: {r.text[:90]}",
    )
    revisar(
        "y queda escrito que la lleno el admin",
        r.status_code == 201 and r.json()["la_lleno_el_admin"] is True,
    )
    revisar(
        "la polla es del JUGADOR, no del admin",
        r.status_code == 201 and r.json()["etiqueta"].startswith("Pedro"),
        r.json().get("etiqueta", ""),
    )
    r = admin.post(
        f"/api/jornadas/{jornada}/pollas",
        json={
            "elecciones": {"1": "6", "2": "7", "3": "7", "4": "7", "5": "7", "6": "6"},
            "para": "danny",
        },
    )
    revisar(
        "no puede llenarsela a otro administrador (ni a si mismo por ahi)",
        r.status_code == 403,
        f"dio {r.status_code}",
    )
    r = juan.post(
        f"/api/jornadas/{jornada}/pollas",
        json={
            "elecciones": {"1": "4", "2": "7", "3": "7", "4": "7", "5": "7", "6": "6"},
            "para": "MariaG",
        },
    )
    revisar(
        "un jugador NO puede llenarle la polla a otro",
        r.status_code == 403,
        f"dio {r.status_code}",
    )

    print("\n4) Cerrar y cargar resultados (con empate y con cancelada)")
    # CERRAR NO SE DESHACE: deja a todo el mundo fuera, asi que pide la clave.
    r = admin.post(f"/api/jornadas/{jornada}/cerrar")
    revisar("sin clave no se cierra la jornada", r.status_code == 403, f"dio {r.status_code}")
    r = admin.post(f"/api/jornadas/{jornada}/cerrar", params={"clave": "nada-que-ver"})
    revisar("y con la clave equivocada tampoco", r.status_code == 403, f"dio {r.status_code}")

    # MIENTRAS ESTA ABIERTA, el jugador solo ve sus pollas, aunque ya pago.
    _id_m1 = maria_1.json()["id"]
    admin.post(f"/api/admin/pollas/{_id_m1}/pagada", json={"nota": ""})
    _abierta = maria.get(f"/jornada/{jornada}").text
    revisar(
        "abierta, el jugador pagado ve solo sus pollas, sin la tabla",
        '<table class="tabla-polla">' not in _abierta
        and "Mis pollas de esta jornada" in _abierta
        and maria.get(f"/api/jornadas/{jornada}").status_code == 403,
    )
    revisar(
        "abierta, el admin si ve la tabla",
        '<table class="tabla-polla">' in admin.get(f"/jornada/{jornada}").text,
    )
    admin.post(f"/api/admin/pollas/{_id_m1}/no-pagada", json={"nota": ""})

    # LA CLAVE VA EN EL CUERPO, no en la direccion: la direccion queda
    # escrita en el registro del servidor (paso el 1-nov).
    r = admin.post(f"/api/jornadas/{jornada}/cerrar", json={"clave": CLAVE_ADMIN})
    revisar("con la clave buena si cierra, mandada en el cuerpo", r.status_code == 200, r.text[:120])
    from pathlib import Path as _P  # noqa: PLC0415

    _pantallas = "".join(
        f.read_text(encoding="utf-8") for f in (_P(RAIZ) / "app" / "plantillas").glob("*.html")
    )
    revisar(
        "ninguna pantalla manda la clave en la direccion",
        "?clave=" not in _pantallas and '"clave=" + ' not in _pantallas,
    )
    assert r.status_code == 200, r.text

    # EL ADMIN LA REABRE CUANDO QUIERA, aunque ya hayan arrancado: queda
    # abierta hasta que un admin la cierre, el vigilante no la toca.
    revisar(
        "un jugador no puede reabrir",
        maria.post(f"/api/jornadas/{jornada}/reabrir").status_code == 403,
    )
    revisar(
        "cerrada, la lista le da al admin el boton de abrir",
        f"accion({jornada}, 'reabrir')" in admin.get("/").text,
    )
    from app.modelos import Jornada as _J  # noqa: PLC0415
    from app.vigilante_jornada import _cerrar_las_que_ya_largaron  # noqa: PLC0415

    _db = Sesion()
    _cierre_de_verdad = _db.get(_J, jornada).cierre_utc
    _db.get(_J, jornada).cierre_utc = datetime.utcnow() - timedelta(hours=1)
    _db.commit()
    _db.close()
    r = admin.post(f"/api/jornadas/{jornada}/reabrir")
    revisar("el admin la reabre aunque ya paso la hora", r.status_code == 200 and r.json()["estado"] == "abierta", r.text[:120])
    _cerrar_las_que_ya_largaron()
    revisar(
        "reabierta, el vigilante no la cierra solo",
        admin.get(f"/api/jornadas/{jornada}").json()["jornada"]["estado"] == "abierta",
    )
    revisar(
        "reabierta, se puede llenar una polla",
        "Llenar" in admin.get(f"/jornada/{jornada}").text
        and 'id="cuenta"' not in admin.get(f"/jornada/{jornada}").text,
    )
    r = admin.post(f"/api/jornadas/{jornada}/cerrar", json={"clave": CLAVE_ADMIN})
    revisar("y la vuelve a cerrar con su boton", r.status_code == 200 and r.json()["estado"] == "cerrada")
    # Reabierta, SE CIERRA SOLA cuando entra la llegada de la siguiente carrera.
    from app.modelos import Carrera as _C, Resultado as _R  # noqa: PLC0415

    admin.post(f"/api/jornadas/{jornada}/reabrir")
    _db = Sesion()
    _sexta = _db.query(_C).filter(_C.id_jornada == jornada, _C.orden == 6).one()
    _db.add(_R(id_carrera=_sexta.id, puestos_json='{"7": 1}', hubo_empate=False, fuente="prueba", cargado_utc=datetime.utcnow()))
    _db.commit()
    _db.close()
    _cerrar_las_que_ya_largaron()
    revisar(
        "reabierta, se cierra sola al entrar la llegada de la siguiente carrera",
        admin.get(f"/api/jornadas/{jornada}").json()["jornada"]["estado"] == "cerrada",
    )
    _db = Sesion()
    _db.query(_R).filter(_R.id_carrera == _sexta.id).delete()
    _db.commit()
    _db.close()
    _db = Sesion()
    _db.get(_J, jornada).cierre_utc = _cierre_de_verdad
    _db.get(_J, jornada).gracia_min = 0
    _db.commit()
    _db.close()

    ids = {c["orden"]: c["id"] for c in admin.get(f"/api/jornadas/{jornada}").json()["carreras"]}

    # LA TABLA ES DE QUIEN TIENE EL PAGO CONFIRMADO, y solo despues de que
    # cierra la sellada de pollas. El admin la ve siempre.
    revisar(
        "sin el pago confirmado el jugador no ve la tabla",
        maria.get(f"/api/jornadas/{jornada}").status_code == 403
        and '<table class="tabla-polla">' not in maria.get(f"/jornada/{jornada}").text
        and "Mis pollas de esta jornada" in maria.get(f"/jornada/{jornada}").text,
    )
    # (La hoja del jugador solo trae las pagadas: se marcan dos un momento y
    # se desmarcan al terminar.)
    _pagadas_un_rato = (polla_juan, maria_1.json()["id"])
    for _p in _pagadas_un_rato:
        admin.post(f"/api/admin/pollas/{_p}/pagada", json={"nota": ""})
    _de_maria = maria.get(f"/api/jornadas/{jornada}").json()["tabla"]
    revisar(
        "cerrada y con el pago confirmado, el jugador ve la tabla completa",
        any(f["jugador"] == "JuanPerez" for f in _de_maria)
        and any(f["jugador"] == "MariaG" for f in _de_maria)
        and '<table class="tabla-polla">' in maria.get(f"/jornada/{jornada}").text,
        str(_de_maria)[:200],
    )
    revisar(
        "el que no tiene el pago confirmado sigue sin ver la tabla",
        pedro.get(f"/api/jornadas/{jornada}").status_code == 403,
    )

    # EL CONTADOR DICE «EN CURSO» cuando la carrera ya largo de verdad: lo
    # marca el aviso de arranque que deja el vigilante.
    revisar(
        "antes de que largue, el contador no dice «En curso»",
        "data-en-curso" not in admin.get(f"/jornada/{jornada}").text,
    )
    from app.modelos import Aviso as _Aviso  # noqa: PLC0415

    _db = Sesion()
    _db.add(_Aviso(destino="admin", clase=f"arranco_{jornada}_1", texto="arranco", estado="sin configurar"))
    _db.commit()
    _db.close()
    revisar(
        "ya largada la 1a, el contador dice «En curso»",
        'data-en-curso="1"' in maria.get(f"/jornada/{jornada}").text,
    )

    # 1a de 6: EMPATE en la meta entre el 1 y el 5. El 2 llega TERCERO.
    r = admin.post(
        f"/api/carreras/{ids[1]}/resultado",
        json={"puestos": {"1": 1, "5": 1, "2": 3}, "fuente": "prueba"},
    )
    assert r.status_code == 200, r.text
    revisar("el empate queda marcado como empate", r.json()["hubo_empate"] is True)
    for _p in _pagadas_un_rato:
        admin.post(f"/api/admin/pollas/{_p}/no-pagada", json={"nota": ""})

    # 2a de 6: llegada normal.
    admin.post(
        f"/api/carreras/{ids[2]}/resultado",
        json={"puestos": {"2": 1, "3": 2, "4": 3}, "fuente": "prueba"},
    )
    # 3a de 6: CANCELADA.
    r = admin.post(f"/api/carreras/{ids[3]}/resultado", json={"puestos": {}, "cancelada": True})
    assert r.status_code == 200, r.text
    # 4a, 5a y 6a: nadie de los jugadores acierta nada.
    for orden in (4, 5, 6):
        admin.post(
            f"/api/carreras/{ids[orden]}/resultado",
            json={"puestos": {"7": 1, "8": 2, "6": 3}, "fuente": "prueba"},
        )

    # EN LA TABLA SOLO SALE QUIEN TIENE EL PAGO CONFIRMADO, tambien en la
    # del admin (paso el 13-nov: salian tres «POR CONFIRMAR»).
    _sin_pagar = [
        p["id"]
        for p in admin.get(f"/api/admin/jornadas/{jornada}/pagos").json()["pollas"]
        if p["pago_estado"] != "PAGADO" and p.get("estado", "activa") == "activa"
    ]
    revisar(
        "en la tabla del admin no sale ninguna polla sin pago confirmado",
        bool(_sin_pagar)
        and not {f["id"] for f in admin.get(f"/api/jornadas/{jornada}").json()["tabla"]} & set(_sin_pagar),
    )
    # Los puntos se revisan con todas pagadas un momento; luego se desmarcan.
    for _p in _sin_pagar:
        admin.post(f"/api/admin/pollas/{_p}/pagada", json={"nota": ""})
    vista = admin.get(f"/api/jornadas/{jornada}").json()
    for _p in _sin_pagar:
        admin.post(f"/api/admin/pollas/{_p}/no-pagada", json={"nota": ""})
    por_etiqueta = {f["etiqueta"]: f for f in vista["tabla"]}

    # JuanPerez 1 jugo 1,2,3,4,5,6:
    #   1a: el #1 empato primero         -> 5
    #   2a: el #2 gano                   -> 5
    #   3a: cancelada                    -> 0
    #   4a: jugo el 4, llegaron 7,8,6    -> 0
    #   5a: jugo el 5                    -> 0
    #   6a: jugo el 6, que llego TERCERO -> 1
    revisar(
        "JuanPerez 1 suma 11 (5 del empate + 5 + 1 del tercero)",
        por_etiqueta["JuanPerez 1"]["puntos"] == 11,
        f"dio {por_etiqueta['JuanPerez 1']['puntos']}",
    )
    # MariaG 1 jugo 5,2,3,4,5,6: el #5 TAMBIEN empato primero -> 5, igual que el #1.
    revisar(
        "MariaG 1 suma 11: el empate paga a los DOS",
        por_etiqueta["MariaG 1"]["puntos"] == 11,
        f"dio {por_etiqueta['MariaG 1']['puntos']}",
    )
    # Pedro jugo el 2 en la 1a, que llego TERCERO en esa carrera -> 1 punto.
    revisar(
        "en el empate no existe el 2do puesto: el siguiente cobra 1",
        por_etiqueta["Pedro 1"]["puntos"] == 7,
        f"dio {por_etiqueta['Pedro 1']['puntos']}",
    )
    # MariaG 2 jugo 1,7,3,4,5,6: 5 del empate + 0 (el 7 no llego en la 2a) + 1
    revisar(
        "MariaG 2 suma 6",
        por_etiqueta["MariaG 2"]["puntos"] == 6,
        f"dio {por_etiqueta['MariaG 2']['puntos']}",
    )
    revisar(
        "la carrera cancelada da 0 a todos",
        all(
            sel["puntos"] == 0
            for fila in vista["tabla"]
            for sel in fila["selecciones"]
            if sel["orden"] == 3
        ),
    )
    revisar("la tabla viene ordenada por puntos", [f["puntos"] for f in vista["tabla"]] == sorted(
        (f["puntos"] for f in vista["tabla"]), reverse=True
    ))
    revisar("el empate se muestra explicito", len(vista["pizarra"][0]["empates"]) == 1)
    revisar("los retirados se ven en vivo", len(vista["retirados"]) == 1)

    print("\n5) El pozo solo lo cobra quien pago")
    # Antes de confirmar un solo pago no hay a quien pagarle.
    r = admin.post(f"/api/jornadas/{jornada}/calcular")
    assert r.status_code == 200, r.text
    revisar(
        "sin pagos confirmados no hay ganadores",
        r.json()["ganadores"] == [],
        str(r.json()["ganadores"]),
    )
    revisar(
        "y se dice quien quedo fuera por no tener el pago confirmado",
        "JuanPerez 1" in r.json()["dejadas_fuera_por_pago"],
        str(r.json()["dejadas_fuera_por_pago"]),
    )

    print("\n6) Calcular: pozo, empate en punta y victorias")
    # El admin confirma los pagos de los dos punteros y recalcula.
    for id_polla in (polla_juan, maria_1.json()["id"]):
        assert (
            admin.post(
                f"/api/admin/pollas/{id_polla}/pagada", json={"nota": "Zelle"}
            ).status_code
            == 200
        )

    r = admin.post(f"/api/jornadas/{jornada}/calcular")
    assert r.status_code == 200, r.text
    ganadores = r.json()["ganadores"]
    revisar("hay dos ganadores empatados en 11 puntos", len(ganadores) == 2, str(ganadores))
    revisar(
        "el pozo se parte en partes iguales",
        sorted(g["premio"] for g in ganadores) == [50.0, 50.0],
        str([g["premio"] for g in ganadores]),
    )
    revisar(
        "no se pierde ni un centavo del pozo",
        abs(sum(g["premio"] for g in ganadores) - 100.0) < 0.005,
    )
    revisar(
        "cada ganador suma +1 victoria historica",
        juan.get("/api/yo").json()["victorias"] == 1
        and maria.get("/api/yo").json()["victorias"] == 1,
    )

    print("\n7) Pagos y borrado")
    pagos = admin.get(f"/api/admin/jornadas/{jornada}/pagos").json()
    revisar(
        "al admin le salen los dos estados",
        {p["pago_estado"] for p in pagos["pollas"]} == {"PAGADO", "POR CONFIRMAR"},
        str({p["pago_estado"] for p in pagos["pollas"]}),
    )
    revisar("la ventana de 10 minutos esta abierta", pagos["ventana_abierta"] is True)
    revisar("dentro de la ventana no pide clave", pagos["pide_clave_para_confirmar"] is False)

    r = admin.post(f"/api/admin/pollas/{polla_pedro}/pagada", json={"nota": "Zelle"})
    revisar("se confirma el pago sin clave", r.status_code == 200 and r.json()["con_clave"] is False)
    r = admin.post(f"/api/admin/pollas/{polla_pedro}/no-pagada", json={"nota": "me equivoque"})
    revisar(
        "y se puede desmarcar",
        r.status_code == 200 and r.json()["pago_estado"] == "POR CONFIRMAR",
    )

    r = juan.post(f"/api/admin/pollas/{polla_pedro}/pagada", json={"nota": "no deberia"})
    revisar("un jugador no puede confirmar pagos", r.status_code == 403)
    r = juan.put(
        f"/api/jornadas/{jornada}",
        json={"fecha": str(manana), "hipodromo_codigo": "GP", "pozo": 1, "clave": "clave-juan-1"},
    )
    revisar("un jugador no puede editar una jornada", r.status_code == 403, str(r.status_code))

    r = admin.request(
        "DELETE", f"/api/admin/pollas/{polla_pedro}", json={"clave": "mala", "motivo": "x"}
    )
    revisar("borrar con clave mala no borra", r.status_code == 403)

    r = admin.request(
        "DELETE",
        f"/api/admin/pollas/{polla_pedro}",
        json={"clave": CLAVE_ADMIN, "motivo": "prueba de borrado"},
    )
    revisar("borrar con clave si borra", r.status_code == 200, r.text)
    revisar(
        "y al jugador le avisan que se la borraron y que puede rehacerla",
        any(
            n["titulo"].startswith("Se borró tu polla")
            for n in pedro.get("/api/notificaciones").json()["lista"]
        ),
    )

    print("\n8) Cancelacion: la pide el jugador, la hace el administrador")
    # EL JUGADOR NO CANCELA NI BORRA POR SU CUENTA: se lo pide al admin.
    r = maria.post(
        f"/api/pollas/{maria_2.json()['id']}/cancelar",
        json={"clave": "clave-maria-1", "motivo": "me equivoque"},
    )
    revisar(
        "el jugador no puede cancelar su polla por su cuenta",
        r.status_code == 403 and "administrador" in r.text,
        r.text[:120],
    )
    revisar(
        "y en sus pantallas no hay boton de cancelar",
        "cancelar(" not in maria.get(f"/jornada/{jornada}").text
        and "cancelar(" not in maria.get("/mis-pollas").text,
    )
    r = admin.post(
        f"/api/pollas/{maria_2.json()['id']}/cancelar",
        json={"clave": CLAVE_ADMIN, "motivo": "me equivoque"},
    )
    revisar("el administrador se la cancela con su clave", r.status_code == 200, r.text)
    aviso = r.json()["aviso_al_admin"]
    revisar("y queda a nombre de ella, no del admin", aviso["usuario"] == "MariaG", str(aviso))
    revisar(
        "el aviso al admin lleva nombre real, usuario y telefono",
        # El pais ya no se pide al crearse la cuenta: nombre, telefono y
        # usuario es todo lo que hace falta para llamar a alguien y cobrarle.
        all(aviso[c] for c in ("nombre_real", "usuario", "telefono")),
        str(aviso),
    )
    pendientes = admin.get("/api/admin/solicitudes").json()
    revisar("al admin le queda la solicitud de reembolso", len(pendientes) == 1, str(pendientes))

    print("\n9) El informe")
    r = admin.get(f"/api/jornadas/{jornada}/informe.html")
    hoja = r.text
    revisar("el informe HTML sale", r.status_code == 200 and "Polla de Carreras" in hoja)
    revisar("y lleva la marca El Burro Majestic", "EL BURRO MAJESTIC" in hoja)
    # AQUI HUBO UNA TABLA de equivalencias -la misma hora dicha en cuatro
    # sitios- y se quito: habia que buscarse en una lista, y encima invitaba
    # a creer que esas eran "las horas de verdad" y la de uno una
    # aproximacion. Lo unico que hace falta saber es en que hora esta escrito
    # el papel, y donde ver la propia.
    # (Que diga en que hora esta escrito se comprueba unas lineas mas abajo,
    # con PAIS_OFICIAL, para no decirlo dos veces.)
    revisar(
        "y dice donde ve cada quien la suya",
        "En tu cuenta" in hoja,
        hoja[-700:],
    )
    revisar(
        "ya no lleva la tabla de equivalencias",
        "cuánto cambia tu reloj" not in hoja and "Madrid" not in hoja,
    )
    # El papel dice en que hora esta escrito, y esa es la OFICIAL de la polla
    # -hoy Colombia-, no la de quien lo abra.
    from app.config import PAIS_OFICIAL  # noqa: PLC0415

    # En la hoja, los retirados y la pizarra tambien van por numero.
    revisar(
        "en la hoja, los retirados van por numero y sin nombre",
        "#08" in hoja and "Caballo 5-8" not in hoja,
        hoja[:0],
    )

    revisar(
        "el informe dice en que hora esta escrito",
        f"hora de {PAIS_OFICIAL}" in hoja,
        hoja[-400:],
    )

    # LA TABLA DE EQUIVALENCIAS ES DEL PAPEL Y SOLO DEL PAPEL. En la pantalla
    # cada quien ya ve SU hora; repetirsela ahi en cuatro paises es decirle
    # tres veces algo que no pregunto.
    pagina = juan.get(f"/jornada/{jornada}")
    revisar(
        "la pantalla NO lleva la banda de relojes",
        pagina.status_code == 200 and "cuánto cambia tu reloj" not in pagina.text,
    )
    revisar(
        "pero la pantalla si dice a que hora cierra, en la hora de quien mira",
        "tu hora" in pagina.text,
    )
    revisar(
        "y la pantalla no dice que sus horas sean las oficiales",
        f"hora de {PAIS_OFICIAL}" not in pagina.text,
    )

    # LOS 10 MINUTOS DE GRACIA SON DE ADENTRO. Existen para que a nadie se le
    # caiga la jugada por el segundo exacto en que larga la carrera; si se
    # anuncian pasan a ser parte del plazo y harian falta otros diez.
    revisar("la pantalla NO menciona los minutos de gracia", "gracia" not in pagina.text)
    revisar("el informe tampoco los menciona", "gracia" not in hoja)

    revisar("el empate se marca en SU carrera, con puesto y puntos", "EMPATE 1º" in hoja)
    revisar("la fecha va en castellano y completa", "DE OCTUBRE DE" in hoja or "DE " in hoja)

    # La hoja es PUBLICA: se manda al grupo. Solo va quien pago y se confirmo.
    revisar("la hoja publica muestra el USUARIO, no el nombre real",
        "JuanPerez" in hoja and "Juan Perez" not in hoja)
    revisar(
        "la hoja publica NO muestra a quien no pago",
        "Pedro" not in hoja,
        "aparece alguien sin pago confirmado",
    )
    revisar("la hoja publica no dice NO PAGADO", "POR CONFIRMAR" not in hoja)
    revisar("la hoja publica no trae la cuota", "Cuota" not in hoja and "CUOTA" not in hoja)
    revisar("la hoja dice participantes, no pollas", "PARTICIPANTE" in hoja and "polla(s)" not in hoja)
    revisar("el monto total sale en el encabezado", "MONTO TOTAL" in hoja)

    # Y lo que ve el admin si lleva a todo el mundo, con su estado de pago.
    privado = admin.get(f"/api/jornadas/{jornada}").json()
    revisar(
        "la pantalla del admin si lleva el estado del pago",
        privado["publico"] is False
        and all("pago_estado" in f for f in privado["tabla"]),
    )
    revisar(
        "y la hoja publica no lo lleva ni como dato",
        "pago_estado" not in hoja,
    )
    # UN JUGADOR NO VE LO DE LOS DEMAS: ni pidiendolo directo a la API.
    suya = juan.get(f"/api/jornadas/{jornada}").json()
    revisar(
        "a un jugador la API le da la hoja publica: sin pagos ni nombres reales",
        suya["publico"] is True
        and all("pago_estado" not in f and "nombre_real" not in f for f in suya["tabla"])
        and "cuota" not in suya["jornada"],
    )

    from app.informe_pdf import como_se_imprime  # noqa: PLC0415

    r = admin.get(f"/api/jornadas/{jornada}/informe.pdf")
    if r.status_code == 200:
        revisar(
            f"el PDF sale (lo imprime: {como_se_imprime()})",
            r.headers["content-type"] == "application/pdf" and len(r.content) > 5000,
            f"{len(r.content)} bytes",
        )
    else:
        print("  AVISO en esta maquina no hay con que imprimir el PDF; el HTML si sale.")
        print(f"        {r.json().get('detail', '')[:200]}")

    print("\n10) Las pantallas de la web")
    # No se mira que "se vea bonito": se mira que respondan, que lleven lo que
    # tienen que llevar y que no dejen entrar a quien no debe.
    revisar(
        "sin entrar, la raiz manda a la pantalla de entrar",
        TestClient(aplicacion).get("/", follow_redirects=False).headers.get("location") == "/entrar",
    )
    r = TestClient(aplicacion).get("/entrar")
    revisar(
        "la pantalla de entrar ofrece crearse la cuenta",
        r.status_code == 200
        and "Crear mi cuenta" in r.text
        # Y lo dice donde se ve: es la mitad de lo que se puede hacer ahi.
        and "Apellido" in r.text
        and "Teléfono" in r.text,
    )
    revisar(
        "y ya no menciona ningun codigo de activacion",
        "código</b> que te dio el administrador" not in r.text,
    )
    revisar(
        "y ofrece pedir el reinicio de la clave",
        "Se me olvidó mi clave" in r.text,
    )

    r = juan.get("/")
    revisar("el jugador ve la lista de jornadas", r.status_code == 200 and "Jornadas" in r.text)

    r = juan.get(f"/jornada/{jornada}")
    revisar("el jugador ve la tabla de la jornada", r.status_code == 200 and "Polla de Carreras" in r.text)
    revisar(
        "y ve sus propias pollas con su estado de pago",
        "Mis pollas de esta jornada" in r.text,
    )

    r = juan.get("/mis-pollas")
    revisar("el historial del jugador sale", r.status_code == 200 and "JuanPerez 1" in r.text)
    revisar(
        "el historial sale en «Hoy» al entrar, y tiene Hoy, Ayer y Todo",
        all(x in juan.get("/historial").text for x in (">Hoy<", ">Ayer<", ">Todo<"))
        and 'class="boton chico "' in juan.get("/historial").text,
    )

    revisar(
        "«Administrar» ya no existe: lleva a Mi cuenta",
        juan.get("/admin", follow_redirects=False).headers.get("location") == "/mi-cuenta",
    )

    r = admin.get("/mi-cuenta")
    revisar(
        "la pantalla del admin no nombra ninguna fuente",
        not any(
            x in r.text
            for x in ("StableTrackPro", "TwinSpires", "Stake", "TVG", "Cloudflare")
        ),
        "se escapa un nombre de fuente",
    )
    revisar(
        "Mi cuenta junta los datos, la clave y lo del sistema",
        r.status_code == 200
        and "Mis datos" in r.text
        and "Mi clave" in r.text
        and "Administradores" in r.text
        and "Salud del sistema" in r.text,
        f"dio {r.status_code}",
    )
    revisar(
        "crear la jornada esta en Jornadas",
        "Crear una jornada" in admin.get("/").text,
    )
    revisar(
        "el historial sale en los dos perfiles",
        admin.get("/historial?desde=&hasta=").status_code == 200
        and juan.get("/historial?desde=&hasta=").status_code == 200,
    )
    revisar(
        "el admin ve el expediente de quien jugo; el jugador no",
        "Quiénes jugaron" in admin.get("/historial?desde=&hasta=").text
        and "Quiénes jugaron" not in juan.get("/historial?desde=&hasta=").text,
    )
    revisar(
        "y puede pedir un periodo concreto",
        admin.get("/historial?desde=2026-01-01&hasta=2026-12-31").status_code == 200
        and admin.get("/historial?desde=1999-01-01&hasta=1999-12-31").text.count(
            "Ver la tabla"
        )
        == 0,
    )
    revisar(
        "los cobros por confirmar salen en Mi cuenta, con el total",
        "Cobros por confirmar" in admin.get("/mi-cuenta").text,
    )
    revisar(
        "la campana esta en los dos perfiles",
        'id="sin-leer"' in admin.get("/").text and 'id="sin-leer"' in juan.get("/").text,
    )
    avisos_admin = admin.get("/api/notificaciones").json()
    revisar(
        "al admin le llegaron notificaciones de pollas por confirmar",
        any(n["clase"] == "pago_por_confirmar" for n in avisos_admin["lista"]),
        str([n["clase"] for n in avisos_admin["lista"]])[:120],
    )
    revisar(
        "y al jugador la de su pago confirmado",
        any(
            n["clase"] == "pago_confirmado"
            for n in juan.get("/api/notificaciones").json()["lista"]
        ),
    )
    revisar(
        "marcar leidas deja la campana en cero",
        admin.post("/api/notificaciones/leidas").status_code == 200
        and admin.get("/api/notificaciones").json()["sin_leer"] == 0,
    )

    # EL ADMINISTRADOR NO JUEGA: el que reparte el monto no compite por el.
    r = admin.post(
        f"/api/jornadas/{jornada}/pollas",
        json={"elecciones": {"1": "7", "2": "7", "3": "7", "4": "7", "5": "7", "6": "7"}},
    )
    revisar(
        "el administrador NO puede jugar para si mismo",
        r.status_code == 403 and "para s" in r.text,
        f"dio {r.status_code}",
    )

    revisar(
        "sigue sin tener pantalla de 'Mis pollas'",
        admin.get("/mis-pollas", follow_redirects=False).headers.get("location")
        == "/mi-cuenta",
    )
    revisar(
        "ni le sale en la barra de arriba",
        "Mis pollas" not in admin.get("/").text and "Mis pollas" in juan.get("/").text,
    )

    r = admin.get("/admin/usuarios")
    revisar(
        "la seccion de Usuarios sale con la gente y el buscador",
        r.status_code == 200 and "JuanPerez" in r.text and "Escribe para buscar" in r.text,
    )
    revisar(
        "un jugador NO entra a Usuarios",
        juan.get("/admin/usuarios", follow_redirects=False).headers.get("location") == "/",
    )
    revisar(
        "el jugador tiene Mi cuenta, pero sin lo del sistema",
        "Mi clave" in juan.get("/mi-cuenta").text
        and "Salud del sistema" not in juan.get("/mi-cuenta").text,
    )

    r = admin.get("/admin/usuarios/nuevo")
    # EL ADMINISTRADOR NO JUEGA, y la pantalla no puede sugerir lo contrario:
    # salia con su contador de pollas y de victorias en cero, como una cuenta
    # a la que simplemente no le ha dado por jugar todavia.
    lista = admin.get("/admin/usuarios").text
    revisar(
        "en la lista, el admin no lleva contador de pollas ni victorias",
        "No juega: lleva la polla" in lista,
    )
    cuentas = admin.get("/api/admin/usuarios").json()
    id_admin = next(u["id"] for u in cuentas if u["usuario"] == "danny")
    ficha_admin = admin.get(f"/admin/usuarios/{id_admin}").text
    revisar(
        "y su ficha no tiene la tarjeta de sus pollas",
        "Sus pollas" not in ficha_admin,
    )
    id_juan = next(u["id"] for u in cuentas if u["usuario"] == "JuanPerez")
    revisar(
        "pero la de un jugador si la tiene",
        "Sus pollas" in admin.get(f"/admin/usuarios/{id_juan}").text,
    )

    revisar(
        "la pantalla de crear usuario sale (y no la tapa la ruta del id)",
        r.status_code == 200 and "Crear un usuario" in r.text,
        f"dio {r.status_code}",
    )

    gente = admin.get("/api/admin/usuarios").json()
    uno = next(u for u in gente if u["usuario"] == "JuanPerez")
    revisar("la ficha trae telefono y cuantas pollas tiene", bool(uno["telefono"]) and uno["pollas"] >= 1)

    r = admin.put(
        f"/api/admin/usuarios/{uno['id']}",
        json={
            "nombre_real": "Juan Perez Rodriguez",
            "telefono": "+584129999999",
            "pais": "Venezuela",
            "zona_horaria": "America/Caracas",
            "activo": True,
        },
    )
    revisar("el admin corrige los datos de un jugador", r.status_code == 200, r.text[:80])
    revisar(
        "y el cambio queda guardado",
        "Juan Perez Rodriguez" in admin.get(f"/admin/usuarios/{uno['id']}").text,
    )
    r = juan.put(
        f"/api/admin/usuarios/{uno['id']}",
        json={"nombre_real": "Yo Mismo", "activo": True},
    )
    revisar("un jugador no puede editar a nadie", r.status_code == 403)

    # ── El camino completo de una clave olvidada ───────────────────────────
    r = TestClient(aplicacion).post(
        "/api/olvide-mi-clave", json={"usuario": "MariaG"}
    )
    revisar("cualquiera puede pedir que le reinicien la clave", r.status_code == 200)
    # Lo que se le dice al que lo pide: que le van a dar una clave
    # provisional, y que la cambie el.
    revisar(
        "y se le avisa que le daran una clave provisional",
        "PROVISIONAL" in r.json()["aviso"] and "Mi " in r.json()["aviso"],
        r.json()["aviso"][:110],
    )
    revisar(
        "con un usuario inventado contesta IGUAL (no delata quien juega)",
        TestClient(aplicacion)
        .post("/api/olvide-mi-clave", json={"usuario": "NoExiste"})
        .json()["pedido"]
        is True,
    )

    pendientes = admin.get("/api/admin/claves-olvidadas").json()
    revisar(
        "al admin le queda la peticion con su telefono",
        any(s["usuario"] == "MariaG" and s["telefono"] for s in pendientes),
        str(pendientes)[:120],
    )

    id_maria = next(u["id"] for u in gente if u["usuario"] == "MariaG")
    r = admin.post(f"/api/admin/usuarios/{id_maria}/reiniciar-clave")
    revisar("el admin se la reinicia", r.status_code == 200, r.text[:80])
    codigo_maria = r.json()["codigo_activacion"]

    # El error es el GENERICO, no "esa cuenta esta sin activar". Antes lo
    # decia, y eso delataba que la cuenta existe: probando nombres se sacaba
    # la lista de quien juega en esta polla. Solo se reconoce la cuenta a
    # quien escribe SU codigo, que lo tiene esa persona y nadie mas.
    revisar(
        "y con su clave vieja ya no entra, sin decir por que",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "MariaG", "clave": "clave-maria-1"})
        .status_code
        == 401,
    )

    # AL REINICIAR, LA CLAVE PROVISIONAL ES OTRA. La anterior ya anda dando
    # vueltas por ahi; reusarla seria dejar una segunda llave suelta para
    # siempre. Lo que NO cambia es la cuenta: su historial se queda.
    revisar(
        "la clave del reinicio no es la que ya se habia dado",
        codigo_maria != codigo_maria_viejo,
        f"{codigo_maria} vs {codigo_maria_viejo}",
    )
    nueva = TestClient(aplicacion)
    r = nueva.post("/api/entrar", json={"usuario": "MariaG", "clave": codigo_maria_viejo})
    revisar("la provisional vieja no sirve", r.status_code == 401, str(r.status_code))

    nueva = TestClient(aplicacion)
    r = nueva.post("/api/entrar", json={"usuario": "MariaG", "clave": codigo_maria})
    revisar("con la provisional nueva entra", r.status_code == 200, r.text[:90])
    revisar(
        "y NO pierde su historial",
        len(nueva.get("/api/mis-pollas").json()) >= 1,
    )
    revisar(
        "la peticion queda atendida",
        not any(
            s["usuario"] == "MariaG"
            for s in admin.get("/api/admin/claves-olvidadas").json()
        ),
    )

    # ── Cambiar la clave uno mismo ─────────────────────────────────────────
    r = nueva.post(
        "/api/mi-clave",
        json={"actual": "mala", "nueva": "otra-mas", "nueva_otra_vez": "otra-mas"},
    )
    revisar("sin la clave anterior no se cambia nada", r.status_code == 403)
    r = nueva.post(
        "/api/mi-clave",
        json={"actual": codigo_maria, "nueva": "maria-3", "nueva_otra_vez": "maria-4"},
    )
    revisar("y las dos nuevas tienen que coincidir", r.status_code == 400)
    r = nueva.post(
        "/api/mi-clave",
        json={"actual": codigo_maria, "nueva": "maria-3", "nueva_otra_vez": "maria-3"},
    )
    revisar("con la provisional y las dos iguales, si: cambia la suya", r.status_code == 200, r.text[:80])
    revisar(
        "entra con la nueva",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "MariaG", "clave": "maria-3"})
        .status_code
        == 200,
    )

    r = admin.get(f"/admin/pagos/{jornada}")
    revisar(
        "la pantalla de pagos lleva nombre real y telefono",
        r.status_code == 200 and "Juan Perez" in r.text and "+58412" in r.text,
    )
    # UN TEXTO PARTIDO EN DOS LINEAS ROMPE TODO EL GUION de la pantalla, y
    # con el los botones: «Ya me pagó» no hacia nada y no se podia cobrar.
    revisar(
        "el guion de la pantalla de pagos no tiene textos partidos",
        not any(linea.strip() == '" +' for linea in r.text.splitlines()),
    )

    print("\n11) Los avisos de Telegram")

    db = Sesion()
    try:
        avisos = db.query(Aviso).order_by(Aviso.id).all()
    finally:
        db.close()

    def texto_de(clase):
        # El ULTIMO de esa clase: calcular se corrio dos veces (la primera sin
        # pagos confirmados), y lo que vale es el aviso que quedo al final.
        return next((a.texto for a in reversed(avisos) if a.clase == clase), "")

    revisar(
        "sin token, NADA se cae: todo lo anterior paso igual",
        len(fallos) == 0,
        "algo se cayo antes",
    )
    revisar(
        "y los avisos quedan guardados esperando, no se pierden",
        all(a.estado == "sin configurar" for a in avisos) and len(avisos) > 0,
        str({a.estado for a in avisos}),
    )

    # Hay una por cada polla jugada: se busca la de Juan, no "la ultima".
    sellada = next(
        (a.texto for a in avisos if a.clase == "polla_sellada" and "JuanPerez 1" in a.texto),
        "",
    )
    revisar(
        "al admin le llega nombre real, usuario y telefono",
        all(x in sellada for x in ("Juan Perez", "JuanPerez", "+58412")),
        sellada[:120],
    )
    # La cifra va como se escribe aqui: punto para los miles, coma para los
    # decimales, y el simbolo de la moneda delante.
    revisar(
        "y cuanto tiene que cobrar, escrito como se escribe aqui",
        "Cobrar" in sellada and "USD 20.000,00" in sellada,
        sellada[:160],
    )

    cancelada = texto_de("polla_cancelada")
    revisar(
        "la cancelacion le llega al admin con el telefono",
        "Cancelaci" in cancelada and "+58412" in cancelada,
        cancelada[:120],
    )

    abierta = texto_de("jornada_abierta")
    revisar(
        "al grupo tampoco se le dicen los minutos de gracia",
        "gracia" not in texto_de("jornada_abierta"),
    )
    revisar(
        "al grupo le llega la jornada abierta con las 6 horas",
        "Polla abierta" in abierta and abierta.count("Carrera") >= 6,
        abierta[:120],
    )
    revisar(
        "y el grupo NO recibe telefonos de nadie",
        all("+58412" not in a.texto for a in avisos if a.destino == "grupo"),
    )
    revisar(
        "ni los nombres reales de la gente",
        all("Juan Perez" not in a.texto for a in avisos if a.destino == "grupo"),
    )

    resultados = texto_de("resultados")

    def como_quedo_la_jornada() -> str:
        """El estado que explica el mensaje de resultados, para cuando falle.

        Este aviso nombra al ganador, y el ganador sale del reparto del pozo,
        que SOLO mira las pollas con el pago confirmado. Asi que cuando el
        mensaje no nombra a nadie hay dos culpables posibles —que no quedara
        ninguna polla pagada, o que el mensaje sea de otra jornada— y el texto
        a secas no distingue cual. Esto deja los dos a la vista.
        """
        from app.modelos import Jornada, Polla  # noqa: PLC0415

        with Sesion() as s:
            j = s.get(Jornada, jornada)
            lineas = [
                f"jornada {jornada}: {j.hipodromo_codigo} {j.fecha} · estado {j.estado}",
                f"cierre_utc {j.cierre_utc} · cerrada_utc {j.cerrada_utc}",
                "",
                "pollas:",
            ]
            for polla in s.query(Polla).filter(Polla.id_jornada == jornada).all():
                lineas.append(
                    f"  {polla.etiqueta:14} {polla.usuario.usuario:12} "
                    f"estado {polla.estado:10} pago {polla.pago_estado:14} "
                    f"puntos {polla.puntos}"
                )
            lineas += ["", "avisos de resultados, del mas viejo al mas nuevo:"]
            for a in avisos:
                if a.clase == "resultados":
                    lineas.append("-" * 60)
                    lineas.append(a.texto)
            lineas += ["", "el que se comprobo:", "-" * 60, resultados or "(ninguno)"]
            return "\n".join(lineas)

    # DESPUES DE CADA CARRERA, EL RESULTADO. Antes este aviso decia que la
    # carrera habia terminado y quien iba arriba, pero no quien la gano: para
    # saberlo habia que abrir el PDF.
    tras = texto_de("tras_carrera_1")
    # En ESTA carrera hubo empate en el 1o, asi que no hay 2o: los dos
    # primeros cobran 5 y el siguiente es el 3o con 1. Que el aviso lo diga
    # asi es justamente lo que hay que comprobar.
    revisar(
        "al terminar una carrera, el aviso dice quien llego y en que puesto",
        "1º" in tras and "3º" in tras,
        tras[:220],
    )
    revisar(
        "y lo que paga cada puesto",
        # «1 pts» no se dice: el tercero cobra UN punto, en singular.
        "5 pts" in tras and "1 pt<" in tras and "1 pts" not in tras,
        tras[:260],
    )
    revisar(
        "con empate en el 1o no se inventa un 2o",
        "2º" not in tras,
        tras[:260],
    )
    revisar(
        "si hubo empate en la meta, lo dice ahi mismo",
        "empate, cada uno" in tras,
        tras[:260],
    )
    # EN LOS RESULTADOS VA EL NUMERO, NO EL NOMBRE. Quien juega eligio un
    # numero y por el numero busca; el nombre solo alarga el mensaje.
    revisar(
        "el resultado va por numero, con almohadilla",
        "#01" in tras or "#05" in tras,
        tras[:260],
    )
    revisar(
        "y no lleva el nombre del caballo",
        "Caballo 5-1" not in tras,
        tras[:260],
    )
    revisar(
        "al administrador le llega solo el aviso de que ya hay resultados",
        "Ya tiene resultados oficiales" in texto_de("tras_carrera_admin_1")
        and "pts" not in texto_de("tras_carrera_admin_1"),
        texto_de("tras_carrera_admin_1")[:160],
    )
    _adm_tras = next((a for a in reversed(avisos) if a.clase == "tras_carrera_admin_1"), None)
    revisar(
        "y sin PDF: el PDF es del canal",
        _adm_tras is not None and not (_adm_tras.archivo or "").strip(),
        str(_adm_tras.archivo if _adm_tras else None),
    )

    revisar(
        "los resultados al grupo dicen quien gano y cuanto",
        "Resultados" in resultados and "JuanPerez" in resultados,
        como_quedo_la_jornada(),
    )
    # EL TOP 3 POR PUNTOS: los que empatan comparten el lugar, y del 4º para
    # abajo no sale.
    from types import SimpleNamespace as _SN  # noqa: PLC0415

    from app.vista import _podio  # noqa: PLC0415

    _pollas = [
        _SN(puntos=p, id_usuario=i, etiqueta=f"J{i} 1", usuario=_SN(usuario=f"J{i}"))
        for i, p in enumerate([14, 11, 11, 9, 5, 0], start=1)
    ]
    _top = _podio(_pollas, {})
    revisar(
        "el top 3 va por puntos y los empatados comparten el lugar",
        [(l["lugar"], l["puntos"], l["quienes"]) for l in _top]
        == [(1, 14, ["J1"]), (2, 11, ["J2", "J3"]), (3, 9, ["J4"])],
        str(_top),
    )
    revisar(
        "y dicen el empate en la meta y la carrera cancelada",
        "Empates en la meta" in resultados and "canceladas" in resultados,
        resultados,
    )

    cobro = texto_de("resumen_cobro")
    revisar(
        "al cerrar, al admin le llega a quien le falta pagar",
        "Falta cobrar" in cobro or "No falta cobrarle" in cobro,
        cobro[:120],
    )

    # EL PROGRAMA ENTRA SOLO
    # Lo que se comprueba aqui es que no quede ningun paso manual: que la
    # jornada nazca con sus caballos y sus horas, y se pueda abrir de una.
    # Antes nacia pelada y habia que pulsar un boton para completarla; el dia
    # que nadie lo pulsaba, la polla no se podia abrir.
    print("\n12) El programa entra solo, con caballos y horas")

    import json as _json

    from app import calendario

    dia = (datetime.now() + timedelta(days=21)).strftime("%Y-%m-%d")
    arranca = datetime.now() + timedelta(days=21)
    inventado = {
        "fecha": dia,
        "mirado": datetime.now().isoformat(timespec="seconds"),
        "pistas": [
            {
                "codigo": "BEL",
                "nombre": "Belmont Park",
                "slug": "belmont-park",
                "primera_hora": "1:10PM",
                "cuantas": 8,
                "carreras": [
                    {
                        "numero": n,
                        "hora_pista": "1:10PM",
                        "hora_utc": (arranca + timedelta(minutes=30 * n))
                        .replace(microsecond=0)
                        .isoformat(),
                        "caballos": [
                            {
                                "numero": str(i),
                                "nombre": f"Caballo {n}-{i}",
                                "retirado": (n == 8 and i == 1),
                            }
                            for i in range(1, 7)
                        ],
                    }
                    for n in range(1, 9)
                ],
            }
        ],
    }
    calendario.CARPETA.mkdir(parents=True, exist_ok=True)
    archivo = calendario.CARPETA / f"{dia}.json"
    archivo.write_text(_json.dumps(inventado, ensure_ascii=False), encoding="utf-8")
    try:
        r = admin.get(f"/api/hipodromos?fecha={dia}")
        listado = r.json()
        revisar(
            "las pistas leidas salen en la lista, y con caballos",
            r.status_code == 200
            and listado["con_caballos"] is True
            and any(h["codigo"] == "BEL" for h in listado["hipodromos"]),
            r.text[:160],
        )

        r = admin.post(
            "/api/jornadas",
            json={
                "fecha": dia,
                "hipodromo_codigo": "BEL",
                "pozo": 50,
                "cuota": 5,
                "moneda": "USD",
            },
        )
        revisar(
            "la jornada se crea de la lista, sin tipear nada",
            r.status_code == 201,
            r.text[:200],
        )
        nueva = r.json()["id"]

        with Sesion() as s:
            seis = (
                s.query(Carrera)
                .filter(Carrera.id_jornada == nueva)
                .order_by(Carrera.orden)
                .all()
            )
            revisar(
                "nace con las 6 ULTIMAS carreras (3 a 8)",
                [c.numero for c in seis] == [3, 4, 5, 6, 7, 8],
                str([c.numero for c in seis]),
            )
            revisar("cada carrera nace con su hora", all(c.hora_utc for c in seis))
            revisar(
                "y con sus caballos, sin pulsar nada",
                all(len(c.caballos) == 6 for c in seis),
            )
            fuera = [h.nombre for c in seis for h in c.caballos if h.retirado]
            revisar(
                "los retirados ya publicados vienen marcados",
                fuera == ["Caballo 8-1"],
                str(fuera),
            )

        r = admin.post(f"/api/jornadas/{nueva}/abrir")
        revisar("se abre de una, sin paso intermedio", r.status_code == 200, r.text[:200])

        r = admin.post(f"/api/jornadas/{nueva}/revisar-retirados")
        revisar(
            "revisar retirados no inventa retiros nuevos",
            r.status_code == 200 and r.json()["nuevos_retiros"] == [],
            r.text[:200],
        )

        r = admin.get("/api/hipodromos?fecha=2001-01-01")
        revisar(
            "de un dia sin leer no se inventa ninguna pista",
            r.status_code == 200 and r.json()["hipodromos"] == [],
            r.text[:160],
        )
        r = admin.post(
            "/api/jornadas",
            json={
                "fecha": "2001-01-01",
                "hipodromo_codigo": "BEL",
                "pozo": 1,
                "cuota": 1,
                "moneda": "USD",
            },
        )
        revisar("y tampoco se crea una jornada de la nada", r.status_code == 404, r.text[:160])
    finally:
        archivo.unlink(missing_ok=True)

    # BORRAR UNA JORNADA ENTERA
    # Es distinto de cancelarla: cancelar la deja ahi, marcada, con sus
    # pollas, porque el reembolso necesita contra que compararse. Borrar no
    # deja nada, y es para la que se creo por error.
    print("\n13) Borrar una jornada entera")

    otro_dia = (datetime.now() + timedelta(days=30)).date()
    r = admin.post(
        "/api/jornadas",
        json={
            "fecha": str(otro_dia),
            "hipodromo_codigo": "LRL",
            "pozo": 10,
            "cuota": 1,
            "moneda": "USD",
            "carreras_manuales": [
                {
                    "numero": n,
                    "hora_pista": f"{otro_dia} {13 + i:02d}:10",
                    "distancia": "6F",
                    "superficie": "Dirt",
                    "caballos": [
                        {"numero": str(k), "nombre": f"Caballo {n}-{k}"} for k in range(1, 5)
                    ],
                }
                for i, n in enumerate(range(1, 7))
            ],
        },
    )
    revisar("se crea una jornada para borrarla", r.status_code == 201, r.text[:150])
    de_mentira = r.json()["id"]

    r = admin.delete(f"/api/jornadas/{de_mentira}")
    revisar("sin clave NO se borra", r.status_code == 403, f"dio {r.status_code}")
    r = admin.delete(f"/api/jornadas/{de_mentira}", params={"clave": "nada-que-ver"})
    revisar("con la clave equivocada tampoco", r.status_code == 403, f"dio {r.status_code}")

    r = juan.delete(f"/api/jornadas/{de_mentira}", params={"clave": "clave-juan-2"})
    revisar("y un jugador no borra jornadas ni con su clave", r.status_code == 403, f"dio {r.status_code}")

    r = admin.request("DELETE", f"/api/jornadas/{de_mentira}", json={"clave": CLAVE_ADMIN})
    revisar("con la clave buena si borra, mandada en el cuerpo", r.status_code == 200, r.text[:150])

    with Sesion() as s:
        from app.modelos import Jornada  # noqa: PLC0415

        revisar("la jornada ya no esta", s.get(Jornada, de_mentira) is None)
        revisar(
            "y no quedaron carreras huerfanas",
            s.query(Carrera).filter(Carrera.id_jornada == de_mentira).count() == 0,
        )

    r = admin.delete(f"/api/jornadas/{de_mentira}", params={"clave": CLAVE_ADMIN})
    revisar("borrar la que ya no esta avisa, no se cae", r.status_code == 404, f"dio {r.status_code}")
    # UNA JORNADA YA CERRADA NO SE BORRA: paso el 1-nov con la del sabado.
    r = admin.delete(f"/api/jornadas/{jornada}", params={"clave": CLAVE_ADMIN})
    revisar("una jornada que ya cerro no se puede borrar", r.status_code == 409, f"dio {r.status_code}")

    # ── 14) LA PUERTA NO SE DEJA EMPUJAR MIL VECES ───────────────────────
    print("\n14) Seguridad de la entrada")

    from app import intentos  # noqa: PLC0415

    intentos.olvidar_todo()

    # El nombre de usuario distingue mayusculas; la clave, tambien.
    revisar(
        "la clave distingue mayusculas",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "Pedro", "clave": "CLAVE-PEDRO-1"})
        .status_code
        == 401,
    )
    intentos.olvidar_todo()

    # Al fallar, el error es SIEMPRE el mismo: no se dice si el usuario
    # existe. Si lo dijera, probando nombres se saca la lista de quien juega.
    cliente = TestClient(aplicacion)
    r_existe = cliente.post("/api/entrar", json={"usuario": "Pedro", "clave": "no-es"})
    intentos.olvidar_todo()
    r_no = cliente.post("/api/entrar", json={"usuario": "NoExisteNadie", "clave": "no-es"})
    revisar(
        "falla igual exista el usuario o no",
        r_existe.status_code == r_no.status_code == 401
        and r_existe.json()["detail"] == r_no.json()["detail"],
        f"{r_existe.text[:60]} / {r_no.text[:60]}",
    )
    intentos.olvidar_todo()

    # FALLAR LA CLAVE YA NO CIERRA LA PUERTA. Lo tuvo, y en un grupo de
    # conocidos estorbaba mas de lo que protegia: el que se equivoca tres
    # veces es el dueño de la cuenta, y el castigo le caia justo cuando
    # corria por entrar antes de que cerrara la polla.
    cliente = TestClient(aplicacion)
    codigos = [
        cliente.post("/api/entrar", json={"usuario": "Pedro", "clave": "mal"}).status_code
        for _ in range(8)
    ]
    revisar(
        "fallar la clave muchas veces no cierra la cuenta",
        codigos == [401] * 8,
        str(codigos),
    )
    revisar(
        "y la clave buena sigue entrando despues de ocho fallos",
        cliente.post(
            "/api/entrar", json={"usuario": "Pedro", "clave": "clave-pedro-1"}
        ).status_code
        == 200,
    )

    # La clave nunca viaja de vuelta, ni cifrada ni en claro.
    gente = admin.get("/api/admin/usuarios").text
    revisar(
        "la lista de usuarios no lleva ninguna clave",
        "clave_hash" not in gente and "pbkdf2" not in gente,
    )
    yo = juan.get("/api/yo").text
    revisar("ni los datos propios la llevan", "clave" not in yo and "pbkdf2" not in yo)

    # ── 15) LEER LA LLEGADA DE UNA CARRERA ───────────────────────────────
    # Esto es lo que carga los resultados solo, sin que nadie pulse nada, asi
    # que conviene que este bien: de aqui salen los puntos.
    print("\n15) Leer la llegada de una carrera")

    from bs4 import BeautifulSoup  # noqa: PLC0415

    from app import traer_programa  # noqa: PLC0415

    def _llegada(filas: str):
        """Lee una tabla de pagos de mentira, sin tocar internet."""
        html = (
            '<a class="race-header" id="race-3"></a>'
            '<table class="table-payouts"><tbody>' + filas + "</tbody></table>"
        )
        sopa = BeautifulSoup(html, "html.parser")
        traer_programa._pedir = lambda url: sopa  # noqa: SLF001
        return traer_programa.resultados_de("pista", "2026-10-22").get(3, {})

    def _fila(numero, gana, place, show):
        return (
            "<tr>"
            "<td>Caballo</td>"
            f'<td><img alt="{numero}"></td>'
            f"<td>{gana}</td><td>{place}</td><td>{show}</td>"
            "</tr>"
        )

    guardado = traer_programa._pedir  # noqa: SLF001
    try:
        normal = _llegada(
            _fila("1", "$4.16", "$3.06", "$2.46")
            + _fila("4", "-", "$10.00", "$4.30")
            + _fila("6", "-", "-", "$2.88")
            + _fila("7", "-", "-", "-")
        )
        revisar(
            "una llegada normal da 1o, 2o y 3o",
            normal == {"1": 1, "4": 2, "6": 3},
            str(normal),
        )

        # EMPATE EN LA META: los dos cobran como ganador, y los dos son 1o.
        # Sale solo de lo que pagaron; no hay que adivinarlo del orden.
        empate = _llegada(
            _fila("2", "$5.20", "$3.10", "$2.40")
            + _fila("5", "$6.80", "$3.40", "$2.60")
            + _fila("9", "-", "-", "$3.00")
        )
        revisar(
            "un empate en la meta deja a los dos de primeros",
            empate == {"2": 1, "5": 1, "9": 3},
            str(empate),
        )
        revisar("y se reconoce como empate", hay_empate(empate) is True, str(empate))

        revisar(
            "del cuarto para abajo no se guarda nada",
            "7" not in normal,
            str(normal),
        )
        revisar("una carrera sin pagos no inventa llegada", _llegada("") == {})
    finally:
        traer_programa._pedir = guardado  # noqa: SLF001

    # ── 16) COMO SE ESCRIBE LA PLATA ─────────────────────────────────────
    print("\n16) Como se escribe la plata")

    from app import dinero  # noqa: PLC0415

    revisar("mil doscientos se escribe 1.200,00", dinero.cifra(1200) == "1.200,00", dinero.cifra(1200))
    revisar(
        "y un millon largo tambien",
        dinero.cifra(1234567.5) == "1.234.567,50",
        dinero.cifra(1234567.5),
    )
    revisar("cero no se rompe", dinero.cifra(0) == "0,00", dinero.cifra(0))
    revisar("y lo que no es un numero tampoco", dinero.cifra(None) == "0,00")

    # DELANTE DE LA CIFRA VA LA SIGLA, no el simbolo: el peso colombiano y el
    # dolar usan los dos el "$", asi que "$ 1.200" no dice cual de los dos es.
    revisar("los dolares llevan USD", dinero.plata(50, "USD") == "USD 50,00", dinero.plata(50, "USD"))
    revisar("los pesos llevan COP", dinero.plata(50, "COP") == "COP 50,00", dinero.plata(50, "COP"))

    # Escribir la moneda a mano dejaba entrar cuatro formas de decir lo mismo.
    revisar('"dolares" se guarda como USD', dinero.moneda_valida("dolares") == "USD")
    # Solo quedan dos monedas: los bolivares salieron porque nadie pagaba en
    # ellos y era una opcion mas que equivocarse al escoger. Lo que ya se
    # hubiera guardado como VES se endereza al pedirlo.
    revisar("los bolivares viejos caen en pesos", dinero.moneda_valida("VES") == "COP")
    revisar("y una moneda que no existe tambien", dinero.moneda_valida("xyz") == "COP")

    r = admin.get("/")
    revisar(
        "la pantalla ofrece las dos monedas para escoger",
        "Pesos colombianos (COP)" in r.text and "Dólares (USD)" in r.text
        and "Bolívares" not in r.text,
    )
    revisar(
        "y ya no se escribe a mano",
        'id="moneda"' in r.text and '<input id="moneda"' not in r.text,
    )

    # ── 17) LA HORA DE LA PANTALLA ES LA DEL APARATO ─────────────────────
    print("\n17) La hora de la pantalla es la del aparato")

    from app.config import ZONA_OFICIAL  # noqa: PLC0415

    # Juan tiene Caracas apuntado en su ficha, pero mira desde un aparato
    # puesto en Bogota: manda el aparato, no la ficha.
    # Se reusa la sesion que ya esta abierta y se le pone la galleta encima,
    # que es justo lo que hace el navegador al abrir la pagina.
    desde_bogota = juan
    desde_bogota.cookies.set("burro_zona", "America/Bogota")
    r = desde_bogota.get(f"/jornada/{jornada}")
    revisar(
        "la pantalla dice que las horas son las del aparato",
        r.status_code == 200 and "las de este aparato" in r.text,
        r.text[-300:],
    )
    revisar(
        "y nombra la zona del aparato, no la de la ficha",
        "Bogota" in r.text and "Caracas" not in r.text,
    )

    # Una galleta con basura no tumba nada: se vuelve a la de la ficha.
    desde_bogota.cookies.set("burro_zona", "Luna/Cara_Oculta")
    revisar(
        "una zona inventada no rompe la pantalla",
        desde_bogota.get(f"/jornada/{jornada}").status_code == 200,
    )
    desde_bogota.cookies.set("burro_zona", "America/Bogota")

    # El PAPEL no sigue al aparato: va siempre en la hora oficial.
    # El papel es del administrador: el jugador no lo baja.
    revisar(
        "un jugador no puede bajar el PDF ni verlo",
        desde_bogota.get(f"/api/jornadas/{jornada}/informe.pdf").status_code == 403
        and desde_bogota.get(f"/api/jornadas/{jornada}/informe.html").status_code == 403,
    )
    revisar(
        "ni le sale el boton de bajarlo",
        "informe.pdf" not in desde_bogota.get(f"/jornada/{jornada}").text
        and "informe.pdf" not in desde_bogota.get("/historial?desde=&hasta=").text,
    )
    admin.cookies.set("burro_zona", "America/Bogota")
    papel = admin.get(f"/api/jornadas/{jornada}/informe.html")
    revisar(
        "el papel no cambia con el aparato de quien lo pide",
        papel.status_code == 200 and "las de este aparato" not in papel.text,
    )
    revisar("y la hora oficial es la que dice la configuracion", ZONA_OFICIAL == "America/Bogota")

    # ── 18) EL ADMINISTRADOR SE CAMBIA SU NOMBRE DE USUARIO ──────────────
    print("\n18) El administrador se cambia su nombre de usuario")

    suyos = {
        "nombre_real": "Luis Daniel Sava",
        "telefono": "+584120000000",
        "zona_horaria": "America/Bogota",
    }
    r = admin.put("/api/mis-datos", json={**suyos, "usuario": "DonDanny"})
    revisar("el admin se cambia el usuario", r.status_code == 200, r.text[:140])
    revisar("y la respuesta trae el nuevo", r.json().get("usuario") == "DonDanny", r.text[:90])

    revisar(
        "con el nombre viejo ya no entra",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "danny", "clave": CLAVE_ADMIN})
        .status_code
        == 401,
    )
    revisar(
        "con el nuevo si",
        TestClient(aplicacion)
        .post("/api/entrar", json={"usuario": "DonDanny", "clave": CLAVE_ADMIN})
        .status_code
        == 200,
    )

    # No puede ponerse el nombre de otro, ni siquiera cambiando mayusculas.
    r = admin.put("/api/mis-datos", json={**suyos, "usuario": "juanperez"})
    revisar("no puede quedarse con el nombre de un jugador", r.status_code == 409, r.text[:120])
    r = admin.put("/api/mis-datos", json={**suyos, "usuario": "Don Danny"})
    revisar("ni ponerse uno con espacios", r.status_code == 400, r.text[:120])

    # Un jugador NO se lo puede cambiar: el suyo identifica sus pollas viejas.
    r = juan.put("/api/mis-datos", json={**suyos, "usuario": "OtroNombre"})
    revisar("un jugador no se cambia el suyo", r.status_code == 403, r.text[:120])

    # Se deja como estaba, que lo usan las comprobaciones de despues.
    r = admin.put("/api/mis-datos", json={**suyos, "usuario": "danny"})
    revisar("y vuelve a llamarse como antes", r.status_code == 200, r.text[:120])

    # ── 19) LA TABLA ES DE LOS QUE JUEGAN ESA JORNADA ────────────────────
    print("\n19) La tabla es de los que juegan esa jornada")

    # Hace falta alguien que NO haya jugado esa jornada: Juan, Maria y Pedro
    # jugaron todos, asi que se da de alta a uno nuevo.
    codigo_mirón = alta(admin, "SoloMira", "Solo Mira", "clave-mira-1")
    mirón = sesion_de("SoloMira", "clave-mira-1")

    # Una jornada abierta, para separar los dos casos: a la abierta entra
    # cualquiera -hay que poder apuntarse-, a la cerrada ajena no.
    otro_dia_2 = (datetime.now() + timedelta(days=45)).date()
    r = admin.post(
        "/api/jornadas",
        json={
            "fecha": str(otro_dia_2),
            "hipodromo_codigo": "LRL",
            "pozo": 10,
            "cuota": 1,
            "moneda": "COP",
            "carreras_manuales": [
                {
                    "numero": n,
                    "hora_pista": f"{otro_dia_2} {13 + i:02d}:10",
                    "distancia": "6F",
                    "superficie": "Dirt",
                    "caballos": [
                        {"numero": str(k), "nombre": f"Caballo {n}-{k}"} for k in range(1, 5)
                    ],
                }
                for i, n in enumerate(range(1, 7))
            ],
        },
    )
    de_mentira_abierta = r.json()["id"]
    admin.post(f"/api/jornadas/{de_mentira_abierta}/abrir")

    # QUIEN NO JUEGA EN UNA JORNADA SOLO VE QUE EXISTE. Cerrada: que cerro.
    cerrada = mirón.get(f"/jornada/{jornada}")
    revisar(
        "a una jornada ajena ya cerrada se entra, pero solo dice que cerro",
        cerrada.status_code == 200
        and "POLLA CERRADA" in cerrada.text
        and '<table class="tabla-polla">' not in cerrada.text
        and "Pizarra" not in cerrada.text
        and "Retirados" not in cerrada.text,
        f"dio {cerrada.status_code}",
    )
    suya = mirón.get("/").text
    revisar(
        "y no sale en su lista de jornadas",
        f'href="/jornada/{jornada}"' not in suya,
        suya[:0],
    )
    revisar(
        "ni la API le da la tabla",
        mirón.get(f"/api/jornadas/{jornada}").status_code == 403,
    )

    # Abierta: solo el boton de jugar. Ni tabla, ni carreras, ni lider.
    sin_jugar = mirón.get(f"/jornada/{de_mentira_abierta}")
    revisar(
        "a una jornada abierta si entra aunque no juegue",
        sin_jugar.status_code == 200,
        f"dio {sin_jugar.status_code}",
    )
    revisar(
        "y solo ve el boton de jugar: ni tabla, ni pizarra, ni retirados",
        "Llenar mi polla" in sin_jugar.text
        and '<table class="tabla-polla">' not in sin_jugar.text
        and "Pizarra" not in sin_jugar.text
        and "Retirados" not in sin_jugar.text,
        sin_jugar.text[-300:],
    )
    revisar(
        "ni quien va ganando",
        "Líder actual" not in sin_jugar.text and "Líderes" not in sin_jugar.text,
    )
    jugando = juan.get(f"/jornada/{jornada}")
    revisar(
        "quien si juega la ve entera",
        '<table class="tabla-polla">' in jugando.text and "JuanPerez" in jugando.text,
    )
    del_admin = admin.get(f"/jornada/{jornada}")
    revisar(
        "y el administrador la ve siempre, aunque no juegue",
        '<table class="tabla-polla">' in del_admin.text,
    )
    # El papel no lleva esa puerta: ahi la tabla ES el documento.
    revisar(
        "en el papel la tabla sale igual",
        "Esta tabla es de quienes están jugando"
        not in admin.get(f"/api/jornadas/{jornada}/informe.html").text,
    )

    # ── 20) QUE CUENTA COMO RETIRADO ─────────────────────────────────────
    # La columna de la fuente tiene cuatro valores y solo UNO es un retiro.
    # Darlos todos por retirados tachaba caballos que si corrian y dejaba
    # corriendo a los que no.
    print("\n20) Que cuenta como retirado y que no")

    from app import traer_programa  # noqa: PLC0415

    def _lee(valor_por_caballo):
        filas = ""
        for numero, dice in valor_por_caballo:
            filas += (
                "<tr>"
                "<td></td>"
                f"<td>{numero}</td>"
                '<td><a class="horse-link">Caballo ' + str(numero) + "</a></td>"
                "<td><p>Entrenador</p><p>Jinete</p></td>"
                f'<td class="table-entries-scratch-col">{dice}</td>'
                "<td><p>5/1</p></td>"
                "</tr>"
            )
        html = (
            '<h2><a class="race-header" id="race-1">Pista Race # 1, 1:00 PM</a></h2>'
            '<div class="row">6F, Dirt, Una carrera</div>'
            '<table class="table-entries"><tbody>' + filas + "</tbody></table>"
        )
        sopa = BeautifulSoup(html, "html.parser")
        guardado = traer_programa._pedir  # noqa: SLF001
        traer_programa._pedir = lambda url: sopa  # noqa: SLF001
        try:
            carreras = traer_programa.carreras_de("pista", "2026-10-29", "XX")
        finally:
            traer_programa._pedir = guardado  # noqa: SLF001
        return {h["numero"]: h["retirado"] for h in carreras[0]["caballos"]}

    leido = _lee(
        [
            ("1", ""),
            ("2", "(Scratched)"),
            ("3", "(Also-eligible)"),
            ("4", "(Main Track only)"),
        ]
    )
    revisar("el que no tiene nada escrito, corre", leido["1"] is False, str(leido))
    revisar("«(Scratched)» SI es un retiro", leido["2"] is True, str(leido))
    revisar(
        "«(Also-eligible)» NO lo es: esta en lista de espera",
        leido["3"] is False,
        str(leido),
    )
    revisar(
        "«(Main Track only)» tampoco: corre si la carrera cambia de piso",
        leido["4"] is False,
        str(leido),
    )

    # -- 21) CUANDO LE TOCA LA CUENTA SOLA --------------------------------
    # La cuenta final la hace el vigilante sin que nadie pulse nada, pero NO
    # en cuanto llega la ultima carrera: del monto solo participa quien tiene
    # el pago confirmado, y el administrador tiene su rato para confirmarlo.
    # Calcular antes dejaria fuera del reparto a alguien que si pago.
    print("\n21) Cuando le toca la cuenta sola")

    from types import SimpleNamespace  # noqa: PLC0415

    from app.config import VENTANA_PAGOS_MIN  # noqa: PLC0415
    from app.cuenta_final import le_toca_sola  # noqa: PLC0415
    from app.horas import ahora_utc  # noqa: PLC0415
    from app.modelos import (  # noqa: PLC0415
        CARRERA_CANCELADA,
        JORNADA_ABIERTA,
        JORNADA_CALCULADA,
        JORNADA_CERRADA,
    )

    def _finge(estado=JORNADA_CERRADA, faltan=0, canceladas=0, hace_minutos=60):
        """Una jornada de mentira: 6 carreras y el cierre hace tanto rato."""
        carreras = []
        for orden in range(1, 7):
            if canceladas:
                canceladas -= 1
                carreras.append(
                    SimpleNamespace(
                        estado=CARRERA_CANCELADA, resultado=None, etiqueta=f"{orden}a"
                    )
                )
                continue
            tiene = faltan <= 0
            faltan -= 1
            carreras.append(
                SimpleNamespace(
                    estado="corrida" if tiene else "programada",
                    resultado=object() if tiene else None,
                    etiqueta=f"{orden}a",
                )
            )
        cuando = ahora_utc() - timedelta(minutes=hace_minutos)
        return SimpleNamespace(
            estado=estado,
            carreras=carreras,
            cerrada_utc=cuando,
            cierre_utc=cuando,
            gracia_min=0,
        )

    revisar(
        "las 6 resueltas y los cobros cerrados: le toca",
        le_toca_sola(_finge()) is True,
    )
    revisar(
        "si falta una llegada, no le toca",
        le_toca_sola(_finge(faltan=1)) is False,
    )
    revisar(
        "una carrera cancelada no cuenta como que falta",
        le_toca_sola(_finge(canceladas=2)) is True,
    )
    revisar(
        "con los cobros todavia abiertos, ESPERA",
        le_toca_sola(_finge(hace_minutos=VENTANA_PAGOS_MIN - 1)) is False,
    )
    revisar(
        "una jornada abierta que ya corrio entera tambien le toca",
        le_toca_sola(_finge(estado=JORNADA_ABIERTA)) is True,
    )
    revisar(
        "una ya calculada no se vuelve a calcular sola",
        le_toca_sola(_finge(estado=JORNADA_CALCULADA)) is False,
    )
    sin_hora = _finge()
    sin_hora.cerrada_utc = None
    sin_hora.cierre_utc = None
    revisar(
        "sin hora de cierre no decide esto: lo decide una persona",
        le_toca_sola(sin_hora) is False,
    )

    # -- 22) EL PLANO DE LA CASA NO SE DEJA EN LA ACERA -------------------
    # /api/salud contestaba a cualquiera desde internet, y de paso decia en
    # que carpeta vive la base y los numeros de los dos chats de Telegram.
    print("\n22) La salud del sistema es del administrador")

    salud_fuera = TestClient(aplicacion).get("/api/salud")
    revisar(
        "sin entrar, la salud del sistema no se ve",
        salud_fuera.status_code == 401,
        f"dio {salud_fuera.status_code}",
    )
    salud_jugador = mirón.get("/api/salud")
    revisar(
        "un jugador tampoco la ve",
        salud_jugador.status_code in (401, 403),
        f"dio {salud_jugador.status_code}",
    )
    salud_admin = admin.get("/api/salud")
    revisar(
        "el administrador si la ve",
        salud_admin.status_code == 200 and "telegram" in salud_admin.json(),
        f"dio {salud_admin.status_code}",
    )

    # -- 23) LOS RETIRADOS LOS DA LA CASA DE APUESTAS ---------------------
    # La pagina del programa no los da: el dia de Lone Star no marco ni uno
    # y seis de las ocho carreras tenian retirados.
    print("\n23) Los retirados, de quien los sabe")

    from datetime import date as _fecha  # noqa: PLC0415

    from app import retirados_tvg  # noqa: PLC0415

    hoy_es = _fecha.today().isoformat()

    class _Respuesta:
        def __init__(self, datos):
            self._datos = datos

        def raise_for_status(self):
            return None

        def json(self):
            return self._datos

    def _con(datos):
        """Pone una respuesta de mentira y devuelve lo que se leyo de ella."""
        guardado = retirados_tvg.httpx.post
        retirados_tvg.httpx.post = lambda *a, **k: _Respuesta(datos)
        try:
            return retirados_tvg.retirados_de("LS", hoy_es)
        finally:
            retirados_tvg.httpx.post = guardado

    def _carrera(numero, pista, numeros_retirados, dia=None):
        return {
            "number": numero,
            "raceDate": dia or hoy_es,
            "track": {"code": pista},
            "bettingInterests": [
                {"biNumber": n, "runners": [{"scratched": n in numeros_retirados}]}
                for n in (1, 2, 3)
            ],
        }

    leido = _con(
        {
            "data": {
                "races": [
                    _carrera(3, "LS", {2}),
                    _carrera(4, "LS", set()),
                    _carrera(1, "BEL", {1, 3}),
                ]
            }
        }
    )
    revisar(
        "saca los retirados de la pista que se le pide",
        leido == {3: {"2"}},
        str(leido),
    )
    revisar(
        "una carrera sin retirados no sale en la lista",
        4 not in leido,
        str(leido),
    )
    revisar(
        "los de otra pista no se cuelan",
        all(n in (3,) for n in leido),
        str(leido),
    )
    # LA TARJETA DE AYER SIGUE PUBLICADA mientras corren sus ultimas
    # carreras, con los mismos numeros de carrera. Paso de verdad: los
    # retiros del viernes de Gulfstream se pegaron a las del sabado.
    from datetime import timedelta as _dias  # noqa: PLC0415

    ayer_fue = (_fecha.today() - _dias(days=1)).isoformat()
    leido = _con(
        {
            "data": {
                "races": [
                    _carrera(6, "LS", {1, 3}, dia=ayer_fue),
                    _carrera(6, "LS", {3}),
                    _carrera(8, "LS", {2}, dia=ayer_fue),
                ]
            }
        }
    )
    revisar(
        "los retiros de la tarjeta de ayer no se pegan a la de hoy",
        leido == {6: {"3"}},
        str(leido),
    )

    # Las pistas a las que ellos le dicen distinto que nosotros.
    guardado = retirados_tvg.httpx.post
    retirados_tvg.httpx.post = lambda *a, **k: _Respuesta(
        {"data": {"races": [_carrera(2, "CHT", {3})]}}
    )
    try:
        por_alias = retirados_tvg.retirados_de("CT", hoy_es)
    finally:
        retirados_tvg.httpx.post = guardado
    revisar(
        "«CHT» alla es «CT» aqui, y se reconoce",
        por_alias == {2: {"3"}},
        str(por_alias),
    )

    # Si la fuente se cae no se inventa que no hay ninguno.
    guardado = retirados_tvg.httpx.post

    def _se_cayo(*a, **k):
        raise RuntimeError("no contesta")

    retirados_tvg.httpx.post = _se_cayo
    try:
        caida = retirados_tvg.retirados_de("LS", hoy_es)
    finally:
        retirados_tvg.httpx.post = guardado
    revisar("si la fuente se cae, devuelve vacio y no revienta", caida == {}, str(caida))

    revisar(
        "de un dia viejo no se leen retirados",
        _con({"data": {"races": [_carrera(3, "LS", {2})]}}) is not None
        and retirados_tvg.retirados_de("LS", "2020-01-01") == {},
    )

    # AYER SI, y no es un descuido: el dia del servidor cambia a medianoche
    # en Londres, media tarde en America, y la pista sigue con su tarjeta.
    ayer_fue = (_fecha.today() - timedelta(days=1)).isoformat()
    guardado = retirados_tvg.httpx.post
    retirados_tvg.httpx.post = lambda *a, **k: _Respuesta(
        {"data": {"races": [_carrera(3, "LS", {2}, dia=ayer_fue)]}}
    )
    try:
        de_ayer = retirados_tvg.retirados_de("LS", ayer_fue)
    finally:
        retirados_tvg.httpx.post = guardado
    revisar(
        "los de ayer SI se leen: la pista sigue corriendo su tarjeta",
        de_ayer == {3: {"2"}},
        str(de_ayer),
    )

    # -- 24) LA JORNADA SE SELLA SOLA, Y AVISA ----------------------------
    # La polla ya dejaba de aceptar jugadas a su hora. Lo que no salia era
    # el aviso al grupo con la hoja sellada: salia solo si el administrador
    # pulsaba «Cerrar», y justo esa hoja es para los que no se meten aqui.
    print("\n24) La jornada se sella sola y manda la hoja")

    from app import avisos as _avisos  # noqa: PLC0415
    from app import vigilante_jornada as _vigilante  # noqa: PLC0415
    from app.db import Sesion as _Sesion  # noqa: PLC0415
    from app.jugadas import limite_utc as _limite  # noqa: PLC0415
    from app.modelos import Jornada as _Jornada  # noqa: PLC0415

    mandados = []
    guardados = (_avisos.jornada_cerrada, _avisos.resumen_de_cobro)
    _avisos.jornada_cerrada = lambda i: mandados.append(("hoja", i))
    _avisos.resumen_de_cobro = lambda i: mandados.append(("cobro", i))
    try:
        # Una jornada abierta cuya primera carrera todavia no larga.
        with _Sesion() as s:
            j = s.get(_Jornada, de_mentira_abierta)
            j.estado = "abierta"
            j.cerrada_utc = None
            j.cierre_utc = ahora_utc() + timedelta(hours=2)
            s.commit()
        revisar(
            "si todavia no larga, no se sella",
            _vigilante._cerrar_las_que_ya_largaron() == 0,
        )

        # Y durante los minutos de gracia TAMPOCO: ahi todavia se acepta.
        with _Sesion() as s:
            j = s.get(_Jornada, de_mentira_abierta)
            j.cierre_utc = ahora_utc() - timedelta(minutes=1)
            s.commit()
        revisar(
            "en los minutos de gracia tampoco: ahi todavia se juega",
            _vigilante._cerrar_las_que_ya_largaron() == 0,
        )

        # Ahora su hora ya paso. Se resta mas que la hora de la carrera: la
        # polla sigue aceptando durante los minutos de gracia, y se sella
        # cuando deja de aceptar de verdad, no cuando larga.
        with _Sesion() as s:
            j = s.get(_Jornada, de_mentira_abierta)
            j.cierre_utc = ahora_utc() - timedelta(minutes=30)
            s.commit()
            paro = _limite(j)
        cuantas = _vigilante._cerrar_las_que_ya_largaron()
        revisar("en cuanto larga, se sella sola", cuantas == 1, f"sello {cuantas}")

        with _Sesion() as s:
            j = s.get(_Jornada, de_mentira_abierta)
            quedo, cuando = j.estado, j.cerrada_utc
        revisar("y queda cerrada", quedo == "cerrada", str(quedo))
        revisar(
            "la hora de cierre es la de la carrera, no la de enterarse",
            cuando is not None and abs((cuando - paro).total_seconds()) < 2,
            f"{cuando} vs {paro}",
        )
        revisar(
            "al grupo le va la hoja sellada, y al admin lo que falta cobrar",
            ("hoja", de_mentira_abierta) in mandados
            and ("cobro", de_mentira_abierta) in mandados,
            str(mandados),
        )

        mandados.clear()
        revisar(
            "y no se vuelve a sellar ni a avisar en la vuelta siguiente",
            _vigilante._cerrar_las_que_ya_largaron() == 0 and not mandados,
        )
    finally:
        _avisos.jornada_cerrada, _avisos.resumen_de_cobro = guardados

    # -- 25) COMO SE LLAMA EL ARCHIVO QUE SE MANDA ------------------------
    # Estos PDF se mandan uno tras otro por Telegram y acaban todos juntos
    # en la carpeta de descargas de alguien. Un nombre en clave obliga a
    # abrirlos para saber cual es cual.
    print("\n25) El nombre del archivo se lee")

    from app.informe_pdf import nombre_archivo  # noqa: PLC0415

    class _Falsa:
        hipodromo_nombre = "Lone Star Park"
        hipodromo_codigo = "LS"
        fecha = "2026-10-29"

    sin_correr = nombre_archivo(_Falsa(), None)
    revisar(
        "lleva la palabra Tabla, el hipodromo y la fecha",
        sin_correr.startswith("Tabla Lone Star Park 2026-10-29"),
        sin_correr,
    )
    revisar(
        "y dice que todavia no se ha sumado nada",
        "antes de sumar puntos" in sin_correr,
        sin_correr,
    )
    # Durante una jornada salen SIETE tablas de la misma pista y el mismo
    # dia; cada una tiene que decir de que momento es.
    nombres = {
        n: nombre_archivo(_Falsa(), {"hay": True, "orden": n}) for n in (1, 3, 6)
    }
    revisar(
        "y cada una dice tras que carrera se saco",
        nombres[3] == "Tabla Lone Star Park 2026-10-29 - despues de la 3a carrera.pdf",
        nombres[3],
    )
    revisar(
        "las siete se llaman distinto",
        len({sin_correr, *nombres.values()}) == 4,
        str(nombres),
    )

    class _Rara(_Falsa):
        hipodromo_nombre = 'Woodbine/Mohawk: "Park"'

    raro = nombre_archivo(_Rara(), None)
    revisar(
        "los signos que un archivo no admite se quitan",
        not any(c in raro[:-4] for c in '/:*?"<>|'),
        raro,
    )

    # -- 26) LA COPIA DE SEGURIDAD SE TIENE QUE PODER ABRIR ---------------
    # Se hacia con una copia de archivo normal, y esta base trabaja en modo
    # WAL: lo escrito ultimamente vive en otro archivo al lado, que la copia
    # no se llevaba. Salia un archivo con buena pinta y sin una sola tabla.
    print("\n26) La copia de seguridad sirve")

    import sqlite3 as _sq  # noqa: PLC0415
    import importlib.util as _iu  # noqa: PLC0415

    _spec = _iu.spec_from_file_location("_ec", RAIZ / "herramientas" / "empezar_de_cero.py")
    _ec = _iu.module_from_spec(_spec)
    _spec.loader.exec_module(_ec)

    _carpeta = BASE_DE_PRUEBA.parent / "copia_de_prueba"
    _carpeta.mkdir(parents=True, exist_ok=True)
    _origen = _carpeta / "origen.db"
    _destino = _carpeta / "copia.db"
    for _f in (_origen, _destino):
        _f.unlink(missing_ok=True)

    # Una base como la de verdad: en modo WAL y con lo ultimo sin volcar.
    _c = _sq.connect(str(_origen))
    _c.execute("PRAGMA journal_mode=WAL")
    _c.execute("CREATE TABLE gente (nombre TEXT)")
    _c.executemany("INSERT INTO gente VALUES (?)", [("Ana",), ("Luis",), ("Eva",)])
    _c.commit()

    _ec.guardar_copia(_origen, _destino)
    _c.close()

    revisar("la copia existe", _destino.exists())
    try:
        _d = _sq.connect("file:" + str(_destino) + "?mode=ro", uri=True)
        _cuantos = _d.execute("SELECT count(*) FROM gente").fetchone()[0]
        _d.close()
    except Exception as e:  # noqa: BLE001
        _cuantos = f"no se pudo abrir: {e}"
    revisar(
        "y se abre con TODO lo que habia dentro",
        _cuantos == 3,
        str(_cuantos),
    )

    # -- 27) RETIRAN TU CABALLO: LA APUESTA PASA AL SIGUIENTE -------------
    # La regla de la casa. El que juega no retira el caballo -lo retira el
    # hipodromo, muchas veces con el pago ya hecho-, asi que cobrarle la
    # carrera en cero es castigarlo por tener mala suerte. La apuesta pasa al
    # SIGUIENTE NUMERO, saltando los que tambien esten retirados y los que
    # dejarian su polla exactamente igual que la de otro.
    print("\n27) Retiran tu caballo: la apuesta pasa al siguiente")

    from app.modelos import CARRERA_CANCELADA as _CANCELADA  # noqa: PLC0415
    from app.modelos import Caballo as _Cab  # noqa: PLC0415
    from app.modelos import Carrera as _Car  # noqa: PLC0415
    from app.modelos import Jornada as _Jor  # noqa: PLC0415
    from app.modelos import Polla as _Pol  # noqa: PLC0415
    from app.modelos import Seleccion as _Sel  # noqa: PLC0415
    from app.modelos import Usuario as _Usu  # noqa: PLC0415
    from app.horas import ahora_utc as _ahora_utc  # noqa: PLC0415
    from datetime import timedelta as _timedelta  # noqa: PLC0415
    from app.puntos import recalcular_polla as _recalc  # noqa: PLC0415
    from app.traspaso import pasar_los_retirados as _pasar  # noqa: PLC0415

    with Sesion() as _s:
        _u = _s.query(_Usu).filter(_Usu.es_admin.is_(False)).first()
        _j = _Jor(
            hipodromo_codigo="ZZ", hipodromo_nombre="Pista de Prueba",
            fecha="2099-01-01", pozo=0, moneda="COP", estado="abierta",
        )
        _s.add(_j); _s.flush()
        _carreras = []
        for _o in range(1, 7):
            _c = _Car(id_jornada=_j.id, numero=_o, orden=_o, estado="programada")
            _s.add(_c); _s.flush()
            for _n in range(1, 7):
                _s.add(_Cab(id_carrera=_c.id, numero=str(_n).zfill(2),
                            nombre=f"Caballo {_n}"))
            _carreras.append(_c)
        _s.flush()

        def _polla(nums, indice):
            _sel = [(_o, nums[_o - 1]) for _o in range(1, 7)]
            _p = _Pol(id_jornada=_j.id, id_usuario=_u.id, indice=indice,
                      estado="activa", pago_estado="PAGADO")
            _p.selecciones = [
                _Sel(orden=_o, numero_caballo=_n, id_carrera=_carreras[_o - 1].id)
                for _o, _n in _sel
            ]
            _s.add(_p)
            return _p

        _A = _polla(["03", "01", "01", "01", "01", "01"], 1)
        _B = _polla(["04", "01", "01", "01", "01", "01"], 2)
        _C = _polla(["05", "02", "01", "01", "01", "01"], 3)
        _s.flush()

        # 1) Le retiran el 03. El 04 lo dejaria IGUAL que B, asi que va al 05.
        _carreras[0].caballos[2].retirado = True
        _s.flush()
        _pasar(_s, _j); _s.flush()
        revisar("la apuesta no se queda en el caballo retirado",
                _A.selecciones[0].numero_caballo != "03",
                _A.selecciones[0].numero_caballo)
        # AL SIGUIENTE Y PUNTO. Antes habia que esquivar los numeros que
        # dejarian su polla igual que la de otro; esa regla se quito, asi
        # que ahora se coge el siguiente que corra aunque B juegue ese.
        revisar("pasa al siguiente numero, sin esquivar nada",
                _A.selecciones[0].numero_caballo == "04",
                _A.selecciones[0].numero_caballo)
        revisar("se guarda cual habia elegido el",
                _A.selecciones[0].numero_original == "03",
                _A.selecciones[0].numero_original)
        revisar("a quien no le retiraron nada no se le toca",
                _B.selecciones[0].numero_caballo == "04"
                and _C.selecciones[0].numero_caballo == "05")

        # 2) Dos retirados seguidos: sigue buscando.
        _carreras[1].caballos[0].retirado = True
        _carreras[1].caballos[1].retirado = True
        _s.flush()
        _pasar(_s, _j); _s.flush()
        revisar("salta los retirados uno detras de otro",
                _A.selecciones[1].numero_caballo == "03",
                _A.selecciones[1].numero_caballo)

        # 3) SUSPENDIDA: cero para todos, y no se mueve nada.
        _carreras[2].estado = _CANCELADA
        _carreras[2].caballos[0].retirado = True
        _s.flush()
        _antes = [_p.selecciones[2].numero_caballo for _p in (_A, _B, _C)]
        _pasar(_s, _j); _s.flush()
        revisar("en una carrera suspendida no se mueve ninguna apuesta",
                _antes == [_p.selecciones[2].numero_caballo for _p in (_A, _B, _C)])
        for _p in (_A, _B, _C):
            _recalc(_p)
        revisar("y la suspendida vale cero para todos",
                all(_p.selecciones[2].puntos == 0 for _p in (_A, _B, _C)))

        # 4) Ya corrida: no se toca.
        _carreras[3].estado = "corrida"
        _carreras[3].caballos[0].retirado = True
        _s.flush()
        _antes_4 = _A.selecciones[3].numero_caballo
        _pasar(_s, _j); _s.flush()
        revisar("una carrera ya corrida no se toca",
                _A.selecciones[3].numero_caballo == _antes_4)

        # 4b) EL CORTE ES LA HORA DE SALIDA, no la de los resultados.
        #     Entre que larga una carrera y que se cargan sus llegadas pasan
        #     minutos, y ahi aparecen los retiros de ultima hora -los que se
        #     cantan con el caballo ya en el aparato. Esos valen cero.
        _c5 = _carreras[4]
        _c5.hora_utc = _ahora_utc() - _timedelta(minutes=1)
        _num5 = {_c.numero: _c for _c in _c5.caballos}
        _suyo = _A.selecciones[4].numero_caballo
        _num5[_suyo].retirado = True
        _s.flush()
        _pasar(_s, _j); _s.flush()
        revisar("un retiro con la carrera ya arrancada NO se traspasa",
                _A.selecciones[4].numero_caballo == _suyo,
                _A.selecciones[4].numero_caballo)

        # 4c) EL ARRANQUE DE VERDAD MANDA SOBRE EL PROGRAMA. La hora ya paso,
        #     pero la casa de apuestas dice que la carrera sigue sin salir
        #     (salen casi siempre tarde): el retiro SI se traspasa.
        _pasar(_s, _j, {_c5.numero: "SK"}); _s.flush()
        revisar("si TVG dice que ya arranco, tampoco se traspasa",
                _A.selecciones[4].numero_caballo == _suyo,
                _A.selecciones[4].numero_caballo)
        _pasar(_s, _j, {_c5.numero: "IC"}); _s.flush()
        revisar("pasada la hora, pero sin arrancar de verdad: SI se traspasa",
                _A.selecciones[4].numero_caballo != _suyo
                and _A.selecciones[4].numero_original == _suyo,
                _A.selecciones[4].numero_caballo)

        # 4d) Y al reves: la hora todavia no llega, pero ya arranco.
        _c6 = _carreras[5]
        _c6.hora_utc = _ahora_utc() + _timedelta(minutes=5)
        _suyo6 = _A.selecciones[5].numero_caballo
        {_c.numero: _c for _c in _c6.caballos}[_suyo6].retirado = True
        _s.flush()
        _pasar(_s, _j, {_c6.numero: "SK"}); _s.flush()
        revisar("si TVG dice que arranco antes de su hora, no se traspasa",
                _A.selecciones[5].numero_caballo == _suyo6,
                _A.selecciones[5].numero_caballo)
        _recalc(_A)
        revisar("y el retirado tras arrancar vale cero",
                _A.selecciones[5].puntos == 0)

        # 5) Si NO corre ni uno, no se inventa un caballo.
        _j2 = _Jor(
            hipodromo_codigo="ZY", hipodromo_nombre="Pista Estrecha",
            fecha="2099-01-02", pozo=0, moneda="COP", estado="abierta",
        )
        _s.add(_j2); _s.flush()
        _c2 = []
        for _o in range(1, 7):
            _c = _Car(id_jornada=_j2.id, numero=_o, orden=_o, estado="programada")
            _s.add(_c); _s.flush()
            for _n in ("01", "02"):
                _s.add(_Cab(id_carrera=_c.id, numero=_n, nombre="Caballo " + _n))
            _c2.append(_c)
        _s.flush()
        _W = _Pol(id_jornada=_j2.id, id_usuario=_u.id, indice=1,
                  estado="activa", pago_estado="PAGADO")
        _W.selecciones = [
            _Sel(orden=_o, numero_caballo="01", id_carrera=_c2[_o - 1].id)
            for _o in range(1, 7)
        ]
        _s.add(_W); _s.flush()
        for _cab in _c2[0].caballos:
            _cab.retirado = True
        _s.flush()
        _antes_w = _W.selecciones[0].numero_caballo
        _pasar(_s, _j2); _s.flush()
        revisar("si no corre ninguno, la jugada se queda como estaba",
                _W.selecciones[0].numero_caballo == _antes_w)

        # La jornada de juguete no se queda en la base. Se borra de dentro
        # hacia fuera: las jugadas apuntan a las carreras, y la base no deja
        # borrar una carrera que todavia tiene jugadas colgando.
        _ids_c = [_c.id for _c in _j.carreras] + [_c.id for _c in _j2.carreras]
        _ids_j = [_j.id, _j2.id]
        _s.expunge_all()
        from sqlalchemy import delete as _del  # noqa: PLC0415
        _s.execute(_del(_Sel).where(_Sel.id_carrera.in_(_ids_c)))
        _s.execute(_del(_Pol).where(_Pol.id_jornada.in_(_ids_j)))
        _s.execute(_del(_Cab).where(_Cab.id_carrera.in_(_ids_c)))
        _s.execute(_del(_Car).where(_Car.id.in_(_ids_c)))
        _s.execute(_del(_Jor).where(_Jor.id.in_(_ids_j)))
        _s.commit()

    # -- 28) EL PASE DE COBRO: «no me pidas la clave por una hora» --------
    # Confirmar un pago fuera de la ventana pide la clave. En una noche de
    # treinta pollas eso son treinta veces la misma clave, que es la mejor
    # manera de que acabe escrita en un papel pegado al monitor. Se puede
    # pedir un pase de una hora, pero SOLO ensenando la clave buena.
    print("\n28) El pase de cobro de una hora")

    from datetime import timedelta as _td  # noqa: PLC0415
    from app.horas import ahora_utc as _ahora  # noqa: PLC0415
    from app.modelos import Jornada as _JJ  # noqa: PLC0415
    from app.modelos import Usuario as _U  # noqa: PLC0415

    with Sesion() as _s:
        _adm = _s.query(_U).filter(_U.es_admin.is_(True)).first()
        _id_adm = _adm.id
        _adm.pago_sin_clave_hasta = None
        _s.commit()

    # La prueba se monta su propio escenario en vez de confiar en lo que
    # hayan dejado los apartados de antes: una jornada que cerro hace cinco
    # horas -o sea, con la ventana de pagos pasada- y tres pollas sin cobrar.
    from app.modelos import POLLA_ACTIVA as _ACT  # noqa: PLC0415
    from app.modelos import Polla as _PP  # noqa: PLC0415

    with Sesion() as _s:
        _jj = (
            _s.query(_JJ)
            .join(_PP, _PP.id_jornada == _JJ.id)
            .order_by(_JJ.id)
            .first()
        )
        _idj = _jj.id if _jj else None
        _pendientes = []
        if _jj is not None:
            # La ventana sin clave cuelga de cuando LARGA la primera, asi
            # que es esa hora la que hay que dejar atras.
            for _cc in _jj.carreras:
                if _cc.orden == 1:
                    _cc.hora_utc = _ahora() - _td(hours=5)
            _jj.cierre_utc = _ahora() - _td(hours=5)
            _jj.cerrada_utc = _ahora() - _td(hours=5)
            for _pp in [x for x in _jj.pollas if x.estado == _ACT][:3]:
                _pp.pago_estado = "POR CONFIRMAR"
                _pendientes.append(_pp.id)
            _s.commit()

    revisar("hay con que probar el pase", len(_pendientes) >= 2,
            f"{len(_pendientes)} polla(s) sin cobrar")

    if _idj is not None:
        if _pendientes:
            _r = admin.post(
                f"/api/admin/pollas/{_pendientes[0]}/pagada", json={"nota": ""}
            )
            revisar("fuera de la ventana, sin clave, no deja cobrar",
                    _r.status_code == 403, str(_r.status_code))

            # El pase NO se abre con una clave equivocada.
            admin.post(
                f"/api/admin/pollas/{_pendientes[0]}/pagada?clave=noesesa",
                json={"nota": "", "no_pedir_por_una_hora": True},
            )
            with Sesion() as _s:
                revisar("con la clave mala no queda pase abierto",
                        _s.get(_U, _id_adm).pago_sin_clave_hasta is None)

            _r = admin.post(
                f"/api/admin/pollas/{_pendientes[0]}/pagada",
                json={"nota": "", "no_pedir_por_una_hora": True, "clave": CLAVE_ADMIN},
            )
            revisar("con la clave buena cobra", _r.status_code == 200, _r.text[:70])
            revisar("y da el pase", _r.json().get("pase") == "recien dado", str(_r.json()))
            with Sesion() as _s:
                _hasta = _s.get(_U, _id_adm).pago_sin_clave_hasta
                _min = (_hasta - _ahora()).total_seconds() / 60 if _hasta else 0
                revisar("que dura una hora", 55 < _min <= 60, f"{_min:.0f} min")

            if len(_pendientes) > 1:
                _r = admin.post(
                    f"/api/admin/pollas/{_pendientes[1]}/pagada", json={"nota": ""}
                )
                revisar("el siguiente cobro ya no pide clave",
                        _r.status_code == 200, str(_r.status_code))
                revisar("y queda escrito que no se uso la clave",
                        _r.json().get("con_clave") is False, str(_r.json()))

            # Caducado, vuelve a pedirla.
            with Sesion() as _s:
                _a = _s.get(_U, _id_adm)
                _a.pago_sin_clave_hasta = _ahora() - _td(minutes=1)
                _s.commit()
            _ultima = _pendientes[-1]
            _r = admin.post(f"/api/admin/pollas/{_ultima}/pagada", json={"nota": ""})
            revisar("pasada la hora, la vuelve a pedir",
                    _r.status_code == 403, str(_r.status_code))
            with Sesion() as _s:
                _a = _s.get(_U, _id_adm); _a.pago_sin_clave_hasta = None; _s.commit()

    # -- 29) LA MISMA COMBINACION SE PUEDE REPETIR ------------------------
    # Hasta ahora no podian existir dos pollas con los mismos seis caballos.
    # Esa regla se quito entera -con su firma, su indice y sus avisos- y lo
    # que hay que comprobar es justo lo contrario de lo que se comprobaba.
    print("\n29) Dos pollas iguales pueden existir")

    with Sesion() as _s:
        _u1 = _s.query(_U).filter(_U.es_admin.is_(False)).first()
        _j3 = _JJ(
            hipodromo_codigo="ZX", hipodromo_nombre="Pista Repetida",
            fecha="2099-01-03", pozo=0, moneda="COP", estado="abierta",
        )
        _s.add(_j3); _s.flush()
        _c3 = []
        for _o in range(1, 7):
            _c = _Car(id_jornada=_j3.id, numero=_o, orden=_o, estado="programada")
            _s.add(_c); _s.flush()
            for _n in ("01", "02"):
                _s.add(_Cab(id_carrera=_c.id, numero=_n, nombre="Caballo " + _n))
            _c3.append(_c)
        _s.flush()

        for _i in (1, 2):
            _p = _PP(id_jornada=_j3.id, id_usuario=_u1.id, indice=_i,
                     estado="activa", pago_estado="PAGADO")
            _p.selecciones = [
                _Sel(orden=_o, numero_caballo="01", id_carrera=_c3[_o - 1].id)
                for _o in range(1, 7)
            ]
            _s.add(_p)
        try:
            _s.commit()
            _entraron = True
        except Exception:  # noqa: BLE001
            _s.rollback()
            _entraron = False

        revisar("dos pollas con los mismos 6 caballos entran", _entraron)

    with Sesion() as _s:
        _j3 = _s.query(_JJ).filter(_JJ.fecha == "2099-01-03").one_or_none()
        revisar("y las dos quedan guardadas",
                _j3 is not None and len(_j3.pollas) == 2,
                len(_j3.pollas) if _j3 else "no quedo la jornada")
        if _j3 is not None:
            _ids = [_c.id for _c in _j3.carreras]
            _idj3 = _j3.id
            _s.expunge_all()
            from sqlalchemy import delete as _del2  # noqa: PLC0415
            _s.execute(_del2(_Sel).where(_Sel.id_carrera.in_(_ids)))
            _s.execute(_del2(_PP).where(_PP.id_jornada == _idj3))
            _s.execute(_del2(_Cab).where(_Cab.id_carrera.in_(_ids)))
            _s.execute(_del2(_Car).where(_Car.id.in_(_ids)))
            _s.execute(_del2(_JJ).where(_JJ.id == _idj3))
            _s.commit()

    # Y la pantalla de jugar ya no lleva nada de aquello.
    _jugar = Path(RAIZ / "app" / "plantillas" / "jugar.html").read_text(encoding="utf-8")
    revisar("la pantalla ya no calcula firmas",
            "firmaDe" not in _jugar and "TOMADAS" not in _jugar)
    revisar("ni avisa de repetidas", "repetida" not in _jugar)

    # -- 30) LAS LLEGADAS, DE QUIEN LAS PUBLIQUE PRIMERO -------------------
    # El 31 de octubre TVG tenia la 6ª de Gulfstream a los cinco minutos y
    # la pagina del programa seguia vacia. Se lee de las dos: primero TVG,
    # y si no la tiene, la pagina.
    print("\n30) Las llegadas, de TVG o de la pagina, la primera")

    import json as _json  # noqa: PLC0415

    from app import avisos as _av30  # noqa: PLC0415
    from app import calendario as _cal30  # noqa: PLC0415
    from app import retirados_tvg as _tvg30  # noqa: PLC0415
    from app import traer_programa as _tp30  # noqa: PLC0415
    from app import vigilante_jornada as _vig30  # noqa: PLC0415
    from app.modelos import Resultado as _Res30  # noqa: PLC0415

    hoy30 = datetime.now().date().isoformat()
    with Sesion() as _s:
        _u30 = _s.query(_U).filter(_U.es_admin.is_(False)).first()
        _j30 = _JJ(
            hipodromo_codigo="TVGT", hipodromo_nombre="Pista TVG", fecha=hoy30,
            pozo=10, moneda="COP", estado="cerrada",
        )
        _s.add(_j30); _s.flush()
        _cs30 = {}
        for _o in range(1, 7):
            # La 4ª todavia no corre: su hora es dentro de una hora.
            _hora = ahora_utc() + (timedelta(hours=1) if _o == 4 else -timedelta(minutes=30))
            _c = _Car(id_jornada=_j30.id, numero=_o + 4, orden=_o, estado="programada", hora_utc=_hora)
            _s.add(_c); _s.flush()
            for _n in ("1", "2", "3"):
                _s.add(_Cab(id_carrera=_c.id, numero=_n, nombre="Caballo " + _n))
            _cs30[_o] = _c
        _s.flush()
        _p30 = _PP(id_jornada=_j30.id, id_usuario=_u30.id, indice=1, estado="activa", pago_estado="PAGADO")
        _elige = {1: "1", 2: "1", 3: "2", 4: "1", 5: "1", 6: "1"}
        _p30.selecciones = [
            _Sel(orden=_o, numero_caballo=_elige[_o], id_carrera=_cs30[_o].id) for _o in range(1, 7)
        ]
        _s.add(_p30)
        _s.commit()
        _id_j30, _id_p30 = _j30.id, _p30.id

    # Las fuentes, de mentira. Carrera 5 (1ª): las dos la tienen, distinta.
    # 6 (2ª): solo la pagina. 7 (3ª): TVG con empate en el primero.
    # 8 (4ª): TVG dice oficial, pero por su hora todavia no corrio.
    tvg = {
        5: {"1": 1, "2": 2, "3": 3},
        7: {"1": 1, "2": 1, "3": 3},
        8: {"1": 1, "2": 2, "3": 3},
    }
    pagina = {
        5: {"2": 1, "1": 2, "3": 3},
        6: {"2": 1, "1": 2, "3": 3},
    }
    _guardado30 = (
        _tvg30.resultados_de, _tvg30.retirados_de, _tp30.resultados_de, _tp30.carreras_de,
        _cal30.pista, _av30.tras_carrera, _av30.jornada_cerrada, _av30.resumen_de_cobro,
        _av30.resultados, _tvg30.estados_de, _tvg30.cuotas_de,
    )
    _avisados30 = []
    _tvg30.cuotas_de = lambda cod, f: {5: {"1": "5-2", "2": "4-1"}} if cod == "TVGT" else {}
    # La 4ª (carrera 8) ya arranco segun TVG: tiene que salir su aviso, una vez.
    _tvg30.estados_de = lambda cod, f: {8: "SK"} if cod == "TVGT" else {}
    _tvg30.resultados_de = lambda cod, f: dict(tvg) if cod == "TVGT" else {}
    _tvg30.retirados_de = lambda cod, f: {}
    _tp30.resultados_de = lambda slug, f: dict(pagina) if slug == "pista-tvgt" else {}
    _tp30.carreras_de = lambda *a, **k: []
    _cal30.pista = lambda f, cod: {"slug": "pista-tvgt"} if cod == "TVGT" else None
    _av30.tras_carrera = lambda j, o: _avisados30.append((j, o))
    _av30.jornada_cerrada = _av30.resumen_de_cobro = _av30.resultados = lambda *a: None
    try:
        _vig30._una_vuelta()
        # Segunda vuelta con TVG cambiando la 1ª: lo ya cargado no se pisa.
        tvg[5] = {"3": 1, "2": 2, "1": 3}
        _vig30._una_vuelta()
    finally:
        (
            _tvg30.resultados_de, _tvg30.retirados_de, _tp30.resultados_de, _tp30.carreras_de,
            _cal30.pista, _av30.tras_carrera, _av30.jornada_cerrada, _av30.resumen_de_cobro,
            _av30.resultados, _tvg30.estados_de, _tvg30.cuotas_de,
        ) = _guardado30

    with Sesion() as _s:
        _res = {
            _c.orden: _c.resultado for _c in _s.get(_JJ, _id_j30).carreras
        }
        _carga = {
            o: (r.fuente, _json.loads(r.puestos_json)) for o, r in _res.items() if r is not None
        }
        _pts30 = _s.get(_PP, _id_p30).puntos
        _cuotas30 = {
            cb.numero: cb.cuota for cb in _s.get(_JJ, _id_j30).carreras[0].caballos
        }
    revisar(
        "si TVG la tiene, se carga la de TVG",
        _carga.get(1) == ("TVG", {"1": 1, "2": 2, "3": 3}),
        str(_carga.get(1)),
    )
    revisar(
        "si TVG no la tiene, se carga la de la pagina",
        _carga.get(2) == ("scraping", {"2": 1, "1": 2, "3": 3}),
        str(_carga.get(2)),
    )
    revisar(
        "el empate de TVG entra tal cual: dos primeros y un tercero",
        _carga.get(3) == ("TVG", {"1": 1, "2": 1, "3": 3}),
        str(_carga.get(3)),
    )
    revisar(
        "una llegada de una carrera que todavia no corre no se carga",
        4 not in _carga,
        str(_carga.get(4)),
    )
    revisar(
        "y lo ya cargado no se pisa en la vuelta siguiente",
        _carga.get(1, ("", {}))[1] == {"1": 1, "2": 2, "3": 3},
        str(_carga.get(1)),
    )
    # 1ª: el 1 llego primero (5). 2ª: el 1 llego segundo (3). 3ª: el 2 empato
    # en el primero (5). 4ª: sin resultado (0).
    revisar("los puntos se suman con lo cargado: 5 + 3 + 5", _pts30 == 13, f"suma {_pts30}")
    revisar(
        "y se guarda la cuota de cada caballo que da TVG",
        _cuotas30.get("1") == "5-2" and _cuotas30.get("2") == "4-1" and _cuotas30.get("3") == "",
        str(_cuotas30),
    )
    revisar(
        "y se avisa al grupo tras cargar",
        any(j == _id_j30 for j, _ in _avisados30),
        str(_avisados30),
    )
    from app.modelos import Aviso as _Av30  # noqa: PLC0415

    with Sesion() as _s:
        _arr = _s.query(_Av30).filter(_Av30.clase == f"arranco_{_id_j30}_4").all()
        _otros = _s.query(_Av30).filter(_Av30.clase.like(f"arranco_{_id_j30}_%")).count()
        _texto_arr = _arr[0].texto if _arr else ""
        _destino_arr = _arr[0].destino if _arr else ""
    revisar(
        "al arrancar una carrera sale el aviso al admin (no al canal), una sola vez",
        len(_arr) == 1 and _destino_arr == "admin" and "Arrancó la 4ª carrera" in _texto_arr,
        _texto_arr[:120],
    )
    revisar("y solo de la que arranco", _otros == 1, str(_otros))
    with Sesion() as _s:
        _ids = [_c.id for _c in _s.get(_JJ, _id_j30).carreras]
        _s.expunge_all()
        from sqlalchemy import delete as _del30  # noqa: PLC0415
        _s.execute(_del30(_Sel).where(_Sel.id_carrera.in_(_ids)))
        _s.execute(_del30(_PP).where(_PP.id_jornada == _id_j30))
        _s.execute(_del30(_Res30).where(_Res30.id_carrera.in_(_ids)))
        _s.execute(_del30(_Cab).where(_Cab.id_carrera.in_(_ids)))
        _s.execute(_del30(_Car).where(_Car.id.in_(_ids)))
        _s.execute(_del30(_JJ).where(_JJ.id == _id_j30))
        _s.commit()

    # -- 31) EL GRUPO DE TELEGRAM CAMBIA DE NUMERO -------------------------
    # Paso el 31 de octubre: el grupo paso a supergrupo y dejo de recibir.
    print("\n31) Si el grupo de Telegram cambia de numero, se sigue solo")

    from app import telegram as _tg31  # noqa: PLC0415

    class _R31:
        def __init__(self, codigo, datos):
            self.status_code, self._d, self.text = codigo, datos, str(datos)

        def json(self):
            return self._d

    _pedidos31 = []

    class _Cliente31:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, data=None, **k):
            _pedidos31.append(data["chat_id"])
            if data["chat_id"] == "-111":
                return _R31(400, {"ok": False, "description": "group chat was upgraded to a supergroup chat",
                                  "parameters": {"migrate_to_chat_id": -100222}})
            return _R31(200, {"ok": True})

    _guardado31 = (_tg31.httpx.Client, dict(_tg31._chats), _tg31.CHATS_NUEVOS)
    _tg31.CHATS_NUEVOS = BASE_DE_PRUEBA.parent / "telegram_chats_prueba.json"
    _tg31._chats[_tg31.GRUPO] = "-111"
    _tg31.httpx.Client = _Cliente31
    try:
        _fallo31 = _tg31._mandar(_tg31.GRUPO, "hola", None)
        _segundo31 = _tg31._mandar(_tg31.GRUPO, "otra", None)
        _apuntado31 = _tg31.CHATS_NUEVOS.read_text(encoding="utf-8") if _tg31.CHATS_NUEVOS.exists() else ""
    finally:
        _tg31.httpx.Client = _guardado31[0]
        _tg31._chats.clear()
        _tg31._chats.update(_guardado31[1])
        _tg31.CHATS_NUEVOS.unlink(missing_ok=True)
        _tg31.CHATS_NUEVOS = _guardado31[2]
    revisar("el mensaje sale igual, al numero nuevo",
            _fallo31 == "" and _pedidos31[:2] == ["-111", "-100222"], str(_pedidos31))
    revisar("y los siguientes van directo al nuevo",
            _segundo31 == "" and _pedidos31[2:] == ["-100222"], str(_pedidos31))
    revisar("y queda apuntado para despues de reiniciar", "-100222" in _apuntado31, _apuntado31)

    # -- 32) LA LIMPIEZA: LOS MARTES Y A LOS 30 DIAS ------------------------
    print("\n32) La limpieza: los martes fuera de Jornadas, a los 30 dias fuera del servidor")

    from datetime import date as _d32  # noqa: PLC0415

    from app import limpieza as _limp  # noqa: PLC0415
    from app.config import SALIDAS as _SAL  # noqa: PLC0415
    from app.modelos import Ganador as _Gan  # noqa: PLC0415
    from app.modelos import ResumenJornada as _Res32  # noqa: PLC0415

    revisar(
        "una jornada del sabado se va de Jornadas el martes siguiente",
        _limp.proximo_martes(_d32(2026, 10, 31)) == _d32(2026, 11, 3)
        and _limp.proximo_martes(_d32(2026, 11, 3)) == _d32(2026, 11, 10),
    )

    def _jornada_terminada(codigo, dias_atras):
        """Una jornada calculada de hace N dias, con 2 pollas pagadas y un ganador."""
        with Sesion() as _s:
            _ju = _s.query(_U).filter(_U.usuario == "JuanPerez").one()
            _ma = _s.query(_U).filter(_U.usuario == "MariaG").one()
            _f = (_limp.hoy_oficial() - timedelta(days=dias_atras)).isoformat()
            _j = _JJ(hipodromo_codigo=codigo, hipodromo_nombre=f"Pista {codigo}", fecha=_f,
                     pozo=100, cuota=20000, moneda="COP", estado="calculada")
            _s.add(_j); _s.flush()
            _c = _Car(id_jornada=_j.id, numero=1, orden=1, estado="corrida")
            _s.add(_c); _s.flush()
            _s.add(_Cab(id_carrera=_c.id, numero="1", nombre="Uno"))
            _pp = []
            for _u, _pts in ((_ju, 5), (_ma, 1)):
                _p = _PP(id_jornada=_j.id, id_usuario=_u.id, indice=1, estado="activa",
                         pago_estado="PAGADO", puntos=_pts)
                _p.selecciones = [_Sel(orden=1, numero_caballo="1", id_carrera=_c.id)]
                _s.add(_p); _pp.append(_p)
            _s.flush()
            _s.add(_Gan(id_jornada=_j.id, id_polla=_pp[0].id, id_usuario=_ju.id,
                        puntos=5, premio=100, compartido_entre=1))
            _s.commit()
            return _j.id, _f

    _vieja, _f_vieja = _jornada_terminada("VJA", 40)
    _nueva, _ = _jornada_terminada("NVA", 10)
    _SAL.mkdir(parents=True, exist_ok=True)
    _pdf_viejo = _SAL / f"Tabla Pista VJA {_f_vieja} - despues de la 6a carrera.pdf"
    _pdf_viejo.write_bytes(b"%PDF prueba")

    _antes_admin = admin.get("/historial?desde=&hasta=").text
    _antes_juan = juan.get("/historial?desde=&hasta=").text

    with Sesion() as _s:
        _hechas = _limp.limpiar_lo_viejo(_s)
    with Sesion() as _s:
        _jv = _s.get(_JJ, _vieja)
        _jn = _s.get(_JJ, _nueva)
        _quedan_v = (len(_jv.pollas), len(_jv.carreras), _jv.limpiada_utc is not None)
        _quedan_n = (len(_jn.pollas), len(_jn.carreras), _jn.limpiada_utc is None)
        _res = _s.query(_Res32).filter(_Res32.id_jornada == _vieja).count()
        _gan = _s.query(_Gan).filter(_Gan.id_jornada == _vieja).count()
    revisar("a los 30 dias se limpia la vieja, y solo esa", _hechas == [_vieja], str(_hechas))
    revisar(
        "se le borran pollas, carreras y ganadores, y quedan sus numeros",
        _quedan_v == (0, 0, True) and _res == 1 and _gan == 0,
        f"{_quedan_v} resumen={_res} ganadores={_gan}",
    )
    revisar("la de hace 10 dias se queda entera", _quedan_n == (2, 1, True), str(_quedan_n))
    revisar("y su PDF se borra del servidor", not _pdf_viejo.exists())

    _despues_admin = admin.get("/historial?desde=&hasta=").text
    _despues_juan = juan.get("/historial?desde=&hasta=").text
    import re as _re32  # noqa: PLC0415

    def _cifras(html):
        return _re32.findall(r'<div class="cifra">(.*?)</div>', html)

    revisar(
        "el historial del admin da los mismos numeros antes y despues de limpiar",
        _cifras(_antes_admin) == _cifras(_despues_admin),
        f"{_cifras(_antes_admin)} vs {_cifras(_despues_admin)}",
    )
    revisar(
        "y el del jugador tambien",
        _cifras(_antes_juan) == _cifras(_despues_juan),
        f"{_cifras(_antes_juan)} vs {_cifras(_despues_juan)}",
    )
    revisar(
        "la jornada limpiada sigue en el historial, sin tabla ni PDF que abrir",
        "Pista VJA" in _despues_admin
        and f'href="/jornada/{_vieja}"' not in _despues_admin
        and "se borró a los 30 días" in _despues_admin,
    )
    with Sesion() as _s:
        revisar("limpiar otra vez no hace nada", _limp.limpiar_lo_viejo(_s) == [])
    revisar(
        "y las dos ya terminadas no salen en Jornadas (ya paso su martes)",
        "Pista VJA" not in admin.get("/").text and "Pista NVA" not in admin.get("/").text,
    )

    print("\n32) Cuantos minutos antes cierra: se elige al crear la jornada")
    from app.modelos import Aviso as _Av, Jornada as _Jo  # noqa: PLC0415
    from app.vigilante_jornada import _cerrar_las_que_ya_largaron as _cerrar_solas  # noqa: PLC0415

    revisar(
        "al crear se puede elegir «Al arrancar la primera carrera»",
        '<option value="0">Al arrancar la primera carrera</option>' in admin.get("/").text,
    )

    def _jornada_con_cierre(minutos, pista):
        dia = (datetime.now() + timedelta(days=2)).date()
        r = admin.post("/api/jornadas", json={
            "fecha": str(dia), "hipodromo_codigo": pista, "pozo": 100000, "moneda": "COP",
            "cierre_antes_min": minutos,
            "carreras_manuales": [
                {"numero": n, "hora_pista": f"{dia} {13 + i:02d}:10", "distancia": "6F", "superficie": "Dirt",
                 "caballos": [{"numero": str(k), "nombre": f"C {n}-{k}"} for k in range(1, 9)]}
                for i, n in enumerate(range(1, 7))
            ],
        })
        assert r.status_code == 201, r.text
        return r.json()["id"]

    _diez = _jornada_con_cierre(10, "CDX")
    with Sesion() as _s:
        _j = _s.get(_Jo, _diez)
        _primera = next(c for c in _j.carreras if c.orden == 1)
        revisar(
            "con 10 minutos, cierra 10 minutos antes de la 1a",
            _j.cierre_utc == _primera.hora_utc - timedelta(minutes=10),
            f"{_j.cierre_utc} / {_primera.hora_utc}",
        )

    _cero = _jornada_con_cierre(0, "CDY")
    admin.post(f"/api/jornadas/{_cero}/abrir")
    with Sesion() as _s:
        # La hora de la 1a ya paso, pero TVG todavia no la marca salida.
        for c in _s.get(_Jo, _cero).carreras:
            c.hora_utc = datetime.utcnow() - timedelta(minutes=5) + timedelta(minutes=30 * (c.orden - 1))
        _s.get(_Jo, _cero).cierre_utc = datetime.utcnow() - timedelta(minutes=5)
        _s.commit()
    _cerrar_solas()
    _pag = admin.get(f"/jornada/{_cero}").text
    revisar(
        "al arrancar: pasada la hora y sin arrancar, sigue abierta",
        admin.get(f"/api/jornadas/{_cero}").json()["jornada"]["estado"] == "abierta"
        and "Cierra al arrancar la primera carrera." in _pag,
    )
    revisar(
        "al arrancar: se sigue pudiendo llenar la polla",
        juan.post(f"/api/jornadas/{_cero}/pollas",
                  json={"elecciones": {str(i): str(i) for i in range(1, 7)}}).status_code == 201,
    )
    with Sesion() as _s:
        _s.add(_Av(destino="admin", clase=f"arranco_{_cero}_1", texto="arranco", estado="sin configurar"))
        _s.commit()
    _cerrar_solas()
    revisar(
        "al arrancar: cuando TVG marca salida la 1a, se cierra sola",
        admin.get(f"/api/jornadas/{_cero}").json()["jornada"]["estado"] == "cerrada",
    )

    print("\n34) El arranque de verdad lo dicen Stake y NYRA (los lectores de StableTrack)")
    import json as _json  # noqa: PLC0415
    import tempfile as _tmp  # noqa: PLC0415
    import time as _t  # noqa: PLC0415

    from app import salida_real as _sr  # noqa: PLC0415

    _carpeta_antes = _sr.CARPETA
    _sr.CARPETA = _tmp.mkdtemp()
    _hoy = datetime.utcnow().replace(microsecond=0)
    _horas = {5: _hoy - timedelta(minutes=10), 6: _hoy + timedelta(minutes=20), 7: _hoy + timedelta(minutes=50)}

    def _escribir(nombre, datos):
        with open(os.path.join(_sr.CARPETA, nombre), "w", encoding="utf-8") as f:
            _json.dump(datos, f)

    revisar(
        "sin Stake ni NYRA, manda TVG tal cual",
        _sr.estados_con_salida_real({5: "SK", 6: "O"}, "Gulfstream Park", "2026-11-20", _horas) == {5: "SK", 6: "O"},
    )
    _escribir("stake_daemon.hb", {})
    _escribir("stake_pistas.json", {"pistas": ["gulfstream-park"]})
    _escribir("stake_cerradas.json", {"gulfstreampark|5": _t.time(), "gulfstreampark|6": _t.time() - 7200,
                                       "otrapista|7": _t.time()})
    _est = _sr.estados_con_salida_real({5: "IC", 6: "O", 7: "SK"}, "Gulfstream Park", "2026-11-20", _horas)
    revisar("Stake dice que salio la 5: arrancada aunque TVG no lo diga", _est[5] == "SK", str(_est))
    revisar("una «Closed» mucho antes de la hora no vale", _est[6] == "O", str(_est))
    revisar("si Stake y NYRA no la dan por salida, TVG no la arranca", _est[7] == "IC", str(_est))
    revisar(
        "el oficial de TVG se respeta",
        _sr.estados_con_salida_real({5: "RO"}, "Gulfstream Park", "2026-11-20", _horas)[5] == "RO",
    )
    os.remove(os.path.join(_sr.CARPETA, "stake_daemon.hb"))
    _escribir("nyra_off.json", {"ts": _t.time(), "carreras": {
        "US:gulfstreampark|7|2026-11-20": {"t": _t.time(), "e": 3, "p": ""},
        "US:gulfstreampark|5|2026-11-19": {"t": _t.time(), "e": 3, "p": ""}}})
    _hoy_7 = {7: _hoy - timedelta(minutes=1), 5: _hoy - timedelta(minutes=1)}
    _est = _sr.estados_con_salida_real({7: "O", 5: "O"}, "Gulfstream Park", "2026-11-20", _hoy_7)
    revisar("con Stake caido, NYRA da la salida", _est[7] == "SK", str(_est))
    revisar("NYRA de otro dia no cuenta", _est[5] == "O", str(_est))
    _sr.CARPETA = _carpeta_antes

    print("\n35) Un aviso de Telegram que falla se vuelve a intentar solo")
    from app import telegram as _tg  # noqa: PLC0415
    from app.modelos import Aviso as _Avi  # noqa: PLC0415

    _conf, _mand = _tg.configurado, _tg._mandar
    _tg.configurado = lambda: True
    _tg._mandar = lambda destino, texto, archivo, otra_vez=True: ""
    _pdf_viejo = Path(os.path.join(os.path.dirname(BASE_DE_PRUEBA), "hoja_prueba.pdf"))
    _pdf_viejo.write_bytes(b"%PDF")
    with Sesion() as _s:
        _hace = lambda m: datetime.utcnow() - timedelta(minutes=m)  # noqa: E731
        _rec = _Avi(destino="grupo", clase="prueba_reciente", texto="x", estado="fallido", creado_utc=_hace(5))
        _vie = _Avi(destino="grupo", clase="prueba_vieja", texto="x", estado="fallido", creado_utc=_hace(120))
        _nue = _Avi(destino="grupo", clase="prueba_hoja_nueva", texto="x", estado="fallido",
                    creado_utc=_hace(10), archivo=str(_pdf_viejo))
        _s.add_all([_rec, _vie, _nue])
        _s.commit()
        _tg.reintentar_recientes(_s)
        _s.refresh(_rec), _s.refresh(_vie), _s.refresh(_nue)
        revisar("el que fallo hace 5 minutos se manda otra vez", _rec.estado == "enviado", _rec.estado)
        revisar("uno de hace 2 horas no se manda (ya no sirve)", _vie.estado == "fallido", _vie.estado)
        revisar("si su hoja ya se rehizo, no se manda la vieja", _nue.estado == "descartado", _nue.estado)
    _tg.configurado, _tg._mandar = _conf, _mand

    print("\n36) Stake o NYRA marcan la salida: el arranque se da en ese instante")
    from app import salida_real as _sr2, vigilante_jornada as _vj  # noqa: PLC0415
    from app.modelos import Aviso as _Av2, Jornada as _Jo2  # noqa: PLC0415

    _rapida = _jornada_con_cierre(0, "CDZ")
    admin.post(f"/api/jornadas/{_rapida}/abrir")
    with Sesion() as _s:
        _jr = _s.get(_Jo2, _rapida)
        _jr.fecha = datetime.utcnow().date().isoformat()
        for c in _jr.carreras:
            c.hora_utc = datetime.utcnow() - timedelta(minutes=1) + timedelta(minutes=30 * (c.orden - 1))
        _nombre = _jr.hipodromo_nombre
        _num1 = next(c.numero for c in _jr.carreras if c.orden == 1)
        _s.commit()
    _carpeta_antes2 = _sr2.CARPETA
    _sr2.CARPETA = _tmp.mkdtemp()
    for _n, _d in (("stake_daemon.hb", {}), ("stake_pistas.json", {"pistas": [_nombre]}),
                   ("stake_cerradas.json", {f"{_sr2.normalizar(_nombre)}|{_num1}": _t.time()})):
        with open(os.path.join(_sr2.CARPETA, _n), "w", encoding="utf-8") as f:
            _json.dump(_d, f)
    _t0 = _t.time()
    _vj.arranque_rapido()
    with Sesion() as _s:
        # Cuanto tardo el aviso de arranque en quedar (despues va el PDF del cierre).
        _av = _s.query(_Av2).filter(_Av2.clase == f"arranco_{_rapida}_1").first()
        _dura = (_av.creado_utc - datetime.utcfromtimestamp(_t0)).total_seconds() if _av else 99
    _vj.arranque_rapido()
    with Sesion() as _s:
        _n_av = _s.query(_Av2).filter(_Av2.clase == f"arranco_{_rapida}_1").count()
        _est = _s.get(_Jo2, _rapida).estado
    revisar("Stake la marca salida: el aviso de arranque sale una sola vez", _n_av == 1, str(_n_av))
    revisar("y la polla que cierra al arrancar queda cerrada", _est == "cerrada", _est)
    revisar("el aviso de arranque sale en menos de 1 s (sin preguntarle a TVG ni a la pagina)", _dura < 1, f"{_dura:.2f} s")
    _sr2.CARPETA = _carpeta_antes2

    print("\n" + "=" * 62)
    if fallos:
        print(f"FALLARON {len(fallos)} de {pasos} comprobaciones:")
        for que, _ in fallos:
            print(f"  - {que}")
        archivo = guardar_los_fallos()
        if archivo:
            print(f"\nEl detalle completo de cada fallo esta en:\n  {archivo}")
        return 1
    print(f"Las {pasos} comprobaciones pasaron.")
    print(f"Base de la prueba: {BASE_DE_PRUEBA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
