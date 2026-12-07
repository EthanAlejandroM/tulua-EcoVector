"""Conexión a PostgreSQL (una conexión por petición)."""
import os
from contextlib import contextmanager

import psycopg2


@contextmanager
def conexion():
    """Abre una conexión; hace commit si todo sale bien y rollback si hay error."""
    try:
        con = psycopg2.connect(
            host=os.getenv("DB_HOST", "localhost"),
            port=os.getenv("DB_PORT", "5432"),
            dbname=os.getenv("DB_NAME", "tuluaeco_vector"),
            user=os.getenv("DB_USER", "postgres"),
            password=os.environ["DB_PASSWORD"],
        )
    except UnicodeDecodeError as e:
        # En Windows con PostgreSQL en español, el mensaje de error del servidor llega en
        # cp1252 y psycopg2 falla al leerlo como UTF-8, ocultando la causa real.
        real = e.object.decode("cp1252", errors="replace")
        raise RuntimeError(f"No se pudo conectar a PostgreSQL: {real.strip()}") from None
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
