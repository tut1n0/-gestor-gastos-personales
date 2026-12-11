import os
import re
from datetime import date, datetime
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
TIPOS_GASTO = {"necesario", "innecesario"}
MESES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}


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


def _formatear_monto(valor):
    return f"{float(valor or 0):,.0f}".replace(",", ".")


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


def _parsear_tipo_gasto(valor):
    tipo = (valor or "").strip().lower()
    if tipo not in TIPOS_GASTO:
        return None
    return tipo


def _parsear_fecha(valor):
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parsear_mes_anio(mes_raw, anio_raw):
    hoy = date.today()
    try:
        mes = int(mes_raw) if mes_raw else hoy.month
        anio = int(anio_raw) if anio_raw else hoy.year
    except (TypeError, ValueError):
        return hoy.month, hoy.year, False
    if mes < 1 or mes > 12 or anio < 2000 or anio > 2100:
        return hoy.month, hoy.year, False
    return mes, anio, True


def _normalizar_gasto(gasto):
    if gasto is None:
        return None
    fecha_valor = gasto.get("fecha")
    if isinstance(fecha_valor, datetime):
        fecha_valor = fecha_valor.date()
    gasto["fecha"] = fecha_valor
    gasto["fecha_iso"] = fecha_valor.isoformat() if fecha_valor else ""
    gasto["fecha_mostrar"] = fecha_valor.strftime("%d/%m/%Y") if fecha_valor else "Sin fecha"
    tipo = (gasto.get("tipo_gasto") or "").strip().lower()
    gasto["tipo_gasto"] = tipo if tipo in TIPOS_GASTO else ""
    return gasto


def obtener_gastos_usuario(usuario_id, categoria=None):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()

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
        total_gastado = _formatear_monto(total)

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

        base_query = """
            SELECT id, nombre, importe, categoria, tipo_gasto, fecha
            FROM gastos
            WHERE usuario_id = %s
        """
        params = [usuario_id]
        if categoria:
            base_query += " AND categoria = %s"
            params.append(categoria)
        base_query += " ORDER BY fecha DESC NULLS LAST, id DESC"
        cursor.execute(base_query, tuple(params))
        gastos = [_normalizar_gasto(g) for g in cursor.fetchall()]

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


