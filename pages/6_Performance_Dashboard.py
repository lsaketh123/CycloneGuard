"""
pages/6_Performance_Dashboard.py — LLM and Agent Performance Metrics page.

Reads from logs/llm_calls.jsonl.
Shows: total calls, success/fallback rates, avg latency, per-agent breakdown,
recent call log.
"""
import streamlit as st
from utils.metrics import load_metrics

st.set_page_config(page_title="Performance Dashboard — CycloneGuard", page_icon="📊", layout="wide")

with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.error("**National Emergency: ☎ 112**")
    st.markdown("NDRF: 011-24363260 | [IMD](https://mausam.imd.gov.in)")
    st.caption("⚠️ AI assessments are estimates only. Follow local authority instructions.")

st.title("📊 Performance Dashboard")
st.caption("IBM Granite LLM usage metrics — read from logs/llm_calls.jsonl")

if st.button("🔄 Refresh Metrics"):
    st.rerun()

# ---------------------------------------------------------------------------
# Load metrics
# ---------------------------------------------------------------------------
metrics = load_metrics(last_n=100)

if not metrics.log_path_exists:
    st.info("No LLM call log found. Run the system to generate data.")
    st.stop()

if metrics.total_calls == 0:
    st.info("Log file exists but contains no entries yet. Use the system to generate call data.")
    st.stop()

# ---------------------------------------------------------------------------
# Top-level KPIs
# ---------------------------------------------------------------------------
st.subheader("🔢 Overall Metrics")
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Total LLM Calls", metrics.total_calls)
c2.metric("✅ Success Rate", f"{metrics.success_rate}%")
c3.metric("📴 Fallback Rate", f"{metrics.fallback_rate}%")
c4.metric("⚠️ Errors", metrics.error_calls)
c5.metric("⏱ Avg Latency", f"{metrics.avg_latency_ms:.0f} ms")

st.divider()

# ---------------------------------------------------------------------------
# Per-agent breakdown
# ---------------------------------------------------------------------------
if metrics.per_agent:
    st.subheader("🤖 Per-Agent Breakdown")
    agent_rows = []
    for agent, am in sorted(metrics.per_agent.items()):
        agent_rows.append({
            "Agent": agent,
            "Total Calls": am.total_calls,
            "Success Rate %": am.success_rate,
            "Fallback Rate %": am.fallback_rate,
            "Avg Latency (ms)": am.avg_latency_ms,
        })
    st.dataframe(agent_rows, use_container_width=True)

st.divider()

# ---------------------------------------------------------------------------
# Charts using Streamlit native
# ---------------------------------------------------------------------------
if metrics.total_calls > 0:
    col_chart1, col_chart2 = st.columns(2)

    with col_chart1:
        st.subheader("📈 Call Outcomes")
        import pandas as pd
        outcome_df = pd.DataFrame({
            "Outcome": ["Successful", "Fallback", "Error"],
            "Count": [metrics.successful_calls, metrics.fallback_calls, metrics.error_calls],
        })
        st.bar_chart(outcome_df.set_index("Outcome"))

    with col_chart2:
        st.subheader("⏱ Avg Latency by Agent")
        if metrics.per_agent:
            latency_df = pd.DataFrame([
                {"Agent": a, "Avg Latency (ms)": m.avg_latency_ms}
                for a, m in metrics.per_agent.items()
            ])
            st.bar_chart(latency_df.set_index("Agent"))

st.divider()

# ---------------------------------------------------------------------------
# Recent call log
# ---------------------------------------------------------------------------
st.subheader("📜 Recent LLM Calls (newest first)")
if metrics.recent_calls:
    display_rows = []
    for entry in metrics.recent_calls[:50]:
        display_rows.append({
            "Timestamp": entry.get("timestamp", "")[:19],
            "Agent": entry.get("agent_hint", "unknown"),
            "Fallback": "📴 Yes" if entry.get("fallback_used") else "✅ No",
            "Latency (ms)": entry.get("latency_ms", 0),
            "Error": "⚠️ " + str(entry.get("error_type", ""))[:40] if entry.get("error_type") else "",
            "Tokens": f"{entry.get('tokens_out', entry.get('tokens_used', '—'))}",
        })
    st.dataframe(display_rows, use_container_width=True)
else:
    st.info("No recent calls to display.")

st.divider()
st.caption(
    "⚠️ API keys and PII are never stored in the log. "
    "Log is gitignored. Data reflects this session's usage only."
)
