CREATE TABLE IF NOT EXISTS metas_ahorro (
    usuario_id BIGINT NOT NULL,
    anio INTEGER NOT NULL CHECK (anio BETWEEN 2000 AND 2100),
    mes INTEGER NOT NULL CHECK (mes BETWEEN 1 AND 12),
    objetivo NUMERIC(12,2) NOT NULL CHECK (objetivo > 0),
    ahorrado NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (ahorrado >= 0),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (usuario_id, anio, mes),
    CONSTRAINT fk_metas_ahorro_usuario
        FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE
);
