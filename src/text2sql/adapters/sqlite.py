"""SQLite adapter. Reads the schema with SQLite's pragma functions."""
import sqlite3
from pathlib import Path
from urllib.parse import unquote

from ..exceptions import DatabaseConnectionError
from .base import BaseAdapter


class SQLiteAdapter(BaseAdapter):
    dialect = "SQLite"
    sqlglot_dialect = "sqlite"

    def _database_path(self):
        # sqlite:///company.db       -> company.db        (relative)
        # sqlite:////home/me/x.db    -> /home/me/x.db     (absolute, Linux/macOS)
        # sqlite:///C:/data/x.db     -> C:/data/x.db      (absolute, Windows)
        return unquote(self._parsed_url.path[1:])

    def _open_connection(self):
        path = Path(self._database_path())
        if not path.is_file():
            raise DatabaseConnectionError(
                f"SQLite database file not found: {path}", {"dialect": self.dialect}
            )
        # mode=ro opens the file read-only, so the SDK can never modify the data.
        return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)

    def _fetch_table_names(self):
        rows = self._query(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [row[0] for row in rows]

    def _fetch_columns(self, table_name):
        rows = self._query(
            'SELECT name, type, "notnull" FROM pragma_table_info(?) ORDER BY cid',
            (table_name,),
        )
        return [(name, col_type, not notnull) for name, col_type, notnull in rows]

    def _fetch_primary_key(self, table_name):
        rows = self._query(
            "SELECT name FROM pragma_table_info(?) WHERE pk > 0 ORDER BY pk",
            (table_name,),
        )
        return [row[0] for row in rows]

    def _fetch_foreign_key_rows(self, table_name):
        rows = self._query(
            'SELECT id, "from", "table", "to" FROM pragma_foreign_key_list(?) ORDER BY id, seq',
            (table_name,),
        )
        result = []
        for constraint_id, column, ref_table, ref_column in rows:
            # "to" is NULL when the FK references the other table's primary key implicitly.
            if ref_column is None:
                ref_pk = self._fetch_primary_key(ref_table)
                position = len([r for r in result if r[0] == constraint_id])
                ref_column = ref_pk[position] if position < len(ref_pk) else None
            result.append((constraint_id, column, ref_table, ref_column))
        return result
