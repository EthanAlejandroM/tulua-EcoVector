"""Espejo Postgres -> Firestore (colección `reportes`).

Postgres sigue siendo la fuente de verdad. Firestore guarda una copia mínima de cada
reporte para que las pantallas se actualicen solas (onSnapshot) sin consultar cada 4 s.

Qué se copia (documento `reportes/{id}`):
  estado, nivel, puntaje, ia_estado, barrio, creado_en, analizado_en, cerrado_en,
  uid (firebase_uid del autor) y sincronizado_en (hora del servidor de Firestore).
NO se copian: foto, descripción, nombre/correo, coordenadas ni notas de cierre.

Si Firestore falla, NO se rompe nada: se registra el error y el reporte queda en
Postgres. Para volver a copiar todo:   flask --app app sincronizar
"""
import logging
import threading

from firebase_admin import firestore
from psycopg2.extras import RealDictCursor

from db import conexion

log = logging.getLogger("sincronizacion")

COLECCION = "reportes"
TIMEOUT_S = 5  # que una caída de Firestore no deje colgada la petición del usuario

# Lee de Postgres y escribe en Firestore dentro del mismo candado: así dos escrituras
# seguidas (p. ej. "IA terminó" y "central cambió el estado") no se pisan con datos viejos.
# (Protege dentro de un proceso; con varios procesos, `sincronizar` corrige cualquier desfase.)
_candado = threading.Lock()

_SQL = """
    SELECT r.id, r.estado, r.nivel_riesgo, r.puntaje_riesgo, r.ia_estado,
           r.creado_en, r.analizado_en, r.cerrado_en,
           b.nombre AS barrio, u.firebase_uid AS uid
    FROM reportes r
    JOIN usuarios u ON u.id = r.usuario_id
    LEFT JOIN barrios b ON b.id = r.barrio_id
"""


def _documento(fila: dict) -> dict:
    return {
        "estado": fila["estado"],
        "nivel": fila["nivel_riesgo"],          # None mientras la IA no clasifica
        "puntaje": fila["puntaje_riesgo"],
        "ia_estado": fila["ia_estado"],
        "barrio": fila["barrio"],
        "creado_en": fila["creado_en"],
        "analizado_en": fila["analizado_en"],
        "cerrado_en": fila["cerrado_en"],
        "uid": fila["uid"],
        "sincronizado_en": firestore.SERVER_TIMESTAMP,
    }


def sincronizar_reporte(reporte_id: int) -> bool:
    """Copia un reporte a Firestore. Nunca lanza excepción; devuelve True si se copió."""
    try:
        with _candado:
            with conexion() as con, con.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(_SQL + " WHERE r.id = %s", (reporte_id,))
                fila = cur.fetchone()
            if fila is None:
                return False
            firestore.client().collection(COLECCION).document(str(reporte_id)).set(
                _documento(fila), retry=None, timeout=TIMEOUT_S
            )
        return True
    except Exception:
        log.exception("No se pudo copiar el reporte %s a Firestore (queda en Postgres)", reporte_id)
        return False


def sincronizar_todo() -> tuple[int, int]:
    """Copia todos los reportes y borra de Firestore los que ya no existen en Postgres.

    Devuelve (copiados, eliminados). Aquí SÍ se propagan los errores: es un comando manual.
    """
    db = firestore.client()
    with _candado:
        with conexion() as con, con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(_SQL + " ORDER BY r.id")
            filas = cur.fetchall()

        col = db.collection(COLECCION)
        for i in range(0, len(filas), 400):          # lotes (límite de Firestore: 500)
            lote = db.batch()
            for f in filas[i:i + 400]:
                lote.set(col.document(str(f["id"])), _documento(f))
            lote.commit()

        vigentes = {str(f["id"]) for f in filas}
        sobrantes = [d.reference for d in col.select([]).stream() if d.id not in vigentes]
        for i in range(0, len(sobrantes), 400):
            lote = db.batch()
            for ref in sobrantes[i:i + 400]:
                lote.delete(ref)
            lote.commit()
    return len(filas), len(sobrantes)
