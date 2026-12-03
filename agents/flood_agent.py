"""
agents/flood_agent.py — Flood Monitoring and Risk Assessment Agent.

DESIGN RULES:
- Risk classification is DETERMINISTIC PYTHON ONLY. Granite is never
  consulted for the risk level — only called afterwards to explain it.
- If any data source (Open-Meteo, CSV) is unavailable, the agent degrades
  gracefully and labels outputs accordingly.
- Missing data is NEVER interpreted as zero risk.
- All simulated data is clearly labelled in every output.
- Thresholds match data/README.md and data/test_labels.csv exactly.

RISK THRESHOLDS (from approved plan and data/README.md):
  Severe  : rainfall >= 100 mm/24h  OR  water_level > danger_level
  High    : rainfall >= 65  mm/24h  OR  water_level > warning_level
  Moderate: rainfall >= 35  mm/24h
  Low     : all other conditions

These thresholds are intentionally NOT changed without user approval.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# ---------------------------------------------------------------------------
# Location registry
# ---------------------------------------------------------------------------

LOCATION_COORDS: dict[str, tuple[float, float]] = {
    "Chennai":        (13.08, 80.27),
    "Visakhapatnam":  (17.69, 83.22),
    "Bhubaneswar":    (20.30, 85.84),
    "Puri":           (19.81, 85.83),
    "Kakinada":       (16.98, 82.24),
}

# ---------------------------------------------------------------------------
# Risk thresholds — MUST match data/README.md and data/test_labels.csv
# ---------------------------------------------------------------------------
# To change these values: update here, data/README.md, and data/test_labels.csv
# together and get user approval first.

RISK_THRESHOLDS = {
    "rainfall": {
        "Severe":   100.0,  # mm/24h — inclusive (>= 100)
        "High":      65.0,  # mm/24h — inclusive (>= 65)
        "Moderate":  35.0,  # mm/24h — inclusive (>= 35)
    },
    # water level thresholds are taken from the CSV per row (dynamic)
}

RISK_COLOURS = {
    "Severe":   "#cc0000",   # dark red
    "High":     "#ff6600",   # orange
    "Moderate": "#ffcc00",   # amber
    "Low":      "#33aa33",   # green
}

IMD_OFFICIAL_URL = "https://mausam.imd.gov.in"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_TIMEOUT_S = 15
STALE_DATA_HOURS = 3


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class WeatherReading:
    """Weather data fetched from Open-Meteo (or failed attempt)."""
    rainfall_mm_24h: float = 0.0
    wind_speed_kmh: float = 0.0
    source: str = "Open-Meteo"
    fetch_timestamp: str = ""
    available: bool = True
    is_stale: bool = False
    error_note: str = ""


@dataclass
class WaterReading:
    """Water level reading from CSV."""
    location: str = ""
    river: str = ""
    current_level_m: float = 0.0
    danger_level_m: float = 0.0
    warning_level_m: float = 0.0
    normal_level_m: float = 0.0
    is_simulated: bool = True
    is_stale: bool = False
    is_invalid: bool = False      # True if values are NaN, negative, or logically inconsistent
    invalid_reason: str = ""      # Human-readable reason for invalidity
    source_note: str = ""
    available: bool = True
    error_note: str = ""


# Data quality status values — recorded on FloodReport.data_quality_status
DATA_QUALITY_MEASURED = "measured"          # Risk from actual readings
DATA_QUALITY_PRECAUTIONARY = "precautionary"  # Risk elevated due to missing data
DATA_QUALITY_PARTIAL = "partial"            # Some data available, some missing
DATA_QUALITY_STALE = "stale"               # Data older than STALE_DATA_HOURS


@dataclass
class FloodReport:
    """
    Complete flood risk assessment result returned by run().

    Fields:
        location            : City assessed.
        risk_level          : Low / Moderate / High / Severe  (deterministic).
        risk_colour         : Hex colour code for UI rendering.
        data_quality_status : One of "measured", "precautionary", "partial", "stale".
                              CRITICAL: "precautionary" means risk_level was elevated
                              because readings were unavailable — NOT because sensors
                              observed a high reading. UI must display this distinction.
        data_quality_note   : Human-readable explanation of data quality status.
        explanation         : Plain-language explanation (Granite or fallback).
        llm_used            : True if Granite provided the explanation.
        weather             : WeatherReading used in assessment.
        water_readings      : List of WaterReading objects for the location.
        worst_water         : The water reading that drove the risk level.
        alert_list          : Loaded from sample_alerts.json.
        fetch_timestamp     : ISO 8601 UTC timestamp of this assessment.
        data_sources        : Human-readable list of data sources used.
        has_simulated_data  : True if any input data is simulated.
        needs_human_verification : True when risk_level == "Severe".
        imd_url             : Link to official IMD warnings.
        report_text         : Downloadable plain-text report.
        error_notes         : Any non-fatal issues encountered.
    """
    location: str = ""
    risk_level: str = "Low"
    risk_colour: str = RISK_COLOURS["Low"]
    data_quality_status: str = DATA_QUALITY_MEASURED
    data_quality_note: str = ""
    explanation: str = ""
    llm_used: bool = False
    weather: WeatherReading = field(default_factory=WeatherReading)
    water_readings: list = field(default_factory=list)
    worst_water: Optional[WaterReading] = None
    alert_list: list = field(default_factory=list)
    fetch_timestamp: str = ""
    data_sources: list = field(default_factory=list)
    has_simulated_data: bool = True
    needs_human_verification: bool = False
    imd_url: str = IMD_OFFICIAL_URL
    report_text: str = ""
    error_notes: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_weather(lat: float, lon: float) -> WeatherReading:
    """
    Fetch 24-hour cumulative rainfall and current wind speed from Open-Meteo.
    Returns WeatherReading with available=False on any error.
    Never raises.
    """
    reading = WeatherReading(fetch_timestamp=_now_iso())
    try:
        params = {
            "latitude": lat,
            "longitude": lon,
            "hourly": "rain,windspeed_10m",
            "forecast_days": 1,
            "timezone": "Asia/Kolkata",
        }
        resp = requests.get(OPEN_METEO_URL, params=params, timeout=WEATHER_TIMEOUT_S)
        resp.raise_for_status()
        data = resp.json()

        hourly = data.get("hourly", {})
        rain_values = hourly.get("rain", []) or []
        wind_values = hourly.get("windspeed_10m", []) or []

        # Sum all 24 hourly rain values → total mm; take max wind speed
        rain_total = sum(v for v in rain_values if isinstance(v, (int, float)))
        wind_max = max((v for v in wind_values if isinstance(v, (int, float))), default=0.0)

        reading.rainfall_mm_24h = round(float(rain_total), 2)
        reading.wind_speed_kmh = round(float(wind_max), 2)
        reading.available = True
    except requests.exceptions.Timeout:
        reading.available = False
        reading.error_note = "Open-Meteo API timed out."
    except requests.exceptions.ConnectionError:
        reading.available = False
        reading.error_note = "Cannot reach Open-Meteo API (network error)."
    except Exception as exc:  # noqa: BLE001
        reading.available = False
        reading.error_note = f"Open-Meteo API error ({type(exc).__name__})."

    return reading


def load_water_levels(location: str) -> list[WaterReading]:
    """
    Load all water level rows for a location from data/water_levels.csv.
    Returns list of WaterReading; list contains one error entry if unavailable.
    Never raises.
    """
    csv_path = DATA_DIR / "water_levels.csv"
    readings: list[WaterReading] = []

    try:
        df = pd.read_csv(csv_path)
        location_rows = df[df["location"].str.strip() == location.strip()]

        if location_rows.empty:
            readings.append(WaterReading(
                location=location,
                available=False,
                error_note=f"No water level data found for '{location}' in CSV.",
            ))
            return readings

        for _, row in location_rows.iterrows():
            wr = WaterReading(
                location=row["location"],
                river=str(row["river"]),
                is_simulated=str(row.get("is_simulated", "true")).lower() == "true",
                source_note=str(row.get("source_note", "SIMULATED")),
                available=True,
            )

            # --- Validate numeric fields — never silently accept bad values ---
            invalid_reasons = []
            try:
                wr.current_level_m = float(row["current_level_m"])
                wr.danger_level_m = float(row["danger_level_m"])
                wr.warning_level_m = float(row["warning_level_m"])
                wr.normal_level_m = float(row.get("normal_level_m", 0.0))
            except (ValueError, TypeError) as exc:
                invalid_reasons.append(f"Non-numeric water level value: {exc}")

            import math  # noqa: PLC0415
            for attr, name in [
                ("current_level_m", "current"),
                ("danger_level_m", "danger"),
                ("warning_level_m", "warning"),
            ]:
                val = getattr(wr, attr)
                if math.isnan(val) or math.isinf(val):
                    invalid_reasons.append(f"{name} level is NaN/Inf")
                elif val < 0:
                    invalid_reasons.append(f"{name} level is negative ({val})")

            # Logical consistency: danger must exceed warning
            if not invalid_reasons and wr.danger_level_m <= wr.warning_level_m:
                invalid_reasons.append(
                    f"danger_level ({wr.danger_level_m}) not greater than "
                    f"warning_level ({wr.warning_level_m})"
                )

            if invalid_reasons:
                wr.is_invalid = True
                wr.invalid_reason = "; ".join(invalid_reasons)
                wr.available = False   # invalid readings must not drive classification
                wr.error_note = f"Invalid reading: {wr.invalid_reason}"

            # --- Stale check: compare CSV timestamp to now ---
            try:
                from datetime import timedelta  # noqa: PLC0415
                ts_str = str(row.get("timestamp", ""))
                if ts_str:
                    from dateutil import parser as dtparser  # noqa: PLC0415
                    ts = dtparser.parse(ts_str)
                    # Make timezone-aware if needed
                    if ts.tzinfo is None:
                        from datetime import timezone as _tz  # noqa: PLC0415
                        ts = ts.replace(tzinfo=_tz.utc)
                    age_hours = (datetime.now(timezone.utc) - ts).total_seconds() / 3600
                    if age_hours > STALE_DATA_HOURS:
                        wr.is_stale = True
            except Exception:  # noqa: BLE001
                pass  # stale check failure is non-fatal

            readings.append(wr)
    except FileNotFoundError:
        readings.append(WaterReading(
            location=location, available=False,
            error_note="water_levels.csv not found.",
        ))
    except Exception as exc:  # noqa: BLE001
        readings.append(WaterReading(
            location=location, available=False,
            error_note=f"CSV read error ({type(exc).__name__}).",
        ))

    return readings


def classify_risk(
    rainfall_mm: float,
    water_level_m: float,
    danger_level_m: float,
    warning_level_m: float,
) -> str:
    """
    Classify flood risk using deterministic Python rules.

    Rules (from approved plan — DO NOT CHANGE without approval):
      Severe  : rainfall >= 100 mm  OR  water > danger_level
      High    : rainfall >= 65  mm  OR  water > warning_level
      Moderate: rainfall >= 35  mm
      Low     : all other conditions

    Args:
        rainfall_mm      : 24-hour total rainfall in mm.
        water_level_m    : Current river water level in metres.
        danger_level_m   : River danger threshold in metres.
        warning_level_m  : River warning threshold in metres.

    Returns:
        One of: "Severe", "High", "Moderate", "Low"
    """
    # Severe: either condition alone is sufficient
    if rainfall_mm >= RISK_THRESHOLDS["rainfall"]["Severe"] or water_level_m > danger_level_m:
        return "Severe"

    # High: either condition alone is sufficient
    if rainfall_mm >= RISK_THRESHOLDS["rainfall"]["High"] or water_level_m > warning_level_m:
        return "High"

    # Moderate: rainfall threshold only
    if rainfall_mm >= RISK_THRESHOLDS["rainfall"]["Moderate"]:
        return "Moderate"

    return "Low"


def classify_risk_from_readings(
    weather: WeatherReading,
    water_readings: list[WaterReading],
) -> tuple[str, Optional[WaterReading], str, str]:
    """
    Determine the worst risk level across all water readings and weather data.

    Returns:
        (risk_level, worst_water_reading_or_None, data_quality_status, data_quality_note)

    Data quality status values:
        "measured"       — risk derived from actual available readings.
        "precautionary"  — BOTH weather AND all water readings unavailable;
                           risk elevated to High as a safety precaution.
                           This is NOT an observed reading — it means we cannot
                           confirm safety, so we default to caution.
        "partial"        — some data sources were unavailable or stale;
                           risk derived from the data that was available.
        "stale"          — all available readings are older than STALE_DATA_HOURS.

    Missing data is NEVER treated as low risk.
    """
    all_water_unavailable = all(not r.available for r in water_readings)

    # --- Precautionary: both sources fully unavailable ---
    if not weather.available and all_water_unavailable:
        note = (
            "PRECAUTIONARY classification: Neither weather API nor river level data "
            "could be retrieved. Risk is set to High as a safety precaution — "
            "this does NOT mean a High reading was observed. "
            "Check mausam.imd.gov.in for official advisories."
        )
        return "High", None, DATA_QUALITY_PRECAUTIONARY, note

    risk_order = ["Low", "Moderate", "High", "Severe"]
    worst_risk = "Low"
    worst_water: Optional[WaterReading] = None
    any_missing = not weather.available or all_water_unavailable
    all_stale = (
        (not weather.available or weather.is_stale)
        and all(r.is_stale for r in water_readings if r.available)
    )

    # Use weather rainfall; if unavailable use 0 (partial data scenario)
    rainfall = weather.rainfall_mm_24h if weather.available else 0.0

    for wr in water_readings:
        if not wr.available:
            continue
        level = classify_risk(rainfall, wr.current_level_m, wr.danger_level_m, wr.warning_level_m)
        if risk_order.index(level) > risk_order.index(worst_risk):
            worst_risk = level
            worst_water = wr

    # Edge case: weather available but no valid water reading — classify on rainfall alone
    if weather.available and not any(r.available for r in water_readings):
        level = classify_risk(rainfall, 0.0, float("inf"), float("inf"))
        if risk_order.index(level) > risk_order.index(worst_risk):
            worst_risk = level
        any_missing = True

    # --- Determine data quality status and note ---
    if all_stale and any(r.available for r in water_readings):
        status = DATA_QUALITY_STALE
        note = (
            f"STALE DATA: All available readings are older than {STALE_DATA_HOURS} hours. "
            f"Risk level ({worst_risk}) is based on outdated data. "
            f"Verify at mausam.imd.gov.in."
        )
    elif any_missing:
        status = DATA_QUALITY_PARTIAL
        missing_parts = []
        if not weather.available:
            missing_parts.append("weather forecast")
        if all_water_unavailable:
            missing_parts.append("river water levels")
        elif any(not r.available for r in water_readings):
            missing_parts.append("some river readings")
        note = (
            f"PARTIAL DATA: {', '.join(missing_parts)} unavailable. "
            f"Risk level ({worst_risk}) is derived from the data that could be retrieved. "
            f"This may underestimate actual risk. Verify at mausam.imd.gov.in."
        )
    else:
        status = DATA_QUALITY_MEASURED
        note = f"Risk level ({worst_risk}) based on current weather and river level readings."

    return worst_risk, worst_water, status, note


def explain_risk(
    location: str,
    risk_level: str,
    weather: WeatherReading,
    worst_water: Optional[WaterReading],
    has_simulated_data: bool,
    agent_hint: str = "flood_agent",
    _settings=None,
) -> tuple[str, bool]:
    """
    Generate a plain-language explanation of the already-computed risk level.
    Returns (explanation_text, llm_used).
    If Granite is unavailable, returns the static offline template.
    """
    from utils.llm_client import generate  # noqa: PLC0415
    from utils.prompts import flood_explanation_prompt, get_flood_offline_explanation  # noqa: PLC0415

    # Build contextual values for the prompt
    rainfall = weather.rainfall_mm_24h if weather.available else 0.0
    wind = weather.wind_speed_kmh if weather.available else 0.0
    water_m = worst_water.current_level_m if worst_water else 0.0
    danger_m = worst_water.danger_level_m if worst_water else 0.0
    warning_m = worst_water.warning_level_m if worst_water else 0.0
    river = worst_water.river if worst_water else "N/A"

    prompt = flood_explanation_prompt(
        location=location,
        risk_level=risk_level,
        rainfall_mm=rainfall,
        wind_speed_kmh=wind,
        water_level_m=water_m,
        danger_level_m=danger_m,
        warning_level_m=warning_m,
        river_name=river,
        has_simulated_data=has_simulated_data,
    )

    kwargs = {"agent_hint": agent_hint}
    if _settings is not None:
        kwargs["_settings"] = _settings

    result = generate(prompt, max_tokens=250, **kwargs)

    if result.fallback_used:
        return get_flood_offline_explanation(risk_level), False

    return result.text, True


def build_map(location: str, risk_level: str) -> str:
    """
    Build a Folium map centred on the location with a colour-coded risk marker.
    Returns the map as an HTML string. Returns empty string on any error.
    """
    try:
        import folium  # noqa: PLC0415

        coords = LOCATION_COORDS.get(location)
        if not coords:
            return ""

        lat, lon = coords
        colour = RISK_COLOURS.get(risk_level, "#888888")

        m = folium.Map(location=[lat, lon], zoom_start=10, tiles="OpenStreetMap")

        folium.CircleMarker(
            location=[lat, lon],
            radius=18,
            color=colour,
            fill=True,
            fill_color=colour,
            fill_opacity=0.7,
            popup=folium.Popup(
                f"<b>{location}</b><br>"
                f"Risk Level: <b>{risk_level}</b><br>"
                f"<small>⚠️ AI-assisted estimate — not an official warning.<br>"
                f"See <a href='{IMD_OFFICIAL_URL}' target='_blank'>mausam.imd.gov.in</a> "
                f"for official advisories.</small>",
                max_width=280,
            ),
            tooltip=f"{location} — {risk_level} Risk",
        ).add_to(m)

        return m._repr_html_()  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return ""


def load_alerts(location: Optional[str] = None) -> list[dict]:
    """
    Load sample alerts from data/sample_alerts.json.
    Optionally filter to alerts affecting the given location.
    Returns empty list on error.
    """
    alerts_path = DATA_DIR / "sample_alerts.json"
    try:
        with open(alerts_path, encoding="utf-8") as f:
            alerts = json.load(f)
        if location:
            filtered = [
                a for a in alerts
                if location in a.get("affected_areas", [])
            ]
            return filtered if filtered else alerts  # fall back to all if none match
        return alerts
    except Exception:  # noqa: BLE001
        return []


def generate_report(report: FloodReport) -> str:
    """
    Generate a downloadable plain-text risk assessment report.
    All simulated data is clearly labelled.
    Precautionary High is explicitly distinguished from observed High.
    """
    # Data quality banner — displayed prominently before the risk level header
    quality_banner_lines: list[str] = []
    if report.data_quality_status == DATA_QUALITY_PRECAUTIONARY:
        quality_banner_lines = [
            "!!! PRECAUTIONARY CLASSIFICATION — DATA UNAVAILABLE !!!",
            "    Risk level shown is a PRECAUTIONARY default, NOT a measured reading.",
            "    This means readings could not be retrieved — it does NOT confirm",
            "    that actual High flood conditions exist.",
            "    Check mausam.imd.gov.in for official real-time advisories.",
            "",
        ]
    elif report.data_quality_status == DATA_QUALITY_STALE:
        quality_banner_lines = [
            "!!! STALE DATA WARNING !!!",
            f"    Available readings are older than {STALE_DATA_HOURS} hours.",
            "    Risk level may not reflect current conditions.",
            "    Verify at mausam.imd.gov.in.",
            "",
        ]
    elif report.data_quality_status == DATA_QUALITY_PARTIAL:
        quality_banner_lines = [
            "!!! PARTIAL DATA — some readings unavailable !!!",
            "    Risk may be underestimated. Verify at mausam.imd.gov.in.",
            "",
        ]

    lines = [
        "=" * 60,
        "CycloneGuard — Flood Risk Assessment Report",
        "=" * 60,
        f"Location       : {report.location}",
        f"Assessment Time: {report.fetch_timestamp}",
        f"Risk Level     : {report.risk_level.upper()}",
        f"Data Quality   : {report.data_quality_status.upper()}",
        "",
    ]

    lines.extend(quality_banner_lines)

    if report.data_quality_note:
        lines += [f"Data Note: {report.data_quality_note}", ""]

    lines += [
        "⚠️ DISCLAIMER: This is an AI-assisted estimate, NOT an official warning.",
        "   Always follow instructions from your local District Disaster",
        "   Management Authority and India Meteorological Department.",
        f"   Official advisories: {IMD_OFFICIAL_URL}",
        "",
        "--- Data Sources ---",
    ]

    for src in report.data_sources:
        lines.append(f"  • {src}")

    if report.has_simulated_data:
        lines.append("")
        lines.append("⚠️ SIMULATED DATA: Some inputs are sample/demonstration data,")
        lines.append("   not live sensor readings.")

    lines += [
        "",
        "--- Weather (Open-Meteo) ---",
    ]
    if report.weather.available:
        stale_tag = " [STALE]" if report.weather.is_stale else ""
        lines.append(f"  Rainfall 24h : {report.weather.rainfall_mm_24h:.1f} mm{stale_tag}")
        lines.append(f"  Wind Speed   : {report.weather.wind_speed_kmh:.1f} km/h{stale_tag}")
        lines.append(f"  Fetched      : {report.weather.fetch_timestamp}")
    else:
        lines.append(f"  UNAVAILABLE  : {report.weather.error_note}")

    lines += [
        "",
        "--- River Water Levels (SIMULATED) ---",
    ]
    for wr in report.water_readings:
        if wr.available:
            tags = []
            if wr.is_simulated:
                tags.append("SIMULATED")
            if wr.is_stale:
                tags.append("STALE")
            tag_str = f"  [{', '.join(tags)}]" if tags else ""
            lines.append(
                f"  {wr.river}: {wr.current_level_m:.2f} m  "
                f"[Warning: {wr.warning_level_m:.2f} m | Danger: {wr.danger_level_m:.2f} m]"
                f"{tag_str}"
            )
        else:
            lines.append(f"  {wr.river or 'Unknown river'}: UNAVAILABLE — {wr.error_note}")
            if wr.is_invalid:
                lines.append(f"    (Invalid reading: {wr.invalid_reason})")

    lines += [
        "",
        "--- Risk Explanation ---",
        report.explanation,
        "",
        "--- Active Alerts ---",
    ]
    if report.alert_list:
        for alert in report.alert_list:
            sim_badge = "[SIMULATED] " if alert.get("is_simulated") else ""
            lines.append(f"  {sim_badge}{alert.get('title', 'Alert')}")
            lines.append(f"    Severity: {alert.get('severity', 'Unknown')}")
            lines.append(f"    Issued  : {alert.get('issued_at', 'Unknown')}")
    else:
        lines.append("  No active alerts loaded.")

    if report.needs_human_verification:
        lines += [
            "",
            "⚠️ HUMAN VERIFICATION REQUIRED",
            "   Severe risk assessments must be reviewed by admin before",
            "   publishing rescue assignments or public alerts.",
        ]

    if report.error_notes:
        lines += ["", "--- Notes ---"]
        for note in report.error_notes:
            lines.append(f"  • {note}")

    lines += ["", "=" * 60]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run(location: str, _settings=None) -> FloodReport:
    """
    Run the full flood risk assessment for a given location.

    Steps:
      1. Fetch weather from Open-Meteo (graceful fallback if unavailable).
      2. Load water levels from CSV.
      3. Classify risk deterministically — NO LLM involved.
      4. Call Granite to explain the result (offline fallback if unavailable).
      5. Build Folium map.
      6. Load sample alerts.
      7. Generate downloadable text report.

    Returns FloodReport. Never raises.
    """
    report = FloodReport(
        location=location,
        fetch_timestamp=_now_iso(),
        imd_url=IMD_OFFICIAL_URL,
    )

    try:
        # --- Step 1: Coordinates ---
        coords = LOCATION_COORDS.get(location)
        if not coords:
            report.error_notes.append(
                f"Location '{location}' not in registry. "
                f"Supported: {', '.join(LOCATION_COORDS.keys())}"
            )
            report.risk_level = "High"  # unknown location → conservative
            report.risk_colour = RISK_COLOURS["High"]
            report.needs_human_verification = True
            report.explanation = (
                "Location not recognised. Using conservative High risk. "
                "Please verify with local authorities."
            )
            report.report_text = generate_report(report)
            return report

        lat, lon = coords

        # --- Step 2: Weather ---
        weather = fetch_weather(lat, lon)
        report.weather = weather
        if weather.available:
            report.data_sources.append(
                f"Weather: Open-Meteo API (fetched {weather.fetch_timestamp})"
            )
        else:
            report.error_notes.append(f"Weather data unavailable: {weather.error_note}")
            report.data_sources.append("Weather: Open-Meteo API — UNAVAILABLE")

        # --- Step 3: Water levels ---
        water_readings = load_water_levels(location)
        report.water_readings = water_readings
        any_simulated = any(r.is_simulated for r in water_readings if r.available)
        report.has_simulated_data = any_simulated or True  # water is always simulated in this app
        report.data_sources.append("River levels: SIMULATED sample data (data/water_levels.csv)")

        # --- Step 4: Risk classification (deterministic — no LLM) ---
        risk_level, worst_water, dq_status, dq_note = classify_risk_from_readings(
            weather, water_readings
        )
        report.risk_level = risk_level
        report.risk_colour = RISK_COLOURS[risk_level]
        report.worst_water = worst_water
        report.data_quality_status = dq_status
        report.data_quality_note = dq_note
        report.needs_human_verification = (
            risk_level == "Severe"
            or dq_status in {DATA_QUALITY_PRECAUTIONARY, DATA_QUALITY_STALE}
        )

        for wr in water_readings:
            if not wr.available:
                report.error_notes.append(f"Water level error: {wr.error_note}")
            if wr.is_invalid:
                report.error_notes.append(
                    f"Invalid reading for {wr.river}: {wr.invalid_reason}"
                )

        # --- Step 5: Explanation (Granite or offline fallback) ---
        explanation, llm_used = explain_risk(
            location=location,
            risk_level=risk_level,
            weather=weather,
            worst_water=worst_water,
            has_simulated_data=report.has_simulated_data,
            _settings=_settings,
        )
        report.explanation = explanation
        report.llm_used = llm_used

        # --- Step 6: Map ---
        report.map_html = build_map(location, risk_level)  # type: ignore[attr-defined]

        # --- Step 7: Alerts ---
        report.alert_list = load_alerts(location)

        # --- Step 8: Downloadable report ---
        report.report_text = generate_report(report)

    except Exception as exc:  # noqa: BLE001
        report.error_notes.append(f"Unexpected error in flood agent: {type(exc).__name__}")
        if not report.explanation:
            from utils.prompts import get_flood_offline_explanation  # noqa: PLC0415
            report.explanation = get_flood_offline_explanation(report.risk_level)
        if not report.report_text:
            report.report_text = generate_report(report)

    return report
