"""Command-line interface for running MigrateX workflows without needing an HTTP server."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from src.database import source_db
from src.database.connection import get_db_manager
from src.orchestrator.job_manager import JobManager
from src.reporting.report_generator import ReportGenerator
from src.reporting.signoff_manager import SignoffManager
from src.validators.migration_validator import validate_database_migration


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="migratex", description="MigrateX Automated Database Migration CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    seed_parser = subparsers.add_parser("seed", help="Seed legacy_db from CSV or synthetic records")
    seed_parser.add_argument("--mode", choices=["csv", "synthetic"], default="csv")
    seed_parser.add_argument("--csv-path", default="data/source/customers_source.csv")
    seed_parser.add_argument("--count", type=int, default=1000)
    seed_parser.add_argument("--no-clear", action="store_true")

    start_parser = subparsers.add_parser("migrate", help="Create and run a batched database migration job")
    start_parser.add_argument("--source", default="legacy_db")
    start_parser.add_argument("--target", default="modern_db")
    start_parser.add_argument("--batch-size", type=int, default=1000)
    start_parser.add_argument("--max-retries", type=int, default=3)

    val_parser = subparsers.add_parser("validate", help="Run independent DB-to-DB validation")
    val_parser.add_argument("--job-id", default=None)

    rep_parser = subparsers.add_parser("report", help="Generate JSON and HTML quality reports")
    rep_parser.add_argument("job_id")
    rep_parser.add_argument("--output-dir", default="reports")

    sign_parser = subparsers.add_parser("signoff", help="Submit migration sign-off decision")
    sign_parser.add_argument("job_id")
    sign_parser.add_argument("--decision", choices=["APPROVED", "REJECTED"], required=True)
    sign_parser.add_argument("--reviewer", required=True)
    sign_parser.add_argument("--comments", default=None)

    args = parser.parse_args(argv)
    db_manager = get_db_manager()

    if args.command == "seed":
        with db_manager.legacy_session() as src:
            if args.mode == "csv":
                count = source_db.seed_from_csv(src, Path(args.csv_path), clear_existing=not args.no_clear)
            else:
                count = source_db.seed_synthetic_customers(src, args.count, clear_existing=not args.no_clear)
        print(json.dumps({"seeded_customers": count}, indent=2))
        return 0

    if args.command == "migrate":
        job_manager = JobManager(db_manager=db_manager)
        job = job_manager.create_job(
            source_name=args.source,
            target_name=args.target,
            batch_size=args.batch_size,
            max_retries=args.max_retries,
        )
        finished = job_manager.start_job(job.job_id, background=False)
        print(
            json.dumps(
                {
                    "job_id": finished.job_id,
                    "status": finished.status,
                    "total_records": finished.total_records,
                    "processed_records": finished.processed_records,
                    "completed_batches": finished.completed_batches,
                    "total_batches": finished.total_batches,
                },
                indent=2,
            )
        )
        return 0 if finished.status == "COMPLETED" else 1

    if args.command == "validate":
        result = validate_database_migration(db_manager, job_id=args.job_id, persist=args.job_id is not None)
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "PASSED" else 1

    if args.command == "report":
        generator = ReportGenerator(db_manager=db_manager, output_dir=Path(args.output_dir))
        paths = generator.write_reports(args.job_id)
        print(json.dumps({k: str(v) for k, v in paths.items()}, indent=2))
        return 0

    if args.command == "signoff":
        mgr = SignoffManager(db_manager=db_manager)
        record = mgr.submit_signoff(
            args.job_id, decision=args.decision, reviewer=args.reviewer, comments=args.comments
        )
        print(json.dumps(record, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
