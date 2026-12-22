"""Application configuration loaded from environment variables."""

import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Base configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-secret-key-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(BASE_DIR, 'cicd_monitor.db')}",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # OpenAI settings
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    # GitHub settings
    GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
    GITHUB_WEBHOOK_SECRET = os.environ.get("GITHUB_WEBHOOK_SECRET", "")
    GITHUB_API_BASE_URL = os.environ.get("GITHUB_API_BASE_URL", "https://api.github.com")

    # Behavior & limits
    MOCK_MODE = _as_bool(os.environ.get("MOCK_MODE"), default=False)
    LOG_MAX_CHARS = int(os.environ.get("LOG_MAX_CHARS", "12000"))
    REQUEST_TIMEOUT_SECONDS = int(os.environ.get("REQUEST_TIMEOUT_SECONDS", "20"))


class TestingConfig(Config):
    """Configuration for automated test suite."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    MOCK_MODE = True
    GITHUB_WEBHOOK_SECRET = "test-webhook-secret"
    OPENAI_API_KEY = ""
    GITHUB_TOKEN = ""
