"""Pipeline REST API endpoints and dashboard HTML views."""

from __future__ import annotations

import logging

from flask import Blueprint, current_app, jsonify, render_template, request
from sqlalchemy import or_

from github_integration.github_client import GitHubAPIError
from models import Pipeline, db
from services.pipeline_service import PipelineService

logger = logging.getLogger(__name__)

pipelines_bp = Blueprint("pipelines", __name__)


# --- HTML Views ---


@pipelines_bp.route("/")
def dashboard_view():
    """Render main live DevOps monitoring dashboard."""
    return render_template("dashboard.html")


@pipelines_bp.route("/pipelines/<int:pipeline_id>")
def pipeline_details_view(pipeline_id: int):
    """Render detailed view for a single pipeline run."""
    pipeline = db.session.get(Pipeline, pipeline_id)
    if pipeline is None:
        return render_template("pipeline_details.html", pipeline=None), 404
    return render_template("pipeline_details.html", pipeline=pipeline.to_dict(include_relations=True))


@pipelines_bp.route("/reports")
def reports_view():
    """Render AI debugging reports explorer page."""
    return render_template("reports.html")


# --- REST API Endpoints ---


@pipelines_bp.route("/api/pipelines", methods=["GET"])
def list_pipelines():
    """Return pipeline execution history with optional filtering."""
    status = request.args.get("status", "").strip().lower()
    repository = request.args.get("repository", "").strip()
    search = request.args.get("search", "").strip()
    limit = min(request.args.get("limit", default=50, type=int), 200)
    offset = max(request.args.get("offset", default=0, type=int), 0)

    query = Pipeline.query

    if status and status != "all":
        query = query.filter(Pipeline.status == status)
    if repository and repository != "all":
        query = query.filter(Pipeline.repository_name == repository)
    if search:
        like_term = f"%{search}%"
        query = query.filter(
            or_(
                Pipeline.repository_name.ilike(like_term),
                Pipeline.workflow_name.ilike(like_term),
                Pipeline.branch.ilike(like_term),
                Pipeline.commit_sha.ilike(like_term),
                Pipeline.run_id.ilike(like_term),
            )
        )

    total = query.count()
    items = (
        query.order_by(Pipeline.created_at.desc(), Pipeline.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return jsonify(
        {
            "pipelines": [p.to_dict() for p in items],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@pipelines_bp.route("/api/pipelines/<int:pipeline_id>", methods=["GET"])
def get_pipeline_detail(pipeline_id: int):
    """Return detailed pipeline record including AI reports and GitHub issues."""
    pipeline = db.session.get(Pipeline, pipeline_id)
    if pipeline is None:
        return jsonify({"error": f"Pipeline {pipeline_id} not found."}), 404
    return jsonify(pipeline.to_dict(include_relations=True))


@pipelines_bp.route("/api/analyze/<int:pipeline_id>", methods=["POST"])
def analyze_pipeline(pipeline_id: int):
    """Manually trigger AI failure analysis for an existing pipeline."""
    body = request.get_json(silent=True) or {}
    custom_logs = body.get("logs") if isinstance(body, dict) else None

    result = PipelineService.trigger_manual_analysis(
        pipeline_id=pipeline_id,
        analyzer=current_app.extensions["failure_analyzer"],
        issue_creator=current_app.extensions["issue_creator"],
        github_client=current_app.extensions["github_client"],
        custom_logs=custom_logs,
    )
    if result is None:
        return jsonify({"error": f"Pipeline {pipeline_id} not found."}), 404

    return jsonify(result), 200


@pipelines_bp.route("/api/pipelines/sync", methods=["POST"])
def sync_github_run():
    """Fetch a workflow run directly from GitHub's REST API and ingest it."""
    body = request.get_json(silent=True) or {}
    repo = str(body.get("repository_name", "")).strip()
    run_id = str(body.get("run_id", "")).strip()

    if not repo or not run_id:
        return jsonify({"error": "Both 'repository_name' and 'run_id' are required."}), 400

    github_client = current_app.extensions["github_client"]
    try:
        wf = github_client.get_workflow_run(repo, run_id)
    except GitHubAPIError as exc:
        return jsonify({"error": str(exc)}), exc.status_code or 502

    normalized_input = {
        "repository": {"full_name": repo},
        "workflow_run": wf,
    }
    result = PipelineService.process_workflow_event(
        raw_payload=normalized_input,
        analyzer=current_app.extensions["failure_analyzer"],
        issue_creator=current_app.extensions["issue_creator"],
        github_client=github_client,
    )
    return jsonify(result), 200
