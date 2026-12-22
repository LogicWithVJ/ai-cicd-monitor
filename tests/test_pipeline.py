"""Integration tests for PipelineService, SQLite persistence, and IssueCreator."""

import pytest

from ai_engine.analyzer import FailureAnalyzer
from app import create_app
from config import TestingConfig
from github_integration.github_client import GitHubAPIError, GitHubClient
from github_integration.issue_creator import IssueCreator
from models import AIReport, GitHubIssue, Pipeline, db
from services.pipeline_service import PipelineService


@pytest.fixture
def app_ctx():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_successful_pipeline_registration(app_ctx):
    analyzer = FailureAnalyzer(mock_mode=True)
    gh_client = GitHubClient(mock_mode=True)
    issue_creator = IssueCreator(gh_client)

    result = PipelineService.process_workflow_event(
        raw_payload={
            "repository_name": "acme/web-service",
            "workflow_name": "CI",
            "branch": "main",
            "commit_sha": "abc1234567890",
            "run_id": "run-1001",
            "status": "success",
            "duration": 42.5,
        },
        analyzer=analyzer,
        issue_creator=issue_creator,
        github_client=gh_client,
    )

    assert result["created"] is True
    assert result["pipeline"]["status"] == "success"
    assert result["ai_report"] is None
    assert result["github_issue"] is None
    assert Pipeline.query.count() == 1
    assert AIReport.query.count() == 0


def test_failed_pipeline_creates_ai_report_and_prevents_duplicate_issue(app_ctx):
    analyzer = FailureAnalyzer(mock_mode=True)
    gh_client = GitHubClient(mock_mode=True)
    issue_creator = IssueCreator(gh_client)

    payload = {
        "repository_name": "acme/web-service",
        "workflow_name": "CI",
        "branch": "feature/auth",
        "commit_sha": "def9876543210",
        "run_id": "run-2002",
        "status": "failure",
        "duration": 18.2,
        "logs": "ModuleNotFoundError: No module named 'pydantic'",
    }

    first = PipelineService.process_workflow_event(
        raw_payload=payload,
        analyzer=analyzer,
        issue_creator=issue_creator,
        github_client=gh_client,
    )
    assert first["ai_report"]["failure_type"] == "Dependency Error"
    assert first["github_issue"]["created"] is True
    assert GitHubIssue.query.count() == 1

    # Re-deliver same run_id -> should NOT create a duplicate GitHub issue
    second = PipelineService.process_workflow_event(
        raw_payload=payload,
        analyzer=analyzer,
        issue_creator=issue_creator,
        github_client=gh_client,
    )
    assert second["created"] is False
    assert second["github_issue"]["duplicate"] is True
    assert GitHubIssue.query.count() == 1


def test_github_api_error_is_handled_gracefully(app_ctx, monkeypatch):
    analyzer = FailureAnalyzer(mock_mode=True)
    gh_client = GitHubClient(mock_mode=True)

    def raise_api_error(*args, **kwargs):
        raise GitHubAPIError("Unauthorized", status_code=401)

    monkeypatch.setattr(gh_client, "create_issue", raise_api_error)
    issue_creator = IssueCreator(gh_client)

    result = PipelineService.process_workflow_event(
        raw_payload={
            "repository_name": "acme/web-service",
            "workflow_name": "CI",
            "branch": "main",
            "commit_sha": "111222333444",
            "run_id": "run-3003",
            "status": "failure",
            "logs": "SyntaxError: invalid syntax",
        },
        analyzer=analyzer,
        issue_creator=issue_creator,
        github_client=gh_client,
    )

    assert result["ai_report"] is not None
    assert result["github_issue"]["created"] is False
    assert "Unauthorized" in result["github_issue"]["error"]
    assert GitHubIssue.query.count() == 0
