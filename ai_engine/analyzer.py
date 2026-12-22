"""AI-powered CI/CD failure log analyzer with sanitization, LLM integration, and fallback heuristics."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from openai import OpenAI

logger = logging.getLogger(__name__)

SENSITIVE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{20,}"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "[REDACTED_GITHUB_PAT]"),
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_ACCESS_KEY]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED_BEARER_TOKEN]"),
    (re.compile(r"(https?://)([^:\s/@]+):([^@\s/]+)@"), r"\1[REDACTED_USER]:[REDACTED_PASS]@"),
    (
        re.compile(
            r"(?im)^(\s*(?:export\s+)?[A-Z0-9_]*"
            r"(?:SECRET|TOKEN|PASSWORD|PASSWD|API_KEY|AUTH_KEY|PRIVATE_KEY)"
            r"[A-Z0-9_]*\s*[:=]\s*)(.+)$"
        ),
        r"\1[REDACTED]",
    ),
]

VALID_SEVERITIES = {"Critical", "High", "Medium", "Low"}


def sanitize_logs(raw_logs: str | None) -> str:
    """Remove potential secrets, tokens, and credentials from CI/CD logs."""
    if not raw_logs:
        return ""
    cleaned = str(raw_logs)
    for pattern, replacement in SENSITIVE_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def truncate_logs(logs: str, max_chars: int = 12000) -> str:
    """Truncate logs to max_chars while preserving the most relevant tail section."""
    if not logs or len(logs) <= max_chars:
        return logs
    head_len = min(1500, max_chars // 5)
    tail_len = max_chars - head_len - 80
    return (
        f"{logs[:head_len]}\n\n"
        f"... [TRUNCATED {len(logs) - head_len - tail_len} CHARS] ...\n\n"
        f"{logs[-tail_len:]}"
    )


class FailureAnalyzer:
    """Analyzes CI/CD failure logs using OpenAI with deterministic fallback."""

    SYSTEM_PROMPT = (
        "You are a Senior DevOps Engineer and Python Debugging Expert. "
        "Analyze the provided CI/CD pipeline failure logs and metadata. "
        "Explain technical errors in simple, clear English and provide actionable fixes. "
        "Return ONLY valid JSON with these exact keys: "
        "failure_type, summary, root_cause, error_explanation, affected_components, "
        "recommendation, suggested_code_changes, severity, prevention. "
        "severity must be one of: Critical, High, Medium, Low. "
        "Do not include markdown code fences around the JSON."
    )

    def __init__(
        self,
        api_key: str = "",
        model: str = "gpt-4o-mini",
        mock_mode: bool = False,
        max_log_chars: int = 12000,
        timeout_seconds: int = 20,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model = model
        self.max_log_chars = max_log_chars
        self.timeout_seconds = timeout_seconds
        self.mock_mode = mock_mode or not self._has_valid_api_key(self.api_key)
        self._client: OpenAI | None = None
        if not self.mock_mode:
            self._client = OpenAI(api_key=self.api_key, timeout=self.timeout_seconds)

    @staticmethod
    def _has_valid_api_key(api_key: str) -> bool:
        if not api_key:
            return False
        placeholders = {"sk-your-openai-api-key", "your-openai-api-key", "changeme"}
        return api_key.lower() not in placeholders

    def analyze(self, logs: str | None, context: dict[str, Any] | None = None) -> dict[str, str]:
        """Sanitize logs, run AI analysis (or fallback), and return normalized report dict."""
        sanitized = sanitize_logs(logs)
        prepared_logs = truncate_logs(sanitized, max_chars=self.max_log_chars)
        ctx = context or {}

        if self.mock_mode or self._client is None:
            logger.info("Running FailureAnalyzer in mock/heuristic mode.")
            return self._heuristic_analyze(prepared_logs, ctx)

        user_prompt = self._build_prompt(prepared_logs, ctx)
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content or ""
            parsed = self._parse_ai_response(content)
            if parsed:
                return parsed
            logger.warning("AI response failed validation; falling back to heuristic analysis.")
        except Exception as exc:
            logger.error("OpenAI API analysis failed: %s", exc)

        return self._heuristic_analyze(prepared_logs, ctx)

    @staticmethod
    def _build_prompt(logs: str, ctx: dict[str, Any]) -> str:
        repo = ctx.get("repository_name", "unknown/repo")
        workflow = ctx.get("workflow_name", "CI")
        branch = ctx.get("branch", "unknown")
        commit_sha = ctx.get("commit_sha", "unknown")
        log_body = logs if logs.strip() else "No detailed log lines were captured."

        return (
            f"Repository: {repo}\n"
            f"Workflow: {workflow}\n"
            f"Branch: {branch}\n"
            f"Commit SHA: {commit_sha}\n\n"
            f"Failure Logs:\n{log_body}"
        )

    @classmethod
    def _parse_ai_response(cls, raw_text: str) -> dict[str, str] | None:
        """Parse and normalize JSON output from the LLM."""
        text = raw_text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.DOTALL).strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, flags=re.DOTALL)
            if not match:
                return None
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                return None

        if not isinstance(data, dict):
            return None

        required = ("failure_type", "summary", "root_cause", "recommendation", "prevention")
        if not all(isinstance(data.get(k), str) and data.get(k, "").strip() for k in required):
            return None

        severity = str(data.get("severity", "Medium")).strip().capitalize()
        if severity not in VALID_SEVERITIES:
            severity = "Medium"

        return {
            "failure_type": str(data["failure_type"]).strip()[:100],
            "summary": str(data["summary"]).strip(),
            "root_cause": str(data["root_cause"]).strip(),
            "error_explanation": str(
                data.get("error_explanation") or data["root_cause"]
            ).strip(),
            "affected_components": str(
                data.get("affected_components") or "Not explicitly identified in logs"
            ).strip(),
            "recommendation": str(data["recommendation"]).strip(),
            "suggested_code_changes": str(
                data.get("suggested_code_changes")
                or "Review the failing step and apply the recommended configuration or code fix."
            ).strip(),
            "severity": severity,
            "prevention": str(data["prevention"]).strip(),
        }

    @staticmethod
    def _extract_affected_files(logs: str) -> str:
        """Extract likely file paths mentioned in stack traces or lint output."""
        matches = re.findall(r'([A-Za-z0-9_./\\-]+\.(?:py|yml|yaml|json|txt|toml))', logs)
        unique: list[str] = []
        for item in matches:
            normalized = item.replace("\\", "/")
            if normalized not in unique:
                unique.append(normalized)
            if len(unique) >= 5:
                break
        return ", ".join(unique) if unique else "Not explicitly identified in logs"

    def _heuristic_analyze(self, logs: str, ctx: dict[str, Any]) -> dict[str, str]:
        """Deterministic rule-based failure analyzer used in mock mode or API fallback."""
        lower = logs.lower()
        affected = self._extract_affected_files(logs)
        workflow = ctx.get("workflow_name", "CI Pipeline")

        if (
            "modulenotfounderror" in lower
            or "importerror" in lower
            or "no matching distribution" in lower
        ):
            missing_pkg = re.search(r"No module named ['\"]([^'\"]+)['\"]", logs)
            pkg_name = missing_pkg.group(1) if missing_pkg else "a required Python package"
            affected_target = (
                affected
                if affected != "Not explicitly identified in logs"
                else "requirements.txt"
            )
            return {
                "failure_type": "Dependency Error",
                "summary": (
                    f"The {workflow} pipeline failed because {pkg_name} "
                    "could not be imported or installed."
                ),
                "root_cause": (
                    f"Missing or unpinned dependency ({pkg_name}) "
                    "in requirements.txt or virtual environment."
                ),
                "error_explanation": (
                    f"Python raised an import error for '{pkg_name}'. In clean CI runners, "
                    "only packages explicitly listed in requirements.txt are installed."
                ),
                "affected_components": affected_target,
                "recommendation": (
                    f"Add '{pkg_name}' with a pinned version to requirements.txt "
                    "and re-run the workflow."
                ),
                "suggested_code_changes": f"# requirements.txt\n{pkg_name}>=1.0.0",
                "severity": "High",
                "prevention": "Test dependency installation in a fresh virtual environment before pushing.",
            }

        if "syntaxerror" in lower or "indentationerror" in lower:
            return {
                "failure_type": "Syntax Error",
                "summary": f"The {workflow} pipeline failed due to invalid Python syntax.",
                "root_cause": "A Python source file contains a syntax or indentation error that prevented parsing.",
                "error_explanation": (
                    "The Python interpreter could not compile one of the modified files because of a "
                    "missing colon, unmatched bracket, or inconsistent indentation."
                ),
                "affected_components": affected,
                "recommendation": "Inspect the line number reported in the traceback and fix the syntax error.",
                "suggested_code_changes": "Run `python -m py_compile <file>` locally to verify syntax.",
                "severity": "High",
                "prevention": "Enable editor syntax highlighting and pre-commit hooks.",
            }

        if "flake8" in lower or re.search(r"\b[EWF]\d{3}\b", logs):
            return {
                "failure_type": "Linting Error",
                "summary": f"The {workflow} pipeline failed code style or linting checks with flake8.",
                "root_cause": (
                    "One or more files violated PEP 8 or flake8 rules "
                    "(e.g., unused imports, line length, or undefined names)."
                ),
                "error_explanation": (
                    "Static analysis caught style or potential bug patterns before tests could pass."
                ),
                "affected_components": affected,
                "recommendation": "Run `flake8` locally, fix the reported violations, and push a new commit.",
                "suggested_code_changes": "# Run locally:\nflake8 . --max-line-length=120",
                "severity": "Low",
                "prevention": "Configure IDE auto-formatting and run flake8 before committing.",
            }

        if (
            "assertionerror" in lower
            or ("failed" in lower and "pytest" in lower)
            or "== failures ==" in lower
        ):
            return {
                "failure_type": "Test Failure",
                "summary": f"Automated unit or integration tests failed during {workflow}.",
                "root_cause": (
                    "One or more pytest assertions failed due to a regression "
                    "or unexpected return value."
                ),
                "error_explanation": (
                    "The test suite executed, but actual behavior differed from expected assertions."
                ),
                "affected_components": affected,
                "recommendation": (
                    "Run `pytest -vv` locally to reproduce the failing test "
                    "and fix the application logic or test expectation."
                ),
                "suggested_code_changes": "# Reproduce locally:\npytest -vv --tb=short",
                "severity": "High",
                "prevention": "Run the full pytest suite locally prior to opening a pull request.",
            }

        if (
            "yaml" in lower
            or ("workflow" in lower and "error" in lower)
            or "permission denied" in lower
        ):
            affected_target = (
                affected
                if affected != "Not explicitly identified in logs"
                else ".github/workflows/ci.yml"
            )
            return {
                "failure_type": "Configuration Error",
                "summary": (
                    f"The {workflow} pipeline failed due to a CI/CD configuration "
                    "or environment issue."
                ),
                "root_cause": (
                    "Workflow YAML syntax, missing environment secret, "
                    "or runner permission misconfiguration."
                ),
                "error_explanation": (
                    "The CI runner encountered a configuration problem before or during step execution."
                ),
                "affected_components": affected_target,
                "recommendation": (
                    "Verify repository secrets, YAML indentation, and step permissions "
                    "in `.github/workflows/ci.yml`."
                ),
                "suggested_code_changes": (
                    "# Verify required GitHub Actions secrets are configured "
                    "in Settings > Secrets."
                ),
                "severity": "Medium",
                "prevention": "Validate workflow files with actionlint and document required secrets.",
            }

        return {
            "failure_type": "Pipeline Execution Error",
            "summary": f"The {workflow} workflow exited with a non-zero status code.",
            "root_cause": "An unhandled exception or command failure occurred during pipeline execution.",
            "error_explanation": (
                "The CI/CD runner terminated early because one of the build or verification steps failed."
            ),
            "affected_components": affected,
            "recommendation": (
                "Inspect the full GitHub Actions run logs for the first failing step "
                "and reproduce locally."
            ),
            "suggested_code_changes": "# Check the failing step command and environment variables.",
            "severity": "Medium",
            "prevention": "Add verbose logging on failure and run CI checks locally before pushing.",
        }
