"""Flask application factory and entry point."""

from __future__ import annotations

import logging
import os

from flask import Flask, jsonify

from ai_engine.analyzer import FailureAnalyzer
from config import Config
from github_integration.github_client import GitHubClient
from github_integration.issue_creator import IssueCreator
from models import db
from routes import analytics_bp, pipelines_bp, webhook_bp


def configure_logging(app: Flask) -> None:
    """Configure structured console logging."""
    level = logging.DEBUG if app.debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def create_app(config_class: type[Config] = Config) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config.from_object(config_class)
    configure_logging(app)

    db.init_app(app)

    # Initialize shared service dependencies
    mock_mode = bool(app.config.get("MOCK_MODE", False))
    analyzer = FailureAnalyzer(
        api_key=app.config.get("OPENAI_API_KEY", ""),
        model=app.config.get("OPENAI_MODEL", "gpt-4o-mini"),
        mock_mode=mock_mode,
        max_log_chars=app.config.get("LOG_MAX_CHARS", 12000),
        timeout_seconds=app.config.get("REQUEST_TIMEOUT_SECONDS", 20),
    )
    github_client = GitHubClient(
        token=app.config.get("GITHUB_TOKEN", ""),
        base_url=app.config.get("GITHUB_API_BASE_URL", "https://api.github.com"),
        mock_mode=mock_mode,
        timeout_seconds=app.config.get("REQUEST_TIMEOUT_SECONDS", 20),
    )
    issue_creator = IssueCreator(github_client=github_client)

    app.extensions["failure_analyzer"] = analyzer
    app.extensions["github_client"] = github_client
    app.extensions["issue_creator"] = issue_creator

    # Register blueprints
    app.register_blueprint(webhook_bp)
    app.register_blueprint(pipelines_bp)
    app.register_blueprint(analytics_bp)

    # Global JSON error handlers for API routes
    @app.errorhandler(404)
    def not_found(error):
        return jsonify({"error": "Resource not found."}), 404

    @app.errorhandler(500)
    def internal_error(error):
        return jsonify({"error": "Internal server error."}), 500

    with app.app_context():
        db.create_all()

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() in {"1", "true", "yes"}
    app.run(host="0.0.0.0", port=port, debug=debug)
