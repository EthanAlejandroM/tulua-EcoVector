# TuluaEco-Vector · Avance 4: sincronización con Firestore y pantallas en vivo

Python (Flask) + Firebase Authentication + PostgreSQL/PostGIS.
Ollama (modelo con visión) analiza la foto de cada reporte y lo clasifica en riesgo bajo, medio o alto.

## 0. Ponte al día con los últimos cambios (paso a paso)

Si ya tenías el proyecto funcionando, esto es todo lo que tienes que hacer para ver la versión nueva:

1. **Trae el código.** En la carpeta del proyecto: `git pull` (o descarga la rama que te pasen).
2. **Instala las librerías nuevas** (`openpyxl` para Excel y `fpdf2` para PDF), con el entorno activado:
   `pip install -r requirements.txt`
3. **Ejecuta los scripts nuevos en pgAdmin**, sobre la base `tuluaeco_vector`
   (clic derecho en la base > Query Tool > abre el archivo > **F5**), en este orden:
   1. `sql/05_blog.sql`: crea la tabla del blog. Sin él, la sección **Blog** da error.
   2. `sql/06_barrios_tulua.sql`: carga los 79 barrios (aproximados) para dibujarlos en el mapa.
   3. `sql/07_terminos_privacidad.sql`: guarda cuándo cada persona aceptó los términos y la política de
      privacidad. **Sin él no se pueden crear cuentas nuevas.**
   4. `sql/08_notificaciones.sql`: guarda hasta cuándo el ciudadano vio sus notificaciones. Sin él la campana
      sale vacía (la app no se cae).

   Todos se pueden ejecutar más de una vez sin dañar nada.
4. **Reinicia Flask** (`Ctrl+C` y otra vez `python app.py`) y recarga el navegador con `Ctrl+F5`.
5. **Prueba con los dos roles** (lista de qué revisar en la sección "Qué hay en la app").

No hay que configurar nada nuevo en Firebase.

### Qué hay en la app

**Login y registro.** La pantalla se divide en dos, con un video de Tuluá. El video se desliza de lado al cambiar
entre "Inicia sesión" y "Regístrate". El video está en `static/video/login.mp4` (comprimido a 3,4 MB) y el logo en
`static/img/logo.png`. Los estilos de esta pantalla están en `static/css/acceso.css`.

**Notificaciones del ciudadano.** En la barra de arriba hay una campana con un contador rojo. Cada vez que
Control de riesgo cambia el estado de un reporte (o le agrega una nota), el dueño del reporte ve el aviso; si
tiene la página abierta, el contador se actualiza solo y aparece un mensaje abajo. Al abrir la campana los
avisos quedan como vistos. Los avisos salen de `reporte_historial`; solo se guarda la fecha
`usuarios.notificaciones_vistas_en` (`sql/08_notificaciones.sql`). Archivos: `templates/_barra.html`,
`static/js/notificaciones.js` y `notificaciones_ciudadano()` en `app.py`.

**Mapa de calor (Control de riesgo).** En el mapa del panel, el botón **Mapa de calor** cambia los puntos por
manchas de calor. Los reportes de riesgo alto pesan más que los de riesgo bajo, y los filtros por estado
también aplican. Usa el plugin Leaflet.heat, guardado en `static/js/vendor/leaflet-heat.js` (no depende de
internet).

**Exportar a Excel y PDF.** En **Reportes** (Control de riesgo) los botones **Excel** y **PDF** descargan los
reportes del filtro elegido; en **Mis reportes** el ciudadano descarga los suyos. Se generan en el servidor con
`openpyxl` y `fpdf2` (ver `requirements.txt`).

**Banners y video.** La página **Mapa** del ciudadano abre con un banner con el video de Tuluá
(`static/video/ciudad.mp4`, 1,5 MB, sin sonido) y el botón "Reportar un criadero". **Mis reportes** tiene el
banner de hojas, **Blog** el de las guacamayas y **Quiénes somos** el de la vista aérea de la ciudad
(`static/img/banner-*.jpg`, optimizadas para web).

**Barra de título y soporte.** Todas las páginas con sesión muestran arriba el título de la página y, a la
derecha, un botón con audífonos (**Soporte al cliente**) que lleva a "Contáctanos". Cada plantilla define su
título con `{% set titulo_pagina = '...' %}` antes de `{% include "_barra.html" %}`.

**Pie de página** (`templates/_pie.html`, `static/css/pie.css`). Sale en todas las páginas, también en el login.
Tiene el logo, una descripción corta, los íconos de redes sociales (Facebook, Instagram, X, TikTok, YouTube y
WhatsApp, por ahora con enlace `#`) y los enlaces a **Quiénes somos**, **Contáctanos**, **Preguntas frecuentes**,
**Términos y condiciones** y **Política de privacidad**. Esas páginas están en `templates/informacion.html`
(ruta `/informacion/<pagina>`) y se pueden abrir sin sesión. Los datos de contacto (correo y teléfono) son de
ejemplo: cámbialos por los reales.

