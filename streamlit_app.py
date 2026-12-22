"""Streamlit Cloud entrypoint for the AI-Powered CI/CD Monitoring and Debugging System."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pandas as pd
import streamlit as st

from ai_engine.analyzer import FailureAnalyzer
from app import create_app
from config import Config
from github_integration.github_client import GitHubAPIError, GitHubClient
from github_integration.issue_creator import IssueCreator
from models import Pipeline, db
from services.monitoring_service import MonitoringService
from services.pipeline_service import PipelineService

st.set_page_config(
    page_title="AI CI/CD Monitor",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _sync_secrets_to_env() -> None:
    """Populate environment variables from Streamlit secrets when available."""
    try:
        for key in (
            "OPENAI_API_KEY",
            "OPENAI_MODEL",
            "GITHUB_TOKEN",
            "GITHUB_WEBHOOK_SECRET",
            "MOCK_MODE",
            "DATABASE_URL",
        ):
            if key in st.secrets and not os.environ.get(key):
                os.environ[key] = str(st.secrets[key])
    except Exception:
        pass


@st.cache_resource
def get_flask_app():
    """Create a cached Flask app instance for SQLAlchemy and service extensions."""
    _sync_secrets_to_env()
    if not os.environ.get("OPENAI_API_KEY") and not os.environ.get("MOCK_MODE"):
        os.environ["MOCK_MODE"] = "true"
    return create_app(Config)


SAMPLE_LOGS = {
    "Dependency Error": (
        "Collecting dependencies...\n"
        "Traceback (most recent call last):\n"
        "  File \"app.py\", line 12, in <module>\n"
        "    import pydantic\n"
        "ModuleNotFoundError: No module named 'pydantic'"
    ),
    "Pytest Failure": (
        "============================= test session starts ==============================\n"
        "FAILED tests/test_billing.py::test_charge_card - AssertionError: assert 500 == 200\n"
        "== 1 failed, 14 passed in 2.31s =="
    ),
    "Flake8 Linting Error": (
        "Running flake8...\n"
        "./services/pipeline_service.py:42:1: F401 'os' imported but unused\n"
        "./routes/webhook.py:88:121: E501 line too long (132 > 120 characters)"
    ),
    "Syntax Error": (
        "  File \"routes/analytics.py\", line 29\n"
        "    def get_analytics()\n"
        "                      ^\n"
        "SyntaxError: expected ':'"
    ),
}


def _seed_demo_data(
    analyzer: FailureAnalyzer,
    issue_creator: IssueCreator,
    gh_client: GitHubClient,
) -> None:
    """Populate realistic demo pipeline runs on first load so recruiters see live data."""
    if Pipeline.query.count() > 0:
        return

    now = datetime.now(timezone.utc)
    demo_runs = [
        ("acme/payments-api", "Build & Test", "main", "success", 18.4, 3, ""),
        ("acme/payments-api", "Build & Test", "feat/stripe-v3", "failure", 12.1, 3, SAMPLE_LOGS["Dependency Error"]),
        ("acme/auth-service", "CI Pipeline", "main", "success", 24.0, 2, ""),
        ("acme/auth-service", "CI Pipeline", "fix/jwt-expiry", "failure", 19.6, 2, SAMPLE_LOGS["Pytest Failure"]),
        ("LogicWithVJ/ai-cicd-monitor", "AI CI/CD Monitor Pipeline", "main", "success", 15.2, 1, ""),
        (
            "LogicWithVJ/ai-cicd-monitor",
            "AI CI/CD Monitor Pipeline",
            "dev/linter",
            "failure",
            8.7,
            1,
            SAMPLE_LOGS["Flake8 Linting Error"],
        ),
        ("acme/ml-worker", "Model Tests", "main", "success", 31.5, 0, ""),
        ("acme/payments-api", "Build & Test", "main", "success", 16.9, 0, ""),
    ]

    for idx, (repo, wf, branch, status, dur, days_ago, logs) in enumerate(demo_runs, start=1):
        completed = now - timedelta(days=days_ago, hours=idx)
        started = completed - timedelta(seconds=dur)
        PipelineService.process_workflow_event(
            raw_payload={
                "repository_name": repo,
                "workflow_name": wf,
                "branch": branch,
                "commit_sha": f"demo{idx:03d}a1b2c3d4",
                "run_id": f"demo-run-{1000 + idx}",
                "status": status,
                "duration": dur,
                "started_at": started.isoformat(),
                "completed_at": completed.isoformat(),
                "logs": logs,
            },
            analyzer=analyzer,
            issue_creator=issue_creator,
            github_client=gh_client,
        )


def main() -> None:
    """Render the interactive Streamlit DevOps monitoring dashboard."""
    flask_app = get_flask_app()

    with flask_app.app_context():
        analyzer: FailureAnalyzer = flask_app.extensions["failure_analyzer"]
        gh_client: GitHubClient = flask_app.extensions["github_client"]
        issue_creator: IssueCreator = flask_app.extensions["issue_creator"]
        _seed_demo_data(analyzer, issue_creator, gh_client)

        # Sidebar controls
        st.sidebar.title("AI CI/CD Monitor")
        mode_text = "Mock Mode (No API keys)" if analyzer.mock_mode else "Live AI + GitHub"
        st.sidebar.info(f"Mode: **{mode_text}**")

        st.sidebar.subheader("Simulate Pipeline Run")
        with st.sidebar.form("simulate_form"):
            sim_repo = st.text_input("Repository", value="LogicWithVJ/ai-cicd-monitor")
            sim_workflow = st.text_input("Workflow", value="AI CI/CD Monitor Pipeline")
            sim_branch = st.text_input("Branch", value="main")
            sim_status = st.selectbox("Status", ["failure", "success"])
            sim_preset = st.selectbox("Sample Failure Log", list(SAMPLE_LOGS.keys()))
            custom_log = st.text_area("Custom Logs (optional)", height=100)
            submitted = st.form_submit_button("Trigger Pipeline Event", use_container_width=True)

        if submitted:
            logs_to_use = custom_log.strip() or (
                SAMPLE_LOGS[sim_preset] if sim_status == "failure" else "All checks passed."
            )
            now_iso = datetime.now(timezone.utc).isoformat()
            result = PipelineService.process_workflow_event(
                raw_payload={
                    "repository_name": sim_repo.strip(),
                    "workflow_name": sim_workflow.strip(),
                    "branch": sim_branch.strip(),
                    "commit_sha": uuid4().hex[:12],
                    "run_id": f"sim-{uuid4().hex[:8]}",
                    "status": sim_status,
                    "duration": 14.5 if sim_status == "success" else 22.8,
                    "started_at": now_iso,
                    "completed_at": now_iso,
                    "logs": logs_to_use,
                },
                analyzer=analyzer,
                issue_creator=issue_creator,
                github_client=gh_client,
            )
            st.sidebar.success(
                f"Recorded pipeline #{result['pipeline']['id']} ({sim_status})"
            )

        st.sidebar.subheader("Sync GitHub Actions Run")
        with st.sidebar.form("sync_form"):
            sync_repo = st.text_input("Repo (owner/name)", value="LogicWithVJ/ai-cicd-monitor")
            sync_run_id = st.text_input("Workflow Run ID", value="10001")
            sync_btn = st.form_submit_button("Fetch from GitHub API", use_container_width=True)

        if sync_btn and sync_repo.strip() and sync_run_id.strip():
            try:
                wf = gh_client.get_workflow_run(sync_repo.strip(), sync_run_id.strip())
                PipelineService.process_workflow_event(
                    raw_payload={"repository": {"full_name": sync_repo.strip()}, "workflow_run": wf},
                    analyzer=analyzer,
                    issue_creator=issue_creator,
                    github_client=gh_client,
                )
                st.sidebar.success(f"Synced run {sync_run_id.strip()}")
            except GitHubAPIError as exc:
                st.sidebar.error(str(exc))

        # Main header
        st.title("AI-Powered CI/CD Monitoring & Debugging System")
        st.caption(
            "Real-time GitHub Actions monitoring, AI root-cause analysis, "
            "and automated GitHub issue tracking"
        )

        analytics = MonitoringService.get_analytics()
        ov = analytics["overview"]

        # KPI Cards
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total Executions", ov["total_pipelines"])
        c2.metric("Successful Builds", ov["successful_builds"])
        c3.metric("Failed Builds", ov["failed_builds"])
        c4.metric("Success Rate", f"{ov['success_percentage']}%")
        c5.metric("Avg Duration", f"{ov['average_execution_time']}s")

        st.divider()

        # Analytics Charts
        ch1, ch2 = st.columns(2)
        with ch1:
            st.subheader("Pipeline Trends Over Time")
            trends = analytics["trends_over_time"]
            if trends["labels"]:
                trend_df = pd.DataFrame(
                    {
                        "Date": trends["labels"],
                        "Success": trends["success"],
                        "Failure": trends["failure"],
                    }
                ).set_index("Date")
                st.bar_chart(trend_df, color=["#10b981", "#ef4444"])
            else:
                st.info("No pipeline trend data yet. Use the sidebar to simulate a run.")

        with ch2:
            st.subheader("Failure Categories")
            cats = analytics["failure_categories"]
            if cats:
                cat_df = pd.DataFrame(
                    {"Category": list(cats.keys()), "Count": list(cats.values())}
                ).set_index("Category")
                st.bar_chart(cat_df, color="#38bdf8")
            else:
                st.info("No failure categories recorded yet.")

        st.subheader("Build Performance Trends (seconds)")
        perf = analytics["performance_trends"]
        if perf["labels"]:
            perf_df = pd.DataFrame(
                {"Run": perf["labels"], "Duration (s)": perf["durations"]}
            ).set_index("Run")
            st.line_chart(perf_df, color="#38bdf8")
        else:
            st.info("No build duration metrics available yet.")

        st.divider()

        # Tabs for Pipelines & AI Reports
        tab_pipelines, tab_reports = st.tabs(["Pipeline Executions", "AI Debugging Reports"])

        with tab_pipelines:
            f1, f2, f3 = st.columns([2, 1, 1])
            search_q = f1.text_input("Search repository, workflow, branch, or SHA")
            status_opt = f2.selectbox("Filter Status", ["all", "success", "failure"])
            repo_opts = ["all"] + analytics.get("repositories", [])
            repo_opt = f3.selectbox("Filter Repository", repo_opts)

            pipelines = Pipeline.query.order_by(Pipeline.created_at.desc(), Pipeline.id.desc()).all()
            filtered = []
            for p in pipelines:
                if status_opt != "all" and p.status != status_opt:
                    continue
                if repo_opt != "all" and p.repository_name != repo_opt:
                    continue
                if search_q.strip():
                    q = search_q.strip().lower()
                    haystack = (
                        f"{p.repository_name} {p.workflow_name} {p.branch} {p.commit_sha} {p.run_id}"
                    ).lower()
                    if q not in haystack:
                        continue
                filtered.append(p)

            if not filtered:
                st.info("No pipeline runs match your filters. Trigger a simulation in the sidebar.")
            else:
                table_data = [
                    {
                        "ID": p.id,
                        "Repository": p.repository_name,
                        "Workflow": p.workflow_name,
                        "Branch": p.branch,
                        "Status": p.status,
                        "Duration (s)": round(p.duration or 0.0, 2),
                        "Commit": p.commit_sha[:7],
                        "Date": (p.completed_at or p.created_at).strftime("%Y-%m-%d %H:%M UTC"),
                    }
                    for p in filtered
                ]
                st.dataframe(pd.DataFrame(table_data), use_container_width=True, hide_index=True)

                selected_id = st.selectbox(
                    "Inspect Pipeline Details",
                    options=[p.id for p in filtered],
                    format_func=lambda pid: f"Pipeline #{pid}",
                )
                selected = db.session.get(Pipeline, selected_id)
                if selected:
                    col_a, col_b = st.columns([3, 1])
                    with col_a:
                        st.markdown(
                            f"**{selected.repository_name}** &bull; `{selected.workflow_name}` "
                            f"on `{selected.branch}` (`{selected.commit_sha[:12]}`)"
                        )
                    with col_b:
                        if st.button("Re-run AI Analysis", key=f"reanalyze_{selected.id}"):
                            PipelineService.trigger_manual_analysis(
                                pipeline_id=selected.id,
                                analyzer=analyzer,
                                issue_creator=issue_creator,
                                github_client=gh_client,
                            )
                            st.rerun()

                    if selected.github_issues:
                        for iss in selected.github_issues:
                            st.success(
                                f"GitHub Issue #{iss.issue_number} ({iss.issue_status}): {iss.issue_url}"
                            )
                    if selected.raw_logs:
                        with st.expander("Sanitized Execution Logs"):
                            st.code(selected.raw_logs, language="text")

        with tab_reports:
            pipelines_with_reports = (
                Pipeline.query.order_by(Pipeline.created_at.desc(), Pipeline.id.desc()).all()
            )
            any_report = False
            for p in pipelines_with_reports:
                for r in p.ai_reports:
                    any_report = True
                    with st.expander(
                        f"[{r.severity}] {r.failure_type} — {p.repository_name} (Run #{p.id})",
                        expanded=True,
                    ):
                        st.markdown(f"**Summary:** {r.summary}")
                        st.markdown(f"**Root Cause:** {r.root_cause}")
                        if r.error_explanation:
                            st.markdown(f"**Explanation:** {r.error_explanation}")
                        if r.affected_components:
                            st.markdown(f"**Affected Components:** `{r.affected_components}`")
                        st.markdown(f"**Recommended Solution:** {r.recommendation}")
                        if r.suggested_code_changes:
                            st.code(r.suggested_code_changes)
                        st.markdown(f"**Prevention:** {r.prevention}")
                        if p.github_issues:
                            iss = p.github_issues[0]
                            st.markdown(f"**GitHub Issue:** [#{iss.issue_number}]({iss.issue_url})")
            if not any_report:
                st.info("No AI debugging reports yet. Simulate a failed pipeline in the sidebar.")


if __name__ == "__main__":
    main()
