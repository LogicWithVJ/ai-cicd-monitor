"""Automated GitHub issue creation with duplicate prevention."""

from __future__ import annotations

import logging
from typing import Any

from github_integration.github_client import GitHubAPIError, GitHubClient
from models import AIReport, GitHubIssue, Pipeline, db

logger = logging.getLogger(__name__)


class IssueCreator:
    """Creates formatted GitHub issues from AI failure reports while preventing duplicates."""

    DEFAULT_LABELS = ["ci-failure", "ai-analysis", "bug"]

    def __init__(self, github_client: GitHubClient) -> None:
        self.client = github_client

    @staticmethod
    def build_issue_title(pipeline: Pipeline, report: AIReport) -> str:
        """Build a concise, informative GitHub issue title."""
        return (
            f"[CI Failure] {report.failure_type} in {pipeline.workflow_name} "
            f"({pipeline.branch} @ {pipeline.commit_sha[:7]})"
        )

    @staticmethod
    def build_issue_body(pipeline: Pipeline, report: AIReport) -> str:
        """Build structured Markdown issue body with workflow details and AI debugging report."""
        run_link = pipeline.workflow_url or f"Run ID `{pipeline.run_id}`"
        return (
            f"## Automated CI/CD Failure Report\n\n"
            f"| Field | Value |\n"
            f"|---|---|\n"
            f"| **Repository** | `{pipeline.repository_name}` |\n"
            f"| **Workflow** | `{pipeline.workflow_name}` |\n"
            f"| **Branch** | `{pipeline.branch}` |\n"
            f"| **Commit SHA** | `{pipeline.commit_sha}` |\n"
            f"| **Run ID** | `{pipeline.run_id}` |\n"
            f"| **Workflow Run** | {run_link} |\n"
            f"| **Severity** | **{report.severity}** |\n\n"
            f"### Failure Summary\n"
            f"{report.summary}\n\n"
            f"### Root Cause\n"
            f"{report.root_cause}\n\n"
            f"### Error Explanation\n"
            f"{report.error_explanation or report.root_cause}\n\n"
            f"### Affected Components\n"
            f"{report.affected_components or 'Not explicitly identified'}\n\n"
            f"### Recommended Solution\n"
            f"{report.recommendation}\n\n"
            f"### Suggested Code Changes\n"
            f"```\n{report.suggested_code_changes or 'N/A'}\n```\n\n"
            f"### Prevention Recommendations\n"
            f"{report.prevention}\n\n"
            f"---\n"
            f"*Generated automatically by **AI-Powered CI/CD Monitoring and Debugging System** "
            f"(Run `{pipeline.run_id}`)*"
        )

    def create_for_pipeline(self, pipeline: Pipeline, report: AIReport) -> dict[str, Any]:
        """Create a GitHub issue for a failed pipeline unless one already exists."""
        existing = GitHubIssue.query.filter_by(pipeline_id=pipeline.id).first()
        if existing:
            logger.info(
                "Duplicate issue prevented for pipeline id=%s (run_id=%s); existing issue #%s",
                pipeline.id,
                pipeline.run_id,
                existing.issue_number,
            )
            return {
                "created": False,
                "duplicate": True,
                "issue": existing.to_dict(),
            }

        title = self.build_issue_title(pipeline, report)
        body = self.build_issue_body(pipeline, report)

        try:
            created = self.client.create_issue(
                repo_full_name=pipeline.repository_name,
                title=title,
                body=body,
                labels=self.DEFAULT_LABELS,
            )
        except GitHubAPIError as exc:
            logger.error(
                "Failed to create GitHub issue for pipeline id=%s: %s", pipeline.id, exc
            )
            return {
                "created": False,
                "duplicate": False,
                "error": str(exc),
            }

        issue_record = GitHubIssue(
            pipeline_id=pipeline.id,
            issue_number=int(created["number"]),
            issue_url=str(created["html_url"]),
            issue_status=str(created.get("state", "open")),
        )
        db.session.add(issue_record)
        db.session.commit()

        logger.info(
            "Created GitHub issue #%s for pipeline id=%s (run_id=%s)",
            issue_record.issue_number,
            pipeline.id,
            pipeline.run_id,
        )
        return {
            "created": True,
            "duplicate": False,
            "issue": issue_record.to_dict(),
        }
