"""Capa de acceso a datos.

* SQLite (archivo local) por defecto.
* PostgreSQL / Supabase de forma opcional: defina ``DATABASE_URL`` como variable de entorno o en
  ``.streamlit/secrets.toml`` (Streamlit Cloud: Settings > Secrets). Nunca escriba credenciales en el código.
* Todas las consultas son parametrizadas. Los nombres de tabla/columna se validan contra el esquema.
* Las fechas se guardan como texto ISO (AAAA-MM-DD) para que el esquema sea idéntico en ambos motores.
* Los adjuntos se guardan dentro de la base (BLOB/BYTEA) para que viajen en las copias de seguridad
  y no dependan del disco temporal de Streamlit Cloud.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import sqlite3
import threading
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from . import constants as C

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "iso14001.db"
SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Esquema: tabla -> [(columna, tipo, valor_por_defecto)]
# Tipos: TEXT, INT, REAL, BLOB
# ---------------------------------------------------------------------------
SCHEMA: dict[str, list[tuple]] = {
    "evaluations": [
        ("nombre", "TEXT"), ("norma", "TEXT"), ("razon_social", "TEXT"), ("ruc", "TEXT"),
        ("nombre_comercial", "TEXT"), ("sector", "TEXT"), ("actividad", "TEXT"), ("ubicacion", "TEXT"),
        ("direccion", "TEXT"), ("num_trabajadores", "INT"), ("procesos_principales", "TEXT"),
        ("alcance_sga", "TEXT"), ("responsable_sga", "TEXT"), ("evaluador", "TEXT"),
        ("fecha_evaluacion", "TEXT"), ("periodo_inicio", "TEXT"), ("periodo_fin", "TEXT"),
        ("peso_parcial", "REAL", 0.5), ("es_demo", "INT"), ("created_at", "TEXT"), ("updated_at", "TEXT"),
    ],
    "catalog": [
        ("norma", "TEXT"), ("orden", "INT"), ("numeral", "TEXT"), ("capitulo", "TEXT"),
        ("requisito", "TEXT"), ("descripcion", "TEXT"), ("interpretacion", "TEXT"),
        ("tipo_requisito", "TEXT"), ("tipo_info", "TEXT"), ("info_documentada", "TEXT"),
        ("evidencias", "TEXT"), ("aplicabilidad", "TEXT"), ("criterios", "TEXT"),
        ("documentos", "TEXT"), ("obs_auditor", "TEXT"), ("validacion", "TEXT"), ("fuente", "TEXT"),
    ],
    "matrix": [
        ("evaluation_id", "INT"), ("orden", "INT"), ("numeral", "TEXT"), ("capitulo", "TEXT"),
        ("requisito", "TEXT"), ("descripcion", "TEXT"), ("tipo_info", "TEXT"),
        ("documento_requerido", "TEXT"), ("codigo_documental", "TEXT"), ("documento_existente", "TEXT"),
        ("version_doc", "TEXT"), ("fecha_aprobacion", "TEXT"), ("responsable", "TEXT"),
        ("ubicacion", "TEXT"), ("evidencia", "TEXT"), ("aplicabilidad", "TEXT", C.APLICA_SI),
        ("estado", "TEXT", C.PENDIENTE), ("justificacion_na", "TEXT"), ("observaciones", "TEXT"),
        ("brecha", "TEXT"), ("accion_requerida", "TEXT"), ("responsable_accion", "TEXT"),
        ("fecha_limite", "TEXT"), ("verif_vigencia", "INT"), ("verif_pertinencia", "INT"),
        ("verif_implementacion", "INT"), ("es_personalizado", "INT"), ("informativo", "INT"),
        ("updated_at", "TEXT"),
    ],
    "documents": [
        ("evaluation_id", "INT"), ("codigo", "TEXT"), ("nombre", "TEXT"), ("tipo", "TEXT"),
        ("version", "TEXT"), ("fecha_elaboracion", "TEXT"), ("fecha_aprobacion", "TEXT"),
        ("responsable", "TEXT"), ("fecha_proxima_revision", "TEXT"), ("requisitos_iso", "TEXT"),
        ("anulado", "INT"), ("observaciones", "TEXT"), ("updated_at", "TEXT"),
    ],
    "legal": [
        ("evaluation_id", "INT"), ("norma_legal", "TEXT"), ("codigo", "TEXT"), ("articulo", "TEXT"),
        ("entidad", "TEXT"), ("descripcion", "TEXT"), ("actividad", "TEXT"), ("evidencia", "TEXT"),
        ("responsable", "TEXT"), ("fecha_evaluacion", "TEXT"), ("estado", "TEXT", C.PENDIENTE),
        ("observaciones", "TEXT"), ("acciones_pendientes", "TEXT"), ("fuente", "TEXT"),
        ("vigencia_verificada", "INT"), ("updated_at", "TEXT"),
    ],
    "gaps": [
        ("evaluation_id", "INT"), ("codigo", "TEXT"), ("numeral", "TEXT"), ("origen", "TEXT"),
        ("descripcion", "TEXT"), ("causa", "TEXT"), ("consecuencia", "TEXT"), ("prioridad", "TEXT", "Media"),
        ("accion", "TEXT"), ("responsable", "TEXT"), ("fecha_inicio", "TEXT"), ("fecha_vencimiento", "TEXT"),
        ("estado", "TEXT", C.G_PENDIENTE), ("evidencia_cierre", "TEXT"), ("verificacion_eficacia", "TEXT"),
        ("updated_at", "TEXT"),
    ],
    "attachments": [
        ("evaluation_id", "INT"), ("owner_type", "TEXT"), ("owner_id", "INT"), ("filename", "TEXT"),
        ("mimetype", "TEXT"), ("size", "INT"), ("data", "BLOB"), ("uploaded_at", "TEXT"),
    ],
    "app_meta": [("key", "TEXT"), ("value", "TEXT")],
}

UNIQUE: dict[str, list[str]] = {
    "catalog": ["norma", "numeral", "requisito"],
    "matrix": ["evaluation_id", "numeral", "requisito"],
    "documents": ["evaluation_id", "codigo"],
    "legal": ["evaluation_id", "norma_legal", "codigo", "articulo"],
    "gaps": ["evaluation_id", "codigo"],
    "app_meta": ["key"],
}
INDEXES = {
    "matrix": ["evaluation_id"], "documents": ["evaluation_id"], "legal": ["evaluation_id"],
    "gaps": ["evaluation_id"], "attachments": ["evaluation_id", "owner_type", "owner_id"],
}
# Tablas hijas de una evaluación (orden de borrado)
CHILD_TABLES = ["attachments", "gaps", "legal", "documents", "matrix"]
BACKUP_TABLES = ["evaluations", "catalog", "matrix", "documents", "legal", "gaps", "attachments"]


class DuplicateError(Exception):
    """Se intentó insertar/actualizar un registro que viola una restricción de unicidad."""


class DatabaseError(Exception):
    """Error genérico y legible de la capa de datos."""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _columns(table: str) -> list[str]:
    return [c[0] for c in SCHEMA[table]]


# ---------------------------------------------------------------------------
# Lectura de configuración (variables de entorno o secretos de Streamlit)
# ---------------------------------------------------------------------------
def get_secret(name: str, default: str | None = None) -> str | None:
    """Busca ``name`` en variables de entorno y luego en st.secrets (raíz o sección [database])."""
    val = os.environ.get(name)
    if val:
        return val
    try:  # pragma: no cover - depende de Streamlit
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name])
        if name == "DATABASE_URL" and "database" in st.secrets:
            sec = st.secrets["database"]
            if "url" in sec:
                return str(sec["url"])
    except Exception:
        pass
    return default


class Database:
    def __init__(self, url: str | None = None, path: str | Path | None = None):
        self.url = url or None
        self.is_pg = bool(self.url) and self.url.startswith(("postgres://", "postgresql://"))
        self.path = Path(path) if path else DEFAULT_DB_PATH
        self._local = threading.local()
        if not self.is_pg:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    # ----------------------------------------------------------- conexión
    @property
    def backend(self) -> str:
        return "PostgreSQL" if self.is_pg else "SQLite"

    @property
    def location(self) -> str:
        if self.is_pg:
            # No se muestran credenciales: solo host/base de datos
            m = re.search(r"@([^/?]+)(?:/([^?]*))?", self.url or "")
            return f"{m.group(1)}/{m.group(2) or ''}" if m else "(PostgreSQL)"
        return str(self.path)

    def _connect(self):
        if self.is_pg:
            import psycopg2  # se importa solo si se usa PostgreSQL
            return psycopg2.connect(self.url, connect_timeout=10)
        conn = sqlite3.connect(str(self.path), timeout=30)
        return conn

    def _conn(self):
        if not self.is_pg:
            return self._connect()
        conn = getattr(self._local, "conn", None)
        if conn is None or getattr(conn, "closed", 1):
            conn = self._connect()
            self._local.conn = conn
        return conn

    @contextmanager
    def tx(self):
        """Transacción. Confirma al salir o revierte si hay excepción."""
        conn = self._conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            if not self.is_pg:
                conn.close()

    def _sql(self, sql: str) -> str:
        return sql.replace("?", "%s") if self.is_pg else sql

    def _integrity_errors(self) -> tuple:
        errs: tuple = (sqlite3.IntegrityError,)
        if self.is_pg:
            import psycopg2
            errs += (psycopg2.IntegrityError,)
        return errs

    def _run(self, conn, sql: str, params: Iterable = ()):
        cur = conn.cursor()
        try:
            cur.execute(self._sql(sql), tuple(params))
        except self._integrity_errors() as exc:
            raise DuplicateError("Ya existe un registro con los mismos datos clave.") from exc
        return cur

    @staticmethod
    def _row(cols: list[str], row: tuple) -> dict:
        out = {}
        for k, v in zip(cols, row):
            out[k] = bytes(v) if isinstance(v, memoryview) else v
        return out

    # ----------------------------------------------------------- esquema
    def _coltype(self, typ: str) -> str:
        return {"TEXT": "TEXT", "INT": "INTEGER", "REAL": "REAL",
                "BLOB": "BYTEA" if self.is_pg else "BLOB"}[typ]

    def _col_ddl(self, col: tuple) -> str:
        name, typ = col[0], col[1]
        default = col[2] if len(col) > 2 else ("" if typ == "TEXT" else 0)
        if typ == "BLOB":
            return f"{name} {self._coltype(typ)}"
        if typ == "TEXT":
            d = "'" + str(default).replace("'", "''") + "'"
        else:
            d = str(default)
        return f"{name} {self._coltype(typ)} NOT NULL DEFAULT {d}"

    def init_schema(self) -> None:
        pk = "SERIAL PRIMARY KEY" if self.is_pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
        with self.tx() as conn:
            for table, cols in SCHEMA.items():
                col_sql = ", ".join(self._col_ddl(c) for c in cols)
                uniq = ""
                if table in UNIQUE:
                    uniq = ", UNIQUE (" + ", ".join(UNIQUE[table]) + ")"
                self._run(conn, f"CREATE TABLE IF NOT EXISTS {table} (id {pk}, {col_sql}{uniq})")
                self._ensure_columns(conn, table)
            for table, cols in INDEXES.items():
                for col in cols:
                    self._run(conn, f"CREATE INDEX IF NOT EXISTS idx_{table}_{col} ON {table} ({col})")
        self.set_meta("schema_version", str(SCHEMA_VERSION))

    def _ensure_columns(self, conn, table: str) -> None:
        """Agrega columnas nuevas a tablas existentes (migración simple y segura)."""
        if self.is_pg:
            cur = self._run(conn, "SELECT column_name FROM information_schema.columns WHERE table_name = ?", (table,))
            existing = {r[0] for r in cur.fetchall()}
        else:
            existing = {r[1] for r in self._run(conn, f"PRAGMA table_info({table})").fetchall()}
        for col in SCHEMA[table]:
            if col[0] not in existing:
                self._run(conn, f"ALTER TABLE {table} ADD COLUMN {self._col_ddl(col)}")

    # ----------------------------------------------------------- consultas
    def query(self, sql: str, params: Iterable = ()) -> list[dict]:
        def go():
            with self.tx() as conn:
                cur = self._run(conn, sql, params)
                if cur.description is None:
                    return []
                cols = [d[0] for d in cur.description]
                return [self._row(cols, r) for r in cur.fetchall()]
        return self._retry(go)

    def execute(self, sql: str, params: Iterable = ()) -> None:
        def go():
            with self.tx() as conn:
                self._run(conn, sql, params)
        self._retry(go)

    def _retry(self, fn):
        """Reintenta una vez si la conexión PostgreSQL se perdió."""
        if not self.is_pg:
            return fn()
        import psycopg2
        try:
            return fn()
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            self._local.conn = None
            return fn()

    def _check_table(self, table: str) -> None:
        if table not in SCHEMA:
            raise DatabaseError(f"Tabla desconocida: {table}")

    def _clean(self, table: str, data: dict, allow_id: bool = False) -> dict:
        self._check_table(table)
        valid = set(_columns(table)) | ({"id"} if allow_id else set())
        unknown = set(data) - valid
        if unknown:
            raise DatabaseError(f"Columnas no válidas para {table}: {sorted(unknown)}")
        return dict(data)

    def insert(self, table: str, data: dict, allow_id: bool = False) -> int:
        data = self._clean(table, data, allow_id)
        cols = list(data)
        sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
        if self.is_pg:
            sql += " RETURNING id"

        def go():
            with self.tx() as conn:
                cur = self._run(conn, sql, [data[c] for c in cols])
                return cur.fetchone()[0] if self.is_pg else cur.lastrowid
        return self._retry(go)

    def insert_many(self, table: str, rows: list[dict]) -> int:
        """Inserta varias filas (mismas columnas) en una sola transacción."""
        if not rows:
            return 0
        cols = list(self._clean(table, rows[0]))
        for r in rows:
            if set(r) != set(cols):
                raise DatabaseError("Todas las filas deben tener las mismas columnas.")
        sql = self._sql(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})")
        values = [tuple(r[c] for c in cols) for r in rows]

        def go():
            with self.tx() as conn:
                cur = conn.cursor()
                try:
                    cur.executemany(sql, values)
                except self._integrity_errors() as exc:
                    raise DuplicateError("Ya existe un registro con los mismos datos clave.") from exc
            return len(rows)
        return self._retry(go)

    def update(self, table: str, row_id: int, data: dict) -> None:
        data = self._clean(table, data)
        if not data:
            return
        sets = ", ".join(f"{c} = ?" for c in data)
        self.execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*data.values(), row_id])

    def delete(self, table: str, row_id: int) -> None:
        self._check_table(table)
        self.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))

    def get(self, table: str, row_id: int) -> dict | None:
        self._check_table(table)
        rows = self.query(f"SELECT * FROM {table} WHERE id = ?", (row_id,))
        return rows[0] if rows else None

    def select(self, table: str, where: dict | None = None, order_by: str = "id") -> list[dict]:
        self._check_table(table)
        cols = set(_columns(table)) | {"id"}
        order_cols = [o.strip() for o in order_by.split(",")]
        for o in order_cols:
            if o.split()[0] not in cols:
                raise DatabaseError(f"Columna de orden no válida: {o}")
        sql = f"SELECT * FROM {table}"
        params: list = []
        if where:
            for k in where:
                if k not in cols:
                    raise DatabaseError(f"Columna de filtro no válida: {k}")
            sql += " WHERE " + " AND ".join(f"{k} = ?" for k in where)
            params = list(where.values())
        sql += f" ORDER BY {', '.join(order_cols)}"
        return self.query(sql, params)

    def count(self, table: str, where: dict | None = None) -> int:
        self._check_table(table)
        sql = f"SELECT COUNT(*) AS n FROM {table}"
        params: list = []
        if where:
            for k in where:
                if k not in set(_columns(table)) | {"id"}:
                    raise DatabaseError(f"Columna de filtro no válida: {k}")
            sql += " WHERE " + " AND ".join(f"{k} = ?" for k in where)
            params = list(where.values())
        return int(self.query(sql, params)[0]["n"])

    # ----------------------------------------------------------- metadatos
    def get_meta(self, key: str, default: str | None = None) -> str | None:
        rows = self.query("SELECT value FROM app_meta WHERE key = ?", (key,))
        return rows[0]["value"] if rows else default

    def set_meta(self, key: str, value: str) -> None:
        if self.get_meta(key) is None:
            self.insert("app_meta", {"key": key, "value": value})
        else:
            self.execute("UPDATE app_meta SET value = ? WHERE key = ?", (value, key))

    # ----------------------------------------------------------- evaluaciones
    def list_evaluations(self) -> list[dict]:
        return self.query(
            "SELECT id, nombre, norma, razon_social, fecha_evaluacion, es_demo, created_at, updated_at "
            "FROM evaluations ORDER BY id DESC")

    def get_evaluation(self, eval_id: int) -> dict | None:
        return self.get("evaluations", eval_id)

    def create_evaluation(self, data: dict) -> int:
        row = {c[0]: (c[2] if len(c) > 2 else ("" if c[1] == "TEXT" else 0)) for c in SCHEMA["evaluations"]}
        row.update(data)
        row["created_at"] = row["updated_at"] = now_iso()
        return self.insert("evaluations", row)

    def update_evaluation(self, eval_id: int, data: dict) -> None:
        data = dict(data)
        data["updated_at"] = now_iso()
        self.update("evaluations", eval_id, data)

    def delete_evaluation(self, eval_id: int) -> None:
        with self.tx() as conn:
            for t in CHILD_TABLES:
                self._run(conn, f"DELETE FROM {t} WHERE evaluation_id = ?", (eval_id,))
            self._run(conn, "DELETE FROM evaluations WHERE id = ?", (eval_id,))

    # ----------------------------------------------------------- adjuntos
    def add_attachment(self, evaluation_id: int, owner_type: str, owner_id: int,
                       filename: str, mimetype: str, data: bytes) -> int:
        return self.insert("attachments", {
            "evaluation_id": evaluation_id, "owner_type": owner_type, "owner_id": owner_id,
            "filename": filename, "mimetype": mimetype or "application/octet-stream",
            "size": len(data), "data": data, "uploaded_at": now_iso()})

    def list_attachments(self, evaluation_id: int | None = None, owner_type: str | None = None,
                         owner_id: int | None = None) -> list[dict]:
        """Metadatos de adjuntos (sin el contenido binario)."""
        sql = ("SELECT id, evaluation_id, owner_type, owner_id, filename, mimetype, size, uploaded_at "
               "FROM attachments WHERE 1 = 1")
        params: list = []
        for col, val in (("evaluation_id", evaluation_id), ("owner_type", owner_type), ("owner_id", owner_id)):
            if val is not None:
                sql += f" AND {col} = ?"
                params.append(val)
        return self.query(sql + " ORDER BY id", params)

    def get_attachment(self, att_id: int) -> dict | None:
        return self.get("attachments", att_id)

    def delete_with_attachments(self, table: str, row_id: int, owner_type: str) -> None:
        """Elimina un registro y los adjuntos que le pertenecen."""
        self._check_table(table)
        with self.tx() as conn:
            self._run(conn, "DELETE FROM attachments WHERE owner_type = ? AND owner_id = ?", (owner_type, row_id))
            self._run(conn, f"DELETE FROM {table} WHERE id = ?", (row_id,))

    # ----------------------------------------------------------- copia de seguridad
    def export_backup(self) -> bytes:
        """ZIP con manifest.json, data.json y los adjuntos como archivos binarios."""
        data: dict[str, list[dict]] = {}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for t in BACKUP_TABLES:
                rows = self.query(f"SELECT * FROM {t} ORDER BY id")
                if t == "attachments":
                    for r in rows:
                        blob = r.pop("data") or b""
                        z.writestr(f"attachments/{r['id']}.bin", blob)
                data[t] = rows
            manifest = {
                "app": "iso14001-compliance", "app_version": C.APP_VERSION,
                "schema_version": SCHEMA_VERSION, "created_at": now_iso(), "backend": self.backend,
                "counts": {t: len(v) for t, v in data.items()},
            }
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            z.writestr("data.json", json.dumps(data, ensure_ascii=False))
        return buf.getvalue()

    def restore_backup(self, payload: bytes, mode: str = "append") -> dict:
        """Restaura una copia de seguridad.

        mode="replace": borra TODO y restaura con los mismos identificadores.
        mode="append" : agrega las evaluaciones de la copia como evaluaciones nuevas (no toca lo existente).
        """
        if mode not in ("replace", "append"):
            raise DatabaseError("Modo de restauración no válido.")
        if len(payload) > 200 * 1024 * 1024:
            raise DatabaseError("El archivo de respaldo es demasiado grande.")
        try:
            z = zipfile.ZipFile(io.BytesIO(payload))
            manifest = json.loads(z.read("manifest.json"))
            data = json.loads(z.read("data.json"))
        except Exception as exc:
            raise DatabaseError("El archivo no es una copia de seguridad válida de este sistema.") from exc
        if manifest.get("app") != "iso14001-compliance":
            raise DatabaseError("El archivo no corresponde a este sistema.")
        if int(manifest.get("schema_version", 0)) > SCHEMA_VERSION:
            raise DatabaseError("La copia fue creada con una versión más reciente del sistema.")

        def clean_rows(table: str) -> list[dict]:
            cols = set(_columns(table)) | {"id"}
            return [{k: v for k, v in r.items() if k in cols} for r in data.get(table, [])]

        def blob_of(att_id: int) -> bytes:
            try:
                return z.read(f"attachments/{att_id}.bin")
            except KeyError:
                return b""

        summary = {t: 0 for t in BACKUP_TABLES}
        with self.tx() as conn:
            def ins(table: str, row: dict) -> int:
                cols = list(row)
                sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
                if self.is_pg:
                    sql += " RETURNING id"
                cur = self._run(conn, sql, [row[c] for c in cols])
                return cur.fetchone()[0] if self.is_pg else cur.lastrowid

            if mode == "replace":
                for t in CHILD_TABLES + ["evaluations", "catalog"]:
                    self._run(conn, f"DELETE FROM {t}")
                for t in BACKUP_TABLES:
                    for r in clean_rows(t):
                        if t == "attachments":
                            r["data"] = blob_of(r["id"])
                        ins(t, r)
                        summary[t] += 1
                if self.is_pg:
                    for t in BACKUP_TABLES:
                        self._run(conn, f"SELECT setval(pg_get_serial_sequence('{t}','id'), "
                                        f"COALESCE((SELECT MAX(id) FROM {t}), 1))")
            else:
                eval_map: dict[int, int] = {}
                owner_maps: dict[str, dict[int, int]] = {"matrix": {}, "documents": {}, "legal": {}, "gaps": {}}
                owner_type = {"matrix": "matrix", "documents": "document", "legal": "legal", "gaps": "gap"}
                for r in clean_rows("evaluations"):
                    old = r.pop("id")
                    r["nombre"] = f"{r.get('nombre', '')} (restaurada)"
                    eval_map[old] = ins("evaluations", r)
                    summary["evaluations"] += 1
                for t in ("matrix", "documents", "legal", "gaps"):
                    for r in clean_rows(t):
                        old = r.pop("id")
                        if r["evaluation_id"] not in eval_map:
                            continue
                        r["evaluation_id"] = eval_map[r["evaluation_id"]]
                        owner_maps[t][old] = ins(t, r)
                        summary[t] += 1
                rev = {v: k for k, v in owner_type.items()}
                for r in clean_rows("attachments"):
                    old = r.pop("id")
                    t = rev.get(r["owner_type"])
                    if r["evaluation_id"] not in eval_map or t is None or r["owner_id"] not in owner_maps[t]:
                        continue
                    r["evaluation_id"] = eval_map[r["evaluation_id"]]
                    r["owner_id"] = owner_maps[t][r["owner_id"]]
                    r["data"] = blob_of(old)
                    ins("attachments", r)
                    summary["attachments"] += 1
        return summary


# ---------------------------------------------------------------------------
# Singleton de base de datos
# ---------------------------------------------------------------------------
_DB: Database | None = None
_DB_LOCK = threading.Lock()


def get_db() -> Database:
    global _DB
    if _DB is None:
        with _DB_LOCK:
            if _DB is None:
                url = get_secret("DATABASE_URL")
                path = get_secret("ISO14001_DB_PATH")
                _DB = Database(url=url, path=path)
    return _DB


def reset_db_singleton() -> None:
    """Solo para pruebas."""
    global _DB
    _DB = None
