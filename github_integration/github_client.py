"""GitHub REST API client for workflow runs, logs, and issues."""

from __future__ import annotations

import io
import logging
import zipfile
from typing import Any

import requests

logger = logging.getLogger(__name__)


class GitHubAPIError(Exception):
    """Raised when a GitHub REST API call fails."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubClient:
    """Wrapper around the GitHub REST API with mock mode support."""

    def __init__(
        self,
        token: str = "",
        base_url: str = "https://api.github.com",
        mock_mode: bool = False,
        timeout_seconds: int = 20,
    ) -> None:
        self.token = (token or "").strip()
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.mock_mode = mock_mode or not self._has_valid_token(self.token)

    @staticmethod
    def _has_valid_token(token: str) -> bool:
        if not token:
            return False
        placeholders = {"ghp_your_github_personal_access_token", "your-github-token", "changeme"}
        return token.lower() not in placeholders

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ai-cicd-monitor/1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def get_workflow_run(self, repo_full_name: str, run_id: str | int) -> dict[str, Any]:
        """Retrieve workflow run metadata from GitHub Actions REST API."""
        if self.mock_mode:
            return {
                "id": int(run_id) if str(run_id).isdigit() else 10001,
                "name": "CI Pipeline",
                "head_branch": "main",
                "head_sha": "0000000000000000000000000000000000000000",
                "status": "completed",
                "conclusion": "failure",
                "html_url": f"https://github.com/{repo_full_name}/actions/runs/{run_id}",
                "run_started_at": None,
                "updated_at": None,
            }

        url = f"{self.base_url}/repos/{repo_full_name}/actions/runs/{run_id}"
        try:
            resp = requests.get(url, headers=self._headers(), timeout=self.timeout_seconds)
        except requests.RequestException as exc:
            raise GitHubAPIError(f"Network error contacting GitHub API: {exc}") from exc

        if resp.status_code == 401:
            raise GitHubAPIError("GitHub authentication failed (401 Unauthorized).", status_code=401)
        if resp.status_code == 403:
            raise GitHubAPIError("GitHub API forbidden or rate-limited (403).", status_code=403)
        if resp.status_code == 404:
            raise GitHubAPIError(
                f"Workflow run {run_id} not found in {repo_full_name} (404).", status_code=404
            )
        if not resp.ok:
            raise GitHubAPIError(
                f"GitHub API error {resp.status_code}: {resp.text[:200]}",
                status_code=resp.status_code,
            )

        return resp.json()

    def get_workflow_run_logs(self, repo_full_name: str, run_id: str | int) -> str:
        """Download and extract text logs for a GitHub Actions workflow run."""
        if self.mock_mode:
            return (
                "Step: Run pytest\n"
                "FAILED tests/test_sample.py::test_example - AssertionError: expected 200, got 500\n"
            )

        url = f"{self.base_url}/repos/{repo_full_name}/actions/runs/{run_id}/logs"
        try:
            resp = requests.get(
                url, headers=self._headers(), timeout=self.timeout_seconds, allow_redirects=True
            )
        except requests.RequestException as exc:
            raise GitHubAPIError(f"Failed to download workflow logs: {exc}") from exc

        if not resp.ok:
            raise GitHubAPIError(
                f"Unable to fetch workflow logs (HTTP {resp.status_code}).",
                status_code=resp.status_code,
            )

        try:
            with zipfile.ZipFile(io.BytesIO(resp.content)) as archive:
                chunks: list[str] = []
                for name in sorted(archive.namelist()):
                    if name.endswith(".txt"):
                        content = archive.read(name).decode("utf-8", errors="replace")
                        chunks.append(f"=== {name} ===\n{content}")
                return "\n".join(chunks)
        except zipfile.BadZipFile:
            return resp.text

    def create_issue(
        self,
        repo_full_name: str,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a GitHub issue in the target repository."""
        issue_labels = labels or ["ci-failure", "ai-analysis", "bug"]

        if self.mock_mode:
            mock_number = abs(hash(f"{repo_full_name}:{title}")) % 9000 + 100
            return {
                "number": mock_number,
                "html_url": f"https://github.com/{repo_full_name}/issues/{mock_number}",
                "state": "open",
                "title": title,
                "mock": True,
            }

        url = f"{self.base_url}/repos/{repo_full_name}/issues"
        payload = {"title": title, "body": body, "labels": issue_labels}

        try:
            resp = requests.post(
                url, headers=self._headers(), json=payload, timeout=self.timeout_seconds
            )
        except requests.RequestException as exc:
            raise GitHubAPIError(f"Network error creating GitHub issue: {exc}") from exc

        if resp.status_code == 401:
            raise GitHubAPIError("GitHub authentication failed (401 Unauthorized).", status_code=401)
        if resp.status_code == 403:
            raise GitHubAPIError("GitHub API permission denied or rate limit hit (403).", status_code=403)
        if resp.status_code == 404:
            raise GitHubAPIError(
                f"Repository '{repo_full_name}' not found or token lacks repo scope (404).",
                status_code=404,
            )
        if resp.status_code == 422:
            raise GitHubAPIError(
                f"GitHub issue validation failed (422): {resp.text[:200]}", status_code=422
            )
        if not resp.ok:
            raise GitHubAPIError(
                f"GitHub issue creation failed ({resp.status_code}): {resp.text[:200]}",
                status_code=resp.status_code,
            )

        return resp.json()