**Términos y privacidad en el registro.** Para crear una cuenta hay que marcar las dos casillas. Si falta una,
el navegador muestra el aviso y no envía nada; Flask también lo comprueba (`/api/registro`) y guarda la fecha de
aceptación en `usuarios.terminos_aceptados_en` y `usuarios.privacidad_aceptada_en`. No hay que configurar nada
en Firebase: la cuenta de Firebase solo se crea después de que Flask valida las casillas.

**Menú lateral** (`templates/_barra.html`, `static/css/menu.css`, `static/js/menu.js`). Está en todas las páginas
con sesión. Arriba muestra el logo, **EcoVector** y **Tuluá**. El botón redondo del borde lo pliega para dejar
solo los íconos, y recuerda cómo lo dejaste. Abajo están el nombre del usuario y **Cerrar sesión**. En celular
se abre con el botón ☰ de arriba.

| Ciudadano | Control de riesgo |
|-----------|-------------------|
| **Mapa**: mapa de riesgo con los barrios | **Mapa**: mapa con barrios, cola de trabajo y barrios con más reportes |
| **Mis reportes**: lista + botón "Reportar un criadero" | **Reportes**: todos los reportes con filtros |
| | **Historial** (ícono de reloj): tarjetas de indicadores y últimos cambios de estado |
| **Blog**: leer publicaciones | **Blog**: leer, **Crear blog** y eliminar publicaciones |

**Blog.** Lo usa Control de riesgo para publicar consejos, noticias y campañas.
- **Crear blog** (`/blog/nuevo`) pide imagen principal (opcional), título, descripción corta y contenido. El
  editor permite negrilla, cursiva, subrayado, subtítulos, citas, listas, enlaces y quitar formato.
- Las publicaciones se guardan en la tabla `publicaciones` de PostgreSQL. Las imágenes van a `uploads/blog/`
  (fuera de `static/`: solo las ven usuarios con sesión).
- El servidor limpia el HTML del editor (`blog_html.py`) para que nadie pueda colar código. Además, la base de
  datos solo acepta publicaciones de usuarios con rol `control_riesgo` (trigger en `05_blog.sql`).
- El ciudadano ve el blog, pero no el botón **Crear blog** ni el de eliminar.

**Barrios en el mapa.** Los dos mapas dibujan la división de barrios con borde verde. Al pasar el mouse sale el
nombre del barrio, y Control de riesgo también ve cuántos reportes abiertos tiene. La casilla
"Barrios (aproximados)" del mapa los muestra u oculta. Más detalles en "Barrios en el mapa (polígonos)".

**Fondo blanco** en todas las páginas (`--fondo` en `static/css/estilos.css`).

### Problemas comunes

| Síntoma | Causa y solución |
|---------|------------------|
| La sección **Blog** da error | Falta ejecutar `sql/05_blog.sql`. |
| Exportar dice "Falta instalar una librería" | Ejecuta `pip install -r requirements.txt` y reinicia Flask. |
| La campana nunca muestra avisos | Falta ejecutar `sql/08_notificaciones.sql` (la consola de Flask dice `No se pudieron leer las notificaciones`). |
| Al crear una cuenta sale un error del servidor | Falta ejecutar `sql/07_terminos_privacidad.sql` (la consola de Flask dice `column "terminos_aceptados_en" ... does not exist`). |
| El mapa no muestra barrios | Falta ejecutar `sql/06_barrios_tulua.sql`, o hay que recargar con `Ctrl+F5`. |
| "Sesión inválida" al ingresar o registrarse | Revisa que la **hora de Windows** esté sincronizada (Configuración > Hora > Sincronizar ahora). La consola de Flask muestra la causa exacta en la línea `verify_id_token falló: ...`. |
| El registro dice "la cuenta ya existe" | La cuenta sí se creó: ingresa con ese correo desde "Inicia sesión". |
| El panel de barrios dice "Sin barrio asignado" | Los reportes se asignan a un barrio al ejecutar `06` (o `cargar-barrios`). Los nuevos se asignan solos. |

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

### Blog: ejecuta también `sql/05_blog.sql`

Crea la tabla `publicaciones` del blog. **Sin él, la sección Blog falla al cargar.** Se puede ejecutar más de
una vez sin problema. El blog no necesita configurar nada en Firebase: las publicaciones van en PostgreSQL y
la imagen principal en `uploads/blog/`, igual que las fotos de los reportes.

### Barrios: ejecuta también `sql/06_barrios_tulua.sql`

