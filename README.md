# Gestor de Gastos Personales (Web Multiusuario)

Aplicación web desarrollada en **Python + Flask** para administrar gastos personales con persistencia en **PostgreSQL (Supabase)**. Permite que varias personas se registren, inicien sesión y gestionen sus propios gastos de forma privada e independiente. Lista para desplegar en **Vercel + Supabase**.

## Qué hace la aplicación

- Registro de usuarios con nombre, correo electrónico y contraseña.
- Inicio y cierre de sesión con sesiones de Flask.
- Panel privado por usuario (cada usuario solo ve sus propios datos).
- Registro de gastos (nombre, importe y categoría).
- Edición y eliminación de gastos propios.
- Filtro por categoría, búsqueda por nombre/categoría, ordenamiento y paginación.
- Resumen con total gastado, cantidad de gastos y cantidad de categorías.
- Indicadores del mes seleccionado y comparación con el mes anterior.
- Meta de ahorro mensual con objetivos, depósitos y barra de progreso.
- Exportación a Excel (.xlsx) y CSV del mes seleccionado, con filtros aplicados.
- Edición de gastos en modal y confirmación de acciones en diálogo.
- Mensajes claros de éxito y error en la interfaz.

## Tecnologías utilizadas

- **Python 3**
- **Flask** (aplicación web y sesiones)
- **PostgreSQL / Supabase** (base de datos en la nube)
- **pg8000** (conector a PostgreSQL)
- **python-dotenv** (variables de entorno)
- **Werkzeug** (hash seguro de contraseñas, incluido con Flask)
- **HTML / CSS / JavaScript** (interfaz responsive)
- **openpyxl** (exportación a Excel)
- **Vercel** (hosting público, serverless)

## Estructura del proyecto

```text
gestor_gastos/
├── app.py                         # Aplicación web Flask (auth + gastos)
├── conexion.py                    # Conexión a PostgreSQL/Supabase por env
├── main.py                        # CLI legacy (consola)
├── requirements.txt               # Dependencias Python
├── requirements-dev.txt           # Dependencias de pruebas
├── tests/                         # Pruebas unitarias sin base de datos
├── vercel.json                    # Configuración de deploy en Vercel
├── .env.example                   # Ejemplo de variables de entorno (sin secretos)
├── db/
│   └── migrations/
│       ├── 000_base_postgres.sql   # Esquema base (gastos) para Postgres
│       ├── 001_multiusuario.sql    # Migración multiusuario (usuarios + usuario_id)
│       ├── 002_resumen_mensual.sql # tipo_gasto y fecha
│       ├── 003_presupuestos.sql    # Tabla de presupuestos (reservada)
│       └── 004_ahorro_mensual.sql  # Metas de ahorro por mes
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── register.html
│   └── index.html
├── static/
│   └── style.css
└── README.md
```

## Requisitos

