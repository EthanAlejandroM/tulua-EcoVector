"""TuluaEco-Vector · primer avance: registro, inicio de sesión y roles.

Flujo:
  * Firebase Authentication guarda el correo y la contraseña.
  * PostgreSQL guarda el perfil (nombre y ROL). El rol se lee SIEMPRE de la
    base de datos, nunca de lo que envía el navegador.
  * Para ser "Control de riesgo" el correo debe pertenecer a un dominio de
    la tabla dominios_autorizados Y estar verificado.
"""
import io
import json
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

import click
import firebase_admin
from dotenv import load_dotenv
from firebase_admin import auth, credentials
from flask import (Flask, Response, abort, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from psycopg2.extras import RealDictCursor

load_dotenv()

import fotos  # noqa: E402
from blog_html import limpiar_html, texto_plano  # noqa: E402
import ia  # noqa: E402  (lee OLLAMA_* del .env, por eso va después de load_dotenv)
import sincronizacion  # noqa: E402  (espejo Postgres -> Firestore)
from db import conexion  # noqa: E402  (después de cargar el .env)

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,  # foto de hasta 10 MB
)

# Las fotos se guardan fuera de /static: solo se sirven con sesión (ruta /foto/<id>)
UPLOAD_DIR = os.path.abspath(os.getenv("UPLOAD_DIR", "uploads"))

# El proyecto es solo de Tuluá: se rechazan ubicaciones fuera de esta caja.
# Valores por defecto = municipio de Tuluá con margen. Ajustables en el .env.
TULUA = {
    "centro": (4.0847, -76.1954),
    "lat_min": float(os.getenv("TULUA_LAT_MIN", "3.95")),
    "lat_max": float(os.getenv("TULUA_LAT_MAX", "4.25")),
    "lng_min": float(os.getenv("TULUA_LNG_MIN", "-76.40")),
    "lng_max": float(os.getenv("TULUA_LNG_MAX", "-75.95")),
}
REPORTES_POR_HORA = 5  # evita abuso (y satura menos a Ollama)

firebase_admin.initialize_app(
    credentials.Certificate(os.environ["FIREBASE_CREDENTIALS"])
)

# Configuración pública del SDK web de Firebase (no es secreta)
FIREBASE_CONFIG = {
    "apiKey": os.getenv("FIREBASE_API_KEY", ""),
    "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", ""),
    "projectId": os.getenv("FIREBASE_PROJECT_ID", ""),
    "appId": os.getenv("FIREBASE_APP_ID", ""),
}

ROLES = ("ciudadano", "control_riesgo")
CORREO_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
EXIGIR_VERIFICACION_A_TODOS = (
    os.getenv("EXIGIR_VERIFICACION_A_TODOS", "false").lower() == "true"
)


# Identificador de este arranque de Flask. Cambia cada vez que el servidor se reinicia
# (también cuando el modo debug recarga por un cambio en el código). Las sesiones
# abiertas antes del reinicio dejan de valer y la persona vuelve al inicio de sesión.
ARRANQUE_ID = secrets.token_hex(8)
# Páginas que se pueden ver sin sesión (no se redirigen al login)
RUTAS_PUBLICAS = {"inicio", "informacion", "static", "api_registro", "api_sesion", "salir"}


@app.before_request
def cerrar_sesiones_de_otro_arranque():
    if "usuario_id" not in session or session.get("arranque") == ARRANQUE_ID:
        return None
    session.clear()
    if request.endpoint in RUTAS_PUBLICAS:
        return None
    if request.path.startswith("/api/"):
        return jsonify(ok=False, mensaje="La sesión se cerró. Vuelve a iniciar sesión.", codigo=None), 401
    return redirect(url_for("inicio"))


# ---------------------------------------------------------------- utilidades
def error(mensaje, codigo_http, codigo=None):
    return jsonify(ok=False, mensaje=mensaje, codigo=codigo), codigo_http


def login_requerido(f):
    @wraps(f)
    def envoltura(*args, **kwargs):
        if "usuario_id" not in session:
            return redirect(url_for("inicio"))
        return f(*args, **kwargs)

    return envoltura


def rol_requerido(rol):
    def decorador(f):
        @wraps(f)
        @login_requerido
        def envoltura(*args, **kwargs):
            if session.get("rol") != rol:
                abort(403)
            return f(*args, **kwargs)

        return envoltura

    return decorador


def hace(momento):
    """'hace 5 min', 'hace 2 días'... para mostrar fechas de forma humana."""
    seg = max(0, int((datetime.now(timezone.utc) - momento).total_seconds()))
    if seg < 60:
        return "hace un momento"
    for unidad, tam in (("día", 86400), ("h", 3600), ("min", 60)):
        n = seg // tam
        if n >= 1:
            if unidad == "día":
                return f"hace {n} día{'s' if n != 1 else ''}"
            return f"hace {n} {unidad}"


TZ_CO = timezone(timedelta(hours=-5))  # Colombia no tiene horario de verano
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


@app.context_processor
def datos_comunes():
    """Variables disponibles en todas las plantillas (por ejemplo, el año del pie de página)."""
    return {"anio_actual": datetime.now(TZ_CO).year, "notificaciones_ciudadano": notificaciones_ciudadano}


