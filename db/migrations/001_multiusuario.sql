-- Migración segura: multiusuario (no borra datos ni recrea la base)
-- Ejecutar manualmente sobre la base existente.

CREATE TABLE IF NOT EXISTS usuarios (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    creado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_usuarios_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Agregar usuario_id a gastos solo si no existe
SET @col_exists := (
    SELECT COUNT(*)
    FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'gastos'
      AND COLUMN_NAME = 'usuario_id'
);
SET @ddl := IF(@col_exists = 0,
    'ALTER TABLE gastos ADD COLUMN usuario_id INT NULL',
    'SELECT "columna usuario_id ya existe"'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- Índice para usuario_id (solo si no existe)
SET @idx_exists := (
    SELECT COUNT(*)
    FROM INFORMATION_SCHEMA.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'gastos'
      AND INDEX_NAME = 'idx_gastos_usuario_id'
);
SET @ddl := IF(@idx_exists = 0,
    'ALTER TABLE gastos ADD INDEX idx_gastos_usuario_id (usuario_id)',
    'SELECT "indice idx_gastos_usuario_id ya existe"'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- Clave foránea (solo si no existe). Los gastos existentes quedan con usuario_id NULL.
SET @fk_exists := (
    SELECT COUNT(*)
    FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'gastos'
      AND CONSTRAINT_NAME = 'fk_gastos_usuario'
      AND CONSTRAINT_TYPE = 'FOREIGN KEY'
);
SET @ddl := IF(@fk_exists = 0,
    'ALTER TABLE gastos ADD CONSTRAINT fk_gastos_usuario FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE',
    'SELECT "fk_gastos_usuario ya existe"'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- NOTA: Los gastos preexistentes permanecen con usuario_id = NULL y no se muestran en la app.
-- Si querés asignarlos a un usuario concreto (revisalo antes):
-- UPDATE gastos SET usuario_id = <ID_USUARIO> WHERE usuario_id IS NULL;
