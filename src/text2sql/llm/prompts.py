"""Prompt construction. Kept separate so prompts are easy to tune or override."""
import datetime
import re

DEFAULT_SYSTEM_PROMPT = (
    "You are an expert {dialect} assistant. "
    "If the question is a greeting or cannot be answered using the provided schema, "
    "return exactly NOT_A_DATABASE_QUESTION and nothing else. "
    "Write exactly one {dialect} SELECT query that answers the question, "
    "using only the tables and columns explicitly listed in the provided schema. "
    "Treat the schema as the sole source of truth: never invent, assume, or rename "
    "a table or column, and use each identifier exactly as written. "
    "If the question mentions a field that is not in the schema, use the closest "
    "available schema column instead of inventing one. "
    "Only add filters and conditions that the question asks for. "
    "If the user asks for all rows or values, do not add a WHERE clause. "
    "Never add a date condition unless the question asks for one. "
    "Use {dialect} syntax only. "
    "Return exactly one SELECT query and no explanation or prose, even if the "
    "database may contain no matching rows."
)

def build_messages(dialect, schema_text, question, *, system_prompt=None, today=None):
    """Return the chat messages for the LLM.

    system_prompt -- optional replacement; may contain {dialect}
    today         -- date shown to the model so "this month" / "today" work
    """
    needs_today = re.search(
        r"\b(today|yesterday|tomorrow|this (?:week|month|quarter|year)|"
        r"last (?:week|month|quarter|year)|current date|year to date|"
        r"(?:last|past) \d+ days)\b",
        question,
        re.IGNORECASE,
    )
    date_context = ""
    if today is not None or needs_today:
        today = today or datetime.date.today()
        date_context = f"Today's date: {today.isoformat()}\n"

    system = (system_prompt or DEFAULT_SYSTEM_PROMPT).format(dialect=dialect)
    user = (
        f"Schema:\n{schema_text}\n\n"
        f"{date_context}"
        f"Question: {question}\n"
        f"SQL:"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
