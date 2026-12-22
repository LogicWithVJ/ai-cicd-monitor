"""SQLAlchemy database models for the CI/CD Monitoring System."""

from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(timezone.utc)


class Pipeline(db.Model):
    """Represents a single GitHub Actions workflow run."""

    __tablename__ = "pipelines"

    id = db.Column(db.Integer, primary_key=True)
    repository_name = db.Column(db.String(255), nullable=False, index=True)
    workflow_name = db.Column(db.String(255), nullable=False)
    branch = db.Column(db.String(255), nullable=False, index=True)
    commit_sha = db.Column(db.String(64), nullable=False)
    run_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    status = db.Column(db.String(50), nullable=False, index=True)
    started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    duration = db.Column(db.Float, nullable=True, default=0.0)
    workflow_url = db.Column(db.String(500), nullable=True)
    raw_logs = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    ai_reports = db.relationship(
        "AIReport",
        backref="pipeline",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="AIReport.created_at.desc()",
    )
    github_issues = db.relationship(
        "GitHubIssue",
        backref="pipeline",
        lazy=True,
        cascade="all, delete-orphan",
        order_by="GitHubIssue.created_at.desc()",
    )

    def to_dict(self, include_relations: bool = False) -> dict:
        """Serialize pipeline record to dictionary."""
        data = {
            "id": self.id,
            "repository_name": self.repository_name,
            "workflow_name": self.workflow_name,
            "branch": self.branch,
            "commit_sha": self.commit_sha,
            "short_sha": self.commit_sha[:7] if self.commit_sha else "",
            "run_id": self.run_id,
            "status": self.status,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "duration": round(self.duration, 2) if self.duration is not None else 0.0,
            "workflow_url": self.workflow_url,
            "has_ai_report": len(self.ai_reports) > 0,
            "has_github_issue": len(self.github_issues) > 0,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if include_relations:
            data["raw_logs"] = self.raw_logs
            data["ai_reports"] = [r.to_dict() for r in self.ai_reports]
            data["github_issues"] = [i.to_dict() for i in self.github_issues]
        return data


class AIReport(db.Model):
    """Represents an AI-generated root-cause debugging report for a failed pipeline."""

    __tablename__ = "ai_reports"

    id = db.Column(db.Integer, primary_key=True)
    pipeline_id = db.Column(
        db.Integer, db.ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    failure_type = db.Column(db.String(100), nullable=False)
    summary = db.Column(db.Text, nullable=False)
    root_cause = db.Column(db.Text, nullable=False)
    error_explanation = db.Column(db.Text, nullable=True)
    affected_components = db.Column(db.Text, nullable=True)
    recommendation = db.Column(db.Text, nullable=False)
    suggested_code_changes = db.Column(db.Text, nullable=True)
    severity = db.Column(db.String(50), nullable=False, default="Medium")
    prevention = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        """Serialize AI report record to dictionary."""
        return {
            "id": self.id,
            "pipeline_id": self.pipeline_id,
            "failure_type": self.failure_type,
            "summary": self.summary,
            "root_cause": self.root_cause,
            "error_explanation": self.error_explanation,
            "affected_components": self.affected_components,
            "recommendation": self.recommendation,
            "suggested_code_changes": self.suggested_code_changes,
            "severity": self.severity,
            "prevention": self.prevention,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class GitHubIssue(db.Model):
    """Represents a GitHub issue created automatically for a failed pipeline."""

    __tablename__ = "github_issues"

    id = db.Column(db.Integer, primary_key=True)
    pipeline_id = db.Column(
        db.Integer, db.ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    issue_number = db.Column(db.Integer, nullable=False)
    issue_url = db.Column(db.String(500), nullable=False)
    issue_status = db.Column(db.String(50), nullable=False, default="open")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)

    def to_dict(self) -> dict:
        """Serialize GitHub issue record to dictionary."""
        return {
            "id": self.id,
            "pipeline_id": self.pipeline_id,
            "issue_number": self.issue_number,
            "issue_url": self.issue_url,
            "issue_status": self.issue_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