def notificaciones_ciudadano():
    """Avisos del ciudadano: cada cambio de estado (o nota) que Control de riesgo hizo en
    sus reportes. "Nuevas" = posteriores a la última vez que abrió la campana.
    Se calcula una sola vez por petición. Si falta sql/08, no rompe la página."""
    if "notificaciones" in g:
        return g.notificaciones
    datos = {"nuevas": 0, "lista": []}
    if session.get("rol") == "ciudadano":
        try:
            with conexion() as con:
                with con.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(
                        """
                        SELECT h.id, h.reporte_id, h.estado_anterior, h.estado_nuevo, h.nota,
                               h.creado_en, r.descripcion,
                               h.creado_en > u.notificaciones_vistas_en AS nueva
                        FROM reporte_historial h
                        JOIN reportes r ON r.id = h.reporte_id
                        JOIN usuarios u ON u.id = r.usuario_id
                        WHERE r.usuario_id = %s
                        ORDER BY h.creado_en DESC
                        LIMIT 15
                        """,
                        (session["usuario_id"],),
                    )
                    datos["lista"] = cur.fetchall()
                    cur.execute(
                        """
                        SELECT count(*) AS n
                        FROM reporte_historial h
                        JOIN reportes r ON r.id = h.reporte_id
                        JOIN usuarios u ON u.id = r.usuario_id
                        WHERE r.usuario_id = %s AND h.creado_en > u.notificaciones_vistas_en
                        """,
                        (session["usuario_id"],),
                    )
                    datos["nuevas"] = cur.fetchone()["n"]
        except Exception as e:  # p. ej. aún no se ejecutó sql/08_notificaciones.sql
            logging.warning("No se pudieron leer las notificaciones: %s", e)
            datos = {"nuevas": 0, "lista": []}
    g.notificaciones = datos
    return datos


def hora(momento):
    """'7:02 p. m.' (hoy) o '5 dic, 7:02 p. m.' (otro día), en hora de Colombia."""
    m = momento.astimezone(TZ_CO)
    reloj = f"{m.hour % 12 or 12}:{m.minute:02d} {'a. m.' if m.hour < 12 else 'p. m.'}"
    if m.date() == datetime.now(TZ_CO).date():
        return reloj
    return f"{m.day} {MESES[m.month - 1]}, {reloj}"


def titulo(texto, largo=70):
    """Título corto a partir de la descripción: primera frase o los primeros caracteres."""
    t = " ".join((texto or "").split())
    corte = t.find(". ")
    if 0 < corte <= largo:
        return t[:corte]
    return t if len(t) <= largo else t[: largo - 1].rstrip() + "…"


app.jinja_env.filters["hace"] = hace
app.jinja_env.filters["hora"] = hora
app.jinja_env.filters["titulo"] = titulo
app.jinja_env.filters["cod"] = lambda n: f"#{int(n):04d}"
ESTADOS = {"pendiente": "Pendiente", "en_atencion": "En atención", "resuelto": "Resuelto"}
NIVELES = {"bajo": "Bajo", "medio": "Medio", "alto": "Alto"}
app.jinja_env.globals.update(ESTADOS=ESTADOS, NIVELES=NIVELES, FIREBASE_CONFIG=FIREBASE_CONFIG)


# ------------------------------------------------------------------- páginas
@app.get("/")
def inicio():
    if "usuario_id" in session:
        return redirect(url_for("mapa"))
    return render_template("login.html", firebase_config=FIREBASE_CONFIG)


def indicadores(cur):
    """Tarjetas de resumen de Control de riesgo (se muestran en Historial)."""
    cur.execute(
        """
        SELECT
          count(*) FILTER (WHERE creado_en > now() - interval '7 days')            AS total_7d,
          count(*) FILTER (WHERE nivel_riesgo = 'alto' AND estado <> 'resuelto')   AS alto_abiertos,
          count(*) FILTER (WHERE estado = 'pendiente')                             AS pendientes,
          count(*) FILTER (WHERE estado = 'en_atencion')                           AS en_atencion,
          count(*) FILTER (WHERE estado = 'resuelto'
                           AND cerrado_en > now() - interval '7 days')             AS resueltos_7d
        FROM reportes
        """
    )
    return cur.fetchone()


def panel_control():
    """Inicio de Control de riesgo: mapa, cola de trabajo y barrios."""
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            # Cola de trabajo: lo abierto, primero lo más grave y lo más reciente
            cur.execute(
                """
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.ia_estado,
                       r.creado_en, b.nombre AS barrio
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.estado <> 'resuelto'
                ORDER BY CASE r.nivel_riesgo WHEN 'alto' THEN 1 WHEN 'medio' THEN 2
                                             WHEN 'bajo' THEN 3 ELSE 4 END,
                         r.creado_en DESC
                LIMIT 8
                """
            )
            por_gestionar = cur.fetchall()
            cur.execute(
                """
                SELECT COALESCE(b.nombre, 'Sin barrio asignado') AS barrio, count(*) AS n
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.estado <> 'resuelto'
                GROUP BY 1 ORDER BY n DESC, 1 LIMIT 5
                """
            )
            barrios = cur.fetchall()
    return render_template(
        "control_panel.html", por_gestionar=por_gestionar,
        barrios=barrios, tulua=TULUA,
    )


@app.get("/mapa")
@login_requerido
def mapa():
    if session.get("rol") == "control_riesgo":
        return panel_control()
    return render_template("ciudadano_inicio.html", tulua=TULUA)


@app.get("/historial")
@rol_requerido("control_riesgo")
def historial():
    """Resumen (las tarjetas que antes estaban sobre el mapa) y últimos cambios de estado."""
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            kpis = indicadores(cur)
            cur.execute(
                """
                SELECT h.reporte_id, h.estado_anterior, h.estado_nuevo, h.nota, h.creado_en,
                       u.nombre AS autor, r.descripcion, b.nombre AS barrio
                FROM reporte_historial h
                JOIN reportes r ON r.id = h.reporte_id
                JOIN usuarios u ON u.id = h.usuario_id
                LEFT JOIN barrios b ON b.id = r.barrio_id
                ORDER BY h.creado_en DESC
                LIMIT 50
                """
            )
            movimientos = cur.fetchall()
    return render_template("control_historial.html", kpis=kpis, movimientos=movimientos)


