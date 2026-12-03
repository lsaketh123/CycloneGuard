"""
pages/3_Emergency_Assistant.py — Emergency AI Chat Assistant page.

Features:
- IBM Granite AI chat with full offline fallback
- 🔊 Text-to-Speech: speaks assistant responses aloud (browser-native, no API key)
- 🎙️ Speech-to-Text: lets users speak instead of type (browser-native, no API key)
- Working suggestion buttons (auto-submit via session state)
- 112 always visible
- Emergency messages show Rescue button
"""
import streamlit as st
import streamlit.components.v1 as components
from agents.orchestrator import answer_emergency_question
from agents.flood_agent import LOCATION_COORDS
from guardrails.input_guardrails import check_chat_message
from guardrails.output_guardrails import check_llm_response

st.set_page_config(page_title="Emergency Assistant — CycloneGuard", page_icon="💬", layout="wide")

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## 🌀 CycloneGuard")
    st.error("**National Emergency: ☎ 112**")
    st.markdown("NDRF: 011-24363260 | [IMD](https://mausam.imd.gov.in)")
    st.caption("⚠️ AI assessments are estimates only. Follow local authority instructions.")
    st.divider()
    location = st.selectbox("Your location", list(LOCATION_COORDS.keys()), key="chat_location")
    st.divider()
    enable_tts = st.checkbox("🔊 Speak responses aloud (TTS)", value=True)
    if st.button("🗑️ Clear chat", use_container_width=True):
        st.session_state["chat_history"] = []
        st.rerun()

# ---------------------------------------------------------------------------
# TTS helper — injects browser speechSynthesis (no API key, works offline)
# ---------------------------------------------------------------------------
def speak_text(text: str):
    """Inject a browser speechSynthesis call to read `text` aloud."""
    if not enable_tts:
        return
    # Sanitise for JS injection — escape backticks and backslashes
    safe = text.replace("\\", "\\\\").replace("`", "'").replace("\n", " ")[:800]
    components.html(
        f"""<script>
        (function() {{
            if (!window.speechSynthesis) return;
            window.speechSynthesis.cancel();
            var u = new SpeechSynthesisUtterance(`{safe}`);
            u.lang = 'en-IN';
            u.rate = 0.95;
            window.speechSynthesis.speak(u);
        }})();
        </script>""",
        height=0,
    )

# ---------------------------------------------------------------------------
# STT helper — renders a mic button that fills a hidden text box via browser API
# Returns the transcribed text (or None if user hasn't spoken yet)
# ---------------------------------------------------------------------------
STT_COMPONENT = """
<style>
  #stt-btn { padding:8px 18px; font-size:1rem; background:#3b82d4; color:white;
             border:none; border-radius:6px; cursor:pointer; }
  #stt-btn.listening { background:#cc3333; }
  #stt-status { font-size:0.8rem; color:#555; margin-top:4px; }
</style>
<button id="stt-btn" onclick="startSTT()">🎙️ Speak your question</button>
<div id="stt-status">Click to start speaking</div>
<input type="hidden" id="stt-result" />
<script>
function startSTT() {
  var SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    document.getElementById('stt-status').innerText = 'Speech recognition not supported in this browser. Use Chrome or Edge.';
    return;
  }
  var rec = new SpeechRec();
  rec.lang = 'en-IN';
  rec.interimResults = false;
  var btn = document.getElementById('stt-btn');
  btn.classList.add('listening');
  btn.innerText = '🔴 Listening…';
  document.getElementById('stt-status').innerText = 'Listening… speak now';
  rec.start();
  rec.onresult = function(e) {
    var transcript = e.results[0][0].transcript;
    document.getElementById('stt-result').value = transcript;
    document.getElementById('stt-status').innerText = '✅ Heard: ' + transcript;
    btn.classList.remove('listening');
    btn.innerText = '🎙️ Speak your question';
    // Send transcript to Streamlit via URL param trick
    var url = new URL(window.location.href);
    url.searchParams.set('stt', transcript);
    window.location.href = url.toString();
  };
  rec.onerror = function(e) {
    document.getElementById('stt-status').innerText = 'Error: ' + e.error + '. Try again.';
    btn.classList.remove('listening');
    btn.innerText = '🎙️ Speak your question';
  };
}
</script>
"""

