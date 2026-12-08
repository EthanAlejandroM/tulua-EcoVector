-- =====================================================================
-- TuluaEco-Vector · Paso 4: gestión de reportes por Control de riesgo
--
-- Ejecútalo en pgAdmin sobre la base "tuluaeco_vector" (Query Tool > F5),
-- DESPUÉS de 02 y 03. Se puede ejecutar más de una vez sin problema.
--
--   foto_cierre         foto del lugar ya resuelto (opcional)
--   reporte_historial   cada cambio de estado: quién, cuándo y con qué nota
-- =====================================================================

ALTER TABLE reportes ADD COLUMN IF NOT EXISTS foto_cierre TEXT;

CREATE TABLE IF NOT EXISTS reporte_historial (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reporte_id      BIGINT         NOT NULL REFERENCES reportes(id) ON DELETE CASCADE,
    estado_anterior estado_reporte,
    estado_nuevo    estado_reporte NOT NULL,
    nota            TEXT,
    usuario_id      INTEGER        NOT NULL REFERENCES usuarios(id),
    creado_en       TIMESTAMPTZ    NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS reporte_historial_reporte_idx
    ON reporte_historial (reporte_id, creado_en);

-- Solo Control de riesgo puede registrar cambios de estado
CREATE OR REPLACE FUNCTION validar_autor_historial() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = NEW.usuario_id AND rol = 'control_riesgo') THEN
        RAISE EXCEPTION 'Solo un usuario de Control de riesgo puede cambiar el estado de un reporte';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_validar_autor_historial ON reporte_historial;
CREATE TRIGGER trg_validar_autor_historial
    BEFORE INSERT ON reporte_historial
    FOR EACH ROW EXECUTE FUNCTION validar_autor_historial();
