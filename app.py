import csv
import os
import re
import secrets
import threading
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from io import BytesIO, StringIO

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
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
from pg8000.dbapi import DatabaseError, IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from conexion import BaseDeDatosNoDisponible, cerrar_conexion, obtener_conexion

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
app.config["SESSION_COOKIE_SECURE"] = os.getenv("SESSION_COOKIE_SECURE", "1") == "1"
app.teardown_appcontext(cerrar_conexion)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TIPOS_GASTO = {"necesario", "innecesario"}
MAX_IMPORTE = Decimal("9999999999.99")
MAX_NOMBRE = 100
MAX_CATEGORIA = 50
MAX_EMAIL = 150
MAX_PASSWORD = 256
MAX_INTENTOS_LOGIN = 8
VENTANA_LOGIN_SEGUNDOS = 300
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

_intentos_login = {}
_bloqueo_intentos = threading.Lock()


def _a_decimal(valor):
    try:
        numero = Decimal(valor if valor is not None else 0)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(0)
    return numero if numero.is_finite() else Decimal(0)


def _codigo_error_db(error):
    for arg in getattr(error, "args", ()):
        if isinstance(arg, dict) and arg.get("C"):
            return arg["C"]
    return getattr(error, "pg_code", None)


def _fallo_db(error, mensaje_generico):
    if isinstance(error, BaseDeDatosNoDisponible):
        return str(error), 503
    return mensaje_generico, 500


def _clave_intentos_login():
    return (request.remote_addr or "", request.form.get("email", "").strip().lower())


def _login_bloqueado(clave):
    ahora = time.monotonic()
    with _bloqueo_intentos:
        intentos = [t for t in _intentos_login.get(clave, []) if ahora - t < VENTANA_LOGIN_SEGUNDOS]
        if len(intentos) >= MAX_INTENTOS_LOGIN:
            _intentos_login[clave] = intentos
            return True
        _intentos_login[clave] = intentos
        if len(_intentos_login) > 1000:
            for clave_antigua in list(_intentos_login):
                if not _intentos_login[clave_antigua]:
                    del _intentos_login[clave_antigua]
        return False


def _registrar_intento_fallido(clave):
    ahora = time.monotonic()
    with _bloqueo_intentos:
        _intentos_login.setdefault(clave, []).append(ahora)


def _limpiar_intentos_login(clave):
    with _bloqueo_intentos:
        _intentos_login.pop(clave, None)


@app.before_request
def _preparar_csrf():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        token = request.form.get("csrf_token") or request.headers.get("X-CSRFToken", "")
        if not secrets.compare_digest(token, session.get("csrf_token", "")):
            abort(400, "Token CSRF inválido o ausente. Recarga la página e inténtalo de nuevo.")


@app.context_processor
def _inyectar_csrf():
    return {"csrf_token": session.get("csrf_token", "")}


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
    texto = f"{_a_decimal(valor):,.2f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def _parsear_importe(valor):
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        importe = Decimal(valor)
    except InvalidOperation:
        return None
    if not importe.is_finite() or importe < 0 or importe > MAX_IMPORTE:
        return None
    return importe.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _parsear_monto_positivo(valor):
    monto = _parsear_importe(valor)
    if monto is None or monto <= 0:
        return None
    return monto


def _parsear_texto(valor, maximo):
    texto = (valor or "").strip()
    if not texto or len(texto) > maximo:
        return None
    return texto


def _parsear_tipo_gasto(valor):
    tipo = (valor or "").strip().lower()
    if tipo not in TIPOS_GASTO:
        return None
    return tipo


def _categoria_del_formulario():
    if request.form.get("categoria") == "__nueva__":
        return _parsear_texto(request.form.get("categoria_nueva"), MAX_CATEGORIA)
    return _parsear_texto(request.form.get("categoria"), MAX_CATEGORIA)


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


def _primer_dia_siguiente(anio, mes):
    return date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)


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
    gasto["importe"] = _a_decimal(gasto.get("importe"))
    gasto["importe_mostrar"] = _formatear_monto(gasto["importe"])
    tipo = (gasto.get("tipo_gasto") or "").strip().lower()
    gasto["tipo_gasto"] = tipo if tipo in TIPOS_GASTO else ""
    return gasto


