"""
config.py — CycloneGuard centralised settings loader.

Loads credentials from Streamlit secrets first (for Streamlit Cloud),
then falls back to environment variables / .env file (for local dev).
Never logs or displays secret values.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

# Load .env for local development (no-op on Streamlit Cloud)
load_dotenv()


def _get_secret(key: str, default: str | None = None) -> str | None:
    """
    Try st.secrets first (Streamlit Cloud), then os.environ.
    Returns default if neither is set.
    Never raises; callers decide whether a missing value is fatal.
    """
    # Attempt Streamlit secrets (only available when running under Streamlit)
    try:
        import streamlit as st  # noqa: PLC0415
        value = st.secrets.get(key)
        if value:
            return str(value)
    except Exception:  # noqa: BLE001
        pass

    return os.environ.get(key, default)


@dataclass
class Settings:
    """Validated application settings. Raise on missing required keys."""

    watsonx_api_key: str
    watsonx_project_id: str
    watsonx_url: str
    watsonx_model_id: str
    admin_password_hash: str

    # Derived / convenience
    llm_available: bool = field(init=False)

    def __post_init__(self) -> None:
        self.llm_available = bool(
            self.watsonx_api_key
            and self.watsonx_api_key not in {"", "PASTE_YOUR_IBM_API_KEY_HERE"}
        )


def load_settings() -> Settings:
    """
    Load and validate settings.  Raises RuntimeError with a safe message
    (no key values) if a required variable is absent.
    """
    missing: list[str] = []

    def require(key: str) -> str:
        value = _get_secret(key)
        if not value:
            missing.append(key)
            return ""
        return value

    api_key = _get_secret("WATSONX_API_KEY", "")
    project_id = require("WATSONX_PROJECT_ID")
    url = _get_secret("WATSONX_URL", "https://us-south.ml.cloud.ibm.com") or ""
    model_id = _get_secret("WATSONX_MODEL_ID", "ibm/granite-4-h-small") or ""
    admin_hash = require("ADMIN_PASSWORD_HASH")

    if missing:
        raise RuntimeError(
            f"CycloneGuard: required environment variable(s) not set: "
            f"{', '.join(missing)}. "
            f"Copy .env.example to .env and fill in the values."
        )

    return Settings(
        watsonx_api_key=api_key or "",
        watsonx_project_id=project_id,
        watsonx_url=url,
        watsonx_model_id=model_id,
        admin_password_hash=admin_hash,
    )


# Module-level singleton — imported by all agents and utils.
# Wrapped in try/except so that individual module imports don't crash
# during pytest collection when .env is absent.
try:
    settings = load_settings()
except RuntimeError as _cfg_err:
    import warnings
    warnings.warn(str(_cfg_err), stacklevel=1)
    # Provide a safe stub so imports don't fail during testing
    settings = Settings(  # type: ignore[call-arg]
        watsonx_api_key="",
        watsonx_project_id="test-project",
        watsonx_url="https://us-south.ml.cloud.ibm.com",
        watsonx_model_id="ibm/granite-4-h-small",
        admin_password_hash="",
    )
