"""Task 4.1: the FastAPI application.

Run from the project root (the folder that contains engine/ and language/):

    uvicorn api.main:app --reload --port 8000

Then open http://localhost:8000/docs for the interactive API page.

What happens at startup (lifespan):
    1. Settings are loaded from .env.
    2. The database is opened and any missing tables are created (Task 4.2).
    3. NeSyService is built once and stored in app.state.service.
       If it fails, the error is stored in app.state.service_error instead.
What happens on every request:
    - A request ID is attached (X-Request-ID header) and logged with the time taken.
    - Errors use one body format: {detail, code, request_id} (Task 4.8, api/errors.py).
"""
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.config import Settings, get_settings
from api.db import Database
from api import errors
from api.hardening import BodyLimit, OriginCheck, SecurityHeaders, clean_request_id
from api.routers import admin, auth, conversations, health, messages, models
from api.security import LoginThrottle
from api.model_pool import ServicePool
from api.service_factory import build_service

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)-7s %(name)s  %(message)s")
log = logging.getLogger("nesy.api")


def create_app(settings: Settings = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.db = Database(settings.database_url)
        app.state.db.create_tables()
        app.state.login_throttle = LoginThrottle()
        app.state.service, app.state.service_error = build_service(settings)
        # Task 4.16: one service per chosen local model, built on first use.
        app.state.service_pool = ServicePool(app.state.service) if app.state.service else None
        yield
        app.state.db.dispose()
        # Close the Neo4j driver if the service exposes one.
        close = getattr(getattr(app.state.service, "pipeline", None), "close", None)
        if callable(close):
            close()

    app = FastAPI(
        title=settings.app_name,
        version="0.4.10",
        lifespan=lifespan,
        # Hide the API docs page in production.
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,          # needed for the login cookie (Task 4.3)
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    # Compresses JSON answers (a reopened chat holds one answer view per reply).
    # Starlette never compresses text/event-stream, so SSE stages are not delayed.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    # Task 4.20 (api/hardening.py). Added last = runs first: the host and size checks happen
    # before anything else reads the request, and every response gets the security headers.
    app.add_middleware(OriginCheck, allowed=settings.cors_origin_list)
    app.add_middleware(BodyLimit, max_bytes=settings.max_body_bytes)
    app.add_middleware(SecurityHeaders, api_prefix=settings.api_prefix)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        # Task 4.20: only a short, plain client ID is kept (it goes into the logs).
        rid = clean_request_id(request.headers.get("X-Request-ID")) or uuid.uuid4().hex[:12]
        request.state.request_id = rid
        start = time.perf_counter()
        response = await call_next(request)
        ms = int((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = rid
        log.info("%s %s %s %dms rid=%s", request.method, request.url.path,
                 response.status_code, ms, rid)
        return response

    app.include_router(health.router, prefix=settings.api_prefix)
    app.include_router(auth.router, prefix=settings.api_prefix)
    app.include_router(conversations.router, prefix=settings.api_prefix)
    app.include_router(messages.router, prefix=settings.api_prefix)
    app.include_router(models.router, prefix=settings.api_prefix)
    app.include_router(admin.router, prefix=settings.api_prefix)
    errors.install(app)                      # Task 4.8: one error format

    @app.get("/", include_in_schema=False)
    def root():
        """Opening http://localhost:8000/ shows where things are, instead of 404."""
        links = {"health": f"{settings.api_prefix}/health"}
        if not settings.is_production:
            links["docs"] = "/docs"
        return {"name": settings.app_name, "version": app.version, "links": links}

    return app


app = create_app()
