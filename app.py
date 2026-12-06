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
from functools import wraps

import firebase_admin
from dotenv import load_dotenv
from firebase_admin import auth, credentials
from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   session, url_for)
from psycopg2.extras import RealDictCursor

load_dotenv()

from db import conexion  # noqa: E402  (después de cargar el .env)

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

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


# ------------------------------------------------------------------- páginas
@app.get("/")
def inicio():
    if "usuario_id" in session:
        return redirect(url_for("mapa"))
    return render_template("login.html", firebase_config=FIREBASE_CONFIG)


@app.get("/mapa")
@login_requerido
def mapa():
    # Lo ven los dos roles. Más adelante aquí va el mapa de riesgo.
    return render_template("mapa.html")


@app.get("/reportar")
@rol_requerido("ciudadano")
def reportar():
    return render_template(
        "mensaje.html",
        titulo="Reportar un criadero",
        texto="Este módulo se construye en el siguiente avance.",
    )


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


if __name__ == "__main__":
    app.run(debug=True)
