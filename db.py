"""Conexión a PostgreSQL (una conexión por petición)."""
import os
from contextlib import contextmanager

import psycopg2


@contextmanager
def conexion():
    """Abre una conexión; hace commit si todo sale bien y rollback si hay error."""
    con = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "tuluaeco_vector"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.environ["DB_PASSWORD"],
    )
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
