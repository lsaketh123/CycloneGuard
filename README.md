# 🌀 CycloneGuard

**AI-Powered Cyclone Disaster Management and Emergency Response System**

> Built for the IBM watsonx.ai Hackathon | Powered by IBM Granite

---

## Overview

CycloneGuard is a multi-agent AI system that helps communities prepare for, respond to, and recover from cyclone and flood disasters. It combines deterministic Python risk logic with IBM Granite AI explanations, real-time weather data, and a secure multi-page Streamlit interface.

**Three AI Agents:**

| Agent | Responsibility |
|-------|---------------|
| 🌊 **Flood Monitoring & Risk Assessment** | Fetches real-time weather data (Open-Meteo API), reads water levels, classifies flood risk deterministically, calls IBM Granite for plain-language explanations |
| 🆘 **Rescue Coordination** | Accepts rescue requests, scores priority (Python — no AI), queues to SQLite, requires human admin approval before assignment |
| 💬 **Emergency Assistance** | Answers cyclone safety questions via IBM Granite (ibm/granite-4-h-small); works fully offline with keyword-matched pre-written responses |

---

## Key Design Principles

- **Genuine rescue requests are never blocked or delayed by AI or guardrails.** Requests are saved to the database before Granite is called.
- **IBM Granite is for explanation only.** All risk classification and priority scoring uses deterministic Python code.
- **Full offline mode.** Every feature works without an IBM watsonx.ai API key.
- **No invented data.** Phone numbers, shelter addresses, and official advisories are never fabricated.
- **bcrypt-protected admin.** Plaintext passwords are never stored.
- **All simulated data is labelled SIMULATED** in every output.

---

## Architecture

```
app.py (Streamlit entry point)
│
├── pages/
│   ├── 1_Alerts_and_Risk_Map.py     — Flood risk, water levels, Folium map, alerts
│   ├── 2_Request_Rescue.py          — Rescue request form (never blocked by AI)
│   ├── 3_Emergency_Assistant.py     — IBM Granite chat + offline fallback
│   ├── 4_Shelters.py                — Relief shelter finder
│   ├── 5_Admin_Dashboard.py         — bcrypt-gated queue management
│   └── 6_Performance_Dashboard.py   — LLM metrics from JSONL log
│
├── agents/
│   ├── flood_agent.py               — FloodReport, run(), classify_risk_from_readings()
│   ├── rescue_agent.py              — submit_request(), score_priority(), validate_form()
│   ├── emergency_agent.py           — chat(), find_shelters(), get_contacts()
│   └── orchestrator.py              — Coordinates all three agents
│
├── utils/
│   ├── llm_client.py                — IBM Granite wrapper, retry, JSONL logging
│   ├── db.py                        — SQLite CRUD (parameterized queries only)
│   ├── auth.py                      — bcrypt hash/verify, check_admin()
│   ├── pii.py                       — PII masking before LLM/log
│   ├── prompts.py                   — Offline templates + LLM prompt builders
│   ├── offline_responses.py         — Keyword-matched static safety responses
│   └── metrics.py                   — LLM performance metrics from JSONL log
│
├── guardrails/
│   ├── input_guardrails.py          — Flags anomalies; never blocks requests
│   └── output_guardrails.py         — Sanitises invented phones; adds disclaimers
│
└── data/
    ├── water_levels.csv             — SIMULATED river water level data (10 rivers, 5 cities)
    ├── shelters.csv                 — SIMULATED registered shelters (16 shelters, 5 cities)
    ├── emergency_contacts.json      — Official DDMA/NDRF/IMD contacts
    ├── sample_alerts.json           — SIMULATED cyclone alerts
    └── imd_sources.json             — Official IMD/NDMA/NDRF URLs
```

---

## Risk Thresholds

| Risk Level | Condition |
|------------|-----------|
| **Severe** | Rainfall ≥ 100 mm/24h **OR** water level > danger level |
| **High** | Rainfall ≥ 65 mm/24h **OR** water level > warning level |
| **Moderate** | Rainfall ≥ 35 mm/24h |
| **Low** | All other conditions |

## Rescue Priority Scoring

| Factor | Points |
|--------|--------|
| Medical emergency | +40 |
| Elderly present | +20 |
| Children present | +15 |
| Group > 5 people | +10 |
| Severe flood risk | +10 |

**Labels:** Critical ≥70 | High 45–69 | Medium 20–44 | Low <20

---

## Setup

### Prerequisites

- Python 3.10+ (tested on 3.13)
- IBM watsonx.ai account (optional — offline mode works without it)

### Install

```bash
git clone https://github.com/lsaketh123/CycloneGuard.git
cd CycloneGuard
python -m venv .venv
.venv\Scripts\activate      # Windows
# source .venv/bin/activate  # macOS/Linux
pip install -r requirements.txt
```

### Configure

```bash
cp .env.example .env
```

Edit `.env`:

```env
WATSONX_API_KEY=your_ibm_cloud_api_key
WATSONX_PROJECT_ID=your_watsonx_project_id
WATSONX_URL=https://us-south.ml.cloud.ibm.com
ADMIN_PASSWORD_HASH=   # see below
```

**Generate admin password hash:**

```bash
python scripts/hash_password.py
```

Paste the printed hash into `ADMIN_PASSWORD_HASH` in `.env`.

### Run

```bash
streamlit run app.py
```

---

## Streamlit Cloud Deployment

1. Push to GitHub (after setting up secrets in Streamlit Cloud).
2. In Streamlit Cloud → App settings → Secrets, add:

```toml
WATSONX_API_KEY = "..."
WATSONX_PROJECT_ID = "..."
WATSONX_URL = "https://us-south.ml.cloud.ibm.com"
ADMIN_PASSWORD_HASH = "..."
```

> The app reads `st.secrets` first, then falls back to environment variables.

---

## Running Tests

```bash
python -m pytest tests/ -v
```

**340 tests** covering all agents, utilities, guardrails, and data integrity.

| Test file | Coverage |
|-----------|---------|
| `test_config_auth.py` | bcrypt, Settings, error message security |
| `test_llm_client.py` | IBM Granite wrapper, retry, JSONL logging |
| `test_sample_data.py` | Schema, SIMULATED labels, no invented phones |
| `test_flood_agent.py` | Risk thresholds, boundaries, stale/invalid/precautionary |
| `test_rescue_agent.py` | PII masking, DB CRUD, priority scoring, form validation |
| `test_emergency_agent.py` | Chat, offline responses, shelter finder, contacts |
| `test_orchestrator.py` | Multi-agent coordination, error isolation |
| `test_guardrails.py` | Input/output safety guardrails |
| `test_metrics.py` | LLM performance metrics |

---

## Security Notes

- API keys are **never** logged, never in error messages.
- All database queries use **parameterized SQL** (no SQL injection).
- PII (names, phone numbers) is **masked before any LLM call or log write**.
- Admin password uses **bcrypt** (never plaintext in `.env` or secrets).
- `.env` and `cycloneguard.db` are **gitignored**.
- Prompt injection is detected and flagged, but rescue requests are **never blocked**.

---

## Data Disclaimer

Water level data, shelter capacity, and sample alerts shown in this application are **SIMULATED** for demonstration purposes only.

For official information:
- Cyclone warnings: [mausam.imd.gov.in](https://mausam.imd.gov.in)
- Disaster management: [ndma.gov.in](https://ndma.gov.in)
- NDRF: [ndrf.gov.in](https://ndrf.gov.in)

**Emergency: ☎ 112** (India national emergency number)

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

*Built with IBM watsonx.ai (ibm/granite-4-h-small) | IBM Bob Hackathon 2026*
