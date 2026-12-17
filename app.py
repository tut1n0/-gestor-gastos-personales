import csv
import os
import re
from datetime import date, datetime
from functools import wraps
from io import BytesIO, StringIO

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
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


def _categoria_del_formulario():
    categoria = request.form.get("categoria", "").strip()
    if categoria == "__nueva__":
        return request.form.get("categoria_nueva", "").strip()
    return categoria


def _parsear_limite(valor):
    limite = _parsear_importe(valor)
    if limite is None or limite <= 0:
        return None
    return limite


def _parsear_fecha(valor):
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parsear_entero_positivo(valor, defecto=1, maximo=None):
    try:
        numero = int(valor) if valor not in (None, "") else defecto
    except (TypeError, ValueError):
        return defecto
    if numero < 1:
        return defecto
    if maximo is not None and numero > maximo:
        return maximo
    return numero


def _parsear_orden(valor):
    ordenes = {
        "fecha_desc": "fecha DESC NULLS LAST, id DESC",
        "fecha_asc": "fecha ASC NULLS LAST, id DESC",
        "importe_desc": "importe DESC, id DESC",
        "importe_asc": "importe ASC, id DESC",
        "nombre_asc": "nombre ASC, id DESC",
    }
    return ordenes.get(valor or "", ordenes["fecha_desc"])


def _mes_anterior(anio, mes):
    if mes == 1:
        return anio - 1, 12
    return anio, mes - 1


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


def obtener_gastos_exportacion(usuario_id, anio, mes, categoria=None, busqueda=None, tipo_gasto=None):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        primer_dia = date(anio, mes, 1)
        primer_dia_siguiente = date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)
        where = ["usuario_id = %s", "fecha >= %s", "fecha < %s"]
        params = [usuario_id, primer_dia, primer_dia_siguiente]
        if categoria:
            where.append("categoria = %s")
            params.append(categoria)
        if tipo_gasto in TIPOS_GASTO:
            where.append("tipo_gasto = %s")
            params.append(tipo_gasto)
        if busqueda:
            where.append("(LOWER(nombre) LIKE %s OR LOWER(categoria) LIKE %s)")
            patron = f"%{busqueda.lower()}%"
            params.extend([patron, patron])
        query = """
            SELECT id, nombre, importe, categoria, tipo_gasto, fecha
            FROM gastos
            WHERE """
        query += " AND ".join(where) + " ORDER BY fecha DESC, id DESC"
        cursor.execute(query, tuple(params))
        return [_normalizar_gasto(g) for g in cursor.fetchall()]
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


def _estilo_hoja_excel(ws):
    header_fill = PatternFill("solid", fgColor="1F6F5C")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    widths = {"A": 8, "B": 32, "C": 14, "D": 20, "E": 16, "F": 14}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width





