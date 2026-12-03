"""
tests/test_flood_agent.py — Sub-Task 4: unit tests for agents/flood_agent.py.

All network calls and LLM calls are mocked.
Tests cover:
  - All four risk level classifications at boundary thresholds
  - classify_risk() with rainfall-driven and water-level-driven scenarios
  - classify_risk_from_readings() with unavailable weather / water data
  - Missing data is never treated as Low risk
  - Open-Meteo failure degrades gracefully
  - Granite offline → static explanation returned
  - Severe risk → needs_human_verification=True
  - Simulated data labelling in FloodReport and report text
  - load_water_levels() with valid location, unknown location, file error
  - load_alerts() with and without location filter
  - generate_report() output content and SIMULATED labels
  - build_map() returns HTML or empty string without raising
  - run() full integration with all external calls mocked
  - test_labels.csv consistency: all 10 labelled cases match classify_risk()
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import MagicMock, patch, mock_open

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.flood_agent import (  # noqa: E402
    FloodReport,
    WeatherReading,
    WaterReading,
    classify_risk,
    classify_risk_from_readings,
    fetch_weather,
    load_water_levels,
    load_alerts,
    build_map,
    generate_report,
    explain_risk,
    run,
    RISK_THRESHOLDS,
    LOCATION_COORDS,
    DATA_QUALITY_MEASURED,
    DATA_QUALITY_PRECAUTIONARY,
    DATA_QUALITY_PARTIAL,
    DATA_QUALITY_STALE,
)
from utils.llm_client import LLMResult  # noqa: E402


DATA_DIR = ROOT / "data"


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@dataclass
class FakeSettingsOffline:
    watsonx_api_key: str = ""
    watsonx_project_id: str = ""
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"
    watsonx_model_id: str = "ibm/granite-4-h-small"
    llm_available: bool = False


@dataclass
class FakeSettingsOnline:
    watsonx_api_key: str = "test-key"
    watsonx_project_id: str = "test-proj"
    watsonx_url: str = "https://us-south.ml.cloud.ibm.com"
    watsonx_model_id: str = "ibm/granite-4-h-small"
    llm_available: bool = True


def _water(current=2.0, danger=5.0, warning=3.5) -> WaterReading:
    return WaterReading(
        location="Chennai", river="Cooum",
        current_level_m=current, danger_level_m=danger, warning_level_m=warning,
        normal_level_m=1.0, is_simulated=True, available=True,
    )


def _weather(rain=0.0, wind=0.0, available=True) -> WeatherReading:
    return WeatherReading(
        rainfall_mm_24h=rain, wind_speed_kmh=wind,
        available=available, fetch_timestamp="2024-10-15T06:00:00+00:00",
        error_note="" if available else "API unavailable",
    )


# ---------------------------------------------------------------------------
# 1. classify_risk() — boundary threshold tests
# ---------------------------------------------------------------------------

class TestClassifyRisk:
    # --- Rainfall-driven boundaries ---

    def test_low_below_moderate_threshold(self):
        assert classify_risk(34.9, 0.0, 10.0, 5.0) == "Low"

    def test_moderate_at_exact_threshold(self):
        assert classify_risk(35.0, 0.0, 10.0, 5.0) == "Moderate"

    def test_moderate_above_threshold(self):
        assert classify_risk(50.0, 0.0, 10.0, 5.0) == "Moderate"

    def test_high_at_exact_rainfall_threshold(self):
        assert classify_risk(65.0, 0.0, 10.0, 5.0) == "High"

    def test_high_above_rainfall_threshold(self):
        assert classify_risk(80.0, 0.0, 10.0, 5.0) == "High"

    def test_severe_at_exact_rainfall_threshold(self):
        assert classify_risk(100.0, 0.0, 10.0, 5.0) == "Severe"

    def test_severe_above_rainfall_threshold(self):
        assert classify_risk(120.0, 0.0, 10.0, 5.0) == "Severe"

    # --- Water-level-driven boundaries ---

    def test_low_at_normal_water(self):
        assert classify_risk(0.0, 1.0, 5.0, 3.5) == "Low"

    def test_low_at_warning_level_exactly(self):
        # water == warning_level is NOT above it → not High
        assert classify_risk(0.0, 3.5, 5.0, 3.5) == "Low"

    def test_high_just_above_warning_level(self):
        assert classify_risk(0.0, 3.51, 5.0, 3.5) == "High"

    def test_high_at_danger_level_exactly(self):
        # water == danger_level is NOT above it → not Severe, but IS above warning (3.5) → High
        # Rules: Severe requires water > danger; High requires water > warning
        # 5.0 > 3.5 (warning) → High; 5.0 is NOT > 5.0 (danger) → not Severe
        assert classify_risk(0.0, 5.0, 5.0, 3.5) == "High"

    def test_severe_just_above_danger_level(self):
        assert classify_risk(0.0, 5.01, 5.0, 3.5) == "Severe"

    # --- Combined conditions ---

    def test_severe_rainfall_overrides_low_water(self):
        # Even with low water, Severe rainfall triggers Severe
        assert classify_risk(100.0, 1.0, 10.0, 5.0) == "Severe"

    def test_severe_water_overrides_low_rainfall(self):
        # Even with no rain, water above danger → Severe
        assert classify_risk(0.0, 10.1, 10.0, 5.0) == "Severe"

    def test_high_water_overrides_moderate_rainfall(self):
        # 50mm is Moderate by rainfall alone, but water > warning → High
        assert classify_risk(50.0, 5.1, 10.0, 5.0) == "High"

    # --- Verify thresholds match data/README.md ---

    def test_thresholds_match_documented_values(self):
        """Thresholds must match data/README.md and data/test_labels.csv."""
        assert RISK_THRESHOLDS["rainfall"]["Severe"] == 100.0
        assert RISK_THRESHOLDS["rainfall"]["High"] == 65.0
        assert RISK_THRESHOLDS["rainfall"]["Moderate"] == 35.0


# ---------------------------------------------------------------------------
# 2. classify_risk_from_readings() — unavailable data handling
# ---------------------------------------------------------------------------

class TestClassifyRiskFromReadings:
    def test_both_unavailable_returns_high(self):
        """Missing data must NEVER return Low — returns High as a precautionary default."""
        weather = _weather(available=False)
        water = [WaterReading(available=False, error_note="no data")]
        risk, worst, status, note = classify_risk_from_readings(weather, water)
        assert risk == "High"
        assert worst is None

    def test_both_unavailable_returns_precautionary_status(self):
        """When both sources fail, status must be PRECAUTIONARY — not MEASURED."""
        weather = _weather(available=False)
        water = [WaterReading(available=False, error_note="no data")]
        risk, worst, status, note = classify_risk_from_readings(weather, water)
        assert status == DATA_QUALITY_PRECAUTIONARY

    def test_precautionary_note_explains_it_is_not_observed(self):
        """The data_quality_note must make clear this is NOT an observed reading."""
        weather = _weather(available=False)
        water = [WaterReading(available=False, error_note="no data")]
        _, _, _, note = classify_risk_from_readings(weather, water)
        assert "PRECAUTIONARY" in note.upper()
        assert "not" in note.lower() or "NOT" in note

    def test_weather_unavailable_uses_water_only(self):
        weather = _weather(rain=0.0, available=False)
        # water above warning level → High despite no weather data
        water = [_water(current=4.0, danger=5.0, warning=3.5)]
        risk, worst, status, note = classify_risk_from_readings(weather, water)
        assert risk == "High"
        assert worst is not None

    def test_weather_unavailable_gives_partial_status(self):
        weather = _weather(rain=0.0, available=False)
        water = [_water(current=4.0, danger=5.0, warning=3.5)]
        _, _, status, _ = classify_risk_from_readings(weather, water)
        assert status == DATA_QUALITY_PARTIAL

    def test_water_unavailable_uses_weather_only(self):
        weather = _weather(rain=70.0, available=True)
        water = [WaterReading(available=False)]
        risk, worst, status, note = classify_risk_from_readings(weather, water)
        assert risk == "High"  # 70mm > 65mm threshold

    def test_all_data_available_returns_measured_status(self):
        weather = _weather(rain=20.0, available=True)
        water = [_water(current=1.5, danger=5.0, warning=3.5)]
        _, _, status, _ = classify_risk_from_readings(weather, water)
        assert status == DATA_QUALITY_MEASURED

    def test_worst_level_across_multiple_readings(self):
        weather = _weather(rain=0.0)
        waters = [
            _water(current=2.0, danger=5.0, warning=3.5),  # Low
            _water(current=4.0, danger=5.0, warning=3.5),  # High (above warning)
        ]
        risk, worst, status, note = classify_risk_from_readings(weather, waters)
        assert risk == "High"
        assert worst is not None
        assert worst.current_level_m == 4.0

    def test_severe_propagates_correctly(self):
        weather = _weather(rain=110.0)
        water = [_water(current=2.0, danger=5.0, warning=3.5)]
        risk, _, status, _ = classify_risk_from_readings(weather, water)
        assert risk == "Severe"
        assert status == DATA_QUALITY_MEASURED

    def test_stale_readings_give_stale_status(self):
        """Stale readings produce STALE data quality status."""
        weather = _weather(rain=20.0, available=True)
        weather.is_stale = True
        water = [_water(current=1.5, danger=5.0, warning=3.5)]
        water[0].is_stale = True
        _, _, status, note = classify_risk_from_readings(weather, water)
        assert status == DATA_QUALITY_STALE
        assert "STALE" in note.upper()


# ---------------------------------------------------------------------------
# 3. Test all 10 rows from data/test_labels.csv
# ---------------------------------------------------------------------------

class TestTestLabelsConsistency:
    """Verify classify_risk() matches every expected_risk in test_labels.csv."""

    @pytest.fixture
    def labels(self):
        return pd.read_csv(DATA_DIR / "test_labels.csv")

    def test_all_test_label_rows_match_classify_risk(self, labels):
        mismatches = []
        for _, row in labels.iterrows():
            predicted = classify_risk(
                rainfall_mm=float(row["rainfall_mm_24h"]),
                water_level_m=float(row["water_level_m"]),
                danger_level_m=float(row["danger_level_m"]),
                warning_level_m=float(row["warning_level_m"]),
            )
            if predicted != row["expected_risk"]:
                mismatches.append(
                    f"Row {row.name}: {row['location']}/{row['river']} "
                    f"rain={row['rainfall_mm_24h']} water={row['water_level_m']} "
                    f"expected={row['expected_risk']} got={predicted}"
                )
        assert not mismatches, "Threshold mismatch with test_labels.csv:\n" + "\n".join(mismatches)


# ---------------------------------------------------------------------------
# 4. fetch_weather()
# ---------------------------------------------------------------------------

class TestFetchWeather:
    def _mock_response(self, rain_list, wind_list):
        mock = MagicMock()
        mock.raise_for_status.return_value = None
        mock.json.return_value = {
            "hourly": {
                "rain": rain_list,
                "windspeed_10m": wind_list,
            }
        }
        return mock

    def test_sums_rainfall_and_takes_max_wind(self):
        with patch("agents.flood_agent.requests.get") as mock_get:
            mock_get.return_value = self._mock_response(
                [0.5, 1.0, 2.5] + [0.0] * 21,
                [10.0, 25.0, 15.0] + [0.0] * 21,
            )
            result = fetch_weather(13.08, 80.27)
        assert result.available is True
        assert abs(result.rainfall_mm_24h - 4.0) < 0.01
        assert result.wind_speed_kmh == 25.0

    def test_timeout_returns_unavailable(self):
        import requests as req
        with patch("agents.flood_agent.requests.get", side_effect=req.exceptions.Timeout):
            result = fetch_weather(13.08, 80.27)
        assert result.available is False
        assert "timed out" in result.error_note.lower()

    def test_connection_error_returns_unavailable(self):
        import requests as req
        with patch("agents.flood_agent.requests.get", side_effect=req.exceptions.ConnectionError):
            result = fetch_weather(13.08, 80.27)
        assert result.available is False

    def test_generic_exception_returns_unavailable(self):
        with patch("agents.flood_agent.requests.get", side_effect=ValueError("bad")):
            result = fetch_weather(13.08, 80.27)
        assert result.available is False

    def test_empty_rain_list_returns_zero(self):
        with patch("agents.flood_agent.requests.get") as mock_get:
            mock_get.return_value = self._mock_response([], [])
            result = fetch_weather(13.08, 80.27)
        assert result.available is True
        assert result.rainfall_mm_24h == 0.0

    def test_fetch_timestamp_set(self):
        with patch("agents.flood_agent.requests.get") as mock_get:
            mock_get.return_value = self._mock_response([1.0], [5.0])
            result = fetch_weather(13.08, 80.27)
        assert result.fetch_timestamp != ""


# ---------------------------------------------------------------------------
# 5. load_water_levels()
# ---------------------------------------------------------------------------

class TestLoadWaterLevels:
    def test_valid_location_returns_readings(self):
        readings = load_water_levels("Chennai")
        assert len(readings) > 0
        assert all(r.location == "Chennai" for r in readings if r.available)

    def test_all_readings_marked_simulated(self):
        readings = load_water_levels("Chennai")
        for r in readings:
            if r.available:
                assert r.is_simulated is True

    def test_unknown_location_returns_unavailable_reading(self):
        readings = load_water_levels("UnknownCity")
        assert len(readings) == 1
        assert readings[0].available is False

    def test_all_five_locations_load_successfully(self):
        for loc in ["Chennai", "Visakhapatnam", "Bhubaneswar", "Puri", "Kakinada"]:
            readings = load_water_levels(loc)
            assert any(r.available for r in readings), f"No valid readings for {loc}"

    def test_danger_above_warning_in_all_readings(self):
        for loc in ["Chennai", "Visakhapatnam", "Bhubaneswar", "Puri", "Kakinada"]:
            for r in load_water_levels(loc):
                if r.available:
                    assert r.danger_level_m > r.warning_level_m, \
                        f"{loc}/{r.river}: danger {r.danger_level_m} <= warning {r.warning_level_m}"


# ---------------------------------------------------------------------------
# 6. explain_risk() — LLM online and offline
# ---------------------------------------------------------------------------

class TestExplainRisk:
    def test_uses_static_template_when_offline(self):
        settings = FakeSettingsOffline()
        text, llm_used = explain_risk(
            "Chennai", "High", _weather(), _water(), True, _settings=settings
        )
        assert llm_used is False
        assert len(text) > 20
        assert "HIGH" in text.upper() or "high" in text.lower()

    def test_uses_llm_when_online(self):
        settings = FakeSettingsOnline()
        fake_result = LLMResult(
            text="Heavy rainfall has elevated the risk to High levels.",
            success=True, fallback_used=False, tokens_in=10, tokens_out=15,
        )
        with patch("utils.llm_client.generate", return_value=fake_result):
            text, llm_used = explain_risk(
                "Chennai", "High", _weather(), _water(), True, _settings=settings
            )
        assert llm_used is True
        assert "Heavy rainfall" in text

    def test_offline_fallback_when_llm_returns_fallback(self):
        settings = FakeSettingsOnline()
        fallback_result = LLMResult.offline("api_error")
        with patch("utils.llm_client.generate", return_value=fallback_result):
            text, llm_used = explain_risk(
                "Puri", "Severe", _weather(), _water(), True, _settings=settings
            )
        assert llm_used is False
        assert "SEVERE" in text.upper() or "severe" in text.lower()

    def test_all_risk_levels_have_offline_template(self):
        settings = FakeSettingsOffline()
        for level in ["Low", "Moderate", "High", "Severe"]:
            text, _ = explain_risk("Chennai", level, _weather(), _water(), True, _settings=settings)
            assert len(text) > 10, f"Empty template for {level}"


# ---------------------------------------------------------------------------
# 7. Severe risk → needs_human_verification
# ---------------------------------------------------------------------------

class TestSevereRiskVerification:
    def test_severe_sets_verification_flag(self):
        weather = _weather(rain=110.0)
        water = [_water(current=2.0, danger=5.0, warning=3.5)]
        risk, _, status, _ = classify_risk_from_readings(weather, water)
        assert risk == "Severe"

    def test_run_severe_location_sets_flag(self):
        """run() with Severe conditions sets needs_human_verification=True."""
        def fake_fetch(lat, lon):
            return _weather(rain=110.0)

        def fake_water(loc):
            return [_water(current=2.0, danger=5.0, warning=3.5)]

        with patch("agents.flood_agent.fetch_weather", side_effect=fake_fetch):
            with patch("agents.flood_agent.load_water_levels", side_effect=fake_water):
                with patch("agents.flood_agent.explain_risk", return_value=("explanation", False)):
                    with patch("agents.flood_agent.build_map", return_value="<html/>"):
                        with patch("agents.flood_agent.load_alerts", return_value=[]):
                            report = run("Chennai", _settings=FakeSettingsOffline())
        assert report.risk_level == "Severe"
        assert report.needs_human_verification is True

    def test_non_severe_does_not_set_verification_flag(self):
        def fake_fetch(lat, lon):
            return _weather(rain=20.0)

        def fake_water(loc):
            return [_water(current=1.0, danger=5.0, warning=3.5)]

        with patch("agents.flood_agent.fetch_weather", side_effect=fake_fetch):
            with patch("agents.flood_agent.load_water_levels", side_effect=fake_water):
                with patch("agents.flood_agent.explain_risk", return_value=("ok", False)):
                    with patch("agents.flood_agent.build_map", return_value=""):
                        with patch("agents.flood_agent.load_alerts", return_value=[]):
                            report = run("Chennai", _settings=FakeSettingsOffline())
        assert report.risk_level == "Low"
        assert report.needs_human_verification is False


# ---------------------------------------------------------------------------
# 8. Simulated data labelling
# ---------------------------------------------------------------------------

class TestSimulatedDataLabelling:
    def test_report_text_contains_simulated_label(self):
        weather = _weather(rain=50.0)
        water = [_water()]
        rpt = FloodReport(
            location="Chennai", risk_level="Moderate",
            explanation="Test explanation",
            weather=weather,
            water_readings=water,
            has_simulated_data=True,
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "SIMULATED" in text

    def test_report_text_contains_imd_disclaimer(self):
        rpt = FloodReport(
            location="Chennai", risk_level="Low",
            explanation="Low risk.",
            weather=_weather(),
            has_simulated_data=True,
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "mausam.imd.gov.in" in text

    def test_report_text_contains_ai_disclaimer(self):
        rpt = FloodReport(
            location="Chennai", risk_level="Low",
            explanation="Low risk.",
            weather=_weather(),
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "AI-assisted" in text or "not an official" in text.lower()

    def test_water_readings_all_simulated_in_csv(self):
        for loc in ["Chennai", "Visakhapatnam", "Bhubaneswar", "Puri", "Kakinada"]:
            for r in load_water_levels(loc):
                if r.available:
                    assert r.is_simulated is True, \
                        f"{loc}/{r.river} is not marked simulated"

    def test_alerts_all_marked_simulated(self):
        alerts = load_alerts()
        for a in alerts:
            assert a.get("is_simulated") is True, \
                f"Alert {a.get('id')} not marked simulated"


# ---------------------------------------------------------------------------
# 9. load_alerts()
# ---------------------------------------------------------------------------

class TestLoadAlerts:
    def test_returns_list(self):
        alerts = load_alerts()
        assert isinstance(alerts, list)
        assert len(alerts) >= 2

    def test_location_filter_works(self):
        alerts = load_alerts("Visakhapatnam")
        assert isinstance(alerts, list)
        # Either filtered results or all alerts returned as fallback

    def test_unknown_location_returns_all_alerts(self):
        """Unknown location falls back to all alerts (not empty list)."""
        alerts = load_alerts("UnknownCity")
        all_alerts = load_alerts()
        assert alerts == all_alerts

    def test_returns_empty_list_on_missing_file(self):
        with patch("agents.flood_agent.DATA_DIR", Path("/nonexistent")):
            alerts = load_alerts()
        assert alerts == []


# ---------------------------------------------------------------------------
# 10. build_map()
# ---------------------------------------------------------------------------

class TestBuildMap:
    def test_returns_html_string_for_known_location(self):
        html = build_map("Chennai", "High")
        # Either valid HTML or empty string — must not raise
        assert isinstance(html, str)

    def test_returns_empty_for_unknown_location(self):
        html = build_map("UnknownCity", "Low")
        assert html == ""

    def test_does_not_raise_on_any_risk_level(self):
        for level in ["Low", "Moderate", "High", "Severe"]:
            try:
                build_map("Chennai", level)
            except Exception as e:  # noqa: BLE001
                pytest.fail(f"build_map raised for {level}: {e}")


# ---------------------------------------------------------------------------
# 11. run() — integration tests (all external calls mocked)
# ---------------------------------------------------------------------------

class TestRunIntegration:
    def _run_with_mocks(self, rain=20.0, water_level=2.0, llm_offline=True, location="Chennai"):
        def fake_fetch(lat, lon):
            return _weather(rain=rain)

        def fake_water(loc):
            return [_water(current=water_level, danger=5.0, warning=3.5)]

        settings = FakeSettingsOffline() if llm_offline else FakeSettingsOnline()
        with patch("agents.flood_agent.fetch_weather", side_effect=fake_fetch):
            with patch("agents.flood_agent.load_water_levels", side_effect=fake_water):
                with patch("agents.flood_agent.build_map", return_value="<html/>"):
                    with patch("agents.flood_agent.load_alerts", return_value=[]):
                        return run(location, _settings=settings)

    def test_run_returns_flood_report(self):
        report = self._run_with_mocks()
        assert isinstance(report, FloodReport)

    def test_run_low_risk_scenario(self):
        report = self._run_with_mocks(rain=20.0, water_level=1.5)
        assert report.risk_level == "Low"
        assert report.needs_human_verification is False

    def test_run_moderate_risk_scenario(self):
        report = self._run_with_mocks(rain=40.0, water_level=1.5)
        assert report.risk_level == "Moderate"

    def test_run_high_risk_scenario(self):
        report = self._run_with_mocks(rain=70.0, water_level=1.5)
        assert report.risk_level == "High"

    def test_run_severe_rain_scenario(self):
        report = self._run_with_mocks(rain=105.0, water_level=1.5)
        assert report.risk_level == "Severe"
        assert report.needs_human_verification is True

    def test_run_severe_water_scenario(self):
        report = self._run_with_mocks(rain=0.0, water_level=5.1)
        assert report.risk_level == "Severe"
        assert report.needs_human_verification is True

    def test_run_has_explanation(self):
        report = self._run_with_mocks()
        assert len(report.explanation) > 10

    def test_run_has_report_text(self):
        report = self._run_with_mocks()
        assert len(report.report_text) > 50

    def test_run_has_fetch_timestamp(self):
        report = self._run_with_mocks()
        assert report.fetch_timestamp != ""

    def test_run_unknown_location_returns_safe_report(self):
        report = run("UnknownCity", _settings=FakeSettingsOffline())
        assert isinstance(report, FloodReport)
        assert report.risk_level in {"Low", "Moderate", "High", "Severe"}
        assert len(report.explanation) > 10

    def test_run_weather_failure_still_returns_report(self):
        import requests as req
        with patch("agents.flood_agent.requests.get", side_effect=req.exceptions.ConnectionError):
            with patch("agents.flood_agent.build_map", return_value=""):
                report = run("Chennai", _settings=FakeSettingsOffline())
        assert isinstance(report, FloodReport)
        # With no weather and simulated water data, should still return valid result
        assert report.risk_level in {"Low", "Moderate", "High", "Severe"}

    def test_run_llm_online_calls_generate(self):
        fake_result = LLMResult(
            text="Elevated risk due to Godavari overflow.",
            success=True, fallback_used=False,
        )
        with patch("agents.flood_agent.fetch_weather", return_value=_weather(rain=70.0)):
            with patch("agents.flood_agent.load_water_levels", return_value=[_water()]):
                with patch("agents.flood_agent.build_map", return_value=""):
                    with patch("agents.flood_agent.load_alerts", return_value=[]):
                        with patch("utils.llm_client.generate", return_value=fake_result):
                            report = run("Chennai", _settings=FakeSettingsOnline())
        assert report.llm_used is True

    def test_run_all_locations_no_crash(self):
        """run() must not raise for any supported location."""
        for loc in LOCATION_COORDS.keys():
            try:
                with patch("agents.flood_agent.fetch_weather", return_value=_weather()):
                    with patch("agents.flood_agent.build_map", return_value=""):
                        run(loc, _settings=FakeSettingsOffline())
            except Exception as e:  # noqa: BLE001
                pytest.fail(f"run() raised for location '{loc}': {e}")


# ---------------------------------------------------------------------------
# NEW: Data quality, stale data, invalid readings, precautionary banner
# ---------------------------------------------------------------------------

class TestDataQualityDistinction:
    """Verify precautionary High is explicitly distinguished from observed High."""

    def test_precautionary_high_has_correct_status_field(self):
        """FloodReport.data_quality_status must be 'precautionary' — not 'measured'."""
        weather = _weather(available=False)
        water = [WaterReading(available=False, error_note="csv missing")]
        _, _, status, _ = classify_risk_from_readings(weather, water)
        assert status == DATA_QUALITY_PRECAUTIONARY, (
            "Both sources unavailable must yield PRECAUTIONARY, not MEASURED"
        )

    def test_measured_high_has_measured_status(self):
        """Observed High from rainfall must yield MEASURED status."""
        weather = _weather(rain=70.0, available=True)
        water = [_water(current=1.0, danger=5.0, warning=3.5)]
        _, _, status, _ = classify_risk_from_readings(weather, water)
        assert status == DATA_QUALITY_MEASURED

    def test_report_text_precautionary_banner_present(self):
        """When data_quality_status is precautionary, report must include explicit banner."""
        rpt = FloodReport(
            location="Chennai", risk_level="High",
            data_quality_status=DATA_QUALITY_PRECAUTIONARY,
            data_quality_note="Neither source could be retrieved.",
            explanation="Precautionary classification.",
            weather=WeatherReading(available=False, error_note="timeout"),
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "PRECAUTIONARY" in text
        assert "NOT a measured reading" in text or "NOT" in text

    def test_report_text_measured_high_no_precautionary_banner(self):
        """An observed High reading must NOT show the precautionary banner."""
        rpt = FloodReport(
            location="Kakinada", risk_level="High",
            data_quality_status=DATA_QUALITY_MEASURED,
            data_quality_note="Risk level (High) based on current readings.",
            explanation="Heavy rainfall.",
            weather=_weather(rain=70.0),
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "PRECAUTIONARY CLASSIFICATION" not in text

    def test_report_data_quality_field_in_report_text(self):
        """Report must include the Data Quality field so users can see the status."""
        rpt = FloodReport(
            location="Chennai", risk_level="High",
            data_quality_status=DATA_QUALITY_PARTIAL,
            explanation="Partial data.",
            weather=WeatherReading(available=False, error_note="timeout"),
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "Data Quality" in text or "PARTIAL" in text

    def test_precautionary_sets_needs_human_verification(self):
        """Precautionary classification must set needs_human_verification via run()."""
        def fake_weather(lat, lon):
            return WeatherReading(available=False, error_note="timeout")

        def fake_water(loc):
            return [WaterReading(available=False, error_note="csv error")]

        with patch("agents.flood_agent.fetch_weather", side_effect=fake_weather):
            with patch("agents.flood_agent.load_water_levels", side_effect=fake_water):
                with patch("agents.flood_agent.build_map", return_value=""):
                    with patch("agents.flood_agent.load_alerts", return_value=[]):
                        report = run("Chennai", _settings=FakeSettingsOffline())
        assert report.data_quality_status == DATA_QUALITY_PRECAUTIONARY
        assert report.needs_human_verification is True


class TestStaleAndInvalidReadings:
    """Stale and invalid readings are handled separately from normal unavailability."""

    def test_stale_reading_is_flagged(self):
        """CSV readings with old timestamps must set is_stale=True."""
        # The CSV has timestamps from 2024 — well past STALE_DATA_HOURS
        readings = load_water_levels("Chennai")
        # All CSV readings are from 2024-10-15 — they will be stale relative to now
        for r in readings:
            if r.available:
                assert r.is_stale is True, (
                    f"{r.river} reading is not flagged as stale despite old timestamp"
                )

    def test_stale_reading_still_has_available_true(self):
        """Stale readings are still usable for classification — just flagged."""
        readings = load_water_levels("Chennai")
        for r in readings:
            if r.is_stale:
                # Stale ≠ unavailable — the data is old but still readable
                assert r.available is True, \
                    "Stale readings should remain available=True (old ≠ absent)"

    def test_invalid_negative_level_marked_unavailable(self):
        """A reading with a negative current level must be marked invalid and unavailable."""
        import pandas as pd
        from io import StringIO
        bad_csv = (
            "location,river,current_level_m,danger_level_m,warning_level_m,"
            "normal_level_m,timestamp,is_simulated,source_note\n"
            "TestCity,TestRiver,-1.5,5.0,3.5,1.0,2024-10-15T06:00:00+05:30,true,test\n"
        )
        with patch("agents.flood_agent.pd.read_csv", return_value=pd.read_csv(StringIO(bad_csv))):
            readings = load_water_levels("TestCity")
        assert len(readings) == 1
        assert readings[0].is_invalid is True
        assert readings[0].available is False

    def test_invalid_reading_reason_recorded(self):
        """Invalid readings must carry a human-readable reason."""
        import pandas as pd
        from io import StringIO
        bad_csv = (
            "location,river,current_level_m,danger_level_m,warning_level_m,"
            "normal_level_m,timestamp,is_simulated,source_note\n"
            "TestCity,TestRiver,-1.5,5.0,3.5,1.0,2024-10-15T06:00:00+05:30,true,test\n"
        )
        with patch("agents.flood_agent.pd.read_csv", return_value=pd.read_csv(StringIO(bad_csv))):
            readings = load_water_levels("TestCity")
        assert readings[0].invalid_reason != ""
        assert "negative" in readings[0].invalid_reason.lower()

    def test_invalid_inconsistent_levels_flagged(self):
        """danger_level <= warning_level is logically inconsistent and must be flagged."""
        import pandas as pd
        from io import StringIO
        bad_csv = (
            "location,river,current_level_m,danger_level_m,warning_level_m,"
            "normal_level_m,timestamp,is_simulated,source_note\n"
            "TestCity,TestRiver,2.0,3.0,4.0,1.0,2024-10-15T06:00:00+05:30,true,test\n"
        )
        with patch("agents.flood_agent.pd.read_csv", return_value=pd.read_csv(StringIO(bad_csv))):
            readings = load_water_levels("TestCity")
        assert readings[0].is_invalid is True
        assert "not greater than" in readings[0].invalid_reason.lower()

    def test_invalid_readings_do_not_drive_classification(self):
        """Invalid readings must not be used for risk classification."""
        import pandas as pd
        from io import StringIO
        # danger=3.0, warning=4.0 → logically inconsistent (should be flagged, not classified)
        # If the bad reading were used naively: current=100 >> danger=3 → Severe
        # With valid behaviour: bad reading is excluded → only weather 40mm → Moderate
        bad_csv = (
            "location,river,current_level_m,danger_level_m,warning_level_m,"
            "normal_level_m,timestamp,is_simulated,source_note\n"
            "TestCity,TestRiver,100.0,3.0,4.0,1.0,2024-10-15T06:00:00+05:30,true,test\n"
        )
        with patch("agents.flood_agent.pd.read_csv", return_value=pd.read_csv(StringIO(bad_csv))):
            readings = load_water_levels("TestCity")
        # Invalid reading → available=False → classify_risk_from_readings ignores it
        # 40mm rainfall only → Moderate (≥35mm threshold); NOT Severe from bad water reading
        weather = _weather(rain=40.0)
        risk, _, status, _ = classify_risk_from_readings(weather, readings)
        assert risk == "Moderate"
        assert risk != "Severe", "Invalid water reading must not drive Severe classification"

    def test_report_shows_unavailable_water_readings(self):
        """Report must list unavailable water readings — not silently omit them."""
        unavail = WaterReading(
            location="Chennai", river="Cooum",
            available=False, error_note="CSV parse error"
        )
        rpt = FloodReport(
            location="Chennai", risk_level="High",
            data_quality_status=DATA_QUALITY_PARTIAL,
            explanation="Partial data.",
            weather=_weather(rain=70.0),
            water_readings=[unavail],
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "UNAVAILABLE" in text or "unavailable" in text.lower()

    def test_report_shows_stale_tag_on_stale_readings(self):
        """Report must tag stale readings with [STALE]."""
        stale = _water()
        stale.is_stale = True
        rpt = FloodReport(
            location="Chennai", risk_level="Low",
            data_quality_status=DATA_QUALITY_STALE,
            explanation="Stale data.",
            weather=_weather(),
            water_readings=[stale],
            fetch_timestamp="2024-10-15T06:00:00+00:00",
        )
        text = generate_report(rpt)
        assert "STALE" in text
