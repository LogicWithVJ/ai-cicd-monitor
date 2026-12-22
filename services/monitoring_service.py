"""Analytics and monitoring aggregation service."""

from __future__ import annotations

from collections import Counter, defaultdict

from models import AIReport, GitHubIssue, Pipeline


class MonitoringService:
    """Computes dashboard KPIs, trends, and failure distributions from SQLite."""

    @staticmethod
    def get_analytics() -> dict:
        """Return aggregated pipeline metrics and Chart.js-ready datasets."""
        pipelines = Pipeline.query.order_by(Pipeline.created_at.asc()).all()
        reports = AIReport.query.all()
        issues = GitHubIssue.query.all()

        total = len(pipelines)
        successful = sum(1 for p in pipelines if p.status == "success")
        failed = sum(1 for p in pipelines if p.status == "failure")
        other = total - successful - failed

        success_rate = round((successful / total) * 100, 1) if total > 0 else 0.0
        durations = [p.duration for p in pipelines if p.duration is not None and p.duration > 0]
        avg_duration = round(sum(durations) / len(durations), 2) if durations else 0.0

        # Failure categories breakdown
        category_counts = Counter(r.failure_type for r in reports)
        severity_counts = Counter(r.severity for r in reports)

        # Daily trend aggregation
        daily_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"success": 0, "failure": 0})
        for p in pipelines:
            ts = p.completed_at or p.started_at or p.created_at
            day_key = ts.strftime("%Y-%m-%d") if ts else "unknown"
            if p.status == "success":
                daily_stats[day_key]["success"] += 1
            elif p.status == "failure":
                daily_stats[day_key]["failure"] += 1

        sorted_days = sorted(daily_stats.keys())[-14:]
        trends_over_time = {
            "labels": sorted_days,
            "success": [daily_stats[d]["success"] for d in sorted_days],
            "failure": [daily_stats[d]["failure"] for d in sorted_days],
        }

        # Recent build duration performance (last 15 runs)
        recent_runs = pipelines[-15:]
        performance_trends = {
            "labels": [f"#{p.id} ({p.commit_sha[:7]})" for p in recent_runs],
            "durations": [round(p.duration or 0.0, 2) for p in recent_runs],
            "statuses": [p.status for p in recent_runs],
        }

        repositories = sorted({p.repository_name for p in pipelines})

        return {
            "overview": {
                "total_pipelines": total,
                "successful_builds": successful,
                "failed_builds": failed,
                "other_builds": other,
                "success_percentage": success_rate,
                "average_execution_time": avg_duration,
                "total_ai_reports": len(reports),
                "total_github_issues": len(issues),
            },
            "status_distribution": {
                "success": successful,
                "failure": failed,
                "other": other,
            },
            "failure_categories": dict(category_counts),
            "severity_distribution": dict(severity_counts),
            "trends_over_time": trends_over_time,
            "performance_trends": performance_trends,
            "repositories": repositories,
        }
