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
    ("usuarios", "pago_sin_clave_hasta", "DATETIME"),
]


def crear_tablas() -> None:
    from app import modelos  # noqa: F401  (registra los modelos antes de crear)

    Base.metadata.create_all(motor)
    _poner_columnas_al_dia()
    _quitar_lo_de_las_combinaciones()


def _quitar_lo_de_las_combinaciones() -> None:
    """Se fue la regla de «no hay dos pollas con los mismos seis caballos».

    Con ella se van sus herramientas: la FIRMA -las seis elecciones hechas
    un hash, que servia para comparar- y la marca FORZADA, que existia solo
    para dejar pasar la unica excepcion que esa regla admitia. Sin regla no
    hay excepcion, y una columna que ya no significa nada acaba leyendose
    como si significara algo.

    SQLite no deja quitar columnas ni restricciones de una tabla: hay que
    rehacerla sin ellas, copiando las filas. Se hace una sola vez; si ya
    esta hecho, no toca nada.
    """
    with motor.begin() as con:
        fila = con.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='pollas'"
        ).fetchone()
        if not fila or not fila[0]:
            return
        creacion = fila[0]
        sobra = ("firma", "forzada", "una_combinacion_por_jornada")
        if not any(p in creacion for p in sobra):
            return  # ya esta hecho

        fuera = []
        for ln in creacion.splitlines():
            pelado = ln.strip().strip(",").lower()
            if pelado.startswith(("firma ", "forzada ")) or "una_combinacion_por_jornada" in ln:
                continue
            fuera.append(ln)
        nuevo = chr(10).join(fuera).replace(
            "CREATE TABLE pollas", "CREATE TABLE pollas_rehecha", 1
        )

        columnas = [
            f[1]
            for f in con.exec_driver_sql("PRAGMA table_info(pollas)").fetchall()
            if f[1] not in ("firma", "forzada")
        ]
        lista = ", ".join(f'"{c}"' for c in columnas)

        con.exec_driver_sql("DROP INDEX IF EXISTS ux_pollas_combinacion")
        con.exec_driver_sql("DROP INDEX IF EXISTS ix_pollas_firma")
        con.exec_driver_sql(nuevo)
        con.exec_driver_sql(
            f"INSERT INTO pollas_rehecha ({lista}) SELECT {lista} FROM pollas"
        )
        con.exec_driver_sql("DROP TABLE pollas")
        con.exec_driver_sql("ALTER TABLE pollas_rehecha RENAME TO pollas")
        for sql in (
            "CREATE INDEX IF NOT EXISTS ix_pollas_id_usuario ON pollas (id_usuario)",
            "CREATE INDEX IF NOT EXISTS ix_pollas_id_jornada ON pollas (id_jornada)",
        ):
            con.exec_driver_sql(sql)
        print("[base] fuera la firma: ya se pueden repetir combinaciones")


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