@app.get("/mis-reportes")
@rol_requerido("ciudadano")
def mis_reportes():
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.ia_estado,
                       r.creado_en, b.nombre AS barrio
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.usuario_id = %s
                ORDER BY r.creado_en DESC LIMIT 50
                """,
                (session["usuario_id"],),
            )
            filas = cur.fetchall()
    return render_template("ciudadano_mis_reportes.html", mis_reportes=filas)


@app.get("/reportar")
@rol_requerido("ciudadano")
def reportar():
    return render_template("ciudadano_reportar.html", tulua=TULUA)


@app.get("/reportes/<int:reporte_id>")
@login_requerido
def detalle_reporte(reporte_id):
    if session.get("rol") == "control_riesgo":
        return detalle_control(reporte_id)
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.puntaje_riesgo,
                       r.analisis_ia, r.indicadores, r.ia_estado, r.creado_en, r.cerrado_en,
                       r.nota_cierre, r.foto_url IS NOT NULL AS tiene_foto,
                       r.foto_cierre IS NOT NULL AS tiene_foto_cierre,
                       b.nombre AS barrio
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.id = %s AND r.usuario_id = %s
                """,
                (reporte_id, session["usuario_id"]),
            )
            reporte = cur.fetchone()
    if not reporte:
        abort(404)  # no existe o es de otra persona: no se distingue
    return render_template("ciudadano_reporte.html", r=reporte)


