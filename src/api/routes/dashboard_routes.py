"""Single-page HTML + vanilla JavaScript control dashboard served by FastAPI."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["dashboard"])

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MigrateX Dashboard | Migration &amp; Validation</title>
  <style>
    :root {
      --bg: #f8fafc;
      --surface: #ffffff;
      --surface-muted: #f1f5f9;
      --border: #cbd5e1;
      --border-light: #e2e8f0;
      --text: #0f172a;
      --text-muted: #475569;
      --accent: #1d4ed8;
      --accent-hover: #1e40af;
      --ok-bg: #dcfce7;
      --ok-text: #166534;
      --warn-bg: #fef3c7;
      --warn-text: #92400e;
      --err-bg: #fee2e2;
      --err-text: #991b1b;
      --neutral-bg: #e2e8f0;
      --neutral-text: #334155;
      --radius: 8px;
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      line-height: 1.5;
      color: var(--text);
      background: var(--bg);
    }

    .container {
      max-inline-size: 1200px;
      margin-inline: auto;
      padding: 1.25rem 1.5rem 2.5rem;
    }

    header.topbar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 1rem;
      margin-block-end: 1.25rem;
      padding-block-end: 1rem;
      border-block-end: 1px solid var(--border);
    }

    h1 {
      margin: 0;
      font-size: 1.5rem;
      font-weight: 700;
      letter-spacing: -0.01em;
    }

    .subtitle {
      margin: 0.2rem 0 0;
      font-size: 0.9rem;
      color: var(--text-muted);
    }

    h2 {
      margin: 0 0 0.75rem;
      font-size: 1.1rem;
      font-weight: 600;
    }

    h3 {
      margin: 1rem 0 0.5rem;
      font-size: 0.95rem;
      font-weight: 600;
      color: var(--text);
    }

    .health-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.5rem;
    }

    .panel {
      background: var(--surface);
      border: 1px solid var(--border-light);
      border-radius: var(--radius);
      padding: 1rem 1.25rem;
      margin-block-end: 1.25rem;
      box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }

    .toolbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
    }

    .toolbar-group {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.6rem;
    }

    label {
      font-size: 0.875rem;
      font-weight: 500;
      color: var(--text-muted);
    }

    input[type="number"] {
      inline-size: 5.5rem;
      min-block-size: 2.25rem;
      padding: 0.35rem 0.55rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      font: inherit;
      font-size: 0.875rem;
      color: var(--text);
      background: var(--surface);
    }

    button {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-block-size: 2.25rem;
      min-inline-size: 2.25rem;
      padding: 0.4rem 0.85rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      background: var(--surface);
      color: var(--text);
      font: inherit;
      font-size: 0.85rem;
      font-weight: 600;
      cursor: pointer;
    }

    button:hover:not(:disabled) {
      background: var(--surface-muted);
    }

    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }

    button.primary:hover:not(:disabled) {
      background: var(--accent-hover);
    }

    button.danger {
      color: var(--err-text);
      border-color: #fca5a5;
      background: #fff5f5;
    }

    button.danger:hover:not(:disabled) {
      background: var(--err-bg);
    }

    button:disabled {
      opacity: 0.5;
      cursor: not-allowed;
    }

    :where(a:any-link, button, input, .table-wrapper):focus-visible {
      outline: 3px solid var(--accent);
      outline-offset: 2px;
    }

    .status-banner {
      padding: 0.65rem 0.9rem;
      border-radius: 6px;
      font-size: 0.875rem;
      margin-block-end: 1rem;
      border: 1px solid var(--border-light);
      background: var(--surface-muted);
      color: var(--text);
    }

    .status-banner.is-ok {
      background: var(--ok-bg);
      border-color: #86efac;
      color: var(--ok-text);
    }

    .status-banner.is-error {
      background: var(--err-bg);
      border-color: #fca5a5;
      color: var(--err-text);
    }

    .badge {
      display: inline-block;
      padding: 0.18rem 0.55rem;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 700;
      letter-spacing: 0.02em;
      background: var(--neutral-bg);
      color: var(--neutral-text);
      white-space: nowrap;
    }

    .badge-ok { background: var(--ok-bg); color: var(--ok-text); }
    .badge-warn { background: var(--warn-bg); color: var(--warn-text); }
    .badge-err { background: var(--err-bg); color: var(--err-text); }

    .table-wrapper {
      overflow: auto;
      max-inline-size: 100%;
      max-block-size: min(460px, 75vh);
      container-type: inline-size;
      border: 1px solid var(--border-light);
      border-radius: 6px;
    }

    table {
      width: 100%;
      border-collapse: separate;
      border-spacing: 0;
      font-size: 0.875rem;
      background: var(--surface);
    }

    caption {
      text-align: left;
      padding: 0.65rem 0.85rem;
      font-weight: 600;
      font-size: 0.9rem;
      color: var(--text-muted);
      background: var(--surface-muted);
      border-block-end: 1px solid var(--border-light);
    }

    th, td {
      padding: 0.6rem 0.75rem;
      text-align: left;
      border-block-end: 1px solid var(--border-light);
      vertical-align: middle;
    }

    thead th {
      position: sticky;
      inset-block-start: 0;
      background: var(--surface-muted);
      font-weight: 600;
      color: var(--text-muted);
      white-space: nowrap;
      z-index: 1;
    }

    tbody tr.selected-row {
      background: #eff6ff;
    }

    .actions-cell {
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
    }

    .actions-cell button {
      padding: 0.3rem 0.65rem;
      font-size: 0.8rem;
    }

    .summary-header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 0.75rem;
      margin-block-end: 1rem;
    }

    .metrics-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 0.75rem;
      margin-block-end: 1rem;
    }

    .metric-card {
      border: 1px solid var(--border-light);
      border-radius: 6px;
      padding: 0.75rem;
      background: var(--bg);
    }

    .metric-value {
      font-size: 1.35rem;
      font-weight: 700;
      color: var(--text);
    }

    .metric-label {
      font-size: 0.78rem;
      color: var(--text-muted);
    }

    .checklist-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 0.5rem;
      list-style: none;
      padding: 0;
      margin: 0.5rem 0 0;
    }

    .checklist-grid li {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      padding: 0.45rem 0.7rem;
      border: 1px solid var(--border-light);
      border-radius: 6px;
      font-size: 0.85rem;
      background: var(--bg);
    }

    code.digest {
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.76rem;
      background: var(--surface-muted);
      padding: 0.15rem 0.35rem;
      border-radius: 4px;
      word-break: break-all;
      display: inline-block;
      max-inline-size: 26ch;
    }

    .empty-state {
      color: var(--text-muted);
      font-size: 0.9rem;
      margin: 0.5rem 0;
    }

    footer {
      margin-block-start: 1.5rem;
      font-size: 0.8rem;
      color: var(--text-muted);
    }

    footer a { color: var(--accent); }
  </style>
</head>
<body>
  <div class="container">
    <header class="topbar">
      <div>
        <h1>MigrateX Control Dashboard</h1>
        <p class="subtitle">Database migration jobs, independent validation, and SHA256 checksum verification.</p>
      </div>
      <div class="health-bar" aria-label="System status">
        <span id="health-badge" class="badge">Checking DBs...</span>
        <button type="button" id="api-key-btn">API Key</button>
        <button type="button" id="refresh-btn">Refresh</button>
      </div>
    </header>

    <main>
      <div id="status-banner" class="status-banner" role="status" aria-live="polite">
        Ready. Seed source data or select a migration job below.
      </div>

      <section class="panel" aria-labelledby="quick-demo-heading">
        <div class="toolbar">
          <div>
            <h2 id="quick-demo-heading">Quick Demo Controls</h2>
          </div>
          <div class="toolbar-group">
            <button type="button" id="seed-csv-btn">Seed CSV (25 rows)</button>
            <label for="batch-size-input">Batch size</label>
            <input type="number" id="batch-size-input" min="1" max="100000" value="10" />
            <button type="button" class="primary" id="create-job-btn">Create Job</button>
          </div>
        </div>
      </section>

      <section class="panel" aria-labelledby="jobs-heading">
        <h2 id="jobs-heading">Migration Jobs</h2>
        <div tabindex="0" role="region" aria-labelledby="jobs-caption" class="table-wrapper">
          <table>
            <caption id="jobs-caption">Registered migration jobs and lifecycle actions</caption>
            <thead>
              <tr>
                <th scope="col">Job ID</th>
                <th scope="col">Route</th>
                <th scope="col">Status</th>
                <th scope="col">Records</th>
                <th scope="col">Batches</th>
                <th scope="col">Batch Size</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody id="jobs-tbody">
              <tr><td colspan="7" class="empty-state">Loading migration jobs...</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <section class="panel" aria-labelledby="report-heading">
        <div class="summary-header">
          <h2 id="report-heading">Report &amp; Checksum Summary</h2>
          <div id="report-badges" class="toolbar-group"></div>
        </div>
        <div id="report-content">
          <p class="empty-state">Select a job or click Validate / Report to inspect reconciliation counts and SHA256 checksums.</p>
        </div>
      </section>
    </main>

    <footer>
      MigrateX Control UI served by FastAPI &middot; <a href="/docs">OpenAPI Docs</a> &middot; <a href="/health">Health JSON</a>
    </footer>
  </div>

  <script>
    (() => {
      const state = {
        jobs: [],
        selectedJobId: null,
        lastJobsSignature: "",
        pollTimer: null,
      };

      const statusBanner = document.getElementById("status-banner");
      const healthBadge = document.getElementById("health-badge");
      const jobsTbody = document.getElementById("jobs-tbody");
      const reportBadges = document.getElementById("report-badges");
      const reportContent = document.getElementById("report-content");
      const batchSizeInput = document.getElementById("batch-size-input");

      function escHtml(value) {
        return String(value ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }

      function statusBadgeClass(status) {
        const s = String(status || "").toUpperCase();
        if (["COMPLETED", "PASSED", "PASS", "APPROVED", "MATCH"].includes(s)) return "badge-ok";
        if (["FAILED", "FAIL", "REJECTED", "BLOCKED", "MISMATCH"].includes(s)) return "badge-err";
        if (["RUNNING", "PAUSED", "PENDING", "READY_FOR_SIGNOFF", "ROLLED_BACK"].includes(s)) return "badge-warn";
        return "";
      }

      function setBanner(message, tone = "neutral") {
        statusBanner.textContent = message;
        statusBanner.classList.remove("is-ok", "is-error");
        statusBanner.setAttribute("role", tone === "error" ? "alert" : "status");
        statusBanner.setAttribute("aria-live", tone === "error" ? "assertive" : "polite");
        if (tone === "ok") statusBanner.classList.add("is-ok");
        if (tone === "error") statusBanner.classList.add("is-error");
      }

      async function apiFetch(url, options = {}) {
        const apiKey = window.sessionStorage ? window.sessionStorage.getItem("migratex_api_key") : null;
        const authHeaders = apiKey ? { "X-API-Key": apiKey } : {};
        const resp = await fetch(url, {
          headers: { "Content-Type": "application/json", ...authHeaders, ...(options.headers || {}) },
          ...options,
        });
        const text = await resp.text();
        let data = null;
        try {
          data = text ? JSON.parse(text) : null;
        } catch {
          data = { detail: text };
        }
        if (!resp.ok) {
          const detail = data && data.detail ? data.detail : `HTTP ${resp.status}`;
          const msg = typeof detail === "string" ? detail : JSON.stringify(detail);
          if (resp.status === 401) {
            throw new Error(`${msg}. Click "API Key" (top-right) to unlock write actions.`);
          }
          throw new Error(msg);
        }
        return data;
      }

      async function loadHealth() {
        try {
          const resp = await fetch("/health");
          const data = await resp.json();
          const ok = resp.ok && data.status === "healthy";
          healthBadge.textContent = ok ? "Databases: Healthy" : "Databases: Degraded";
          healthBadge.className = `badge ${ok ? "badge-ok" : "badge-err"}`;
        } catch (err) {
          healthBadge.textContent = "DB Health Unavailable";
          healthBadge.className = "badge badge-err";
        }
      }

      function renderJobsTable(jobs, force = false) {
        const signature = JSON.stringify(jobs) + "::" + String(state.selectedJobId || "");
        if (!force && signature === state.lastJobsSignature) {
          return;
        }
        state.lastJobsSignature = signature;

        if (!jobs.length) {
          jobsTbody.innerHTML = '<tr><td colspan="7" class="empty-state">No migration jobs yet. Click "Seed CSV (25 rows)" and "Create Job" to begin.</td></tr>';
          return;
        }

        jobsTbody.innerHTML = jobs
          .map((job) => {
            const jid = escHtml(job.job_id);
            const status = escHtml(job.status);
            const isSelected = state.selectedJobId === job.job_id;
            const startDisabled = ["RUNNING", "COMPLETED", "ROLLED_BACK"].includes(job.status) ? "disabled" : "";
            return `
              <tr class="${isSelected ? "selected-row" : ""}">
                <th scope="row">${jid}</th>
                <td><code>${escHtml(job.source_name)}</code> &rarr; <code>${escHtml(job.target_name)}</code></td>
                <td><span class="badge ${statusBadgeClass(job.status)}">${status}</span></td>
                <td>${Number(job.processed_records).toLocaleString()} / ${Number(job.total_records).toLocaleString()}</td>
                <td>${Number(job.completed_batches)} / ${Number(job.total_batches)}</td>
                <td>${Number(job.batch_size).toLocaleString()}</td>
                <td>
                  <div class="actions-cell">
                    <button type="button" class="primary" data-action="start" data-job-id="${jid}" aria-label="Start ${jid}" ${startDisabled}>Start</button>
                    <button type="button" data-action="validate" data-job-id="${jid}" aria-label="Validate ${jid}">Validate</button>
                    <button type="button" class="danger" data-action="rollback" data-job-id="${jid}" aria-label="Rollback ${jid}">Rollback</button>
                    <button type="button" data-action="report" data-job-id="${jid}" aria-label="Report ${jid}">Report</button>
                  </div>
                </td>
              </tr>`;
          })
          .join("");
      }

      function renderChecksumRows(checksums) {
        const entries = Object.entries(checksums || {}).filter(([, info]) => info && typeof info === "object");
        if (!entries.length) {
          return '<tr><td colspan="5" class="empty-state">Checksum validation has not been executed yet. Click Validate on the selected job.</td></tr>';
        }
        return entries
          .map(([entity, info]) => {
            const src = String(info.source_digest || "-");
            const tgt = String(info.target_digest || "-");
            const mismatches = Number(info.mismatch_count || 0);
            const match = src !== "-" && src === tgt && mismatches === 0;
            const badgeText = match ? "MATCH" : "MISMATCH";
            const mismatchedIds = (info.mismatched_ids || []).length
              ? escHtml(info.mismatched_ids.join(", "))
              : "None";
            return `
              <tr>
                <th scope="row">${escHtml(entity.toUpperCase())}</th>
                <td><code class="digest">${escHtml(src)}</code></td>
                <td><code class="digest">${escHtml(tgt)}</code></td>
                <td><span class="badge ${statusBadgeClass(badgeText)}">${badgeText}</span> (${mismatches})</td>
                <td>${mismatchedIds}</td>
              </tr>`;
          })
          .join("");
      }

      function renderReport(summary) {
        if (!summary) {
          reportBadges.innerHTML = "";
          reportContent.innerHTML = '<p class="empty-state">Select a job or click Validate / Report to inspect reconciliation counts and SHA256 checksums.</p>';
          return;
        }

        const val = summary.validation;
        const valStatus = val ? val.status : "NOT_RUN";
        const verdict = val ? (summary.status === "COMPLETED" && valStatus === "PASSED" ? "PASS" : "FAIL") : "NOT_RUN";
        const checksums = (val && (val.checksums || (val.details && val.details.checksums))) || {};
        const checklist = summary.validation_checklist || {};
        const jid = escHtml(summary.job_id);

        reportBadges.innerHTML = `
          <span class="badge">Job: ${jid}</span>
          <span class="badge ${statusBadgeClass(verdict)}">Verdict: ${escHtml(verdict)}</span>
          <span class="badge ${statusBadgeClass(summary.approval_status)}">Sign-off: ${escHtml(summary.approval_status)}</span>
          <a href="/migrations/${encodeURIComponent(summary.job_id)}/report?format=html" data-auth-report="true" target="_blank" rel="noopener">Full HTML Report</a>
        `;

        const srcCust = val ? val.source_count : summary.total_records;
        const tgtCust = val ? val.target_count : summary.successfully_migrated;
        const srcAcct = val ? (val.accounts_source_count || 0) : 0;
        const tgtAcct = val ? (val.accounts_target_count || 0) : 0;
        const passPct = val && val.pass_percentage != null ? `${val.pass_percentage}%` : "N/A";
        const checksumMismatchCount = val ? (val.checksum_mismatches || 0) : "-";

        const checklistHtml = Object.entries(checklist)
          .map(([name, ok]) => {
            const label = escHtml(name.replace(/_/g, " "));
            const text = ok ? "PASS" : "FAIL";
            return `<li><span>${label}</span><span class="badge ${statusBadgeClass(text)}">${text}</span></li>`;
          })
          .join("");

        reportContent.innerHTML = `
          <div class="metrics-grid">
            <div class="metric-card">
              <div class="metric-value">${Number(tgtCust).toLocaleString()} / ${Number(srcCust).toLocaleString()}</div>
              <div class="metric-label">Customers Migrated (Target / Source)</div>
            </div>
            <div class="metric-card">
              <div class="metric-value">${Number(tgtAcct).toLocaleString()} / ${Number(srcAcct).toLocaleString()}</div>
              <div class="metric-label">Accounts Migrated (Target / Source)</div>
            </div>
            <div class="metric-card">
              <div class="metric-value">${escHtml(passPct)}</div>
              <div class="metric-label">Validation Checks Passed</div>
            </div>
            <div class="metric-card">
              <div class="metric-value">${escHtml(checksumMismatchCount)}</div>
              <div class="metric-label">Checksum Mismatches</div>
            </div>
          </div>

          <h3>SHA256 Checksum Result</h3>
          <div tabindex="0" role="region" aria-labelledby="checksum-caption" class="table-wrapper">
            <table>
              <caption id="checksum-caption">Source vs. target SHA256 dataset digests for ${jid}</caption>
              <thead>
                <tr>
                  <th scope="col">Entity</th>
                  <th scope="col">Expected Source Digest (SHA256)</th>
                  <th scope="col">Actual Target Digest (SHA256)</th>
                  <th scope="col">Result</th>
                  <th scope="col">Mismatched IDs</th>
                </tr>
              </thead>
              <tbody>${renderChecksumRows(checksums)}</tbody>
            </table>
          </div>

          <h3>Validation Checklist (${escHtml(valStatus)})</h3>
          <ul class="checklist-grid">${checklistHtml}</ul>
        `;
      }

      async function loadJobs(autoSelectFirst = true) {
        const jobs = await apiFetch("/migrations");
        state.jobs = jobs;
        if (autoSelectFirst && !state.selectedJobId && jobs.length) {
          state.selectedJobId = jobs[0].job_id;
        } else if (state.selectedJobId && !jobs.some((j) => j.job_id === state.selectedJobId)) {
          state.selectedJobId = jobs.length ? jobs[0].job_id : null;
        }
        renderJobsTable(jobs);

        const anyRunning = jobs.some((j) => j.status === "RUNNING");
        if (anyRunning && !state.pollTimer) {
          state.pollTimer = window.setInterval(async () => {
            try {
              await loadJobs(false);
              if (state.selectedJobId) {
                await loadReport(state.selectedJobId);
              }
            } catch {
              // Keep polling resilient during transient refresh checks.
            }
          }, 1000);
        } else if (!anyRunning && state.pollTimer) {
          window.clearInterval(state.pollTimer);
          state.pollTimer = null;
        }
      }

      async function loadReport(jobId) {
        if (!jobId) {
          renderReport(null);
          return;
        }
        state.selectedJobId = jobId;
        renderJobsTable(state.jobs);
        const summary = await apiFetch(`/migrations/${encodeURIComponent(jobId)}/report`);
        renderReport(summary);
      }

      async function refreshAll() {
        await Promise.all([loadHealth(), loadJobs(true)]);
        if (state.selectedJobId) {
          await loadReport(state.selectedJobId);
        } else {
          renderReport(null);
        }
      }

      document.getElementById("api-key-btn").addEventListener("click", async () => {
        const current = window.sessionStorage ? (window.sessionStorage.getItem("migratex_api_key") || "") : "";
        const entered = window.prompt("Enter MigrateX API key (leave empty to clear):", current);
        if (entered === null) return;
        if (window.sessionStorage) {
          if (entered.trim()) {
            window.sessionStorage.setItem("migratex_api_key", entered.trim());
          } else {
            window.sessionStorage.removeItem("migratex_api_key");
          }
        }
        try {
          await refreshAll();
          setBanner(entered.trim() ? "API key updated for this session." : "API key cleared.", "ok");
        } catch (err) {
          setBanner(`API key check failed: ${err.message}`, "error");
        }
      });

      document.getElementById("refresh-btn").addEventListener("click", async () => {
        try {
          await refreshAll();
          setBanner("Dashboard refreshed.", "ok");
        } catch (err) {
          setBanner(`Refresh failed: ${err.message}`, "error");
        }
      });

      document.getElementById("seed-csv-btn").addEventListener("click", async () => {
        try {
          const data = await apiFetch("/sources/seed", {
            method: "POST",
            body: JSON.stringify({
              mode: "csv",
              csv_path: "data/source/customers_source.csv",
              clear_existing: true,
            }),
          });
          setBanner(
            `Seeded ${data.seeded_customers} customers (${data.total_legacy_accounts} accounts) into legacy_db.`,
            "ok",
          );
        } catch (err) {
          setBanner(`Seed failed: ${err.message}`, "error");
        }
      });

      document.getElementById("create-job-btn").addEventListener("click", async () => {
        const batchSize = Number.parseInt(batchSizeInput.value, 10);
        if (!Number.isFinite(batchSize) || batchSize < 1) {
          setBanner("Batch size must be at least 1.", "error");
          return;
        }
        try {
          const job = await apiFetch("/migrations", {
            method: "POST",
            body: JSON.stringify({
              source: "legacy_db",
              target: "modern_db",
              batch_size: batchSize,
            }),
          });
          state.selectedJobId = job.job_id;
          await loadJobs(false);
          await loadReport(job.job_id);
          setBanner(`Created migration job ${job.job_id} (${job.total_records} records).`, "ok");
        } catch (err) {
          setBanner(`Create job failed: ${err.message}`, "error");
        }
      });

      jobsTbody.addEventListener("click", async (event) => {
        const btn = event.target.closest("button[data-action]");
        if (!btn) return;
        const action = btn.dataset.action;
        const jobId = btn.dataset.jobId;
        if (!jobId) return;

        btn.disabled = true;
        try {
          if (action === "start") {
            const job = await apiFetch(`/migrations/${encodeURIComponent(jobId)}/start?background=true`, {
              method: "POST",
            });
            state.selectedJobId = jobId;
            setBanner(`Started ${jobId} (status: ${job.status}).`, "ok");
            await loadJobs(false);
            await loadReport(jobId);
          } else if (action === "validate") {
            const val = await apiFetch(`/migrations/${encodeURIComponent(jobId)}/validate`, {
              method: "POST",
            });
            state.selectedJobId = jobId;
            await loadJobs(false);
            await loadReport(jobId);
            const tone = val.status === "PASSED" ? "ok" : "error";
            setBanner(
              `Validation ${val.status} for ${jobId} (checksum mismatches: ${val.checksum_mismatches}).`,
              tone,
            );
          } else if (action === "rollback") {
            const rb = await apiFetch(`/migrations/${encodeURIComponent(jobId)}/rollback`, {
              method: "POST",
            });
            state.selectedJobId = jobId;
            await loadJobs(false);
            await loadReport(jobId);
            setBanner(
              `Rolled back ${jobId}: deleted ${rb.deleted_customers} customers / ${rb.deleted_accounts} accounts, restored ${rb.restored_customers} customers.`,
              "ok",
            );
          } else if (action === "report") {
            await loadReport(jobId);
            setBanner(`Loaded report summary for ${jobId}.`, "ok");
          }
        } catch (err) {
          setBanner(`${action.toUpperCase()} failed for ${jobId}: ${err.message}`, "error");
          await loadJobs(false);
        } finally {
          btn.disabled = false;
        }
      });

      reportBadges.addEventListener("click", async (event) => {
        const link = event.target.closest("a[data-auth-report]");
        if (!link) return;
        const apiKey = window.sessionStorage ? window.sessionStorage.getItem("migratex_api_key") : null;
        if (!apiKey) return;
        event.preventDefault();
        try {
          const resp = await fetch(link.getAttribute("href"), {
            headers: { "X-API-Key": apiKey },
          });
          if (!resp.ok) {
            throw new Error(`HTTP ${resp.status}`);
          }
          const html = await resp.text();
          const blobUrl = URL.createObjectURL(new Blob([html], { type: "text/html;charset=utf-8" }));
          window.open(blobUrl, "_blank", "noopener");
          window.setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
        } catch (err) {
          setBanner(`Failed to open HTML report: ${err.message}`, "error");
        }
      });

      refreshAll().catch((err) => {
        setBanner(`Failed to initialize dashboard: ${err.message}`, "error");
      });
    })();
  </script>
</body>
</html>
"""


@router.get("/", response_class=HTMLResponse)
@router.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def get_dashboard() -> HTMLResponse:
    """Serve the single-page HTML/JS MigrateX control dashboard."""
    return HTMLResponse(content=DASHBOARD_HTML)
