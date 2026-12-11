"""API tests for starting, pausing, resuming, retrying, and rolling back migration jobs."""

from __future__ import annotations

import pytest


@pytest.mark.api
def test_start_pause_resume_and_rollback_lifecycle(api_client):
    api_client.post("/sources/seed", json={"mode": "synthetic", "synthetic_count": 60, "clear_existing": True})
    job = api_client.post("/migrations", json={"batch_size": 20}).json()
    job_id = job["job_id"]

    # Pause created job -> transitions to PAUSED
    paused = api_client.post(f"/migrations/{job_id}/pause")
    assert paused.status_code == 200
    assert paused.json()["status"] == "PAUSED"

    # Resume and execute inline (?background=false) to completion
    resumed = api_client.post(f"/migrations/{job_id}/resume?background=false")
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "COMPLETED"
    assert resumed.json()["processed_records"] == 60
    assert resumed.json()["completed_batches"] == 3

    # Cannot pause or re-start an already completed job
    assert api_client.post(f"/migrations/{job_id}/pause").status_code == 409
    assert api_client.post(f"/migrations/{job_id}/start").status_code == 409

    # Rollback completed/unaccepted migration removes target records
    rolled_back = api_client.post(f"/migrations/{job_id}/rollback")
    assert rolled_back.status_code == 200
    assert rolled_back.json()["status"] == "ROLLED_BACK"
    assert rolled_back.json()["deleted_customers"] == 60


@pytest.mark.api
def test_background_execution_and_failed_job_detection_endpoint(api_client):
    api_client.post("/sources/seed", json={"mode": "csv", "clear_existing": True})
    job_id = api_client.post("/migrations", json={"batch_size": 10}).json()["job_id"]

    started = api_client.post(f"/migrations/{job_id}/start?background=true")
    assert started.status_code == 200

    # Wait on background worker via app state JobManager so test stays deterministic
    job_manager = api_client.app.state.job_manager
    finished = job_manager.wait_for_job(job_id, timeout=10.0)
    assert finished.status == "COMPLETED"

    failed_list = api_client.get("/migrations/failed")
    assert failed_list.status_code == 200
    assert failed_list.json() == []


@pytest.mark.api
def test_retry_failed_job_endpoint_recovers_failed_batches(api_client):
    from src.orchestrator.retry_manager import RecoverableMigrationError

    api_client.post("/sources/seed", json={"mode": "synthetic", "synthetic_count": 40, "clear_existing": True})
    job_id = api_client.post("/migrations", json={"batch_size": 20, "max_retries": 0}).json()["job_id"]

    job_manager = api_client.app.state.job_manager

    def fail_batch2(_jid: str, batch_number: int, _attempt: int) -> None:
        if batch_number == 2:
            raise RecoverableMigrationError("Simulated timeout")

    job_manager.start_job(job_id, background=False, fault_injector=fail_batch2)

    failed_jobs = api_client.get("/migrations/failed").json()
    assert len(failed_jobs) == 1
    assert failed_jobs[0]["job_id"] == job_id
    assert failed_jobs[0]["status"] == "FAILED"

    retried = api_client.post(f"/migrations/{job_id}/retry?background=false")
    assert retried.status_code == 200
    assert retried.json()["status"] == "COMPLETED"
    assert retried.json()["processed_records"] == 40

    # Retrying when no failed batches exist returns 409 Conflict
    assert api_client.post(f"/migrations/{job_id}/retry?background=false").status_code == 409


@pytest.mark.api
def test_rollback_endpoint_returns_409_when_worker_alive(api_client, monkeypatch):
    api_client.post("/sources/seed", json={"mode": "csv", "clear_existing": True})
    job_id = api_client.post("/migrations", json={"batch_size": 10}).json()["job_id"]
    job_manager = api_client.app.state.job_manager

    def simulate_alive_worker(_jid: str):
        raise ValueError(f"Cannot rollback job '{_jid}': migration worker is still alive")

    monkeypatch.setattr(job_manager, "rollback_job", simulate_alive_worker)
    resp = api_client.post(f"/migrations/{job_id}/rollback")
    assert resp.status_code == 409
    assert "still alive" in resp.json()["detail"]