@app.get("/foto/<int:reporte_id>")
@login_requerido
def foto_reporte(reporte_id):
    """La foto la ve su autor y Control de riesgo; nadie más."""
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute("SELECT usuario_id, foto_url FROM reportes WHERE id = %s", (reporte_id,))
            fila = cur.fetchone()
    if not fila or not fila[1]:
        abort(404)
    if session["rol"] != "control_riesgo" and fila[0] != session["usuario_id"]:
        abort(404)
    resp = send_from_directory(UPLOAD_DIR, fila[1], mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


@app.get("/foto-cierre/<int:reporte_id>")
@login_requerido
def foto_cierre(reporte_id):
    """Foto del lugar ya resuelto: la ve el autor del reporte y Control de riesgo."""
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute("SELECT usuario_id, foto_cierre FROM reportes WHERE id = %s", (reporte_id,))
            fila = cur.fetchone()
    if not fila or not fila[1]:
        abort(404)
    if session["rol"] != "control_riesgo" and fila[0] != session["usuario_id"]:
        abort(404)
    resp = send_from_directory(UPLOAD_DIR, fila[1], mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


# ------------------------------------------------- Control de riesgo: reportes
@app.get("/panel")
@rol_requerido("control_riesgo")
def panel():
    return redirect(url_for("mapa"))  # el panel ahora es la página de inicio


@app.get("/reportes")
@rol_requerido("control_riesgo")
def lista_reportes():
    estado = request.args.get("estado", "todos")
    nivel = request.args.get("nivel", "todos")
    estado = estado if estado in ESTADOS else "todos"   # lista blanca: nada raro llega al SQL
    nivel = nivel if nivel in NIVELES else "todos"

    filtros, params = [], []
    if estado != "todos":
        filtros.append("r.estado = %s")
        params.append(estado)
    if nivel != "todos":
        filtros.append("r.nivel_riesgo = %s")
        params.append(nivel)
    donde = ("WHERE " + " AND ".join(filtros)) if filtros else ""

    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.ia_estado,
                       r.creado_en, b.nombre AS barrio, count(*) OVER() AS total
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                {donde}
                ORDER BY r.creado_en DESC LIMIT 100
                """,
                params,
            )
            reportes = cur.fetchall()
    total = reportes[0]["total"] if reportes else 0
    return render_template(
        "control_reportes.html", reportes=reportes, total=total, estado=estado, nivel=nivel
    )


def detalle_control(reporte_id):
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.puntaje_riesgo,
                       r.analisis_ia, r.indicadores, r.ia_estado, r.modelo_ia, r.analizado_en,
                       r.creado_en, r.cerrado_en, r.nota_cierre,
                       r.foto_url IS NOT NULL AS tiene_foto,
                       r.foto_cierre IS NOT NULL AS tiene_foto_cierre,
                       b.nombre AS barrio, ST_Y(r.geom) AS lat, ST_X(r.geom) AS lng
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.id = %s
                """,
                (reporte_id,),
            )
            r = cur.fetchone()
            if not r:
                abort(404)
            cur.execute(
                """
                SELECT h.estado_nuevo, h.nota, h.creado_en, u.nombre
                FROM reporte_historial h JOIN usuarios u ON u.id = h.usuario_id
                WHERE h.reporte_id = %s ORDER BY h.creado_en, h.id
                """,
                (reporte_id,),
            )
            cambios = cur.fetchall()

    # Línea de tiempo: lo que pasó solo + lo que hizo Control de riesgo
    eventos = [{"tipo": "sistema", "texto": "Reporte enviado por el ciudadano",
                "detalle": None, "momento": r["creado_en"]}]
    if r["ia_estado"] == "ok" and r["analizado_en"]:
        eventos.append({"tipo": "sistema",
                        "texto": f"La IA lo clasificó como riesgo {r['nivel_riesgo']}",
                        "detalle": None, "momento": r["analizado_en"]})
    for c in cambios:
        eventos.append({"tipo": "control",
                        "texto": f"Control de riesgo lo pasó a «{ESTADOS[c['estado_nuevo']]}»",
                        "detalle": " · ".join(x for x in (c["nombre"], c["nota"]) if x),
                        "momento": c["creado_en"]})
    eventos.sort(key=lambda e: e["momento"])
    return render_template("control_reporte.html", r=r, eventos=eventos)


@app.post("/api/reportes/<int:reporte_id>/estado")
@rol_requerido("control_riesgo")
def api_cambiar_estado(reporte_id):
    estado = request.form.get("estado", "")
    nota = (request.form.get("nota") or "").strip()[:500]
    archivo = request.files.get("foto_cierre")
    hay_foto = bool(archivo and archivo.filename)

    if estado not in ESTADOS:
        return error("Estado no válido.", 400)
    if hay_foto and estado != "resuelto":
        return error("La foto del lugar solo se adjunta al marcar el reporte como resuelto.", 400)

    nueva_foto = None
    if hay_foto:
        try:
            nueva_foto = fotos.guardar_foto(archivo.stream, UPLOAD_DIR)
        except fotos.FotoInvalida as e:
            return error(str(e), 400)

    reemplazadas = []   # fotos de cierre que dejan de usarse (se borran solo si se confirma)
    confirmado = False
    try:
        with conexion() as con:
            with con.cursor() as cur:
                cur.execute(
                    "SELECT estado, foto_cierre FROM reportes WHERE id = %s FOR UPDATE",
                    (reporte_id,),
                )
                fila = cur.fetchone()
                if not fila:
                    return error("El reporte no existe.", 404)
                anterior, foto_vieja = fila

                if anterior == estado and not nota and not nueva_foto:
                    return error("No hay cambios: elige otro estado o escribe una nota.", 400)

                if estado == "resuelto":
                    cur.execute(
                        """
                        UPDATE reportes SET estado = 'resuelto',
                               cerrado_en  = COALESCE(cerrado_en, now()),
                               cerrado_por = COALESCE(cerrado_por, %s),
                               nota_cierre = COALESCE(NULLIF(%s, ''), nota_cierre),
                               foto_cierre = COALESCE(%s, foto_cierre)
                        WHERE id = %s
                        """,
                        (session["usuario_id"], nota, nueva_foto, reporte_id),
                    )
                    if nueva_foto and foto_vieja:
                        reemplazadas.append(foto_vieja)
                else:  # pendiente / en atención: se reabre y se limpia el cierre
                    cur.execute(
                        """
                        UPDATE reportes SET estado = %s, cerrado_en = NULL, cerrado_por = NULL,
                               nota_cierre = NULL, foto_cierre = NULL
                        WHERE id = %s
                        """,
                        (estado, reporte_id),
                    )
                    if foto_vieja:
                        reemplazadas.append(foto_vieja)

                cur.execute(
                    """
                    INSERT INTO reporte_historial (reporte_id, estado_anterior, estado_nuevo, nota, usuario_id)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (reporte_id, anterior, estado, nota or None, session["usuario_id"]),
                )
        confirmado = True  # el commit ya se hizo al salir del "with"
    finally:
        # Confirmado: sobra la foto reemplazada. Si no (error o sin cambios): sobra la foto nueva.
        sobrantes = reemplazadas if confirmado else ([nueva_foto] if nueva_foto else [])
        for nombre in sobrantes:
            try:
                os.remove(os.path.join(UPLOAD_DIR, nombre))
            except OSError:
                pass
    sincronizacion.sincronizar_reporte(reporte_id)  # Postgres ya confirmó; Firestore es el espejo
    return jsonify(ok=True, estado=estado)



@app.get("/api/firebase-token")
@login_requerido
def api_firebase_token():
    """Token para que el navegador acceda a Firestore."""

    uid = session["uid"]
    rol = session["rol"]

    # Solo control de riesgo necesita tener el correo verificado
    if rol == "control_riesgo":
        try:
            usuario_fb = auth.get_user(uid)
        except Exception:
            return error("No se pudo validar tu cuenta de Firebase.", 401)

        if not usuario_fb.email_verified:
            return error(
                "Debes verificar tu correo antes de acceder.",
                403,
                "correo_no_verificado",
            )

    # El rol proviene de la sesión creada desde PostgreSQL
    token = auth.create_custom_token(uid, {"rol": rol})

    resp = jsonify(
        ok=True,
        rol=rol,
        token=token.decode() if isinstance(token, bytes) else token,
    )
    resp.headers["Cache-Control"] = "no-store"

    return resp



# ---------------------------------------------------------------------- blog
# Publicaciones de Control de riesgo para orientar a la ciudadanía.
# Se guardan en PostgreSQL (tabla "publicaciones", sql/05_blog.sql) y la imagen
# principal en UPLOAD_DIR/blog, igual que las fotos de los reportes.
BLOG_DIR = os.path.join(UPLOAD_DIR, "blog")


@app.get("/blog")
@login_requerido
def blog():
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT p.id, p.titulo, p.descripcion, p.imagen IS NOT NULL AS tiene_imagen,
                       p.creado_en, u.nombre AS autor
                FROM publicaciones p JOIN usuarios u ON u.id = p.autor_id
                ORDER BY p.creado_en DESC LIMIT 60
                """
            )
            publicaciones = cur.fetchall()
    return render_template("blog_lista.html", publicaciones=publicaciones)


@app.get("/blog/<int:pub_id>")
@login_requerido
def blog_detalle(pub_id):
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT p.id, p.titulo, p.descripcion, p.contenido, p.imagen IS NOT NULL AS tiene_imagen,
                       p.creado_en, u.nombre AS autor
                FROM publicaciones p JOIN usuarios u ON u.id = p.autor_id
                WHERE p.id = %s
                """,
                (pub_id,),
            )
            pub = cur.fetchone()
    if not pub:
        abort(404)
    return render_template("blog_detalle.html", p=pub)


@app.get("/blog/nuevo")
@rol_requerido("control_riesgo")
def blog_nuevo():
    return render_template("blog_nuevo.html")


@app.get("/blog/imagen/<int:pub_id>")
@login_requerido
def blog_imagen(pub_id):
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute("SELECT imagen FROM publicaciones WHERE id = %s", (pub_id,))
            fila = cur.fetchone()
    if not fila or not fila[0]:
        abort(404)
    resp = send_from_directory(BLOG_DIR, fila[0], mimetype="image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp


def _peticion_propia():
    """El formulario se envía con fetch y esta cabecera; otro sitio no puede ponerla
    sin permiso del navegador (CORS), así se evita que publiquen a nombre de alguien."""
    return request.headers.get("X-Requested-With") == "fetch"


@app.post("/api/notificaciones/vistas")
@rol_requerido("ciudadano")
def api_notificaciones_vistas():
    """El ciudadano abrió la campana: lo anterior deja de contar como nuevo."""
    if not _peticion_propia():
        return error("Petición no permitida.", 403)
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute(
                "UPDATE usuarios SET notificaciones_vistas_en = now() WHERE id = %s",
                (session["usuario_id"],),
            )
    return jsonify(ok=True)


@app.post("/api/blog")
@rol_requerido("control_riesgo")
def api_crear_publicacion():
    if not _peticion_propia():
        abort(400)
    titulo_pub = " ".join((request.form.get("titulo") or "").split())
    descripcion = " ".join((request.form.get("descripcion") or "").split())
    contenido = limpiar_html(request.form.get("contenido") or "")

    if not 5 <= len(titulo_pub) <= 150:
        return error("El título debe tener entre 5 y 150 caracteres.", 400)
    if not 10 <= len(descripcion) <= 300:
        return error("La descripción debe tener entre 10 y 300 caracteres.", 400)
    if len(texto_plano(contenido)) < 20:
        return error("Escribe el contenido de la publicación (mínimo 20 caracteres).", 400)
    if len(contenido) > 100_000:
        return error("El contenido es demasiado largo.", 400)

    imagen = None
    archivo = request.files.get("imagen")
    if archivo and archivo.filename:
        try:
            imagen = fotos.guardar_foto(archivo, BLOG_DIR)
        except fotos.FotoInvalida as e:
            return error(str(e), 400)

    try:
        with conexion() as con:
            with con.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO publicaciones (autor_id, titulo, descripcion, contenido, imagen)
                    VALUES (%s, %s, %s, %s, %s) RETURNING id
                    """,
                    (session["usuario_id"], titulo_pub, descripcion, contenido, imagen),
                )
                pub_id = cur.fetchone()[0]
    except Exception:
        if imagen:  # no dejar la imagen huérfana si falla la base de datos
            try:
                os.remove(os.path.join(BLOG_DIR, imagen))
            except OSError:
                pass
        raise
    return jsonify(ok=True, destino=url_for("blog_detalle", pub_id=pub_id))


