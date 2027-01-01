import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from app.api import admin, cases, health, insights, me, records
from app.core import metrics
from app.core.body_limit import BodyLimit
from app.core.config import get_settings
from app.core.errors import ApiError, problem
from app.core.logging import configure_logging, request_id_var, tenant_id_var
from app.database.session import dispose_engine

log = logging.getLogger("auditmind")


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # fail at startup if required configuration is missing
    configure_logging()
    yield
    await dispose_engine()


def get_settings_docs() -> bool:
    return os.environ.get("API_DOCS", "true").lower() not in ("false", "0", "no")


def create_app() -> FastAPI:
    app = FastAPI(title="AuditMind AI", version="0.1.0", lifespan=lifespan,
                  openapi_url="/api/openapi.json" if get_settings_docs() else None,
                  docs_url="/api/docs" if get_settings_docs() else None, redoc_url=None)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id_var.set(uuid.uuid4().hex)
        tenant_id_var.set(None)
        started = time.perf_counter()
        try:
            # Search is a POST only because of its body; it changes nothing.
            if (get_settings().read_only and request.method not in ("GET", "HEAD", "OPTIONS")
                    and request.url.path != "/api/search"):
                response = problem(403, "This public demo is view only")
            else:
                response = await call_next(request)
        except Exception:
            log.exception("Unhandled error on %s %s", request.method, request.url.path)
            response = problem(500, "Internal error")
        response.headers["X-Request-ID"] = request_id_var.get() or ""
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store")  # tenant data is never cached
        seconds = time.perf_counter() - started
        # The route template, not the path, so record IDs never become metric labels.
        route = getattr(request.scope.get("route"), "path", "unmatched")
        metrics.observe(request.method, route, response.status_code, seconds)
        log.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code,
                 seconds * 1000)
        return response

    app.add_middleware(BodyLimit)

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError):
        return problem(exc.status, exc.title, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        # Field names and messages only; never echo submitted values such as passwords.
        errors = [{"field": ".".join(map(str, e["loc"][1:])), "message": e["msg"]}
                  for e in exc.errors()]
        return problem(422, "Invalid request", errors=errors)

    for router in (me.router, admin.router, records.router, cases.router, insights.router,
                   health.router, health.operations):
        app.include_router(router)
    return app


app = create_app()
