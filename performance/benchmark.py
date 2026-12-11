"""Reproducible batch-size and throughput benchmark suite for MigrateX."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import tracemalloc

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import psutil

from src.database import source_db, target_db
from src.database.connection import DatabaseManager
from src.orchestrator.job_manager import JobManager
from src.validators.migration_validator import validate_database_migration


def run_benchmark(
    record_count: int,
    batch_sizes: list[int],
    output_dir: Path,
    *,
    validate_each_run: bool = True,
    trace_memory: bool = False,
) -> list[dict]:
    """Benchmark batched database migration across batch_sizes and write JSON/Markdown reports."""
    results: list[dict] = []
    process = psutil.Process(os.getpid())

    with tempfile.TemporaryDirectory(prefix="migratex_bench_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        for batch_size in batch_sizes:
            run_dir = tmp_path / f"bs_{batch_size}"
            run_dir.mkdir(parents=True, exist_ok=True)
            db_manager = DatabaseManager(
                legacy_url=f"sqlite:///{(run_dir / 'legacy.sqlite').as_posix()}",
                modern_url=f"sqlite:///{(run_dir / 'modern.sqlite').as_posix()}",
                metadata_url=f"sqlite:///{(run_dir / 'metadata.sqlite').as_posix()}",
            )
            db_manager.create_all_tables()
            try:
                seed_start = time.perf_counter()
                with db_manager.legacy_session() as src:
                    source_db.seed_synthetic_customers(src, record_count, start_id=1, generate_accounts=True)
                seed_elapsed = time.perf_counter() - seed_start

                job_manager = JobManager(db_manager=db_manager)
                job = job_manager.create_job(batch_size=batch_size)

                rss_before = process.memory_info().rss
                if trace_memory:
                    tracemalloc.start()
                mig_start = time.perf_counter()
                completed = job_manager.start_job(job.job_id, background=False)
                mig_elapsed = time.perf_counter() - mig_start
                peak_traced_mb = 0.0
                if trace_memory:
                    _, peak_bytes = tracemalloc.get_traced_memory()
                    tracemalloc.stop()
                    peak_traced_mb = round(peak_bytes / (1024 * 1024), 2)

                rss_after = process.memory_info().rss
                rss_mb = round(rss_after / (1024 * 1024), 2)
                rss_delta_mb = round((rss_after - rss_before) / (1024 * 1024), 2)

                batch_durations = sorted(
                    b.duration_ms for b in completed.batches if b.duration_ms is not None
                )
                avg_batch_ms = round(sum(batch_durations) / len(batch_durations), 2) if batch_durations else 0.0
                p95_idx = max(0, int(0.95 * (len(batch_durations) - 1))) if batch_durations else 0
                p95_batch_ms = round(batch_durations[p95_idx], 2) if batch_durations else 0.0

                validation_status = "SKIPPED"
                if validate_each_run:
                    val = validate_database_migration(db_manager, job_id=completed.job_id, persist=True)
                    validation_status = val["status"]

                with db_manager.modern_session() as tgt:
                    target_customers = target_db.count_customers(tgt)

                results.append(
                    {
                        "record_count": record_count,
                        "batch_size": batch_size,
                        "total_batches": completed.total_batches,
                        "status": completed.status,
                        "target_customers": target_customers,
                        "seed_seconds": round(seed_elapsed, 3),
                        "migration_seconds": round(mig_elapsed, 3),
                        "throughput_records_per_sec": round(record_count / mig_elapsed, 2),
                        "avg_batch_ms": avg_batch_ms,
                        "p95_batch_ms": p95_batch_ms,
                        "rss_delta_mb": rss_delta_mb,
                        "process_rss_mb": rss_mb,
                        "peak_traced_memory_mb": peak_traced_mb,
                        "validation_status": validation_status,
                    }
                )
            finally:
                db_manager.dispose()

    output_dir.mkdir(parents=True, exist_ok=True)
    report_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "record_count": record_count,
        "results": results,
    }
    json_path = output_dir / "benchmark_report.json"
    json_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

    md_lines = [
        "# MigrateX Batch Size Benchmark Report",
        "",
        f"- Generated at: `{report_payload['generated_at']}`",
        f"- Dataset size: **{record_count:,} customer records** (+ {record_count:,} linked accounts)",
        "",
        "| Batch Size | Batches | Duration (s) | Throughput (rec/s) | Avg Batch (ms) | P95 Batch (ms) | RSS Delta (MB) | RSS Mem (MB) | Validation |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in results:
        md_lines.append(
            f"| {r['batch_size']} | {r['total_batches']} | {r['migration_seconds']} | "
            f"{r['throughput_records_per_sec']} | {r['avg_batch_ms']} | {r['p95_batch_ms']} | "
            f"{r['rss_delta_mb']} | {r['process_rss_mb']} | {r['validation_status']} |"
        )
    md_path = output_dir / "benchmark_summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run MigrateX batch size benchmarks")
    parser.add_argument("--records", type=int, default=10_000)
    parser.add_argument("--batch-sizes", type=int, nargs="+", default=[500, 1000, 5000])
    parser.add_argument("--output-dir", default="performance/results")
    parser.add_argument("--skip-validation", action="store_true")
    parser.add_argument("--trace-memory", action="store_true")
    args = parser.parse_args()

    results = run_benchmark(
        args.records,
        args.batch_sizes,
        Path(args.output_dir),
        validate_each_run=not args.skip_validation,
        trace_memory=args.trace_memory,
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