# ---------------------------------------------------------------------------
# Pick up STT result from URL query param
# ---------------------------------------------------------------------------
stt_input = st.query_params.get("stt", "")
if stt_input:
    st.session_state["_stt_pending"] = stt_input
    # Clear from URL immediately
    st.query_params.clear()

# ---------------------------------------------------------------------------
# Page header
# ---------------------------------------------------------------------------
st.title("💬 Emergency AI Assistant")
st.error("🚨 **If you are in immediate danger, call ☎ 112 NOW**")
st.markdown(
    "Ask me anything about cyclone safety, evacuation, shelters, or what to do. "
    "**Works in offline mode** — no internet needed for safety answers."
)
st.divider()

# ---------------------------------------------------------------------------
# Chat history
# ---------------------------------------------------------------------------
if "chat_history" not in st.session_state:
    st.session_state["chat_history"] = []

for msg in st.session_state["chat_history"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# ---------------------------------------------------------------------------
# Suggested questions (working — auto-submit via session state)
# ---------------------------------------------------------------------------
if not st.session_state["chat_history"]:
    st.markdown("### 💡 Suggested questions")
    suggestions = [
        "What should I do if a cyclone is approaching?",
        "How do I prepare an emergency kit?",
        "What are signs of dangerous flooding?",
        "How do I find the nearest shelter?",
        "What should I do after the cyclone passes?",
    ]
    cols = st.columns(len(suggestions))
    for col, q in zip(cols, suggestions):
        with col:
            if st.button(q, use_container_width=True, key=f"sugg_{q[:20]}"):
                st.session_state["_pending_input"] = q

# ---------------------------------------------------------------------------
# Speech-to-text mic button (browser-native, no API key, Chrome/Edge)
# ---------------------------------------------------------------------------
st.markdown("**🎙️ Or speak your question:**")
components.html(STT_COMPONENT, height=90)

# ---------------------------------------------------------------------------
# Determine the input to process this turn
# Priority: STT from URL > suggestion button > typed input
# ---------------------------------------------------------------------------
typed_input = st.chat_input("Type your question or describe your situation…")

# Resolve which input to use
user_input = None
if typed_input:
    user_input = typed_input
elif st.session_state.get("_pending_input"):
    user_input = st.session_state.pop("_pending_input")
elif st.session_state.get("_stt_pending"):
    user_input = st.session_state.pop("_stt_pending")

# ---------------------------------------------------------------------------
# Process message
# ---------------------------------------------------------------------------
if user_input:
    check_chat_message(user_input)  # advisory guardrail

    st.session_state["chat_history"].append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        with st.spinner("Thinking…"):
            response = answer_emergency_question(
                message=user_input,
                location=location,
                history=st.session_state["chat_history"][:-1],
            )

        sanitised = check_llm_response(response.text)
        st.markdown(sanitised.text)

        # TTS — speak the response
        speak_text(sanitised.text)

        if response.llm_used:
            st.caption("🤖 Powered by IBM Granite (ibm/granite-4-h-small)")
        else:
            st.caption("📴 Offline mode — pre-written safety response")

        if response.show_rescue_button:
            st.warning("⚠️ **We detected this may be an emergency.** Use the button below to request rescue.")
            if st.button("🆘 Request Rescue Now", type="primary",
                         key=f"rescue_{len(st.session_state['chat_history'])}"):
                st.switch_page("pages/2_Request_Rescue.py")

    st.session_state["chat_history"].append({"role": "assistant", "content": sanitised.text})
    st.rerun()
