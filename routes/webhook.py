"""GitHub Actions webhook endpoint with HMAC-SHA256 signature verification."""

from __future__ import annotations

import hashlib
import hmac
import logging

from flask import Blueprint, current_app, jsonify, request

from services.pipeline_service import PipelineService

logger = logging.getLogger(__name__)

webhook_bp = Blueprint("webhook", __name__)


def verify_webhook_signature(payload_body: bytes, secret: str, signature_header: str | None) -> bool:
    """Verify HMAC-SHA256 webhook signature using constant-time comparison."""
    if not secret:
        return True
    if not signature_header:
        return False

    expected_hex = hmac.new(
        secret.encode("utf-8"), payload_body, hashlib.sha256
    ).hexdigest()
    expected = f"sha256={expected_hex}"

    provided = signature_header.strip()
    if not provided.startswith("sha256="):
        provided = f"sha256={provided}"

    return hmac.compare_digest(expected, provided)


@webhook_bp.route("/api/webhook/github", methods=["POST"])
def receive_github_webhook():
    """Receive GitHub Actions workflow execution events."""
    secret = current_app.config.get("GITHUB_WEBHOOK_SECRET", "")
    signature = request.headers.get("X-Hub-Signature-256") or request.headers.get(
        "X-Webhook-Signature"
    )

    if not verify_webhook_signature(request.get_data(), secret, signature):
        logger.warning("Rejected webhook request due to invalid or missing signature.")
        return jsonify({"error": "Invalid or missing webhook signature."}), 401

    if request.headers.get("X-GitHub-Event") == "ping":
        return jsonify({"message": "pong", "status": "ok"}), 200

    if not request.is_json:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Invalid JSON object payload."}), 400

    try:
        result = PipelineService.process_workflow_event(
            raw_payload=payload,
            analyzer=current_app.extensions["failure_analyzer"],
            issue_creator=current_app.extensions["issue_creator"],
            github_client=current_app.extensions["github_client"],
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        logger.exception("Unexpected error processing webhook: %s", exc)
        return jsonify({"error": "Internal server error while processing pipeline event."}), 500

    status_code = 201 if result["created"] else 200
    return jsonify(result), status_code