def _celda_segura(valor):
    texto = "" if valor is None else str(valor)
    if texto and texto[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + texto
    return texto


def obtener_gastos_exportacion(usuario_id, anio, mes, categoria=None, busqueda=None, tipo_gasto=None, orden="fecha_desc"):
    cursor = obtener_conexion().cursor()
    try:
        primer_dia = date(anio, mes, 1)
        where = ["usuario_id = %s", "fecha >= %s", "fecha < %s"]
        params = [usuario_id, primer_dia, _primer_dia_siguiente(anio, mes)]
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
        query += " AND ".join(where) + f" ORDER BY {_parsear_orden(orden)}"
        cursor.execute(query, tuple(params))
        return [_normalizar_gasto(g) for g in cursor.fetchall()]
    finally:
        cursor.close()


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
    cursor = obtener_conexion().cursor()
    try:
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
        cursor.close()


def obtener_gastos_usuario(
    usuario_id,
    categoria=None,
    busqueda=None,
    tipo_gasto=None,
    orden="fecha_desc",
    pagina=1,
    por_pagina=15,
):
    cursor = obtener_conexion().cursor()
    try:
        cursor.execute(
            "SELECT COUNT(*) AS cantidad FROM gastos WHERE usuario_id = %s",
            (usuario_id,),
        )
        cantidad_gastos = cursor.fetchone()["cantidad"]

        cursor.execute(
            "SELECT COALESCE(SUM(importe), 0) AS total FROM gastos WHERE usuario_id = %s",
            (usuario_id,),
        )
        total_gastado = _formatear_monto(cursor.fetchone()["total"])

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
        cursor.close()


def obtener_resumen_mensual(usuario_id, anio, mes):
    cursor = obtener_conexion().cursor()
    try:
        primer_dia = date(anio, mes, 1)
        primer_dia_siguiente = _primer_dia_siguiente(anio, mes)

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

        placeholders = ", ".join(["(%s::int, %s::int)"] * len(meses_evolucion))
        params_meses = [valor for periodo in meses_evolucion for valor in periodo]
        cursor.execute(
            f"""
            WITH meses(anio, mes) AS (VALUES {placeholders}),
                 rango AS (
                     SELECT anio, mes,
                            make_date(anio, mes, 1) AS inicio,
                            (make_date(anio, mes, 1) + INTERVAL '1 month')::date AS fin
                     FROM meses
                 )
            SELECT r.anio,
                   r.mes,
                   COUNT(g.id) AS cantidad,
                   COALESCE(SUM(g.importe), 0) AS total,
                   COALESCE(SUM(CASE WHEN g.tipo_gasto = 'necesario' THEN g.importe ELSE 0 END), 0) AS necesarios,
                   COALESCE(SUM(CASE WHEN g.tipo_gasto = 'innecesario' THEN g.importe ELSE 0 END), 0) AS innecesarios,
                   COUNT(*) FILTER (WHERE g.tipo_gasto = 'necesario') AS cantidad_necesarios,
                   COUNT(*) FILTER (WHERE g.tipo_gasto = 'innecesario') AS cantidad_innecesarios,
                   COUNT(*) FILTER (
                       WHERE g.id IS NOT NULL
                         AND (g.tipo_gasto IS NULL OR g.tipo_gasto NOT IN ('necesario', 'innecesario'))
                   ) AS cantidad_sin_clasificar
            FROM rango r
            LEFT JOIN gastos g
                   ON g.usuario_id = %s
                  AND g.fecha >= r.inicio
                  AND g.fecha < r.fin
            GROUP BY r.anio, r.mes
            ORDER BY r.anio, r.mes
            """,
            tuple(params_meses + [usuario_id]),
        )
        por_periodo = {(int(f["anio"]), int(f["mes"])): f for f in cursor.fetchall()}
        fila = por_periodo.get((anio, mes), {})

        total = _a_decimal(fila.get("total"))
        total_necesarios = _a_decimal(fila.get("necesarios"))
        total_innecesarios = _a_decimal(fila.get("innecesarios"))
        cantidad = int(fila.get("cantidad") or 0)
        cantidad_necesarios = int(fila.get("cantidad_necesarios") or 0)
        cantidad_innecesarios = int(fila.get("cantidad_innecesarios") or 0)
        cantidad_sin_clasificar = int(fila.get("cantidad_sin_clasificar") or 0)

        if total > 0:
            porcentaje_necesarios = round((total_necesarios / total) * 100, 1)
            porcentaje_innecesarios = round((total_innecesarios / total) * 100, 1)
        else:
            porcentaje_necesarios = Decimal(0)
            porcentaje_innecesarios = Decimal(0)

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
            total_cat = _a_decimal(fila_cat.get("total"))
            top_categorias.append(
                {
                    "categoria": fila_cat.get("categoria") or "Sin categoría",
                    "total": total_cat,
                    "total_mostrar": _formatear_monto(total_cat),
                    "porcentaje": round((total_cat / total) * 100, 1) if total > 0 else 0.0,
                }
            )

        evolucion = []
        max_total = Decimal(0)
        for a, m in meses_evolucion:
            fila_mes = por_periodo.get((a, m), {})
            total_mes = _a_decimal(fila_mes.get("total"))
            nec = _a_decimal(fila_mes.get("necesarios"))
            inn = _a_decimal(fila_mes.get("innecesarios"))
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
                base = float(max_total)
                item["pct_total"] = round(float(item["total"]) / base * 100, 2)
                item["pct_necesarios"] = round(float(item["necesarios"]) / base * 100, 2)
                item["pct_innecesarios"] = round(float(item["innecesarios"]) / base * 100, 2)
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
        cursor.close()


def obtener_total_mensual(usuario_id, anio, mes):
    cursor = obtener_conexion().cursor()
    try:
        inicio = date(anio, mes, 1)
        fin = _primer_dia_siguiente(anio, mes)
        cursor.execute(
            """
            SELECT COALESCE(SUM(importe), 0) AS total, COUNT(*) AS cantidad
            FROM gastos
            WHERE usuario_id = %s AND fecha >= %s AND fecha < %s
            """,
            (usuario_id, inicio, fin),
        )
        fila = cursor.fetchone() or {}
        return _a_decimal(fila.get("total")), int(fila.get("cantidad") or 0)
    finally:
        cursor.close()


def _ahorro_vacio(disponible=True):
    return {
        "tiene_meta": False,
        "objetivo": Decimal(0),
        "ahorrado": Decimal(0),
        "restante": Decimal(0),
        "objetivo_mostrar": _formatear_monto(0),
        "ahorrado_mostrar": _formatear_monto(0),
        "restante_mostrar": _formatear_monto(0),
        "porcentaje": 0.0,
        "porcentaje_barra": 0.0,
        "completado": False,
        "disponible": disponible,
    }


def obtener_ahorro(usuario_id, anio, mes):
    sin_meta = _ahorro_vacio()
    cursor = obtener_conexion().cursor()
    try:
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
            return dict(sin_meta)
        objetivo = _a_decimal(fila.get("objetivo"))
        ahorrado = _a_decimal(fila.get("ahorrado"))
        restante = max(objetivo - ahorrado, Decimal(0))
        porcentaje = round(float(ahorrado / objetivo) * 100, 1) if objetivo > 0 else 0.0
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
    except DatabaseError as error:
        if _codigo_error_db(error) == "42P01":
            return _ahorro_vacio(disponible=False)
        app.logger.exception("Error al obtener la meta de ahorro del usuario %s", usuario_id)
        raise
    finally:
        cursor.close()


def obtener_gasto_por_id(gasto_id, usuario_id):
    cursor = obtener_conexion().cursor()
    try:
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
        cursor.close()


@app.route("/registro", methods=["GET", "POST"])
def registro():
    if session.get("usuario_id"):
        return redirect(url_for("inicio"))

    if request.method == "POST":
        nombre = _parsear_texto(request.form.get("nombre"), MAX_NOMBRE)
        email = (request.form.get("email", "").strip().lower())[:MAX_EMAIL]
        password = request.form.get("password", "")
        confirmar = request.form.get("confirmar_password", "")

        errores = []
        if not nombre:
            errores.append(f"El nombre es obligatorio y no puede superar {MAX_NOMBRE} caracteres.")
        if not email:
            errores.append("El correo electrónico es obligatorio.")
        elif len(email) > MAX_EMAIL or not EMAIL_RE.match(email):
            errores.append("El formato del correo electrónico no es válido.")
        if not password:
            errores.append("La contraseña es obligatoria.")
        elif len(password) < 8 or len(password) > MAX_PASSWORD:
            errores.append(f"La contraseña debe tener entre 8 y {MAX_PASSWORD} caracteres.")
        if password != confirmar:
            errores.append("Las contraseñas no coinciden.")

        if errores:
            for error in errores:
                flash(error, "error")
            return render_template("register.html", nombre=request.form.get("nombre", "").strip(), email=email), 400

        conexion = None
        cursor = None
        try:
            conexion = obtener_conexion()
            cursor = conexion.cursor()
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
        except IntegrityError as error:
            if conexion is not None:
                conexion.rollback()
            if _codigo_error_db(error) == "23505":
                flash("Ya existe una cuenta registrada con ese correo electrónico.", "error")
                return render_template("register.html", nombre=nombre, email=email), 409
            app.logger.exception("Error de integridad al registrar usuario")
            flash("No se pudo completar el registro. Intenta nuevamente.", "error")
            return render_template("register.html", nombre=nombre, email=email), 500
        except Exception as error:
            if conexion is not None:
                conexion.rollback()
            app.logger.exception("Error al registrar usuario")
            mensaje, estado = _fallo_db(
                error, "No se pudo completar el registro. Intenta nuevamente."
            )
            flash(mensaje, "error")
            return render_template("register.html", nombre=nombre, email=email), estado
        finally:
            if cursor is not None:
                cursor.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("usuario_id"):
        return redirect(url_for("inicio"))

    if request.method == "POST":
        email = (request.form.get("email", "").strip().lower())[:MAX_EMAIL]
        password = request.form.get("password", "")
        clave = _clave_intentos_login()

        if not email or not password:
            flash("Debes ingresar tu correo y contraseña.", "error")
            return render_template("login.html", email=email), 400

        if _login_bloqueado(clave):
            flash("Demasiados intentos fallidos. Espera unos minutos antes de volver a intentar.", "error")
            return render_template("login.html", email=email), 429

        cursor = None
        try:
            cursor = obtener_conexion().cursor()
            cursor.execute(
                "SELECT id, nombre, password_hash FROM usuarios WHERE email = %s",
                (email,),
            )
            usuario = cursor.fetchone()
        except Exception as error:
            app.logger.exception("Error al consultar usuario en login")
            mensaje, estado = _fallo_db(
                error, "No se pudo iniciar sesión en este momento. Intenta nuevamente."
            )
            flash(mensaje, "error")
            return render_template("login.html", email=email), estado
        finally:
            if cursor is not None:
                cursor.close()

        if not usuario or not check_password_hash(usuario["password_hash"], password):
            _registrar_intento_fallido(clave)
            flash("Correo o contraseña incorrectos.", "error")
            return render_template("login.html", email=email), 401

        _limpiar_intentos_login(clave)
        session.clear()
        session["csrf_token"] = secrets.token_urlsafe(32)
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


def _resumen_vacio(anio, mes):
    anio_anterior, mes_anterior = _mes_anterior(anio, mes)
    return {
        "anio": anio,
        "mes": mes,
        "mes_nombre": MESES.get(mes, ""),
        "total": Decimal(0),
        "total_mostrar": "0,00",
        "total_necesarios": Decimal(0),
        "total_necesarios_mostrar": "0,00",
        "total_innecesarios": Decimal(0),
        "total_innecesarios_mostrar": "0,00",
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
        "total_anterior": Decimal(0),
        "total_anterior_mostrar": "0,00",
        "cantidad_anterior": 0,
        "variacion_total": Decimal(0),
        "variacion_total_mostrar": "0,00",
        "variacion_porcentaje": None,
        "variacion_tendencia": "igual",
        "mes_anterior_nombre": MESES[mes_anterior],
        "anio_anterior": anio_anterior,
    }


@app.route("/", methods=["GET"])
@login_required
def inicio():
    usuario = obtener_usuario_actual()
    categoria_filtro = (request.args.get("categoria", "").strip())[:MAX_CATEGORIA]
    busqueda = request.args.get("q", "").strip()[:100]
    tipo_filtro = _parsear_tipo_gasto(request.args.get("tipo")) or ""
    orden = request.args.get("orden", "fecha_desc")
    pagina = _parsear_entero_positivo(request.args.get("pagina"), 1, 10000)
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.args.get("mes"), request.args.get("anio")
    )
    if not periodo_valido and (request.args.get("mes") or request.args.get("anio")):
        flash("El período seleccionado no es válido. Se muestra el mes actual.", "error")

    hoy = date.today()
    anios = sorted(set(range(hoy.year - 4, hoy.year + 2)) | {anio})
    try:
        datos = obtener_gastos_usuario(
            usuario["id"],
            categoria=categoria_filtro or None,
            busqueda=busqueda or None,
            tipo_gasto=tipo_filtro or None,
            orden=orden,
            pagina=pagina,
        )
    except Exception as error:
        app.logger.exception("Error al cargar los gastos del usuario %s", usuario["id"])
        mensaje, estado = _fallo_db(error, "Ocurrió un error al cargar tus gastos.")
        flash(mensaje, "error")
        return render_template(
            "index.html",
            usuario=usuario,
            gastos=[],
            cantidad_gastos=0,
            total_gastado="0,00",
            cantidad_categorias=0,
            categorias=[],
            cantidad_filtrada=0,
            total_paginas=1,
            pagina=1,
            categoria_filtro=categoria_filtro,
            busqueda=busqueda,
            tipo_filtro=tipo_filtro,
            orden=orden,
            ahorro=_ahorro_vacio(),
            resumen_mensual=_resumen_vacio(anio, mes),
            meses=MESES,
            anios=anios,
            fecha_hoy=hoy.isoformat(),
        ), estado

    resumen_mensual = _resumen_vacio(anio, mes)
    ahorro = _ahorro_vacio()
    try:
        resumen_mensual = obtener_resumen_mensual(usuario["id"], anio, mes)
        anio_anterior, mes_anterior = _mes_anterior(anio, mes)
        total_anterior, cantidad_anterior = obtener_total_mensual(
            usuario["id"], anio_anterior, mes_anterior
        )
        total_actual = resumen_mensual["total"]
        variacion_total = total_actual - total_anterior
        variacion_porcentaje = (
            round(float(variacion_total / total_anterior) * 100, 1) if total_anterior > 0 else None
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
        ahorro = obtener_ahorro(usuario["id"], anio, mes)
    except Exception:
        app.logger.exception("Error al cargar el resumen del usuario %s", usuario["id"])
        flash("No se pudo cargar el resumen mensual, pero tus gastos siguen disponibles.", "error")

    return render_template(
        "index.html",
        usuario=usuario,
        categoria_filtro=categoria_filtro,
        busqueda=busqueda,
        tipo_filtro=tipo_filtro,
        orden=orden,
        ahorro=ahorro,
        resumen_mensual=resumen_mensual,
        meses=MESES,
        anios=anios,
        fecha_hoy=hoy.isoformat(),
        **datos,
    )


@app.route("/gastos/nuevo", methods=["POST"])
@login_required
def crear_gasto():
    usuario = obtener_usuario_actual()
    nombre = _parsear_texto(request.form.get("nombre"), MAX_NOMBRE)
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
        conexion = obtener_conexion()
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
        if conexion is not None:
            conexion.rollback()
        app.logger.exception("Error al registrar gasto del usuario %s", usuario["id"])
        flash("No se pudo registrar el gasto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()

    return redirect(url_for("inicio"))


@app.route("/gastos/<int:gasto_id>/editar", methods=["POST"])
@login_required
def editar_gasto(gasto_id):
    usuario = obtener_usuario_actual()
    nombre = _parsear_texto(request.form.get("nombre"), MAX_NOMBRE)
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
        conexion = obtener_conexion()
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
        if conexion is not None:
            conexion.rollback()
        app.logger.exception("Error al editar gasto %s del usuario %s", gasto_id, usuario["id"])
        flash("No se pudo actualizar el gasto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()

    return redirect(url_for("inicio"))


@app.route("/gastos/<int:gasto_id>/eliminar", methods=["POST"])
@login_required
def eliminar_gasto(gasto_id):
    usuario = obtener_usuario_actual()
    conexion = None
    cursor = None
    try:
        conexion = obtener_conexion()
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
        if conexion is not None:
            conexion.rollback()
        app.logger.exception("Error al eliminar gasto %s del usuario %s", gasto_id, usuario["id"])
        flash("No se pudo eliminar el gasto. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()

    return redirect(url_for("inicio"))


@app.route("/ahorro/objetivo", methods=["POST"])
@login_required
def guardar_objetivo_ahorro():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    objetivo = _parsear_monto_positivo(request.form.get("objetivo"))
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="ahorro")

    if not periodo_valido or objetivo is None:
        flash("Indica un monto objetivo válido mayor a cero.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = obtener_conexion()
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
    except DatabaseError as error:
        if conexion is not None:
            conexion.rollback()
        if _codigo_error_db(error) == "42P01":
            flash("Para usar ahorro ejecuta la migración db/migrations/004_ahorro_mensual.sql.", "error")
        else:
            app.logger.exception("Error al guardar objetivo de ahorro del usuario %s", usuario["id"])
            flash("No se pudo guardar el objetivo de ahorro. Intenta nuevamente.", "error")
    except Exception:
        if conexion is not None:
            conexion.rollback()
        app.logger.exception("Error al guardar objetivo de ahorro del usuario %s", usuario["id"])
        flash("No se pudo guardar el objetivo de ahorro. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()

    return redirect(destino)


@app.route("/ahorro/depositar", methods=["POST"])
@login_required
def depositar_ahorro():
    usuario = obtener_usuario_actual()
    mes, anio, periodo_valido = _parsear_mes_anio(
        request.form.get("mes"), request.form.get("anio")
    )
    monto = _parsear_monto_positivo(request.form.get("monto"))
    destino = url_for("inicio", mes=mes, anio=anio, _anchor="ahorro")

    if not periodo_valido or monto is None:
        flash("Indica un monto a depositar válido mayor a cero.", "error")
        return redirect(destino)

    conexion = None
    cursor = None
    try:
        conexion = obtener_conexion()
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
    except DatabaseError as error:
        if conexion is not None:
            conexion.rollback()
        if _codigo_error_db(error) == "42P01":
            flash("Para usar ahorro ejecuta la migración db/migrations/004_ahorro_mensual.sql.", "error")
        else:
            app.logger.exception("Error al depositar ahorro del usuario %s", usuario["id"])
            flash("No se pudo registrar el depósito. Intenta nuevamente.", "error")
    except Exception:
        if conexion is not None:
            conexion.rollback()
        app.logger.exception("Error al depositar ahorro del usuario %s", usuario["id"])
        flash("No se pudo registrar el depósito. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()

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
        conexion = obtener_conexion()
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
    except DatabaseError as error:
        if conexion is not None:
            conexion.rollback()
        if _codigo_error_db(error) == "42P01":
            flash("Para usar ahorro ejecuta la migración db/migrations/004_ahorro_mensual.sql.", "error")
        else:
            app.logger.exception("Error al reiniciar ahorro del usuario %s", usuario["id"])
            flash("No se pudo reiniciar el ahorro. Intenta nuevamente.", "error")
    except Exception:
        if conexion is not None:
            conexion.rollback()
        app.logger.exception("Error al reiniciar ahorro del usuario %s", usuario["id"])
        flash("No se pudo reiniciar el ahorro. Intenta nuevamente.", "error")
    finally:
        if cursor is not None:
            cursor.close()

    return redirect(destino)


@app.route("/gastos/exportar.csv", methods=["GET"])
@login_required
def exportar_gastos_csv():
    usuario = obtener_usuario_actual()
    categoria_filtro = (request.args.get("categoria", "").strip() or None)
    if categoria_filtro:
        categoria_filtro = categoria_filtro[:MAX_CATEGORIA]
    busqueda = request.args.get("q", "").strip()[:100] or None
    tipo_filtro = _parsear_tipo_gasto(request.args.get("tipo")) or None
    orden = request.args.get("orden", "fecha_desc")
    mes, anio, _ = _parsear_mes_anio(request.args.get("mes"), request.args.get("anio"))

    try:
        gastos = obtener_gastos_exportacion(
            usuario["id"], anio, mes,
            categoria=categoria_filtro, busqueda=busqueda,
            tipo_gasto=tipo_filtro, orden=orden,
        )
    except Exception:
        app.logger.exception("Error al exportar CSV del usuario %s", usuario["id"])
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
            _celda_segura(gasto["nombre"]),
            f"{gasto['importe']:.2f}",
            _celda_segura(gasto.get("categoria") or ""),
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
    try:
        resumen = obtener_resumen_mensual(usuario["id"], anio, mes)
    except Exception:
        app.logger.exception("Error al exportar resumen CSV del usuario %s", usuario["id"])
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

    respuesta = Response("\ufeff" + salida.getvalue(), mimetype="text/csv; charset=utf-8")
    respuesta.headers["Content-Disposition"] = (
        f"attachment; filename=resumen_{anio}-{mes:02d}.csv"
    )
    return respuesta


@app.route("/gastos/exportar", methods=["GET"])
@login_required
def exportar_gastos():
    usuario = obtener_usuario_actual()
    categoria_filtro = (request.args.get("categoria", "").strip() or None)
    if categoria_filtro:
        categoria_filtro = categoria_filtro[:MAX_CATEGORIA]
    busqueda = request.args.get("q", "").strip()[:100] or None
    tipo_filtro = _parsear_tipo_gasto(request.args.get("tipo")) or None
    orden = request.args.get("orden", "fecha_desc")
    mes, anio, _ = _parsear_mes_anio(request.args.get("mes"), request.args.get("anio"))

    try:
        gastos = obtener_gastos_exportacion(
            usuario["id"], anio, mes,
            categoria=categoria_filtro, busqueda=busqueda,
            tipo_gasto=tipo_filtro, orden=orden,
        )
        resumen = obtener_resumen_mensual(usuario["id"], anio, mes)
    except Exception:
        app.logger.exception("Error al exportar Excel del usuario %s", usuario["id"])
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
            _celda_segura(gasto["nombre"]),
            float(gasto["importe"]),
            _celda_segura(gasto.get("categoria") or ""),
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
    ws_resumen.append(["Categoría filtrada", _celda_segura(categoria_filtro or "Todas")])
    ws_resumen.append(["Búsqueda", _celda_segura(busqueda or "Sin búsqueda")])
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


@app.route("/health", methods=["GET"])
def health():
    cursor = None
    try:
        cursor = obtener_conexion().cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        return "ok", 200
    except BaseDeDatosNoDisponible as error:
        app.logger.warning("Health check: %s", error)
        return str(error), 503
    except Exception:
        app.logger.exception("Error en health check")
        return "La base de datos no responde.", 503
    finally:
        if cursor is not None:
            cursor.close()


@app.errorhandler(400)
def solicitud_invalida(error):
    mensaje = getattr(error, "description", None) or "Solicitud inválida."
    return render_template("error.html", codigo=400, titulo="Solicitud inválida", mensaje=mensaje), 400


@app.errorhandler(404)
def no_encontrado(_error):
    return render_template(
        "error.html",
        codigo=404,
        titulo="Página no encontrada",
        mensaje="La dirección solicitada no existe.",
    ), 404


@app.errorhandler(500)
def error_interno(_error):
    app.logger.exception("Error interno no controlado")
    return render_template(
        "error.html",
        codigo=500,
        titulo="Error interno",
        mensaje="Ocurrió un error inesperado. Intenta nuevamente en unos momentos.",
    ), 500


if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug)
