"""Business logic for ingesting pipeline runs, running AI analysis, and creating GitHub issues."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from ai_engine.analyzer import FailureAnalyzer, sanitize_logs, truncate_logs
from github_integration.github_client import GitHubAPIError, GitHubClient
from github_integration.issue_creator import IssueCreator
from models import AIReport, Pipeline, db

logger = logging.getLogger(__name__)


def parse_iso_datetime(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not value or not isinstance(value, str):
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def normalize_webhook_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize either custom CI payloads or native GitHub workflow_run webhook payloads."""
    if "workflow_run" in payload and isinstance(payload["workflow_run"], dict):
        wf = payload["workflow_run"]
        repo = payload.get("repository", {})
        status = wf.get("conclusion") or wf.get("status") or "unknown"
        return {
            "repository_name": repo.get("full_name", ""),
            "workflow_name": wf.get("name", "CI Workflow"),
            "branch": wf.get("head_branch", "main"),
            "commit_sha": wf.get("head_sha", ""),
            "run_id": str(wf.get("id", "")),
            "status": str(status).lower(),
            "started_at": wf.get("run_started_at") or wf.get("created_at"),
            "completed_at": wf.get("updated_at"),
            "workflow_url": wf.get("html_url"),
            "logs": payload.get("logs", ""),
        }

    return {
        "repository_name": str(payload.get("repository_name", "")).strip(),
        "workflow_name": str(payload.get("workflow_name", "")).strip(),
        "branch": str(payload.get("branch", "")).strip(),
        "commit_sha": str(payload.get("commit_sha", "")).strip(),
        "run_id": str(payload.get("run_id", "")).strip(),
        "status": str(payload.get("status", "")).strip().lower(),
        "started_at": payload.get("started_at"),
        "completed_at": payload.get("completed_at"),
        "duration": payload.get("duration"),
        "workflow_url": payload.get("workflow_url"),
        "logs": payload.get("logs", ""),
    }