@app.post("/api/blog/<int:pub_id>/eliminar")
@rol_requerido("control_riesgo")
def api_eliminar_publicacion(pub_id):
    if not _peticion_propia():
        abort(400)
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute("DELETE FROM publicaciones WHERE id = %s RETURNING imagen", (pub_id,))
            fila = cur.fetchone()
    if not fila:
        return error("La publicación no existe.", 404)
    if fila[0]:
        try:
            os.remove(os.path.join(BLOG_DIR, fila[0]))
        except OSError:
            pass
    return jsonify(ok=True, destino=url_for("blog"))


# ------------------------------------------------- exportar reportes (Excel / PDF)
COLUMNAS_EXPORTAR = [
    ("Código", 10), ("Fecha", 17), ("Barrio", 18), ("Descripción", 48), ("Riesgo", 9),
    ("Puntaje", 8), ("Estado", 12), ("Cerrado", 17), ("Nota de cierre", 36),
    ("Latitud", 11), ("Longitud", 11),
]


def _filas_exportar(donde, params):
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT r.id, r.creado_en, b.nombre AS barrio, r.descripcion, r.nivel_riesgo,
                       r.puntaje_riesgo, r.estado, r.cerrado_en, r.nota_cierre,
                       ST_Y(r.geom) AS lat, ST_X(r.geom) AS lng
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                {donde}
                ORDER BY r.creado_en DESC
                LIMIT 5000
                """,
                params,
            )
            return cur.fetchall()


def _fecha_co(m):
    return m.astimezone(TZ_CO).strftime("%Y-%m-%d %H:%M") if m else ""


def _valores(f):
    return [
        f"#{f['id']:04d}", _fecha_co(f["creado_en"]), f["barrio"] or "", f["descripcion"] or "",
        NIVELES.get(f["nivel_riesgo"], "Sin clasificar"), f["puntaje_riesgo"],
        ESTADOS[f["estado"]], _fecha_co(f["cerrado_en"]), f["nota_cierre"] or "",
        round(f["lat"], 6) if f["lat"] is not None else None,
        round(f["lng"], 6) if f["lng"] is not None else None,
    ]


def _exportar(filas, formato, titulo_doc, nombre):
    """Arma el archivo en memoria y lo devuelve como descarga."""
    sello = datetime.now(TZ_CO)
    archivo = f"{nombre}_{sello:%Y%m%d_%H%M}"
    try:
        if formato == "excel":
            datos = _excel(filas, titulo_doc, sello)
            tipo, ext = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
        else:
            datos = _pdf(filas, titulo_doc, sello)
            tipo, ext = "application/pdf", "pdf"
    except ImportError:
        return render_template(
            "mensaje.html", titulo="Falta instalar una librería",
            texto="Para exportar ejecuta en la terminal: pip install -r requirements.txt "
                  "y reinicia Flask.",
        ), 500
    return Response(
        datos, mimetype=tipo,
        headers={"Content-Disposition": f'attachment; filename="{archivo}.{ext}"'},
    )


def _excel(filas, titulo_doc, sello):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Reportes"
    ws.append([titulo_doc])
    ws["A1"].font = Font(bold=True, size=14, color="14573F")
    ws.append([f"Generado el {sello:%Y-%m-%d %H:%M} · {len(filas)} reporte(s)"])
    ws["A2"].font = Font(italic=True, color="4A5D55")
    ws.append([])
    ws.append([c for c, _ in COLUMNAS_EXPORTAR])
    for i, (_, ancho) in enumerate(COLUMNAS_EXPORTAR, start=1):
        celda = ws.cell(row=4, column=i)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="2C7B47")
        celda.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = ancho
    for f in filas:
        ws.append(_valores(f))
    for fila in ws.iter_rows(min_row=5, min_col=4, max_col=4):
        fila[0].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A5"
    if filas:
        ws.auto_filter.ref = f"A4:{get_column_letter(len(COLUMNAS_EXPORTAR))}{len(filas) + 4}"
    salida = io.BytesIO()
    wb.save(salida)
    return salida.getvalue()


def _latin1(texto):
    """Las fuentes básicas del PDF solo traen caracteres latinos (tildes y ñ sí)."""
    texto = str(texto).replace("\u2192", "->").replace("\u2026", "...").replace("\u201c", '"').replace("\u201d", '"')
    return texto.encode("latin-1", "replace").decode("latin-1")


def _pdf(filas, titulo_doc, sello):
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.set_title(_latin1(titulo_doc))
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(20, 87, 63)
    pdf.cell(0, 9, _latin1(titulo_doc), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(74, 93, 85)
    pdf.cell(0, 6, _latin1(f"Generado el {sello:%Y-%m-%d %H:%M} - {len(filas)} reporte(s)"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    cols = [("Código", 16), ("Fecha", 28), ("Barrio", 32), ("Descripción", 82),
            ("Riesgo", 20), ("Puntaje", 15), ("Estado", 22), ("Cerrado", 28), ("Nota", 34)]
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 8)
    encabezado = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=(44, 123, 71))
    with pdf.table(
        col_widths=[a for _, a in cols], text_align="LEFT", line_height=4.6,
        headings_style=encabezado, repeat_headings=1,
        cell_fill_color=(238, 245, 239), cell_fill_mode="ROWS",
    ) as tabla:
        enc = tabla.row()
        for c, _ in cols:
            enc.cell(_latin1(c))
        for f in filas:
            v = _valores(f)
            fila = tabla.row()
            for celda in (v[0], v[1], v[2], titulo(v[3], 160), v[4],
                          "" if v[5] is None else str(v[5]), v[6], v[7], titulo(v[8], 60)):
                fila.cell(_latin1(celda))
    return bytes(pdf.output())


@app.get("/reportes/exportar/<formato>")
@rol_requerido("control_riesgo")
def exportar_reportes(formato):
    if formato not in ("excel", "pdf"):
        abort(404)
    estado = request.args.get("estado", "todos")
    nivel = request.args.get("nivel", "todos")
    filtros, params = [], []
    if estado in ESTADOS:
        filtros.append("r.estado = %s")
        params.append(estado)
    if nivel in NIVELES:
        filtros.append("r.nivel_riesgo = %s")
        params.append(nivel)
    donde = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    return _exportar(_filas_exportar(donde, params), formato,
                     "TuluaEco-Vector · Reportes de criaderos", "reportes")


@app.get("/mis-reportes/exportar/<formato>")
@rol_requerido("ciudadano")
def exportar_mis_reportes(formato):
    if formato not in ("excel", "pdf"):
        abort(404)
    filas = _filas_exportar("WHERE r.usuario_id = %s", [session["usuario_id"]])
    return _exportar(filas, formato, f"Mis reportes · {session.get('nombre', '')}", "mis_reportes")


# --------------------------------------------- páginas informativas (pie de página)
PAGINAS_INFO = {
    "quienes-somos": "Quiénes somos",
    "contacto": "Contáctanos",
    "preguntas-frecuentes": "Preguntas frecuentes",
    "terminos": "Términos y condiciones",
    "privacidad": "Política de privacidad",
}
app.jinja_env.globals.update(PAGINAS_INFO=PAGINAS_INFO)


@app.get("/informacion/<pagina>")
def informacion(pagina):
    """Públicas: se pueden abrir sin sesión (por ejemplo, desde el registro)."""
    if pagina not in PAGINAS_INFO:
        abort(404)
    return render_template(
        "informacion.html", pagina=pagina, titulo=PAGINAS_INFO[pagina]
    )


@app.post("/salir")
def salir():
    session.clear()
    return redirect(url_for("inicio"))


@app.errorhandler(403)
def prohibido(_):
    return (
        render_template(
            "mensaje.html",
            titulo="Acceso restringido",
            texto="Tu rol no tiene permiso para ver esta página.",
        ),
        403,
    )



# ----------------------------------------------------------------------- API
@app.post("/api/registro")
def api_registro():
    datos = request.get_json(silent=True) or {}
    nombre = (datos.get("nombre") or "").strip()
    correo = (datos.get("correo") or "").strip().lower()
    clave = datos.get("clave") or ""
    rol = datos.get("rol")

    if len(nombre) < 3:
        return error("Escribe tu nombre completo.", 400)
    if not CORREO_RE.match(correo) or len(correo) > 254:
        return error("El correo no es válido.", 400)
    if len(clave) < 6:
        return error("La contraseña debe tener al menos 6 caracteres.", 400)
    if rol not in ROLES:
        return error("Selecciona un rol válido.", 400)
    # Las dos casillas son obligatorias; se comprueba aquí también porque el
    # navegador se puede saltar con una petición hecha a mano.
    if datos.get("acepta_terminos") is not True or datos.get("acepta_privacidad") is not True:
        return error(
            "Debes aceptar los términos y condiciones y la política de privacidad.", 400
        )

    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:

            # 1) Comprobar si el correo ya está registrado
            cur.execute("SELECT 1 FROM usuarios WHERE correo = %s", (correo,))
            if cur.fetchone():
                return error("Ya existe una cuenta con ese correo.", 409)

            # 2) Crear la cuenta en Firebase
            try:
                usuario_fb = auth.create_user(
                    email=correo,
                    password=clave,
                    display_name=nombre
                )
            except auth.EmailAlreadyExistsError:
                return error("Ya existe una cuenta con ese correo.", 409)
            except ValueError as e:
                return error(f"Datos inválidos: {e}", 400)

            # 3) Guardar el perfil en PostgreSQL
            # Si falla, eliminar la cuenta creada en Firebase
            try:
                cur.execute(
                    """
                    INSERT INTO usuarios (firebase_uid, nombre, correo, rol,
                                          terminos_aceptados_en, privacidad_aceptada_en)
                    VALUES (%s, %s, %s, %s, now(), now())
                    """,
                    (usuario_fb.uid, nombre, correo, rol),
                )
                con.commit()
            except Exception:
                auth.delete_user(usuario_fb.uid)
                raise

    # 4) Solo control de riesgo requiere verificar el correo
    requiere_verificacion = rol == "control_riesgo"

    return jsonify(
        ok=True,
        requiere_verificacion=requiere_verificacion
    )



@app.post("/api/sesion")
def api_sesion():
    """Recibe el idToken de Firebase, lo verifica y abre la sesión."""
    token = (request.get_json(silent=True) or {}).get("idToken")
    if not token:
        return error("Falta el token de sesión.", 400)

    try:
        # clock_skew_seconds: tolera que el reloj del computador esté unos
        # segundos atrasado respecto a Google. Sin esto, un token recién
        # emitido se rechaza con "Token used too early" (pasa mucho en Windows).
        decodificado = auth.verify_id_token(
            token, check_revoked=True, clock_skew_seconds=60
        )
    except auth.RevokedIdTokenError:
        return error("Tu sesión fue cerrada. Ingresa de nuevo.", 401)
    except auth.CertificateFetchError:
        app.logger.exception("No se pudieron descargar los certificados de Firebase")
        return error("No hay conexión con Firebase. Revisa tu internet e intenta de nuevo.", 503)
    except Exception as e:
        # Mostrar la causa real en la consola de Flask para poder depurar
        app.logger.warning("verify_id_token falló: %s: %s", type(e).__name__, e)
        return error("Sesión inválida. Intenta ingresar de nuevo.", 401)

    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, nombre, correo, rol, activo
                FROM usuarios
                WHERE firebase_uid = %s
                """,
                (decodificado["uid"],),
            )
            usuario = cur.fetchone()

            if not usuario:
                return error("Tu cuenta no tiene perfil. Regístrate primero.", 404)

            if not usuario["activo"]:
                return error("Tu cuenta está desactivada.", 403)

            es_control = usuario["rol"] == "control_riesgo"

    # Solo control de riesgo debe verificar su correo
    if es_control and not decodificado.get("email_verified", False):
        return error(
            "Debes verificar tu correo antes de ingresar. "
            "Revisa tu bandeja de entrada (y la carpeta de spam).",
            403,
            "correo_no_verificado",
        )

    # Crear sesión de Flask
    session.clear()
    session.update(
        usuario_id=usuario["id"],
        uid=decodificado["uid"],
        nombre=usuario["nombre"],
        rol=usuario["rol"],
        arranque=ARRANQUE_ID,
    )

    return jsonify(ok=True, destino=url_for("mapa"))


