# Gestor de Gastos Personales

Aplicación de consola desarrollada en **Python** que permite administrar gastos personales con persistencia en **MySQL**. Desde un menú interactivo podés registrar gastos, listarlos, calcular el total gastado, consultarlos por categoría y eliminarlos.

Su objetivo es ofrecer una herramienta simple y práctica para llevar el control de los gastos diarios, aplicando buenas prácticas como validación de datos y manejo de errores en el acceso a la base de datos.

## Tecnologías utilizadas

- **Python** — lógica de la aplicación.
- **MySQL** — base de datos donde se almacenan los gastos.
- **mysql-connector-python** — conector para comunicarse con MySQL.
- **python-dotenv** — carga de credenciales desde un archivo `.env`.

## Funcionalidades

- **Registrar gastos** — alta de un gasto con nombre, importe y categoría.
- **Mostrar gastos** — listado de todos los gastos registrados.
- **Calcular el total gastado** — suma de los importes de todos los gastos.
- **Consultar gastos por categoría** — filtrado de gastos según la categoría indicada.
- **Eliminar gastos** — baja de un gasto a partir de su ID.

## Estructura del proyecto

```
gestor_gastos/
├── main.py         # Menú principal y funciones del gestor
├── conexion.py     # Función de conexión a MySQL usando variables de entorno
├── .env            # Credenciales de la base de datos (no se sube al repo)
└── .gitignore      # Excluye .env, entornos virtuales y archivos compilados
```

- **`main.py`**: contiene el menú interactivo y las funciones `registrar_gasto`, `mostrar_gastos`, `calcular_total`, `consultar_categoria` y `eliminar_gasto`.
- **`conexion.py`**: define `conectar()`, que lee las credenciales desde el `.env` y devuelve una conexión a MySQL.
- **`.env`**: almacena las variables `DB_HOST`, `DB_USER`, `DB_PASSWORD` y `DB_NAME`. Está excluido del repositorio por seguridad.
- **`.gitignore`**: evita subir credenciales, entornos virtuales y archivos innecesarios.

## Requisitos

- **Python 3** instalado.
- **Servidor MySQL** en ejecución.
- **pip** para instalar las dependencias.

## Instalación

1. Cloná el repositorio:

   ```bash
   git clone <URL-del-repositorio>
   cd gestor_gastos
   ```

2. Creá un entorno virtual:

   ```bash
   python -m venv venv
   ```

3. Activalo:

   - **Windows (PowerShell):**
     ```powershell
     .\venv\Scripts\Activate.ps1
     ```
   - **Unix / macOS:**
     ```bash
     source venv/bin/activate
     ```

4. Instalá las dependencias:

   ```bash
   pip install mysql-connector-python python-dotenv
   ```

5. Creá un archivo `.env` en la raíz del proyecto con tus datos de conexión (reemplazá los valores por los tuyos):

   ```env
   DB_HOST=localhost
   DB_USER=tu_usuario
   DB_PASSWORD=tu_password
   DB_NAME=gestor_gastos
   ```

   > El archivo `.env` está incluido en `.gitignore`, por lo que no se sube al repositorio. Nunca compartas tus credenciales reales.

## Configuración de la base de datos

Antes de ejecutar el programa, creá la base de datos y la tabla `gastos`. Podés hacerlo desde MySQL:

```sql
CREATE DATABASE gestor_gastos;
USE gestor_gastos;

CREATE TABLE gastos (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    importe INT NOT NULL,
    categoria VARCHAR(50) NOT NULL
);
```

## Ejecución

Con el entorno virtual activado y la base de datos configurada, iniciá el programa desde la terminal:

```bash
python main.py
```

Se mostrará el menú principal con las opciones disponibles:

```
================================
    GESTOR DE GASTOS PERSONALES
================================
1. Registrar gasto
2. Mostrar gastos
3. Calcular total gastado
4. Consultar por categoria
5. Eliminar gasto
6. Salir
```

## Manejo de errores

El proyecto incorpora distintas validaciones para evitar datos inválidos y garantizar que los recursos se liberen correctamente:

- **Validación de entradas**: el nombre y la categoría no pueden quedar vacíos.
- **Datos numéricos**: el importe y el ID se convierten con `int()` dentro de bloques `try/except`, por lo que si el usuario ingresa letras se muestra un mensaje de error y se le pide nuevamente el dato (`ValueError`).
- **Rangos válidos**: el importe y el ID deben ser mayores que cero.
- **Mensajes informativos**: se avisa cuando no hay gastos registrados, cuando no se encuentran gastos en una categoría o cuando el ID a eliminar no existe.
- **Uso de `try / except / finally`**: todas las operaciones contra la base de datos están protegidas con `try/except`, y el bloque `finally` cierra el cursor y la conexión solo si fueron creados, evitando fugas de recursos.
