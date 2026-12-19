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


# ---------------------------------------------------------------------------
# Intent & Entity Parser (Local NLU)
# ---------------------------------------------------------------------------


class LocalCommandParser:
    """Rule-based + pattern NLU parser for productivity desktop commands."""

    def parse_single(self, text: str, known_routines: set[str] | list[str] | None = None) -> ParsedIntent:
        raw = text.strip()
        lower = raw.lower()
        routine_names = {r.lower() for r in (known_routines or ())} | {
            "morning briefing",
            "focus mode",
            "evening wrap-up",
        }

        # 1. Routine creation / deletion / listing / running
        m_create_routine = re.match(
            r"^(?:create|add|save|make)\s+(?:a\s+)?(?:routine|workflow|macro)\s+"
            r"(?:named\s+|called\s+)?['\"]?([a-zA-Z0-9 _-]+?)['\"]?\s+(?:to|that|:)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_create_routine:
            name = m_create_routine.group(1).strip()
            body = m_create_routine.group(2).strip()
            cmds = split_commands(body)
            return ParsedIntent("routine_create", raw, {"name": name, "commands": cmds})

        if re.match(r"^(?:list|show|what\s+are)\s+(?:my\s+)?(?:routines|workflows|macros|automations)\b", lower):
            return ParsedIntent("routine_list", raw)

        m_del_routine = re.match(
            r"^(?:delete|remove)\s+(?:the\s+)?(?:routine|workflow|macro)\s+['\"]?(.+?)['\"]?$",
            raw,
            re.IGNORECASE,
        )
        if m_del_routine:
            return ParsedIntent("routine_delete", raw, {"name": m_del_routine.group(1).strip()})

        m_run_routine = re.match(
            r"^(?:run|start|activate|execute|launch)\s+(?:the\s+)?(?:routine|workflow|macro)?\s*['\"]?(.+?)['\"]?(?:\s+(?:routine|workflow|macro))?$",
            raw,
            re.IGNORECASE,
        )
        if m_run_routine:
            candidate = re.sub(
                r"\b(?:routine|workflow|macro)\b", "", m_run_routine.group(1), flags=re.I
            ).strip()
            has_keyword = any(kw in lower for kw in ("routine", "workflow", "macro"))
            if has_keyword or candidate.lower() in routine_names:
                return ParsedIntent("routine_run", raw, {"name": candidate})

        if lower == "start my day":
            return ParsedIntent("routine_run", raw, {"name": "morning briefing"})
        if lower in routine_names:
            return ParsedIntent("routine_run", raw, {"name": lower})

        # 2. Reminders & Alarms management (list, complete, delete)
        if re.search(r"\b(?:list|show|what\s+are|check|view|get)\b.*\b(?:reminders?|alarms?)\b", lower) or lower in (
            "reminders",
            "alarms",
            "my reminders",
            "my alarms",
        ):
            return ParsedIntent("reminder_list", raw)

        m_complete = re.match(
            r"^(?:complete|finish|mark\s+done|dismiss|snooze|check\s+off)\s+(?:the\s+)?(?:reminder|alarm)?\s*(?:#?\s*)?(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_complete:
            return ParsedIntent("reminder_complete", raw, {"query": m_complete.group(1).strip()})

        m_delete_rem = re.match(
            r"^(?:delete|remove|cancel|clear)\s+(?:the\s+)?(?:reminder|alarm)\s*(?:#?\s*)?(.+)$",
            raw,
            re.IGNORECASE,
        )
        if m_delete_rem:
            return ParsedIntent("reminder_delete", raw, {"query": m_delete_rem.group(1).strip()})

        # 3. Alarm / Reminder creation
        is_alarm = bool(re.search(r"\b(alarm|wake\s+me)\b", lower))
        is_reminder = bool(re.search(r"\b(remind|reminder)\b", lower))
        if is_alarm or is_reminder:
            kind = "alarm" if is_alarm else "reminder"
            due, remainder = parse_natural_time(raw)
            title = self._extract_reminder_title(remainder, kind=kind)
            return ParsedIntent(
                f"{kind}_add",
                raw,
                {"title": title, "due_at": due.isoformat(timespec="seconds") if due else None},
            )

        # 4. System Volume Controls
        if re.search(r"\bunmute\b", lower):
            return ParsedIntent("volume_unmute", raw)
        if re.search(r"\bmute\b", lower) and not re.search(r"\bunmute\b", lower):
            return ParsedIntent("volume_mute", raw)

        if re.search(r"\bvolume\b|\baudio\b|\bsound\b|\blouder\b|\bquieter\b|\bsofter\b", lower):
            if re.search(r"\b(?:what(?:'s| is)|check|current|get|show)\b", lower) and not re.search(
                r"\b(?:set|to|up|down|increase|decrease|raise|lower)\b", lower
            ):
                return ParsedIntent("volume_get", raw)

            m_delta = re.search(
                r"\b(?:up|increase|raise|louder|higher)\b(?:\s+by)?\s*(\d+)?", lower
            )
            if m_delta:
                amount = int(m_delta.group(1)) if m_delta.group(1) else 10
                return ParsedIntent("volume_adjust", raw, {"delta": amount})

            m_down = re.search(
                r"\b(?:down|decrease|lower|quieter|softer|reduce)\b(?:\s+by)?\s*(\d+)?", lower
            )
            if m_down:
                amount = int(m_down.group(1)) if m_down.group(1) else 10
                return ParsedIntent("volume_adjust", raw, {"delta": -amount})

            m_exact = re.search(r"\b(\d{1,3})\s*%?", lower)
            if m_exact:
                return ParsedIntent("volume_set", raw, {"level": int(m_exact.group(1))})

            return ParsedIntent("volume_get", raw)

        # 5. File Open / Reveal from recent results
        m_reveal = re.match(
            r"^(?:reveal|show\s+in\s+explorer|locate\s+folder)\s+(?:file\s+)?#?(\d+)$",
            lower,
        )
        if m_reveal:
            return ParsedIntent("file_open", raw, {"index": int(m_reveal.group(1)), "reveal": True})

        m_open_file = re.match(r"^open\s+(?:the\s+)?(?:file\s+)?#?(\d+|first|second|third)$", lower)
        if m_open_file:
            token = m_open_file.group(1)
            idx_map = {"first": 1, "second": 2, "third": 3}
            idx = idx_map.get(token) or int(token)
            return ParsedIntent("file_open", raw, {"index": idx, "reveal": False})

        # 6. File Lookup
        file_trigger = re.match(
            r"^(?:find|search\s+(?:for\s+)?(?:files?|documents?)?|look\s*up\s+(?:files?|documents?)?|locate)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if file_trigger or re.search(r"(?:\b(?:files?|folders?|documents?|pdfs?)\b|\*\.[a-z0-9]{1,5}\b)", lower):
            if re.search(r"\b(find|locate|search|look\s*up|files?|documents?)\b", lower) and not re.search(
                r"\b(wikipedia|wiki|news|weather)\b", lower
            ):
                params = self._extract_file_query(raw)
                return ParsedIntent("file_search", raw, params)

        # 7. Explicit Wikipedia Summaries (must precede generic news/weather keywords)
        wiki_match = re.match(
            r"^(?:(?:search|look\s*up|check)\s+)?(?:on\s+)?(?:wikipedia|wiki)\s+(?:for\s+|about\s+)?(.+)$",
            raw,
            re.IGNORECASE,
        )
        if wiki_match:
            return ParsedIntent("wiki", raw, {"topic": wiki_match.group(1).strip(" ?.")})

        # 8. Weather
        if re.search(r"\b(weather|forecast|temperature|rain|raining|sunny|humid|climate)\b", lower):
            city = self._extract_weather_city(raw)
            return ParsedIntent("weather", raw, {"location": city})

        # 9. News Headlines
        if re.search(r"\b(news|headlines?|breaking|current\s+events)\b", lower):
            topic = self._extract_news_topic(raw)
            return ParsedIntent("news", raw, {"topic": topic})

        qa_match = re.match(
            r"^(?:who\s+is|who\s+was|what\s+is|what\s+are|tell\s+me\s+about|explain|define|summarize)\s+(.+)$",
            raw,
            re.IGNORECASE,
        )
        if qa_match:
            topic = qa_match.group(1).strip(" ?.")
            # Avoid stealing "what is the time" or "what is my volume"
            if re.search(r"\b(time|date|day|today)\b", topic.lower()) and len(topic.split()) <= 4:
                return ParsedIntent("time_now", raw)
            return ParsedIntent("wiki", raw, {"topic": topic})

        # 10. Current time / date
        if re.search(r"\b(what\s+time|current\s+time|what(?:'s| is)\s+today(?:'s)?\s+date|date\s+today)\b", lower):
            return ParsedIntent("time_now", raw)

        # 11. Help
        if re.match(r"^(?:help|commands|what\s+can\s+you\s+do|capabilities|\?)$", lower):
            return ParsedIntent("help", raw)

        # 12. Conversational greetings / thanks
        if re.match(r"^(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)|howdy)\b", lower):
            return ParsedIntent("greeting", raw)
        if re.match(r"^(?:thanks?|thank\s+you|thx|awesome|great|nice)\b", lower):
            return ParsedIntent("gratitude", raw)

        return ParsedIntent("unknown", raw, confidence=0.3)

    @staticmethod
    def _extract_reminder_title(text: str, kind: str) -> str:
        cleaned = text.strip()
        patterns = [
            r"^(?:please\s+)?remind\s+me\s+(?:to\s+|about\s+|that\s+)?",
            r"^(?:please\s+)?(?:set|add|create|schedule)\s+(?:a\s+|an\s+)?(?:reminder|alarm)\s+(?:to\s+|for\s+|about\s+)?",
            r"^(?:wake\s+me\s+up)\s*(?:to\s+|for\s+)?",
        ]
        for pat in patterns:
            cleaned = re.sub(pat, "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^(?:to|for|about)\s+", "", cleaned, flags=re.IGNORECASE).strip(" .,-")
        if not cleaned:
            return "Alarm" if kind == "alarm" else "Reminder"
        return cleaned[0].upper() + cleaned[1:]

    @staticmethod
    def _extract_weather_city(text: str) -> str:
        m = re.search(
            r"\b(?:in|for|at)\s+([a-zA-Z][a-zA-Z\s,.-]{1,40}?)(?:\s+(?:right\s+now|today|please|now))?$",
            text.strip(" ?!."),
            re.IGNORECASE,
        )
        if m:
            candidate = m.group(1).strip(" ?.!,").strip()
            if candidate.lower() not in ("today", "now", "right now", "my area", "here"):
                return candidate
        return ""

    @staticmethod
    def _extract_news_topic(text: str) -> str:
        lower = text.lower()
        for known in ("technology", "tech", "world", "science", "business", "sports", "health", "entertainment"):
            if re.search(rf"\b{known}\b", lower):
                return known
        m = re.search(r"\b(?:about|on|for)\s+(.+)$", text.strip(" ?!."), re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            if candidate.lower() not in ("today", "now", "the world"):
                return candidate
        return ""

    @staticmethod
    def _extract_file_query(text: str) -> dict[str, str | None]:
        cleaned = text.strip()
        location_hint = None
        m_dir = re.search(r"\b(?:in|on|inside)\s+(desktop|documents|downloads)\b", cleaned, re.IGNORECASE)
        if m_dir:
            location_hint = m_dir.group(1).lower()
            cleaned = (cleaned[: m_dir.start()] + " " + cleaned[m_dir.end() :]).strip()

        cleaned = re.sub(
            r"^(?:please\s+)?(?:find|search\s+(?:for\s+)?|look\s*up\s+|locate\s+)(?:my\s+)?(?:files?|documents?)?\s*(?:named\s+|called\s+)?",
            "",
            cleaned,
            flags=re.IGNORECASE,
        ).strip(" ?.")

        ext_match = re.search(r"\b(pdf|docx?|xlsx?|pptx?|txt|py|md|png|jpg|csv|zip)\b", cleaned, re.IGNORECASE)
        extension = None
        if ext_match and len(cleaned.split()) > 1 and not cleaned.startswith("*."):
            ext_word = ext_match.group(1).lower()
            # Only treat as extension filter if not part of explicit filename like "report.pdf"
            if f".{ext_word}" not in cleaned.lower():
                extension = ext_word
                cleaned = re.sub(rf"\b{re.escape(ext_match.group(1))}\b", "", cleaned, flags=re.IGNORECASE).strip()

        cleaned = re.sub(r"\b(?:files?|documents?)\b", "", cleaned, flags=re.IGNORECASE).strip()
        return {"query": cleaned, "extension": extension, "folder": location_hint}


# ---------------------------------------------------------------------------
# Optional LLM Intent Planner & Conversational Responder
# ---------------------------------------------------------------------------


class LLMPlanner:
    """Optional cloud LLM integration (Gemini or OpenAI) for complex intent planning."""

    SYSTEM_PROMPT = (
        "You are an AI desktop assistant planner. Convert the user's request into JSON with keys:\n"
        '  "tasks": list of {"intent": <intent_name>, "params": <dict>}\n'
        '  "reply": optional short friendly reply when no tool is needed.\n'
        "Allowed intents and params:\n"
        "- weather: {\"location\": \"\"}\n"
        "- wiki: {\"topic\": \"...\"}\n"
        "- news: {\"topic\": \"\"}\n"
        "- reminder_add: {\"title\": \"...\", \"time_text\": \"in 10 minutes\"}\n"
        "- alarm_add: {\"title\": \"...\", \"time_text\": \"at 7:00 am\"}\n"
        "- reminder_list: {}\n"
        "- reminder_complete: {\"query\": \"...\"}\n"
        "- reminder_delete: {\"query\": \"...\"}\n"
        "- volume_set: {\"level\": 50}\n"
        "- volume_adjust: {\"delta\": 10}\n"
        "- volume_mute: {}\n"
        "- volume_unmute: {}\n"
        "- volume_get: {}\n"
        "- file_search: {\"query\": \"...\", \"extension\": null, \"folder\": null}\n"
        "- routine_run: {\"name\": \"...\"}\n"
        "Return ONLY valid JSON."
    )

    def __init__(self, provider: str = "auto", gemini_key: str = "", openai_key: str = "") -> None:
        self.provider = provider
        self.gemini_key = gemini_key.strip()
        self.openai_key = openai_key.strip()

    @property
    def is_available(self) -> bool:
        if self.provider == "local":
            return False
        if self.provider == "gemini":
            return bool(self.gemini_key)
        if self.provider == "openai":
            return bool(self.openai_key)
        return bool(self.gemini_key or self.openai_key)

    def plan(self, user_text: str) -> tuple[list[ParsedIntent], str | None]:
        """Use Gemini or OpenAI to parse complex natural language into ParsedIntents."""
        if not self.is_available:
            return [], None

        raw_json = ""
        if (self.provider in ("auto", "gemini")) and self.gemini_key:
            raw_json = self._call_gemini(user_text)
        elif (self.provider in ("auto", "openai")) and self.openai_key:
            raw_json = self._call_openai(user_text)

        if not raw_json:
            return [], None

        # Strip markdown fences if present
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_json.strip(), flags=re.IGNORECASE)
        data = json.loads(cleaned)
        intents: list[ParsedIntent] = []
        for item in data.get("tasks", []):
            intent_name = str(item.get("intent", "")).strip()
            params = dict(item.get("params") or {})
            if intent_name in ("reminder_add", "alarm_add") and "time_text" in params:
                due, _ = parse_natural_time(str(params.pop("time_text")))
                params["due_at"] = due.isoformat(timespec="seconds") if due else None
            if intent_name:
                intents.append(ParsedIntent(intent=intent_name, raw_text=user_text, params=params))
        return intents, data.get("reply")

    def _call_gemini(self, user_text: str) -> str:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={self.gemini_key}"
        )
        payload = {
            "contents": [
                {"role": "user", "parts": [{"text": f"{self.SYSTEM_PROMPT}\n\nUser: {user_text}"}]}
            ],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        resp = requests.post(url, json=payload, timeout=10.0)
        resp.raise_for_status()
        candidates = resp.json().get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts)

    def _call_openai(self, user_text: str) -> str:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self.openai_key}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-4o-mini",
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {"role": "user", "content": user_text},
            ],
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=10.0)
        resp.raise_for_status()
        choices = resp.json().get("choices") or []
        if not choices:
            return ""
        return choices[0].get("message", {}).get("content", "")
