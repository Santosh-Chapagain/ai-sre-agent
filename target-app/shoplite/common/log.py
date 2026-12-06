"""Structured JSON logging.

Why JSON instead of plain text: Loki (and later the Log Analysis Agent) can filter on fields
such as level, service or request_id instead of guessing with regular expressions.

Why request_id: the gateway creates one id per user request and forwards it on every internal
call, so a single failing request can be followed across all services.
"""

import contextvars
import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from shoplite.common.config import settings

# A ContextVar is like a global variable that is private to each async request.
request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "service": settings.service_name,
            "version": settings.app_version,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        request_id = request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        payload.update(getattr(record, "fields", {}))
        if record.exc_info and record.exc_info[0] is not None:
            payload["error_type"] = record.exc_info[0].__name__
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging(level: int = logging.INFO) -> None:
    """Send every log line (ours and uvicorn's) to stdout as JSON.

    Containers log to stdout; Docker stores it and Alloy ships it to Loki.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True  # we write our own access log
    logging.getLogger("httpx").setLevel(logging.WARNING)


class Logger:
    """Small wrapper so call sites can attach structured fields: log.info("msg", order_id=5)."""

    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)

    def info(self, msg: str, **fields: Any) -> None:
        self._logger.info(msg, extra={"fields": fields})

    def warning(self, msg: str, **fields: Any) -> None:
        self._logger.warning(msg, extra={"fields": fields})

    def error(self, msg: str, **fields: Any) -> None:
        self._logger.error(msg, extra={"fields": fields})

    def exception(self, msg: str, **fields: Any) -> None:
        """Log at error level and include the current exception's stack trace."""
        self._logger.exception(msg, extra={"fields": fields})


def get_logger(name: str) -> Logger:
    return Logger(name)
