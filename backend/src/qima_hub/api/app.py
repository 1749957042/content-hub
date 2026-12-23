"""HTTP 服务入口：uv run qima-hub api（正式）或 uv run qima-hub dev（本机）。"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from qima_hub.api.business import discover_routers
from qima_hub.api.platform import agents, alerts, flows, internal, system, workers
from qima_hub.core.alerting import raise_alert
from qima_hub.core.engine import EngineError
from qima_hub.core.logs import get_logger
from qima_hub.core.runtime import EngineWatchdog, PeriodicLoop, Runtime, build_runtime, start_loops

log = get_logger("qima_hub.api")
QUIET_PATHS = ("/api/health", "/api/worker/")


def create_app(runtime: Runtime | None = None, *, background: bool = True) -> FastAPI:
    runtime = runtime or build_runtime()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stop = threading.Event()
        if background:
            watchdog = EngineWatchdog(runtime)
            start_loops([PeriodicLoop("engine-watchdog", 60, watchdog.check_once)], stop)
        yield
        stop.set()

    app = FastAPI(
        title="QIMA 内容工厂",
        version=runtime.version,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.runtime = runtime

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        path = request.url.path
        if not path.startswith(QUIET_PATHS) or response.status_code >= 400:
            log.info(
                "请求",
                method=request.method,
                path=path,
                status=response.status_code,
                ms=round((time.perf_counter() - started) * 1000),
                user=request.headers.get("X-Qima-User") or None,
            )
        return response

    def error(request: Request, status: int, message: str) -> JSONResponse:
        return JSONResponse(
            status_code=status,
            content={"error": message, "request_id": getattr(request.state, "request_id", "")},
        )

    @app.exception_handler(EngineError)
    async def engine_error(request: Request, exc: EngineError) -> JSONResponse:
        return error(request, exc.status_code, str(exc))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return error(request, exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        parts = [f"{'.'.join(str(p) for p in item['loc'])}：{item['msg']}" for item in exc.errors()[:5]]
        return error(request, 422, "参数不对：" + "；".join(parts))

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        log.exception("接口出错", path=request.url.path)
        try:
            with runtime.sessions.begin() as session:
                raise_alert(
                    session,
                    level="warning",
                    key=f"api_error:{request.method}:{request.url.path}",
                    title=f"接口出错：{request.method} {request.url.path}",
                    body=f"{type(exc).__name__}: {exc}\n请求编号：{getattr(request.state, 'request_id', '')}",
                    source="api",
                    now=runtime.clock(),
                )
        except Exception:
            log.exception("记录接口错误告警失败")
        return error(request, 500, "服务器内部错误，已记录日志")

    for module in (system, flows, agents, alerts, workers, internal):
        app.include_router(module.router)
    broken: dict[str, str] = {}
    for name, router in discover_routers(broken):
        app.include_router(router, prefix="/api/biz")
        log.debug("已加载业务接口", module=name)
    app.state.broken_business_routes = broken
    return app
