# TuluaEco-Vector · Avance 4: sincronización con Firestore y pantallas en vivo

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


```

> Si `CREATE EXTENSION postgis` falla, PostGIS no está instalado. En Windows se instala con
> **Application Stack Builder** (viene con PostgreSQL) > Spatial Extensions > PostGIS.

### Avances 2 y 3: ejecuta también `sql/03_reportes_ia.sql` y `sql/04_gestion_reportes.sql`

`04` agrega el historial de cambios de estado (`reporte_historial`) y la foto de cierre. **Sin él, los reportes
fallan al cargar.** Se pueden ejecutar más de una vez sin problema.

### (Avance 2) `sql/03_reportes_ia.sql`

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

### ¿Tu equipo no puede instalar Ollama?

Realiza lo siguiente

1. **Modo simulado** (para desarrollar la interfaz): en tu `.env` pon `IA_MODO=simulado`.
   Los reportes se clasifican por palabras de la descripción (no mira la foto) y quedan marcados `[SIMULADO]`.


Cada integrante usa su propio `.env`, que **no se sube a GitHub** (por eso existe `.env.example`).

## 5. Panel de Control de riesgo

Entra con una cuenta de rol *Control de riesgo* (correo de un dominio autorizado y verificado).

| Ruta | Qué muestra |
|---|---|
| `/mapa` | Indicadores (reportes 7 días, riesgo alto abierto, pendientes, en atención, resueltos 7 días), mapa con filtro por estado, cola "Reportes por gestionar" (lo más grave primero) y barrios con más reportes abiertos |
| `/reportes` | Lista con filtros por estado y por nivel de riesgo |
| `/reportes/<id>` | Foto, descripción, historial, análisis de IA, ubicación y **gestión del estado** (pendiente / en atención / resuelto, nota y foto del lugar resuelto) |

Reglas: un reporte "resuelto" guarda quién y cuándo lo cerró (lo exige la base de datos). Al reabrirlo se limpia el cierre.
Cada cambio queda en el historial. El ciudadano ve el nuevo estado, la nota y la foto de cierre en su reporte.
El ranking de barrios necesita los polígonos de barrios cargados en la tabla `barrios`; mientras tanto se agrupa como "Sin barrio asignado".

## 6. Sincronización en vivo (Postgres → Firestore)

Postgres sigue siendo la fuente de verdad. Flask copia cada reporte a Firestore (`reportes/{id}`) y las
pantallas escuchan esa colección: cuando algo cambia se actualizan **solas**, sin recargar y sin consultar cada 4 s.

**Cuándo se copia** (siempre después de guardar en Postgres): al crear el reporte, cuando la IA lo clasifica
(o falla) y cuando Control de riesgo cambia el estado.

**Qué se copia:** `estado`, `nivel`, `puntaje`, `ia_estado`, `barrio`, `creado_en`, `analizado_en`, `cerrado_en`,
`uid` del autor y `sincronizado_en`. **No** van la foto, la descripción, el nombre, el correo, las coordenadas ni las notas.

**Si Firestore falla:** el reporte queda igual en Postgres (se registra el error en el log). Para volver a copiar todo
(y borrar de Firestore lo que ya no exista):

```bash
flask --app app sincronizar
```

**Cómo se ve en pantalla:** Firestore solo avisa "este reporte cambió"; Flask vuelve a entregar la página y `vivo.js`
reemplaza únicamente las zonas marcadas con `data-vivo` (el mapa se redibuja sin mover el zoom). En el detalle de
Control de riesgo el formulario no se reemplaza (para no borrar lo que se esté escribiendo): si otra persona cambió el
estado, aparece un aviso con el botón "Actualizar". Si Firestore no está disponible, las pantallas consultan cada 30 s.

**Seguridad:** el navegador entra a Firestore con un token que emite Flask (`/api/firebase-token`) desde la sesión; el
rol sale de Postgres. Las reglas (`firestore.rules`) dejan al ciudadano leer solo sus reportes, a Control de riesgo leer
todos, y a nadie escribir desde el navegador.

### Puesta en marcha (una sola vez)

1. Firebase Console > **Firestore Database > Crear base de datos** (modo **prueba**, para este ejercicio).
2. Pestaña **Reglas**: pega el contenido de `firestore.rules` y publica.
3. Ya hay una cuenta de servicio (`firebase-credentials.json`); no necesitas variables nuevas en el `.env`.
4. `pip install -r requirements.txt` y, con la base ya con reportes, ejecuta `flask --app app sincronizar` para copiar los existentes.

## Estructura

```
app.py            rutas, registro, sesión y control de roles
db.py             conexión a PostgreSQL
sincronizacion.py espejo Postgres → Firestore (flask --app app sincronizar)
firestore.rules   reglas de seguridad de Firestore (se pegan en la consola)
sql/              01 crear la base · 02 tablas, reglas (triggers) y datos iniciales
ia.py             Ollama: prompt, esquema JSON, cálculo de riesgo, cola en segundo plano
fotos.py          validación y guardado seguro de fotos
templates/        login, ciudadano_* (inicio, reportar, reporte), control_* (panel, reportes, reporte), mensajes
static/           estilos, auth.js (Firebase), vivo.js (tiempo real), mapa/reportar.js (ciudadano), panel/gestion.js (control)
uploads/          fotos de los reportes (se crea sola)
```