def _categorias_usuario(usuario_id):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            SELECT DISTINCT categoria
            FROM gastos
            WHERE usuario_id = %s AND categoria IS NOT NULL AND categoria <> ''
            ORDER BY categoria
            """,
            (usuario_id,),
        )
        return [fila["categoria"] for fila in cursor.fetchall()]
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


def obtener_gastos_usuario(
    usuario_id,
    categoria=None,
    busqueda=None,
    tipo_gasto=None,
    orden="fecha_desc",
    pagina=1,
    por_pagina=15,
):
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

        categorias = _categorias_usuario(usuario_id)

        where = ["usuario_id = %s"]
        params = [usuario_id]
        if categoria:
            where.append("categoria = %s")
            params.append(categoria)
        if tipo_gasto in TIPOS_GASTO:
            where.append("tipo_gasto = %s")
            params.append(tipo_gasto)
        if busqueda:
            where.append("(LOWER(nombre) LIKE %s OR LOWER(categoria) LIKE %s)")
            patron = f"%{busqueda.lower()}%"
            params.extend([patron, patron])
        where_sql = " AND ".join(where)

        cursor.execute(
            f"SELECT COUNT(*) AS cantidad FROM gastos WHERE {where_sql}",
            tuple(params),
        )
        cantidad_filtrada = cursor.fetchone()["cantidad"]
        total_paginas = max(1, (cantidad_filtrada + por_pagina - 1) // por_pagina)
        pagina = min(pagina, total_paginas)
        offset = (pagina - 1) * por_pagina

        cursor.execute(
            f"""
            SELECT id, nombre, importe, categoria, tipo_gasto, fecha
            FROM gastos
            WHERE {where_sql}
            ORDER BY {_parsear_orden(orden)}
            LIMIT %s OFFSET %s
            """,
            tuple(params + [por_pagina, offset]),
        )
        gastos = [_normalizar_gasto(g) for g in cursor.fetchall()]

        return {
            "gastos": gastos,
            "cantidad_gastos": cantidad_gastos,
            "total_gastado": total_gastado,
            "cantidad_categorias": cantidad_categorias,
            "categorias": categorias,
            "cantidad_filtrada": cantidad_filtrada,
            "total_paginas": total_paginas,
            "pagina": pagina,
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

        cursor.execute(
            """
            SELECT categoria, COALESCE(SUM(importe), 0) AS total
            FROM gastos
            WHERE usuario_id = %s
              AND fecha >= %s
              AND fecha < %s
            GROUP BY categoria
            ORDER BY total DESC
            LIMIT 5
            """,
            (usuario_id, primer_dia, primer_dia_siguiente),
        )
        top_categorias = []
        for fila_cat in cursor.fetchall():
            total_cat = float(fila_cat.get("total") or 0)
            top_categorias.append(
                {
                    "categoria": fila_cat.get("categoria") or "Sin categoría",
                    "total": total_cat,
                    "total_mostrar": _formatear_monto(total_cat),
                    "porcentaje": round((total_cat / total) * 100, 1) if total > 0 else 0.0,
                }
            )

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
            "top_categorias": top_categorias,
            "evolucion": evolucion,
            "tiene_datos": cantidad > 0,
        }
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

def obtener_total_mensual(usuario_id, anio, mes):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        inicio = date(anio, mes, 1)
        fin = date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)
        cursor.execute(
            """
            SELECT COALESCE(SUM(importe), 0) AS total, COUNT(*) AS cantidad
            FROM gastos
            WHERE usuario_id = %s AND fecha >= %s AND fecha < %s
            """,
            (usuario_id, inicio, fin),
        )
        fila = cursor.fetchone() or {}
        return float(fila.get("total") or 0), int(fila.get("cantidad") or 0)
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


def obtener_presupuestos(usuario_id, anio, mes, categorias):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        inicio = date(anio, mes, 1)
        fin = date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)
        cursor.execute(
            """
            SELECT categoria, limite
            FROM presupuestos
            WHERE usuario_id = %s AND anio = %s AND mes = %s
            ORDER BY categoria
            """,
            (usuario_id, anio, mes),
        )
        configurados = {fila["categoria"]: float(fila["limite"] or 0) for fila in cursor.fetchall()}
        cursor.execute(
            """
            SELECT categoria, COALESCE(SUM(importe), 0) AS gastado
            FROM gastos
            WHERE usuario_id = %s AND fecha >= %s AND fecha < %s
            GROUP BY categoria
            """,
            (usuario_id, inicio, fin),
        )
        gastado_por_categoria = {
            fila["categoria"]: float(fila["gastado"] or 0) for fila in cursor.fetchall()
        }
        items = []
        total_limite = 0.0
        total_gastado = 0.0
        for categoria, limite in configurados.items():
            gastado = gastado_por_categoria.get(categoria, 0.0)
            porcentaje = round((gastado / limite) * 100, 1) if limite > 0 else 0.0
            restante = limite - gastado
            if restante < 0:
                estado = "excedido"
            elif porcentaje >= 80:
                estado = "alerta"
            else:
                estado = "normal"
            items.append(
                {
                    "categoria": categoria,
                    "limite": limite,
                    "limite_mostrar": _formatear_monto(limite),
                    "gastado": gastado,
                    "gastado_mostrar": _formatear_monto(gastado),
                    "restante": restante,
                    "restante_mostrar": _formatear_monto(abs(restante)),
                    "porcentaje": porcentaje,
                    "estado": estado,
                }
            )
            total_limite += limite
            total_gastado += gastado
        sin_presupuesto = [c for c in categorias if c not in configurados]
        total_restante = total_limite - total_gastado
        return {
            "items": items,
            "sin_presupuesto": sin_presupuesto,
            "total_limite": total_limite,
            "total_gastado": total_gastado,
            "total_restante": total_restante,
            "total_limite_mostrar": _formatear_monto(total_limite),
            "total_gastado_mostrar": _formatear_monto(total_gastado),
            "total_restante_mostrar": _formatear_monto(abs(total_restante)),
            "porcentaje_total": round((total_gastado / total_limite) * 100, 1) if total_limite > 0 else 0.0,
            "disponible": True,
        }
    except Exception:
        return {
            "items": [],
            "sin_presupuesto": categorias,
            "total_limite": 0.0,
            "total_gastado": 0.0,
            "total_restante": 0.0,
            "total_limite_mostrar": "0",
            "total_gastado_mostrar": "0",
            "total_restante_mostrar": "0",
            "porcentaje_total": 0.0,
            "disponible": False,
        }
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()


def obtener_ahorro(usuario_id, anio, mes):
    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            SELECT objetivo, ahorrado
            FROM metas_ahorro
            WHERE usuario_id = %s AND anio = %s AND mes = %s
            """,
            (usuario_id, anio, mes),
        )
        fila = cursor.fetchone()
        if not fila:
            return {
                "tiene_meta": False,
                "objetivo": 0.0,
                "ahorrado": 0.0,
                "restante": 0.0,
                "objetivo_mostrar": "0",
                "ahorrado_mostrar": "0",
                "restante_mostrar": "0",
                "porcentaje": 0.0,
                "porcentaje_barra": 0.0,
                "completado": False,
                "disponible": True,
            }
        objetivo = float(fila.get("objetivo") or 0)
        ahorrado = float(fila.get("ahorrado") or 0)
        restante = max(objetivo - ahorrado, 0.0)
        porcentaje = round((ahorrado / objetivo) * 100, 1) if objetivo > 0 else 0.0
        return {
            "tiene_meta": True,
            "objetivo": objetivo,
            "ahorrado": ahorrado,
            "restante": restante,
            "objetivo_mostrar": _formatear_monto(objetivo),
            "ahorrado_mostrar": _formatear_monto(ahorrado),
            "restante_mostrar": _formatear_monto(restante),
            "porcentaje": porcentaje,
            "porcentaje_barra": min(porcentaje, 100.0),
            "completado": ahorrado >= objetivo and objetivo > 0,
            "disponible": True,
        }
    except Exception:
        return {
            "tiene_meta": False,
            "objetivo": 0.0,
            "ahorrado": 0.0,
            "restante": 0.0,
            "objetivo_mostrar": "0",
            "ahorrado_mostrar": "0",
            "restante_mostrar": "0",
            "porcentaje": 0.0,
            "porcentaje_barra": 0.0,
            "completado": False,
            "disponible": False,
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
    busqueda = request.args.get("q", "").strip()[:100]
    tipo_filtro = _parsear_tipo_gasto(request.args.get("tipo")) or ""
    orden = request.args.get("orden", "fecha_desc")
    pagina = _parsear_entero_positivo(request.args.get("pagina"), 1, 10000)
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.args.get("mes"), request.args.get("anio")
    )
    if not periodo_valido and (request.args.get("mes") or request.args.get("anio")):
        flash("El período seleccionado no es válido. Se muestra el mes actual.", "error")

    try:
        datos = obtener_gastos_usuario(
            usuario["id"],
            categoria=categoria_filtro or None,
            busqueda=busqueda or None,
            tipo_gasto=tipo_filtro or None,
            orden=orden,
            pagina=pagina,
        )
        resumen_mensual = obtener_resumen_mensual(usuario["id"], anio, mes)
        anio_anterior, mes_anterior = _mes_anterior(anio, mes)
        total_anterior, cantidad_anterior = obtener_total_mensual(
            usuario["id"], anio_anterior, mes_anterior
        )
        total_actual = resumen_mensual["total"]
        variacion_total = total_actual - total_anterior
        variacion_porcentaje = (
            round((variacion_total / total_anterior) * 100, 1) if total_anterior > 0 else None
        )
        resumen_mensual.update(
            {
                "total_anterior": total_anterior,
                "total_anterior_mostrar": _formatear_monto(total_anterior),
                "cantidad_anterior": cantidad_anterior,
                "variacion_total": variacion_total,
                "variacion_total_mostrar": _formatear_monto(abs(variacion_total)),
                "variacion_porcentaje": variacion_porcentaje,
                "variacion_tendencia": "sube" if variacion_total > 0 else "baja" if variacion_total < 0 else "igual",
                "mes_anterior_nombre": MESES[mes_anterior],
                "anio_anterior": anio_anterior,
            }
        )
        presupuestos = obtener_presupuestos(
            usuario["id"], anio, mes, datos["categorias"]
        )
        ahorro = obtener_ahorro(usuario["id"], anio, mes)
        return render_template(
            "index.html",
            usuario=usuario,
            categoria_filtro=categoria_filtro,
            busqueda=busqueda,
            tipo_filtro=tipo_filtro,
            orden=orden,
            presupuestos=presupuestos,
            ahorro=ahorro,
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
            cantidad_filtrada=0,
            total_paginas=1,
            pagina=1,
            categoria_filtro=categoria_filtro,
            busqueda=busqueda,
            tipo_filtro=tipo_filtro,
            orden=orden,
            presupuestos=obtener_presupuestos(usuario["id"], anio, mes, []),
            ahorro=obtener_ahorro(usuario["id"], anio, mes),
            resumen_mensual={
                "anio": anio,
                "mes": mes,
                "mes_nombre": MESES.get(mes, ""),
                "total": 0,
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
                "top_categorias": [],
                "evolucion": [],
                "tiene_datos": False,
                "total_anterior": 0,
                "total_anterior_mostrar": "0",
                "cantidad_anterior": 0,
                "variacion_total": 0,
                "variacion_total_mostrar": "0",
                "variacion_porcentaje": None,
                "variacion_tendencia": "igual",
                "mes_anterior_nombre": MESES[_mes_anterior(anio, mes)[1]],
                "anio_anterior": _mes_anterior(anio, mes)[0],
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
    categoria = _categoria_del_formulario()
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
    categoria = _categoria_del_formulario()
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


@app.route("/presupuestos/guardar", methods=["POST"])
@login_required
def guardar_presupuesto():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    categoria = _categoria_del_formulario()
    limite = _parsear_limite(request.form.get("limite"))
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="presupuestos")

    if not periodo_valido or not categoria or limite is None:
        flash("Completa la categoría, el mes y un límite mayor a cero.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            INSERT INTO presupuestos (usuario_id, categoria, anio, mes, limite)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (usuario_id, categoria, anio, mes)
            DO UPDATE SET limite = EXCLUDED.limite
            """,
            (usuario["id"], categoria, anio, mes, limite),
        )
        conexion.commit()
        flash("Presupuesto guardado correctamente.", "success")
    except Exception:
        flash("No se pudo guardar el presupuesto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(destino)


@app.route("/presupuestos/eliminar", methods=["POST"])
@login_required
def eliminar_presupuesto():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    categoria = request.form.get("categoria", "").strip()
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="presupuestos")

    if not periodo_valido or not categoria:
        flash("No se pudo eliminar el presupuesto.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            DELETE FROM presupuestos
            WHERE usuario_id = %s AND categoria = %s AND anio = %s AND mes = %s
            """,
            (usuario["id"], categoria, anio, mes),
        )
        conexion.commit()
        flash("Presupuesto eliminado correctamente.", "success")
    except Exception:
        flash("No se pudo eliminar el presupuesto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(destino)


@app.route("/ahorro/objetivo", methods=["POST"])
@login_required
def guardar_objetivo_ahorro():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    objetivo = _parsear_limite(request.form.get("objetivo"))
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="ahorro")

    if not periodo_valido or objetivo is None:
        flash("Indica un monto objetivo válido mayor a cero.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            INSERT INTO metas_ahorro (usuario_id, anio, mes, objetivo, ahorrado)
            VALUES (%s, %s, %s, %s, 0)
            ON CONFLICT (usuario_id, anio, mes)
            DO UPDATE SET objetivo = EXCLUDED.objetivo, actualizado_en = NOW()
            """,
            (usuario["id"], anio, mes, objetivo),
        )
        conexion.commit()
        flash("Objetivo de ahorro guardado correctamente.", "success")
    except Exception:
        flash("No se pudo guardar el objetivo de ahorro. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(destino)


@app.route("/ahorro/depositar", methods=["POST"])
@login_required
def depositar_ahorro():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    monto = _parsear_limite(request.form.get("monto"))
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="ahorro")

    if not periodo_valido or monto is None:
        flash("Indica un monto a depositar válido mayor a cero.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            UPDATE metas_ahorro
            SET ahorrado = ahorrado + %s, actualizado_en = NOW()
            WHERE usuario_id = %s AND anio = %s AND mes = %s
            """,
            (monto, usuario["id"], anio, mes),
        )
        conexion.commit()
        if cursor.rowcount == 0:
            flash("Primero define un objetivo de ahorro para este mes.", "error")
        else:
            flash("Depósito registrado en tu ahorro.", "success")
    except Exception:
        flash("No se pudo registrar el depósito. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(destino)


@app.route("/ahorro/reiniciar", methods=["POST"])
@login_required
def reiniciar_ahorro():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="ahorro")

    if not periodo_valido:
        flash("No se pudo reiniciar el ahorro.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = conectar()
        cursor = conexion.cursor()
        cursor.execute(
            """
            DELETE FROM metas_ahorro
            WHERE usuario_id = %s AND anio = %s AND mes = %s
            """,
            (usuario["id"], anio, mes),
        )
        conexion.commit()
        flash("Meta de ahorro reiniciada correctamente.", "success")
    except Exception:
        flash("No se pudo reiniciar el ahorro. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()
        if conexion is not None:
            conexion.close()

    return redirect(destino)


@app.route("/gastos/exportar.csv", methods=["GET"])
@login_required
def exportar_gastos_csv():
    usuario = obtener_usuario_actual()
    categoria_filtro = request.args.get("categoria", "").strip() or None
    busqueda = request.args.get("q", "").strip()[:100] or None
    tipo_filtro = _parsear_tipo_gasto(request.args.get("tipo")) or None
    mes, anio, _ = _parsear_mes_anio(request.args.get("mes"), request.args.get("anio"))

    try:
        gastos = obtener_gastos_exportacion(
            usuario["id"], anio, mes, categoria=categoria_filtro, busqueda=busqueda, tipo_gasto=tipo_filtro
        )
    except Exception:
        flash("No se pudo exportar el archivo. Intenta nuevamente.", "error")
        return redirect(url_for("inicio", mes=mes, anio=anio, categoria=categoria_filtro or ""))

    salida = StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["ID", "Nombre", "Importe", "Categoría", "Tipo", "Fecha"])
    for gasto in gastos:
        tipo = gasto.get("tipo_gasto") or "Sin clasificar"
        if tipo == "necesario":
            tipo = "Necesario"
        elif tipo == "innecesario":
            tipo = "Innecesario"
        escritor.writerow([
            gasto["id"],
            gasto["nombre"],
            f"{float(gasto['importe'] or 0):.2f}",
            gasto.get("categoria") or "",
            tipo,
            gasto["fecha_iso"],
        ])

    respuesta = Response("\ufeff" + salida.getvalue(), mimetype="text/csv; charset=utf-8")
    respuesta.headers["Content-Disposition"] = (
        f"attachment; filename=gastos_{anio}-{mes:02d}.csv"
    )
    return respuesta


@app.route("/resumen/exportar.csv", methods=["GET"])
@login_required
def exportar_resumen_csv():
    usuario = obtener_usuario_actual()
    mes, anio, _ = _parsear_mes_anio(request.args.get("mes"), request.args.get("anio"))
    categorias = _categorias_usuario(usuario["id"])

    try:
        resumen = obtener_resumen_mensual(usuario["id"], anio, mes)
        presupuestos = obtener_presupuestos(usuario["id"], anio, mes, categorias)
    except Exception:
        flash("No se pudo exportar el resumen. Intenta nuevamente.", "error")
        return redirect(url_for("inicio", mes=mes, anio=anio, _anchor="resumen-mensual"))

    salida = StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["Resumen mensual", f"{resumen['mes_nombre']} {resumen['anio']}"])
    escritor.writerow([])
    escritor.writerow(["Métrica", "Valor"])
    escritor.writerow(["Total del mes", f"{resumen['total']:.2f}"])
    escritor.writerow(["Total necesarios", f"{resumen['total_necesarios']:.2f}"])
    escritor.writerow(["Total innecesarios", f"{resumen['total_innecesarios']:.2f}"])
    escritor.writerow(["Cantidad de gastos", resumen["cantidad"]])
    escritor.writerow(["% necesarios", resumen["porcentaje_necesarios"]])
    escritor.writerow(["% innecesarios", resumen["porcentaje_innecesarios"]])
    escritor.writerow([])
    escritor.writerow(["Categoría", "Límite", "Gastado", "Restante", "% usado", "Estado"])
    for item in presupuestos["items"]:
        escritor.writerow([
            item["categoria"],
            f"{item['limite']:.2f}",
            f"{item['gastado']:.2f}",
            f"{item['restante']:.2f}",
            item["porcentaje"],
            item["estado"],
        ])

    respuesta = Response("\ufeff" + salida.getvalue(), mimetype="text/csv; charset=utf-8")
    respuesta.headers["Content-Disposition"] = (
        f"attachment; filename=resumen_{anio}-{mes:02d}.csv"
    )
    return respuesta


@app.route("/gastos/exportar", methods=["GET"])
@login_required
def exportar_gastos():
    usuario = obtener_usuario_actual()
    categoria_filtro = request.args.get("categoria", "").strip() or None
    busqueda = request.args.get("q", "").strip()[:100] or None
    tipo_filtro = _parsear_tipo_gasto(request.args.get("tipo")) or None
    mes, anio, _ = _parsear_mes_anio(request.args.get("mes"), request.args.get("anio"))

    try:
        categorias = _categorias_usuario(usuario["id"])
        gastos = obtener_gastos_exportacion(
            usuario["id"], anio, mes, categoria=categoria_filtro, busqueda=busqueda, tipo_gasto=tipo_filtro
        )
        resumen = obtener_resumen_mensual(usuario["id"], anio, mes)
        presupuestos = obtener_presupuestos(usuario["id"], anio, mes, categorias)
    except Exception:
        flash("No se pudo exportar el archivo. Intenta nuevamente.", "error")
        return redirect(url_for("inicio", mes=mes, anio=anio, categoria=categoria_filtro or ""))

    wb = Workbook()
    ws = wb.active
    ws.title = "Gastos"
    ws.append(["ID", "Nombre", "Importe", "Categoría", "Tipo", "Fecha"])
    for gasto in gastos:
        tipo = gasto.get("tipo_gasto") or "Sin clasificar"
        if tipo == "necesario":
            tipo = "Necesario"
        elif tipo == "innecesario":
            tipo = "Innecesario"
        ws.append([
            gasto["id"],
            gasto["nombre"],
            float(gasto["importe"] or 0),
            gasto.get("categoria") or "",
            tipo,
            gasto.get("fecha"),
        ])
    for row in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        for cell in row:
            cell.number_format = '$ #,##0.00'
    for row in ws.iter_rows(min_row=2, min_col=6, max_col=6):
        for cell in row:
            cell.number_format = 'dd/mm/yyyy'
    _estilo_hoja_excel(ws)

    ws_resumen = wb.create_sheet("Resumen")
    ws_resumen.append(["Resumen mensual", f"{resumen['mes_nombre']} {resumen['anio']}"])
    ws_resumen.append(["Categoría filtrada", categoria_filtro or "Todas"])
    ws_resumen.append(["Búsqueda", busqueda or "Sin búsqueda"])
    ws_resumen.append([])
    ws_resumen.append(["Métrica", "Valor"])
    ws_resumen.append(["Total del mes", float(resumen["total"])])
    ws_resumen.append(["Total necesarios", float(resumen["total_necesarios"])])
    ws_resumen.append(["Total innecesarios", float(resumen["total_innecesarios"])])
    ws_resumen.append(["Cantidad de gastos", resumen["cantidad"]])
    ws_resumen.append(["Cantidad necesarios", resumen["cantidad_necesarios"]])
    ws_resumen.append(["Cantidad innecesarios", resumen["cantidad_innecesarios"]])
    ws_resumen.append(["% necesarios", float(resumen["porcentaje_necesarios"]) / 100])
    ws_resumen.append(["% innecesarios", float(resumen["porcentaje_innecesarios"]) / 100])
    ws_resumen.append(["Registros exportados", len(gastos)])
    ws_resumen.append([])
    ws_resumen.append(["Presupuesto total", float(presupuestos["total_limite"])])
    ws_resumen.append(["Gasto presupuestado", float(presupuestos["total_gastado"])])
    ws_resumen.append(["% presupuesto usado", presupuestos["porcentaje_total"] / 100])
    for cell in ws_resumen[1]:
        cell.font = Font(bold=True, color="1F6F5C")
    for cell in ws_resumen[5]:
        cell.fill = PatternFill("solid", fgColor="1F6F5C")
        cell.font = Font(color="FFFFFF", bold=True)
    ws_resumen.freeze_panes = "A6"
    ws_resumen.column_dimensions["A"].width = 24
    ws_resumen.column_dimensions["B"].width = 20
    for fila in range(6, 9):
        ws_resumen[f"B{fila}"].number_format = '$ #,##0.00'
    ws_resumen["B12"].number_format = '0.0%'
    ws_resumen["B13"].number_format = '0.0%'
    ws_resumen["B16"].number_format = '$ #,##0.00'
    ws_resumen["B17"].number_format = '$ #,##0.00'
    ws_resumen["B18"].number_format = '0.0%'
    ws_resumen.append([])
    ws_resumen.append(["Categoría", "Límite", "Gastado", "Restante", "% usado", "Estado"])
    for cell in ws_resumen[ws_resumen.max_row]:
        cell.fill = PatternFill("solid", fgColor="1F6F5C")
        cell.font = Font(color="FFFFFF", bold=True)
    for item in presupuestos["items"]:
        ws_resumen.append([
            item["categoria"],
            item["limite"],
            item["gastado"],
            item["restante"],
            item["porcentaje"] / 100,
            item["estado"],
        ])
        fila = ws_resumen.max_row
        ws_resumen[f"B{fila}"].number_format = '$ #,##0.00'
        ws_resumen[f"C{fila}"].number_format = '$ #,##0.00'
        ws_resumen[f"D{fila}"].number_format = '$ #,##0.00'
        ws_resumen[f"E{fila}"].number_format = '0.0%'
    for col, width in {"C": 16, "D": 16, "E": 12, "F": 14}.items():
        ws_resumen.column_dimensions[col].width = width

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    nombre_archivo = f"gastos_{anio}-{mes:02d}.xlsx"
    return send_file(
        output,
        as_attachment=True,
        download_name=nombre_archivo,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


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
