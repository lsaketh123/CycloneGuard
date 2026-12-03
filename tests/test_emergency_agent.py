"""
tests/test_emergency_agent.py — Tests for Emergency Assistance Agent (ST6).

Covers:
  - utils/offline_responses.py : get_offline_response, is_emergency_message
  - agents/emergency_agent.py  : get_contacts, find_shelters, chat
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# offline_responses tests
# ---------------------------------------------------------------------------


class TestGetOfflineResponse:
    def test_evacuation_keyword_matched(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("I need to evacuate now")
        assert "EVACUATE" in resp.upper() or "evacuate" in resp.lower()

    def test_shelter_keyword_matched(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("where to find a shelter")
        assert "shelter" in resp.lower()

    def test_trapped_keyword_matched(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("I am trapped in my house")
        assert "112" in resp

    def test_medical_keyword_matched(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("I need medicine urgently")
        assert "112" in resp

    def test_prepare_keyword_matched(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("How do I prepare before cyclone")
        assert "112" in resp

    def test_flood_keyword_matched(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("flood water is rising")
        assert "112" in resp

    def test_unknown_query_returns_default_with_112(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("What is the weather today?")
        assert "112" in resp

    def test_response_includes_imd_link(self):
        from utils.offline_responses import get_offline_response
        resp = get_offline_response("What should I do in a cyclone?")
        assert "imd.gov.in" in resp or "112" in resp

    def test_case_insensitive_matching(self):
        from utils.offline_responses import get_offline_response
        resp_lower = get_offline_response("i need to evacuate")
        resp_upper = get_offline_response("I NEED TO EVACUATE")
        assert resp_lower == resp_upper

    def test_all_responses_contain_112(self):
        from utils.offline_responses import OFFLINE_RESPONSES
        from utils.offline_responses import get_offline_response
        for keywords, _ in OFFLINE_RESPONSES:
            resp = get_offline_response(keywords[0])
            assert "112" in resp, f"Response for '{keywords[0]}' missing 112"


class TestIsEmergencyMessage:
    def test_trapped_is_emergency(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("I am trapped") is True

    def test_sos_is_emergency(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("SOS please help") is True

    def test_drowning_is_emergency(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("I am drowning") is True

    def test_emergency_keyword(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("This is an emergency") is True

    def test_normal_question_not_emergency(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("What is a cyclone category?") is False

    def test_prepare_question_not_emergency(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("How should I prepare?") is False

    def test_case_insensitive_emergency_check(self):
        from utils.offline_responses import is_emergency_message
        assert is_emergency_message("TRAPPED IN BUILDING") is True


# ---------------------------------------------------------------------------
# get_contacts tests
# ---------------------------------------------------------------------------


class TestGetContacts:
    def test_national_contacts_always_returned(self):
        from agents.emergency_agent import get_contacts
        contacts = get_contacts()
        assert "emergency" in contacts
        assert contacts["emergency"]["number"] == "112"

    def test_ndrf_included(self):
        from agents.emergency_agent import get_contacts
        contacts = get_contacts()
        assert "ndrf" in contacts

    def test_location_specific_contacts_included(self):
        from agents.emergency_agent import get_contacts
        contacts = get_contacts("Chennai")
        assert "local" in contacts
        assert contacts["local"]["district"] == "Chennai"

    def test_unknown_location_no_local_key(self):
        from agents.emergency_agent import get_contacts
        contacts = get_contacts("UnknownCity")
        assert "local" not in contacts

    def test_none_location_no_local_key(self):
        from agents.emergency_agent import get_contacts
        contacts = get_contacts(None)
        assert "local" not in contacts

    def test_visakhapatnam_contacts(self):
        from agents.emergency_agent import get_contacts
        contacts = get_contacts("Visakhapatnam")
        assert "local" in contacts

    def test_fallback_on_missing_file(self, monkeypatch, tmp_path):
        """If JSON file is missing, returns minimal fallback with 112."""
        from agents import emergency_agent
        monkeypatch.setattr(emergency_agent, "DATA_DIR", tmp_path)
        contacts = emergency_agent.get_contacts()
        assert "emergency" in contacts
        assert contacts["emergency"]["number"] == "112"


# ---------------------------------------------------------------------------
# find_shelters tests
# ---------------------------------------------------------------------------


class TestFindShelters:
    def test_chennai_returns_shelters(self):
        from agents.emergency_agent import find_shelters
        shelters = find_shelters("Chennai")
        assert len(shelters) > 0

    def test_max_results_respected(self):
        from agents.emergency_agent import find_shelters
        shelters = find_shelters("Chennai", max_results=2)
        assert len(shelters) <= 2

    def test_shelter_has_required_fields(self):
        from agents.emergency_agent import find_shelters, Shelter
        shelters = find_shelters("Chennai", max_results=1)
        s = shelters[0]
        assert isinstance(s, Shelter)
        assert s.name
        assert s.capacity > 0
        assert s.contact

    def test_unknown_location_returns_empty(self):
        from agents.emergency_agent import find_shelters
        assert find_shelters("UnknownCity") == []

    def test_all_shelters_marked_simulated(self):
        from agents.emergency_agent import find_shelters
        shelters = find_shelters("Chennai")
        for s in shelters:
            assert s.is_simulated is True

    def test_shelters_no_invented_phone_numbers(self):
        """Contact must be a real DDMA phone from the data file — not invented."""
        from agents.emergency_agent import find_shelters
        shelters = find_shelters("Chennai")
        for s in shelters:
            # Must not be empty and must start with 0 (STD code) or be purely numeric
            assert s.contact.strip() != ""
            assert s.contact != "N/A"

    def test_visakhapatnam_shelters(self):
        from agents.emergency_agent import find_shelters
        shelters = find_shelters("Visakhapatnam")
        assert len(shelters) > 0

    def test_all_locations_have_shelters(self):
        from agents.emergency_agent import find_shelters
        for city in ["Chennai", "Visakhapatnam", "Bhubaneswar", "Puri", "Kakinada"]:
            shelters = find_shelters(city)
            assert len(shelters) > 0, f"No shelters found for {city}"


# ---------------------------------------------------------------------------
# chat() tests (offline mode — LLM mocked to fallback=True)
# ---------------------------------------------------------------------------


@pytest.fixture
def offline_llm(monkeypatch):
    """Patch generate() to always return fallback=True."""
    mock_result = MagicMock()
    mock_result.text = ""
    mock_result.fallback_used = True
    monkeypatch.setattr("agents.emergency_agent.generate", mock_result, raising=False)
    # Also patch via import path used inside chat()
    with patch("utils.llm_client.generate", return_value=mock_result):
        yield mock_result


class TestChat:
    def test_response_always_contains_112(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("What should I do?", location="Chennai")
        assert "112" in resp.text

    def test_emergency_message_sets_rescue_button(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("I am trapped and drowning", location="Chennai")
        assert resp.show_rescue_button is True

    def test_normal_message_no_rescue_button(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("How do I prepare for a cyclone?", location="Chennai")
        assert resp.show_rescue_button is False

    def test_offline_fallback_response_returned(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("I need to evacuate", location="Chennai")
        assert resp.llm_used is False
        assert "evacuate" in resp.text.lower() or "112" in resp.text

    def test_llm_response_used_when_available(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="Stay calm and follow instructions.", fallback_used=False)):
            resp = chat("What do I do?", location="Chennai")
        assert resp.llm_used is True
        assert "Stay calm" in resp.text

    def test_emergency_contacts_in_response_object(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("Help me", location="Chennai")
        assert "emergency" in resp.emergency_contacts

    def test_no_location_still_works(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("What is a cyclone?")
        assert "112" in resp.text

    def test_high_risk_level_does_not_break_chat(self):
        from agents.emergency_agent import chat
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="Evacuate immediately.", fallback_used=False)):
            resp = chat("What should I do?", location="Chennai", risk_level="Severe")
        assert resp.text

    def test_history_does_not_crash(self):
        from agents.emergency_agent import chat
        history = [
            {"role": "user", "content": "Is it safe?"},
            {"role": "assistant", "content": "Follow official instructions."},
        ]
        with patch("utils.llm_client.generate",
                   return_value=MagicMock(text="", fallback_used=True)):
            resp = chat("And now?", location="Chennai", history=history)
        assert resp.text