@app.errorhandler(413)
def demasiado_grande(_):
    return error("La foto pesa demasiado (máximo 10 MB).", 413)


def en_tulua(lat, lng):
    return (TULUA["lat_min"] <= lat <= TULUA["lat_max"]
            and TULUA["lng_min"] <= lng <= TULUA["lng_max"])


@app.post("/api/reportes")
@rol_requerido("ciudadano")
def api_crear_reporte():
    descripcion = (request.form.get("descripcion") or "").strip()
    archivo = request.files.get("foto")
    try:
        lat = float(request.form.get("lat", ""))
        lng = float(request.form.get("lng", ""))
    except ValueError:
        return error("Marca la ubicación del lugar en el mapa.", 400)

    if not archivo or not archivo.filename:
        return error("Adjunta una foto del lugar.", 400)
    if not 10 <= len(descripcion) <= 1000:
        return error("Describe lo que ves (entre 10 y 1000 caracteres).", 400)
    if not en_tulua(lat, lng):
        return error("La ubicación está fuera de Tuluá. Este servicio es solo para Tuluá.", 400)

    with conexion() as con:
        with con.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM reportes WHERE usuario_id = %s "
                "AND creado_en > now() - interval '1 hour'",
                (session["usuario_id"],),
            )
            if cur.fetchone()[0] >= REPORTES_POR_HORA:
                return error("Enviaste varios reportes seguidos. Intenta de nuevo en un rato.", 429)

    try:
        nombre_foto = fotos.guardar_foto(archivo.stream, UPLOAD_DIR)
    except fotos.FotoInvalida as e:
        return error(str(e), 400)

    try:
        with conexion() as con:
            with con.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO reportes (usuario_id, descripcion, foto_url, geom, barrio_id)
                    SELECT %(u)s, %(d)s, %(f)s, p.g,
                           (SELECT b.id FROM barrios b WHERE ST_Contains(b.geom, p.g) LIMIT 1)
                    FROM (SELECT ST_SetSRID(ST_MakePoint(%(lng)s, %(lat)s), 4326) AS g) p
                    RETURNING id
                    """,
                    {"u": session["usuario_id"], "d": descripcion, "f": nombre_foto,
                     "lat": lat, "lng": lng},
                )
                reporte_id = cur.fetchone()[0]
    except Exception:
        os.remove(os.path.join(UPLOAD_DIR, nombre_foto))  # no dejar fotos huérfanas
        raise

    # Primero el espejo (nace como "Analizando…") y después la IA: así la copia vieja
    # nunca pisa a la clasificación que termine el worker.
    sincronizacion.sincronizar_reporte(reporte_id)
    ia.encolar(reporte_id, UPLOAD_DIR)  # análisis en segundo plano
    return jsonify(ok=True, destino=url_for("detalle_reporte", reporte_id=reporte_id))


@app.get("/api/reportes/<int:reporte_id>/estado")
@rol_requerido("ciudadano")
def api_estado_reporte(reporte_id):
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute(
                "SELECT ia_estado FROM reportes WHERE id = %s AND usuario_id = %s",
                (reporte_id, session["usuario_id"]),
            )
            fila = cur.fetchone()
    if not fila:
        return error("No encontrado.", 404)
    return jsonify(ok=True, ia_estado=fila[0])


@app.get("/api/mapa")
@login_requerido
def api_mapa():
    """Puntos para el mapa.

    Ciudadano: reportes ya clasificados (y los suyos aunque la IA aún los analice), sin
    descripción, foto ni autor. Control de riesgo: todos, con un título corto.
    """
    es_control = session["rol"] == "control_riesgo"
    donde = "" if es_control else "WHERE r.nivel_riesgo IS NOT NULL OR r.usuario_id = %s"
    params = (session["usuario_id"],) if es_control else (session["usuario_id"],) * 2
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT r.id, ST_Y(r.geom) AS lat, ST_X(r.geom) AS lng,
                       r.nivel_riesgo AS nivel, r.estado, b.nombre AS barrio,
                       (r.usuario_id = %s) AS mio, r.descripcion
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                {donde}
                ORDER BY r.creado_en DESC LIMIT 500
                """,
                params,
            )
            puntos = cur.fetchall()
    for p in puntos:
        descripcion = p.pop("descripcion")
        if es_control:
            p["titulo"] = titulo(descripcion)
    return jsonify(ok=True, puntos=puntos)


