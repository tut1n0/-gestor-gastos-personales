import os
import re
from functools import wraps

from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from conexion import conectar

load_dotenv()

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    raise RuntimeError(
        "Falta configurar SECRET_KEY. Agrega SECRET_KEY en tu archivo .env "
        "(puedes usar .env.example como referencia)."
    )
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def obtener_usuario_actual():
    usuario_id = session.get("usuario_id")
    if not usuario_id:
        return None
    return {"id": usuario_id, "nombre": session.get("usuario_nombre", "")}


def login_required(vista):
    @wraps(vista)
    def envoltura(*args, **kwargs):
        if not session.get("usuario_id"):
            flash("Debes iniciar sesión para acceder a esta sección.", "error")
            return redirect(url_for("login"))
        return vista(*args, **kwargs)

    return envoltura


def obtener_gastos_usuario(usuario_id, categoria=None):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor(dictionary=True)

        cursor.execute(
            "SELECT COUNT(*) AS cantidad FROM gastos WHERE usuario_id = %s",
            (usuario_id,),
        )
        cantidad_gastos = cursor.fetchone()["cantidad"]

        cursor.execute(
            "SELECT COALESCE(SUM(importe), 0) AS total FROM gastos WHERE usuario_id = %s",
            (usuario_id,),
        )
        total = cursor.fetchone()["total"] or 0
        total_gastado = f"{float(total):,.0f}".replace(",", ".")

        cursor.execute(
            "SELECT COUNT(DISTINCT categoria) AS cantidad FROM gastos WHERE usuario_id = %s",
            (usuario_id,),
        )
        cantidad_categorias = cursor.fetchone()["cantidad"]

        cursor.execute(
            """
            SELECT DISTINCT categoria
            FROM gastos
            WHERE usuario_id = %s AND categoria IS NOT NULL AND categoria <> ''
            ORDER BY categoria
            """,
            (usuario_id,),
        )
        categorias = [fila["categoria"] for fila in cursor.fetchall()]

        if categoria:
            cursor.execute(
                """
                SELECT id, nombre, importe, categoria
                FROM gastos
                WHERE usuario_id = %s AND categoria = %s
                ORDER BY id DESC
                """,
                (usuario_id, categoria),
            )
        else:
            cursor.execute(
                """
                SELECT id, nombre, importe, categoria
                FROM gastos
                WHERE usuario_id = %s
                ORDER BY id DESC
                """,
                (usuario_id,),
            )
        gastos = cursor.fetchall()

        return {
            "gastos": gastos,
            "cantidad_gastos": cantidad_gastos,
            "total_gastado": total_gastado,
            "cantidad_categorias": cantidad_categorias,
            "categorias": categorias,
        }
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


