# TuluaEco-Vector · Avance 1: registro, login y roles

Python (Flask) + Firebase Authentication + PostgreSQL/PostGIS.
Ollama se usa en el siguiente avance (clasificación de reportes).

## Cómo funciona el login

- **Firebase** guarda correo y contraseña. **PostgreSQL** guarda el perfil: nombre y **rol**.
- El rol se lee siempre de la base de datos, nunca del navegador.
- Para registrarse como **Control de riesgo**, el correo debe tener un dominio de la tabla
  `dominios_autorizados` y **estar verificado** (si no, cualquiera podría escribir un correo ajeno).
- La validación del dominio ocurre en el servidor **antes** de crear la cuenta.
- Roles: `ciudadano` (ve el mapa y reporta) y `control_riesgo` (ve el mapa y gestiona reportes).

## 1. Base de datos (pgAdmin)

La base se crea **una sola vez** con estos dos scripts (ya incluyen todas las tablas del proyecto):

1. En pgAdmin, abre un Query Tool sobre la base `postgres` y ejecuta `sql/01_crear_base_datos.sql`.
2. Refresca, abre un Query Tool sobre la base `tuluaeco_vector` y ejecuta `sql/02_esquema.sql`.
3. Cambia el dominio de ejemplo por el real:

```sql
UPDATE dominios_autorizados SET dominio = 'tudominio.edu.co' WHERE id = 1;
```

> Si `CREATE EXTENSION postgis` falla, PostGIS no está instalado. En Windows se instala con
> **Application Stack Builder** (viene con PostgreSQL) > Spatial Extensions > PostGIS.

## 2. Firebase

1. En https://console.firebase.google.com crea un proyecto.
2. **Authentication > Sign-in method**: activa **Correo electrónico/contraseña**.
3. **Configuración del proyecto > General > Tus apps**: agrega una app **Web** y copia
   `apiKey`, `authDomain`, `projectId` y `appId` al `.env`.
4. **Configuración del proyecto > Cuentas de servicio > Generar nueva clave privada**:
   guarda el archivo como `firebase-credentials.json` en esta carpeta (no lo subas a Git).
5. **Authentication > Configuración > Dominios autorizados**: debe estar `localhost`.

## 3. Ejecutar

```bash
python -m venv venv
venv\Scripts\activate          # Windows   (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env         # Linux/Mac: cp .env.example .env   (y completa los valores)
python app.py
```

Abre http://localhost:5000

## Estructura

```
app.py            rutas, registro, sesión y control de roles
db.py             conexión a PostgreSQL
sql/              01 crear la base · 02 tablas, reglas (triggers) y datos iniciales
templates/        páginas HTML (login, mapa, mensajes)
static/           estilos y auth.js (Firebase en el navegador)
```

## Siguientes avances

Formulario de reporte con foto y ubicación → clasificación con Ollama → mapa con PostGIS →
cambio de estado (pendiente / en atención / resuelto) por Control de riesgo.