@app.get("/api/barrio")
@login_requerido
def api_barrio():
    try:
        lat, lng = float(request.args["lat"]), float(request.args["lng"])
    except (KeyError, ValueError):
        return error("Coordenadas inválidas.", 400)
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute(
                "SELECT nombre FROM barrios "
                "WHERE ST_Contains(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1",
                (lng, lat),
            )
            fila = cur.fetchone()
    return jsonify(ok=True, barrio=fila[0] if fila else None, en_tulua=en_tulua(lat, lng))


@app.get("/api/barrios")
@login_requerido
def api_barrios():
    """Polígonos de los barrios (GeoJSON) para dibujar la división en los mapas."""
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute(
                """
                SELECT b.id, b.nombre,
                       ST_AsGeoJSON(ST_SimplifyPreserveTopology(b.geom, 0.00002), 6) AS geo,
                       (SELECT count(*) FROM reportes r
                         WHERE r.barrio_id = b.id AND r.estado <> 'resuelto') AS abiertos
                FROM barrios b
                WHERE b.geom IS NOT NULL
                ORDER BY b.nombre
                """
            )
            filas = cur.fetchall()
    es_control = session.get("rol") == "control_riesgo"
    return jsonify(
        type="FeatureCollection",
        features=[
            {
                "type": "Feature",
                "geometry": json.loads(geo),
                # El ciudadano solo ve el nombre; Control de riesgo también los reportes abiertos
                "properties": {"id": i, "nombre": n, **({"abiertos": a} if es_control else {})},
            }
            for i, n, geo, a in filas
        ],
    )


