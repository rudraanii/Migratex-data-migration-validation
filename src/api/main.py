"""FastAPI application entrypoint and factory for MigrateX."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routes.dashboard_routes import router as dashboard_router
from src.api.routes.migration_routes import router as migration_router
from src.api.routes.report_routes import router as report_router
from src.api.routes.validation_routes import router as validation_router
from src.database.connection import DatabaseManager, get_db_manager
from src.orchestrator.job_manager import JobManager


def _cors_origins() -> list[str]:
    raw = os.getenv("MIGRATEX_CORS_ORIGINS", "").strip()
    if not raw:
        return []
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def create_app(db_manager: DatabaseManager | None = None) -> FastAPI:
    """Construct a FastAPI application wired to the supplied or default DatabaseManager."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        manager = db_manager or getattr(application.state, "db_manager", None) or get_db_manager()
        manager.create_all_tables()
        application.state.db_manager = manager
        job_manager = getattr(application.state, "job_manager", None) or JobManager(db_manager=manager)
        application.state.job_manager = job_manager
        try:
            yield
        finally:
            job_manager.shutdown()
            if db_manager is None:
                manager.dispose()

    application = FastAPI(
        title="MigrateX API",
        description="Automated Database Migration, Orchestration, Validation, and Sign-Off Platform",
        version="1.0.0",
        lifespan=lifespan,
    )

    origins = _cors_origins()
    if origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=("*" not in origins),
            allow_methods=["*"],
            allow_headers=["*"],
        )

    if db_manager is not None:
        db_manager.create_all_tables()
        application.state.db_manager = db_manager
        application.state.job_manager = JobManager(db_manager=db_manager)

    @application.get("/health", tags=["health"])
    def health_check(request: Request) -> JSONResponse:
        manager: DatabaseManager = getattr(request.app.state, "db_manager", None) or get_db_manager()
        db_status = manager.check_health()
        overall = "healthy" if all(db_status.values()) else "degraded"
        code = status.HTTP_200_OK if overall == "healthy" else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(status_code=code, content={"status": overall, "databases": db_status})

    application.include_router(dashboard_router)
    application.include_router(migration_router)
    application.include_router(validation_router)
    application.include_router(report_router)
    return application


app = create_app()
