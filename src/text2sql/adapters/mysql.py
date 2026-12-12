"""MySQL adapter. Reads the schema from information_schema."""
from urllib.parse import unquote

from ..exceptions import ConfigurationError, MissingDriverError
from .base import BaseAdapter


class MySQLAdapter(BaseAdapter):
    dialect = "MySQL"
    sqlglot_dialect = "mysql"

    def _database_name(self):
        database = self._parsed_url.path.lstrip("/")
        if not database:
            raise ConfigurationError("The MySQL URL must include a database name.")
        return database

    def _open_connection(self):
        try:
            import pymysql
        except ImportError as exc:
            raise MissingDriverError(
                "MySQL support needs the 'pymysql' package. "
                "Install it with: pip install pymysql",
                {"dialect": self.dialect, "package": "pymysql"},
            ) from exc

        url = self._parsed_url
        conn = pymysql.connect(
            host=url.hostname or "localhost",
            port=url.port or 3306,
            user=unquote(url.username) if url.username else None,
            password=unquote(url.password) if url.password else "",
            database=self._database_name(),
            connect_timeout=10,
        )
        with conn.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")  # refuse writes
        return conn

    def _fetch_table_names(self):
        rows = self._query(
            "SELECT TABLE_NAME FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_NAME",
            (self._database_name(),),
        )
        return [row[0] for row in rows]

    def _fetch_columns(self, table_name):
        rows = self._query(
            "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s ORDER BY ORDINAL_POSITION",
            (self._database_name(), table_name),
        )
        return [(name, col_type, nullable == "YES") for name, col_type, nullable in rows]

    def _fetch_primary_key(self, table_name):
        rows = self._query(
            "SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND CONSTRAINT_NAME = 'PRIMARY' "
            "ORDER BY ORDINAL_POSITION",
            (self._database_name(), table_name),
        )
        return [row[0] for row in rows]

    def _fetch_foreign_key_rows(self, table_name):
        return self._query(
            "SELECT CONSTRAINT_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME "
            "FROM information_schema.KEY_COLUMN_USAGE "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND REFERENCED_TABLE_NAME IS NOT NULL "
            "ORDER BY CONSTRAINT_NAME, ORDINAL_POSITION",
            (self._database_name(), table_name),
        )
