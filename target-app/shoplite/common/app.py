"""FastAPI app factory: every service gets the same observability for free.

create_app() adds:
- an HTTP middleware that assigns a request id, applies injected faults, and records
  metrics + one access-log line per request,
- an error handler that turns DependencyError into HTTP 502 with a clear log line,
- /health (is the process alive?), /metrics (Prometheus scrapes this),
- /admin/faults (chaos switches; hidden from logs and metrics on purpose).
"""

import time
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.routing import Match

from shoplite.common.config import settings
from shoplite.common.errors import DependencyError
from shoplite.common.faults import FaultConfig, faults
from shoplite.common.log import get_logger, request_id_var, setup_logging
from shoplite.common.metrics import APP_INFO, HTTP_LATENCY, HTTP_REQUESTS

UNOBSERVED_PREFIXES = ("/health", "/metrics", "/admin")


def _route_template(request: Request) -> str:
    """'/orders/{order_id}' instead of '/orders/123' (keeps metric label cardinality low)."""
    for route in request.app.router.routes:
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return getattr(route, "path", "unmatched")
    return "unmatched"


def create_app(
    *, title: str, lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]]
) -> FastAPI:
    setup_logging()
    log = get_logger("shoplite.http")
    APP_INFO.labels(settings.service_name, settings.app_version).set(1)

    app = FastAPI(title=title, version=settings.app_version, lifespan=lifespan)

    @app.exception_handler(DependencyError)
    async def dependency_failed(request: Request, exc: DependencyError) -> JSONResponse:
        log.error(
            "dependency call failed",
            dependency=exc.dependency,
            reason=exc.reason,
            route=_route_template(request),
        )
        return JSONResponse(
            status_code=502,
            content={
                "error": "dependency_failed",
                "dependency": exc.dependency,
                "request_id": request_id_var.get(),
            },
        )

    @app.middleware("http")
    async def observe(request: Request, call_next):
        if request.url.path.startswith(UNOBSERVED_PREFIXES):
            return await call_next(request)

        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        route = _route_template(request)
        started = time.perf_counter()
        try:
            await faults.apply()
            response = await call_next(request)
        except Exception:
            log.exception("unhandled exception", method=request.method, route=route)
            response = JSONResponse(
                status_code=500, content={"error": "internal_error", "request_id": request_id}
            )
        duration = time.perf_counter() - started

        status = response.status_code
        HTTP_REQUESTS.labels(settings.service_name, request.method, route, str(status)).inc()
        HTTP_LATENCY.labels(settings.service_name, request.method, route).observe(duration)
        access = log.warning if status >= 500 else log.info
        access(
            "request completed",
            method=request.method,
            route=route,
            status=status,
            duration_ms=round(duration * 1000, 1),
        )
        response.headers["x-request-id"] = request_id
        request_id_var.reset(token)
        return response

    @app.get("/health", include_in_schema=False)
    async def health() -> dict:
        return {"status": "ok", "service": settings.service_name, "version": settings.app_version}

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/admin/faults", include_in_schema=False)
    async def get_faults() -> FaultConfig:
        return faults.config

    @app.put("/admin/faults", include_in_schema=False)
    async def set_faults(config: FaultConfig) -> FaultConfig:
        faults.set(config)
        return faults.config

    @app.delete("/admin/faults", include_in_schema=False)
    async def reset_faults() -> FaultConfig:
        faults.reset()
        return faults.config

    return app
