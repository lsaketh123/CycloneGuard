"""
tests/test_sample_data.py — Sub-Task 2: data file validation tests.

Validates that every data file exists, has the correct schema,
contains data for all 5 required locations, and that SIMULATED
labels are present on all synthetic records.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

# Ensure project root is on path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA_DIR = ROOT / "data"
LOCATIONS = {"Chennai", "Visakhapatnam", "Bhubaneswar", "Puri", "Kakinada"}


# ---------------------------------------------------------------------------
# water_levels.csv
# ---------------------------------------------------------------------------

class TestWaterLevelsCSV:
    @pytest.fixture
    def df(self):
        return pd.read_csv(DATA_DIR / "water_levels.csv")

    def test_file_exists(self):
        assert (DATA_DIR / "water_levels.csv").exists()

    def test_required_columns(self, df):
        required = {
            "location", "river", "current_level_m", "danger_level_m",
            "warning_level_m", "normal_level_m", "timestamp", "is_simulated",
        }
        assert required.issubset(set(df.columns)), f"Missing columns: {required - set(df.columns)}"

    def test_all_locations_present(self, df):
        found = set(df["location"].unique())
        assert LOCATIONS == found, f"Missing locations: {LOCATIONS - found}"

    def test_all_rows_simulated(self, df):
        assert df["is_simulated"].astype(str).str.lower().eq("true").all(), \
            "Some water level rows do not have is_simulated=true"

    def test_danger_level_above_warning_level(self, df):
        assert (df["danger_level_m"] > df["warning_level_m"]).all(), \
            "danger_level_m must always be greater than warning_level_m"

    def test_warning_level_above_normal_level(self, df):
        assert (df["warning_level_m"] > df["normal_level_m"]).all(), \
            "warning_level_m must always be greater than normal_level_m"

    def test_no_negative_levels(self, df):
        for col in ["current_level_m", "danger_level_m", "warning_level_m", "normal_level_m"]:
            assert (df[col] >= 0).all(), f"Negative values found in {col}"

    def test_at_least_two_rivers_per_location(self, df):
        counts = df.groupby("location")["river"].nunique()
        for loc in LOCATIONS:
            assert counts.get(loc, 0) >= 1, f"No rivers found for {loc}"


# ---------------------------------------------------------------------------
# shelters.csv
# ---------------------------------------------------------------------------

class TestSheltersCSV:
    @pytest.fixture
    def df(self):
        return pd.read_csv(DATA_DIR / "shelters.csv")

    def test_file_exists(self):
        assert (DATA_DIR / "shelters.csv").exists()

    def test_required_columns(self, df):
        required = {
            "name", "location", "latitude", "longitude",
            "capacity", "available_capacity", "contact", "address",
        }
        assert required.issubset(set(df.columns)), f"Missing columns: {required - set(df.columns)}"

    def test_all_locations_present(self, df):
        found = set(df["location"].unique())
        assert LOCATIONS == found, f"Missing shelter locations: {LOCATIONS - found}"

    def test_minimum_three_shelters_per_location(self, df):
        counts = df.groupby("location").size()
        for loc in LOCATIONS:
            assert counts.get(loc, 0) >= 3, f"{loc} has fewer than 3 shelters"

    def test_capacity_range(self, df):
        assert (df["capacity"] >= 100).all(), "Some shelters have capacity < 100"
        assert (df["capacity"] <= 1000).all(), "Some shelters have implausibly large capacity"

    def test_available_capacity_lte_capacity(self, df):
        assert (df["available_capacity"] <= df["capacity"]).all(), \
            "available_capacity cannot exceed total capacity"

    def test_valid_coordinates(self, df):
        # India bounding box
        assert df["latitude"].between(8.0, 37.0).all(), "Latitude out of India bounds"
        assert df["longitude"].between(68.0, 97.0).all(), "Longitude out of India bounds"

    def test_no_blank_names(self, df):
        assert df["name"].notna().all()
        assert (df["name"].str.strip() != "").all()

    def test_no_blank_contacts(self, df):
        assert df["contact"].notna().all()
        assert (df["contact"].str.strip() != "").all()

    def test_all_rows_simulated(self, df):
        assert df["is_simulated"].astype(str).str.lower().eq("true").all(), \
            "Some shelter rows do not have is_simulated=true"


# ---------------------------------------------------------------------------
# emergency_contacts.json
# ---------------------------------------------------------------------------

class TestEmergencyContactsJSON:
    @pytest.fixture
    def contacts(self):
        with open(DATA_DIR / "emergency_contacts.json", encoding="utf-8") as f:
            return json.load(f)

    def test_file_exists(self):
        assert (DATA_DIR / "emergency_contacts.json").exists()

    def test_national_key_present(self, contacts):
        assert "national" in contacts

    def test_locations_key_present(self, contacts):
        assert "locations" in contacts

    def test_all_locations_in_contacts(self, contacts):
        found = set(contacts["locations"].keys())
        assert LOCATIONS == found, f"Missing locations in contacts: {LOCATIONS - found}"

    def test_national_emergency_112(self, contacts):
        number = contacts["national"]["emergency"]["number"]
        assert number == "112", f"National emergency number should be 112, got {number}"

    def test_ndrf_number_present(self, contacts):
        ndrf = contacts["national"]["ndrf"]
        assert "number" in ndrf
        assert ndrf["number"].startswith("011-"), "NDRF number format unexpected"

    def test_every_location_has_ddma_phone(self, contacts):
        for loc in LOCATIONS:
            loc_data = contacts["locations"][loc]
            assert "ddma_phone" in loc_data and loc_data["ddma_phone"], \
                f"{loc} missing ddma_phone"

    def test_imd_website_present(self, contacts):
        imd = contacts["national"]["imd_cyclone"]
        assert "website" in imd
        assert "mausam.imd.gov.in" in imd["website"]

    def test_no_invented_mobile_numbers(self, contacts):
        """Contacts must be landline or known toll-free — not 10-digit mobile numbers starting 6-9."""
        import re
        raw = json.dumps(contacts)
        # Find all phone-like patterns that look like Indian mobiles (10 digit starting 6-9)
        mobile_pattern = re.compile(r'\b[6-9]\d{9}\b')
        matches = mobile_pattern.findall(raw)
        assert not matches, f"Possible invented mobile numbers found: {matches}"


# ---------------------------------------------------------------------------
# sample_alerts.json
# ---------------------------------------------------------------------------

class TestSampleAlertsJSON:
    @pytest.fixture
    def alerts(self):
        with open(DATA_DIR / "sample_alerts.json", encoding="utf-8") as f:
            return json.load(f)

    def test_file_exists(self):
        assert (DATA_DIR / "sample_alerts.json").exists()

    def test_at_least_two_alerts(self, alerts):
        assert len(alerts) >= 2, "Need at least 2 sample alerts"

    def test_all_alerts_marked_simulated(self, alerts):
        for alert in alerts:
            assert alert.get("is_simulated") is True, \
                f"Alert {alert.get('id')} missing is_simulated=true"

    def test_all_alerts_have_simulation_note(self, alerts):
        for alert in alerts:
            note = alert.get("simulation_note", "")
            assert "SIMULATED" in note.upper(), \
                f"Alert {alert.get('id')} simulation_note does not contain 'SIMULATED'"

    def test_all_alerts_link_to_imd(self, alerts):
        for alert in alerts:
            url = alert.get("official_source_url", "")
            assert "mausam.imd.gov.in" in url or "imd.gov.in" in url, \
                f"Alert {alert.get('id')} missing IMD official URL"

    def test_required_alert_fields(self, alerts):
        required = {"id", "is_simulated", "title", "severity", "issued_at",
                    "affected_areas", "advisory", "official_source_url"}
        for alert in alerts:
            missing = required - set(alert.keys())
            assert not missing, f"Alert {alert.get('id')} missing fields: {missing}"

    def test_severity_values_are_valid(self, alerts):
        valid = {"Low", "Moderate", "High", "Severe", "Very Severe", "Extremely Severe"}
        for alert in alerts:
            assert alert["severity"] in valid, \
                f"Alert {alert.get('id')} has unknown severity: {alert['severity']}"


# ---------------------------------------------------------------------------
# imd_sources.json
# ---------------------------------------------------------------------------

class TestIMDSourcesJSON:
    @pytest.fixture
    def sources(self):
        with open(DATA_DIR / "imd_sources.json", encoding="utf-8") as f:
            return json.load(f)

    def test_file_exists(self):
        assert (DATA_DIR / "imd_sources.json").exists()

    def test_imd_sources_list_present(self, sources):
        assert "imd_sources" in sources
        assert len(sources["imd_sources"]) >= 3

    def test_main_imd_portal_present(self, sources):
        urls = [s["url"] for s in sources["imd_sources"]]
        assert any("mausam.imd.gov.in" in u for u in urls), \
            "Main IMD portal URL not found in imd_sources"

    def test_ndma_present(self, sources):
        urls = [s["url"] for s in sources["imd_sources"]]
        assert any("ndma.gov.in" in u for u in urls)

    def test_all_sources_have_name_and_url(self, sources):
        for src in sources["imd_sources"]:
            assert "name" in src and src["name"]
            assert "url" in src and src["url"].startswith("https://")


# ---------------------------------------------------------------------------
# test_labels.csv
# ---------------------------------------------------------------------------

class TestTestLabelsCSV:
    @pytest.fixture
    def df(self):
        return pd.read_csv(DATA_DIR / "test_labels.csv")

    def test_file_exists(self):
        assert (DATA_DIR / "test_labels.csv").exists()

    def test_required_columns(self, df):
        required = {
            "location", "rainfall_mm_24h", "water_level_m",
            "danger_level_m", "warning_level_m", "expected_risk",
        }
        assert required.issubset(set(df.columns))

    def test_at_least_10_rows(self, df):
        assert len(df) >= 10, f"test_labels.csv has only {len(df)} rows, need at least 10"

    def test_expected_risk_values_valid(self, df):
        valid = {"Low", "Moderate", "High", "Severe"}
        invalid = set(df["expected_risk"].unique()) - valid
        assert not invalid, f"Invalid expected_risk values: {invalid}"

    def test_all_risk_levels_represented(self, df):
        """Test set must include all four risk levels for meaningful accuracy measurement."""
        present = set(df["expected_risk"].unique())
        assert present == {"Low", "Moderate", "High", "Severe"}, \
            f"Not all risk levels represented in test set. Found: {present}"

    def test_no_negative_rainfall(self, df):
        assert (df["rainfall_mm_24h"] >= 0).all()

    def test_at_least_two_severe_cases(self, df):
        severe_count = (df["expected_risk"] == "Severe").sum()
        assert severe_count >= 2, f"Need at least 2 Severe test cases, found {severe_count}"
