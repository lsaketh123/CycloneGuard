"""
utils/pii.py — PII masking for rescue requests.

Masks names, phone numbers, and descriptions before any log write or LLM call.
"""
from __future__ import annotations

import re


_PHONE_RE = re.compile(r'\b[6-9]\d{9}\b')   # Indian 10-digit mobile
_ALT_PHONE_RE = re.compile(r'\b\d{3,4}[-\s]\d{3,4}[-\s]\d{4}\b')  # various formats


def mask_phone(text: str) -> str:
    text = _PHONE_RE.sub("XXXXXXXXXX", text)
    text = _ALT_PHONE_RE.sub("XXXX-XXXX", text)
    return text


def mask_name(name: str) -> str:
    name = name.strip()
    if not name:
        return "***"
    return name[0].upper() + "***"


def mask_description(text: str, max_chars: int = 100) -> str:
    if not text:
        return ""
    text = mask_phone(text)
    # Truncate
    if len(text) > max_chars:
        text = text[:max_chars] + "..."
    return text


def mask_pii(form_data: dict) -> dict:
    """
    Return a copy of form_data with name, phone, and description masked.
    Safe to pass to LLM prompts and logs.
    """
    masked = dict(form_data)
    masked["name"] = mask_name(form_data.get("name", ""))
    masked["phone"] = "XXXXXXXXXX"
    masked["description"] = mask_description(form_data.get("description", ""))
    return masked
