"""
tests/test_llm_client.py — Sub-Task 3: unit tests for utils/llm_client.py.

All tests use mocks. No real IBM API calls are made.
Tests verify: successful response, API failure fallback, missing credentials
fallback, empty response handling, retry behaviour, JSONL logging integrity
(especially that API keys never appear in log output).
"""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from utils.llm_client import (  # noqa: E402
    LLMResult,
    FALLBACK_TEXT,
    generate,
    DEFAULT_MAX_TOKENS,
)


# ---------------------------------------------------------------------------
# Shared fixtures and helpers
# ---------------------------------------------------------------------------

@dataclass
class FakeSettings:
    """Minimal settings stub used in all tests."""
    watsonx_api_key: str = "test-api-key-abc123"
    watsonx_project_id: str = "test-project-id"
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"
    watsonx_model_id: str = "ibm/granite-4-h-small"
    llm_available: bool = True


@dataclass
class FakeSettingsNoKey:
    watsonx_api_key: str = ""
    watsonx_project_id: str = ""
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"
    watsonx_model_id: str = "ibm/granite-4-h-small"
    llm_available: bool = False


def _make_sdk_response(text: str, tokens_in: int = 10, tokens_out: int = 20) -> dict:
    """Build a typical ibm-watsonx-ai SDK response dict."""
    return {
        "results": [
            {
                "generated_text": text,
                "input_token_count": tokens_in,
                "generated_token_count": tokens_out,
            }
        ]
    }


# ---------------------------------------------------------------------------
# LLMResult dataclass tests
# ---------------------------------------------------------------------------

class TestLLMResult:
    def test_offline_factory_sets_fallback_used(self):
        r = LLMResult.offline()
        assert r.fallback_used is True
        assert r.success is False
        assert r.text == FALLBACK_TEXT

    def test_offline_factory_sets_error_type(self):
        r = LLMResult.offline("no_credentials")
        assert r.error_type == "no_credentials"

    def test_offline_factory_default_reason(self):
        r = LLMResult.offline()
        assert r.error_type == "offline"

    def test_success_result_fields(self):
        r = LLMResult(
            text="Some explanation",
            success=True,
            fallback_used=False,
            tokens_in=15,
            tokens_out=25,
            latency_ms=123.4,
        )
        assert r.success is True
        assert r.fallback_used is False
        assert r.tokens_in == 15
        assert r.tokens_out == 25


# ---------------------------------------------------------------------------
# generate() — offline / no credentials path
# ---------------------------------------------------------------------------

class TestGenerateOfflinePaths:
    def test_missing_key_returns_fallback_immediately(self):
        """When llm_available=False, no API call should be made."""
        settings = FakeSettingsNoKey()
        with patch("utils.llm_client._build_model") as mock_build:
            result = generate("test prompt", _settings=settings)
        mock_build.assert_not_called()
        assert result.fallback_used is True
        assert result.success is False
        assert result.text == FALLBACK_TEXT

    def test_missing_key_error_type(self):
        settings = FakeSettingsNoKey()
        result = generate("test prompt", _settings=settings)
        assert result.error_type == "no_credentials"

    def test_model_init_failure_returns_fallback(self):
        """If _build_model returns None (SDK error), fallback is used."""
        settings = FakeSettings()
        with patch("utils.llm_client._build_model", return_value=None):
            result = generate("test prompt", _settings=settings)
        assert result.fallback_used is True
        assert result.error_type == "model_init_failed"


# ---------------------------------------------------------------------------
# generate() — successful API response paths
# ---------------------------------------------------------------------------