def obtener_resumen_mensual(usuario_id, anio, mes):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()

        primer_dia = date(anio, mes, 1)
        if mes == 12:
            primer_dia_siguiente = date(anio + 1, 1, 1)
        else:
            primer_dia_siguiente = date(anio, mes + 1, 1)

        cursor.execute(
            """
            SELECT
                COUNT(*) AS cantidad,
                COALESCE(SUM(importe), 0) AS total,
                COALESCE(SUM(CASE WHEN tipo_gasto = 'necesario' THEN importe ELSE 0 END), 0) AS total_necesarios,
                COALESCE(SUM(CASE WHEN tipo_gasto = 'innecesario' THEN importe ELSE 0 END), 0) AS total_innecesarios,
                COUNT(*) FILTER (WHERE tipo_gasto = 'necesario') AS cantidad_necesarios,
                COUNT(*) FILTER (WHERE tipo_gasto = 'innecesario') AS cantidad_innecesarios,
                COUNT(*) FILTER (WHERE tipo_gasto IS NULL OR (tipo_gasto <> 'necesario' AND tipo_gasto <> 'innecesario')) AS cantidad_sin_clasificar
            FROM gastos
            WHERE usuario_id = %s
              AND fecha >= %s
              AND fecha < %s
            """,
            (usuario_id, primer_dia, primer_dia_siguiente),
        )
        fila = cursor.fetchone() or {}

        total = float(fila.get("total") or 0)
        total_necesarios = float(fila.get("total_necesarios") or 0)
        total_innecesarios = float(fila.get("total_innecesarios") or 0)
        cantidad = int(fila.get("cantidad") or 0)
        cantidad_necesarios = int(fila.get("cantidad_necesarios") or 0)
        cantidad_innecesarios = int(fila.get("cantidad_innecesarios") or 0)
        cantidad_sin_clasificar = int(fila.get("cantidad_sin_clasificar") or 0)

        if total > 0:
            porcentaje_necesarios = round((total_necesarios / total) * 100, 1)
            porcentaje_innecesarios = round((total_innecesarios / total) * 100, 1)
        else:
            porcentaje_necesarios = 0.0
            porcentaje_innecesarios = 0.0

        cursor.execute(
            """
            SELECT COUNT(*) AS cantidad
            FROM gastos
            WHERE usuario_id = %s AND fecha IS NULL
            """,
            (usuario_id,),
        )
        sin_fecha = int(cursor.fetchone()["cantidad"] or 0)

        meses_evolucion = []
        for offset in range(5, -1, -1):
            m = mes - offset
            a = anio
            while m <= 0:
                m += 12
                a -= 1
            while m > 12:
                m -= 12
                a += 1
            meses_evolucion.append((a, m))

        evolucion = []
        max_total = 0.0
        for a, m in meses_evolucion:
            inicio_mes = date(a, m, 1)
            if m == 12:
                fin_mes = date(a + 1, 1, 1)
            else:
                fin_mes = date(a, m + 1, 1)
            cursor.execute(
                """
                SELECT
                    COALESCE(SUM(importe), 0) AS total,
                    COALESCE(SUM(CASE WHEN tipo_gasto = 'necesario' THEN importe ELSE 0 END), 0) AS necesarios,
                    COALESCE(SUM(CASE WHEN tipo_gasto = 'innecesario' THEN importe ELSE 0 END), 0) AS innecesarios
                FROM gastos
                WHERE usuario_id = %s
                  AND fecha >= %s
                  AND fecha < %s
                """,
                (usuario_id, inicio_mes, fin_mes),
            )
            row = cursor.fetchone() or {}
            total_mes = float(row.get("total") or 0)
            nec = float(row.get("necesarios") or 0)
            inn = float(row.get("innecesarios") or 0)
            if total_mes > max_total:
                max_total = total_mes
            evolucion.append(
                {
                    "anio": a,
                    "mes": m,
                    "label": f"{MESES[m][:3]} {a}",
                    "total": total_mes,
                    "necesarios": nec,
                    "innecesarios": inn,
                    "total_mostrar": _formatear_monto(total_mes),
                    "es_actual": (a == anio and m == mes),
                }
            )

        for item in evolucion:
            if max_total > 0:
                item["pct_total"] = round((item["total"] / max_total) * 100, 2)
                item["pct_necesarios"] = round((item["necesarios"] / max_total) * 100, 2)
                item["pct_innecesarios"] = round((item["innecesarios"] / max_total) * 100, 2)
            else:
                item["pct_total"] = 0
                item["pct_necesarios"] = 0
                item["pct_innecesarios"] = 0

        return {
            "anio": anio,
            "mes": mes,
            "mes_nombre": MESES[mes],
            "total": total,
            "total_mostrar": _formatear_monto(total),
            "total_necesarios": total_necesarios,
            "total_necesarios_mostrar": _formatear_monto(total_necesarios),
            "total_innecesarios": total_innecesarios,
            "total_innecesarios_mostrar": _formatear_monto(total_innecesarios),
            "cantidad": cantidad,
            "cantidad_necesarios": cantidad_necesarios,
            "cantidad_innecesarios": cantidad_innecesarios,
            "cantidad_sin_clasificar": cantidad_sin_clasificar,
            "porcentaje_necesarios": porcentaje_necesarios,
            "porcentaje_innecesarios": porcentaje_innecesarios,
            "sin_fecha": sin_fecha,
            "evolucion": evolucion,
            "tiene_datos": cantidad > 0,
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
        cursor = conexion.cursor()
        cursor.execute(
            """
            SELECT id, nombre, importe, categoria, tipo_gasto, fecha
            FROM gastos
            WHERE id = %s AND usuario_id = %s
            """,
            (gasto_id, usuario_id),
        )
        return _normalizar_gasto(cursor.fetchone())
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
            cursor = conexion.cursor()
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
            cursor = conexion.cursor()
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


@app.route("/", methods=["GET"])
@login_required
def inicio():
    usuario = obtener_usuario_actual()
    categoria_filtro = request.args.get("categoria", "").strip()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.args.get("mes"), request.args.get("anio")
    )
    if not periodo_valido and (request.args.get("mes") or request.args.get("anio")):
        flash("El período seleccionado no es válido. Se muestra el mes actual.", "error")

    try:
        datos = obtener_gastos_usuario(usuario["id"], categoria=categoria_filtro or None)
        resumen_mensual = obtener_resumen_mensual(usuario["id"], anio, mes)
        return render_template(
            "index.html",
            usuario=usuario,
            categoria_filtro=categoria_filtro,
            resumen_mensual=resumen_mensual,
            meses=MESES,
            anios=list(range(date.today().year - 4, date.today().year + 2)),
            fecha_hoy=date.today().isoformat(),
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
            resumen_mensual={
                "anio": anio,
                "mes": mes,
                "mes_nombre": MESES.get(mes, ""),
                "total_mostrar": "0",
                "total_necesarios_mostrar": "0",
                "total_innecesarios_mostrar": "0",
                "cantidad": 0,
                "cantidad_necesarios": 0,
                "cantidad_innecesarios": 0,
                "cantidad_sin_clasificar": 0,
                "porcentaje_necesarios": 0,
                "porcentaje_innecesarios": 0,
                "sin_fecha": 0,
                "evolucion": [],
                "tiene_datos": False,
            },
            meses=MESES,
            anios=list(range(date.today().year - 4, date.today().year + 2)),
            fecha_hoy=date.today().isoformat(),
        ), 500


@app.route("/gastos/nuevo", methods=["POST"])
@login_required
def crear_gasto():
    usuario = obtener_usuario_actual()
    nombre = request.form.get("nombre", "").strip()
    categoria = request.form.get("categoria", "").strip()
    importe = _parsear_importe(request.form.get("importe"))
    tipo_gasto = _parsear_tipo_gasto(request.form.get("tipo_gasto"))
    fecha = _parsear_fecha(request.form.get("fecha"))

    if not nombre or not categoria or importe is None or tipo_gasto is None or fecha is None:
        flash("Completa todos los campos del gasto con valores válidos (incluye tipo y fecha).", "error")
        return redirect(url_for("inicio"))

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            INSERT INTO gastos (nombre, importe, categoria, tipo_gasto, fecha, usuario_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (nombre, importe, categoria, tipo_gasto, fecha, usuario["id"]),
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
    tipo_gasto = _parsear_tipo_gasto(request.form.get("tipo_gasto"))
    fecha = _parsear_fecha(request.form.get("fecha"))

    if not nombre or not categoria or importe is None or tipo_gasto is None or fecha is None:
        flash("No se pudo actualizar el gasto: datos inválidos (incluye tipo y fecha).", "error")
        return redirect(url_for("inicio"))

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            UPDATE gastos
            SET nombre = %s, importe = %s, categoria = %s, tipo_gasto = %s, fecha = %s
            WHERE id = %s AND usuario_id = %s
            """,
            (nombre, importe, categoria, tipo_gasto, fecha, gasto_id, usuario["id"]),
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
