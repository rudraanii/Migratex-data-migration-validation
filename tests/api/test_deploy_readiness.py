"""Deployment-readiness tests for URL normalization, health probes, auth, path safety, and shutdown."""

from __future__ import annotations

import concurrent.futures
import logging
from pathlib import Path
import threading

from fastapi.testclient import TestClient
import pytest

from src.api.main import create_app
from src.database import source_db
from src.database.connection import normalize_db_url
from src.orchestrator.job_manager import JobManager
from src.utils.logger import get_logger


@pytest.mark.unit
def test_normalize_db_url_rewrites_postgres_schemes_for_psycopg3():
    assert normalize_db_url("postgres://u:p@host:5432/db") == "postgresql+psycopg://u:p@host:5432/db"
    assert normalize_db_url("postgresql://u:p@host:5432/db?sslmode=require") == (
        "postgresql+psycopg://u:p@host:5432/db?sslmode=require"
    )
    assert normalize_db_url("postgresql+psycopg://u:p@host:5432/db") == "postgresql+psycopg://u:p@host:5432/db"
    assert normalize_db_url("sqlite:///data/db/legacy_db.sqlite") == "sqlite:///data/db/legacy_db.sqlite"


@pytest.mark.api
def test_health_endpoint_returns_503_when_database_degraded(isolated_db_manager, monkeypatch):
    app = create_app(db_manager=isolated_db_manager)
    monkeypatch.setattr(
        isolated_db_manager,
        "check_health",
        lambda: {"legacy_db": True, "modern_db": False, "metadata_db": True},
    )
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json()["status"] == "degraded"
    assert resp.json()["databases"]["modern_db"] is False


@pytest.mark.api
@pytest.mark.negative
def test_seed_csv_rejects_path_traversal_and_non_csv(api_client):
    traversal = api_client.post(
        "/sources/seed",
        json={"mode": "csv", "csv_path": "../../etc/passwd"},
    )
    assert traversal.status_code == 400

    abs_outside = api_client.post(
        "/sources/seed",
        json={"mode": "csv", "csv_path": "/etc/passwd"},
    )
    assert abs_outside.status_code == 400

    non_csv = api_client.post(
        "/sources/seed",
        json={"mode": "csv", "csv_path": "data/expected/expected_schema.json"},
    )
    assert non_csv.status_code == 400


@pytest.mark.api
def test_optional_api_key_protects_write_routes_while_allowing_public_reads(api_client, monkeypatch):
    monkeypatch.setenv("MIGRATEX_API_KEY", "secret-deploy-token")

    # Public read-only endpoints work without an API key
    assert api_client.get("/health").status_code == 200
    assert api_client.get("/").status_code == 200
    assert api_client.get("/migrations").status_code == 200

    # Mutating / diagnostic endpoints require the API key
    assert api_client.post("/sources/seed", json={"mode": "csv"}).status_code == 401
    assert api_client.post("/sources/seed", json={"mode": "csv"}, headers={"X-API-Key": "wrong-key"}).status_code == 401
    assert api_client.post("/migrations", json={"batch_size": 10}).status_code == 401
    assert api_client.get("/migrations/failed").status_code == 401

    # Authenticated seed + create + start + validate + signoff succeed
    auth_headers = {"Authorization": "Bearer secret-deploy-token"}
    assert (
        api_client.post(
            "/sources/seed",
            json={"mode": "csv", "csv_path": "data/source/customers_source.csv"},
            headers=auth_headers,
        ).status_code
        == 200
    )
    job_resp = api_client.post("/migrations", json={"batch_size": 10}, headers=auth_headers)
    assert job_resp.status_code == 201
    job_id = job_resp.json()["job_id"]

    # Unauthenticated mutation attempts on that job are blocked
    assert api_client.post(f"/migrations/{job_id}/start?background=false").status_code == 401
    assert api_client.post(f"/migrations/{job_id}/pause").status_code == 401
    assert api_client.post(f"/migrations/{job_id}/resume").status_code == 401
    assert api_client.post(f"/migrations/{job_id}/retry").status_code == 401
    assert api_client.post(f"/migrations/{job_id}/rollback").status_code == 401
    assert api_client.post(f"/migrations/{job_id}/validate").status_code == 401
    assert (
        api_client.post(
            f"/migrations/{job_id}/signoff",
            json={"decision": "APPROVED", "reviewer": "qa"},
        ).status_code
        == 401
    )
    assert api_client.get(f"/migrations/{job_id}/report?save=true").status_code == 401

    # Public read-only job, report, HTML report, and signoff views work without an API key
    assert api_client.get(f"/migrations/{job_id}").status_code == 200
    assert api_client.get(f"/migrations/{job_id}/report").status_code == 200
    assert api_client.get(f"/migrations/{job_id}/report?format=html").status_code == 200
    assert api_client.get(f"/migrations/{job_id}/signoffs").status_code == 200

    # Authenticated start & validate succeed
    assert (
        api_client.post(
            f"/migrations/{job_id}/start?background=false",
            headers={"X-API-Key": "secret-deploy-token"},
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/migrations/{job_id}/validate",
            headers={"X-API-Key": "secret-deploy-token"},
        ).status_code
        == 200
    )


