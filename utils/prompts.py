"""
utils/prompts.py — Prompt templates and static offline fallback responses.

Two roles:
  1. PROMPT BUILDERS: construct LLM prompts for each agent.
     Callers must have already computed the operational result (risk level,
     priority score, etc.) before calling these — Granite receives context,
     not raw inputs to decide from.

  2. OFFLINE TEMPLATES: plain-text fallback explanations used when Granite
     is unavailable. One paragraph per risk level, covering what the level
     means and what residents should do.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Offline fallback explanations — Flood Agent
# ---------------------------------------------------------------------------
# These are displayed verbatim when the LLM is offline.
# They are deliberately cautious: they advise users to follow local authority
# instructions and direct them to mausam.imd.gov.in for official guidance.

FLOOD_OFFLINE_EXPLANATIONS: dict[str, str] = {
    "Low": (
        "Current readings indicate LOW flood risk for this location. "
        "Rainfall and river water levels are within normal ranges. "
        "No immediate action is required, but remain alert to official "
        "updates from your local disaster management authority and "
        "India Meteorological Department at mausam.imd.gov.in."
    ),
    "Moderate": (
        "Current readings indicate MODERATE flood risk for this location. "
        "Rainfall levels are elevated and/or river water levels are rising "
        "toward warning thresholds. Stay informed, avoid low-lying or "
        "riverbank areas, keep emergency contacts ready, and monitor "
        "official advisories at mausam.imd.gov.in. Follow all instructions "
        "from your local district disaster management authority."
    ),
    "High": (
        "Current readings indicate HIGH flood risk for this location. "
        "Rainfall is heavy and/or river water levels have crossed warning "
        "thresholds. Move away from riverbanks and low-lying areas. "
        "Keep emergency kit ready. Listen to local authority broadcasts. "
        "If advised to evacuate, do so immediately. "
        "Call 112 for emergencies. Check mausam.imd.gov.in for official "
        "cyclone and flood warnings."
    ),
    "Severe": (
        "Current readings indicate SEVERE flood risk for this location. "
        "Rainfall is extremely heavy and/or river water levels have exceeded "
        "danger thresholds. This is a life-threatening situation. "
        "EVACUATE immediately if instructed by local authorities. "
        "Move to higher ground or the nearest relief shelter. "
        "Do NOT attempt to cross flooded roads or streams. "
        "Call 112 (national emergency) or NDRF at 011-24363260. "
        "This AI assessment is for reference only — always follow official "
        "instructions from your District Disaster Management Authority and "
        "India Meteorological Department."
    ),
}


def get_flood_offline_explanation(risk_level: str) -> str:
    """Return the static fallback explanation for a given risk level."""
    return FLOOD_OFFLINE_EXPLANATIONS.get(
        risk_level,
        "Risk assessment complete. Please follow local authority instructions "
        "and check mausam.imd.gov.in for official advisories.",
    )


# ---------------------------------------------------------------------------
# LLM prompt builders — Flood Agent
# ---------------------------------------------------------------------------

def flood_explanation_prompt(
    location: str,
    risk_level: str,
    rainfall_mm: float,
    wind_speed_kmh: float,
    water_level_m: float,
    danger_level_m: float,
    warning_level_m: float,
    river_name: str,
    has_simulated_data: bool,
) -> str:
    """
    Build the prompt sent to Granite to explain a pre-computed flood risk level.

    The risk level is passed IN — Granite is told the result and asked to
    explain it in plain language. It is explicitly forbidden from changing it.
    """
    simulated_note = (
        "[NOTE: Water level data is SIMULATED for demonstration. "
        "Weather data is from Open-Meteo API.] " if has_simulated_data else ""
    )
    return (
        f"You are an emergency response assistant explaining a flood risk assessment "
        f"to residents of {location}, India. {simulated_note}\n\n"
        f"The deterministic risk assessment system has classified the current risk as: "
        f"**{risk_level.upper()}**.\n\n"
        f"Key measurements used (do NOT change the risk level):\n"
        f"- Location: {location}\n"
        f"- River: {river_name} — current level: {water_level_m:.1f} m "
        f"(warning: {warning_level_m:.1f} m, danger: {danger_level_m:.1f} m)\n"
        f"- 24-hour rainfall: {rainfall_mm:.1f} mm\n"
        f"- Wind speed: {wind_speed_kmh:.1f} km/h\n\n"
        f"Write 2–3 sentences in plain English explaining what {risk_level} risk means "
        f"for residents and what they should do right now. "
        f"End with: 'For official advisories, visit mausam.imd.gov.in or call 112.' "
        f"Do NOT invent phone numbers, shelter names, or official warnings. "
        f"Do NOT change the risk level from {risk_level}."
    )
