"""
agents/emergency_agent.py — Emergency Assistance Agent.

DESIGN RULES:
- Shelter finding is pure Python (CSV + geopy) — works fully offline.
- Emergency contacts are always prepended to responses.
- Granite is optional — offline_responses.py handles LLM unavailability.
- Never invent shelter names, capacities, phone numbers, or official advisories.
- If the user message contains emergency keywords, set show_rescue_button=True.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


@dataclass
class Shelter:
    name: str
    location: str
    latitude: float
    longitude: float
    capacity: int
    available_capacity: int
    contact: str
    address: str
    distance_km: float = 0.0
    is_simulated: bool = True


@dataclass
class ChatResponse:
    text: str
    show_rescue_button: bool = False
    emergency_contacts: dict = field(default_factory=dict)
    llm_used: bool = False


def get_contacts(location: str | None = None) -> dict:
    """Load emergency contacts from JSON. Returns national contacts + location-specific if found."""
    try:
        with open(DATA_DIR / "emergency_contacts.json", encoding="utf-8") as f:
            data = json.load(f)
        result = dict(data.get("national", {}))
        if location and location in data.get("locations", {}):
            result["local"] = data["locations"][location]
        return result
    except Exception:  # noqa: BLE001
        return {"emergency": {"number": "112", "description": "National Emergency"}}


def find_shelters(location: str, max_results: int = 3) -> list[Shelter]:
    """
    Find nearest shelters for a location from the CSV dataset.
    Uses geopy for distance if available; falls back to CSV-order otherwise.
    Never invents data — only returns registered shelters from data/shelters.csv.
    """
    try:
        df = pd.read_csv(DATA_DIR / "shelters.csv")
        loc_df = df[df["location"].str.strip() == location.strip()]
        if loc_df.empty:
            return []

        shelters = []
        for _, row in loc_df.iterrows():
            shelters.append(Shelter(
                name=str(row["name"]),
                location=str(row["location"]),
                latitude=float(row["latitude"]),
                longitude=float(row["longitude"]),
                capacity=int(row["capacity"]),
                available_capacity=int(row["available_capacity"]),
                contact=str(row["contact"]),
                address=str(row["address"]),
                is_simulated=str(row.get("is_simulated", "true")).lower() == "true",
            ))

        # Try distance calculation using geopy
        try:
            from geopy.distance import geodesic  # noqa: PLC0415
            from agents.flood_agent import LOCATION_COORDS  # noqa: PLC0415
            coords = LOCATION_COORDS.get(location)
            if coords:
                for s in shelters:
                    s.distance_km = round(geodesic(coords, (s.latitude, s.longitude)).km, 2)
                shelters.sort(key=lambda s: s.distance_km)
        except Exception:  # noqa: BLE001
            pass

        return shelters[:max_results]
    except Exception:  # noqa: BLE001
        return []


def _build_system_prompt(location: str, risk_level: str | None, contacts: dict) -> str:
    risk_note = ""
    if risk_level in {"High", "Severe"}:
        risk_note = (
            f"IMPORTANT: The current flood risk for {location} is {risk_level.upper()}. "
            f"Prioritise evacuation guidance. "
        )
    return (
        f"You are a cyclone and flood emergency response assistant for {location}, India. "
        f"{risk_note}"
        f"Always call 112 for immediate life-threatening emergencies. "
        f"Never invent phone numbers, shelter addresses, or official advisories. "
        f"Always tell users to follow instructions from local disaster management authorities. "
        f"Keep answers concise, practical, and calm."
    )


def chat(
    message: str,
    location: str = "",
    risk_level: str | None = None,
    history: list | None = None,
    _settings=None,
) -> ChatResponse:
    """
    Generate a response to a cyclone/flood safety question.
    Returns ChatResponse with text, show_rescue_button, contacts, llm_used.
    """
    from utils.llm_client import generate  # noqa: PLC0415
    from utils.offline_responses import get_offline_response, is_emergency_message  # noqa: PLC0415

    contacts = get_contacts(location or None)
    contact_note = f"☎ Emergency: 112 | NDRF: {contacts.get('ndrf', {}).get('number', '011-24363260')}"

    show_rescue = is_emergency_message(message)

    # Build prompt with history
    history = history or []
    history_text = ""
    for turn in history[-6:]:  # last 3 exchanges
        role = turn.get("role", "user")
        content = turn.get("content", "")
        history_text += f"{role.capitalize()}: {content}\n"

    system = _build_system_prompt(location, risk_level, contacts)
    prompt = (
        f"{system}\n\n"
        f"{history_text}"
        f"User: {message}\n"
        f"Assistant:"
    )

    kwargs: dict = {"agent_hint": "emergency_agent", "max_tokens": 300}
    if _settings is not None:
        kwargs["_settings"] = _settings

    result = generate(prompt, **kwargs)

    if result.fallback_used:
        response_text = get_offline_response(message)
        llm_used = False
    else:
        response_text = result.text
        llm_used = True

    # Prepend emergency contact
    full_text = f"{contact_note}\n\n{response_text}"

    return ChatResponse(
        text=full_text,
        show_rescue_button=show_rescue,
        emergency_contacts=contacts,
        llm_used=llm_used,
    )
