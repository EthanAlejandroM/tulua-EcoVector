-- =====================================================================
-- TuluaEco-Vector · Paso 5: blog de Control de riesgo
--
-- Ejecútalo en pgAdmin sobre la base "tuluaeco_vector" (Query Tool > F5),
-- DESPUÉS de 02, 03 y 04. Se puede ejecutar más de una vez sin problema.
--
--   publicaciones   artículos, noticias y consejos para la ciudadanía.
--                   El contenido se guarda como HTML ya limpiado por el
--                   servidor (blog_html.py); la imagen va en UPLOAD_DIR/blog.
-- =====================================================================

CREATE TABLE IF NOT EXISTS publicaciones (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    autor_id        INTEGER      NOT NULL REFERENCES usuarios(id),
    titulo          VARCHAR(150) NOT NULL CHECK (char_length(titulo) >= 5),
    descripcion     VARCHAR(300) NOT NULL CHECK (char_length(descripcion) >= 10),
    contenido       TEXT         NOT NULL,
    imagen          TEXT,
    creado_en       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    actualizado_en  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS publicaciones_creado_idx ON publicaciones (creado_en DESC);

-- Regla de negocio: solo Control de riesgo publica en el blog.
CREATE OR REPLACE FUNCTION validar_autor_publicacion() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = NEW.autor_id AND rol = 'control_riesgo') THEN
        RAISE EXCEPTION 'Solo un usuario de Control de riesgo puede publicar en el blog';
    END IF;
    NEW.actualizado_en := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_validar_autor_publicacion ON publicaciones;
CREATE TRIGGER trg_validar_autor_publicacion
    BEFORE INSERT OR UPDATE ON publicaciones
    FOR EACH ROW EXECUTE FUNCTION validar_autor_publicacion();
