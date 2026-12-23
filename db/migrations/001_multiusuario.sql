-- Migración segura: multiusuario para PostgreSQL (Supabase)
-- Ejecutar en el SQL Editor de Supabase (o psql) sobre la base del proyecto.

CREATE TABLE IF NOT EXISTS usuarios (
    id BIGSERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE gastos ADD COLUMN IF NOT EXISTS usuario_id BIGINT;

CREATE INDEX IF NOT EXISTS idx_gastos_usuario_id ON gastos (usuario_id);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_gastos_usuario'
          AND conrelid = 'gastos'::regclass
    ) THEN
        ALTER TABLE gastos
            ADD CONSTRAINT fk_gastos_usuario
            FOREIGN KEY (usuario_id)
            REFERENCES usuarios(id)
            ON DELETE CASCADE;
    END IF;
END $$;

-- NOTA: Los gastos preexistentes permanecen con usuario_id = NULL y no se muestran en la app.
-- Si querés asignarlos a un usuario concreto (revisalo antes):
-- UPDATE gastos SET usuario_id = <ID_USUARIO> WHERE usuario_id IS NULL;
