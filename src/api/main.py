"""FastAPI application entrypoint and factory for MigrateX."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from src.api.routes.dashboard_routes import router as dashboard_router
from src.api.routes.migration_routes import router as migration_router
from src.api.routes.report_routes import router as report_router
from src.api.routes.validation_routes import router as validation_router
from src.database.connection import DatabaseManager, get_db_manager
from src.orchestrator.job_manager import JobManager


def create_app(db_manager: DatabaseManager | None = None) -> FastAPI:
    """Construct a FastAPI application wired to the supplied or default DatabaseManager."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        manager = db_manager or get_db_manager()
        manager.create_all_tables()
        application.state.db_manager = manager
        application.state.job_manager = JobManager(db_manager=manager)
        try:
            yield
        finally:
            if db_manager is None:
                manager.dispose()

    application = FastAPI(
        title="MigrateX API",
        description="Automated Database Migration, Orchestration, Validation, and Sign-Off Platform",
        version="1.0.0",
        lifespan=lifespan,
    )

    if db_manager is not None:
        db_manager.create_all_tables()
        application.state.db_manager = db_manager
        application.state.job_manager = JobManager(db_manager=db_manager)

    @application.get("/health", tags=["health"])
    def health_check(request: Request) -> dict[str, object]:
        manager: DatabaseManager = getattr(request.app.state, "db_manager", None) or get_db_manager()
        db_status = manager.check_health()
        overall = "healthy" if all(db_status.values()) else "degraded"
        return {"status": overall, "databases": db_status}

    application.include_router(dashboard_router)
    application.include_router(migration_router)
    application.include_router(validation_router)
    application.include_router(report_router)
    return application


app = create_app()
