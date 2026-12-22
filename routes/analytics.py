"""Analytics, AI reports, and health check REST endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import text

from models import AIReport, Pipeline, db
from services.monitoring_service import MonitoringService

analytics_bp = Blueprint("analytics", __name__)


@analytics_bp.route("/api/analytics", methods=["GET"])
def get_analytics():
    """Return pipeline statistics and Chart.js datasets."""
    return jsonify(MonitoringService.get_analytics())


@analytics_bp.route("/api/ai-reports", methods=["GET"])
def get_ai_reports():
    """Return AI-generated debugging reports with pipeline and issue context."""
    severity = request.args.get("severity", "").strip()
    failure_type = request.args.get("failure_type", "").strip()
    search = request.args.get("search", "").strip().lower()

    query = AIReport.query.order_by(AIReport.created_at.desc(), AIReport.id.desc())
    if severity and severity.lower() != "all":
        query = query.filter(AIReport.severity.ilike(severity))
    if failure_type and failure_type.lower() != "all":
        query = query.filter(AIReport.failure_type.ilike(failure_type))

    reports = query.all()
    results = []
    for report in reports:
        pipeline = db.session.get(Pipeline, report.pipeline_id)
        if search:
            haystack = " ".join(
                [
                    report.failure_type or "",
                    report.summary or "",
                    report.root_cause or "",
                    pipeline.repository_name if pipeline else "",
                    pipeline.workflow_name if pipeline else "",
                ]
            ).lower()
            if search not in haystack:
                continue

        item = report.to_dict()
        item["pipeline"] = pipeline.to_dict() if pipeline else None
        item["github_issues"] = (
            [i.to_dict() for i in pipeline.github_issues] if pipeline else []
        )
        results.append(item)

    return jsonify({"reports": results, "total": len(results)})


@analytics_bp.route("/api/health", methods=["GET"])
def health_check():
    """Return application and database health status."""
    db_status = "connected"
    http_code = 200
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        db_status = "disconnected"
        http_code = 503

    analyzer = current_app.extensions.get("failure_analyzer")
    github_client = current_app.extensions.get("github_client")

    return (
        jsonify(
            {
                "status": "healthy" if http_code == 200 else "degraded",
                "database": db_status,
                "ai_mock_mode": analyzer.mock_mode if analyzer else True,
                "github_mock_mode": github_client.mock_mode if github_client else True,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ),
        http_code,
    )
