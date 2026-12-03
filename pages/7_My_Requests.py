"""
pages/7_My_Requests.py — Public User Dashboard.

No login required. Users look up their own rescue request by ID.
Shows: status, priority, timeline, what to do next.
PII is never shown (stored masked). No admin features here.
"""
import streamlit as st
import streamlit.components.v1 as components
from utils.db import get_request_by_id, init_db

st.set_page_config(page_title="My Requests — CycloneGuard", page_icon="🙋", layout="wide")

with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.error("**National Emergency: ☎ 112**")
    st.markdown("NDRF: 011-24363260 | [IMD](https://mausam.imd.gov.in)")
    st.caption("⚠️ AI assessments are estimates only. Follow local authority instructions.")

st.title("🙋 My Rescue Request Status")
st.markdown(
    "Enter your **Request ID** (given when you submitted) to check your request status. "
    "No login required."
)
st.error("🚨 **If you are still in danger, call ☎ 112 NOW — do not wait for this page.**")
st.divider()

# ---------------------------------------------------------------------------
# TTS helper
# ---------------------------------------------------------------------------
def _speak(text: str):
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

# ---------------------------------------------------------------------------
# Request ID lookup form
# ---------------------------------------------------------------------------
init_db()

col1, col2 = st.columns([2, 1])
with col1:
    request_id = st.number_input(
        "Your Request ID", min_value=1, step=1, value=1,
        help="This was shown on screen when you submitted your rescue request.",
    )
with col2:
    st.markdown("<br>", unsafe_allow_html=True)
    lookup = st.button("🔍 Check Status", use_container_width=True, type="primary")

# ---------------------------------------------------------------------------
# Display result
# ---------------------------------------------------------------------------
if lookup:
    row = get_request_by_id(int(request_id))

    if not row:
        st.error(f"❌ No request found with ID **{request_id}**.")
        st.info(
            "If you just submitted, please allow a few seconds and try again. "
            "If you need help urgently, **call ☎ 112 immediately**."
        )
    else:
        status = row.get("status", "Unknown")
        label = row.get("priority_label", "Low")
        score = row.get("priority_score", 0)
        location = row.get("location", "Unknown")
        created = row.get("created_at", "")[:19].replace("T", " ")
        updated = row.get("updated_at", "")[:19].replace("T", " ")

        STATUS_STEPS = ["Pending", "Pending Approval", "Assigned", "Rescued"]
        STATUS_EMOJI = {
            "Pending": "🕐",
            "Pending Approval": "👀",
            "Assigned": "🚁",
            "Rescued": "✅",
        }
        LABEL_EMOJI = {"Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "🟢"}
        STATUS_COLOUR = {
            "Pending": "#777",
            "Pending Approval": "#cc6600",
            "Assigned": "#1a7a3a",
            "Rescued": "#0055cc",
        }

        # Banner
        colour = STATUS_COLOUR.get(status, "#555")
        st.markdown(
            f"""<div style="background:{colour};color:white;padding:14px 20px;
            border-radius:8px;font-size:1.2rem;font-weight:bold;margin-bottom:10px;">
            {STATUS_EMOJI.get(status, "ℹ️")} Request #{request_id} — Status: {status}
            </div>""",
            unsafe_allow_html=True,
        )

        # Metrics row
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Status", f"{STATUS_EMOJI.get(status,'')} {status}")
        c2.metric("Priority", f"{LABEL_EMOJI.get(label,'')} {label}")
        c3.metric("Location", location)
        c4.metric("Priority Score", f"{score}/100")

        st.caption(f"Submitted: {created} UTC | Last updated: {updated} UTC")

        # Progress bar / step indicator
        st.subheader("📋 Request Progress")
        try:
            current_step = STATUS_STEPS.index(status)
        except ValueError:
            current_step = 0

        step_cols = st.columns(len(STATUS_STEPS))
        for i, (col, step) in enumerate(zip(step_cols, STATUS_STEPS)):
            with col:
                if i < current_step:
                    st.markdown(
                        f'<div style="text-align:center;padding:8px;background:#1a7a3a;'
                        f'color:white;border-radius:6px;font-size:0.85rem;">✅ {step}</div>',
                        unsafe_allow_html=True,
                    )
                elif i == current_step:
                    st.markdown(
                        f'<div style="text-align:center;padding:8px;background:{colour};'
                        f'color:white;border-radius:6px;font-size:0.85rem;font-weight:bold;">'
                        f'{STATUS_EMOJI.get(step,"")} {step} ◀</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        f'<div style="text-align:center;padding:8px;background:#e5e7eb;'
                        f'color:#777;border-radius:6px;font-size:0.85rem;">⬜ {step}</div>',
                        unsafe_allow_html=True,
                    )

        st.divider()

        # What to do next
        st.subheader("ℹ️ What this means")
        GUIDANCE = {
            "Pending": (
                "Your request has been received and is in the queue. "
                "An admin will review it shortly. **Keep your phone accessible.**\n\n"
                "🚨 If the situation becomes life-threatening, **call ☎ 112 immediately** — do not wait."
            ),
            "Pending Approval": (
                "Your request is under review by the rescue coordination team. "
                "A team is being assigned. **Stay in a safe location** and keep your phone accessible.\n\n"
                "🚨 If the situation worsens, **call ☎ 112 immediately**."
            ),
            "Assigned": (
                "✅ **A rescue team has been assigned to your request!** "
                "They are on their way. Stay visible and in a safe location if possible.\n\n"
                "Signal from the highest point of the building if water is rising. "
                "🚨 **Call ☎ 112 if you need immediate help** before the team arrives."
            ),
            "Rescued": (
                "✅ **This request has been marked as Rescued.** "
                "If you have been safely evacuated, please follow instructions from local authorities.\n\n"
                "If this is incorrect or you still need help, **call ☎ 112 immediately**."
            ),
        }
        guidance_text = GUIDANCE.get(status, "Contact your local DDMA or call ☎ 112 for help.")
        st.markdown(guidance_text)

        # Granite AI reason (if available)
        if row.get("granite_reason"):
            with st.expander("🤖 AI Priority Explanation"):
                st.caption(row["granite_reason"])
                st.caption("Generated by IBM Granite AI — advisory only.")

        # TTS — read status aloud
        tts_msg = (
            f"Request {request_id}. Status: {status}. Priority: {label}. "
            + GUIDANCE.get(status, "")[:200]
        )
        _speak(tts_msg)

        # Footer links
        st.divider()
        col_a, col_b = st.columns(2)
        with col_a:
            st.page_link("pages/2_Request_Rescue.py", label="🆘 Submit a new rescue request")
        with col_b:
            st.page_link("pages/3_Emergency_Assistant.py", label="💬 Ask the Emergency AI Assistant")

# ---------------------------------------------------------------------------
# Help section
# ---------------------------------------------------------------------------
st.divider()
with st.expander("❓ What do the statuses mean?"):
    st.markdown(
        """
        | Status | Meaning |
        |--------|---------|
        | 🕐 **Pending** | Received — awaiting admin review |
        | 👀 **Pending Approval** | Under review — team being selected |
        | 🚁 **Assigned** | Rescue team is on the way |
        | ✅ **Rescued** | Rescue completed |

        **Priority labels** are assigned by our system based on medical urgency, group vulnerability,
        and local flood risk. They cannot be changed by users — contact your local DDMA if you believe
        your situation requires urgent escalation.

        🚨 **In all cases: if you are in immediate danger, call ☎ 112 — do not wait.**
        """
    )
