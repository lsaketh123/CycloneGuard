"""
utils/llm_client.py — Reusable IBM watsonx.ai Granite client.

Design rules (enforced throughout):
- Granite is EXPLANATORY ONLY. Never call it to classify risk, score rescue
  priority, find shelters, or make any operational decision.
- If the API is unavailable for any reason, return an LLMResult with
  fallback_used=True. Never raise to the caller.
- API keys and project IDs are NEVER logged or included in any error message.
- All calls are logged to logs/llm_calls.jsonl for the performance dashboard.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

FALLBACK_TEXT = "[AI explanation unavailable — operating in offline mode]"
MAX_RETRIES = 2
REQUEST_TIMEOUT_S = 30
BASE_BACKOFF_S = 1.0        # first retry waits 1 s, second waits 2 s
LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "llm_calls.jsonl"

# Default generation parameters — callers may override max_tokens only.
DEFAULT_MAX_TOKENS = 300
DEFAULT_TEMPERATURE = 0.3   # low temperature for factual explanations
DEFAULT_TOP_P = 0.9


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class LLMResult:
    """
    Return value from generate().

    Attributes:
        text:          Generated text, or fallback message if unavailable.
        success:       True if the IBM API returned a valid response.
        fallback_used: True whenever text is the offline fallback.
        tokens_in:     Prompt token count (0 if unknown / fallback).
        tokens_out:    Generated token count (0 if unknown / fallback).
        latency_ms:    Round-trip latency in milliseconds (0 if fallback).
        error_type:    Short error category string, empty on success.
    """

    text: str
    success: bool
    fallback_used: bool
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: float = 0.0
    error_type: str = ""

    @classmethod
    def offline(cls, reason: str = "") -> "LLMResult":
        """Return a safe offline fallback result."""
        return cls(
            text=FALLBACK_TEXT,
            success=False,
            fallback_used=True,
            error_type=reason or "offline",
        )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _log_call(
    *,
    prompt_chars: int,
    result: LLMResult,
    model_id: str,
    agent_hint: str,
) -> None:
    """
    Append one JSONL record to logs/llm_calls.jsonl.
    API keys and project IDs are NEVER written to the log.
    """
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "model_id": model_id,
        "agent_hint": agent_hint,
        "prompt_chars": prompt_chars,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "latency_ms": round(result.latency_ms, 1),
        "success": result.success,
        "fallback_used": result.fallback_used,
        "error_type": result.error_type,
    }
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError as exc:
        logger.warning("Could not write LLM call log: %s", exc)


def _build_model(settings) -> Optional[object]:  # noqa: ANN001
    """
    Instantiate ibm_watsonx_ai ModelInference.
    Returns None (triggering offline mode) if the SDK is not installed or
    credentials are absent/placeholder.
    """
    if not settings.llm_available:
        return None

    try:
        from ibm_watsonx_ai import Credentials  # noqa: PLC0415
        from ibm_watsonx_ai.foundation_models import ModelInference  # noqa: PLC0415

        credentials = Credentials(
            url=settings.watsonx_url,
            api_key=settings.watsonx_api_key,
        )
        return ModelInference(
            model_id=settings.watsonx_model_id,
            credentials=credentials,
            project_id=settings.watsonx_project_id,
        )
    except ImportError:
        logger.warning("ibm-watsonx-ai package not installed; running in offline mode.")
        return None
    except Exception as exc:  # noqa: BLE001
        # Log only the exception type — never the credentials
        logger.warning("Could not initialise watsonx.ai client (%s); offline mode.", type(exc).__name__)
        return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate(
    prompt: str,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
    top_p: float = DEFAULT_TOP_P,
    agent_hint: str = "",
    _settings=None,  # injected in tests to avoid importing config at module level
) -> LLMResult:
    """
    Generate a plain-language explanation using IBM Granite.

    This function is EXPLANATION-ONLY. Callers must have already
    made their operational decision (risk level, priority score, etc.)
    before calling this. Granite's response is never used to drive logic.

    Args:
        prompt:      Instruction + context for the model.
        max_tokens:  Maximum tokens to generate (default 300).
        temperature: Sampling temperature (default 0.3 for factual text).
        top_p:       Nucleus sampling parameter.
        agent_hint:  Short label identifying the calling agent (for logs).
        _settings:   Override settings object (used in unit tests only).

    Returns:
        LLMResult with text, success, fallback_used, and telemetry fields.
        NEVER raises.
    """
    if _settings is None:
        from config import settings as _cfg_settings  # noqa: PLC0415
        _settings = _cfg_settings

    # Fast path: no key configured → skip API entirely
    if not _settings.llm_available:
        result = LLMResult.offline("no_credentials")
        _log_call(
            prompt_chars=len(prompt),
            result=result,
            model_id=_settings.watsonx_model_id,
            agent_hint=agent_hint,
        )
        return result

    try:
        model = _build_model(_settings)
    except Exception:  # noqa: BLE001
        model = None

    if model is None:
        result = LLMResult.offline("model_init_failed")
        _log_call(
            prompt_chars=len(prompt),
            result=result,
            model_id=_settings.watsonx_model_id,
            agent_hint=agent_hint,
        )
        return result

    # Retry loop
    last_error_type = ""
    for attempt in range(MAX_RETRIES + 1):
        t0 = time.monotonic()
        try:
            response = model.generate_text(
                prompt=prompt,
                params={
                    "max_new_tokens": max_tokens,
                    "temperature": temperature,
                    "top_p": top_p,
                    "decoding_method": "sample",
                },
            )

            latency_ms = (time.monotonic() - t0) * 1000

            # Normalise response — SDK may return str or dict
            if isinstance(response, str):
                generated_text = response.strip()
                tokens_in, tokens_out = 0, 0
            elif isinstance(response, dict):
                # Typical SDK response shape:
                # {"results": [{"generated_text": "...", "input_token_count": N, ...}]}
                results = response.get("results", [{}])
                first = results[0] if results else {}
                generated_text = first.get("generated_text", "").strip()
                tokens_in = first.get("input_token_count", 0)
                tokens_out = first.get("generated_token_count", 0)
            else:
                generated_text = str(response).strip()
                tokens_in, tokens_out = 0, 0

            if not generated_text:
                # Empty response — treat as failure, retry if attempts remain
                last_error_type = "empty_response"
                if attempt < MAX_RETRIES:
                    time.sleep(BASE_BACKOFF_S * (2 ** attempt))
                    continue
                result = LLMResult.offline("empty_response")
            else:
                result = LLMResult(
                    text=generated_text,
                    success=True,
                    fallback_used=False,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    latency_ms=latency_ms,
                )

            _log_call(
                prompt_chars=len(prompt),
                result=result,
                model_id=_settings.watsonx_model_id,
                agent_hint=agent_hint,
            )
            return result

        except Exception as exc:  # noqa: BLE001
            latency_ms = (time.monotonic() - t0) * 1000
            # Classify the error without exposing credentials
            last_error_type = type(exc).__name__
            if attempt < MAX_RETRIES:
                wait = BASE_BACKOFF_S * (2 ** attempt)
                logger.warning(
                    "watsonx.ai call failed (%s), retrying in %.1fs (attempt %d/%d).",
                    last_error_type, wait, attempt + 1, MAX_RETRIES,
                )
                time.sleep(wait)
            else:
                logger.warning(
                    "watsonx.ai call failed after %d attempts (%s); using offline fallback.",
                    MAX_RETRIES + 1, last_error_type,
                )

    result = LLMResult.offline(last_error_type or "unknown")
    _log_call(
        prompt_chars=len(prompt),
        result=result,
        model_id=_settings.watsonx_model_id,
        agent_hint=agent_hint,
    )
    return result
