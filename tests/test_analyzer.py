"""Unit tests for the AI Failure Analysis Engine."""

from unittest.mock import MagicMock, patch

from ai_engine.analyzer import FailureAnalyzer, sanitize_logs, truncate_logs


def test_sanitize_logs_redacts_secrets():
    raw = (
        "GITHUB_TOKEN=ghp_1234567890abcdefghijklmnopqrstuv\n"
        "OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz12345\n"
        "Authorization: Bearer my.secret.jwt.token\n"
        "git clone https://user:supersecretpass@github.com/org/repo.git\n"
    )
    cleaned = sanitize_logs(raw)
    assert "ghp_1234567890" not in cleaned
    assert "sk-proj-abcdefghijklmnopqrstuvwxyz" not in cleaned
    assert "my.secret.jwt.token" not in cleaned
    assert "supersecretpass" not in cleaned
    assert "[REDACTED" in cleaned


def test_truncate_logs_respects_max_chars():
    long_log = "A" * 5000 + "\nERROR: final failure line\n"
    truncated = truncate_logs(long_log, max_chars=2000)
    assert len(truncated) <= 2050
    assert "TRUNCATED" in truncated
    assert "final failure line" in truncated


def test_heuristic_analyzer_identifies_dependency_error():
    analyzer = FailureAnalyzer(mock_mode=True)
    result = analyzer.analyze(
        "Traceback (most recent call last):\nModuleNotFoundError: No module named 'flask_cors'",
        context={"repository_name": "org/app", "workflow_name": "CI"},
    )
    assert result["failure_type"] == "Dependency Error"
    assert "flask_cors" in result["root_cause"]
    assert result["severity"] == "High"


def test_heuristic_analyzer_identifies_pytest_failure():
    analyzer = FailureAnalyzer(mock_mode=True)
    result = analyzer.analyze(
        "== FAILURES ==\nFAILED tests/test_api.py::test_health - AssertionError: assert 500 == 200",
        context={"repository_name": "org/app", "workflow_name": "Tests"},
    )
    assert result["failure_type"] == "Test Failure"
    assert "tests/test_api.py" in result["affected_components"]


def test_llm_analyzer_parses_valid_json_and_handles_invalid_response():
    mock_message = MagicMock()
    mock_message.content = (
        '{"failure_type": "Syntax Error", "summary": "Bad syntax", '
        '"root_cause": "Missing colon", "recommendation": "Add colon", '
        '"severity": "High", "prevention": "Use pre-commit"}'
    )
    mock_choice = MagicMock()
    mock_choice.message = mock_message
    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]

    with patch("ai_engine.analyzer.OpenAI") as mock_openai:
        instance = mock_openai.return_value
        instance.chat.completions.create.return_value = mock_completion

        analyzer = FailureAnalyzer(api_key="sk-valid-test-key-1234567890", mock_mode=False)
        result = analyzer.analyze("SyntaxError: expected ':'")
        assert result["failure_type"] == "Syntax Error"
        assert result["root_cause"] == "Missing colon"

        # Now simulate invalid JSON from LLM -> should fall back gracefully
        mock_message.content = "not valid json at all"
        fallback = analyzer.analyze("flake8 error E501 line too long")
        assert fallback["failure_type"] == "Linting Error"
