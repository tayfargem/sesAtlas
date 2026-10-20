import logging
import os
import re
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
from sa_app.audio_import import sweep_imports
from sa_app.config import ApplicationConfig, load_config
from sa_app.data_sources import (
    DataSourceRegistry,
)
from sa_app.orchestration.services import ApplicationServices, create_services
from sa_core.utils.request_context import request_id_context

from .audit import emit_audit_event
from .auth import bearer_authorized, bearer_from_authorization
from .catalog_gate import CatalogGate
from .decision_audit import DecisionAuditLog
from .exception_handlers import register_handlers
from .inference_executor import shutdown_inference_pool
from .instance_guard import InstanceGuard
from .jobs import JobManager
from .persistent_jobs import JobStore
from .playback import PlaybackStore
from .rate_limit import RateLimiter
from .routers.analysis import router as analysis_router
from .routers.audit import router as audit_router
from .routers.enrollment import router as enrollment_router
from .routers.imports import router as imports_router
from .routers.playback import router as playback_router
from .routers.sources import router as sources_router
from .routers.speakers import router as speakers_router
from .routers.stt import router as stt_router
from .routers.system import router as system_router
from .routers.tts import router as tts_router
from .routers.ui import STATIC_DIR
from .routers.ui import router as ui_router
from .runtime import request_lease

logger = logging.getLogger("sa_app.api")

# Client-supplied correlation ids are echoed into logs and audit events, so
# they must be short, plain ASCII without control characters (log forging).
_REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")

# Paths the bearer middleware always leaves public. The server-rendered operator
# UI is opened in a browser, which cannot attach an ``Authorization`` header to a
# navigation or a form post, so the UI screens and their asset mount are exempt
# from the bearer check: with ``api.auth_required`` on, the UI remains usable and
# depends on the network boundary for access control (see
# ``docs/operations/known-limitations.md``). The ``/v1/*`` JSON API stays
# token-protected. ``/`` only redirects into ``/ui/workspace``.
_PUBLIC_PATHS = frozenset({"/health", "/ready", "/openapi.json", "/docs"})


def _is_public_path(path: str) -> bool:
    return path in _PUBLIC_PATHS or path == "/" or path == "/ui" or path.startswith("/ui/")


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
                    # Adopt the effective tree the runtime runs with (calibrated
                    # thresholds, propagated saturation) so the shared config
                    # view and the services can never disagree. The trees are
                    # frozen; before that, this adoption happened as in-place
                    # mutation of the shared object.
                    self.config = self.services.config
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
            # The replacement's tree, not the submitted one: the runtime derives
            # effective settings, and the shared view must show what is actually
            # running (as the in-place mutation did before the trees froze).
            self.config = replacement.config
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
        # Lookup and registration are one atomic step under the (reentrant)
        # lock: split apart, an apply() landing in between sees zero active
        # leases and closes the runtime this request is about to use.
        with self._lock:
            runtime = self.get()
            key = id(runtime)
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
    # Enforce the single-process architecture before anything touches durable
    # state: a second process would reap this instance's running jobs and
    # double the warm inference pool.
    guard = InstanceGuard(selected.paths.database.with_name("api-instance.json"))
    guard.acquire()
    job_store = JobStore(
        selected.paths.database.with_name("jobs.db"),
        retention=selected.api.job_history_retention,
    )
    job_store.fail_orphans("Job was interrupted by an application restart")
    job_manager = JobManager(
        job_store,
        max_shared_jobs=selected.api.max_concurrent_jobs,
        max_writer_jobs=selected.api.max_writer_jobs,
    )
    catalog_gate = CatalogGate(
        job_manager,
        maintenance_timeout_seconds=selected.api.catalog_maintenance_timeout_seconds,
    )
    playback = PlaybackStore(
        selected.api.playback_ttl_seconds,
        max_entries=selected.api.playback_max_entries,
    )
    decision_audit = DecisionAuditLog(selected.paths.decision_audit)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # Sweep stale imports on the way up, not on the way down: staging files are
        # ordinary data on disk, so a container that is recreated rather than
        # gracefully stopped would otherwise accumulate them forever.
        try:
            removed = sweep_imports(
                selected.paths.imports, retention_hours=selected.api.import_retention_hours
            )
            if removed:
                logger.info(
                    "import_sweep_removed count=%s root=%s", removed, selected.paths.imports
                )
        except OSError as exc:
            logger.warning("import_sweep_failed root=%s error=%s", selected.paths.imports, exc)
        yield
        job_manager.shutdown()
        playback.sweep()
        playback.close()
        state.close()
        shutdown_inference_pool()
        guard.release()

    application = FastAPI(title="SesAtlas", version=__version__, lifespan=lifespan)
    application.state.service_state = state
    application.state.job_manager = job_manager
    application.state.catalog_gate = catalog_gate
    application.state.job_store = job_store
    application.state.data_sources = data_sources
    application.state.playback = playback
    application.state.decision_audit = decision_audit
    rate_limiter = RateLimiter()
    application.state.rate_limiter = rate_limiter

    # Registration order is execution order inside-out: the last middleware
    # added is the outermost. The limiter is registered after (therefore
    # around) the auth check so that failing-auth requests still consume
    # rate-limit slots — otherwise token guessing bypasses the limiter
    # entirely, defeating the hardened profile's stated protection.
    @application.middleware("http")
    async def bearer_auth_middleware(request: Request, call_next):
        if not state.config.api.auth_required or _is_public_path(request.url.path):
            return await call_next(request)
        expected_check = state.config.api
        supplied = bearer_from_authorization(request.headers.get("Authorization", ""))
        if not bearer_authorized(supplied, expected_check):
            return JSONResponse(
                status_code=401,
                content={"error": "UNAUTHORIZED", "detail": "A valid bearer token is required"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    @application.middleware("http")
    async def rate_limit_middleware(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        settings = state.config.api
        if settings.rate_limit_requests <= 0:
            return await call_next(request)
        client = request.client.host if request.client else "unknown"
        retry_after = rate_limiter.check(
            client,
            time.monotonic(),
            limit=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
            max_clients=settings.rate_limit_max_clients,
        )
        if retry_after is not None:
            return JSONResponse(
                status_code=429,
                content={"error": "RATE_LIMITED", "detail": "Too many requests"},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)

    if selected.api.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=selected.api.cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    application.mount("/ui/assets", StaticFiles(directory=STATIC_DIR), name="ui_assets")
    application.include_router(ui_router)
    application.include_router(playback_router)
    application.include_router(system_router)
    application.include_router(speakers_router)
    application.include_router(sources_router)
    application.include_router(stt_router)
    application.include_router(tts_router)
    application.include_router(enrollment_router)
    application.include_router(analysis_router)
    application.include_router(audit_router)
    application.include_router(imports_router)
    register_handlers(application)

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        supplied_id = request.headers.get("X-Request-ID", "")
        request_id = (
            supplied_id if _REQUEST_ID_PATTERN.fullmatch(supplied_id) else str(uuid.uuid4())
        )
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


_default_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    global _default_app
    if name == "app":
        if _default_app is None:
            logging.basicConfig(level=os.getenv("SPEAKER_LOG_LEVEL", "INFO"))
            _default_app = create_app()
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
