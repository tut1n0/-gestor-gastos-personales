import os
import ssl
import time
from urllib.parse import parse_qs, unquote, urlparse

from dotenv import load_dotenv
import pg8000.dbapi

load_dotenv()

TIMEOUT_CONEXION = 10
INTENTOS_CONEXION = 3
ESPERA_REINTENTO = (0.5, 1.5)


class BaseDeDatosNoDisponible(RuntimeError):
    pass


class _DictCursor:
    def __init__(self, cursor):
        self._cursor = cursor
        self.rowcount = -1

    def execute(self, query, params=None):
        if params is None:
            self._cursor.execute(query)
        else:
            self._cursor.execute(query, params)
        self.rowcount = getattr(self._cursor, "rowcount", -1)
        return self

    def _to_dict(self, row):
        if row is None:
            return None
        columns = [desc[0] for desc in self._cursor.description]
        return dict(zip(columns, row))

    def fetchone(self):
        return self._to_dict(self._cursor.fetchone())

    def fetchall(self):
        columns = [desc[0] for desc in self._cursor.description]
        return [dict(zip(columns, row)) for row in self._cursor.fetchall()]

    def close(self):
        self._cursor.close()


class _DictConnection:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        return _DictCursor(self._conn.cursor())

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def _ssl_context_from_mode(sslmode):
    mode = (sslmode or "require").lower()
    if mode == "disable":
        return None
    contexto = ssl.create_default_context()
    ca_local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "supabase_root_2021_ca.pem")
    if os.path.isfile(ca_local):
        contexto.load_verify_locations(cafile=ca_local)
    ca_extra = os.getenv("DB_CA_FILE")
    if ca_extra:
        contexto.load_verify_locations(cafile=ca_extra)
    return contexto


def _connect_from_url(database_url):
    parsed = urlparse(database_url)
    qs = parse_qs(parsed.query)
    sslmode = qs.get("sslmode", ["require"])[0]
    return pg8000.dbapi.connect(
        user=unquote(parsed.username or ""),
        password=unquote(parsed.password or ""),
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        database=(parsed.path or "/postgres").lstrip("/") or "postgres",
        ssl_context=_ssl_context_from_mode(sslmode),
        timeout=TIMEOUT_CONEXION,
    )


def _codigo_db(error):
    for arg in getattr(error, "args", ()):
        if isinstance(arg, dict) and arg.get("C"):
            return arg["C"]
    return getattr(error, "pg_code", None)


def _es_error_transitorio(error):
    codigo = _codigo_db(error)
    if codigo in ("57P01", "57P02", "57P03", "08001", "08006"):
        return True
    mensaje = str(error).lower()
    return codigo == "XX000" and ("tenant/user" in mensaje or "tenant or user" in mensaje)


def _conectar():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return _DictConnection(_connect_from_url(database_url))

    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "5432"))
    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASSWORD")
    dbname = os.getenv("DB_NAME", "postgres")
    sslmode = os.getenv("DB_SSLMODE", "require")

    conn = pg8000.dbapi.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=dbname,
        ssl_context=_ssl_context_from_mode(sslmode),
        timeout=TIMEOUT_CONEXION,
    )
    return _DictConnection(conn)


def conectar():
    ultimo_error = None
    for intento in range(INTENTOS_CONEXION):
        try:
            return _conectar()
        except Exception as error:
            ultimo_error = error
            if not _es_error_transitorio(error) or intento == INTENTOS_CONEXION - 1:
                break
            time.sleep(ESPERA_REINTENTO[intento])
    if _es_error_transitorio(ultimo_error):
        raise BaseDeDatosNoDisponible(
            "La base de datos está pausada o no disponible. Reanúdala en Supabase "
            "(Dashboard → Resume project) e inténtalo de nuevo."
        ) from ultimo_error
    raise ultimo_error


def obtener_conexion():
    from flask import g

    if "db_conexion" not in g:
        g.db_conexion = conectar()
    return g.db_conexion


def cerrar_conexion(_error=None):
    from flask import g

    conexion = g.pop("db_conexion", None)
    if conexion is not None:
        conexion.close()
