"""TuluaEco-Vector · primer avance: registro, inicio de sesión y roles.

Flujo:
  * Firebase Authentication guarda el correo y la contraseña.
  * PostgreSQL guarda el perfil (nombre y ROL). El rol se lee SIEMPRE de la
    base de datos, nunca de lo que envía el navegador.
  * Para ser "Control de riesgo" el correo debe pertenecer a un dominio de
    la tabla dominios_autorizados Y estar verificado.
"""
import os
import re
from datetime import datetime, timezone
from functools import wraps

import firebase_admin
from dotenv import load_dotenv
from firebase_admin import auth, credentials
from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from psycopg2.extras import RealDictCursor

load_dotenv()

import fotos  # noqa: E402
import ia  # noqa: E402  (lee OLLAMA_* del .env, por eso va después de load_dotenv)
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


# ---------------------------------------------------------------- utilidades
def error(mensaje, codigo_http, codigo=None):
    return jsonify(ok=False, mensaje=mensaje, codigo=codigo), codigo_http


def dominio_autorizado(cur, correo):
    """True si el dominio del correo (o su dominio padre) está autorizado."""
    dominio = correo.rsplit("@", 1)[1].lower()
    cur.execute(
        """
        SELECT 1 FROM dominios_autorizados
        WHERE activo AND (%s = dominio OR %s LIKE '%%.' || dominio)
        """,
        (dominio, dominio),
    )
    return cur.fetchone() is not None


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


app.jinja_env.filters["hace"] = hace
ESTADOS = {"pendiente": "Pendiente", "en_atencion": "En atención", "resuelto": "Resuelto"}
NIVELES = {"bajo": "Bajo", "medio": "Medio", "alto": "Alto"}
app.jinja_env.globals.update(ESTADOS=ESTADOS, NIVELES=NIVELES)


# ------------------------------------------------------------------- páginas
@app.get("/")
def inicio():
    if "usuario_id" in session:
        return redirect(url_for("mapa"))
    return render_template("login.html", firebase_config=FIREBASE_CONFIG)


@app.get("/mapa")
@login_requerido
def mapa():
    if session.get("rol") != "ciudadano":
        # Control de riesgo: su navegación se construye aparte
        return render_template("mapa.html")

    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.ia_estado,
                       r.creado_en, b.nombre AS barrio
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.usuario_id = %s
                ORDER BY r.creado_en DESC LIMIT 20
                """,
                (session["usuario_id"],),
            )
            mis_reportes = cur.fetchall()
    return render_template(
        "ciudadano_inicio.html", mis_reportes=mis_reportes, tulua=TULUA
    )


@app.get("/reportar")
@rol_requerido("ciudadano")
def reportar():
    return render_template("ciudadano_reportar.html", tulua=TULUA)


@app.get("/reportes/<int:reporte_id>")
@rol_requerido("ciudadano")
def detalle_reporte(reporte_id):
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT r.id, r.descripcion, r.estado, r.nivel_riesgo, r.puntaje_riesgo,
                       r.analisis_ia, r.indicadores, r.ia_estado, r.creado_en, r.cerrado_en,
                       r.nota_cierre, r.foto_url IS NOT NULL AS tiene_foto,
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


@app.get("/panel")
@rol_requerido("control_riesgo")
def panel():
    return render_template(
        "mensaje.html",
        titulo="Gestión de reportes",
        texto="Este módulo se construye en el siguiente avance.",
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

    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            # 1) El control de dominio se valida ANTES de crear la cuenta
            if rol == "control_riesgo" and not dominio_autorizado(cur, correo):
                return error(
                    "Este correo no está autorizado para registrarse como "
                    "Control de riesgo. Usa tu correo institucional.",
                    403,
                    "dominio_no_autorizado",
                )

            cur.execute("SELECT 1 FROM usuarios WHERE correo = %s", (correo,))
            if cur.fetchone():
                return error("Ya existe una cuenta con ese correo.", 409)

            # 2) Se crea la cuenta en Firebase
            try:
                usuario_fb = auth.create_user(
                    email=correo, password=clave, display_name=nombre
                )
            except auth.EmailAlreadyExistsError:
                return error("Ya existe una cuenta con ese correo.", 409)
            except ValueError as e:
                return error(f"Datos inválidos: {e}", 400)

            # 3) Se guarda el perfil; si falla, se deshace lo de Firebase
            try:
                cur.execute(
                    """
                    INSERT INTO usuarios (firebase_uid, nombre, correo, rol)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (usuario_fb.uid, nombre, correo, rol),
                )
                con.commit()
            except Exception:
                auth.delete_user(usuario_fb.uid)
                raise

    requiere_verificacion = rol == "control_riesgo" or EXIGIR_VERIFICACION_A_TODOS
    return jsonify(ok=True, requiere_verificacion=requiere_verificacion)


@app.post("/api/sesion")
def api_sesion():
    """Recibe el idToken de Firebase, lo verifica y abre la sesión."""
    token = (request.get_json(silent=True) or {}).get("idToken")
    if not token:
        return error("Falta el token de sesión.", 400)

    try:
        decodificado = auth.verify_id_token(token, check_revoked=True)
    except Exception:
        return error("Sesión inválida. Intenta ingresar de nuevo.", 401)

    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, nombre, correo, rol, activo FROM usuarios WHERE firebase_uid = %s",
                (decodificado["uid"],),
            )
            usuario = cur.fetchone()

            if not usuario:
                return error("Tu cuenta no tiene perfil. Regístrate primero.", 404)
            if not usuario["activo"]:
                return error("Tu cuenta está desactivada.", 403)

            es_control = usuario["rol"] == "control_riesgo"

            # El dominio se revisa también al ingresar (por si se retiró)
            if es_control and not dominio_autorizado(cur, usuario["correo"]):
                return error(
                    "Tu correo ya no está autorizado como Control de riesgo.",
                    403,
                    "dominio_no_autorizado",
                )

    # Sin verificar el correo, cualquiera podría escribir un correo ajeno
    if (es_control or EXIGIR_VERIFICACION_A_TODOS) and not decodificado.get(
        "email_verified"
    ):
        return error(
            "Debes verificar tu correo antes de ingresar. "
            "Revisa tu bandeja de entrada (y la carpeta de spam).",
            403,
            "correo_no_verificado",
        )

    session.clear()
    session.update(
        usuario_id=usuario["id"],
        uid=decodificado["uid"],
        nombre=usuario["nombre"],
        rol=usuario["rol"],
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
    """Puntos para el mapa. Sin descripción, foto ni autor: solo lo necesario.

    Se muestran los reportes ya clasificados; los propios también mientras la IA
    los analiza.
    """
    with conexion() as con:
        with con.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT r.id, ST_Y(r.geom) AS lat, ST_X(r.geom) AS lng,
                       r.nivel_riesgo AS nivel, r.estado, b.nombre AS barrio,
                       (r.usuario_id = %s) AS mio
                FROM reportes r LEFT JOIN barrios b ON b.id = r.barrio_id
                WHERE r.nivel_riesgo IS NOT NULL OR r.usuario_id = %s
                ORDER BY r.creado_en DESC LIMIT 500
                """,
                (session["usuario_id"], session["usuario_id"]),
            )
            puntos = cur.fetchall()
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


if __name__ == "__main__":
    app.run(debug=True)
