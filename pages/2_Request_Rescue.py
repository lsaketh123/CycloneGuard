"""
pages/2_Request_Rescue.py — Rescue Request Submission page.

DESIGN RULES:
- Rescue request is NEVER blocked or delayed by guardrails or LLM failures.
- Form is validated with deterministic Python before DB write.
- Priority is scored in Python — Granite is optional for explanation only.
- Guardrail flags are logged but do not prevent submission.
- PII is masked before any log write.
"""
import streamlit as st
import streamlit.components.v1 as components
from agents.orchestrator import submit_rescue_request
from agents.flood_agent import LOCATION_COORDS
from guardrails.input_guardrails import check_rescue_form


def _speak(text: str):
    """Read text aloud via browser speechSynthesis — no API key, works offline."""
    safe = text.replace("\\", "\\\\").replace("`", "'").replace("\n", " ")[:400]
    components.html(
        f"""<script>
        (function(){{
            if (!window.speechSynthesis) return;
            window.speechSynthesis.cancel();
            var u = new SpeechSynthesisUtterance(`{safe}`);
            u.lang = 'en-IN'; u.rate = 0.95;
            window.speechSynthesis.speak(u);
        }})();
        </script>""",
        height=0,
    )

st.set_page_config(page_title="Request Rescue — CycloneGuard", page_icon="🆘", layout="wide")

with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.error("**National Emergency: ☎ 112**")
    st.markdown("NDRF: 011-24363260 | [IMD](https://mausam.imd.gov.in)")
    st.caption("⚠️ AI assessments are estimates only. Follow local authority instructions.")

st.title("🆘 Request Rescue")
st.markdown(
    "**Genuine rescue requests are never delayed by AI or guardrails.** "
    "Submit your request and responders will be notified immediately."
)
st.error("🚨 **If you are in immediate danger, call ☎ 112 NOW — do not wait to fill this form.**")

st.divider()

# ---------------------------------------------------------------------------
# Request form
# ---------------------------------------------------------------------------
with st.form("rescue_form", clear_on_submit=False):
    st.subheader("📋 Rescue Request Details")

    col1, col2 = st.columns(2)
    with col1:
        name = st.text_input("Your Name *", placeholder="Full name")
        phone = st.text_input("Mobile Number *", placeholder="10-digit Indian mobile (e.g. 9876543210)")
    with col2:
        location = st.selectbox("Location *", list(LOCATION_COORDS.keys()))
        people = st.number_input("Number of people", min_value=1, max_value=1000, value=1, step=1)

    col3, col4, col5 = st.columns(3)
    with col3:
        medical = st.checkbox("🏥 Medical emergency")
    with col4:
        elderly = st.checkbox("👴 Elderly persons present")
    with col5:
        children = st.checkbox("👶 Children present")

    description = st.text_area(
        "Describe your situation",
        placeholder="Describe your situation briefly. Do not include personal contact details here.",
        max_chars=300,
        height=100,
    )

    submitted = st.form_submit_button("🆘 Submit Rescue Request", use_container_width=True, type="primary")

# ---------------------------------------------------------------------------
# Handle submission
# ---------------------------------------------------------------------------
if submitted:
    form_data = {
        "name": name,
        "phone": phone,
        "location": location,
        "people": int(people),
        "medical": medical,
        "elderly": elderly,
        "children": children,
        "description": description,
    }

    # Run input guardrail (advisory only — does not block)
    guard = check_rescue_form(form_data)
    if guard.flags:
        # Log flags silently — user does not see guardrail internals
        st.session_state["last_rescue_flags"] = guard.flags

    # Submit via orchestrator
    with st.spinner("Submitting request…"):
        result = submit_rescue_request(form_data, location=location)

    if result.success:
        priority_colours = {
            "Critical": "🔴",
            "High": "🟠",
            "Medium": "🟡",
            "Low": "🟢",
        }
        emoji = priority_colours.get(result.priority_label, "ℹ️")
        confirm_msg = (
            f"Request submitted. ID {result.request_id}. "
            f"Priority: {result.priority_label}. "
            f"Rescue teams have been notified. If situation worsens, call 112 immediately."
        )
        st.success(
            f"✅ **Request submitted successfully!** (ID: {result.request_id})\n\n"
            f"Priority assigned: **{emoji} {result.priority_label}** (score: {result.priority_score}/100)\n\n"
            f"Rescue teams will be notified. While you wait: **call ☎ 112** if the situation worsens."
        )
        st.info(
            f"**What happens next:** Your request is now in the rescue queue. "
            f"An admin will review and approve team assignment. "
            f"Priority was assigned based on: medical need, vulnerability, group size, and local flood risk."
        )
        # 🔊 Read confirmation aloud
        _speak(confirm_msg)
        st.session_state.pop("last_rescue_flags", None)
    else:
        st.error(f"❌ Could not submit request: {result.message}")
        st.info("If you are in immediate danger, **call ☎ 112 immediately** — do not wait.")
        _speak("Request could not be submitted. Please call 112 immediately if you are in danger.")

# ---------------------------------------------------------------------------
# Priority scoring explanation (always visible)
# ---------------------------------------------------------------------------
with st.expander("ℹ️ How is priority determined?"):
    st.markdown(
        """
        Priority is scored automatically using Python (not AI) based on:

        | Factor | Points |
        |--------|--------|
        | Medical emergency | +40 |
        | Elderly persons present | +20 |
        | Children present | +15 |
        | Group of more than 5 people | +10 |
        | Severe flood risk at location | +10 |

        **Labels:** Critical ≥70 | High 45–69 | Medium 20–44 | Low <20

        IBM Granite AI is used only to generate a plain-language explanation after the
        request is safely saved — it cannot delay or block your request.
        """
    )
