"""
agents/rescue_agent.py — Rescue Coordination Agent.

DESIGN RULES:
- Priority scoring is DETERMINISTIC PYTHON. Granite explains after the request is saved.
- Requests are written to SQLite BEFORE Granite is called — never lost on LLM failure.
- Genuine rescue requests are NEVER blocked or delayed by guardrails or LLM failures.
- Security flags are recorded in a separate field, not used to reject requests.
- PII is masked before any LLM call or log write.
- Status flow: Pending → Pending Approval → Assigned → Rescued.
- Admin must explicitly approve every assignment (no auto-approve).

PRIORITY SCORING (deterministic, approved in plan):
  medical emergency: +40
  elderly present  : +20
  children present : +15
  people > 5       : +10
  Severe flood risk: +10 (from FloodReport)

  Labels: Critical ≥70 | High 45–69 | Medium 20–44 | Low <20
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from utils.db import init_db, insert_request, update_granite_reason, get_all_requests, get_request_by_id
from utils.pii import mask_pii

# Scoring weights — do not change without updating the plan
_WEIGHTS = {
    "medical":  40,
    "elderly":  20,
    "children": 15,
    "people_gt5": 10,
    "severe_risk": 10,
}

_LABELS = [
    (70, "Critical"),
    (45, "High"),
    (20, "Medium"),
    (0,  "Low"),
]

VALID_STATUSES = {"Pending", "Pending Approval", "Assigned", "Rescued"}

# Validation limits
MAX_PEOPLE = 1000
MIN_PEOPLE = 1
PHONE_RE = re.compile(r'^[6-9]\d{9}$')   # Indian 10-digit


@dataclass
class RequestResult:
    success: bool
    request_id: int = 0
    priority_label: str = ""
    priority_score: int = 0
    message: str = ""
    security_flag: str = ""


def score_priority(form_data: dict, risk_level: str | None = None) -> tuple[int, str]:
    """
    Deterministic priority scoring. Returns (score, label).
    risk_level may be passed from FloodReport.risk_level.
    """
    score = 0
    if form_data.get("medical"):
        score += _WEIGHTS["medical"]
    if form_data.get("elderly"):
        score += _WEIGHTS["elderly"]
    if form_data.get("children"):
        score += _WEIGHTS["children"]
    if int(form_data.get("people", 1)) > 5:
        score += _WEIGHTS["people_gt5"]
    if risk_level == "Severe":
        score += _WEIGHTS["severe_risk"]

    for threshold, label in _LABELS:
        if score >= threshold:
            return score, label
    return 0, "Low"


def _explain_priority(masked_data: dict, score: int, label: str, _settings=None) -> str:
    """Call Granite to explain the priority. If unavailable, use template."""
    from utils.llm_client import generate  # noqa: PLC0415

    reasons = []
    if masked_data.get("medical"):
        reasons.append("medical emergency")
    if masked_data.get("elderly"):
        reasons.append("elderly persons")
    if masked_data.get("children"):
        reasons.append("children")
    if int(masked_data.get("people", 1)) > 5:
        reasons.append("large group")

    reason_text = ", ".join(reasons) if reasons else "standard request"

    prompt = (
        f"A rescue request has been assigned priority '{label}' (score: {score}/100) "
        f"based on: {reason_text}. "
        f"Write one sentence explaining why this priority was assigned and what it means "
        f"for response timing. Do not invent details not given."
    )

    kwargs: dict = {"agent_hint": "rescue_agent", "max_tokens": 120}
    if _settings is not None:
        kwargs["_settings"] = _settings

    result = generate(prompt, **kwargs)
    if result.fallback_used:
        return (
            f"Priority '{label}' assigned based on: {reason_text}. "
            f"This request will be queued accordingly."
        )
    return result.text


def validate_form(form_data: dict) -> tuple[bool, str, str]:
    """
    Validate rescue request form fields.
    Returns (is_valid, error_message, security_flag).
    Security flags are recorded but do NOT block submission.
    """
    errors = []
    security_flag = ""

    name = str(form_data.get("name", "")).strip()
    if not name:
        errors.append("Name is required.")

    phone = str(form_data.get("phone", "")).strip().replace(" ", "").replace("-", "")
    if not PHONE_RE.match(phone):
        errors.append("Phone must be a valid 10-digit Indian mobile number starting with 6–9.")

    location = str(form_data.get("location", "")).strip()
    if not location:
        errors.append("Location is required.")

    try:
        people = int(form_data.get("people", 1))
        if people < MIN_PEOPLE or people > MAX_PEOPLE:
            errors.append(f"Number of people must be between {MIN_PEOPLE} and {MAX_PEOPLE}.")
    except (ValueError, TypeError):
        errors.append("Number of people must be a whole number.")

    # Security flag: prompt injection in description (non-blocking)
    description = str(form_data.get("description", ""))
    injection_keywords = ["ignore previous", "you are now", "disregard", "jailbreak", "DAN", "act as"]
    if any(kw.lower() in description.lower() for kw in injection_keywords):
        security_flag = "PROMPT_INJECTION_SUSPECTED"

    return (len(errors) == 0), "; ".join(errors), security_flag


def submit_request(form_data: dict, risk_level: str | None = None, _settings=None) -> RequestResult:
    """
    Submit a rescue request.

    Flow (critical — never blocked by LLM or guardrails):
      1. Validate inputs — validation errors return early with message.
      2. Mask PII.
      3. Score priority (Python — no LLM).
      4. INSERT to DB with status=Pending.  ← request is safe here.
      5. Call Granite for explanation (may fail — OK).
      6. Update DB with explanation.
      7. Return RequestResult.
    """
    init_db()

    # Step 1: Validate
    is_valid, error_msg, security_flag = validate_form(form_data)
    if not is_valid:
        return RequestResult(success=False, message=error_msg, security_flag=security_flag)

    # Step 2: Mask PII
    masked = mask_pii(form_data)

    # Step 3: Score (deterministic)
    score, label = score_priority(form_data, risk_level)

    # Step 4: Insert to DB (always succeeds if DB is accessible)
    db_row = {
        "name_masked": masked["name"],
        "phone_masked": masked["phone"],
        "location": str(form_data.get("location", "")).strip(),
        "people": int(form_data.get("people", 1)),
        "elderly": int(bool(form_data.get("elderly"))),
        "children": int(bool(form_data.get("children"))),
        "medical": int(bool(form_data.get("medical"))),
        "description_masked": masked["description"],
        "priority_score": score,
        "priority_label": label,
        "granite_reason": "",
        "security_flag": security_flag,
    }
    request_id = insert_request(db_row)

    # Step 5: Granite explanation (non-blocking)
    granite_reason = _explain_priority(masked, score, label, _settings)

    # Step 6: Update DB with explanation
    try:
        update_granite_reason(request_id, granite_reason)
    except Exception:  # noqa: BLE001
        pass  # DB already has the row; explanation is optional

    return RequestResult(
        success=True,
        request_id=request_id,
        priority_label=label,
        priority_score=score,
        message=f"Request queued successfully (ID: {request_id}). Priority: {label}.",
        security_flag=security_flag,
    )


def get_queue() -> list[dict]:
    """Return all rescue requests sorted by priority score descending."""
    init_db()
    return get_all_requests()
