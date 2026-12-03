"""
agents/orchestrator.py — Multi-Agent Orchestrator for CycloneGuard.

Coordinates the three agents:
  1. FloodAgent  — assess flood risk for a location (always runs first)
  2. RescueAgent — submit/queue rescue requests (triggered by user action)
  3. EmergencyAgent — answer safety questions (triggered by chat)

DESIGN RULES:
- Orchestrator never makes risk decisions — it delegates to agents.
- FloodReport.risk_level is passed to RescueAgent so severity can influence priority.
- All agent calls are independent; failure in one must never block the others.
- Returns a plain SystemStatus dataclass — Streamlit pages import only this.
- No Streamlit imports here (testable as pure Python).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------


@dataclass
class SystemStatus:
    """
    Aggregated status returned by run_flood_assessment().

    flood_report  : FloodReport from flood_agent.run().
    agent_errors  : Any non-fatal errors encountered during orchestration.
    """
    flood_report: object = None   # agents.flood_agent.FloodReport
    agent_errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Flood Assessment (primary entry point)
# ---------------------------------------------------------------------------


def run_flood_assessment(location: str, _settings=None) -> SystemStatus:
    """
    Run the Flood Monitoring Agent for `location`.

    Returns SystemStatus. On agent failure, returns a degraded SystemStatus
    with an error note rather than raising.
    """
    from agents.flood_agent import run as flood_run  # noqa: PLC0415

    status = SystemStatus()
    try:
        kwargs = {}
        if _settings is not None:
            kwargs["_settings"] = _settings
        status.flood_report = flood_run(location, **kwargs)
    except Exception as exc:  # noqa: BLE001
        status.agent_errors.append(f"FloodAgent error: {exc}")
    return status


# ---------------------------------------------------------------------------
# Rescue Request Submission
# ---------------------------------------------------------------------------


def submit_rescue_request(
    form_data: dict,
    location: str = "",
    _settings=None,
) -> object:  # agents.rescue_agent.RequestResult
    """
    Submit a rescue request via the Rescue Coordination Agent.

    Optionally runs a quick flood assessment to get current risk_level so
    the rescue priority can reflect flood severity. If flood assessment
    fails, rescue submission still proceeds (risk_level=None).

    Returns RequestResult.
    """
    from agents.rescue_agent import submit_request  # noqa: PLC0415

    # Attempt to get risk_level from flood assessment (best-effort)
    risk_level: str | None = None
    if location:
        try:
            status = run_flood_assessment(location, _settings=_settings)
            if status.flood_report is not None:
                risk_level = status.flood_report.risk_level
        except Exception:  # noqa: BLE001
            pass  # risk_level stays None — submission continues

    kwargs = {"risk_level": risk_level}
    if _settings is not None:
        kwargs["_settings"] = _settings

    return submit_request(form_data, **kwargs)


# ---------------------------------------------------------------------------
# Emergency Chat
# ---------------------------------------------------------------------------


def answer_emergency_question(
    message: str,
    location: str = "",
    history: list | None = None,
    _settings=None,
) -> object:  # agents.emergency_agent.ChatResponse
    """
    Route a user question to the Emergency Assistance Agent.

    Passes the current risk_level (from a quick flood assessment) to the
    agent so high-risk situations get stronger evacuation guidance.
    If flood assessment fails, chat still works without risk context.

    Returns ChatResponse.
    """
    from agents.emergency_agent import chat  # noqa: PLC0415

    # Best-effort risk_level enrichment
    risk_level: str | None = None
    if location:
        try:
            status = run_flood_assessment(location, _settings=_settings)
            if status.flood_report is not None:
                risk_level = status.flood_report.risk_level
        except Exception:  # noqa: BLE001
            pass

    kwargs: dict = {
        "location": location,
        "risk_level": risk_level,
        "history": history or [],
    }
    if _settings is not None:
        kwargs["_settings"] = _settings

    return chat(message, **kwargs)


# ---------------------------------------------------------------------------
# Rescue Queue Retrieval
# ---------------------------------------------------------------------------


def get_rescue_queue() -> list[dict]:
    """Return the full rescue queue ordered by priority."""
    from agents.rescue_agent import get_queue  # noqa: PLC0415
    return get_queue()
