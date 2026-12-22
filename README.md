# AI-Powered CI/CD Monitoring and Debugging System

[![Live Demo on Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://ai-cicd-monitor-mphm6dyjmnf9mipiryxbg5.streamlit.app)

> **Live Interactive Demo:** https://ai-cicd-monitor-mphm6dyjmnf9mipiryxbg5.streamlit.app
> *(Pre-seeded with sample pipeline runs and AI failure reports—use the sidebar to simulate new builds and failures in real time.)*

A production-style DevOps observability platform built with **Python, Flask, SQLite, SQLAlchemy, GitHub Actions, Chart.js, Streamlit, and OpenAI**. It automatically monitors GitHub Actions pipelines, detects build/test failures, sanitizes logs, generates human-readable AI root-cause debugging reports, creates GitHub issues with duplicate prevention, and displays real-time analytics on a dark DevOps dashboard.

---

## Architecture Diagram

```mermaid
flowchart LR
    Dev[Developer Push / PR] --> GHA[GitHub Actions CI/CD]
    GHA -->|flake8 + pytest| Result{Pipeline Status}
    Result -->|Signed HMAC-SHA256 POST| Webhook[/POST /api/webhook/github/]
    Webhook --> Service[PipelineService]
    Service --> DB[(SQLite + SQLAlchemy)]
    Result -->|On Failure| Sanitizer[Log Sanitizer & Truncator]
    Sanitizer --> AI[AI Failure Analyzer - OpenAI / Mock]
    AI --> DB
    AI --> IssueCreator[GitHub Issue Creator]
    IssueCreator -->|REST API + Duplicate Check| GHRepo[GitHub Issues]
    IssueCreator --> DB
    DB --> Dashboard[Live Flask + Chart.js Dashboard]
```

---

## Features

- **Automated GitHub Actions Monitoring**: Captures workflow metadata, execution duration, commit SHA, branch, and sanitized failure logs via `.github/workflows/ci.yml` or native GitHub `workflow_run` webhooks.
- **AI Failure Analysis Engine (`ai_engine/analyzer.py`)**:
  - Redacts secrets, tokens, API keys, and credentials before sending logs to the LLM.
  - Truncates oversized logs while preserving stack traces and failure summaries.
  - Produces structured JSON reports: failure type, summary, root cause, error explanation, affected components, recommended fix, suggested code changes, severity, and prevention tips.
  - Includes deterministic heuristic fallback & **Mock Mode** when `OPENAI_API_KEY` is unavailable.
- **Automated GitHub Issue Creation (`github_integration/issue_creator.py`)**:
  - Creates formatted Markdown issues with labels (`ci-failure`, `ai-analysis`, `bug`).
  - Prevents duplicate issues for the same workflow `run_id`.
- **Live Dark DevOps Dashboard**:
  - Overview KPI cards (total runs, passed, failed, success rate, average duration).
  - 4 interactive Chart.js visualizations (status breakdown, daily trends, failure categories, build duration trends).
  - Searchable, filterable pipeline table with 12-second auto-refresh.
  - Detailed pipeline view with sanitized log viewer and manual "Run AI Analysis" trigger.

---

## Technology Stack

- **Backend**: Python 3.11+, Flask 3.1, SQLAlchemy, Gunicorn
- **Database**: SQLite
- **AI Integration**: OpenAI Python SDK (`gpt-4o-mini` default) + heuristic fallback
- **CI/CD & VCS**: GitHub Actions, GitHub REST API
- **Frontend**: HTML5, CSS3, JavaScript (ES6), Bootstrap 5, Bootstrap Icons, Chart.js
- **Testing & Linting**: `pytest`, `flake8`
- **Deployment**: Render / Railway ready

---

## Installation Instructions (Windows PowerShell)

```powershell
cd "c:\Users\Admin\Desktop\CI CD Pipeline\ai-cicd-monitor"

# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create your local environment file
Copy-Item .env.example .env
```

---

## Environment Variable Configuration

Edit `.env` with your values:

| Variable | Description | Default / Example |
|---|---|---|
| `SECRET_KEY` | Flask session secret | `change-me-to-a-strong-random-secret` |
| `DATABASE_URL` | SQLAlchemy database URI | `sqlite:///cicd_monitor.db` |
| `OPENAI_API_KEY` | OpenAI API key for live AI analysis | `sk-...` |
| `OPENAI_MODEL` | OpenAI model name | `gpt-4o-mini` |
| `GITHUB_TOKEN` | GitHub PAT with `repo` & `actions:read` scopes | `ghp_...` |
| `GITHUB_WEBHOOK_SECRET` | Shared HMAC-SHA256 secret for `/api/webhook/github` | `your-webhook-shared-secret` |
| `MOCK_MODE` | Set `true` to run without live OpenAI/GitHub APIs | `false` |
| `LOG_MAX_CHARS` | Max characters retained after log truncation | `12000` |

---

## How to Run Locally

```powershell
# Run in Mock Mode (no paid API keys required)
$env:MOCK_MODE="true"
$env:GITHUB_WEBHOOK_SECRET="local-dev-secret"
python app.py
```

Open your browser to: **http://127.0.0.1:5000**

---

## How to Test the Application

```powershell
# Run linter
flake8 . --max-line-length=120 --exclude=venv,.venv,__pycache__

# Run full pytest suite (uses mocked LLM and GitHub APIs)
pytest -v
```

---

## GitHub Actions & Webhook Setup

1. Push this repository to GitHub.
2. Deploy the Flask app to **Render** or **Railway** (e.g., start command: `gunicorn app:app`).
3. In your GitHub repository, navigate to **Settings > Secrets and variables > Actions** and add:
   - `MONITOR_WEBHOOK_URL`: `https://<your-deployed-app>/api/webhook/github`
   - `MONITOR_WEBHOOK_SECRET`: Must match `GITHUB_WEBHOOK_SECRET` in your Flask app.
4. (Optional) You can also configure a native GitHub Repository Webhook under **Settings > Webhooks** pointing to `/api/webhook/github` subscribed to **Workflow runs** (`workflow_run`).

---

## AI API Setup

1. Create an API key at [platform.openai.com](https://platform.openai.com/).
2. Set `OPENAI_API_KEY` in your `.env` or hosting provider's environment variables.
3. Set `MOCK_MODE=false`.
4. If the OpenAI API is unreachable or returns malformed JSON, `FailureAnalyzer` automatically falls back to its built-in rule-based analyzer so monitoring never stalls.

---

## Dashboard Screenshots

### Overview & Live Simulation Sidebar
![Dashboard Overview](static/images/dashboard-overview.png)

### Pipeline Trends & Failure Categories
![Analytics Charts](static/images/analytics-charts.png)

### Build Performance Trends
![Build Performance Trends](static/images/build-performance.png)

### Pipeline Execution History & AI Analysis Trigger
![Pipeline Executions](static/images/pipeline-executions.jpg)

---

## Example AI Debugging Report

```json
{
  "failure_type": "Dependency Error",
  "summary": "The CI pipeline failed because 'pydantic' could not be imported.",
  "root_cause": "Missing or unpinned dependency (pydantic) in requirements.txt.",
  "error_explanation": "Python raised ModuleNotFoundError because clean CI runners only install packages listed in requirements.txt.",
  "affected_components": "requirements.txt, app/schemas.py",
  "recommendation": "Add 'pydantic>=2.0.0' to requirements.txt and re-run the workflow.",
  "suggested_code_changes": "# requirements.txt\npydantic>=2.0.0",
  "severity": "High",
  "prevention": "Test dependency installation in a fresh virtual environment before pushing."
}
```

---

## Troubleshooting Guide

- **`401 Invalid or missing webhook signature`**: Ensure `GITHUB_WEBHOOK_SECRET` in Flask matches `MONITOR_WEBHOOK_SECRET` in GitHub Actions Secrets.
- **`401/403` from GitHub API when creating issues**: Verify `GITHUB_TOKEN` has `repo` scope (or `Issues: Read and write` for fine-grained PATs).
- **Dashboard shows empty charts**: Trigger a test webhook or run `pytest`—in a fresh SQLite database, charts populate as soon as the first pipeline event arrives.
- **Port 5000 already in use**: Set `$env:PORT=5050` before running `python app.py`.
