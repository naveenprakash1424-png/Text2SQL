"""Turns the structured table dicts into plain text for embeddings and prompts.

Extraction (adapters) and formatting (this file) are kept separate, so the same
structured data can be formatted differently later without touching the adapters.
"""


def format_table_schema(table):
    """Format one table dict as prompt-ready text."""
    lines = [f"Table: {table['table_name']}", "Columns:"]
    for column in table["columns"]:
        notes = []
        if column["primary_key"]:
            notes.append("primary key")
        if not column["nullable"] and not column["primary_key"]:
            notes.append("not null")
        suffix = f" ({', '.join(notes)})" if notes else ""
        lines.append(f"  - {column['name']}: {column['type']}{suffix}")

    if table["foreign_keys"]:
        lines.append("Foreign keys:")
        for fk in table["foreign_keys"]:
            local = ", ".join(fk["columns"])
            remote = ", ".join(fk["references_columns"])
            lines.append(f"  - {local} -> {fk['references_table']}({remote})")
    return "\n".join(lines)


def format_all_schemas(tables):
    """Format a list of table dicts into {table_name: text}, the shape embeddings.py expects."""
    return {table["table_name"]: format_table_schema(table) for table in tables}
