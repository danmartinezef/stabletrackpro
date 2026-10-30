# -*- coding: utf-8 -*-
"""La conexion a la base propia de El Burro."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BURRO_DB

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
]


def crear_tablas() -> None:
    from app import modelos  # noqa: F401  (registra los modelos antes de crear)

    Base.metadata.create_all(motor)
    _poner_columnas_al_dia()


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


def dame_db() -> Iterator[Session]:
    db = Sesion()
    try:
        yield db
    finally:
        db.close()
