"""HTTP client for calls between ShopLite services.

Every outgoing call:
- forwards the x-request-id header (cross-service log correlation),
- records latency + outcome in dependency_request_duration_seconds,
- turns timeouts, connection errors and 5xx answers into DependencyError.

That last point matters for root-cause analysis: when orders fails because payments is down,
orders logs "payments call failed: timeout" and the metric shows outcome="timeout" for
dependency="payments". The symptom points at the cause.
"""

import time

import httpx

from shoplite.common.config import settings
from shoplite.common.errors import DependencyError
from shoplite.common.log import request_id_var
from shoplite.common.metrics import DEPENDENCY_LATENCY


class ServiceClient:
    def __init__(self, timeout_s: float = settings.http_timeout_s) -> None:
        self._timeout_s = timeout_s
        self._client: httpx.AsyncClient | None = None

    async def start(self) -> None:
        # One shared client = connection reuse (keep-alive) instead of a new TCP handshake per call
        self._client = httpx.AsyncClient(timeout=self._timeout_s)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def request(self, dependency: str, method: str, url: str, **kwargs) -> httpx.Response:
        """Return the response for 2xx-4xx; raise DependencyError for 5xx and network failures."""
        assert self._client is not None, "ServiceClient.start() was not called"
        headers = kwargs.pop("headers", {})
        request_id = request_id_var.get()
        if request_id:
            headers["x-request-id"] = request_id

        outcome = "ok"
        started = time.perf_counter()
        try:
            response = await self._client.request(method, url, headers=headers, **kwargs)
            if response.status_code >= 500:
                outcome = "error"
                raise DependencyError(dependency, f"HTTP {response.status_code}", response.status_code)
            return response
        except httpx.TimeoutException as exc:
            outcome = "timeout"
            raise DependencyError(dependency, f"timeout after {self._timeout_s}s") from exc
        except httpx.TransportError as exc:
            outcome = "unreachable"
            raise DependencyError(dependency, f"connection error ({type(exc).__name__})") from exc
        finally:
            DEPENDENCY_LATENCY.labels(settings.service_name, dependency, outcome).observe(
                time.perf_counter() - started
            )
