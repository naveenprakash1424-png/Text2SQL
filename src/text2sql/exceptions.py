"""Custom exceptions for the SDK.

Every exception can describe itself as a JSON-serializable dict, so the
developer can either catch it in Python or send it straight to an API client.
"""
import json


class TextToSQLError(Exception):
    """Base class. Catch this to handle every error the SDK raises."""

    code = "TEXT_TO_SQL_ERROR"

    def __init__(self, message, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self):
        return {
            "error": {
                "type": type(self).__name__,
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }

    def to_json(self, **kwargs):
        return json.dumps(self.to_dict(), **kwargs)


class ConfigurationError(TextToSQLError):
    """Something is wrong with the settings the developer provided."""

    code = "CONFIGURATION_ERROR"


class UnsupportedDatabaseError(ConfigurationError):
    """The connection URL uses a database type the SDK does not support."""

    code = "UNSUPPORTED_DATABASE"


class MissingDriverError(ConfigurationError):
    """The Python driver for the chosen database is not installed."""

    code = "MISSING_DRIVER"


class DatabaseConnectionError(TextToSQLError):
    """The SDK could not connect to the database."""

    code = "DATABASE_CONNECTION_ERROR"


class SchemaError(TextToSQLError):
    """Reading the database structure failed."""

    code = "SCHEMA_ERROR"


class TableNotFoundError(SchemaError):
    """The requested table does not exist (or is excluded by the filters)."""

    code = "TABLE_NOT_FOUND"


class MissingDependencyError(ConfigurationError):
    """An optional package needed for a feature is not installed."""

    code = "MISSING_DEPENDENCY"


class RetrievalError(TextToSQLError):
    """Finding the relevant tables for a question failed."""

    code = "RETRIEVAL_ERROR"


class InvalidQuestionError(TextToSQLError):
    """The question passed to the SDK is empty or not text."""

    code = "INVALID_QUESTION"


class LLMConnectionError(TextToSQLError):
    """The LLM server could not be reached, timed out, or returned an HTTP error."""

    code = "LLM_CONNECTION_ERROR"


class LLMResponseError(TextToSQLError):
    """The LLM answered, but the response was empty or not in the expected format."""

    code = "LLM_RESPONSE_ERROR"


class SQLGenerationError(TextToSQLError):
    """No usable SQL could be found in the LLM's answer."""

    code = "SQL_GENERATION_ERROR"


class SQLValidationError(TextToSQLError):
    """The generated SQL is unsafe, malformed, or rejected by the database."""

    code = "SQL_VALIDATION_ERROR"


class ExecutionError(TextToSQLError):
    """Running the (valid) SQL failed or exceeded the time limit."""

    code = "EXECUTION_ERROR"
