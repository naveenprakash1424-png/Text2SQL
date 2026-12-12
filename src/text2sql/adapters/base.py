"""Base class shared by every database adapter.

The base class owns everything that is the SAME for all databases:
connection lifecycle, table filtering, error wrapping, and building the final
JSON-style structure. Each subclass only supplies the database-specific SQL.
"""
import datetime
from abc import ABC, abstractmethod
from decimal import Decimal
from urllib.parse import urlparse

from ..exceptions import (
    DatabaseConnectionError,
    ExecutionError,
    SchemaError,
    SQLValidationError,
    TableNotFoundError,
    TextToSQLError,
)


def _to_jsonable(value):
    """Convert database values (Decimal, dates, bytes...) into JSON-safe values."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return str(value)


class BaseAdapter(ABC):
    dialect = "generic"        # name shown to the LLM, e.g. "SQLite"
    sqlglot_dialect = None     # name the SQL parser uses, e.g. "sqlite"

    def __init__(self, url, *, schema=None, include_tables=None, exclude_tables=None):
        """
        url            -- connection URL, e.g. "postgresql://user:pass@host/db"
        schema         -- namespace to read (used by PostgreSQL; ignored elsewhere)
        include_tables -- if given, ONLY these tables are visible to the SDK
        exclude_tables -- these tables are hidden from the SDK
        """
        self._parsed_url = urlparse(url)
        self.schema = schema
        self.include_tables = set(include_tables) if include_tables else None
        self.exclude_tables = set(exclude_tables) if exclude_tables else set()
        self._conn = None

    def __repr__(self):
        # Never print the URL: it can contain a password.
        return f"<{type(self).__name__} dialect={self.dialect!r} connected={self._conn is not None}>"

    # ---------------- connection lifecycle ----------------
    @abstractmethod
    def _open_connection(self):
        """Open and return a DB-API connection (read-only where possible)."""

    def connect(self):
        if self._conn is None:
            try:
                self._conn = self._open_connection()
            except TextToSQLError:
                raise
            except Exception as exc:
                raise DatabaseConnectionError(
                    f"Could not connect to the {self.dialect} database: {exc}",
                    {"dialect": self.dialect},
                ) from exc
        return self._conn

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    # ---------------- database-specific pieces (subclasses write these) ----------------
    @abstractmethod
    def _fetch_table_names(self):
        """Return a list of table names."""

    @abstractmethod
    def _fetch_columns(self, table_name):
        """Return [(column_name, column_type, is_nullable_bool), ...] in table order."""

    @abstractmethod
    def _fetch_primary_key(self, table_name):
        """Return the primary key column names, in key order."""

    @abstractmethod
    def _fetch_foreign_key_rows(self, table_name):
        """Return [(constraint_id, column, referenced_table, referenced_column), ...]
        ordered by constraint, then by column position within the constraint."""

    # ---------------- helper for subclasses ----------------
    def _query(self, sql, params=()):
        conn = self.connect()
        try:
            cursor = conn.cursor()
            try:
                cursor.execute(sql, params)
                return cursor.fetchall()
            finally:
                cursor.close()
        except Exception as exc:
            raise SchemaError(
                f"Failed to read the {self.dialect} schema: {exc}",
                {"dialect": self.dialect},
            ) from exc

    # ---------------- public API (same for every database) ----------------
    def list_tables(self):
        names = self._fetch_table_names()
        if self.include_tables is not None:
            names = [n for n in names if n in self.include_tables]
        return [n for n in names if n not in self.exclude_tables]

    def get_table_schema(self, table_name):
        """Return one table as a JSON-serializable dict."""
        available = self.list_tables()
        if table_name not in available:
            raise TableNotFoundError(
                f"Table '{table_name}' was not found (or is excluded).",
                {"table_name": table_name, "available_tables": available},
            )

        primary_key = self._fetch_primary_key(table_name)
        columns = [
            {
                "name": name,
                "type": col_type,
                "nullable": nullable and name not in primary_key,
                "primary_key": name in primary_key,
            }
            for name, col_type, nullable in self._fetch_columns(table_name)
        ]
        return {
            "table_name": table_name,
            "columns": columns,
            "primary_key": primary_key,
            "foreign_keys": self._group_foreign_keys(self._fetch_foreign_key_rows(table_name)),
        }

    def get_all_table_schemas(self):
        """Return every visible table as a list of JSON-serializable dicts."""
        return [self.get_table_schema(name) for name in self.list_tables()]

    @staticmethod
    def _group_foreign_keys(rows):
        """Merge per-column rows into one entry per constraint (handles composite keys)."""
        grouped = {}
        for constraint_id, column, ref_table, ref_column in rows:
            fk = grouped.setdefault(
                constraint_id,
                {"columns": [], "references_table": ref_table, "references_columns": []},
            )
            fk["columns"].append(column)
            fk["references_columns"].append(ref_column)
        return list(grouped.values())

    # ---------------- identity (used to name the vector index) ----------------
    def identity(self):
        """A string that identifies this database WITHOUT credentials."""
        u = self._parsed_url
        return "|".join([
            u.scheme.split("+")[0], u.hostname or "", str(u.port or ""), u.path, self.schema or ""
        ])

    # ---------------- validation against the real database ----------------
    def explain(self, sql):
        """Ask the database to plan the query (without running it).
        Catches syntax errors and unknown tables/columns."""
        conn = self.connect()
        cursor = conn.cursor()
        try:
            cursor.execute(f"EXPLAIN {sql}")
            cursor.fetchall()
        except Exception as exc:
            raise SQLValidationError(
                f"The {self.dialect} database rejected the query: {exc}",
                {"dialect": self.dialect},
            ) from exc
        finally:
            cursor.close()

    # ---------------- execution ----------------
    def _set_timeout(self, seconds):
        """Subclasses override this to enforce a per-query time limit."""

    def _clear_timeout(self):
        """Subclasses override this to remove the time limit."""

    def execute(self, sql, max_rows=1000, timeout=30):
        """Run a validated SELECT and return a JSON-serializable dict."""
        conn = self.connect()
        cursor = conn.cursor()
        try:
            self._set_timeout(timeout)
            cursor.execute(sql)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchmany(max_rows + 1)  # one extra row tells us if we truncated
        except Exception as exc:
            text = str(exc).lower()
            if any(k in text for k in ("interrupted", "statement timeout", "execution time exceeded")):
                raise ExecutionError(
                    f"The query exceeded the time limit of {timeout} seconds.",
                    {"dialect": self.dialect, "timeout_seconds": timeout},
                ) from exc
            raise ExecutionError(
                f"The {self.dialect} database failed to run the query: {exc}",
                {"dialect": self.dialect},
            ) from exc
        finally:
            try:
                self._clear_timeout()
            finally:
                cursor.close()

        truncated = len(rows) > max_rows
        rows = rows[:max_rows]
        return {
            "columns": columns,
            "rows": [[_to_jsonable(v) for v in row] for row in rows],
            "row_count": len(rows),
            "truncated": truncated,
        }
