from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import httpx

from chatbot.domain.errors import IntegrationUnavailable
from chatbot.observability.tracing import get_correlation_id
from chatbot.resilience.circuit_breaker import CircuitBreaker, CircuitOpenError
from chatbot.resilience.deadline import Deadline
from chatbot.resilience.retry import retry_with_deadline

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class _RetryableHttpError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"Retryable upstream status: {status_code}")
        self.status_code = status_code


class ResilientHttpClient:
    def __init__(
        self,
        service_name: str,
        base_url: str,
        client: httpx.AsyncClient | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        request_deadline_ms: int = 1200,
        first_timeout_ms: int = 450,
        retry_timeout_ms: int = 500,
        backoff_ms: int = 50,
        default_headers: Mapping[str, str] | None = None,
    ) -> None:
        self._service_name = service_name
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient()
        self._circuit_breaker = circuit_breaker or CircuitBreaker(name=service_name)
        self._request_deadline_ms = request_deadline_ms
        self._first_timeout_ms = first_timeout_ms
        self._retry_timeout_ms = retry_timeout_ms
        self._backoff_ms = backoff_ms
        self._default_headers = dict(default_headers) if default_headers else {}

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _build_headers(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json", **self._default_headers}
        cid = get_correlation_id()
        if cid:
            headers["X-Request-ID"] = cid
        if extra:
            headers.update(extra)
        return headers

    def _build_url(self, path: str) -> str:
        normalized = path if path.startswith("/") else f"/{path}"
        if self._base_url:
            return f"{self._base_url}{normalized}"
        return normalized

    async def request_json(
        self,
        method: str,
        path: str,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        deadline: Deadline | None = None,
        allow_not_found: bool = True,
        allow_retry: bool = True,
    ) -> dict[str, Any] | list[Any] | None:
        budget = deadline or Deadline.from_ms(self._request_deadline_ms)
        url = self._build_url(path)
        req_headers = self._build_headers(headers)

        async def _send_once(timeout_seconds: float) -> httpx.Response:
            response = await self._client.request(
                method=method,
                url=url,
                params=params,
                json=json_body,
                headers=req_headers,
                timeout=timeout_seconds,
            )
            if response.status_code in _RETRYABLE_STATUS_CODES:
                raise _RetryableHttpError(response.status_code)
            return response

        async def _guarded() -> httpx.Response:
            if not allow_retry:
                if budget.expired():
                    raise TimeoutError("Request deadline expired before attempt")
                timeout_seconds = budget.capped_timeout_seconds(self._first_timeout_ms)
                return await asyncio.wait_for(_send_once(timeout_seconds), timeout=timeout_seconds)
            return await retry_with_deadline(
                operation=_send_once,
                deadline=budget,
                first_timeout_ms=self._first_timeout_ms,
                retry_timeout_ms=self._retry_timeout_ms,
                backoff_ms=self._backoff_ms,
                retry_on=(
                    TimeoutError,
                    OSError,
                    httpx.TimeoutException,
                    httpx.TransportError,
                    _RetryableHttpError,
                ),
            )

        try:
            response = await self._circuit_breaker.call(_guarded)
        except (
            CircuitOpenError,
            TimeoutError,
            OSError,
            httpx.HTTPError,
            _RetryableHttpError,
        ) as exc:
            raise IntegrationUnavailable(
                f"Upstream service '{self._service_name}' unavailable"
            ) from exc

        if allow_not_found and response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise IntegrationUnavailable(
                f"Upstream service '{self._service_name}' returned {response.status_code}"
            )
        if not response.content:
            return None
        try:
            data = response.json()
        except ValueError as exc:
            raise IntegrationUnavailable(
                f"Upstream service '{self._service_name}' returned invalid JSON"
            ) from exc

        if isinstance(data, (dict, list)):
            return data
        raise IntegrationUnavailable(
            f"Upstream service '{self._service_name}' returned unexpected payload type"
        )