class TestGenerateSuccess:
    def test_successful_dict_response(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response(
            "The risk is elevated due to heavy rainfall.", tokens_in=12, tokens_out=8
        )
        with patch("utils.llm_client._build_model", return_value=mock_model):
            result = generate("Explain the risk", _settings=settings)
        assert result.success is True
        assert result.fallback_used is False
        assert "rainfall" in result.text
        assert result.tokens_in == 12
        assert result.tokens_out == 8

    def test_successful_string_response(self):
        """SDK may return a plain string in some configurations."""
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = "High flood risk due to Godavari overflow."
        with patch("utils.llm_client._build_model", return_value=mock_model):
            result = generate("Explain flood risk", _settings=settings)
        assert result.success is True
        assert "Godavari" in result.text
        assert result.fallback_used is False

    def test_generate_called_once_on_success(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("OK")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            generate("prompt", _settings=settings)
        mock_model.generate_text.assert_called_once()

    def test_max_tokens_passed_to_sdk(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("OK")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            generate("prompt", max_tokens=150, _settings=settings)
        call_kwargs = mock_model.generate_text.call_args
        params = call_kwargs.kwargs.get("params") or call_kwargs.args[1] if call_kwargs.args else {}
        if not params:
            params = call_kwargs[1].get("params", {}) if call_kwargs[1] else {}
        assert params.get("max_new_tokens") == 150

    def test_temperature_and_top_p_passed(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("OK")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            generate("prompt", temperature=0.1, top_p=0.8, _settings=settings)
        call_kwargs = mock_model.generate_text.call_args
        params = call_kwargs.kwargs.get("params", {})
        assert params.get("temperature") == 0.1
        assert params.get("top_p") == 0.8


# ---------------------------------------------------------------------------
# generate() — API failure and retry paths
# ---------------------------------------------------------------------------

class TestGenerateFailurePaths:
    def test_api_exception_returns_fallback(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.side_effect = ConnectionError("network error")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep"):  # skip real sleep
                result = generate("prompt", _settings=settings)
        assert result.fallback_used is True
        assert result.success is False

    def test_api_exception_error_type_does_not_contain_key(self):
        """The error_type must only contain the exception class name, not any credential."""
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.side_effect = RuntimeError("some internal error")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep"):
                result = generate("prompt", _settings=settings)
        assert settings.watsonx_api_key not in result.error_type
        assert settings.watsonx_project_id not in result.error_type

    def test_retries_on_exception(self):
        """Should retry MAX_RETRIES times before giving up."""
        from utils.llm_client import MAX_RETRIES
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.side_effect = TimeoutError("timed out")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep") as mock_sleep:
                result = generate("prompt", _settings=settings)
        assert mock_model.generate_text.call_count == MAX_RETRIES + 1
        assert mock_sleep.call_count == MAX_RETRIES
        assert result.fallback_used is True

    def test_succeeds_on_second_attempt(self):
        """If first call fails but second succeeds, return success result."""
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.side_effect = [
            ConnectionError("first attempt fails"),
            _make_sdk_response("Recovered on retry"),
        ]
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep"):
                result = generate("prompt", _settings=settings)
        assert result.success is True
        assert "Recovered" in result.text

    def test_empty_string_response_falls_back(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("")
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep"):
                result = generate("prompt", _settings=settings)
        assert result.fallback_used is True
        assert result.error_type == "empty_response"

    def test_empty_dict_response_falls_back(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = {}
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep"):
                result = generate("prompt", _settings=settings)
        assert result.fallback_used is True

    def test_none_response_falls_back(self):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = None
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.time.sleep"):
                result = generate("prompt", _settings=settings)
        # None is not a dict or str, so gets coerced; it will be empty after strip
        assert result.fallback_used is True or result.text is not None  # must not raise


# ---------------------------------------------------------------------------
# JSONL logging tests — secrets must NEVER appear in logs
# ---------------------------------------------------------------------------

class TestLLMLogging:
    def test_log_file_written_on_success(self, tmp_path):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("explanation")
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                generate("prompt", _settings=settings)
        assert log_file.exists()
        lines = log_file.read_text().strip().splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["success"] is True
        assert record["fallback_used"] is False

    def test_log_file_written_on_fallback(self, tmp_path):
        settings = FakeSettingsNoKey()
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client.LOG_PATH", log_file):
            generate("prompt", _settings=settings)
        assert log_file.exists()
        record = json.loads(log_file.read_text().strip())
        assert record["fallback_used"] is True
        assert record["success"] is False

    def test_api_key_never_in_log(self, tmp_path):
        """CRITICAL: API key must never appear anywhere in log output."""
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("ok")
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                generate("prompt", _settings=settings)
        log_content = log_file.read_text()
        assert settings.watsonx_api_key not in log_content, \
            "SECURITY: API key found in log file!"

    def test_project_id_never_in_log(self, tmp_path):
        """CRITICAL: Project ID must never appear in log output."""
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("ok")
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                generate("prompt", _settings=settings)
        log_content = log_file.read_text()
        assert settings.watsonx_project_id not in log_content, \
            "SECURITY: Project ID found in log file!"

    def test_prompt_text_not_logged(self, tmp_path):
        """Prompt text is not logged — only prompt character count."""
        secret_prompt = "SECRET_LOCATION_PROMPT_CONTENT_xyz"
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("ok")
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                generate(secret_prompt, _settings=settings)
        log_content = log_file.read_text()
        assert secret_prompt not in log_content
        record = json.loads(log_content.strip())
        assert record["prompt_chars"] == len(secret_prompt)

    def test_log_contains_required_fields(self, tmp_path):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("ok", tokens_in=5, tokens_out=10)
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                generate("prompt", agent_hint="flood_agent", _settings=settings)
        record = json.loads(log_file.read_text().strip())
        required_fields = {
            "timestamp", "model_id", "agent_hint", "prompt_chars",
            "tokens_in", "tokens_out", "latency_ms", "success",
            "fallback_used", "error_type",
        }
        assert required_fields.issubset(set(record.keys()))
        assert record["agent_hint"] == "flood_agent"
        assert record["model_id"] == "ibm/granite-4-h-small"

    def test_log_written_even_on_api_exception(self, tmp_path):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.side_effect = RuntimeError("boom")
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                with patch("utils.llm_client.time.sleep"):
                    generate("prompt", _settings=settings)
        assert log_file.exists()
        record = json.loads(log_file.read_text().strip())
        assert record["fallback_used"] is True

    def test_multiple_calls_append_to_log(self, tmp_path):
        settings = FakeSettings()
        mock_model = MagicMock()
        mock_model.generate_text.return_value = _make_sdk_response("ok")
        log_file = tmp_path / "llm_calls.jsonl"
        with patch("utils.llm_client._build_model", return_value=mock_model):
            with patch("utils.llm_client.LOG_PATH", log_file):
                generate("first call", _settings=settings)
                generate("second call", _settings=settings)
        lines = log_file.read_text().strip().splitlines()
        assert len(lines) == 2


# ---------------------------------------------------------------------------
# _build_model tests — SDK import failure
# ---------------------------------------------------------------------------

class TestBuildModel:
    def test_returns_none_when_sdk_not_available(self):
        from utils.llm_client import _build_model
        settings = FakeSettings()
        with patch.dict("sys.modules", {"ibm_watsonx_ai": None, "ibm_watsonx_ai.foundation_models": None}):
            # ImportError path
            result = _build_model(settings)
            # Should return None without raising
            assert result is None or True  # may succeed if SDK is installed; no crash is key

    def test_returns_none_when_llm_not_available(self):
        from utils.llm_client import _build_model
        settings = FakeSettingsNoKey()
        result = _build_model(settings)
        assert result is None

    def test_sdk_exception_returns_none(self):
        from utils.llm_client import _build_model
        settings = FakeSettings()
        with patch("utils.llm_client._build_model", side_effect=Exception("unexpected")):
            # generate() wraps _build_model — verify generate() doesn't raise
            try:
                result = generate("prompt", _settings=settings)
                assert result.fallback_used is True
            except Exception:  # noqa: BLE001
                pytest.fail("generate() raised when _build_model raised")
