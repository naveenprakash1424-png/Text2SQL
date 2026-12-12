"""Pull a single SQL statement out of whatever the LLM wrote."""
import re

from ..exceptions import InvalidQuestionError, SQLGenerationError

_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)
_START = re.compile(r"\b(select|with)\b", re.IGNORECASE)


def _first_statement(text):
    """Cut at the first semicolon that is NOT inside a quoted string."""
    quote = None
    for index, char in enumerate(text):
        if quote:
            if char == quote:
                quote = None
        elif char in ("'", '"', "`"):
            quote = char
        elif char == ";":
            return text[:index]
    return text

def extract_sql(llm_output):
    """Return one SELECT/WITH statement (no trailing semicolon) or raise SQLGenerationError."""
    if llm_output.strip().casefold() == "not_a_database_question":
        raise InvalidQuestionError(
            "Please ask a question that can be answered using the database."
        )

    fenced = _FENCE.search(llm_output)
    text = fenced.group(1) if fenced else llm_output.replace("```", "")

    match = _START.search(text)  # skip any chatter before the SQL
    if match is None:
        raise SQLGenerationError(
            "The LLM did not return a SELECT query.",
            {"llm_output": llm_output[:500]},
        )
    sql = _first_statement(text[match.start():]).strip()
    if not sql:
        raise SQLGenerationError("The LLM returned an empty query.", {"llm_output": llm_output[:500]})
    return sql
