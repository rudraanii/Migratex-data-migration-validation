"""Unit/CLI integration tests for src/cli.py commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src import cli
from src.database.connection import reset_db_manager


@pytest.mark.unit
def test_cli_end_to_end_workflow(isolated_db_manager, tmp_path: Path, capsys):
    reset_db_manager(isolated_db_manager)
    try:
        assert cli.main(["seed", "--mode", "csv", "--csv-path", "data/source/customers_source.csv"]) == 0
        seed_out = json.loads(capsys.readouterr().out)
        assert seed_out["seeded_customers"] == 25

        assert cli.main(["migrate", "--batch-size", "10"]) == 0
        mig_out = json.loads(capsys.readouterr().out)
        assert mig_out["job_id"] == "MIG-001"
        assert mig_out["status"] == "COMPLETED"

        assert cli.main(["validate", "--job-id", "MIG-001"]) == 0
        val_out = json.loads(capsys.readouterr().out)
        assert val_out["status"] == "PASSED"

        out_dir = tmp_path / "cli_reports"
        assert cli.main(["report", "MIG-001", "--output-dir", str(out_dir)]) == 0
        rep_out = json.loads(capsys.readouterr().out)
        assert Path(rep_out["json"]).exists()
        assert Path(rep_out["html"]).exists()

        assert (
            cli.main(
                [
                    "signoff",
                    "MIG-001",
                    "--decision",
                    "APPROVED",
                    "--reviewer",
                    "cli-tester",
                    "--comments",
                    "Looks good",
                ]
            )
            == 0
        )
        sign_out = json.loads(capsys.readouterr().out)
        assert sign_out["decision"] == "APPROVED"
    finally:
        reset_db_manager()
