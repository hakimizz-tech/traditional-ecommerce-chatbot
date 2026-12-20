from __future__ import annotations

import contextvars
import uuid

_correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="")
_session_id: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="")


def set_trace_context(correlation_id: str | None = None, session_id: str | None = None) -> str:
    cid = correlation_id.strip() if correlation_id and correlation_id.strip() else uuid.uuid4().hex
    _correlation_id.set(cid)
    if session_id is not None:
        _session_id.set(session_id.strip())
    return cid


def get_correlation_id() -> str:
    return _correlation_id.get()


def get_session_id() -> str:
    return _session_id.get()


def clear_trace_context() -> None:
    _correlation_id.set("")
    _session_id.set("")
