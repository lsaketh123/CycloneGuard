"""
pages/5_Admin_Dashboard.py — Admin Rescue Queue Management page.

DESIGN RULES:
- bcrypt-verified password gate — no plaintext passwords.
- Admin must EXPLICITLY approve every rescue assignment (no auto-approve).
- Sorted queue: Critical first, then High, Medium, Low.
- Pending-approval items highlighted.
- Status change requires admin confirmation.
- Audit log view available.
- Session expires after 30 minutes of inactivity.
"""
import streamlit as st
from datetime import datetime, timezone, timedelta
from utils.auth import check_admin
from utils.db import (
    get_all_requests, update_status, approve_assignment,
    override_priority, get_request_by_id,
)
from agents.rescue_agent import score_priority, VALID_STATUSES

st.set_page_config(page_title="Admin Dashboard — CycloneGuard", page_icon="🔐", layout="wide")

with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.error("**National Emergency: ☎ 112**")
    st.markdown("NDRF: 011-24363260 | [IMD](https://mausam.imd.gov.in)")
    st.caption("⚠️ AI assessments are estimates only. Follow local authority instructions.")

st.title("🔐 Admin Dashboard — Rescue Queue Management")

# ---------------------------------------------------------------------------
# Session management
# ---------------------------------------------------------------------------
SESSION_TIMEOUT = timedelta(minutes=30)

def _is_admin_session_valid() -> bool:
    if not st.session_state.get("admin_logged_in"):
        return False
    last = st.session_state.get("admin_last_active")
    if not last:
        return False
    if datetime.now(timezone.utc) - last > SESSION_TIMEOUT:
        st.session_state["admin_logged_in"] = False
        return False
    return True

def _refresh_session():
    st.session_state["admin_last_active"] = datetime.now(timezone.utc)

# ---------------------------------------------------------------------------
# Login gate
# ---------------------------------------------------------------------------
if not _is_admin_session_valid():
    st.info("This page requires admin authentication.")
    with st.form("admin_login"):
        password = st.text_input("Admin password", type="password")
        login_btn = st.form_submit_button("Login", use_container_width=True)
    if login_btn:
        if check_admin(password):
            st.session_state["admin_logged_in"] = True
            st.session_state["admin_last_active"] = datetime.now(timezone.utc)
            st.rerun()
        else:
            st.error("❌ Invalid password.")
    st.stop()

_refresh_session()

# ---------------------------------------------------------------------------
# Admin controls
# ---------------------------------------------------------------------------
col_h, col_logout = st.columns([6, 1])
with col_h:
    st.success("✅ Authenticated as Admin")
with col_logout:
    if st.button("Logout", use_container_width=True):
        st.session_state["admin_logged_in"] = False
        st.rerun()

# Refresh queue
if st.button("🔄 Refresh Queue", use_container_width=False):
    st.rerun()

queue = get_all_requests()
if not queue:
    st.info("No rescue requests in the queue.")
    st.stop()

# ---------------------------------------------------------------------------
# Summary metrics
# ---------------------------------------------------------------------------
total = len(queue)
by_label = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
pending_approval = 0
for r in queue:
    by_label[r.get("priority_label", "Low")] = by_label.get(r.get("priority_label", "Low"), 0) + 1
    if r.get("status") == "Pending Approval":
        pending_approval += 1

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total Requests", total)
c2.metric("🔴 Critical", by_label["Critical"])
c3.metric("🟠 High", by_label["High"])
c4.metric("⏳ Pending Approval", pending_approval)
c5.metric("✅ Rescued", sum(1 for r in queue if r.get("status") == "Rescued"))

st.divider()

# ---------------------------------------------------------------------------
# Request table with action buttons
# ---------------------------------------------------------------------------
st.subheader("📋 Rescue Queue")
st.caption("Sorted by priority score (highest first). Pending Approval items are highlighted.")

