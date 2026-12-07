# TuluaEco-Vector · Avance 2: navegación del ciudadano + análisis con Ollama

Python (Flask) + Firebase Authentication + PostgreSQL/PostGIS.
Ollama (modelo con visión) analiza la foto de cada reporte y lo clasifica en riesgo bajo, medio o alto.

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

### Avance 2: ejecuta también `sql/03_reportes_ia.sql`

Agrega a `reportes` las columnas del análisis de IA. Se puede ejecutar más de una vez sin problema.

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

## 4. Ollama (clasificación de reportes)

1. Instala Ollama desde https://ollama.com y descarga un modelo con visión:

```bash
ollama pull gemma3:4b        # ligero (~3 GB), buen español. Alternativas: qwen2.5vl:7b, llama3.2-vision
```

2. Verifica que responde: `ollama list` y http://localhost:11434 debe decir "Ollama is running".
3. Variables en `.env`: `OLLAMA_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT` (ver `.env.example`).

**Cómo clasifica (`ia.py`):** el modelo solo describe lo que ve (agua estancada, tipo de recipiente,
destapado, larvas, agua turbia, cantidad) en un JSON de campos fijos. El **puntaje 0-100 y el nivel se
calculan en código** con reglas explicables (`calcular_riesgo`): `>= 65` alto, `>= 35` medio, resto bajo;
larvas + agua estancada siempre es alto. Los umbrales y pesos deben validarse con Control de riesgo.

El análisis corre en segundo plano (un reporte a la vez). Si Ollama está apagado, el reporte **no se pierde**:
queda con `ia_estado = 'error'`. Para reintentar: `flask --app app reanalizar`.

Las fotos se guardan en `uploads/` (fuera de Git, fuera de `/static`), se re-codifican a JPEG de máx. 1280 px
**sin metadatos EXIF** (traen el GPS exacto) y solo las ve su autor y Control de riesgo.

### Si No puedes instalar Ollama

Realiza lo siguiente:

1. **Modo simulado** (para desarrollar la interfaz): en tu `.env` pon `IA_MODO=simulado`.
   Los reportes se clasifican por palabras de la descripción (no mira la foto) y quedan marcados `[SIMULADO]`.

Cada integrante usa su propio `.env`, que **no se sube a GitHub** (por eso existe `.env.example`).

## Estructura

```
app.py            rutas, registro, sesión y control de roles
db.py             conexión a PostgreSQL
sql/              01 crear la base · 02 tablas, reglas (triggers) y datos iniciales
ia.py             Ollama: prompt, esquema JSON, cálculo de riesgo, cola en segundo plano
fotos.py          validación y guardado seguro de fotos
templates/        login, ciudadano_inicio / _reportar / _reporte, mapa (control), mensajes
static/           estilos, auth.js (Firebase), mapa.js, reportar.js, reporte.js
uploads/          fotos de los reportes (se crea sola)
```

## Siguientes avances

Navegación de Control de riesgo (mapa con filtros, lista de reportes, detalle y cambio de estado
pendiente / en atención / resuelto) y carga de los polígonos de barrios de Tuluá.
