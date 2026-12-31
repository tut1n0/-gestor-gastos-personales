import os
import unittest
from decimal import Decimal
from unittest.mock import patch

import conexion

os.environ.setdefault("SECRET_KEY", "clave-de-prueba-no-produccion")
os.environ.setdefault("SESSION_COOKIE_SECURE", "0")

import app as modulo_app
from pg8000.dbapi import DatabaseError, IntegrityError


class CursorFalso:
    def __init__(self, respuestas=None):
        self.respuestas = list(respuestas or [])
        self.consultas = []
        self.rowcount = 1
        self.resultado_fetchone = None
        self.resultado_fetchall = []

    def execute(self, query, params=None):
        self.consultas.append((query, params))
        if self.respuestas:
            respuesta = self.respuestas.pop(0)
            if callable(respuesta):
                return respuesta(self, query, params)
            if isinstance(respuesta, dict):
                self.resultado_fetchone = respuesta
                self.resultado_fetchall = [respuesta]
            elif isinstance(respuesta, (list, tuple)):
                self.resultado_fetchone = respuesta[0] if respuesta else None
                self.resultado_fetchall = list(respuesta)
        return None

    def fetchone(self):
        return self.resultado_fetchone

    def fetchall(self):
        return self.resultado_fetchall

    def close(self):
        pass


class ConexionFalsa:
    def __init__(self, cursor):
        self._cursor = cursor
        self.commit_count = 0
        self.rollback_count = 0
        self.cerrada = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1

    def close(self):
        self.cerrada = True


def error_db(codigo):
    return DatabaseError("error", {"C": codigo, "M": "error de prueba"})


def lanzar(cursor, query, params, error):
    raise error


class ConexionTest(unittest.TestCase):
    def test_reintenta_y_reporta_bd_no_disponible(self):
        error = DatabaseError(
            "error", {"C": "XX000", "M": "(ENOTFOUND) tenant/user postgres.ref not found"}
        )
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@host/db"}), \
             patch.object(conexion.pg8000.dbapi, "connect", side_effect=error) as conectar_mock, \
             patch.object(conexion.time, "sleep"):
            with self.assertRaises(conexion.BaseDeDatosNoDisponible):
                conexion.conectar()
        self.assertEqual(conectar_mock.call_count, conexion.INTENTOS_CONEXION)

    def test_no_envuelve_errores_de_credenciales(self):
        error = DatabaseError("error", {"C": "28P01", "M": "password authentication failed"})
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@host/db"}), \
             patch.object(conexion.pg8000.dbapi, "connect", side_effect=error) as conectar_mock:
            with self.assertRaises(DatabaseError):
                conexion.conectar()
        self.assertEqual(conectar_mock.call_count, 1)


class ValidadoresTest(unittest.TestCase):
    def test_parsear_importe_rechaza_no_finitos_y_fuera_de_rango(self):
        for valor in ("nan", "NaN", "inf", "-inf", "-1", "10000000000.00", "abc", ""):
            self.assertIsNone(modulo_app._parsear_importe(valor), valor)
        self.assertEqual(modulo_app._parsear_importe("1234.567"), Decimal("1234.57"))

    def test_formatear_monto(self):
        self.assertEqual(modulo_app._formatear_monto(Decimal("1234.56")), "1.234,56")
        self.assertEqual(modulo_app._formatear_monto(0), "0,00")
        self.assertEqual(modulo_app._formatear_monto("nan"), "0,00")

    def test_celda_segura(self):
        self.assertEqual(modulo_app._celda_segura("=SUM(1)"), "'=SUM(1)")
        self.assertEqual(modulo_app._celda_segura("+cmd"), "'+cmd")
        self.assertEqual(modulo_app._celda_segura("@SUM"), "'@SUM")
        self.assertEqual(modulo_app._celda_segura("Supermercado"), "Supermercado")

    def test_codigo_error_db(self):
        self.assertEqual(modulo_app._codigo_error_db(error_db("42P01")), "42P01")
        self.assertEqual(modulo_app._codigo_error_db(IntegrityError("x", {"C": "23505"})), "23505")

    def test_ssl_context_incluye_ca_de_supabase(self):
        import conexion

        self.assertIsNone(conexion._ssl_context_from_mode("disable"))
        ctx = conexion._ssl_context_from_mode("require")
        self.assertTrue(ctx.verify_mode != 0)
        self.assertEqual(ctx.check_hostname, True)


