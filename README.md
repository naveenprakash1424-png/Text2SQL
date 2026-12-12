# Text2SQL SDK

Text2SQL SDK is a Python library that turns database questions into SQL, checks the generated SQL, and can execute it against a supported database.

It works with an OpenAI-compatible **local LLM server**. “OpenAI-compatible” describes the HTTP request format; the SDK does not send requests to OpenAI unless you configure an OpenAI URL yourself. An API key is optional.

## What it does

For `ask(question)`, the SDK:

1. Connects to the configured database and reads its table and column definitions.
2. Selects schema information to include in the prompt.
3. Sends the question and schema to the configured LLM.
4. Extracts one SQL query and checks it with SQLGlot.
5. Asks the database to validate the query with `EXPLAIN`.
6. Executes the query and returns its columns and rows.

`generate_sql(question)` stops after SQL generation and does not execute the query.

## Requirements

- Python 3.9 or newer.
- A database file or server that already exists and contains tables.
- A running LLM server implementing the OpenAI-compatible chat-completions endpoint, normally `/v1/chat/completions`.

The SDK does not create your database, start your LLM server, or act as a general-purpose chatbot. Ask questions that can be answered from your database schema.

## Install

Install the SDK from a local checkout:

```powershell
python -m pip install .
```

Core dependencies include `requests` and `sqlglot`. Database drivers and vector-retrieval packages are optional:

```powershell
python -m pip install ".[postgres]"
python -m pip install ".[mysql]"
python -m pip install ".[retrieval]"
```

You can combine extras, for example `python -m pip install ".[postgres,retrieval]"`. To install all optional dependencies, use `python -m pip install ".[all]"`.

After the package is published to PyPI, it can be installed with `python -m pip install text2sql-sdk`.

## Configure a local LLM

Start your local inference server and confirm it accepts chat-completions requests at its API endpoint. With the default `llm_url`, the SDK sends requests to:

```text
http://localhost:8080/v1/chat/completions
```

Pass the server's base URL (not the full endpoint path) as `llm_url`. Set `model` to the model identifier expected by your server. Leave `api_key` unset when your local server does not require authentication.

The SQL-generating model and the embedding model are separate:

- Your local LLM writes SQL.
- `all-MiniLM-L6-v2` embeds schema descriptions for vector retrieval. It is not the SQL-generating model.

## Create a sample SQLite database

The SDK opens SQLite databases in read-only mode. Create the database and its tables before using the SDK. Save this as `create_db.py`, then run `python create_db.py`:

```python
import sqlite3

with sqlite3.connect("company.db") as connection:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL
        )
    """)
    connection.executemany(
        "INSERT INTO customers (name) VALUES (?)",
        [("Ada Lovelace",), ("Grace Hopper",), ("Alan Turing",)],
    )
```

The database path is relative to the directory where you run Python. The SDK will raise an error if the database file is missing or contains no visible tables.

## Quickstart

Make sure your local LLM server is running and `company.db` has been created as shown above:

```python
from text2sql import TextToSQL, TextToSQLError

try:
    with TextToSQL(
        "sqlite:///company.db",
        llm_url="http://localhost:8080/v1",
        model="your-local-model-id",
        persist_dir="./chroma_store",
    ) as sdk:
        result = sdk.ask("Print all customer names only")
        print("SQL:", result["sql"])
        print("Rows:", result["rows"])
except TextToSQLError as exc:
    print(exc.to_json(indent=2))
```

The SDK may generate SQL such as `SELECT name FROM customers`. The actual SQL depends on the model and the schema it receives.

## Public API

### `generate_sql(question)`

Generates SQL without running it. Returns a dictionary containing:

- `question`: the cleaned question.
- `sql`: the extracted SQL statement.
- `tables`: tables supplied to the model, with the retrieval reason and distance.

Review generated SQL before executing it yourself.

### `ask(question)`

Generates, validates, and executes the SQL. The returned dictionary includes the `generate_sql` fields plus:

- `columns`: result column names.
- `rows`: result rows.
- `row_count`: number of rows returned.
- `truncated`: whether more than the configured maximum number of rows were available.

### `refresh_schema()`

Re-reads the database schema. Call this after changing tables or columns.

### `close()` and context management

Use `close()` when finished, or use `with TextToSQL(...) as sdk:` so the database connection is closed automatically.

## Configuration options

`TextToSQL` accepts these commonly used options:

