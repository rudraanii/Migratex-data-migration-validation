"""API tests for independent validation, JSON/HTML reporting, and sign-off gating."""

from __future__ import annotations

import pytest


@pytest.mark.api
def test_validation_reporting_and_signoff_workflow(api_client):
    api_client.post("/sources/seed", json={"mode": "csv", "clear_existing": True})
    job_id = api_client.post("/migrations", json={"batch_size": 15}).json()["job_id"]
    api_client.post(f"/migrations/{job_id}/start?background=false")

    # Approval must be blocked before independent validation runs
    blocked_signoff = api_client.post(
        f"/migrations/{job_id}/signoff",
        json={"decision": "APPROVED", "reviewer": "release-mgr"},
    )
    assert blocked_signoff.status_code == 409

    # Run independent validation
    val_resp = api_client.post(f"/migrations/{job_id}/validate")
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["status"] == "PASSED"
    assert val_data["source_count"] == 25
    assert val_data["target_count"] == 25
    assert val_data["missing_count"] == 0
    assert val_data["duplicate_count"] == 0
    assert val_data["referential_integrity_errors"] == 0
    assert all(val_data["checks"].values())

    # JSON report
    report_json = api_client.get(f"/migrations/{job_id}/report")
    assert report_json.status_code == 200
    assert report_json.json()["ready_for_signoff"] is True
    assert report_json.json()["approval_status"] == "READY_FOR_SIGNOFF"

    # HTML report
    report_html = api_client.get(f"/migrations/{job_id}/report?format=html")
    assert report_html.status_code == 200
    assert "MigrateX — Migration Report" in report_html.text

    # Submit approval
    signoff_resp = api_client.post(
        f"/migrations/{job_id}/signoff",
        json={"decision": "APPROVED", "reviewer": "release-mgr", "comments": "Verified all checks."},
    )
    assert signoff_resp.status_code == 201
    assert signoff_resp.json()["decision"] == "APPROVED"

    history_resp = api_client.get(f"/migrations/{job_id}/signoffs")
    assert history_resp.status_code == 200
    assert len(history_resp.json()) == 1

    final_report = api_client.get(f"/migrations/{job_id}/report").json()
    assert final_report["approval_status"] == "APPROVED"
