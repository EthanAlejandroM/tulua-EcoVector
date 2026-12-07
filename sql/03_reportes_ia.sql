-- =====================================================================
-- TuluaEco-Vector · Paso 3: resultado del análisis con IA (Ollama)
--
-- Ejecútalo en pgAdmin sobre la base "tuluaeco_vector" (Query Tool > F5).
-- Se puede ejecutar más de una vez sin problema.
--
-- Ya existían: nivel_riesgo, puntaje_riesgo y analisis_ia.
-- Se agregan:
--   ia_estado   pendiente = en cola / analizando, ok = listo, error = falló
--   indicadores lo que la IA "vio" (agua estancada, larvas, recipiente...)
--   modelo_ia   modelo de Ollama que hizo el análisis (trazabilidad)
-- =====================================================================

ALTER TABLE reportes
    ADD COLUMN IF NOT EXISTS ia_estado   VARCHAR(10) NOT NULL DEFAULT 'pendiente',
    ADD COLUMN IF NOT EXISTS indicadores JSONB,
    ADD COLUMN IF NOT EXISTS modelo_ia   VARCHAR(80),
    ADD COLUMN IF NOT EXISTS analizado_en TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ia_estado_valido') THEN
        ALTER TABLE reportes
            ADD CONSTRAINT ia_estado_valido CHECK (ia_estado IN ('pendiente', 'ok', 'error'));
    END IF;
END $$;

-- Para mostrar "Mis reportes" y el mapa rápido
CREATE INDEX IF NOT EXISTS reportes_creado_idx ON reportes (creado_en DESC);
