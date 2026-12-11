"""Locust load-testing user behaviors for the MigrateX FastAPI backend."""

from __future__ import annotations

import threading

from locust import HttpUser, between, task

_SEED_LOCK = threading.Lock()
_SEEDED = False


class MigrateXOperator(HttpUser):
    """Simulates concurrent operators checking health, creating/monitoring jobs, and reading reports."""

    wait_time = between(0.2, 1.0)

    def on_start(self) -> None:
        global _SEEDED
        self.last_job_id: str | None = None
        with _SEED_LOCK:
            if not _SEEDED:
                with self.client.post(
                    "/sources/seed",
                    json={"mode": "synthetic", "synthetic_count": 200, "clear_existing": True},
                    name="/sources/seed",
                    catch_response=True,
                ) as resp:
                    if resp.status_code != 200:
                        resp.failure(f"Seed failed: HTTP {resp.status_code}")
                    else:
                        _SEEDED = True

    @task(3)
    def check_health(self) -> None:
        with self.client.get("/health", name="/health", catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(3)
    def list_migrations(self) -> None:
        with self.client.get("/migrations", name="/migrations [list]", catch_response=True) as resp:
            if resp.status_code != 200:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(2)
    def create_and_run_migration(self) -> None:
        with self.client.post(
            "/migrations",
            json={"source": "legacy_db", "target": "modern_db", "batch_size": 100},
            name="/migrations [create]",
            catch_response=True,
        ) as create_resp:
            if create_resp.status_code != 201:
                create_resp.failure(f"Create failed: HTTP {create_resp.status_code}")
                return
            job_id = create_resp.json()["job_id"]
            self.last_job_id = job_id

        with self.client.post(
            f"/migrations/{job_id}/start?background=true",
            name="/migrations/{id}/start",
            catch_response=True,
        ) as start_resp:
            if start_resp.status_code not in (200, 409):
                start_resp.failure(f"Start failed: HTTP {start_resp.status_code}")

    @task(2)
    def inspect_job_and_report(self) -> None:
        if not self.last_job_id:
            return
        with self.client.get(
            f"/migrations/{self.last_job_id}", name="/migrations/{id}", catch_response=True
        ) as detail_resp:
            if detail_resp.status_code != 200:
                detail_resp.failure(f"Get job failed: HTTP {detail_resp.status_code}")

        with self.client.get(
            f"/migrations/{self.last_job_id}/report",
            name="/migrations/{id}/report",
            catch_response=True,
        ) as report_resp:
            if report_resp.status_code != 200:
                report_resp.failure(f"Get report failed: HTTP {report_resp.status_code}")

    @task(1)
    def check_failed_jobs(self) -> None:
        with self.client.get(
            "/migrations/failed", name="/migrations/failed", catch_response=True
        ) as resp:
            if resp.status_code != 200:
                resp.failure(f"Failed-jobs check failed: HTTP {resp.status_code}")
