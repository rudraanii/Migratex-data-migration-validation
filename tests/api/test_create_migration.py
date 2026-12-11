"""API tests for health check, source seeding, and migration job creation."""

from __future__ import annotations

import pytest


@pytest.mark.api
def test_health_and_seed_and_create_migration(api_client):
    health = api_client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    assert health.json()["databases"] == {
        "legacy_db": True,
        "modern_db": True,
        "metadata_db": True,
    }

    seed_resp = api_client.post(
        "/sources/seed",
        json={"mode": "csv", "csv_path": "data/source/customers_source.csv", "clear_existing": True},
    )
    assert seed_resp.status_code == 200
    assert seed_resp.json()["seeded_customers"] == 25

    create_resp = api_client.post(
        "/migrations",
        json={"source": "legacy_db", "target": "modern_db", "batch_size": 10},
    )
    assert create_resp.status_code == 201
    payload = create_resp.json()
    assert payload["job_id"] == "MIG-001"
    assert payload["status"] == "CREATED"
    assert payload["total_records"] == 25
    assert payload["total_batches"] == 3

    list_resp = api_client.get("/migrations")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    detail_resp = api_client.get("/migrations/MIG-001")
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["batches"]) == 3


@pytest.mark.api
@pytest.mark.negative
def test_create_migration_rejects_invalid_payload_and_missing_job_returns_404(api_client):
    invalid_batch = api_client.post("/migrations", json={"batch_size": 0})
    assert invalid_batch.status_code == 422

    missing_csv = api_client.post(
        "/sources/seed",
        json={"mode": "csv", "csv_path": "data/source/does_not_exist.csv"},
    )
    assert missing_csv.status_code == 400

    missing_job = api_client.get("/migrations/MIG-999")
    assert missing_job.status_code == 404
