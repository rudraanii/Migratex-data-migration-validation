"""JSON and HTML report generation for MigrateX migration jobs."""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
from typing import Any

from src.database.connection import DatabaseManager, get_db_manager
from src.reporting.migration_summary import build_migration_summary


class ReportGenerator:
    """Renders traceable JSON and HTML migration quality reports."""

    def __init__(
        self,
        db_manager: DatabaseManager | None = None,
        output_dir: str | Path = Path("reports"),
    ) -> None:
        self.db_manager = db_manager or get_db_manager()
        self.output_dir = Path(output_dir)

    def generate_summary(self, job_id: str) -> dict[str, Any]:
        return build_migration_summary(job_id, db_manager=self.db_manager)

    def render_html(self, summary: dict[str, Any]) -> str:
        val = summary.get("validation") or {}
        pass_pct = val.get("pass_percentage", 0.0)
        checklist = summary.get("validation_checklist", {})
        checklist_items = "\n".join(
            f"<li><strong>{'[x]' if ok else '[ ]'}</strong> {escape(name.replace('_', ' ').title())}</li>"
            for name, ok in checklist.items()
        )

        batch_rows = "\n".join(
            "<tr>"
            f"<td>{b['batch_number']:03d}</td>"
            f"<td>{b['start_customer_id']}–{b['end_customer_id']}</td>"
            f"<td>{b['record_count']}</td>"
            f"<td>{b['processed_count']}</td>"
            f"<td><span class='badge badge-{escape(b['status'].lower())}'>{escape(b['status'])}</span></td>"
            f"<td>{b['retry_count']}</td>"
            f"<td>{b['duration_ms'] if b['duration_ms'] is not None else '-'}</td>"
            f"<td>{escape(b['error_message'] or '-')}</td>"
            "</tr>"
            for b in summary.get("batches", [])
        )

        failed_rows = "\n".join(
            "<tr>"
            f"<td>{f['batch_number']:03d}</td>"
            f"<td>{f['customer_id'] if f['customer_id'] is not None else '-'}</td>"
            f"<td>{escape(f['error_type'])}</td>"
            f"<td>{escape(f['error_message'])}</td>"
            f"<td>{'Yes' if f['recoverable'] else 'No'}</td>"
            f"<td>{'Resolved' if f['resolved'] else 'Open'}</td>"
            "</tr>"
            for f in summary.get("failed_records", [])
        ) or "<tr><td colspan='6'>No failed records logged.</td></tr>"

        signoff_rows = "\n".join(
            "<tr>"
            f"<td>{escape(s['decision'])}</td>"
            f"<td>{escape(s['reviewer'])}</td>"
            f"<td>{escape(s['comments'] or '-')}</td>"
            f"<td>{escape(s['created_at'] or '-')}</td>"
            "</tr>"
            for s in summary.get("signoff_history", [])
        ) or "<tr><td colspan='4'>No sign-off decisions recorded yet.</td></tr>"

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>MigrateX Report — {escape(summary['job_id'])}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 2rem; color: #1f2937; background: #f9fafb; }}
    .header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 1.5rem; }}
    .cards {{ display: grid; grid-template-columns: repeat(4, minmax(160px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }}
    .card {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 1rem; }}
    .card .value {{ font-size: 1.75rem; font-weight: 700; color: #111827; }}
    .card .label {{ font-size: 0.875rem; color: #6b7280; }}
    .section {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 1.25rem; margin-bottom: 1.25rem; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.875rem; }}
    th, td {{ text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid #e5e7eb; }}
    th {{ background: #f3f4f6; font-weight: 600; }}
    .badge {{ padding: 0.2rem 0.5rem; border-radius: 999px; font-size: 0.75rem; font-weight: 600; background: #e5e7eb; }}
    .badge-completed, .badge-passed, .badge-approved {{ background: #d1fae5; color: #065f46; }}
    .badge-failed, .badge-rejected, .badge-blocked {{ background: #fee2e2; color: #991b1b; }}
    .badge-paused, .badge-running, .badge-pending {{ background: #fef3c7; color: #92400e; }}
    ul.checklist {{ list-style: none; padding: 0; columns: 2; }}
    ul.checklist li {{ margin-bottom: 0.4rem; }}
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1>MigrateX — Migration Report</h1>
      <p>Job ID: <strong>{escape(summary['job_id'])}</strong> | Source: <code>{escape(summary['source_name'])}</code> &rarr; Target: <code>{escape(summary['target_name'])}</code></p>
    </div>
    <div>
      <span class="badge badge-{escape(summary['status'].lower())}">Job: {escape(summary['status'])}</span>
      <span class="badge badge-{escape(summary['approval_status'].lower())}">Sign-off: {escape(summary['approval_status'])}</span>
    </div>
  </div>

  <div class="cards">
    <div class="card"><div class="value">{summary['total_records']:,}</div><div class="label">Total Source Records</div></div>
    <div class="card"><div class="value">{summary['successfully_migrated']:,}</div><div class="label">Successfully Migrated</div></div>
    <div class="card"><div class="value">{summary['failed_records_count']:,}</div><div class="label">Open Failed Records</div></div>
    <div class="card"><div class="value">{pass_pct:.0f}%</div><div class="label">Validation Checks Passed</div></div>
  </div>

  <div class="section">
    <h2>Validation Checklist</h2>
    <p>Validation Status: <strong>{escape(val.get('status', 'NOT_RUN'))}</strong></p>
    <ul class="checklist">{checklist_items}</ul>
  </div>

  <div class="section">
    <h2>Batch Execution Summary ({summary['completed_batches']}/{summary['total_batches']} Completed)</h2>
    <table>
      <thead><tr><th>Batch</th><th>Customer Range</th><th>Records</th><th>Processed</th><th>Status</th><th>Retries</th><th>Duration (ms)</th><th>Error</th></tr></thead>
      <tbody>{batch_rows}</tbody>
    </table>
  </div>

  <div class="section">
    <h2>Failed Records Log</h2>
    <table>
      <thead><tr><th>Batch</th><th>Customer ID</th><th>Error Type</th><th>Message</th><th>Recoverable</th><th>State</th></tr></thead>
      <tbody>{failed_rows}</tbody>
    </table>
  </div>

  <div class="section">
    <h2>Sign-Off Audit History</h2>
    <table>
      <thead><tr><th>Decision</th><th>Reviewer</th><th>Comments</th><th>Timestamp</th></tr></thead>
      <tbody>{signoff_rows}</tbody>
    </table>
  </div>
</body>
</html>"""

    def write_reports(self, job_id: str) -> dict[str, Path]:
        """Write JSON and HTML reports for job_id into output_dir."""
        summary = self.generate_summary(job_id)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        json_path = self.output_dir / f"{job_id}_report.json"
        html_path = self.output_dir / f"{job_id}_report.html"
        json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        html_path.write_text(self.render_html(summary), encoding="utf-8")
        return {"json": json_path, "html": html_path}
