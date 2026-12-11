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
        val_details = val.get("details") or {}
        pass_pct = val.get("pass_percentage", 0.0)
        checklist = summary.get("validation_checklist", {})
        checklist_items = "\n".join(
            f"<li><strong>{'[x]' if ok else '[ ]'}</strong> {escape(name.replace('_', ' ').title())}</li>"
            for name, ok in checklist.items()
        )

        val_status = val.get("status", "NOT_RUN")
        final_verdict = "PASS" if (summary["status"] == "COMPLETED" and val_status == "PASSED") else "FAIL"
        verdict_badge_cls = "passed" if final_verdict == "PASS" else "failed"

        src_cust = val.get("source_count", summary["total_records"])
        tgt_cust = val.get("target_count", summary["successfully_migrated"])
        src_acct = val.get("accounts_source_count", 0)
        tgt_acct = val.get("accounts_target_count", 0)
        cust_count_match = "MATCH" if src_cust == tgt_cust else "MISMATCH"
        acct_count_match = "MATCH" if src_acct == tgt_acct else "MISMATCH"

        missing_cust_ids = val_details.get("missing_customer_ids", [])
        extra_cust_ids = val_details.get("extra_customer_ids", [])
        missing_acct_ids = val_details.get("missing_account_ids", [])
        extra_acct_ids = val_details.get("extra_account_ids", [])

        checksums = val.get("checksums") or val_details.get("checksums") or {}
        checksum_rows = "\n".join(
            "<tr>"
            f"<td>{escape(entity.title())}</td>"
            f"<td><code>{escape(str(info.get('source_digest', '-')))}</code></td>"
            f"<td><code>{escape(str(info.get('target_digest', '-')))}</code></td>"
            f"<td>{info.get('mismatch_count', 0)}</td>"
            f"<td>{escape(', '.join(map(str, info.get('mismatched_ids', []))) or 'None')}</td>"
            "</tr>"
            for entity, info in checksums.items()
            if isinstance(info, dict)
        ) or "<tr><td colspan='5'>Checksum validation has not been executed yet.</td></tr>"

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
    th, td {{ text-align: left; padding: 0.5rem 0.75rem; border-bottom: 1px solid #e5e7eb; word-break: break-word; }}
    th {{ background: #f3f4f6; font-weight: 600; }}
    .badge {{ padding: 0.25rem 0.6rem; border-radius: 999px; font-size: 0.75rem; font-weight: 600; background: #e5e7eb; }}
    .badge-completed, .badge-passed, .badge-approved {{ background: #d1fae5; color: #065f46; }}
    .badge-failed, .badge-rejected, .badge-blocked {{ background: #fee2e2; color: #991b1b; }}
    .badge-paused, .badge-running, .badge-pending {{ background: #fef3c7; color: #92400e; }}
    ul.checklist {{ list-style: none; padding: 0; columns: 2; }}
    ul.checklist li {{ margin-bottom: 0.4rem; }}
    code {{ font-size: 0.78rem; background: #f3f4f6; padding: 0.1rem 0.3rem; border-radius: 4px; }}
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1>MigrateX — Migration Report</h1>
      <p>Job ID: <strong>{escape(summary['job_id'])}</strong> | Source: <code>{escape(summary['source_name'])}</code> &rarr; Target: <code>{escape(summary['target_name'])}</code></p>
    </div>
    <div>
      <span class="badge badge-{verdict_badge_cls}">Result: {final_verdict}</span>
      <span class="badge badge-{escape(summary['status'].lower())}">Job: {escape(summary['status'])}</span>
      <span class="badge badge-{escape(summary['approval_status'].lower())}">Sign-off: {escape(summary['approval_status'])}</span>
    </div>
  </div>

  <div class="cards">
    <div class="card"><div class="value">{summary['total_records']:,}</div><div class="label">Total Source Customers</div></div>
    <div class="card"><div class="value">{summary['successfully_migrated']:,}</div><div class="label">Customers Moved</div></div>
    <div class="card"><div class="value">{tgt_acct:,} / {src_acct:,}</div><div class="label">Accounts Moved</div></div>
    <div class="card"><div class="value">{pass_pct:.0f}%</div><div class="label">Validation Checks Passed</div></div>
  </div>

  <div class="section">
    <h2>Migration Proof &amp; Reconciliation Summary</h2>
    <table>
      <thead><tr><th>Entity / Metric</th><th>Source</th><th>Target</th><th>Status / Count</th><th>Sample IDs</th></tr></thead>
      <tbody>
        <tr><td>Customers Moved</td><td>{src_cust:,}</td><td>{tgt_cust:,}</td><td>{cust_count_match}</td><td>-</td></tr>
        <tr><td>Accounts Moved</td><td>{src_acct:,}</td><td>{tgt_acct:,}</td><td>{acct_count_match}</td><td>-</td></tr>
        <tr><td>Missing Customers</td><td>-</td><td>-</td><td>{val.get('missing_count', 0)}</td><td>{escape(', '.join(map(str, missing_cust_ids)) or 'None')}</td></tr>
        <tr><td>Extra Customers</td><td>-</td><td>-</td><td>{val.get('extra_count', 0)}</td><td>{escape(', '.join(map(str, extra_cust_ids)) or 'None')}</td></tr>
        <tr><td>Missing Accounts</td><td>-</td><td>-</td><td>{val.get('missing_account_count', 0)}</td><td>{escape(', '.join(map(str, missing_acct_ids)) or 'None')}</td></tr>
        <tr><td>Extra Accounts</td><td>-</td><td>-</td><td>{val.get('extra_account_count', 0)}</td><td>{escape(', '.join(map(str, extra_acct_ids)) or 'None')}</td></tr>
        <tr><td>Duplicate Records</td><td>-</td><td>-</td><td>{val.get('duplicate_count', 0)}</td><td>-</td></tr>
        <tr><td>Checksum Mismatches</td><td>-</td><td>-</td><td>{val.get('checksum_mismatches', 0)}</td><td>-</td></tr>
      </tbody>
    </table>
  </div>

  <div class="section">
    <h2>SHA256 Checksum Proof</h2>
    <table>
      <thead><tr><th>Entity</th><th>Source Digest (SHA256)</th><th>Target Digest (SHA256)</th><th>Mismatches</th><th>Mismatched IDs</th></tr></thead>
      <tbody>{checksum_rows}</tbody>
    </table>
  </div>

  <div class="section">
    <h2>Validation Checklist</h2>
    <p>Validation Status: <strong>{escape(val_status)}</strong> | Final Verdict: <strong>{final_verdict}</strong></p>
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
