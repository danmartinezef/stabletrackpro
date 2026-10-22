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


def crear_tablas() -> None:
    from app import modelos  # noqa: F401  (registra los modelos antes de crear)

    Base.metadata.create_all(motor)


def dame_db() -> Iterator[Session]:
    db = Sesion()
    try:
        yield db
    finally:
        db.close()
