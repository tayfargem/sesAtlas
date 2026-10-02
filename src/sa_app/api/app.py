import hmac
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from threading import RLock
from typing import Any

from fastapi import (
    FastAPI,
    Request,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from sa_app import __version__
from sa_app.config import ApplicationConfig, load_config
from sa_app.data_sources import (
    DataSourceRegistry,
)
from sa_app.orchestration.services import ApplicationServices, create_services
from sa_core.utils.request_context import request_id_context

from .audit import emit_audit_event
from .exception_handlers import register_handlers
from .jobs import JobManager
from .persistent_jobs import JobStore
from .playback import PlaybackStore
from .routers.analysis import router as analysis_router
from .routers.enrollment import router as enrollment_router
from .routers.playback import router as playback_router
from .routers.sources import router as sources_router
from .routers.speakers import router as speakers_router
from .routers.stt import router as stt_router
from .routers.system import router as system_router
from .routers.ui import STATIC_DIR
from .routers.ui import router as ui_router
from .runtime import request_lease

logger = logging.getLogger("sa_app.api")


class ServiceState:
    def __init__(self, config: ApplicationConfig):
        self.config = config
        self.services: ApplicationServices | None = None
        self.error: str | None = None
        self._lock = RLock()
        self._active: dict[int, int] = {}
        self._retired: dict[int, ApplicationServices] = {}

    def get(self) -> ApplicationServices:
        with self._lock:
            if self.services is None:
                try:
                    self.services = create_services(self.config)
                    self.error = None
                except Exception as exc:
                    self.error = str(exc)
                    raise
            return self.services

    def apply(self, config: ApplicationConfig) -> ApplicationServices:
        model_changed = (
            self.config.embedding.provider,
            self.config.embedding.model,
        ) != (
            config.embedding.provider,
            config.embedding.model,
        )
        replacement = create_services(
            config,
            rebuild_search_index_on_mismatch=model_changed,
        )
        with self._lock:
            previous = self.services
            self.config = config
            self.services = replacement
            self.error = None
            if previous is not None:
                key = id(previous)
                if self._active.get(key, 0):
                    self._retired[key] = previous
                else:
                    previous.close()
        return replacement

    @contextmanager
    def lease(self):
        runtime = self.get()
        key = id(runtime)
        with self._lock:
            self._active[key] = self._active.get(key, 0) + 1
        try:
            yield runtime
        finally:
            with self._lock:
                remaining = self._active[key] - 1
                if remaining:
                    self._active[key] = remaining
                else:
                    self._active.pop(key, None)
                    retired = self._retired.pop(key, None)
                    if retired is not None:
                        retired.close()

    def close(self) -> None:
        with self._lock:
            if self.services:
                key = id(self.services)
                if self._active.get(key, 0):
                    self._retired[key] = self.services
                else:
                    self.services.close()
                self.services = None


def create_app(config: ApplicationConfig | None = None) -> FastAPI:
    selected = config or load_config()
    state = ServiceState(selected)
    data_sources = DataSourceRegistry(selected.paths.data_sources)
    job_store = JobStore(selected.paths.database.with_name("jobs.db"))
    job_manager = JobManager(job_store)
    playback = PlaybackStore(selected.api.playback_ttl_seconds)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        playback.sweep()
        playback.close()
        state.close()

    application = FastAPI(title="SesAtlas", version=__version__, lifespan=lifespan)
    application.state.service_state = state
    application.state.job_manager = job_manager
    application.state.job_store = job_store
    application.state.data_sources = data_sources
    application.state.playback = playback
    if selected.api.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=selected.api.cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    rate_limit_state: dict[str, list[float]] = {}
    rate_limit_lock = RLock()

    @application.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        limit = state.config.api.rate_limit_requests
        if limit <= 0:
            return await call_next(request)
        now = time.monotonic()
        window = state.config.api.rate_limit_window_seconds
        client = request.client.host if request.client else "unknown"
        with rate_limit_lock:
            timestamps = [item for item in rate_limit_state.get(client, []) if item > now - window]
            if len(timestamps) >= limit:
                retry_after = max(1, int(now - timestamps[0] + window))
                response = JSONResponse(
                    status_code=429,
                    content={"error": "RATE_LIMITED", "detail": "Too many requests"},
                    headers={"Retry-After": str(retry_after)},
                )
                return response
            timestamps.append(now)
            rate_limit_state[client] = timestamps
        return await call_next(request)

    @application.middleware("http")
    async def bearer_auth_middleware(request: Request, call_next):
        if not state.config.api.auth_required or request.url.path in {
            "/health",
            "/ready",
            "/openapi.json",
            "/docs",
        }:
            return await call_next(request)
        expected = os.environ.get(state.config.api.auth_token_env, "")
        authorization = request.headers.get("Authorization", "")
        supplied = authorization.removeprefix("Bearer ").strip()
        if not expected or not supplied or not hmac.compare_digest(supplied, expected):
            return JSONResponse(
                status_code=401,
                content={"error": "UNAUTHORIZED", "detail": "A valid bearer token is required"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    application.mount("/ui/assets", StaticFiles(directory=STATIC_DIR), name="ui_assets")
    application.include_router(ui_router)
    application.include_router(playback_router)
    application.include_router(system_router)
    application.include_router(speakers_router)
    application.include_router(sources_router)
    application.include_router(stt_router)
    application.include_router(enrollment_router)
    application.include_router(analysis_router)
    register_handlers(application)

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        started = time.perf_counter()
        token = request_id_context.set(request_id)
        holder: dict[str, Any] = {}
        runtime_token = request_lease.set(holder)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            logger.info(
                "request_complete request_id=%s method=%s path=%s status=%s",
                request_id,
                request.method,
                request.url.path,
                response.status_code,
            )
            emit_audit_event(
                event="http_request_complete",
                request_id=request_id,
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=(time.perf_counter() - started) * 1000,
            )
            return response
        finally:
            manager = holder.get("manager")
            if manager is not None:
                manager.__exit__(None, None, None)
            request_lease.reset(runtime_token)
            request_id_context.reset(token)

    return application


logging.basicConfig(level=os.getenv("SPEAKER_LOG_LEVEL", "INFO"))
app = create_app()