class PipelineService:
    """Coordinates pipeline persistence, AI failure analysis, and GitHub issue creation."""

    @staticmethod
    def validate_normalized_payload(data: dict[str, Any]) -> list[str]:
        """Return a list of missing or invalid field errors."""
        required = ["repository_name", "workflow_name", "branch", "commit_sha", "run_id", "status"]
        errors = [f"Missing required field: {field}" for field in required if not data.get(field)]
        return errors

    @classmethod
    def process_workflow_event(
        cls,
        raw_payload: dict[str, Any],
        analyzer: FailureAnalyzer,
        issue_creator: IssueCreator,
        github_client: GitHubClient,
    ) -> dict[str, Any]:
        """Ingest a workflow run, analyze failures with AI, and create a GitHub issue if needed."""
        data = normalize_webhook_payload(raw_payload)
        errors = cls.validate_normalized_payload(data)
        if errors:
            raise ValueError("; ".join(errors))

        started_at = parse_iso_datetime(data.get("started_at"))
        completed_at = parse_iso_datetime(data.get("completed_at"))

        duration = data.get("duration")
        if duration is not None:
            try:
                duration = float(duration)
            except (TypeError, ValueError):
                duration = 0.0
        elif started_at and completed_at:
            duration = max(0.0, (completed_at - started_at).total_seconds())
        else:
            duration = 0.0

        logs = data.get("logs") or ""
        if not logs and data["status"] == "failure":
            try:
                logs = github_client.get_workflow_run_logs(data["repository_name"], data["run_id"])
            except GitHubAPIError as exc:
                logger.warning("Could not fetch logs from GitHub API: %s", exc)
                logs = ""

        sanitized_logs = truncate_logs(sanitize_logs(logs), max_chars=analyzer.max_log_chars)

        pipeline = Pipeline.query.filter_by(run_id=data["run_id"]).first()
        created_new = pipeline is None
        if pipeline is None:
            pipeline = Pipeline(run_id=data["run_id"])
            db.session.add(pipeline)

        pipeline.repository_name = data["repository_name"]
        pipeline.workflow_name = data["workflow_name"]
        pipeline.branch = data["branch"]
        pipeline.commit_sha = data["commit_sha"]
        pipeline.status = data["status"]
        pipeline.started_at = started_at or pipeline.started_at or datetime.now(timezone.utc)
        pipeline.completed_at = completed_at or datetime.now(timezone.utc)
        pipeline.duration = duration
        pipeline.workflow_url = (
            data.get("workflow_url")
            or f"https://github.com/{data['repository_name']}/actions/runs/{data['run_id']}"
        )
        if sanitized_logs:
            pipeline.raw_logs = sanitized_logs

        db.session.commit()

        ai_report_dict = None
        issue_result = None

        if pipeline.status == "failure":
            analysis = analyzer.analyze(
                sanitized_logs or pipeline.raw_logs or "",
                context={
                    "repository_name": pipeline.repository_name,
                    "workflow_name": pipeline.workflow_name,
                    "branch": pipeline.branch,
                    "commit_sha": pipeline.commit_sha,
                },
            )
            report = AIReport(
                pipeline_id=pipeline.id,
                failure_type=analysis["failure_type"],
                summary=analysis["summary"],
                root_cause=analysis["root_cause"],
                error_explanation=analysis.get("error_explanation"),
                affected_components=analysis.get("affected_components"),
                recommendation=analysis["recommendation"],
                suggested_code_changes=analysis.get("suggested_code_changes"),
                severity=analysis["severity"],
                prevention=analysis["prevention"],
            )
            db.session.add(report)
            db.session.commit()
            ai_report_dict = report.to_dict()
            issue_result = issue_creator.create_for_pipeline(pipeline, report)

        return {
            "created": created_new,
            "pipeline": pipeline.to_dict(include_relations=True),
            "ai_report": ai_report_dict,
            "github_issue": issue_result,
        }

    @classmethod
    def trigger_manual_analysis(
        cls,
        pipeline_id: int,
        analyzer: FailureAnalyzer,
        issue_creator: IssueCreator,
        github_client: GitHubClient,
        custom_logs: str | None = None,
    ) -> dict[str, Any] | None:
        """Manually run AI failure analysis on an existing pipeline."""
        pipeline = db.session.get(Pipeline, pipeline_id)
        if pipeline is None:
            return None

        logs = custom_logs or pipeline.raw_logs or ""
        if not logs:
            try:
                logs = github_client.get_workflow_run_logs(
                    pipeline.repository_name, pipeline.run_id
                )
            except GitHubAPIError as exc:
                logger.warning("Manual analysis log fetch failed: %s", exc)
                logs = ""

        sanitized_logs = truncate_logs(sanitize_logs(logs), max_chars=analyzer.max_log_chars)
        if sanitized_logs:
            pipeline.raw_logs = sanitized_logs

        analysis = analyzer.analyze(
            sanitized_logs,
            context={
                "repository_name": pipeline.repository_name,
                "workflow_name": pipeline.workflow_name,
                "branch": pipeline.branch,
                "commit_sha": pipeline.commit_sha,
            },
        )
        report = AIReport(
            pipeline_id=pipeline.id,
            failure_type=analysis["failure_type"],
            summary=analysis["summary"],
            root_cause=analysis["root_cause"],
            error_explanation=analysis.get("error_explanation"),
            affected_components=analysis.get("affected_components"),
            recommendation=analysis["recommendation"],
            suggested_code_changes=analysis.get("suggested_code_changes"),
            severity=analysis["severity"],
            prevention=analysis["prevention"],
        )
        db.session.add(report)
        db.session.commit()

        issue_result = None
        if pipeline.status == "failure":
            issue_result = issue_creator.create_for_pipeline(pipeline, report)

        return {
            "pipeline_id": pipeline.id,
            "ai_report": report.to_dict(),
            "github_issue": issue_result,
        }
