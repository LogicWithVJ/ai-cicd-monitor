/* Live dashboard polling, filtering, and rendering */

document.addEventListener("DOMContentLoaded", () => {
    const els = {
        kpiTotal: document.getElementById("kpiTotal"),
        kpiSuccess: document.getElementById("kpiSuccess"),
        kpiFailed: document.getElementById("kpiFailed"),
        kpiRate: document.getElementById("kpiRate"),
        kpiDuration: document.getElementById("kpiDuration"),
        tableBody: document.getElementById("pipelinesTableBody"),
        loading: document.getElementById("pipelinesLoading"),
        empty: document.getElementById("pipelinesEmpty"),
        searchInput: document.getElementById("searchInput"),
        statusFilter: document.getElementById("statusFilter"),
        repoFilter: document.getElementById("repoFilter"),
        reportsContainer: document.getElementById("recentReportsContainer"),
        reportsEmpty: document.getElementById("reportsEmpty"),
        healthBadge: document.getElementById("healthBadge"),
        lastUpdated: document.getElementById("lastUpdatedText"),
        refreshBtn: document.getElementById("refreshNowBtn"),
    };

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text ?? "";
        return div.innerHTML;
    }

    function formatDate(isoStr) {
        if (!isoStr) return "--";
        const d = new Date(isoStr);
        return isNaN(d.getTime()) ? isoStr : d.toLocaleString();
    }

    function statusBadge(status) {
        if (status === "success") {
            return '<span class="badge text-bg-success"><i class="bi bi-check-circle me-1"></i>Success</span>';
        }
        if (status === "failure") {
            return '<span class="badge text-bg-danger"><i class="bi bi-x-circle me-1"></i>Failure</span>';
        }
        return `<span class="badge text-bg-warning">${escapeHtml(status)}</span>`;
    }

    function severityBadge(sev) {
        if (sev === "Critical" || sev === "High") return "text-bg-danger";
        if (sev === "Medium") return "text-bg-warning";
        return "text-bg-secondary";
    }

    async function loadHealth() {
        try {
            const resp = await fetch("/api/health");
            const data = await resp.json();
            if (resp.ok && data.status === "healthy") {
                const modeLabel = data.ai_mock_mode ? "Healthy (Mock AI)" : "Healthy (Live)";
                els.healthBadge.className = "badge rounded-pill text-bg-success d-flex align-items-center gap-1 px-3 py-2";
                els.healthBadge.innerHTML = `<span class="status-dot"></span> ${modeLabel}`;
            } else {
                els.healthBadge.className = "badge rounded-pill text-bg-danger d-flex align-items-center gap-1 px-3 py-2";
                els.healthBadge.innerHTML = '<span class="status-dot"></span> Degraded';
            }
        } catch {
            els.healthBadge.className = "badge rounded-pill text-bg-danger d-flex align-items-center gap-1 px-3 py-2";
            els.healthBadge.innerHTML = '<span class="status-dot"></span> Offline';
        }
    }

    async function loadAnalytics() {
        const resp = await fetch("/api/analytics");
        if (!resp.ok) return;
        const data = await resp.json();
        const ov = data.overview || {};

        els.kpiTotal.textContent = ov.total_pipelines ?? 0;
        els.kpiSuccess.textContent = ov.successful_builds ?? 0;
        els.kpiFailed.textContent = ov.failed_builds ?? 0;
        els.kpiRate.textContent = `${ov.success_percentage ?? 0}%`;
        els.kpiDuration.textContent = `${ov.average_execution_time ?? 0}s`;

        // Populate repository filter preserving selection
        const currentRepo = els.repoFilter.value;
        const repos = data.repositories || [];
        els.repoFilter.innerHTML = '<option value="all">All Repositories</option>' +
            repos.map(r => `<option value="${escapeHtml(r)}">${escapeHtml(r)}</option>`).join("");
        if (repos.includes(currentRepo)) {
            els.repoFilter.value = currentRepo;
        }

        renderDashboardCharts(data);
    }

    async function loadPipelines() {
        els.loading.classList.remove("d-none");
        const params = new URLSearchParams({
            status: els.statusFilter.value,
            repository: els.repoFilter.value,
            search: els.searchInput.value.trim(),
            limit: "50",
        });

        try {
            const resp = await fetch(`/api/pipelines?${params.toString()}`);
            const data = await resp.json();
            const rows = data.pipelines || [];

            if (!rows.length) {
                els.tableBody.innerHTML = "";
                els.empty.classList.remove("d-none");
            } else {
                els.empty.classList.add("d-none");
                els.tableBody.innerHTML = rows.map(p => `
                    <tr>
                        <td class="fw-semibold">${escapeHtml(p.repository_name)}</td>
                        <td>${escapeHtml(p.workflow_name)}</td>
                        <td><code>${escapeHtml(p.branch)}</code></td>
                        <td>${statusBadge(p.status)}</td>
                        <td>${p.duration ?? 0}s</td>
                        <td><code>${escapeHtml(p.short_sha || p.commit_sha.slice(0, 7))}</code></td>
                        <td class="text-secondary small">${formatDate(p.completed_at || p.created_at)}</td>
                        <td class="text-end">
                            <a href="/pipelines/${p.id}" class="btn btn-sm btn-outline-info">
                                View Details
                            </a>
                        </td>
                    </tr>
                `).join("");
            }
        } finally {
            els.loading.classList.add("d-none");
        }
    }

    async function loadRecentReports() {
        const resp = await fetch("/api/ai-reports");
        if (!resp.ok) return;
        const data = await resp.json();
        const reports = (data.reports || []).slice(0, 4);

        if (!reports.length) {
            els.reportsContainer.innerHTML = "";
            els.reportsEmpty.classList.remove("d-none");
            return;
        }

        els.reportsEmpty.classList.add("d-none");
        els.reportsContainer.innerHTML = reports.map(r => {
            const repo = r.pipeline ? escapeHtml(r.pipeline.repository_name) : "Unknown";
            const issue = (r.github_issues && r.github_issues.length) ? r.github_issues[0] : null;
            return `
            <div class="col-12 col-md-6">
                <div class="report-detail-box p-3 rounded h-100 d-flex flex-column justify-content-between">
                    <div>
                        <div class="d-flex justify-content-between align-items-center mb-2">
                            <span class="badge text-bg-info">${escapeHtml(r.failure_type)}</span>
                            <span class="badge ${severityBadge(r.severity)}">${escapeHtml(r.severity)}</span>
                        </div>
                        <div class="fw-semibold small text-info mb-1">${repo}</div>
                        <p class="small mb-2">${escapeHtml(r.root_cause)}</p>
                        <p class="small text-secondary mb-0"><strong>Fix:</strong> ${escapeHtml(r.recommendation)}</p>
                    </div>
                    <div class="d-flex justify-content-between align-items-center mt-3 pt-2 border-top border-secondary-subtle">
                        ${issue ? `<a href="${escapeHtml(issue.issue_url)}" target="_blank" rel="noopener" class="small text-info text-decoration-none"><i class="bi bi-github me-1"></i>Issue #${issue.issue_number}</a>` : `<span class="small text-secondary">No issue</span>`}
                        <a href="/pipelines/${r.pipeline_id}" class="small text-info text-decoration-none">Details &rarr;</a>
                    </div>
                </div>
            </div>`;
        }).join("");
    }

    async function refreshAll() {
        await Promise.all([loadHealth(), loadAnalytics(), loadPipelines(), loadRecentReports()]);
        if (els.lastUpdated) {
            els.lastUpdated.textContent = `Updated ${new Date().toLocaleTimeString()} (12s auto)`;
        }
    }

    let searchTimer = null;
    els.searchInput.addEventListener("input", () => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(loadPipelines, 250);
    });
    els.statusFilter.addEventListener("change", loadPipelines);
    els.repoFilter.addEventListener("change", loadPipelines);
    els.refreshBtn.addEventListener("click", refreshAll);

    refreshAll();
    setInterval(refreshAll, 12000);
});
