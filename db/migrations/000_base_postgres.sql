-- Esquema base para PostgreSQL (Supabase)
-- Ejecutar antes de 001_multiusuario.sql si la tabla gastos no existe.

CREATE TABLE IF NOT EXISTS gastos (
    id BIGSERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    importe NUMERIC(12,2) NOT NULL,
    categoria VARCHAR(50) NOT NULL
);
