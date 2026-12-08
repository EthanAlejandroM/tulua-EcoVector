-- =====================================================================
-- TuluaEco-Vector · Paso 7: aceptación de términos y política de privacidad
--
-- Ejecútalo en pgAdmin sobre la base "tuluaeco_vector" (Query Tool > F5),
-- DESPUÉS de 02. Se puede ejecutar más de una vez sin problema.
--
-- Al registrarse, la persona debe marcar las dos casillas. Flask lo valida
-- y guarda aquí la fecha y hora en que las aceptó.
-- Las cuentas creadas antes de este paso quedan con NULL (no las aceptaron
-- en el registro porque la opción todavía no existía).
--
-- IMPORTANTE: sin este script el registro de cuentas nuevas falla, porque
-- app.py ya intenta guardar estas dos columnas.
-- =====================================================================

ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS terminos_aceptados_en  TIMESTAMPTZ;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS privacidad_aceptada_en TIMESTAMPTZ;

COMMENT ON COLUMN usuarios.terminos_aceptados_en  IS 'Cuándo aceptó los términos y condiciones al registrarse';
COMMENT ON COLUMN usuarios.privacidad_aceptada_en IS 'Cuándo aceptó la política de privacidad al registrarse';
