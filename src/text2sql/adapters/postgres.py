"""PostgreSQL adapter. Reads the schema from information_schema / pg_catalog."""
from ..exceptions import ConfigurationError, MissingDriverError
from .base import BaseAdapter


class PostgresAdapter(BaseAdapter):
    dialect = "PostgreSQL"
    sqlglot_dialect = "postgres"

    def __init__(self, url, **options):
        super().__init__(url, **options)
        self.schema = self.schema or "public"

    def _open_connection(self):
        try:
            import psycopg2
        except ImportError as exc:
            raise MissingDriverError(
                "PostgreSQL support needs the 'psycopg2-binary' package. "
                "Install it with: pip install psycopg2-binary",
                {"dialect": self.dialect, "package": "psycopg2-binary"},
            ) from exc

        url = self._parsed_url
        database = url.path.lstrip("/")
        if not database:
            raise ConfigurationError("The PostgreSQL URL must include a database name.")

        from urllib.parse import unquote

        conn = psycopg2.connect(
            host=url.hostname or "localhost",
            port=url.port or 5432,
            user=unquote(url.username) if url.username else None,
            password=unquote(url.password) if url.password else None,
            dbname=database,
            connect_timeout=10,
        )
        # Read-only session: the database itself refuses any write.
        conn.set_session(readonly=True, autocommit=True)
        return conn

    def _fetch_table_names(self):
        rows = self._query(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY table_name",
            (self.schema,),
        )
        return [row[0] for row in rows]

    def _fetch_columns(self, table_name):
        rows = self._query(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            (self.schema, table_name),
        )
        return [(name, col_type, nullable == "YES") for name, col_type, nullable in rows]

    def _fetch_primary_key(self, table_name):
        rows = self._query(
            "SELECT kcu.column_name "
            "FROM information_schema.table_constraints tc "
            "JOIN information_schema.key_column_usage kcu "
            "  ON tc.constraint_name = kcu.constraint_name "
            " AND tc.table_schema = kcu.table_schema "
            "WHERE tc.constraint_type = 'PRIMARY KEY' "
            "  AND tc.table_schema = %s AND tc.table_name = %s "
            "ORDER BY kcu.ordinal_position",
            (self.schema, table_name),
        )
        return [row[0] for row in rows]

    def _fetch_foreign_key_rows(self, table_name):
        # pg_catalog is used here because information_schema cannot reliably
        # pair up the columns of composite foreign keys.
        return self._query(
            "SELECT con.conname, att.attname, ref_cls.relname, ref_att.attname "
            "FROM pg_constraint con "
            "JOIN pg_class cls ON cls.oid = con.conrelid "
            "JOIN pg_namespace ns ON ns.oid = cls.relnamespace "
            "JOIN pg_class ref_cls ON ref_cls.oid = con.confrelid "
            "CROSS JOIN LATERAL unnest(con.conkey, con.confkey) "
            "     WITH ORDINALITY AS u(attnum, ref_attnum, ord) "
            "JOIN pg_attribute att "
            "  ON att.attrelid = con.conrelid AND att.attnum = u.attnum "
            "JOIN pg_attribute ref_att "
            "  ON ref_att.attrelid = con.confrelid AND ref_att.attnum = u.ref_attnum "
            "WHERE con.contype = 'f' AND ns.nspname = %s AND cls.relname = %s "
            "ORDER BY con.conname, u.ord",
            (self.schema, table_name),
        )