Carga los polígonos aproximados de 79 barrios (ver "Barrios en el mapa"). Va después de `02`.

### Notificaciones: ejecuta también `sql/08_notificaciones.sql`

Agrega `usuarios.notificaciones_vistas_en`, que marca hasta cuándo el ciudadano ya vio sus avisos.

### Términos y privacidad: ejecuta también `sql/07_terminos_privacidad.sql`

Agrega a `usuarios` las columnas con la fecha en que se aceptaron los términos y la política de privacidad.
**Sin él, el registro de cuentas nuevas falla.** Las cuentas que ya existían quedan con esas fechas vacías.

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
| `/mapa` | Mapa con filtro por estado, cola "Reportes por gestionar" (lo más grave primero) y barrios con más reportes abiertos |
| `/historial` | Indicadores (reportes 7 días, riesgo alto abierto, pendientes, en atención, resueltos 7 días) y los últimos 50 cambios de estado, con quién los hizo y la nota |
| `/reportes` | Lista con filtros por estado y por nivel de riesgo, y botones para exportar a Excel o PDF |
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

## Barrios en el mapa (polígonos)

Los mapas del ciudadano y de Control de riesgo dibujan la división de barrios desde la tabla `barrios`
(`/api/barrios`). Mientras la tabla esté vacía, los mapas se ven como antes.

**De dónde salen los polígonos:** no hay una capa oficial de barrios de Tuluá publicada en datos abiertos.
Hay que pedir el shapefile de barrios a **Planeación Municipal de Tuluá** (es parte del POT).

**Mientras tanto (aproximados):** `sql/06_barrios_tulua.sql` carga 79 barrios con nombre real tomado de los
puntos de barrio de OpenStreetMap (© colaboradores de OpenStreetMap, ODbL). Como OSM no tiene los límites, cada
polígono es la zona más cercana a su punto (Voronoi) recortada a la zona urbana: los bordes son aproximados.
Ejecútalo en pgAdmin como los demás scripts. El GeoJSON está en `datos/barrios_tulua_aprox.geojson`.

**Cómo cargarlos:**

1. Si te lo dan en shapefile (`.shp`, `.shx`, `.dbf`, `.prj`), conviértelo a GeoJSON. Puedes usar QGIS
   (clic derecho en la capa > Exportar > Guardar objetos como > GeoJSON, SRC **EPSG:4326**) o
   https://mapshaper.org (arrastra los 4 archivos juntos > Export > GeoJSON).
2. Ejecuta:

```bash
flask --app app cargar-barrios barrios_tulua.geojson
```

- Detecta solo el campo del nombre (`NOMBRE`, `BARRIO`, `name`...). Si no, usa `--campo NOMBRE_DEL_CAMPO`.
- Si el archivo quedó en MAGNA-SIRGAS (coordenadas grandes, no latitud/longitud), agrega `--srid 9377` (o `3115`).
- Se puede ejecutar varias veces: actualiza los barrios con el mismo nombre.
- Al final asigna el barrio a los reportes que no lo tenían. Si usas Firestore, ejecuta luego `flask --app app sincronizar`.

## Estructura

```
app.py            rutas, registro, sesión y control de roles
db.py             conexión a PostgreSQL
sincronizacion.py espejo Postgres → Firestore (flask --app app sincronizar)
firestore.rules   reglas de seguridad de Firestore (se pegan en la consola)
sql/              01 crear la base · 02 tablas, reglas (triggers) y datos iniciales · 03-08 avances (IA, gestión, blog, barrios, términos, notificaciones)
ia.py             Ollama: prompt, esquema JSON, cálculo de riesgo, cola en segundo plano
fotos.py          validación y guardado seguro de fotos
blog_html.py      limpieza del HTML del editor del blog (evita XSS)
templates/        login, _barra (menú lateral y barra de título), _pie (pie de página), informacion (quiénes somos, contacto, preguntas, términos, privacidad), ciudadano_* (inicio, mis_reportes, reportar, reporte), control_* (panel, historial, reportes, reporte), blog_* (lista, detalle, nuevo), mensajes
static/           estilos, auth.js (Firebase), vivo.js (tiempo real), mapa/reportar.js (ciudadano), panel/gestion.js (control)
uploads/          fotos de los reportes y del blog (se crea sola)
datos/            barrios_tulua_aprox.geojson (fuente de sql/06)
static/css/       estilos.css (general), acceso.css (login), menu.css (menú lateral y barra de título), pie.css (pie de página y páginas informativas), blog.css
static/video/     videos del login y del banner del ciudadano
static/img/       logo, banners (hojas, guacamayas, ciudad) y portadas de los videos
static/js/vendor/ leaflet-heat.js (mapa de calor, licencia BSD)
```
