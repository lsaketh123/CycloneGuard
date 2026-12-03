"""
pages/4_Shelters.py — Registered Relief Shelters page.

Shows shelters by location from data/shelters.csv.
All data marked SIMULATED. Never invents shelter details.
Folium map shown if streamlit-folium is installed.
"""
import streamlit as st
from agents.emergency_agent import find_shelters, get_contacts
from agents.flood_agent import LOCATION_COORDS

st.set_page_config(page_title="Shelters — CycloneGuard", page_icon="🏠", layout="wide")

with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.error("**National Emergency: ☎ 112**")
    st.markdown("NDRF: 011-24363260 | [IMD](https://mausam.imd.gov.in)")
    st.caption("⚠️ AI assessments are estimates only. Follow local authority instructions.")

st.title("🏠 Relief Shelters")
st.warning(
    "⚠️ **SIMULATED DATA:** Shelter data is for demonstration. "
    "For official registered shelters, contact your District Disaster Management Authority (DDMA)."
)
st.divider()

col1, col2 = st.columns([3, 1])
with col1:
    location = st.selectbox("Select your location", list(LOCATION_COORDS.keys()))
with col2:
    max_results = st.number_input("Max shelters to show", min_value=1, max_value=10, value=4)

shelters = find_shelters(location, max_results=int(max_results))
contacts = get_contacts(location)

# ---------------------------------------------------------------------------
# Local emergency contacts
# ---------------------------------------------------------------------------
if "local" in contacts:
    local = contacts["local"]
    st.subheader(f"📞 Emergency Contacts — {location}")
    c1, c2, c3 = st.columns(3)
    c1.metric("DDMA Helpline", local.get("ddma_phone", "N/A"))
    c2.metric("State Control Room", local.get("state_control_room", "1070"))
    c3.metric("National Emergency", "112")

st.divider()

# ---------------------------------------------------------------------------
# Shelter cards + map
# ---------------------------------------------------------------------------
if not shelters:
    st.info(f"No registered shelters found for {location}. Contact your local DDMA for official shelter information.")
else:
    st.subheader(f"🏠 Registered Shelters in {location}")

    # Folium map
    try:
        import folium
        from streamlit_folium import st_folium  # type: ignore

        coords = LOCATION_COORDS.get(location, (20.0, 85.0))
        m = folium.Map(location=coords, zoom_start=12, tiles="CartoDB positron")
        for s in shelters:
            folium.Marker(
                location=(s.latitude, s.longitude),
                tooltip=f"{s.name} — Capacity: {s.available_capacity}/{s.capacity}",
                popup=folium.Popup(
                    f"<b>{s.name}</b><br>{s.address}<br>☎ {s.contact}", max_width=250
                ),
                icon=folium.Icon(color="blue", icon="home"),
            ).add_to(m)
        st.subheader("📍 Shelter Map")
        st_folium(m, width=700, height=400)
    except ImportError:
        pass

    # Shelter cards
    for s in shelters:
        with st.container(border=True):
            col_a, col_b, col_c = st.columns([3, 1, 1])
            with col_a:
                st.markdown(f"**🏠 {s.name}**")
                st.caption(f"📍 {s.address}")
            with col_b:
                occupancy_pct = int((1 - s.available_capacity / max(s.capacity, 1)) * 100)
                st.metric("Available", f"{s.available_capacity}/{s.capacity}")
            with col_c:
                st.metric("Contact", s.contact)
            if s.distance_km > 0:
                st.caption(f"Distance: {s.distance_km:.1f} km")
            if s.is_simulated:
                st.caption("⚠️ SIMULATED DATA — Verify with local DDMA before use.")

# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.divider()
st.markdown(
    "**To find official government shelters:** Contact your District Collector's Office, "
    "DDMA, or call ☎ 112. This app shows registered demonstration data only."
)