LABEL_EMOJI = {"Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "🟢"}
STATUS_COLOURS = {
    "Pending": "#777",
    "Pending Approval": "#cc6600",
    "Assigned": "#1a7a3a",
    "Rescued": "#0055cc",
}

for row in queue:
    rid = row["id"]
    label = row.get("priority_label", "Low")
    status = row.get("status", "Pending")
    emoji = LABEL_EMOJI.get(label, "ℹ️")
    is_pending_approval = (status == "Pending Approval")

    border_style = "border: 2px solid #cc6600;" if is_pending_approval else ""

    with st.container(border=True):
        col_id, col_loc, col_pri, col_status, col_actions = st.columns([1, 2, 2, 2, 3])

        with col_id:
            st.markdown(f"**#{rid}**")
            st.caption(row.get("created_at", "")[:16])
        with col_loc:
            st.markdown(f"📍 {row.get('location', 'Unknown')}")
            st.caption(f"👥 {row.get('people', 1)} people")
        with col_pri:
            st.markdown(f"{emoji} **{label}** ({row.get('priority_score', 0)} pts)")
            flags = []
            if row.get("medical"):
                flags.append("🏥 Medical")
            if row.get("elderly"):
                flags.append("👴 Elderly")
            if row.get("children"):
                flags.append("👶 Children")
            if flags:
                st.caption(" | ".join(flags))
        with col_status:
            st.markdown(f"**{status}**")
            if row.get("security_flag"):
                st.caption(f"⚠️ Flag: {row['security_flag']}")
        with col_actions:
            if status == "Pending":
                if st.button("→ Pending Approval", key=f"pa_{rid}", help="Mark for admin approval"):
                    update_status(rid, "Pending Approval", actor="admin")
                    st.rerun()
            elif status == "Pending Approval":
                col_a1, col_a2 = st.columns(2)
                with col_a1:
                    if st.button("✅ Approve", key=f"approve_{rid}", type="primary"):
                        approve_assignment(rid, "Approved by admin")
                        st.rerun()
                with col_a2:
                    if st.button("🔙 Revert", key=f"revert_{rid}"):
                        update_status(rid, "Pending", actor="admin")
                        st.rerun()
            elif status == "Assigned":
                if st.button("🏁 Mark Rescued", key=f"rescued_{rid}"):
                    update_status(rid, "Rescued", actor="admin")
                    st.rerun()

        # Granite reason (expandable)
        if row.get("granite_reason"):
            with st.expander("📋 AI Priority Explanation"):
                st.caption(row["granite_reason"])

# ---------------------------------------------------------------------------
# Override priority section
# ---------------------------------------------------------------------------
st.divider()
with st.expander("⚙️ Override Priority (Admin)"):
    st.warning("Override changes the priority score and label. Provide a reason.")
    ids = [r["id"] for r in queue]
    override_id = st.selectbox("Request ID to override", ids, key="override_id")
    new_score = st.number_input("New priority score", min_value=0, max_value=100, value=50, key="new_score")
    new_label = st.selectbox("New label", ["Low", "Medium", "High", "Critical"], key="new_label")
    override_reason = st.text_input("Reason for override", key="override_reason")
    if st.button("Apply Override", key="apply_override"):
        if override_reason.strip():
            override_priority(override_id, int(new_score), new_label, override_reason, "admin")
            st.success(f"Priority overridden for request #{override_id}.")
            st.rerun()
        else:
            st.error("A reason is required for priority override.")

# ---------------------------------------------------------------------------
# Audit log view
# ---------------------------------------------------------------------------
st.divider()
with st.expander("📜 Audit Log (All Requests)"):
    import pandas as pd
    df = pd.DataFrame(queue)
    display_cols = ["id", "location", "people", "priority_label", "priority_score",
                    "status", "created_at", "updated_at", "assigned_by", "security_flag"]
    available_cols = [c for c in display_cols if c in df.columns]
    st.dataframe(df[available_cols], use_container_width=True)
