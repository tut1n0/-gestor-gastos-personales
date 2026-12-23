-- Migración segura: tipo de gasto y fecha para resumen mensual (PostgreSQL/Supabase)
-- Ejecutar en el SQL Editor de Supabase sobre la base existente.
-- No elimina datos, no recrea tablas.

ALTER TABLE gastos ADD COLUMN IF NOT EXISTS tipo_gasto VARCHAR(20);
ALTER TABLE gastos ADD COLUMN IF NOT EXISTS fecha DATE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_gastos_tipo_gasto'
          AND conrelid = 'gastos'::regclass
    ) THEN
        ALTER TABLE gastos
            ADD CONSTRAINT ck_gastos_tipo_gasto
            CHECK (tipo_gasto IS NULL OR tipo_gasto IN ('necesario', 'innecesario'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_gastos_usuario_fecha ON gastos (usuario_id, fecha);

-- NOTAS:
-- - Los gastos existentes quedan con tipo_gasto = NULL y fecha = NULL (no se clasifican ni fechan automáticamente).
-- - Los gastos sin fecha no se incluyen en el resumen mensual hasta que el usuario los edite y les asigne una fecha.
-- - Los gastos sin tipo_gasto se muestran como "Sin clasificar" hasta que el usuario los edite.
-- - Los nuevos gastos requieren tipo_gasto y fecha desde la aplicación.