| Option | Purpose |
| --- | --- |
| `database_url` | Database connection URL; required. |
| `llm_url` | Local or remote OpenAI-compatible server base URL. Defaults to `http://localhost:8080/v1`. |
| `model` | Model identifier sent to the LLM server. |
| `api_key` | Optional bearer token for servers that require authentication. |
| `schema` | Database schema/namespace where supported; PostgreSQL defaults to `public`. |
| `include_tables` / `exclude_tables` | Limit which tables are exposed to the model. |
| `persist_dir` | Local ChromaDB storage path; defaults to `~/.cache/text2sql`. |
| `top_k` | Number of similar tables to retrieve in vector mode. |
| `full_schema_threshold` | Table-count threshold for using the full schema; defaults to 8. |
| `max_rows` | Maximum number of result rows returned; defaults to 1000. |
| `timeout` | Accepted query-timeout setting; see the current limitation below. |
| `system_prompt` | Optional replacement system prompt. |
| `llm` | Optional custom object implementing `complete(messages) -> str`. |

Database URLs:

```text
sqlite:///company.db
postgresql://user:password@localhost:5432/database
mysql://user:password@localhost:3306/database
```

For production, avoid putting database passwords directly in source code. Load credentials from a secret manager or environment variables.

## Schema retrieval (RAG)

For databases with at most `full_schema_threshold` tables, the SDK sends the full schema and does not load ChromaDB or the embedding model. Larger schemas use ChromaDB vector search and add tables connected through foreign keys.

Vector retrieval requires the `retrieval` extra. The default embedding model is `all-MiniLM-L6-v2`; Sentence Transformers loads it from its local cache when available and may need to download it otherwise. ChromaDB data is stored locally in `persist_dir`. Do not commit that directory.

## Supported databases

| Database | URL scheme | Driver |
| --- | --- | --- |
| SQLite | `sqlite` | Python standard library |
| PostgreSQL | `postgresql` or `postgres` | `psycopg2-binary` optional extra |
| MySQL | `mysql` | `PyMySQL` optional extra |

SQLite is the only adapter exercised against a real local database in this project. PostgreSQL and MySQL adapters are implemented but have not yet been verified against live database servers.

## Errors

SDK exceptions inherit from `TextToSQLError`. Catch that base class to handle SDK errors uniformly:

```python
from text2sql import TextToSQL, TextToSQLError

try:
    with TextToSQL("sqlite:///company.db") as sdk:
        result = sdk.ask("How many customers are there?")
except TextToSQLError as exc:
    print(exc.to_dict())
```

Exceptions provide `to_dict()` and `to_json()` methods. Specific exceptions include `InvalidQuestionError`, `LLMConnectionError`, `SQLGenerationError`, `SQLValidationError`, `DatabaseConnectionError`, and `ExecutionError`.

## Safety and limitations

- Generated SQL is untrusted. `ask()` parses it, permits a read-only query shape, checks it with the database's `EXPLAIN`, and then executes it.
- SQLite is opened read-only; PostgreSQL and MySQL adapters request read-only transactions. These checks are not a replacement for a database account with least-privilege read-only permissions.
- `max_rows` limits rows returned to Python, but does not limit how much work the database performs.
- **Query timeouts are not enforced by the current adapters.** The `timeout` option is accepted, but long-running query protection still needs database-specific implementation.
- SQL validation cannot determine whether a syntactically valid query answers the user's intent correctly. Review results for important use cases.
- Standalone greetings are rejected. This SDK does not provide a separate conversational chat mode.
- Do not send sensitive schema names or questions to an LLM server unless you are authorized to do so. Keep API keys, passwords, database files, and ChromaDB data out of source control.

## Project layout

```text
src/text2sql/
├── adapters/       # SQLite, PostgreSQL, and MySQL schema/query adapters
├── llm/            # OpenAI-compatible client, prompts, and SQL extraction
├── retrieval/      # Full-schema and ChromaDB-backed table retrieval
├── validation/     # SQLGlot read-only query checks
├── engine.py       # TextToSQL public workflow
├── exceptions.py   # Structured SDK exceptions
└── formatter.py    # Schema-to-prompt formatting
```

## Build distributions

From the project root:

```powershell
python -m pip install --upgrade build twine
python -m build
Get-ChildItem .\dist -File | ForEach-Object {
    python -m twine check $_.FullName
}
```

This creates a wheel and source archive under `dist/`. Uploading to PyPI is a separate step and requires a PyPI account and API token.

## License

This project is distributed under the MIT License. See [LICENSE](./LICENSE).
