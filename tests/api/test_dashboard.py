"""API tests for the single-page FastAPI HTML/JS control dashboard."""

from __future__ import annotations

import pytest


@pytest.mark.api
def test_dashboard_html_serves_jobs_actions_and_checksum_summary(api_client):
    for route in ("/", "/dashboard"):
        resp = api_client.get(route)
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
        html = resp.text
        assert "MigrateX Control Dashboard" in html
        assert "Migration Jobs" in html
        assert "SHA256 Checksum Result" in html
        assert 'data-action="start"' in html
        assert 'data-action="validate"' in html
        assert 'data-action="rollback"' in html
        assert "/migrations/" in html
        assert "/report" in html


@pytest.mark.api
def test_dashboard_backed_endpoints_seed_run_validate_checksum_and_rollback(api_client):
    seed_resp = api_client.post(
        "/sources/seed",
        json={"mode": "csv", "csv_path": "data/source/customers_source.csv", "clear_existing": True},
    )
    assert seed_resp.status_code == 200
    assert seed_resp.json()["seeded_customers"] == 25

    job_resp = api_client.post(
        "/migrations",
        json={"source": "legacy_db", "target": "modern_db", "batch_size": 10},
    )
    assert job_resp.status_code == 201
    job_id = job_resp.json()["job_id"]

    start_resp = api_client.post(f"/migrations/{job_id}/start?background=false")
    assert start_resp.status_code == 200
    assert start_resp.json()["status"] == "COMPLETED"

    val_resp = api_client.post(f"/migrations/{job_id}/validate")
    assert val_resp.status_code == 200
    assert val_resp.json()["status"] == "PASSED"
    assert val_resp.json()["checksum_mismatches"] == 0

    rep_resp = api_client.get(f"/migrations/{job_id}/report")
    assert rep_resp.status_code == 200
    report = rep_resp.json()
    checksums = report["validation"]["checksums"]
    assert checksums["customers"]["source_digest"] == checksums["customers"]["target_digest"]
    assert checksums["accounts"]["source_digest"] == checksums["accounts"]["target_digest"]

    rb_resp = api_client.post(f"/migrations/{job_id}/rollback")
    assert rb_resp.status_code == 200
    assert rb_resp.json()["status"] == "ROLLED_BACK"
    assert rb_resp.json()["deleted_customers"] == 25