@pytest.mark.integration
def test_job_manager_shutdown_pauses_and_joins_active_worker(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 20, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    job = manager.create_job(batch_size=10)

    worker_entered = threading.Event()
    release_worker = threading.Event()

    def hold_batch_one(_jid: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 1:
            worker_entered.set()
            release_worker.wait(timeout=5.0)

    manager.start_job(job.job_id, background=True, fault_injector=hold_batch_one)
    assert worker_entered.wait(timeout=5.0)

    timer = threading.Timer(0.05, release_worker.set)
    timer.start()
    try:
        manager.shutdown(timeout=10.0)
    finally:
        timer.cancel()

    stopped_job = manager.get_job(job.job_id)
    assert stopped_job.status == "PAUSED"
    assert stopped_job.completed_batches == 1


@pytest.mark.integration
def test_concurrent_create_job_produces_unique_ids(isolated_db_manager):
    with isolated_db_manager.legacy_session() as src:
        source_db.seed_synthetic_customers(src, 10, start_id=1001)

    manager = JobManager(db_manager=isolated_db_manager)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        jobs = list(pool.map(lambda _: manager.create_job(batch_size=5), range(6)))

    job_ids = [j.job_id for j in jobs]
    assert len(set(job_ids)) == 6


@pytest.mark.unit
def test_logger_stream_only_mode_works_without_creating_files(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("MIGRATEX_LOG_TO_FILE", "false")
    logger_name = "tests.deploy_readiness.stream_only"
    existing = logging.getLogger(logger_name)
    existing.handlers.clear()

    log_target = tmp_path / "should_not_exist" / "app.log"
    logger = get_logger(logger_name, log_file=log_target)
    logger.info("stream only test message")
    assert len(logger.handlers) == 1
    assert isinstance(logger.handlers[0], logging.StreamHandler)
    assert not isinstance(logger.handlers[0], logging.FileHandler)
    assert not log_target.exists()
    existing.handlers.clear()


@pytest.mark.unit
def test_database_manager_uses_shared_database_url_fallback_and_respects_overrides(monkeypatch):
    from src.database.connection import DatabaseManager

    monkeypatch.delenv("MIGRATEX_LEGACY_DB_URL", raising=False)
    monkeypatch.delenv("MIGRATEX_MODERN_DB_URL", raising=False)
    monkeypatch.delenv("MIGRATEX_METADATA_DB_URL", raising=False)
    monkeypatch.delenv("LEGACY_DB_URL", raising=False)
    monkeypatch.delenv("MODERN_DB_URL", raising=False)
    monkeypatch.delenv("METADATA_DB_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@render-db:5432/migratex")

    # Avoid creating real Postgres connections by intercepting _build_engine
    built_urls: list[str] = []

    def fake_build_engine(url: str):
        built_urls.append(url)
        return f"engine:{url}"

    monkeypatch.setattr("src.database.connection._build_engine", fake_build_engine)
    mgr = DatabaseManager()
    expected = "postgresql+psycopg://user:pass@render-db:5432/migratex"
    assert mgr.legacy_url == expected
    assert mgr.modern_url == expected
    assert mgr.metadata_url == expected
    assert built_urls == [expected, expected, expected]

    monkeypatch.setenv("MIGRATEX_LEGACY_DB_URL", "postgresql://other:pw@host:5432/legacy")
    mgr2 = DatabaseManager()
    assert mgr2.legacy_url == "postgresql+psycopg://other:pw@host:5432/legacy"
    assert mgr2.modern_url == expected
    assert mgr2.metadata_url == expected


@pytest.mark.unit
def test_postgresql_upsert_statements_compile_cleanly():
    from sqlalchemy.dialects import postgresql

    from src.database.models import LegacyCustomer, MigrationTargetSnapshot, ModernAccount, ModernCustomer

    pg_dialect = postgresql.dialect()
    pg_insert = postgresql.insert

    cust_stmt = pg_insert(ModernCustomer)
    cust_sql = str(
        cust_stmt.on_conflict_do_update(
            index_elements=["customer_id"],
            set_={"full_name": cust_stmt.excluded.full_name},
        ).compile(dialect=pg_dialect)
    )
    assert "ON CONFLICT (customer_id) DO UPDATE SET" in cust_sql

    acct_stmt = pg_insert(ModernAccount)
    acct_sql = str(
        acct_stmt.on_conflict_do_update(
            index_elements=["account_id"],
            set_={"balance": acct_stmt.excluded.balance},
        ).compile(dialect=pg_dialect)
    )
    assert "ON CONFLICT (account_id) DO UPDATE SET" in acct_sql

    snap_sql = str(
        pg_insert(MigrationTargetSnapshot)
        .on_conflict_do_nothing(index_elements=["job_id", "table_name", "record_id"])
        .compile(dialect=pg_dialect)
    )
    assert "ON CONFLICT (job_id, table_name, record_id) DO NOTHING" in snap_sql

    leg_stmt = pg_insert(LegacyCustomer)
    leg_sql = str(
        leg_stmt.on_conflict_do_update(
            index_elements=["customer_id"],
            set_={"first_name": leg_stmt.excluded.first_name},
        ).compile(dialect=pg_dialect)
    )
    assert "ON CONFLICT (customer_id) DO UPDATE SET" in leg_sql


@pytest.mark.unit
def test_build_engine_handles_empty_pool_env_vars(monkeypatch):
    from src.database.connection import _build_engine

    captured: dict[str, object] = {}

    def fake_create_engine(url: str, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return "pg-engine"

    monkeypatch.setenv("MIGRATEX_DB_POOL_SIZE", "")
    monkeypatch.setenv("MIGRATEX_DB_MAX_OVERFLOW", "")
    monkeypatch.setattr("src.database.connection.create_engine", fake_create_engine)

    engine = _build_engine("postgresql://u:p@host:5432/migratex")
    assert engine == "pg-engine"
    assert captured["pool_size"] == 5
    assert captured["max_overflow"] == 10
    assert captured["pool_pre_ping"] is True


@pytest.mark.unit
def test_render_deployment_files_are_consistent():
    root = Path(__file__).resolve().parents[2]
    render_yaml = (root / "render.yaml").read_text(encoding="utf-8")
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    start_script = (root / "scripts/start_server.sh").read_text(encoding="utf-8")

    assert "runtime: docker" in render_yaml
    assert "healthCheckPath: /health" in render_yaml
    assert "property: connectionString" in render_yaml
    assert 'CMD ["./scripts/start_server.sh"]' in dockerfile
    assert "alembic upgrade head" in start_script
    assert "uvicorn src.api.main:app" in start_script
    assert "--workers 1" in start_script


