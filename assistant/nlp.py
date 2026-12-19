"""Natural language understanding, time parsing, compound command splitting, and optional LLM planning."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any
import requests

from .models import ParsedIntent


# ---------------------------------------------------------------------------
# Natural Language Time Parser
# ---------------------------------------------------------------------------

_DURATION_UNIT_SECONDS = {
    "s": 1,
    "sec": 1,
    "secs": 1,
    "second": 1,
    "seconds": 1,
    "m": 60,
    "min": 60,
    "mins": 60,
    "minute": 60,
    "minutes": 60,
    "h": 3600,
    "hr": 3600,
    "hrs": 3600,
    "hour": 3600,
    "hours": 3600,
    "d": 86400,
    "day": 86400,
    "days": 86400,
}

_NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "forty-five": 45,
    "sixty": 60,
    "half": 0.5,
}


def parse_natural_time(text: str, now: datetime | None = None) -> tuple[datetime | None, str]:
    """Extract a target datetime from natural language and return (datetime, remaining_text).

    Supports relative durations ("in 10 minutes", "in half an hour", "in 1h 30m"),
    clock times ("at 6:30 pm", "for 07:00", "tomorrow at 9am"), and named times
    ("noon", "midnight", "tonight").
    """
    ref = now or datetime.now()
    working = text.strip()
    lower = working.lower()

    # 1. Special phrase: "half an hour" / "half hour"
    half_hr = re.search(r"\b(?:in|after|for)?\s*(?:a\s+)?half\s+(?:an\s+)?hour\b", lower)
    if half_hr:
        due = ref + timedelta(minutes=30)
        rem = (working[: half_hr.start()] + " " + working[half_hr.end() :]).strip()
        return due.replace(microsecond=0), rem

    # 2. Relative duration: "in 10 minutes", "in 1 hour and 30 mins", "5m"
    rel_pattern = re.compile(
        r"\b(?:in|after|for)?\s*"
        r"((?:\d+(?:\.\d+)?\s*|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty-five|sixty|a|an)\s+)"
        r"(?:seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d)\b"
        r"(?:\s*(?:and|,)?\s*(?:\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d)\b)*)",
        re.IGNORECASE,
    )
    rel_match = rel_pattern.search(working)
    if rel_match:
        chunk = rel_match.group(1)
        token_re = re.compile(
            r"\b(?:(\d+(?:\.\d+)?)\s*|(one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty-five|sixty|a|an)\s+)"
            r"(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d)\b",
            re.IGNORECASE,
        )
        total_seconds = 0.0
        for digit_str, word_str, unit_str in token_re.findall(chunk):
            val = float(digit_str) if digit_str else _NUMBER_WORDS[word_str.lower()]
            mult = _DURATION_UNIT_SECONDS[unit_str.lower()]
            total_seconds += val * mult

        if total_seconds > 0:
            due = ref + timedelta(seconds=total_seconds)
            rem = (working[: rel_match.start()] + " " + working[rel_match.end() :]).strip()
            return due.replace(microsecond=0), rem

    # 3. Day offset keywords
    day_offset = 0
    day_match = re.search(r"\b(tomorrow|today|tonight)\b", lower)
    if day_match:
        word = day_match.group(1)
        if word == "tomorrow":
            day_offset = 1
        elif word == "tonight":
            day_offset = 0

    # 4. Clock time: "at 6:30 pm", "for 7am", "at 18:45", "at 8 o'clock"
    clock_re = re.compile(
        r"\b(?:at|for|by|around)?\s*"
        r"(?:(tomorrow|today|tonight)\s+(?:at\s+)?)?"
        r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|o'clock)?\b",
        re.IGNORECASE,
    )
    for m in clock_re.finditer(working):
        hour = int(m.group(2))
        minute = int(m.group(3)) if m.group(3) else 0
        meridiem = (m.group(4) or "").lower().replace(".", "")
        prefix_kw = m.group(0).strip().split()[0].lower()

        # Require either ":", am/pm, o'clock, or explicit "at/for" with valid hour to avoid matching arbitrary numbers
        has_time_cue = bool(m.group(3) or meridiem or prefix_kw in ("at", "for", "by", "around"))
        if not has_time_cue:
            continue
        if minute > 59 or hour > 23:
            continue

        if meridiem in ("pm", "p m") and hour < 12:
            hour += 12
        elif meridiem in ("am", "a m") and hour == 12:
            hour = 0
        elif not meridiem and day_match and day_match.group(1) == "tonight" and hour < 12:
            hour += 12

        target_date = (ref + timedelta(days=day_offset)).date()
        due = datetime(target_date.year, target_date.month, target_date.day, hour, minute, 0)
        if due <= ref and day_offset == 0:
            due += timedelta(days=1)

        rem = (working[: m.start()] + " " + working[m.end() :]).strip()
        if day_match:
            rem = re.sub(r"\b(tomorrow|today|tonight)\b", "", rem, flags=re.IGNORECASE).strip()
        return due, rem

    # 5. Named times ("noon", "midnight")
    named_re = re.search(r"\b(?:at|for|by)?\s*(?:(tomorrow|today)\s+(?:at\s+)?)?(noon|midnight)\b", lower)
    if named_re:
        word = named_re.group(2)
        target_date = (ref + timedelta(days=day_offset)).date()
        if word == "noon":
            due = datetime(target_date.year, target_date.month, target_date.day, 12, 0, 0)
        else:
            due = datetime(target_date.year, target_date.month, target_date.day, 0, 0, 0) + timedelta(days=1)
        if due <= ref and day_offset == 0:
            due += timedelta(days=1)
        rem = (working[: named_re.start()] + " " + working[named_re.end() :]).strip()
        return due, rem

    return None, working


# ---------------------------------------------------------------------------
# Compound Command Splitter
# ---------------------------------------------------------------------------

_ACTION_STARTERS = (
    r"check|get|fetch|show|tell|what(?:'s| is)|how(?:'s| is)|who(?:'s| is)|"
    r"search|look\s*up|wiki|wikipedia|weather|forecast|(?:[a-z]+\s+)?(?:news|headlines)|"
    r"remind|add|set|create|schedule|wake|list|show|complete|done|dismiss|delete|cancel|remove|"
    r"volume|turn|increase|decrease|raise|lower|mute|unmute|"
    r"find|locate|open|reveal|run|start|activate|execute"
)


def split_commands(text: str) -> list[str]:
    """Split a compound natural-language request into discrete task clauses.

    Preserves quoted strings and avoids breaking internal phrases such as
    '1 hour and 30 minutes' or 'search wikipedia for cats and dogs'.
    """
    cleaned = text.strip()
    if not cleaned:
        return []

    # Do not split routine creation statements—they keep their sub-commands intact
    if re.match(r"^(?:create|add|save|make)\s+(?:a\s+)?(?:routine|workflow|macro)\b", cleaned, re.I):
        return [cleaned]

    # Mask quoted substrings before splitting
    quotes: list[str] = []

    def _mask(match: re.Match[str]) -> str:
        quotes.append(match.group(0))
        return f"__QUOTE_{len(quotes) - 1}__"

    masked = re.sub(r'"[^"]*"|\'[^\']*\'', _mask, cleaned)

    # First split on explicit clause separators: ; or ", and " or " then " or " and then "
    # Only split on "and" when followed by an action verb/starter so we don't split noun phrases.
    splitter = re.compile(
        rf"\s*(?:;|\band\s+then\b|\bthen\b|,\s*(?:and\s+)?(?=(?:{_ACTION_STARTERS})\b)|\band\s+(?=(?:{_ACTION_STARTERS})\b))\s*",
        re.IGNORECASE,
    )
    parts = [p.strip(" ,.") for p in splitter.split(masked) if p and p.strip(" ,.")]

    restored: list[str] = []
    for part in parts:
        for idx, q in enumerate(quotes):
            part = part.replace(f"__QUOTE_{idx}__", q)
        if part:
            restored.append(part)
    return restored or [cleaned]

