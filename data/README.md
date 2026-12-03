# CycloneGuard Sample Data

## ⚠️ Important Notice

**All data in this folder is SIMULATED for demonstration purposes only.**

Water level readings, cyclone alerts, and rainfall values are **not real measurements**. They are synthetic data designed to demonstrate the CycloneGuard application.

**For official, real-time information:**
- Cyclone warnings: [mausam.imd.gov.in](https://mausam.imd.gov.in)
- RSMC advisories: [rsmcnewdelhi.imd.gov.in](https://rsmcnewdelhi.imd.gov.in)
- National disaster authority: [ndma.gov.in](https://ndma.gov.in)

---

## Files

### `water_levels.csv`
Simulated river water level measurements for 5 Indian coastal cities.

| Column | Type | Description |
|--------|------|-------------|
| `location` | string | City name |
| `river` | string | River name |
| `current_level_m` | float | SIMULATED current water level in metres |
| `danger_level_m` | float | Official danger threshold (CWC reference values) |
| `warning_level_m` | float | Official warning threshold (CWC reference values) |
| `normal_level_m` | float | Normal dry-season level |
| `timestamp` | ISO 8601 | Timestamp of simulated reading |
| `is_simulated` | bool | Always `true` |
| `source_note` | string | Disclaimer text |

**Rivers covered:** Cooum, Adyar (Chennai) · Sarada, Gosthani (Visakhapatnam) · Mahanadi, Kuakhai (Bhubaneswar) · Daya, Bhargavi (Puri) · Godavari, Koringa (Kakinada)

---

### `shelters.csv`
List of registered relief shelters across all 5 locations. Shelter names and addresses are based on government schools and community halls in each district. Contact numbers are official district DDMA/collector numbers — **not invented**.

| Column | Type | Description |
|--------|------|-------------|
| `name` | string | Shelter name |
| `location` | string | City |
| `latitude` | float | Approximate latitude |
| `longitude` | float | Approximate longitude |
| `capacity` | int | Total capacity (persons) |
| `available_capacity` | int | SIMULATED available capacity |
| `contact` | string | Official district contact number |
| `address` | string | Postal address |
| `is_simulated` | bool | Always `true` |

**Minimum 3 shelters per location · 16 shelters total**

---

### `emergency_contacts.json`
National and location-specific emergency contacts. National numbers (112, NDRF, IMD, NDMA) are official. District DDMA and collector numbers are sourced from public government records.

**Structure:**
```
{
  "national": { emergency, ndrf, imd_cyclone, ndma, coast_guard },
  "locations": {
    "Chennai": { ddma_phone, collector_office, state_control_room, imd_regional, ... },
    "Visakhapatnam": { ... },
    "Bhubaneswar": { ... },
    "Puri": { ... },
    "Kakinada": { ... }
  }
}
```

---

### `sample_alerts.json`
Three SIMULATED cyclone/flood alerts in IMD bulletin format. Each entry has `"is_simulated": true` and links to official sources. **Do not present these as real alerts.**

---

### `imd_sources.json`
Static list of official IMD, NDMA, OSDMA, AP SDMA, and NDRF URLs. Used by the UI to show "Check official sources" links. No data is fetched from these URLs by CycloneGuard.

---

### `test_labels.csv`
10 labelled test cases for flood risk classification accuracy measurement (used by the Performance Dashboard). Each row contains input features and the expected risk level.

| Column | Description |
|--------|-------------|
| `location` | City |
| `river` | River |
| `rainfall_mm_24h` | 24-hour rainfall in mm |
| `wind_speed_kmh` | Wind speed in km/h |
| `water_level_m` | Water level in metres |
| `danger_level_m` | River danger level |
| `warning_level_m` | River warning level |
| `expected_risk` | Ground truth: `Low / Moderate / High / Severe` |
| `notes` | Explanation of the test case |

---

## Risk Classification Logic (for reference)

The flood risk classification thresholds used in this application:

| Risk Level | Condition |
|------------|-----------|
| **Severe** | Rainfall ≥ 100mm/24h **OR** water level > danger level |
| **High** | Rainfall ≥ 65mm/24h **OR** water level > warning level |
| **Moderate** | Rainfall ≥ 35mm/24h |
| **Low** | All other conditions |

These thresholds are configurable in `config.py`.

---

## Data Sources

| Data Type | Source | Real or Simulated |
|-----------|--------|-------------------|
| Water levels | SIMULATED | ⚠️ SIMULATED |
| Shelter capacities | SIMULATED | ⚠️ SIMULATED |
| Cyclone alerts | SIMULATED | ⚠️ SIMULATED |
| Emergency phone numbers | Official government records | ✅ Official |
| IMD URLs | Official IMD website | ✅ Official |
| Weather forecast | Open-Meteo API (live) | ✅ Real-time (fetched at runtime) |
