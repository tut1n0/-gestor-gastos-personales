# Gestor de Gastos Personales (Web Multiusuario)

Aplicación web desarrollada en **Python + Flask** para administrar gastos personales con persistencia en **MySQL**. Permite que varias personas se registren, inicien sesión y gestionen sus propios gastos de forma privada e independiente.

## Qué hace la aplicación

- Registro de usuarios con nombre, correo electrónico y contraseña.
- Inicio y cierre de sesión con sesiones de Flask.
- Panel privado por usuario (cada usuario solo ve sus propios datos).
- Registro de gastos (nombre, importe y categoría).
- Edición y eliminación de gastos propios.
- Filtro por categoría.
- Resumen con total gastado, cantidad de gastos y cantidad de categorías.
- Mensajes claros de éxito y error en la interfaz.

## Tecnologías utilizadas

- **Python 3**
- **Flask** (aplicación web y sesiones)
- **MySQL** (base de datos)
- **mysql-connector-python** (conector a MySQL)
- **python-dotenv** (variables de entorno)
- **Werkzeug** (hash seguro de contraseñas, incluido con Flask)
- **HTML / CSS** (interfaz responsive)

## Estructura del proyecto

```text
gestor_gastos/
├── app.py                  # Aplicación web Flask (auth + gastos)
├── conexion.py             # Conexión a MySQL usando variables de entorno
├── main.py                 # CLI legacy (consola, no multiusuario)
├── requirements.txt        # Dependencias Python
├── .env.example            # Ejemplo de variables de entorno (sin secretos)
├── db/
│   └── migrations/
│       └── 001_multiusuario.sql  # Migración segura para multiusuario
├── templates/
│   ├── base.html           # Layout base
│   ├── login.html          # Inicio de sesión
│   ├── register.html       # Registro de usuario
│   └── index.html          # Panel principal (gastos)
├── static/
│   └── style.css           # Estilos
└── README.md
```

## Requisitos

- Python 3 instalado
- MySQL en ejecución
- pip

## Instalación

1. Clona el repositorio y entra al proyecto:

   ```bash
   git clone <URL-del-repositorio>
   cd gestor_gastos
   ```

2. Crea y activa un entorno virtual:

   ```bash
   python -m venv .venv
   ```

   **Windows (PowerShell):**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

   **Linux / macOS:**
   ```bash
   source .venv/bin/activate
   ```

3. Instala las dependencias:

   ```bash
   pip install -r requirements.txt
   ```

4. Crea tu archivo `.env` a partir del ejemplo y completa los valores:

   ```bash
   copy .env.example .env
   ```

   (En Linux/macOS: `cp .env.example .env`)

   Variables necesarias:

   ```env
   DB_HOST=localhost
   DB_USER=tu_usuario
   DB_PASSWORD=tu_password
   DB_NAME=gestor_gastos
   SECRET_KEY=una-clave-larga-y-aleatoria
   FLASK_DEBUG=0
   ```

   > No compartas tu `.env` ni subas credenciales reales al repositorio.

## Configuración de la base de datos

### Base nueva

Crea la base y la tabla de gastos:

```sql
CREATE DATABASE IF NOT EXISTS gestor_gastos;
USE gestor_gastos;

CREATE TABLE IF NOT EXISTS gastos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    importe DECIMAL(10,2) NOT NULL,
    categoria VARCHAR(50) NOT NULL
);
```

Luego ejecuta la migración multiusuario:

```bash
mysql -u tu_usuario -p gestor_gastos < db/migrations/001_multiusuario.sql
```

También puedes copiar y ejecutar el contenido de `db/migrations/001_multiusuario.sql` en tu cliente MySQL.

### Base existente (migración segura)

La migración `db/migrations/001_multiusuario.sql`:
- crea la tabla `usuarios` si no existe;
- agrega `usuario_id` a `gastos` solo si falta;
- agrega índice y clave foránea solo si faltan;
- **no borra datos** ni recrea la base.

Los gastos existentes quedan con `usuario_id = NULL` y **no se muestran** en la aplicación web (para no asignarlos arbitrariamente a un usuario). Si deseas asignarlos manualmente a un usuario específico, revisa primero los IDs y ejecuta a conciencia:

```sql
-- Ejemplo (reemplaza el ID por el usuario correcto)
UPDATE gastos SET usuario_id = 1 WHERE usuario_id IS NULL;
```

## Ejecución

Con el entorno virtual activo y el `.env` configurado:

```bash
python app.py
```

La aplicación se inicia en `http://127.0.0.1:5000` (por defecto). Si `SECRET_KEY` no está configurada, la app se detendrá con un mensaje claro.

> Para producción, no uses `debug`. Mantén `FLASK_DEBUG=0` y ejecuta la app detrás de un servidor WSGI.

## Cómo crear una cuenta e iniciar sesión

1. Abre `http://127.0.0.1:5000`.
2. Haz clic en **Crear una cuenta**.
3. Completa nombre, correo y contraseña (mínimo 8 caracteres).
4. Inicia sesión con tu correo y contraseña.
5. Desde el panel podrás registrar, filtrar, editar y eliminar tus gastos.
6. Usa **Cerrar sesión** para salir de forma segura.

## Seguridad implementada

- Contraseñas almacenadas con hash seguro de Werkzeug (nunca en texto plano).
- Rutas privadas protegidas con autenticación por sesión.
- Consultas SQL parametrizadas.
- Validación de datos en frontend y backend.
- Verificación en servidor de que cada gasto pertenece al usuario autenticado antes de editar/eliminar.
- `SECRET_KEY` y credenciales de BD por variables de entorno.
- `.env` excluido por `.gitignore`.

## CLI legacy

`main.py` conserva la versión de consola original. No es multiusuario y no usa autenticación; se mantiene como herramienta legacy. La aplicación web recomendada es `app.py`.

## Notas

- Si faltan credenciales de MySQL o la migración no fue aplicada, la app mostrará errores al operar con la base de datos.
- Los gastos históricos con `usuario_id = NULL` quedan fuera del panel web hasta que se asignen manualmente.
