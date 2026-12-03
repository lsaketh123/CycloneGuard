"""
app.py — CycloneGuard Streamlit entry point.

Navigation shell: defines sidebar and persistent emergency-contact panel.
Individual pages are in pages/. This file is the target for `streamlit run app.py`.
"""

import streamlit as st

st.set_page_config(
    page_title="CycloneGuard",
    page_icon="🌀",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ------------------------------------------------------------------
# Sidebar — persistent emergency contact panel + LLM status
# ------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.caption("AI-Powered Cyclone Disaster Management")
    st.divider()

    st.markdown("### 🆘 Emergency Contacts")
    st.error("**National Emergency: 112**")
    st.markdown(
        """
        | Service | Number |
        |---------|--------|
        | Police / Fire / Ambulance | **112** |
        | NDRF Helpline | **011-24363260** |
        | IMD Cyclone Warnings | [mausam.imd.gov.in](https://mausam.imd.gov.in) |
        | NDMA | [ndma.gov.in](https://ndma.gov.in) |
        """,
        unsafe_allow_html=False,
    )
    st.divider()

    # LLM status indicator
    try:
        from config import settings  # noqa: PLC0415
        if settings.llm_available:
            st.success("🟢 AI (Granite) — Online")
        else:
            st.warning("🔴 AI (Granite) — Offline mode")
    except Exception:  # noqa: BLE001
        st.warning("🔴 AI (Granite) — Offline mode")

    st.caption("⚠️ AI assessments are estimates only. Always follow official local authority instructions.")

# ------------------------------------------------------------------
# Home / landing content
# ------------------------------------------------------------------
st.title("🌀 CycloneGuard")
st.subheader("AI-Powered Cyclone Disaster Management and Emergency Response System")

st.markdown(
    """
    Use the sidebar to navigate between pages:

    | Page | Who | Description |
    |------|-----|-------------|
    | 🗺️ **Alerts & Risk Map** | Everyone | Real-time flood risk, water levels, interactive map |
    | 🆘 **Request Rescue** | Everyone | Submit a rescue request — never delayed by AI |
    | 💬 **Emergency Assistant** | Everyone | AI chat + 🔊 TTS + 🎙️ STT for safety guidance |
    | 🏠 **Shelters** | Everyone | Find nearest registered relief shelters |
    | 🙋 **My Requests** | Everyone | Check your rescue request status by ID |
    | 🔐 **Admin Dashboard** | Admin only | Manage rescue queue and approve assignments |
    | 📊 **Performance Dashboard** | Admin / Dev | LLM and agent metrics |
    """
)

st.info(
    "**Data Notice:** Water level data shown in this application is SIMULATED for demonstration. "
    "For official cyclone warnings, visit [mausam.imd.gov.in](https://mausam.imd.gov.in).",
    icon="ℹ️",
)