def obtener_gasto_por_id(gasto_id, usuario_id):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT id, nombre, importe, categoria
            FROM gastos
            WHERE id = %s AND usuario_id = %s
            """,
            (gasto_id, usuario_id),
        )
        return cursor.fetchone()
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


@app.route("/registro", methods=["GET", "POST"])
def registro():
    if session.get("usuario_id"):
        return redirect(url_for("inicio"))

    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirmar = request.form.get("confirmar_password", "")

        errores = []
        if not nombre:
            errores.append("El nombre es obligatorio.")
        if not email:
            errores.append("El correo electrónico es obligatorio.")
        elif not EMAIL_RE.match(email):
            errores.append("El formato del correo electrónico no es válido.")
        if not password:
            errores.append("La contraseña es obligatoria.")
        elif len(password) < 8:
            errores.append("La contraseña debe tener al menos 8 caracteres.")
        if password != confirmar:
            errores.append("Las contraseñas no coinciden.")

        if errores:
            for error in errores:
                flash(error, "error")
            return render_template("register.html", nombre=nombre, email=email), 400

        conexion = None
        cursor = None
        try:
            conexion = conectar()
            cursor = conexion.cursor(dictionary=True)
            cursor.execute("SELECT id FROM usuarios WHERE email = %s", (email,))
            if cursor.fetchone():
                flash("Ya existe una cuenta registrada con ese correo electrónico.", "error")
                return render_template("register.html", nombre=nombre, email=email), 409

            password_hash = generate_password_hash(password)
            cursor.execute(
                """
                INSERT INTO usuarios (nombre, email, password_hash)
                VALUES (%s, %s, %s)
                """,
                (nombre, email, password_hash),
            )
            conexion.commit()
            flash("Cuenta creada correctamente. Ya puedes iniciar sesión.", "success")
            return redirect(url_for("login"))
        except Exception:
            flash("No se pudo completar el registro. Intenta nuevamente.", "error")
            return render_template("register.html", nombre=nombre, email=email), 500
        finally:
            if cursor is not None:
                cursor.close()
            if conexion is not None:
                conexion.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("usuario_id"):
        return redirect(url_for("inicio"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Debes ingresar tu correo y contraseña.", "error")
            return render_template("login.html", email=email), 400

        conexion = None
        cursor = None
        try:
            conexion = conectar()
            cursor = conexion.cursor(dictionary=True)
            cursor.execute(
                "SELECT id, nombre, password_hash FROM usuarios WHERE email = %s",
                (email,),
            )
            usuario = cursor.fetchone()
        except Exception:
            flash("No se pudo iniciar sesión en este momento. Intenta nuevamente.", "error")
            return render_template("login.html", email=email), 500
        finally:
            if cursor is not None:
                cursor.close()
            if conexion is not None:
                conexion.close()

        if not usuario or not check_password_hash(usuario["password_hash"], password):
            flash("Correo o contraseña incorrectos.", "error")
            return render_template("login.html", email=email), 401

        session.clear()
        session["usuario_id"] = usuario["id"]
        session["usuario_nombre"] = usuario["nombre"]
        flash(f"Bienvenido, {usuario['nombre']}.", "success")
        return redirect(url_for("inicio"))

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("Sesión cerrada correctamente.", "success")
    return redirect(url_for("login"))

def _parsear_importe(valor):
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        importe = float(valor)
    except ValueError:
        return None
    if importe < 0:
        return None
    return round(importe, 2)


@app.route("/", methods=["GET"])
@login_required
def inicio():
    usuario = obtener_usuario_actual()
    categoria_filtro = request.args.get("categoria", "").strip()
    try:
        datos = obtener_gastos_usuario(usuario["id"], categoria=categoria_filtro or None)
        return render_template(
            "index.html",
            usuario=usuario,
            categoria_filtro=categoria_filtro,
            **datos,
        )
    except Exception:
        flash("Ocurrió un error al cargar tus gastos.", "error")
        return render_template(
            "index.html",
            usuario=usuario,
            gastos=[],
            cantidad_gastos=0,
            total_gastado="0",
            cantidad_categorias=0,
            categorias=[],
            categoria_filtro=categoria_filtro,
        ), 500


@app.route("/gastos/nuevo", methods=["POST"])
@login_required
def crear_gasto():
    usuario = obtener_usuario_actual()
    nombre = request.form.get("nombre", "").strip()
    categoria = request.form.get("categoria", "").strip()
    importe = _parsear_importe(request.form.get("importe"))

    if not nombre or not categoria or importe is None:
        flash("Completa todos los campos del gasto con valores válidos.", "error")
        return redirect(url_for("inicio"))

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            INSERT INTO gastos (nombre, importe, categoria, usuario_id)
            VALUES (%s, %s, %s, %s)
            """,
            (nombre, importe, categoria, usuario["id"]),
        )
        conexion.commit()
        flash("Gasto registrado correctamente.", "success")
    except Exception:
        flash("No se pudo registrar el gasto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(url_for("inicio"))


@app.route("/gastos/<int:gasto_id>/editar", methods=["POST"])
@login_required
def editar_gasto(gasto_id):
    usuario = obtener_usuario_actual()
    nombre = request.form.get("nombre", "").strip()
    categoria = request.form.get("categoria", "").strip()
    importe = _parsear_importe(request.form.get("importe"))

    if not nombre or not categoria or importe is None:
        flash("No se pudo actualizar el gasto: datos inválidos.", "error")
        return redirect(url_for("inicio"))

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            UPDATE gastos
            SET nombre = %s, importe = %s, categoria = %s
            WHERE id = %s AND usuario_id = %s
            """,
            (nombre, importe, categoria, gasto_id, usuario["id"]),
        )
        conexion.commit()
        if cursor.rowcount == 0:
            flash("No se encontró el gasto o no tienes permiso para editarlo.", "error")
        else:
            flash("Gasto actualizado correctamente.", "success")
    except Exception:
        flash("No se pudo actualizar el gasto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(url_for("inicio"))


@app.route("/gastos/<int:gasto_id>/eliminar", methods=["POST"])
@login_required
def eliminar_gasto(gasto_id):
    usuario = obtener_usuario_actual()
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            "DELETE FROM gastos WHERE id = %s AND usuario_id = %s",
            (gasto_id, usuario["id"]),
        )
        conexion.commit()
        if cursor.rowcount == 0:
            flash("No se encontró el gasto o no tienes permiso para eliminarlo.", "error")
        else:
            flash("Gasto eliminado correctamente.", "success")
    except Exception:
        flash("No se pudo eliminar el gasto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(url_for("inicio"))


@app.errorhandler(404)
def no_encontrado(_error):
    if session.get("usuario_id"):
        return redirect(url_for("inicio"))
    return redirect(url_for("login"))


if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Falta configurar SECRET_KEY en el archivo .env")
    app.run(debug=debug)
