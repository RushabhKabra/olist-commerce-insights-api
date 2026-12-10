"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app import __version__
from app.config import Settings, get_settings
from app.db import make_engine, session_factory_for
from app.logging_config import configure_logging
from app.routers import analytics, health, predict, records
from app.services.predict import load_artifact

logger_name = "app.access"


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else get_settings()
    configure_logging(resolved.log_level)
    engine = make_engine(resolved.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.artifact = load_artifact(resolved.model_path)
        yield
        engine.dispose()

    app = FastAPI(
        title="Commerce Insights API",
        version=__version__,
        summary="Read-only analytics for the Olist Brazilian e-commerce public dataset.",
        description=(
            "Revenue is the sum of item prices on orders that are not canceled or unavailable. "
            "A delivery is late when the delivered calendar date is after the estimated "
            "calendar date. The estimate is published at midnight, so a same-day "
            "delivery is on time."
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.state.engine = engine
    app.state.session_factory = session_factory_for(engine)
    app.state.artifact = None

    app.include_router(health.router)
    app.include_router(analytics.router)
    app.include_router(records.router)
    app.include_router(predict.router)

    @app.middleware("http")
    async def access_log(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        started = perf_counter()
        response = await call_next(request)
        elapsed_ms = (perf_counter() - started) * 1000
        logging.getLogger(logger_name).info(
            "%s %s %s %.1fms",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, _exc: Exception) -> JSONResponse:
        logging.getLogger("app").exception("unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "internal server error"})

    return app


app = create_app()
