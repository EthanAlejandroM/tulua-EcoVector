-- =====================================================================
-- TuluaEco-Vector · Paso 8: notificaciones del ciudadano dentro de la app
--
-- Ejecútalo en pgAdmin sobre la base "tuluaeco_vector" (Query Tool > F5),
-- DESPUÉS de 02 y 04. Se puede ejecutar más de una vez sin problema.
--
-- Las notificaciones salen de reporte_historial (cada cambio de estado o
-- nota que hace Control de riesgo en un reporte). Aquí solo se guarda hasta
-- cuándo el ciudadano ya las vio: lo posterior cuenta como "nuevo" en la
-- campana. Al abrir la campana, Flask actualiza esta fecha.
-- =====================================================================

ALTER TABLE usuarios
    ADD COLUMN IF NOT EXISTS notificaciones_vistas_en TIMESTAMPTZ NOT NULL DEFAULT now();

COMMENT ON COLUMN usuarios.notificaciones_vistas_en IS
    'Última vez que el ciudadano abrió la campana de notificaciones';

-- Para que leer los avisos de un ciudadano sea rápido
CREATE INDEX IF NOT EXISTS reporte_historial_creado_idx ON reporte_historial (creado_en DESC);
