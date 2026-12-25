import logging
import time

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __version__, observability as obs
from app.api import router
from app.config import REPO_ROOT, get_settings
from app.db import make_engine

_CODES = {404: "not_found", 405: "method_not_allowed", 422: "invalid_request"}


def error_response(status: int, code: str, message: str, details=None) -> JSONResponse:
    body = {"code": code, "message": message, "request_id": obs.request_id_var.get()}
    if details is not None:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status)


def create_app(database_url: str | None = None) -> FastAPI:
    settings = get_settings()
    logger = obs.configure_logging(settings.log_level, settings.app_env)
    engine = make_engine(database_url or settings.database_url)

    app = FastAPI(
        title="NovaTech IT Operations API",
        version=__version__,
        description="Fictional client, synthetic data, read-only. No authentication yet: local use only.",
    )
    app.state.engine = engine
    app.state.sessions = sessionmaker(engine)
    app.state.schema_head = ScriptDirectory.from_config(
        Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    ).get_current_head()

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = obs.clean_id(request.headers.get(obs.REQUEST_HEADER)) or obs.new_id()
        correlation_id = obs.clean_id(request.headers.get(obs.CORRELATION_HEADER)) or request_id
        obs.request_id_var.set(request_id)
        obs.correlation_id_var.set(correlation_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.error("unhandled error", exc_info=True)
            response = error_response(500, "internal_error", "The request could not be completed.")
        response.headers[obs.REQUEST_HEADER] = request_id
        response.headers[obs.CORRELATION_HEADER] = correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        # The query string is left out on purpose: search text may be sensitive.
        logger.log(
            logging.ERROR if response.status_code >= 500 else logging.INFO,
            "request completed",
            extra={"fields": {
                "http.request.method": request.method,
                "url.path": request.url.path,
                "http.response.status_code": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }},
        )
        return response

    # Without authentication, reject foreign Host headers (DNS rebinding).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, exc: RequestValidationError):
        details = [{"field": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]} for e in exc.errors()]
        return error_response(422, "invalid_request", "Check the request parameters.", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict):
            extra = {k: v for k, v in exc.detail.items() if k != "code"}
            return error_response(exc.status_code, exc.detail["code"], "Service is not ready.", extra)
        return error_response(exc.status_code, _CODES.get(exc.status_code, "error"), str(exc.detail))

    app.include_router(router)
    return app
