from __future__ import annotations

import re
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from chatbot.observability.tracing import clear_trace_context, set_trace_context

REQUEST_ID_HEADER = "X-Request-ID"
_HEADER_NAME = b"x-request-id"
_SAFE_REQUEST_ID_RE = re.compile(r"\A[A-Za-z0-9._\-]{1,128}\Z")


def _extract_request_id(scope: Scope) -> str:
    for key, value in scope.get("headers", ()):
        if key.lower() == _HEADER_NAME:
            candidate = value.decode("latin-1").strip(" \t")
            if _SAFE_REQUEST_ID_RE.fullmatch(candidate):
                return candidate
            break
    return uuid.uuid4().hex


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = _extract_request_id(scope)
        scope.setdefault("state", {})["request_id"] = request_id
        set_trace_context(correlation_id=request_id)

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers = [
                    (k, v)
                    for k, v in message.get("headers", [])
                    if k.lower() != _HEADER_NAME
                ]
                raw_headers.append((_HEADER_NAME, request_id.encode("ascii")))
                message["headers"] = raw_headers
            await send(message)

        try:
            await self._app(scope, receive, send_with_request_id)
        finally:
            clear_trace_context()
