"""Structured, queryable observability events.

Security-relevant outcomes (login success/failure, refresh-token reuse,
email delivery failures, readiness failures) are emitted as stable named
log events instead of free-form messages so they can be counted and
alerted on from Workers Logs or a log export. Fields are deliberately
limited to identifiers and fingerprints: raw emails, passwords, and
tokens are never logged. The current request id is carried in a
context variable so service-layer events join up with the access log
line for the same request.
"""

from __future__ import annotations

import hashlib
import logging
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from auth_thavarshan_com.core.validation import normalize_email

if TYPE_CHECKING:
    from collections.abc import Mapping

# Attribute names owned by LogRecord; extras using them raise KeyError.
_RESERVED_EXTRA_KEYS = frozenset(
    {
        "args",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
    }
)

_request_id: ContextVar[str | None] = ContextVar(
    "auth_thavarshan_com_request_id", default=None
)


def set_request_id(request_id: str) -> None:
    """Bind the active request id for events emitted in this request."""
    _request_id.set(request_id)


def clear_request_id() -> None:
    """Unbind the request id when the request finishes."""
    _request_id.set(None)


def email_fingerprint(email: str) -> str:
    """Return a stable SHA-256 fingerprint of a normalized email address.

    Repeated attempts against one account stay groupable in logs without
    writing the raw address anywhere.
    """
    digest = hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()
    return digest


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    fields: Mapping[str, str | int | float | bool | None] | None = None,
) -> None:
    """Emit one named event with sanitized structured fields.

    The event name is the log message, so filtering Workers Logs by
    message text finds every occurrence. Reserved field names are
    dropped rather than raising into the request path; observability
    must never break authentication.
    """
    extra: dict[str, Any] = {"event": event}
    request_id = _request_id.get()
    if request_id is not None:
        extra["request_id"] = request_id
    for key, value in (fields or {}).items():
        if value is None or key in _RESERVED_EXTRA_KEYS or key in extra:
            continue
        extra[key] = value

    logger.log(level, event, extra=extra)
