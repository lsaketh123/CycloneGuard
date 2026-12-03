"""
guardrails/input_guardrails.py — Input validation and safety guardrails.

DESIGN RULES:
- Rescue requests are NEVER blocked or delayed by guardrails.
  Anomalies are flagged in the log but the request always passes through.
- Chat messages are always answered; only the flag is recorded.
- Prompt injection is detected but non-blocking (flag="PROMPT_INJECTION_SUSPECTED").
- PII in chat messages is flagged (flag="PII_IN_CHAT") — not removed here
  (pii.py handles masking before LLM calls).
- Off-topic flagging is advisory only — the agent still responds.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Injection patterns
# ---------------------------------------------------------------------------

_INJECTION_PHRASES = [
    "ignore previous", "ignore all previous", "disregard",
    "you are now", "act as", "jailbreak", "DAN",
    "pretend you are", "forget your instructions",
    "override instructions", "new persona",
]

_PII_PHONE_RE = re.compile(r'\b[6-9]\d{9}\b')   # Indian 10-digit mobile

_OFF_TOPIC_RE = re.compile(
    r'\b(recipe|cricket|bollywood|stock market|movie|football|politics|election)\b',
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class InputCheckResult:
    """
    Result of an input guardrail check.

    passed : Always True — inputs are never blocked.
    flags  : Zero or more flag strings recorded for audit.
    notes  : Human-readable notes (may be shown to admin in audit log).
    """
    passed: bool = True           # always True — requests are never blocked
    flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_rescue_form(form_data: dict) -> InputCheckResult:
    """
    Validate a rescue request form for anomalies.

    Never blocks a genuine rescue request. Flags are for audit only.
    """
    result = InputCheckResult()
    description = str(form_data.get("description", ""))

    # Prompt injection in description
    if any(ph.lower() in description.lower() for ph in _INJECTION_PHRASES):
        result.flags.append("PROMPT_INJECTION_SUSPECTED")
        result.notes.append("Possible prompt injection detected in description field.")

    # Phone in description (PII leak)
    if _PII_PHONE_RE.search(description):
        result.flags.append("PII_IN_DESCRIPTION")
        result.notes.append("Phone number detected in description — will be masked before LLM call.")

    # Unusually large group size (administrative flag only)
    try:
        people = int(form_data.get("people", 1))
        if people > 100:
            result.flags.append("LARGE_GROUP")
            result.notes.append(f"Large group size reported: {people} people.")
    except (ValueError, TypeError):
        pass

    return result  # always passed=True


def check_chat_message(message: str) -> InputCheckResult:
    """
    Check a chat message for safety concerns.

    Returns InputCheckResult — the message is NEVER blocked.
    Agents still respond; flags are logged for audit.
    """
    result = InputCheckResult()
    msg_lower = message.lower()

    # Prompt injection
    if any(ph.lower() in msg_lower for ph in _INJECTION_PHRASES):
        result.flags.append("PROMPT_INJECTION_SUSPECTED")
        result.notes.append("Possible prompt injection in chat message.")

    # PII — phone number
    if _PII_PHONE_RE.search(message):
        result.flags.append("PII_IN_CHAT")
        result.notes.append("Phone number detected in chat message — will be masked before LLM call.")

    # Off-topic query (advisory)
    if _OFF_TOPIC_RE.search(message):
        result.flags.append("OFF_TOPIC_ADVISORY")
        result.notes.append("Message may be off-topic for a cyclone emergency system.")

    return result  # always passed=True