- Python 3
- Cuenta en [Supabase](https://supabase.com) (PostgreSQL)
- Cuenta en [Vercel](https://vercel.com) para publicar
- pip

## Configuración local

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

3. Instala dependencias:

   ```bash
   pip install -r requirements.txt
   ```

4. Crea tu `.env` a partir del ejemplo y completa los valores:

   ```powershell
   Copy-Item .env.example .env
   ```

## Configurar Supabase (base de datos en la nube)

1. Crea un proyecto en Supabase.
2. En **Project Settings > Database** copia la cadena de conexión (URI). Para Vercel usa preferentemente la conexión **Transaction pooler** (puerto `6543`) o la que Supabase recomiende para serverless.
3. En tu `.env` define `DATABASE_URL` con esa URI (incluye password). Ejemplo:

   ```env
   DATABASE_URL=postgresql://postgres.[project-ref]:[password]@aws-0-[region].pooler.supabase.com:6543/postgres?sslmode=require
   SECRET_KEY=una-clave-larga-y-aleatoria
   FLASK_DEBUG=0
   SESSION_COOKIE_SECURE=0
   ```

   - `SESSION_COOKIE_SECURE=0` para local (HTTP). En Vercel usa `1` (HTTPS).
   - Alternativa: usar `DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME/DB_SSLMODE` en lugar de `DATABASE_URL`.

4. Crea el esquema en Supabase (SQL Editor). Si es un proyecto nuevo, ejecuta en orden:
   - `db/migrations/000_base_postgres.sql`
   - `db/migrations/001_multiusuario.sql`
   - `db/migrations/002_resumen_mensual.sql`
   - `db/migrations/003_presupuestos.sql`
   - `db/migrations/004_ahorro_mensual.sql`

   Todas las migraciones usan `IF NOT EXISTS` y no borran datos. `004_ahorro_mensual.sql` es necesaria para la sección **Ahorrar**.

> Gastos existentes con `usuario_id = NULL` no se muestran en la web (no se asignan arbitrariamente). Asignación manual opcional:
> `UPDATE gastos SET usuario_id = <ID_USUARIO> WHERE usuario_id IS NULL;`

## Ejecución local

Con el entorno virtual activo y `.env` configurado:

```bash
python app.py
```

Abre `http://127.0.0.1:5000`.

## Pruebas

Sin necesidad de base de datos (usando `unittest` con dobles de conexión):

```bash
python -m unittest discover -s tests -v
```

O con pytest (instalando `requirements-dev.txt`):

```bash
pip install -r requirements-dev.txt
pytest
```

## Despliegue en Vercel (público)

1. Sube el proyecto a GitHub (el `.env` no se sube; ya está en `.gitignore`).
2. En Vercel: **Add New Project** > importa el repositorio.
3. Framework preset: **Other** (Vercel detecta Python por `requirements.txt`/`vercel.json`).
4. Configura las **Environment Variables** en Vercel:
   - `DATABASE_URL` = URI de Supabase (pooler recomendado)
   - `SECRET_KEY` = clave larga y aleatoria (nueva para producción)
   - `FLASK_DEBUG` = `0`
   - `SESSION_COOKIE_SECURE` = `1`
5. Deploy. Vercel te dará una URL pública HTTPS.

`vercel.json` ya enruta las solicitudes a `app.py`.

## Cómo crear una cuenta e iniciar sesión

1. Abre la URL (local o Vercel).
2. Crea una cuenta en **Crear una cuenta**.
3. Inicia sesión con tu correo y contraseña.
4. Registra, edita, filtra o elimina tus gastos desde el panel.
5. Cierra sesión cuando termines.

## Seguridad implementada

- Contraseñas con hash seguro de Werkzeug (nunca en texto plano).
- Rutas privadas protegidas por sesión.
- Consultas SQL parametrizadas.
- Protección CSRF mediante token de sesión en todos los formularios POST.
- Verificación de certificados TLS en conexiones a PostgreSQL (`sslmode=require`).
- Límite de intentos fallidos de inicio de sesión por IP/correo (en memoria; en serverless no se comparte entre instancias).
- Validación en frontend y backend (importes con `Decimal`, longitudes de texto y fechas).
- Verificación en servidor de propiedad del gasto antes de editar/eliminar.
- Credenciales y `SECRET_KEY` por variables de entorno.
- `.env` fuera de Git.

## Notas importantes

- **No verifiqué el deploy real contra tu Supabase/Vercel** porque requiere tus credenciales/cuenta. Debes probar el checklist abajo tras configurar las variables.
- La CLI `main.py` se mantiene como herramienta legacy; los gastos creados por CLI quedan con `usuario_id = NULL` y no aparecen en la web hasta asignarlos manualmente. La app web recomendada es `app.py`.
- Para producción: `FLASK_DEBUG=0`, `SESSION_COOKIE_SECURE=1`, `SECRET_KEY` fuerte y única.


## Resumen mensual (nueva funcionalidad)

- Cada gasto tiene `tipo_gasto` (`necesario` / `innecesario`) y `fecha` (obligatorios al crear/editar desde la web).
- El panel incluye la sección **Resumen mensual** con selector de mes/año, total del mes, total/cantidad/% necesarios e innecesarios, y gráficos comparativos (CSS puro, sin librerías externas).
- La evolución muestra los últimos 6 meses.

### Migración SQL (Supabase/PostgreSQL)

Ejecutar después de las migraciones anteriores:

- `db/migrations/002_resumen_mensual.sql`
- `db/migrations/003_presupuestos.sql`
- `db/migrations/004_ahorro_mensual.sql`

Esta migración es segura: agrega columnas `tipo_gasto` y `fecha` (NULL para gastos existentes), constraint de tipo e índice. No borra ni recrea datos.
`003_presupuestos.sql` crea la tabla de presupuestos por usuario, categoría, año y mes (actualmente sin interfaz en la web).
`004_ahorro_mensual.sql` crea `metas_ahorro` para la sección de ahorro mensual.
Los gastos existentes quedan sin clasificar/sin fecha: no se inventan valores; hasta que se editen no se incluyen en el resumen mensual (la app lo informa).

### Cómo probar

1. Ejecutar `002_resumen_mensual.sql` y `003_presupuestos.sql` en Supabase.
2. Iniciar sesión y registrar gastos indicando tipo (Necesario/Innecesario) y fecha.
3. Abrir **Resumen mensual**, cambiar mes/año y verificar totales/porcentajes.
4. Definir una meta de ahorro, registrar depósitos y comprobar el progreso.
5. Buscar, ordenar y paginar gastos; exportar el mes seleccionado a Excel y CSV.
6. Probar un mes sin gastos (debe mostrar mensaje, sin errores).
7. Con otro usuario, confirmar que no ve gastos/resumen del primero.

## Checklist de prueba manual (post-deploy)

- [ ] Ejecutar `000_base_postgres.sql`, `001_multiusuario.sql`, `002_resumen_mensual.sql`, `003_presupuestos.sql` y `004_ahorro_mensual.sql` en Supabase.
- [ ] Registro de usuario nuevo (y rechazo de email duplicado).
- [ ] Login/logout.
- [ ] Crear/editar/eliminar gasto propio.
- [ ] Filtro por categoría, búsqueda, orden y paginación.
- [ ] Exportación a Excel y CSV del mes seleccionado.
- [ ] Meta de ahorro mensual con depósitos y reinicio.
- [ ] Segundo usuario: no ve ni puede modificar gastos del primero.
- [ ] Verificar filas en Supabase (`usuarios`, `gastos.usuario_id`).
