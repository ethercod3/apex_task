import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.database import build_engine
from app.core.errors import DomainError
from app.core.logging import RequestContextMiddleware, configure_logging
from app.credits.router import router as credits_router
from app.generations.router import router as generations_router

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = build_engine(settings or Settings())

        def verify_database() -> None:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))

        try:
            try:
                await run_in_threadpool(verify_database)
            except Exception as exc:
                logger.error("database_startup_failed", extra={"error_type": type(exc).__name__})
                raise RuntimeError("Database unavailable during application startup") from None
            app.state.engine = engine
            app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
            logger.info("application_started")
            yield
        finally:
            await run_in_threadpool(engine.dispose)
            logger.info("database_pool_disposed")

    app = FastAPI(title="Credits and generations", lifespan=lifespan)
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(credits_router)
    app.include_router(generations_router)
    return app
