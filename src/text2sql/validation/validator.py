"""Safety validation of generated SQL, using a real SQL parser (sqlglot).

A parser understands the structure of the query, so unlike a keyword search it
is not fooled by string values like  WHERE status = 'update'  and it can look
inside CTEs and sub-queries for hidden write statements.

This is the FIRST layer. The SECOND is the database itself (adapter.explain),
and the THIRD is the read-only connection.
"""
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from ..exceptions import SQLValidationError


def _node_types(names):
    """Resolve class names that may not exist in every sqlglot version."""
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))


_ALLOWED_ROOT = _node_types(["Select", "Union", "Intersect", "Except", "SetOperation", "Subquery"])

_FORBIDDEN_NODES = _node_types([
    "Insert", "Update", "Delete", "Merge", "Drop", "Create", "Alter", "AlterTable",
    "TruncateTable", "Command", "Pragma", "Attach", "Detach", "Copy", "Into",
    "Use", "Set", "Transaction", "Commit", "Rollback", "LoadData", "Lock",
])

# Functions that read files, load code, or deliberately stall the server.
_FORBIDDEN_FUNCTIONS = {
    "pg_sleep", "sleep", "benchmark", "load_extension", "load_file",
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "lo_import", "lo_export",
    "dblink", "dblink_exec", "readfile", "writefile", "sys_exec", "sys_eval",
}


def validate_sql_safety(sql, dialect):
    """Raise SQLValidationError unless `sql` is one read-only SELECT statement."""
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except SqlglotError as exc:
        raise SQLValidationError(f"The SQL could not be parsed: {exc}", {"sql": sql}) from exc

    if len(statements) != 1:
        raise SQLValidationError("Exactly one SQL statement is allowed.", {"sql": sql})

    tree = statements[0]
    if not isinstance(tree, _ALLOWED_ROOT):
        raise SQLValidationError("Only SELECT queries are allowed.", {"sql": sql})

    for node in tree.find_all(exp.Expression):
        if isinstance(node, _FORBIDDEN_NODES):
            raise SQLValidationError(
                f"Forbidden operation in query: {type(node).__name__.upper()}.", {"sql": sql}
            )
        if isinstance(node, exp.Func):
            name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            if name.lower() in _FORBIDDEN_FUNCTIONS:
                raise SQLValidationError(f"Forbidden function in query: {name}.", {"sql": sql})
