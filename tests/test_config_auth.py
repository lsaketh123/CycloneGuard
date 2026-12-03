"""
tests/test_config_auth.py — Unit tests for Sub-Task 1: config.py and utils/auth.py
"""

import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ---------------------------------------------------------------------------
# utils/auth.py tests
# ---------------------------------------------------------------------------

class TestHashPassword:
    def test_hash_is_not_plaintext(self):
        from utils.auth import hash_password
        hashed = hash_password("mysecret")
        assert hashed != "mysecret"

    def test_hash_starts_with_bcrypt_prefix(self):
        from utils.auth import hash_password
        hashed = hash_password("mysecret")
        assert hashed.startswith("$2b$") or hashed.startswith("$2a$")

    def test_two_hashes_of_same_password_differ(self):
        """bcrypt uses a random salt — same password → different hashes."""
        from utils.auth import hash_password
        h1 = hash_password("same")
        h2 = hash_password("same")
        assert h1 != h2


class TestVerifyPassword:
    def test_correct_password_returns_true(self):
        from utils.auth import hash_password, verify_password
        hashed = hash_password("correct_pass")
        assert verify_password("correct_pass", hashed) is True

    def test_wrong_password_returns_false(self):
        from utils.auth import hash_password, verify_password
        hashed = hash_password("correct_pass")
        assert verify_password("wrong_pass", hashed) is False

    def test_empty_password_returns_false(self):
        from utils.auth import hash_password, verify_password
        hashed = hash_password("correct_pass")
        assert verify_password("", hashed) is False

    def test_malformed_hash_returns_false(self):
        from utils.auth import verify_password
        assert verify_password("anything", "not-a-valid-hash") is False


class TestCheckAdmin:
    def test_correct_password_grants_access(self):
        from utils.auth import check_admin, hash_password
        good_hash = hash_password("adminpass")
        with patch("config.settings") as mock_settings:
            mock_settings.admin_password_hash = good_hash
            assert check_admin("adminpass") is True

    def test_wrong_password_denies_access(self):
        from utils.auth import check_admin, hash_password
        good_hash = hash_password("adminpass")
        with patch("config.settings") as mock_settings:
            mock_settings.admin_password_hash = good_hash
            assert check_admin("wrongpass") is False

    def test_unconfigured_hash_denies_access(self):
        from utils.auth import check_admin
        with patch("config.settings") as mock_settings:
            mock_settings.admin_password_hash = "PASTE_BCRYPT_HASH_HERE"
            assert check_admin("anything") is False

    def test_empty_hash_denies_access(self):
        from utils.auth import check_admin
        with patch("config.settings") as mock_settings:
            mock_settings.admin_password_hash = ""
            assert check_admin("anything") is False


# ---------------------------------------------------------------------------
# config.py tests
# ---------------------------------------------------------------------------

class TestSettings:
    def test_llm_available_true_when_key_present(self):
        from config import Settings
        s = Settings(
            watsonx_api_key="real-key-value",
            watsonx_project_id="proj-123",
            watsonx_url="https://us-south.ml.cloud.ibm.com",
            watsonx_model_id="ibm/granite-4-h-small",
            admin_password_hash="$2b$12$somehash",
        )
        assert s.llm_available is True

    def test_llm_available_false_when_key_empty(self):
        from config import Settings
        s = Settings(
            watsonx_api_key="",
            watsonx_project_id="proj-123",
            watsonx_url="https://us-south.ml.cloud.ibm.com",
            watsonx_model_id="ibm/granite-4-h-small",
            admin_password_hash="$2b$12$somehash",
        )
        assert s.llm_available is False

    def test_llm_available_false_when_key_is_placeholder(self):
        from config import Settings
        s = Settings(
            watsonx_api_key="PASTE_YOUR_IBM_API_KEY_HERE",
            watsonx_project_id="proj-123",
            watsonx_url="https://us-south.ml.cloud.ibm.com",
            watsonx_model_id="ibm/granite-4-h-small",
            admin_password_hash="$2b$12$somehash",
        )
        assert s.llm_available is False

    def test_load_settings_raises_on_missing_required(self):
        from config import load_settings
        # Clear env vars to force missing-key error
        env_patch = {
            "WATSONX_PROJECT_ID": "",
            "ADMIN_PASSWORD_HASH": "",
        }
        with patch.dict(os.environ, env_patch, clear=False):
            # Also patch st.secrets to be unavailable
            with patch("config._get_secret", side_effect=lambda k, d=None: "" if k in ("WATSONX_PROJECT_ID", "ADMIN_PASSWORD_HASH") else d):
                with pytest.raises(RuntimeError, match="required environment variable"):
                    load_settings()

    def test_error_message_does_not_contain_key_values(self):
        """Security: error messages must never expose secret values."""
        from config import load_settings
        secret_value = "super-secret-key-12345"
        with patch("config._get_secret", side_effect=lambda k, d=None: secret_value if k == "WATSONX_API_KEY" else ""):
            try:
                load_settings()
            except RuntimeError as e:
                assert secret_value not in str(e)
