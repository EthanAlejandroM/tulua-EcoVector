-- =====================================================================
-- TuluaEco-Vector · Paso 2: tablas, reglas y datos iniciales
--
-- Cómo ejecutarlo en pgAdmin:
--   1. Haz clic derecho sobre la base "tuluaeco_vector" > Query Tool
--      (importante: debe quedar conectada a ESA base, no a "postgres").
--   2. Pega todo este archivo y ejecútalo (F5).
--
-- En este primer avance solo se usan "usuarios" y "dominios_autorizados".
-- Las demás tablas ya quedan listas para los siguientes avances.
-- =====================================================================

-- PostGIS: tipos y funciones geográficas
CREATE EXTENSION IF NOT EXISTS postgis;

-- ---------------------------------------------------------------------
-- Tipos enumerados
-- ---------------------------------------------------------------------
CREATE TYPE rol_usuario    AS ENUM ('ciudadano', 'control_riesgo');
CREATE TYPE nivel_riesgo   AS ENUM ('bajo', 'medio', 'alto');
CREATE TYPE estado_reporte AS ENUM ('pendiente', 'en_atencion', 'resuelto');

-- ---------------------------------------------------------------------
-- Dominios de correo que pueden registrarse como "Control de riesgo"
-- (se guardan sin la arroba, por ejemplo: uceva.edu.co)
-- ---------------------------------------------------------------------
CREATE TABLE dominios_autorizados (
    id          INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dominio     VARCHAR(120) NOT NULL UNIQUE,
    descripcion VARCHAR(200),
    activo      BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT dominio_formato CHECK (dominio = lower(dominio) AND position('@' IN dominio) = 0)
);

-- ---------------------------------------------------------------------
-- Usuarios (la contraseña NO se guarda aquí: la maneja Firebase)
-- ---------------------------------------------------------------------
CREATE TABLE usuarios (
    id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    firebase_uid VARCHAR(128) NOT NULL UNIQUE,
    nombre       VARCHAR(120) NOT NULL,
    correo       VARCHAR(254) NOT NULL UNIQUE,
    rol          rol_usuario  NOT NULL,
    activo       BOOLEAN      NOT NULL DEFAULT TRUE,
    creado_en    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT correo_minusculas CHECK (correo = lower(correo))
);

-- ---------------------------------------------------------------------
-- Barrios de Tuluá (polígonos), para agrupar reportes por zona
-- ---------------------------------------------------------------------
CREATE TABLE barrios (
    id     INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL UNIQUE,
    geom   geometry(MultiPolygon, 4326)
);
CREATE INDEX barrios_geom_gix ON barrios USING GIST (geom);

-- ---------------------------------------------------------------------
-- Reportes ciudadanos de posibles criaderos
-- ---------------------------------------------------------------------
CREATE TABLE reportes (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id     INTEGER NOT NULL REFERENCES usuarios(id),
    descripcion    TEXT    NOT NULL,
    foto_url       TEXT,
    geom           geometry(Point, 4326) NOT NULL,
    barrio_id      INTEGER REFERENCES barrios(id),

    -- Resultado del análisis con Ollama
    nivel_riesgo   nivel_riesgo,
    puntaje_riesgo SMALLINT CHECK (puntaje_riesgo BETWEEN 0 AND 100),
    analisis_ia    TEXT,

    -- Gestión por Control de riesgo
    estado         estado_reporte NOT NULL DEFAULT 'pendiente',
    creado_en      TIMESTAMPTZ NOT NULL DEFAULT now(),
    cerrado_en     TIMESTAMPTZ,
    cerrado_por    INTEGER REFERENCES usuarios(id),
    nota_cierre    TEXT,

    CONSTRAINT descripcion_no_vacia CHECK (length(trim(descripcion)) > 0),
    -- Un reporte está "resuelto" si y solo si tiene fecha y responsable de cierre
    CONSTRAINT cierre_coherente CHECK (
        (estado = 'resuelto') = (cerrado_en IS NOT NULL AND cerrado_por IS NOT NULL)
    )
);
CREATE INDEX reportes_geom_gix    ON reportes USING GIST (geom);
CREATE INDEX reportes_estado_idx  ON reportes (estado);
CREATE INDEX reportes_usuario_idx ON reportes (usuario_id);

-- ---------------------------------------------------------------------
-- Reglas de negocio dentro de la base de datos
--   * Solo un CIUDADANO puede crear reportes.
--   * Solo CONTROL DE RIESGO puede cerrar (resolver) un reporte.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION validar_autor_reporte() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = NEW.usuario_id AND rol = 'ciudadano') THEN
        RAISE EXCEPTION 'Solo un ciudadano puede crear reportes';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validar_autor_reporte
    BEFORE INSERT ON reportes
    FOR EACH ROW EXECUTE FUNCTION validar_autor_reporte();

CREATE OR REPLACE FUNCTION validar_cierre_reporte() RETURNS trigger AS $$
BEGIN
    IF NEW.cerrado_por IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM usuarios WHERE id = NEW.cerrado_por AND rol = 'control_riesgo') THEN
        RAISE EXCEPTION 'Solo un usuario de Control de riesgo puede cerrar un reporte';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_validar_cierre_reporte
    BEFORE INSERT OR UPDATE ON reportes
    FOR EACH ROW EXECUTE FUNCTION validar_cierre_reporte();

-- ---------------------------------------------------------------------
-- Datos iniciales
-- IMPORTANTE: cambia este dominio por el real (por ejemplo, el de tu
-- universidad para las pruebas, o el de la entidad de salud).
-- Con un dominio, también quedan autorizados sus subdominios.
-- ---------------------------------------------------------------------
INSERT INTO dominios_autorizados (dominio, descripcion)
VALUES ('cambiar-este-dominio.edu.co', 'DOMINIO DE EJEMPLO: reemplazar por el real');

-- Para cambiarlo después:
--   UPDATE dominios_autorizados SET dominio = 'tudominio.edu.co' WHERE id = 1;
-- Para agregar otro:
--   INSERT INTO dominios_autorizados (dominio, descripcion) VALUES ('otro.gov.co', 'Entidad X');