class AppTest(unittest.TestCase):
    def setUp(self):
        modulo_app.app.config["TESTING"] = True
        modulo_app.app.config["SESSION_COOKIE_SECURE"] = False
        modulo_app._intentos_login.clear()
        self.client = modulo_app.app.test_client()

    def token_csrf(self):
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            return sess.get("csrf_token")

    def iniciar_sesion(self):
        with self.client.session_transaction() as sess:
            sess["usuario_id"] = 7
            sess["usuario_nombre"] = "Ana"
            sess["csrf_token"] = "token-de-prueba"
        return "token-de-prueba"

    def test_csrf_bloquea_post_sin_token(self):
        respuesta = self.client.post("/gastos/nuevo", data={"nombre": "Pan"})
        self.assertEqual(respuesta.status_code, 400)

    def test_404_y_400_devuelven_estado_correcto(self):
        self.assertEqual(self.client.get("/ruta-inexistente").status_code, 404)
        self.assertEqual(self.client.post("/login", data={}).status_code, 400)

    def test_registro_duplicado_devuelve_409(self):
        cursor = CursorFalso([lambda c, q, p: lanzar(c, q, p, IntegrityError("duplicado", {"C": "23505"}))])
        conexion = ConexionFalsa(cursor)
        with patch.object(modulo_app, "obtener_conexion", return_value=conexion):
            respuesta = self.client.post(
                "/registro",
                data={
                    "csrf_token": self.token_csrf(),
                    "nombre": "Ana",
                    "email": "ana@correo.com",
                    "password": "password123",
                    "confirmar_password": "password123",
                },
            )
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(conexion.rollback_count, 1)

    def test_limite_intentos_login(self):
        token = self.token_csrf()
        cursor = CursorFalso([{"id": 1, "nombre": "Ana", "password_hash": "hash"}])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
            for _ in range(modulo_app.MAX_INTENTOS_LOGIN):
                respuesta = self.client.post(
                    "/login",
                    data={"csrf_token": token, "email": "ana@correo.com", "password": "incorrecta"},
                )
                self.assertEqual(respuesta.status_code, 401)
            bloqueada = self.client.post(
                "/login",
                data={"csrf_token": token, "email": "ana@correo.com", "password": "incorrecta"},
            )
        self.assertEqual(bloqueada.status_code, 429)

    def test_login_maneja_error_de_conexion_sin_500_sin_controlar(self):
        token = self.token_csrf()
        with patch.object(modulo_app, "obtener_conexion", side_effect=RuntimeError("sin db")):
            with self.assertLogs("app", level="ERROR"):
                respuesta = self.client.post(
                    "/login",
                    data={"csrf_token": token, "email": "ana@correo.com", "password": "secreto"},
                )
        self.assertEqual(respuesta.status_code, 500)
        self.assertIn("No se pudo iniciar sesión", respuesta.get_data(as_text=True))

    def test_login_bd_pausada_devuelve_503_con_mensaje(self):
        token = self.token_csrf()
        error = conexion.BaseDeDatosNoDisponible("Base de datos pausada")
        with patch.object(modulo_app, "obtener_conexion", side_effect=error):
            with self.assertLogs("app", level="ERROR"):
                respuesta = self.client.post(
                    "/login",
                    data={"csrf_token": token, "email": "ana@correo.com", "password": "secreto"},
                )
        self.assertEqual(respuesta.status_code, 503)
        self.assertIn("Base de datos pausada", respuesta.get_data(as_text=True))

    def test_health_ok_y_503(self):
        cursor = CursorFalso([{"?column?": 1}])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
            self.assertEqual(self.client.get("/health").status_code, 200)
        with patch.object(
            modulo_app,
            "obtener_conexion",
            side_effect=conexion.BaseDeDatosNoDisponible("pausada"),
        ):
            respuesta = self.client.get("/health")
        self.assertEqual(respuesta.status_code, 503)
        self.assertIn("pausada", respuesta.get_data(as_text=True))

    def test_fallo_resumen_no_oculta_lista_de_gastos(self):
        self.iniciar_sesion()
        fila = modulo_app._normalizar_gasto({
            "id": 1,
            "nombre": "Cigarrillos",
            "importe": Decimal("4000.00"),
            "categoria": "Vicios",
            "tipo_gasto": "innecesario",
            "fecha": None,
        })
        datos = {
            "gastos": [fila],
            "cantidad_gastos": 1,
            "total_gastado": "4.000,00",
            "cantidad_categorias": 1,
            "categorias": ["Vicios"],
            "cantidad_filtrada": 1,
            "total_paginas": 1,
            "pagina": 1,
        }
        with patch.object(modulo_app, "obtener_gastos_usuario", return_value=datos), \
             patch.object(modulo_app, "obtener_resumen_mensual", side_effect=RuntimeError("resumen")):
            with self.assertLogs("app", level="ERROR"):
                respuesta = self.client.get("/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("Cigarrillos", respuesta.get_data(as_text=True))
        self.assertIn("tus gastos siguen disponibles", respuesta.get_data(as_text=True))

    def test_obtener_ahorro_solo_oculta_tabla_faltante(self):
        cursor = CursorFalso([lambda c, q, p: lanzar(c, q, p, error_db("42P01"))])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
            resultado = modulo_app.obtener_ahorro(7, 2026, 12)
        self.assertFalse(resultado["disponible"])

        cursor2 = CursorFalso([lambda c, q, p: lanzar(c, q, p, error_db("57014"))])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor2)):
            with self.assertLogs("app", level="ERROR"), self.assertRaises(DatabaseError):
                modulo_app.obtener_ahorro(7, 2026, 12)

    def test_resumen_mensual_consolida_consultas(self):
        fila_mes = {
            "anio": 2026,
            "mes": 12,
            "cantidad": 2,
            "total": Decimal("100.00"),
            "necesarios": Decimal("70.00"),
            "innecesarios": Decimal("30.00"),
            "cantidad_necesarios": 1,
            "cantidad_innecesarios": 1,
            "cantidad_sin_clasificar": 0,
        }
        filas = [dict(fila_mes, anio=a, mes=m, total=Decimal(0)) for a, m in [
            (2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)
        ]] + [fila_mes]
        cursor = CursorFalso([
            filas,
            {"cantidad": 1},
            [{"categoria": "Comida", "total": Decimal("60.00")}],
        ])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
            resumen = modulo_app.obtener_resumen_mensual(7, 2026, 12)
        self.assertEqual(len(cursor.consultas), 3)
        self.assertEqual(resumen["total_mostrar"], "100,00")
        self.assertEqual(resumen["porcentaje_necesarios"], Decimal("70.0"))
        self.assertEqual(len(resumen["evolucion"]), 6)
        self.assertIn("(%s::int, %s::int)", cursor.consultas[0][0])

    def test_exportacion_respeta_orden_y_sanitiza_formulas(self):
        token = self.iniciar_sesion()
        fila = modulo_app._normalizar_gasto({
            "id": 1,
            "nombre": "=SUM(1)",
            "importe": Decimal("12.50"),
            "categoria": "@CAT",
            "tipo_gasto": "necesario",
            "fecha": None,
        })
        cursor = CursorFalso([
            [fila],
            {
                "anio": 2026, "mes": 12, "mes_nombre": "Diciembre",
                "total": Decimal("12.50"),
                "total_necesarios": Decimal("12.50"),
                "total_innecesarios": Decimal(0),
                "cantidad": 1,
                "cantidad_necesarios": 1,
                "cantidad_innecesarios": 0,
                "porcentaje_necesarios": Decimal("100.0"),
                "porcentaje_innecesarios": Decimal(0),
            },
        ])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
            respuesta = self.client.get(
                "/gastos/exportar.csv?mes=12&anio=2026&orden=importe_desc",
                headers={"X-CSRFToken": token},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("ORDER BY importe DESC, id DESC", cursor.consultas[0][0])
        self.assertIn("'=SUM(1)", respuesta.get_data(as_text=True))
        self.assertIn("'@CAT", respuesta.get_data(as_text=True))

    def test_exportar_excel_sanitiza_formulas(self):
        token = self.iniciar_sesion()
        fila = modulo_app._normalizar_gasto({
            "id": 1,
            "nombre": "=HYPERLINK(\"http://x\")",
            "importe": Decimal("12.50"),
            "categoria": "Comida",
            "tipo_gasto": "necesario",
            "fecha": None,
        })
        cursor = CursorFalso([
            [fila],
            {
                "anio": 2026, "mes": 12, "mes_nombre": "Diciembre",
                "total": Decimal("12.50"),
                "total_necesarios": Decimal("12.50"),
                "total_innecesarios": Decimal(0),
                "cantidad": 1,
                "cantidad_necesarios": 1,
                "cantidad_innecesarios": 0,
                "porcentaje_necesarios": Decimal("100.0"),
                "porcentaje_innecesarios": Decimal(0),
            },
        ])
        with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
            respuesta = self.client.get(
                "/gastos/exportar?mes=12&anio=2026",
                headers={"X-CSRFToken": token},
            )
        self.assertEqual(respuesta.status_code, 200)
        from io import BytesIO
        from openpyxl import load_workbook

        wb = load_workbook(BytesIO(respuesta.data))
        self.assertEqual(wb["Gastos"]["B2"].value, "'=HYPERLINK(\"http://x\")")

    def test_editar_y_eliminar_son_por_usuario(self):
        token = self.iniciar_sesion()
        for ruta in ("/gastos/5/editar", "/gastos/5/eliminar"):
            cursor = CursorFalso([])
            with patch.object(modulo_app, "obtener_conexion", return_value=ConexionFalsa(cursor)):
                respuesta = self.client.post(
                    ruta,
                    data={
                        "csrf_token": token,
                        "nombre": "Pan",
                        "importe": "10.00",
                        "categoria": "Comida",
                        "tipo_gasto": "necesario",
                        "fecha": "2026-12-23",
                    },
                )
            self.assertEqual(respuesta.status_code, 302)
            query, params = cursor.consultas[0]
            self.assertIn("usuario_id = %s", query)
            self.assertIn(7, params)


if __name__ == "__main__":
    unittest.main()
