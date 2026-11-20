# -*- coding: utf-8 -*-
"""La conexion a la base propia de El Burro."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BURRO_DB, CUOTA_POLLA

motor = create_engine(
    f"sqlite:///{BURRO_DB.as_posix()}",
    connect_args={"check_same_thread": False},
    future=True,
)


@event.listens_for(motor, "connect")
def _ajustes_sqlite(con, _registro):  # noqa: ANN001
    """Claves ajenas y WAL.

    SQLite trae las claves ajenas APAGADAS. Sin esta linea, una polla puede
    quedar apuntando a una jornada borrada y nadie se entera hasta que el PDF
    sale vacio. WAL es para que el admin pueda leer mientras alguien escribe.
    """
    cur = con.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.close()


Sesion = sessionmaker(bind=motor, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


# Columnas que se agregaron DESPUES de que la base ya estaba andando.
# `create_all` crea tablas que faltan, pero no toca las que ya existen: si una
# columna nueva no se agrega a mano, la base de Danny sigue sin ella y todo
# revienta al leerla. Cada linea es "tabla", "columna", "tipo".
COLUMNAS_NUEVAS = [
    ("pollas", "llenada_por", "INTEGER"),
    ("usuarios", "codigo_activacion", "TEXT DEFAULT ''"),
    ("selecciones", "numero_original", "TEXT DEFAULT ''"),
    ("usuarios", "pago_sin_clave_hasta", "DATETIME"),
    ("caballos", "cuota", "TEXT DEFAULT ''"),
    ("jornadas", "limpiada_utc", "DATETIME"),
    ("jornadas", "cierre_antes_min", "INTEGER"),
]


def crear_tablas() -> None:
    from app import modelos  # noqa: F401  (registra los modelos antes de crear)

    Base.metadata.create_all(motor)
    _poner_columnas_al_dia()
    _quitar_lo_de_las_combinaciones()


def _quitar_lo_de_las_combinaciones() -> None:
    """Se fue la regla de «no hay dos pollas con los mismos seis caballos».

    Con ella se van sus herramientas, que no significan nada sin la regla:
    la FIRMA -las seis elecciones hechas un hash, que servia para comparar-
    y la marca FORZADA, que existia solo para dejar pasar la unica
    excepcion que esa regla admitia. Una columna que ya no significa nada
    acaba leyendose como si significara algo.

    SQLite no deja quitar columnas ni restricciones: hay que rehacer la
    tabla. Y SE REHACE DESDE EL MODELO, no editando el CREATE que guarda la
    base. Editarlo fallo dos veces por el mismo motivo -el texto guardado no
    es el que uno escribio-: SQLite entrecomilla el nombre al renombrar una
    tabla, asi que el reemplazo no encontraba nada y se intentaba crear
    «pollas» otra vez; y una columna agregada despues con ALTER queda pegada
    al final de otra linea, asi que quitarla por lineas no la quitaba.
    Partiendo del modelo no hay nada que adivinar.

    Se hace una sola vez; si ya esta hecho, no toca nada.
    """
    from sqlalchemy import inspect  # noqa: PLC0415

    from app.modelos import Polla  # noqa: PLC0415

    mirada = inspect(motor)
    if "pollas" not in mirada.get_table_names():
        return
    tenia = {c["name"] for c in mirada.get_columns("pollas")}
    sobran = {"firma", "forzada"} & tenia
    if not sobran:
        return  # ya esta hecho

    with motor.begin() as con:
        # Mientras se rehace, las claves ajenas no miran: durante un rato hay
        # dos tablas con las mismas filas y se tira la vieja. Al cerrar la
        # operacion se vuelven a mirar, asi que nada queda suelto.
        con.exec_driver_sql("PRAGMA defer_foreign_keys = ON")

        # Los indices viejos se van ANTES: el nombre lo quiere la tabla nueva.
        for (nombre,) in con.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='index' "
            "AND tbl_name='pollas' AND sql IS NOT NULL"
        ).fetchall():
            con.exec_driver_sql(f'DROP INDEX IF EXISTS "{nombre}"')

        # En el MISMO juego de tablas, no en uno aparte: si no, las claves
        # ajenas no encuentran a «usuarios» ni a «jornadas» y no se crea.
        nueva = Polla.__table__.to_metadata(Base.metadata, name="pollas_rehecha")
        nueva.create(bind=con)

        comunes = [c.name for c in nueva.columns if c.name in tenia]
        lista = ", ".join(f'"{c}"' for c in comunes)
        con.exec_driver_sql(
            f"INSERT INTO pollas_rehecha ({lista}) SELECT {lista} FROM pollas"
        )
        con.exec_driver_sql("DROP TABLE pollas")
        con.exec_driver_sql("ALTER TABLE pollas_rehecha RENAME TO pollas")
        print(f"[base] fuera de pollas: {', '.join(sorted(sobran))}")

    # La tabla de paso no se queda apuntada: ya no existe.
    Base.metadata.remove(nueva)


# Valores que cambiaron de nombre despues de que la base ya estaba andando.
# No es cosmetico: la pantalla compara contra estas palabras, asi que una fila
# vieja con el nombre viejo se quedaria sin salir donde toca.
VALORES_RENOMBRADOS = [
    ("pollas", "pago_estado", "NO PAGADO", "POR CONFIRMAR"),
    ("movimientos_pago", "estado", "NO PAGADO", "POR CONFIRMAR"),
]


def _poner_columnas_al_dia() -> None:
    with motor.begin() as con:
        for tabla, columna, tipo in COLUMNAS_NUEVAS:
            existentes = {
                f[1] for f in con.exec_driver_sql(f"PRAGMA table_info({tabla})").fetchall()
            }
            if not existentes:
                continue  # la tabla todavia no existe: create_all la hara
            if columna not in existentes:
                con.exec_driver_sql(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")
                print(f"[base] agregada la columna {tabla}.{columna}")

        for tabla, columna, viejo, nuevo in VALORES_RENOMBRADOS:
            existe = con.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tabla,)
            ).fetchone()
            if not existe:
                continue
            r = con.exec_driver_sql(
                f"UPDATE {tabla} SET {columna} = ? WHERE {columna} = ?", (nuevo, viejo)
            )
            if r.rowcount:
                print(f"[base] {tabla}.{columna}: {r.rowcount} filas «{viejo}» -> «{nuevo}»")

        # LAS JORNADAS QUE QUEDARON SIN PRECIO. Cuando la cuota la escribia
        # el admin, alguna quedo en 0 por olvido y sus cobros salian en 0.
        # La cuota ya es fija; esto arregla las que nacieron antes.
        if con.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='jornadas'"
        ).fetchone():
            r = con.exec_driver_sql(
                "UPDATE jornadas SET cuota = ? WHERE cuota IS NULL OR cuota <= 0",
                (CUOTA_POLLA,),
            )
            if r.rowcount:
                print(f"[base] jornadas sin cuota: {r.rowcount} puestas en {CUOTA_POLLA:.0f}")

        _nombres_y_telefonos_al_dia(con)


def _nombres_y_telefonos_al_dia(con) -> None:
    """Las cuentas de antes de exigir «+57...» y el nombre con mayuscula.

    Los nombres se escriben bien sin mas. Los telefonos se pegan, y si son un
    celular de Colombia sin codigo (10 cifras que empiezan por 3) se les pone
    el +57. Lo que no se pueda adivinar se queda como estaba.
    """
    import re  # noqa: PLC0415

    from app.rutas.admin import nombre_bien_escrito  # noqa: PLC0415

    if not con.exec_driver_sql(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='usuarios'"
    ).fetchone():
        return
    cambiados = 0
    for ident, nombre, tel in con.exec_driver_sql(
        "SELECT id, nombre_real, telefono FROM usuarios"
    ).fetchall():
        nuevo_nombre = nombre_bien_escrito(nombre or "") or (nombre or "")
        nuevo_tel = re.sub(r"\s+", "", tel or "")
        if re.fullmatch(r"3\d{9}", nuevo_tel):
            nuevo_tel = "+57" + nuevo_tel
        if (nuevo_nombre, nuevo_tel) != (nombre, tel):
            con.exec_driver_sql(
                "UPDATE usuarios SET nombre_real = ?, telefono = ? WHERE id = ?",
                (nuevo_nombre, nuevo_tel, ident),
            )
            cambiados += 1
    if cambiados:
        print(f"[base] nombres y telefonos puestos al dia: {cambiados} cuentas")


def dame_db() -> Iterator[Session]:
    db = Sesion()
    try:
        yield db
    finally:
        db.close()
