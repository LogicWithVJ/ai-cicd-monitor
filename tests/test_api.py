"""API endpoint integration tests."""

import hashlib
import hmac
import json

import pytest

from app import create_app
from config import TestingConfig
from models import db


@pytest.fixture
def client():
    app = create_app(TestingConfig)
    with app.app_context():
        db.create_all()
        with app.test_client() as test_client:
            yield test_client
        db.session.remove()
        db.drop_all()


def _sign(body_bytes: bytes, secret: str = "test-webhook-secret") -> str:
    digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_health_endpoint(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"


def test_webhook_rejects_invalid_signature(client):
    body = json.dumps({"repository_name": "org/repo"}).encode("utf-8")
    resp = client.post(
        "/api/webhook/github",
        data=body,
        content_type="application/json",
        headers={"X-Hub-Signature-256": "sha256=invalid"},
    )
    assert resp.status_code == 401


def test_webhook_and_query_endpoints_end_to_end(client):
    # 1. Send failing pipeline webhook
    fail_payload = {
        "repository_name": "devops/payments-api",
        "workflow_name": "Build & Test",
        "branch": "main",
        "commit_sha": "a1b2c3d4e5f6",
        "run_id": "5001",
        "status": "failure",
        "duration": 25.0,
        "logs": "FAILED tests/test_billing.py::test_charge - AssertionError",
    }
    fail_body = json.dumps(fail_payload).encode("utf-8")
    resp = client.post(
        "/api/webhook/github",
        data=fail_body,
        content_type="application/json",
        headers={"X-Hub-Signature-256": _sign(fail_body)},
    )
    assert resp.status_code == 201
    created = resp.get_json()
    pipeline_id = created["pipeline"]["id"]
    assert created["ai_report"]["failure_type"] == "Test Failure"
    assert created["github_issue"]["created"] is True

    # 2. Send passing pipeline webhook
    pass_payload = {
        "repository_name": "devops/payments-api",
        "workflow_name": "Build & Test",
        "branch": "main",
        "commit_sha": "f6e5d4c3b2a1",
        "run_id": "5002",
        "status": "success",
        "duration": 15.0,
    }
    pass_body = json.dumps(pass_payload).encode("utf-8")
    resp2 = client.post(
        "/api/webhook/github",
        data=pass_body,
        content_type="application/json",
        headers={"X-Hub-Signature-256": _sign(pass_body)},
    )
    assert resp2.status_code == 201

    # 3. Query /api/pipelines with filter
    list_resp = client.get("/api/pipelines?status=failure")
    assert list_resp.status_code == 200
    assert list_resp.get_json()["total"] == 1

    # 4. Query /api/pipelines/<id>
    detail_resp = client.get(f"/api/pipelines/{pipeline_id}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.get_json()["ai_reports"]) == 1

    # 5. Query /api/analytics
    analytics_resp = client.get("/api/analytics")
    assert analytics_resp.status_code == 200
    overview = analytics_resp.get_json()["overview"]
    assert overview["total_pipelines"] == 2
    assert overview["successful_builds"] == 1
    assert overview["failed_builds"] == 1
    assert overview["success_percentage"] == 50.0

    # 6. Query /api/ai-reports
    reports_resp = client.get("/api/ai-reports")
    assert reports_resp.status_code == 200
    assert reports_resp.get_json()["total"] == 1

    # 7. Manually trigger /api/analyze/<id>
    analyze_resp = client.post(f"/api/analyze/{pipeline_id}")
    assert analyze_resp.status_code == 200
    assert analyze_resp.get_json()["ai_report"]["pipeline_id"] == pipeline_id

    # 8. Dashboard HTML pages render
    assert client.get("/").status_code == 200
    assert client.get("/reports").status_code == 200
    assert client.get(f"/pipelines/{pipeline_id}").status_code == 200
    assert client.get("/pipelines/99999").status_code == 404