@app.cli.command("reanalizar")
def reanalizar():
    """Vuelve a analizar los reportes pendientes o con error (p. ej. si Ollama estaba apagado).

    Uso:  flask --app app reanalizar
    """
    with conexion() as con:
        with con.cursor() as cur:
            cur.execute("SELECT id FROM reportes WHERE ia_estado <> 'ok' AND foto_url IS NOT NULL ORDER BY id")
            ids = [f[0] for f in cur.fetchall()]
    for i in ids:
        ia.encolar(i, UPLOAD_DIR)
    print(f"{len(ids)} reportes en cola…")
    ia._cola.join()
    print("Listo.")


@app.cli.command("sincronizar")
def sincronizar():
    """Vuelve a copiar TODOS los reportes de Postgres a Firestore (y borra los que sobran).

    Úsalo si Firestore estuvo caído, si lo creaste después, o si algo quedó desfasado.
    Uso:  flask --app app sincronizar
    """
    copiados, eliminados = sincronizacion.sincronizar_todo()
    print(f"Listo: {copiados} reportes copiados, {eliminados} eliminados de Firestore.")


CAMPOS_NOMBRE = ("nombre", "NOMBRE", "barrio", "BARRIO", "NOM_BARRIO", "NOMBRE_BAR", "name", "Name", "NOMBARRIO")


@app.cli.command("cargar-barrios")
@click.argument("archivo", type=click.Path(exists=True, dir_okay=False))
@click.option("--campo", default=None, help="Propiedad con el nombre del barrio (se detecta sola si se omite).")
@click.option("--srid", default=4326, show_default=True,
              help="Sistema de coordenadas del archivo. 4326 = WGS84; 9377 = MAGNA-SIRGAS Origen Nacional; 3115 = Bogotá-Oeste.")
def cargar_barrios(archivo, campo, srid):
    """Carga (o actualiza) los polígonos de barrios desde un archivo GeoJSON.

    Uso:  flask --app app cargar-barrios barrios_tulua.geojson
    Si el barrio ya existe (mismo nombre) se reemplaza su polígono.
    Al final asigna el barrio a los reportes que aún no lo tienen.
    """
    with open(archivo, encoding="utf-8") as f:
        datos = json.load(f)
    features = datos.get("features") if datos.get("type") == "FeatureCollection" else [datos]
    if not features:
        raise click.ClickException("El archivo no tiene polígonos (features).")

    props0 = features[0].get("properties") or {}
    campo = campo or next((c for c in CAMPOS_NOMBRE if c in props0), None)
    if not campo:
        raise click.ClickException(
            f"No encontré el campo con el nombre del barrio. Campos disponibles: {', '.join(props0)}. "
            "Indícalo con --campo NOMBRE_DEL_CAMPO."
        )

    cargados, omitidos = 0, 0
    with conexion() as con:
        with con.cursor() as cur:
            for ft in features:
                geom = ft.get("geometry")
                nombre = " ".join(str((ft.get("properties") or {}).get(campo) or "").split()).title()
                if not geom or geom.get("type") not in ("Polygon", "MultiPolygon") or not nombre:
                    omitidos += 1
                    continue
                cur.execute(
                    """
                    INSERT INTO barrios (nombre, geom)
                    VALUES (%(n)s, ST_Multi(ST_CollectionExtract(ST_MakeValid(
                              ST_Transform(ST_SetSRID(ST_Force2D(ST_GeomFromGeoJSON(%(g)s)), %(srid)s), 4326)), 3)))
                    ON CONFLICT (nombre) DO UPDATE SET geom = EXCLUDED.geom
                    """,
                    {"n": nombre[:120], "g": json.dumps(geom), "srid": srid},
                )
                cargados += 1
            cur.execute(
                """
                UPDATE reportes r SET barrio_id = b.id
                FROM barrios b
                WHERE r.barrio_id IS NULL AND ST_Contains(b.geom, r.geom)
                """
            )
            asignados = cur.rowcount
    click.echo(f"Listo: {cargados} barrios cargados, {omitidos} omitidos, {asignados} reportes con barrio asignado.")
    click.echo("Si usas Firestore, ejecuta después: flask --app app sincronizar")


if __name__ == "__main__":
    app.run(debug=True)
