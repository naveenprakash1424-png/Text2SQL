"""Public API for the Text-to-SQL SDK."""

from .engine import TextToSQL
from .exceptions import (
    ConfigurationError,
    DatabaseConnectionError,
    ExecutionError,
    InvalidQuestionError,
    LLMConnectionError,
    LLMResponseError,
    MissingDependencyError,
    MissingDriverError,
    RetrievalError,
    SchemaError,
    SQLGenerationError,
    SQLValidationError,
    TableNotFoundError,
    TextToSQLError,
    UnsupportedDatabaseError,
)

__all__ = [
    "TextToSQL",
    "TextToSQLError",
    "ConfigurationError",
    "UnsupportedDatabaseError",
    "MissingDriverError",
    "MissingDependencyError",
    "DatabaseConnectionError",
    "SchemaError",
    "TableNotFoundError",
    "RetrievalError",
    "InvalidQuestionError",
    "LLMConnectionError",
    "LLMResponseError",
    "SQLGenerationError",
    "SQLValidationError",
    "ExecutionError",
]
