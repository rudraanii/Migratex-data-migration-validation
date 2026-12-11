"""FastAPI dependency providers backed by app.state."""

from __future__ import annotations

from fastapi import Request

from src.database.connection import DatabaseManager, get_db_manager
from src.orchestrator.job_manager import JobManager
from src.reporting.report_generator import ReportGenerator
from src.reporting.signoff_manager import SignoffManager


def get_database_manager(request: Request) -> DatabaseManager:
    manager = getattr(request.app.state, "db_manager", None)
    if manager is None:
        manager = get_db_manager()
        request.app.state.db_manager = manager
    return manager


def get_job_manager(request: Request) -> JobManager:
    job_manager = getattr(request.app.state, "job_manager", None)
    if job_manager is None:
        db_manager = get_database_manager(request)
        job_manager = JobManager(db_manager=db_manager)
        request.app.state.job_manager = job_manager
    return job_manager


def get_report_generator(request: Request) -> ReportGenerator:
    db_manager = get_database_manager(request)
    return ReportGenerator(db_manager=db_manager)


def get_signoff_manager(request: Request) -> SignoffManager:
    db_manager = get_database_manager(request)
    return SignoffManager(db_manager=db_manager)
