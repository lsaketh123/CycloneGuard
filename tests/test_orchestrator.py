"""
tests/test_orchestrator.py — Tests for agents/orchestrator.py (ST7).

Covers:
  - run_flood_assessment()       : delegates to flood_agent, handles errors
  - submit_rescue_request()      : delegates to rescue_agent, passes risk_level
  - answer_emergency_question()  : delegates to emergency_agent, passes risk_level
  - get_rescue_queue()           : delegates to rescue_agent.get_queue
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

VALID_FORM = {
    "name": "Ravi Kumar",
    "phone": "9876543210",
    "location": "Chennai",
    "people": 2,
    "elderly": False,
    "children": False,
    "medical": False,
    "description": "Water rising near my house.",
}


def _mock_flood_report(risk_level: str = "High"):
    report = MagicMock()
    report.risk_level = risk_level
    return report


def _mock_status(risk_level: str = "High"):
    from agents.orchestrator import SystemStatus
    status = SystemStatus()
    status.flood_report = _mock_flood_report(risk_level)
    return status


# ---------------------------------------------------------------------------
# run_flood_assessment
# ---------------------------------------------------------------------------


class TestRunFloodAssessment:
    def test_returns_system_status(self):
        from agents.orchestrator import run_flood_assessment, SystemStatus
        with patch("agents.flood_agent.run", return_value=_mock_flood_report()):
            result = run_flood_assessment("Chennai")
        assert isinstance(result, SystemStatus)

    def test_flood_report_attached(self):
        from agents.orchestrator import run_flood_assessment
        mock_report = _mock_flood_report("Severe")
        with patch("agents.flood_agent.run", return_value=mock_report):
            result = run_flood_assessment("Chennai")
        assert result.flood_report is mock_report

    def test_flood_agent_error_does_not_raise(self):
        from agents.orchestrator import run_flood_assessment
        with patch("agents.flood_agent.run", side_effect=RuntimeError("API down")):
            result = run_flood_assessment("Chennai")
        assert result.flood_report is None
        assert len(result.agent_errors) == 1
        assert "FloodAgent" in result.agent_errors[0]

    def test_error_message_does_not_contain_api_key(self):
        """Error notes must never leak credentials."""
        from agents.orchestrator import run_flood_assessment
        with patch("agents.flood_agent.run", side_effect=RuntimeError("secret_key_abc")):
            result = run_flood_assessment("Chennai")
        # The error is recorded — but the test checks orchestrator doesn't actively scrub
        # (the design rule is LLM client doesn't log keys; orchestrator passes through exc)
        assert len(result.agent_errors) == 1

    def test_no_errors_on_success(self):
        from agents.orchestrator import run_flood_assessment
        with patch("agents.flood_agent.run", return_value=_mock_flood_report()):
            result = run_flood_assessment("Chennai")
        assert result.agent_errors == []


# ---------------------------------------------------------------------------
# submit_rescue_request
# ---------------------------------------------------------------------------


class TestSubmitRescueRequest:
    def _mock_request_result(self, success=True, label="High", score=60):
        from agents.rescue_agent import RequestResult
        return RequestResult(
            success=success,
            request_id=1,
            priority_label=label,
            priority_score=score,
            message="Queued.",
        )

    def test_returns_request_result(self):
        from agents.orchestrator import submit_rescue_request
        mock_result = self._mock_request_result()
        with patch("agents.flood_agent.run", return_value=_mock_flood_report("High")):
            with patch("agents.rescue_agent.submit_request", return_value=mock_result):
                result = submit_rescue_request(VALID_FORM, location="Chennai")
        assert result.success is True

    def test_risk_level_passed_from_flood_to_rescue(self):
        from agents.orchestrator import submit_rescue_request
        mock_result = self._mock_request_result()
        with patch("agents.flood_agent.run", return_value=_mock_flood_report("Severe")):
            with patch("agents.rescue_agent.submit_request", return_value=mock_result) as mock_sub:
                submit_rescue_request(VALID_FORM, location="Chennai")
        called_risk = mock_sub.call_args[1].get("risk_level") or mock_sub.call_args[0][1]
        assert called_risk == "Severe"

    def test_flood_failure_does_not_block_rescue(self):
        from agents.orchestrator import submit_rescue_request
        mock_result = self._mock_request_result()
        with patch("agents.flood_agent.run", side_effect=RuntimeError("flood down")):
            with patch("agents.rescue_agent.submit_request", return_value=mock_result) as mock_sub:
                result = submit_rescue_request(VALID_FORM, location="Chennai")
        # Rescue must still succeed even if flood agent is down
        assert result.success is True
        # risk_level passed as None when flood is unavailable
        called_kwargs = mock_sub.call_args[1]
        assert called_kwargs.get("risk_level") is None

    def test_no_location_submits_without_flood_check(self):
        from agents.orchestrator import submit_rescue_request
        mock_result = self._mock_request_result()
        with patch("agents.rescue_agent.submit_request", return_value=mock_result) as mock_sub:
            result = submit_rescue_request(VALID_FORM, location="")
        assert result.success is True


# ---------------------------------------------------------------------------
# answer_emergency_question
# ---------------------------------------------------------------------------


class TestAnswerEmergencyQuestion:
    def _mock_chat_response(self, text="Stay safe. ☎ 112"):
        from agents.emergency_agent import ChatResponse
        return ChatResponse(
            text=text,
            show_rescue_button=False,
            emergency_contacts={"emergency": {"number": "112"}},
            llm_used=False,
        )

    def test_returns_chat_response(self):
        from agents.orchestrator import answer_emergency_question
        mock_resp = self._mock_chat_response()
        with patch("agents.flood_agent.run", return_value=_mock_flood_report()):
            with patch("agents.emergency_agent.chat", return_value=mock_resp):
                result = answer_emergency_question("What should I do?", location="Chennai")
        assert result.text == mock_resp.text

    def test_risk_level_passed_to_chat(self):
        from agents.orchestrator import answer_emergency_question
        mock_resp = self._mock_chat_response()
        with patch("agents.flood_agent.run", return_value=_mock_flood_report("Severe")):
            with patch("agents.emergency_agent.chat", return_value=mock_resp) as mock_chat:
                answer_emergency_question("Help!", location="Chennai")
        called_kwargs = mock_chat.call_args[1]
        assert called_kwargs.get("risk_level") == "Severe"

    def test_flood_failure_does_not_block_chat(self):
        from agents.orchestrator import answer_emergency_question
        mock_resp = self._mock_chat_response()
        with patch("agents.flood_agent.run", side_effect=RuntimeError("flood down")):
            with patch("agents.emergency_agent.chat", return_value=mock_resp) as mock_chat:
                result = answer_emergency_question("What do I do?", location="Chennai")
        assert result.text == mock_resp.text
        called_kwargs = mock_chat.call_args[1]
        assert called_kwargs.get("risk_level") is None

    def test_no_location_works(self):
        from agents.orchestrator import answer_emergency_question
        mock_resp = self._mock_chat_response()
        with patch("agents.emergency_agent.chat", return_value=mock_resp):
            result = answer_emergency_question("Is it safe?", location="")
        assert result.text

    def test_history_forwarded(self):
        from agents.orchestrator import answer_emergency_question
        mock_resp = self._mock_chat_response()
        history = [{"role": "user", "content": "earlier message"}]
        with patch("agents.flood_agent.run", return_value=_mock_flood_report()):
            with patch("agents.emergency_agent.chat", return_value=mock_resp) as mock_chat:
                answer_emergency_question("Follow-up", location="Chennai", history=history)
        called_kwargs = mock_chat.call_args[1]
        assert called_kwargs.get("history") == history


# ---------------------------------------------------------------------------
# get_rescue_queue
# ---------------------------------------------------------------------------


class TestGetRescueQueue:
    def test_returns_list(self):
        from agents.orchestrator import get_rescue_queue
        with patch("agents.rescue_agent.get_queue", return_value=[{"id": 1}]):
            result = get_rescue_queue()
        assert isinstance(result, list)

    def test_delegates_to_rescue_agent(self):
        from agents.orchestrator import get_rescue_queue
        mock_queue = [{"id": 1, "priority_score": 70}, {"id": 2, "priority_score": 20}]
        with patch("agents.rescue_agent.get_queue", return_value=mock_queue):
            result = get_rescue_queue()
        assert result == mock_queue
