CREATE TABLE IF NOT EXISTS presupuestos (
    usuario_id BIGINT NOT NULL,
    categoria VARCHAR(50) NOT NULL,
    anio INTEGER NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    limite NUMERIC(12,2) NOT NULL CHECK (limite > 0),
    PRIMARY KEY (usuario_id, categoria, anio, mes),
    CONSTRAINT fk_presupuestos_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_presupuestos_usuario_periodo
    ON presupuestos (usuario_id, anio, mes);
