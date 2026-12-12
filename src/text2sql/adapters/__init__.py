"""Adapter factory: picks the right adapter from the connection URL."""
from urllib.parse import urlparse

from ..exceptions import ConfigurationError, UnsupportedDatabaseError
from .base import BaseAdapter
from .mysql import MySQLAdapter
from .postgres import PostgresAdapter
from .sqlite import SQLiteAdapter

_ADAPTERS = {
    "sqlite": SQLiteAdapter,
    "postgresql": PostgresAdapter,
    "postgres": PostgresAdapter,
    "mysql": MySQLAdapter,
}


def create_adapter(url, **options):
    """Build the adapter matching the URL scheme.

    Examples of URLs:
        sqlite:///company.db
        postgresql://user:password@localhost:5432/mydb
        mysql://user:password@localhost:3306/mydb
    """
    if not url or "://" not in url:
        raise ConfigurationError(
            "Invalid database URL. Expected something like 'sqlite:///company.db'."
        )
    # "postgresql+psycopg2" -> "postgresql"
    scheme = urlparse(url).scheme.split("+")[0].lower()
    adapter_class = _ADAPTERS.get(scheme)
    if adapter_class is None:
        raise UnsupportedDatabaseError(
            f"Database type '{scheme}' is not supported.",
            {"supported": sorted(_ADAPTERS)},
        )
    return adapter_class(url, **options)


__all__ = ["BaseAdapter", "SQLiteAdapter", "PostgresAdapter", "MySQLAdapter", "create_adapter"]
