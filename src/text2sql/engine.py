"""The public entry point: the TextToSQL class."""
import hashlib
import logging

from .adapters import create_adapter
from .exceptions import (
    ExecutionError,
    InvalidQuestionError,
    SchemaError,
    SQLValidationError,
)
from .llm import OpenAICompatibleLLM, build_messages, extract_sql
from .retrieval import SchemaRetriever
from .validation import validate_sql_safety

logger = logging.getLogger("text2sql")

_NON_DATABASE_GREETINGS = {
    "good afternoon",
    "good evening",
    "good morning",
    "hello",
    "hello there",
    "hey",
    "hey there",
    "hi",
    "hi there",
}


class TextToSQL:
    def __init__(
        self,
        database_url, llm_url="http://localhost:8080/v1",
        model=None,
        api_key=None,
        llm=None,
        system_prompt=None,
        # --- database / schema ---
        schema=None,
        include_tables=None,
        exclude_tables=None,
        persist_dir=None,
        embedder=None,
        top_k=3,
        full_schema_threshold=8,
        # --- execution limits ---
        max_rows=1000,
        timeout=30,
    ):
        """
        database_url -- e.g. "sqlite:///company.db" or "postgresql://user:pw@host/db"
        llm          -- optional custom provider: any object with complete(messages) -> str
        Nothing is connected or loaded until the first question is asked.
        """
        self.adapter = create_adapter(
            database_url,
            schema=schema,
            include_tables=include_tables,
            exclude_tables=exclude_tables,
        )
        self.llm = llm or OpenAICompatibleLLM(llm_url, model=model, api_key=api_key)
        self.system_prompt = system_prompt
        self.max_rows = max_rows
        self.timeout = timeout

        identity_hash = hashlib.sha256(self.adapter.identity().encode("utf-8")).hexdigest()[:16]
        self.retriever = SchemaRetriever(
            collection_name=f"schema_{identity_hash}",  # one index per database
            persist_dir=persist_dir,
            embedder=embedder,
            top_k=top_k,
            full_schema_threshold=full_schema_threshold,
        )
        self._ready = False

    # ---------------- setup ----------------
    def _ensure_ready(self):
        if self._ready:
            return
        tables = self.adapter.get_all_table_schemas()
        if not tables:
            raise SchemaError("No tables were found in the database (check your table filters).")
        info = self.retriever.ensure_index(tables)
        logger.debug("Schema ready: %s", info)
        self._ready = True

    def refresh_schema(self):
        """Re-read the database structure (call after the schema changes)."""
        self._ready = False
        self._ensure_ready()

    @staticmethod
    def _clean_question(question):
        if not isinstance(question, str) or not question.strip():
            raise InvalidQuestionError("Please provide a non-empty question.")
        cleaned = question.strip()
        if cleaned.casefold().strip(" \t.,!?") in _NON_DATABASE_GREETINGS:
            raise InvalidQuestionError(
                "Please ask a question that can be answered using the database."
            )
        return cleaned

    # ---------------- public API ----------------
    def generate_sql(self, question):
        """Turn a question into SQL WITHOUT running it. Returns a JSON-serializable dict."""
        question = self._clean_question(question)
        self._ensure_ready()

        tables = self.retriever.retrieve(question)
        schema_text = "\n\n".join(t["schema_text"] for t in tables)
        messages = build_messages(
            self.adapter.dialect, schema_text, question, system_prompt=self.system_prompt
        )
        sql = extract_sql(self.llm.complete(messages))
        logger.debug("Generated SQL: %s", sql)
        return {
            "question": question,
            "sql": sql,
            "tables": [
                {"table_name": t["table_name"], "reason": t["reason"], "distance": t["distance"]}
                for t in tables
            ],
        }

    def ask(self, question):
        """Question in, validated and executed result out (a JSON-serializable dict):

        {"question", "sql", "tables", "columns", "rows", "row_count", "truncated"}

        Raises a TextToSQLError subclass on any failure; call .to_dict() on it for JSON.
        """
        generated = self.generate_sql(question)
        sql = generated["sql"]
        try:
            validate_sql_safety(sql, self.adapter.sqlglot_dialect)  # layer 1: the parser
            self.adapter.explain(sql)                               # layer 2: the database
            data = self.adapter.execute(sql, self.max_rows, self.timeout)  # layer 3: read-only run
        except (SQLValidationError, ExecutionError) as exc:
            exc.details.setdefault("sql", sql)
            raise
        return {**generated, **data}

    # ---------------- lifecycle ----------------
    def close(self):
        self.adapter.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
