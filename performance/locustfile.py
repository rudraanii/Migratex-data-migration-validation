"""Locust load-testing user behaviors for the MigrateX FastAPI backend."""

from __future__ import annotations

from locust import HttpUser, between, task


class MigrateXOperator(HttpUser):
    """Simulates concurrent operators checking health, creating/monitoring jobs, and reading reports."""

    wait_time = between(0.2, 1.0)

    def on_start(self) -> None:
        self.client.post(
            "/sources/seed",
            json={"mode": "synthetic", "synthetic_count": 200, "clear_existing": False},
            name="/sources/seed",
        )
        self.last_job_id: str | None = None

    @task(3)
    def check_health(self) -> None:
        self.client.get("/health", name="/health")

    @task(3)
    def list_migrations(self) -> None:
        self.client.get("/migrations", name="/migrations [list]")

    @task(2)
    def create_and_run_migration(self) -> None:
        create_resp = self.client.post(
            "/migrations",
            json={"source": "legacy_db", "target": "modern_db", "batch_size": 100},
            name="/migrations [create]",
        )
        if create_resp.status_code == 201:
            job_id = create_resp.json()["job_id"]
            self.last_job_id = job_id
            self.client.post(f"/migrations/{job_id}/start?background=true", name="/migrations/{id}/start")

    @task(2)
    def inspect_job_and_report(self) -> None:
        if not self.last_job_id:
            return
        self.client.get(f"/migrations/{self.last_job_id}", name="/migrations/{id}")
        self.client.get(f"/migrations/{self.last_job_id}/report", name="/migrations/{id}/report")

    @task(1)
    def check_failed_jobs(self) -> None:
        self.client.get("/migrations/failed", name="/migrations/failed")
