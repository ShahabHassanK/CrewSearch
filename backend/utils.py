"""
utils.py — Utility functions for name splitting, validation, and output parsing.
"""

import json
import re
from typing import Optional


# ── Name Prefixes & Suffixes ───────────────────────────────────────────

NAME_PREFIXES = {
    "dr", "dr.", "mr", "mr.", "mrs", "mrs.", "ms", "ms.",
    "prof", "prof.", "sir", "dame", "lord", "lady",
    "rev", "rev.", "hon", "hon.",
}

NAME_SUFFIXES = {
    "jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v",
    "phd", "ph.d", "ph.d.", "md", "m.d", "m.d.",
    "esq", "esq.", "cpa", "mba",
}

# Words that are definitely NOT a person's name
GARBAGE_INDICATORS = [
    "frequently asked", "faq", "cookie", "privacy policy",
    "terms of service", "subscribe", "newsletter", "404",
    "page not found", "error", "login", "sign up", "sign in",
    "click here", "read more", "learn more", "contact us",
    "about us", "home page", "menu", "search results",
    "loading", "please wait", "undefined", "null", "none",
    "n/a", "not available", "unknown", "untitled",
    ".com", ".org", ".net", "http", "www", "@",
]


def validate_name(name: str) -> bool:
    """
    Returns True if the string looks like a real person name.
    Returns False for garbage, URLs, email fragments, etc.
    """
    if not name or not isinstance(name, str):
        return False

    name_lower = name.strip().lower()

    # Too short or too long
    if len(name_lower) < 2 or len(name_lower) > 80:
        return False

    # Contains garbage indicators
    for indicator in GARBAGE_INDICATORS:
        if indicator in name_lower:
            return False

    # Must contain at least one letter
    if not re.search(r"[a-zA-Z]", name):
        return False

    # Should not be mostly numbers or special chars
    letter_count = sum(1 for c in name if c.isalpha())
    if letter_count < len(name.replace(" ", "")) * 0.5:
        return False

    # Should have at least 2 parts (first + last name)
    parts = name.strip().split()
    # Filter out prefixes for counting
    meaningful_parts = [
        p for p in parts if p.lower().rstrip(".") not in NAME_PREFIXES
    ]
    if len(meaningful_parts) < 2:
        return False

    return True


def split_name(full_name: str) -> dict:
    """
    Split a full name into first_name and last_name.
    Handles prefixes (Dr., Mr.) and suffixes (Jr., III).
    
    Returns: {"first_name": str, "last_name": str}
    """
    if not full_name or not isinstance(full_name, str):
        return {"first_name": "", "last_name": ""}

    # Clean up
    name = full_name.strip()
    name = re.sub(r"\s+", " ", name)  # normalize whitespace

    parts = name.split()

    if len(parts) == 0:
        return {"first_name": "", "last_name": ""}

    # Remove prefixes
    while parts and parts[0].lower().rstrip(".") in {
        p.rstrip(".") for p in NAME_PREFIXES
    }:
        parts.pop(0)

    # Remove suffixes
    while parts and parts[-1].lower().rstrip(".,") in {
        s.rstrip(".") for s in NAME_SUFFIXES
    }:
        parts.pop()

    if len(parts) == 0:
        return {"first_name": full_name.strip(), "last_name": ""}
    elif len(parts) == 1:
        return {"first_name": parts[0], "last_name": ""}
    else:
        # First part is first name, last part is last name
        # Middle parts are ignored or kept with first name
        return {"first_name": parts[0], "last_name": parts[-1]}


def parse_crew_output(raw_output: str) -> Optional[dict]:
    """
    Extract a JSON object from CrewAI's raw text output.
    The output might have text surrounding the JSON.
    """
    if not raw_output:
        return None

    text = str(raw_output).strip()

    # Try direct JSON parse first
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Try to find JSON block in markdown code fences
    json_patterns = [
        r"```json\s*\n(.*?)\n\s*```",
        r"```\s*\n(.*?)\n\s*```",
        r"\{[^{}]*\"first_name\"[^{}]*\}",
    ]

    for pattern in json_patterns:
        match = re.search(pattern, text, re.DOTALL)
        if match:
            try:
                json_str = match.group(1) if match.lastindex else match.group(0)
                parsed = json.loads(json_str)
                if isinstance(parsed, dict):
                    return parsed
            except (json.JSONDecodeError, IndexError):
                continue

    return None


def normalize_result(raw_result: dict, original_title: str, original_company: str) -> dict:
    """
    Normalize a parsed crew result into the standard output format.
    """
    first_name = raw_result.get("first_name", "").strip()
    last_name = raw_result.get("last_name", "").strip()
    confidence = raw_result.get("confidence_score", 0.0)
    source_url = raw_result.get("source_url", "")
    title = raw_result.get("title", original_title)

    # If we got a full_name field instead, split it
    if not first_name and not last_name:
        full_name = raw_result.get("full_name", "") or raw_result.get("name", "")
        if full_name:
            parts = split_name(full_name)
            first_name = parts["first_name"]
            last_name = parts["last_name"]

    # Validate the extracted name
    full_check = f"{first_name} {last_name}".strip()
    if not validate_name(full_check):
        return {
            "first_name": "Not Found",
            "last_name": "Not Found",
            "title": original_title,
            "company": original_company,
            "source_url": "",
            "confidence_score": 0.0,
            "status": "not_found",
        }

    # Clamp confidence
    try:
        confidence = float(confidence)
        confidence = max(0.0, min(1.0, confidence))
    except (ValueError, TypeError):
        confidence = 0.0

    status = "found" if confidence >= 0.5 else "low_confidence"

    return {
        "first_name": first_name,
        "last_name": last_name,
        "title": title,
        "company": original_company,
        "source_url": source_url,
        "confidence_score": round(confidence, 2),
        "status": status,
    }
