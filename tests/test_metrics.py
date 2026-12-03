"""
tests/test_metrics.py — Tests for utils/metrics.py (ST10).

Covers:
  - load_metrics() with no log file
  - load_metrics() with real JSONL entries
  - success_rate, fallback_rate, avg_latency_ms
  - per_agent breakdown
  - recent_calls order (newest first)
  - malformed lines tolerated
"""
from __future__ import annotations

import json

import pytest


def _write_log(tmp_path, entries: list[dict]) -> object:
    """Write entries to a temp JSONL log and patch LOG_PATH."""
    log = tmp_path / "llm_calls.jsonl"
    with open(log, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    return log


@pytest.fixture
def patch_log(tmp_path, monkeypatch):
    """Return a helper that sets the log path and returns load_metrics."""
    import utils.metrics as m_module

    def _set(entries):
        log = _write_log(tmp_path, entries)
        monkeypatch.setattr(m_module, "LOG_PATH", log)
        return m_module.load_metrics

    return _set


# ---------------------------------------------------------------------------
# No log file
# ---------------------------------------------------------------------------

class TestNoLogFile:
    def test_missing_log_returns_empty(self, tmp_path, monkeypatch):
        import utils.metrics as m_module
        monkeypatch.setattr(m_module, "LOG_PATH", tmp_path / "nonexistent.jsonl")
        metrics = m_module.load_metrics()
        assert metrics.total_calls == 0
        assert metrics.log_path_exists is False

    def test_empty_log_zero_calls(self, tmp_path, monkeypatch):
        import utils.metrics as m_module
        log = tmp_path / "empty.jsonl"
        log.write_text("", encoding="utf-8")
        monkeypatch.setattr(m_module, "LOG_PATH", log)
        metrics = m_module.load_metrics()
        assert metrics.total_calls == 0
        assert metrics.log_path_exists is True


# ---------------------------------------------------------------------------
# Basic metrics computation
# ---------------------------------------------------------------------------

SAMPLE_ENTRIES = [
    {"timestamp": "2024-01-01T00:00:00+00:00", "agent_hint": "flood_agent",
     "fallback_used": False, "latency_ms": 200.0, "error_type": ""},
    {"timestamp": "2024-01-01T00:01:00+00:00", "agent_hint": "flood_agent",
     "fallback_used": True, "latency_ms": 10.0, "error_type": ""},
    {"timestamp": "2024-01-01T00:02:00+00:00", "agent_hint": "rescue_agent",
     "fallback_used": False, "latency_ms": 300.0, "error_type": ""},
    {"timestamp": "2024-01-01T00:03:00+00:00", "agent_hint": "emergency_agent",
     "fallback_used": True, "latency_ms": 5.0, "error_type": "no_credentials"},
]


class TestMetricsComputation:
    def test_total_calls_counted(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.total_calls == 4

    def test_successful_calls_counted(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.successful_calls == 2

    def test_fallback_calls_counted(self, patch_log):
        # entry 1: success, entry 2: fallback (no error_type), entry 3: success, entry 4: error
        # fallback_calls = 1 (entry 2 only — entry 4 has error_type so goes to error_calls)
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.fallback_calls == 1

    def test_success_rate_correct(self, patch_log):
        # 2 successful out of 4 total = 50%
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.success_rate == 50.0

    def test_fallback_rate_correct(self, patch_log):
        # 1 fallback out of 4 total = 25%
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.fallback_rate == 25.0

    def test_avg_latency_computed(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        expected = (200.0 + 10.0 + 300.0 + 5.0) / 4
        assert m.avg_latency_ms == round(expected, 1)

    def test_per_agent_breakdown_created(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert "flood_agent" in m.per_agent
        assert "rescue_agent" in m.per_agent
        assert "emergency_agent" in m.per_agent

    def test_per_agent_total_calls(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.per_agent["flood_agent"].total_calls == 2

    def test_per_agent_success_rate(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.per_agent["flood_agent"].success_rate == 50.0  # 1/2

    def test_per_agent_avg_latency(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.per_agent["flood_agent"].avg_latency_ms == 105.0  # (200+10)/2

    def test_error_calls_counted_via_error_type(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        # entry with error_type="no_credentials" is counted as error
        assert m.error_calls >= 1

    def test_log_path_exists_true(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert m.log_path_exists is True


# ---------------------------------------------------------------------------
# Recent calls
# ---------------------------------------------------------------------------

class TestRecentCalls:
    def test_recent_calls_returned(self, patch_log):
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        assert len(m.recent_calls) == 4

    def test_recent_calls_newest_first(self, patch_log):
        """Newest entry should come first (reversed order)."""
        load = patch_log(SAMPLE_ENTRIES)
        m = load()
        timestamps = [e["timestamp"] for e in m.recent_calls]
        # Should be in descending order
        assert timestamps == sorted(timestamps, reverse=True)

    def test_last_n_respected(self, patch_log):
        import utils.metrics as m_module
        import utils.metrics
        log_path = None

        entries = SAMPLE_ENTRIES * 10  # 40 entries
        load = patch_log(entries)
        m = m_module.load_metrics(last_n=5)
        assert len(m.recent_calls) <= 5


# ---------------------------------------------------------------------------
# Robustness
# ---------------------------------------------------------------------------

class TestRobustness:
    def test_malformed_line_tolerated(self, tmp_path, monkeypatch):
        import utils.metrics as m_module
        log = tmp_path / "bad.jsonl"
        log.write_text('{"valid": true, "fallback_used": true, "latency_ms": 10, "agent_hint": "x", "error_type": ""}\nNOT JSON\n', encoding="utf-8")
        monkeypatch.setattr(m_module, "LOG_PATH", log)
        m = m_module.load_metrics()
        assert m.total_calls == 1  # only valid line counted

    def test_zero_calls_success_rate_zero(self):
        from utils.metrics import SystemMetrics
        m = SystemMetrics()
        assert m.success_rate == 0.0

    def test_zero_calls_fallback_rate_zero(self):
        from utils.metrics import SystemMetrics
        m = SystemMetrics()
        assert m.fallback_rate == 0.0

    def test_zero_calls_avg_latency_zero(self):
        from utils.metrics import SystemMetrics
        m = SystemMetrics()
        assert m.avg_latency_ms == 0.0

    def test_agent_metrics_zero_division_safe(self):
        from utils.metrics import AgentMetrics
        am = AgentMetrics(agent="test")
        assert am.success_rate == 0.0
        assert am.fallback_rate == 0.0
        assert am.avg_latency_ms == 0.0

    def test_empty_agent_hint_uses_unknown(self, patch_log):
        """Empty agent_hint should map to 'unknown' not empty string."""
        entries = [{"agent_hint": "", "fallback_used": True, "latency_ms": 10, "error_type": ""}]
        load = patch_log(entries)
        m = load()
        assert "unknown" in m.per_agent
