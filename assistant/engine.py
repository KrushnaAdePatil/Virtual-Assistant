"""Core Virtual Assistant engine: orchestrates NLU, multi-task execution, routines, and conversational feedback."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .config import AssistantConfig
from .context import ConversationContext
from .models import AssistantResponse, ParsedIntent, ReminderItem, Routine, TaskResult
from .nlp import LLMPlanner, LocalCommandParser, split_commands
from .services.files import FileSearchService
from .services.news import NewsService
from .services.notifications import NotificationService
from .services.volume import VolumeService
from .services.weather import WeatherService
from .services.wiki import WikipediaService
from .storage import AssistantStorage


class AssistantEngine:
    """Executes single and multi-step productivity commands with conversational feedback."""

    def __init__(
        self,
        config: AssistantConfig | None = None,
        storage: AssistantStorage | None = None,
        weather: WeatherService | None = None,
        wiki: WikipediaService | None = None,
        news: NewsService | None = None,
        volume: VolumeService | None = None,
        files: FileSearchService | None = None,
        notifier: NotificationService | None = None,
    ) -> None:
        self.config = config or AssistantConfig.load()
        self.storage = storage or AssistantStorage()
        self.context = ConversationContext()
        self.parser = LocalCommandParser()
        self.llm = LLMPlanner(
            provider=self.config.llm_provider,
            gemini_key=self.config.gemini_api_key,
            openai_key=self.config.openai_api_key,
        )

        self.weather = weather or WeatherService()
        self.wiki = wiki or WikipediaService()
        self.news = news or NewsService()
        self.volume = volume or VolumeService()
        self.files = files or FileSearchService(self.config.search_roots)
        self.notifier = notifier or NotificationService(
            enable_sound=self.config.enable_sound,
            enable_desktop=self.config.enable_desktop_notifications,
        )

    def reload_config(self, config: AssistantConfig) -> None:
        """Apply updated user configuration across services."""
        self.config = config
        self.files.update_roots(config.search_roots)
        self.notifier.enable_sound = config.enable_sound
        self.notifier.enable_desktop = config.enable_desktop_notifications
        self.llm = LLMPlanner(
            provider=config.llm_provider,
            gemini_key=config.gemini_api_key,
            openai_key=config.openai_api_key,
        )

    def handle(self, user_input: str) -> AssistantResponse:
        """Process a natural language command (single or multi-task) and return conversational feedback."""
        text = user_input.strip()
        if not text:
            return AssistantResponse(
                message="I'm ready whenever you are! Ask for the weather, news, Wikipedia summaries, reminders, volume control, or file searches.",
                suggestions=["What's the weather?", "Top tech news", "Morning briefing"],
            )

        self.context.add_turn("user", text)

        # 1. Parse locally first (fast, deterministic, supports compound commands)
        known_routines = [r.name for r in self.storage.list_routines()]
        clauses = split_commands(text)
        parsed_intents = [
            self.parser.parse_single(clause, known_routines=known_routines) for clause in clauses
        ]
        used_llm = False

        # 2. If any clause is unknown and an LLM key is configured, delegate to LLM planner
        if any(p.intent == "unknown" for p in parsed_intents) and self.llm.is_available:
            try:
                llm_intents, direct_reply = self.llm.plan(text)
                if llm_intents:
                    parsed_intents = llm_intents
                    used_llm = True
                elif direct_reply:
                    self.context.add_turn("assistant", direct_reply)
                    return AssistantResponse(message=direct_reply, used_llm=True)
            except Exception:
                # Fall back cleanly to local NLU without failing the user
                pass

        # 3. Execute all tasks in order
        results: list[TaskResult] = []
        for parsed in parsed_intents:
            results.append(self._execute_intent(parsed))

        # 4. Compose unified conversational response
        reply_text = self._compose_reply(results)
        suggestions = self._build_suggestions(results)
        self.context.add_turn("assistant", reply_text)

        return AssistantResponse(
            message=reply_text,
            results=results,
            suggestions=suggestions,
            used_llm=used_llm,
        )

    def _execute_intent(self, parsed: ParsedIntent) -> TaskResult:
        intent = parsed.intent
        params = parsed.params
        self.context.last_intent = intent

        try:
            if intent == "weather":
                return self._do_weather(params)
            if intent == "wiki":
                return self._do_wiki(params)
            if intent == "news":
                return self._do_news(params)
            if intent in ("reminder_add", "alarm_add"):
                kind = "alarm" if intent == "alarm_add" else "reminder"
                return self._do_add_reminder(params, kind=kind)
            if intent == "reminder_list":
                return self._do_list_reminders()
            if intent == "reminder_complete":
                return self._do_complete_reminder(params)
            if intent == "reminder_delete":
                return self._do_delete_reminder(params)
            if intent == "volume_get":
                return self._do_volume_get()
            if intent == "volume_set":
                return self._do_volume_set(params)
            if intent == "volume_adjust":
                return self._do_volume_adjust(params)
            if intent == "volume_mute":
                return self._do_volume_mute(True)
            if intent == "volume_unmute":
                return self._do_volume_mute(False)
            if intent == "file_search":
                return self._do_file_search(params)
            if intent == "file_open":
                return self._do_file_open(params)
            if intent == "routine_run":
                return self._do_routine_run(params)
            if intent == "routine_create":
                return self._do_routine_create(params)
            if intent == "routine_list":
                return self._do_routine_list()
            if intent == "routine_delete":
                return self._do_routine_delete(params)
            if intent == "time_now":
                now = datetime.now()
                return TaskResult(
                    "time_now",
                    True,
                    f"It's currently {now.strftime('%I:%M %p')} on {now.strftime('%A, %B %d, %Y')}.",
                    {"datetime": now.isoformat()},
                )
            if intent == "greeting":
                hour = datetime.now().hour
                part = "morning" if hour < 12 else ("afternoon" if hour < 17 else "evening")
                return TaskResult(
                    "greeting",
                    True,
                    f"Good {part}! I'm ready to help—ask for weather, Wikipedia, news, reminders, volume, file lookups, or run a routine like 'morning briefing'.",
                )
            if intent == "gratitude":
                return TaskResult("gratitude", True, "Happy to help! Let me know what's next.")
            if intent == "help":
                return TaskResult("help", True, self._help_text())

            return TaskResult(
                "unknown",
                False,
                f"I didn't quite catch '{parsed.raw_text}'. Try things like:\n"
                "• \"Weather in Tokyo\"\n"
                "• \"Wikipedia Ada Lovelace\"\n"
                "• \"Tech news headlines\"\n"
                "• \"Remind me in 15 minutes to stretch\"\n"
                "• \"Set volume to 40%\" or \"Find resume pdf\"\n"
                "• Or chain them: \"Check weather in London, set volume to 30%, and list my reminders\"",
            )
        except Exception as exc:
            return TaskResult(intent, False, f"Couldn't complete {intent}: {exc}")

    # -- Individual task handlers --

    def _do_weather(self, params: dict[str, Any]) -> TaskResult:
        location = (params.get("location") or "").strip()
        if not location:
            location = self.config.default_city or self.context.last_city
        data = self.weather.get_weather(location or None, unit=self.config.temperature_unit)
        self.context.last_city = data["city"]
        sym = data["unit_symbol"]
        hi_lo = ""
        if data.get("high") is not None and data.get("low") is not None:
            hi_lo = f" (High {data['high']}{sym} / Low {data['low']}{sym})"
        msg = (
            f"Weather in {data['location']}: {data['condition']}, {data['temperature']}{sym}"
            f" (feels like {data['feels_like']}{sym}){hi_lo}. "
            f"Humidity {data['humidity']}%, wind {data['wind_kmh']} km/h."
        )
        return TaskResult("weather", True, msg, data)

    def _do_wiki(self, params: dict[str, Any]) -> TaskResult:
        topic = (params.get("topic") or "").strip() or self.context.last_wiki_topic
        if not topic:
            return TaskResult("wiki", False, "Which topic would you like me to look up on Wikipedia?")
        data = self.wiki.get_summary(topic)
        self.context.last_wiki_topic = data["title"]
        subtitle = f" ({data['description']})" if data.get("description") else ""
        msg = f"Wikipedia — {data['title']}{subtitle}:\n{data['summary']}\nSource: {data['url']}"
        return TaskResult("wiki", True, msg, data)

    def _do_news(self, params: dict[str, Any]) -> TaskResult:
        topic = (params.get("topic") or "").strip()
        if topic:
            self.context.last_news_topic = topic
        headlines = self.news.get_headlines(topic or None, limit=5)
        label = f"{topic.title()} " if topic else "Top "
        lines = [f"{label}News Headlines:"]
        for i, item in enumerate(headlines, start=1):
            lines.append(f"  {i}. {item['title']} ({item['source']})")
        return TaskResult("news", True, "\n".join(lines), {"headlines": headlines, "topic": topic})

    def _do_add_reminder(self, params: dict[str, Any], kind: str) -> TaskResult:
        title = (params.get("title") or ("Alarm" if kind == "alarm" else "Reminder")).strip()
        due_iso = params.get("due_at")
        if not due_iso:
            default_due = (datetime.now() + timedelta(minutes=10)).replace(microsecond=0)
            due_iso = default_due.isoformat(timespec="seconds")
            note = " (no time specified, defaulted to 10 minutes from now)"
        else:
            note = ""

        item = ReminderItem(title=title, due_at=due_iso, kind=kind)
        self.storage.add_reminder(item)
        due_dt = item.due_datetime()
        label = "Alarm" if kind == "alarm" else "Reminder"
        msg = (
            f"{label} set: \"{item.title}\" for "
            f"{due_dt.strftime('%I:%M %p on %b %d')}{note}."
        )
        return TaskResult(f"{kind}_add", True, msg, item.to_dict())

    def _do_list_reminders(self) -> TaskResult:
        items = self.storage.list_reminders(include_completed=False)
        if not items:
            return TaskResult("reminder_list", True, "You have no active reminders or alarms.", {"items": []})
        lines = [f"Active Reminders & Alarms ({len(items)}):"]
        for i, item in enumerate(items, start=1):
            tag = "Alarm" if item.kind == "alarm" else "Reminder"
            due_str = item.due_datetime().strftime("%b %d, %I:%M %p")
            lines.append(f"  {i}. [{tag}] {item.title} — due {due_str}")
        return TaskResult(
            "reminder_list",
            True,
            "\n".join(lines),
            {"items": [it.to_dict() for it in items]},
        )

    def _do_complete_reminder(self, params: dict[str, Any]) -> TaskResult:
        query = (params.get("query") or "").strip()
        item = self.storage.complete_reminder(query)
        if item is None:
            return TaskResult("reminder_complete", False, f"No active reminder or alarm matched '{query}'.")
        return TaskResult("reminder_complete", True, f"Marked \"{item.title}\" as completed.", item.to_dict())

    def _do_delete_reminder(self, params: dict[str, Any]) -> TaskResult:
        query = (params.get("query") or "").strip()
        item = self.storage.delete_reminder(query)
        if item is None:
            return TaskResult("reminder_delete", False, f"No reminder or alarm matched '{query}'.")
        return TaskResult("reminder_delete", True, f"Removed \"{item.title}\".", item.to_dict())

    def _do_volume_get(self) -> TaskResult:
        status = self.volume.get_status()
        mute_note = " (muted)" if status["muted"] else ""
        return TaskResult("volume_get", True, f"System volume is currently at {status['volume']}%{mute_note}.", status)

    def _do_volume_set(self, params: dict[str, Any]) -> TaskResult:
        level = int(params.get("level", 50))
        status = self.volume.set_volume(level)
        return TaskResult("volume_set", True, f"System volume set to {status['volume']}%.", status)

    def _do_volume_adjust(self, params: dict[str, Any]) -> TaskResult:
        delta = int(params.get("delta", 10))
        status = self.volume.adjust_volume(delta)
        direction = "increased" if delta >= 0 else "decreased"
        return TaskResult(
            "volume_adjust",
            True,
            f"Volume {direction} to {status['volume']}%.",
            status,
        )

    def _do_volume_mute(self, muted: bool) -> TaskResult:
        status = self.volume.set_mute(muted)
        state = "muted" if status["muted"] else f"unmuted (at {status['volume']}%)"
        return TaskResult("volume_mute" if muted else "volume_unmute", True, f"System audio is now {state}.", status)

    def _do_file_search(self, params: dict[str, Any]) -> TaskResult:
        query = (params.get("query") or "").strip()
        extension = params.get("extension")
        folder = params.get("folder")

        roots = None
        if folder:
            candidate = Path.home() / folder.capitalize()
            if candidate.exists():
                roots = [str(candidate)]

        if not query and not extension:
            return TaskResult("file_search", False, "Tell me a file name, keyword, or extension to search for (e.g., 'find report pdf').")

        matches = self.files.search(query=query, roots=roots, extension=extension, limit=10)
        self.context.last_files = matches
        if not matches:
            desc = query or f"*.{extension}"
            return TaskResult("file_search", True, f"No files matched '{desc}'.", {"files": []})

        lines = [f"Found {len(matches)} matching file(s):"]
        for i, f in enumerate(matches, start=1):
            lines.append(f"  {i}. {f['name']} ({f['size_human']}, {f['modified']}) — {f['path']}")
        lines.append("Tip: Say 'open file 1' or 'reveal file 1 in explorer'.")
        return TaskResult("file_search", True, "\n".join(lines), {"files": matches})

    def _do_file_open(self, params: dict[str, Any]) -> TaskResult:
        idx = int(params.get("index", 1)) - 1
        reveal = bool(params.get("reveal", False))
        if not self.context.last_files:
            return TaskResult("file_open", False, "Search for a file first before opening one by number.")
        if idx < 0 or idx >= len(self.context.last_files):
            return TaskResult("file_open", False, f"Please pick a file number between 1 and {len(self.context.last_files)}.")
        target = self.context.last_files[idx]
        if reveal:
            self.files.reveal_in_explorer(target["path"])
            return TaskResult("file_open", True, f"Revealed {target['name']} in Explorer.", target)
        self.files.open_file(target["path"])
        return TaskResult("file_open", True, f"Opened {target['name']}.", target)

    def _do_routine_run(self, params: dict[str, Any]) -> TaskResult:
        name = (params.get("name") or "").strip()
        routine = self.storage.get_routine(name)
        if routine is None:
            available = ", ".join(r.name for r in self.storage.list_routines())
            return TaskResult(
                "routine_run",
                False,
                f"I couldn't find a routine named '{name}'. Available routines: {available}.",
            )
        sub_outputs: list[str] = [f"Running routine '{routine.name}' ({len(routine.commands)} tasks):"]
        all_ok = True
        known_routines = [r.name for r in self.storage.list_routines()]
        for cmd in routine.commands:
            parsed = self.parser.parse_single(cmd, known_routines=known_routines)
            res = self._execute_intent(parsed)
            all_ok = all_ok and res.success
            sub_outputs.append(f"• {res.summary}")
        return TaskResult("routine_run", all_ok, "\n".join(sub_outputs), {"routine": routine.to_dict()})

    def _do_routine_create(self, params: dict[str, Any]) -> TaskResult:
        name = (params.get("name") or "").strip()
        commands = [c for c in params.get("commands", []) if c.strip()]
        if not name or not commands:
            return TaskResult(
                "routine_create",
                False,
                "Please specify a routine name and at least one command, e.g. \"create routine 'study' to set volume to 20% and remind me in 45 minutes to take a break\".",
            )
        routine = Routine(name=name, commands=commands, description=f"Custom routine ({len(commands)} steps)")
        self.storage.save_routine(routine)
        return TaskResult(
            "routine_create",
            True,
            f"Saved routine '{routine.name}' with {len(commands)} step(s): {', '.join(commands)}. Run it anytime with \"run {routine.name}\".",
            routine.to_dict(),
        )

    def _do_routine_list(self) -> TaskResult:
        routines = self.storage.list_routines()
        lines = ["Available Productivity Routines:"]
        for r in routines:
            kind = "Built-in" if r.builtin else "Custom"
            lines.append(f"  • {r.name} [{kind}]: {r.description or ' -> '.join(r.commands)}")
        return TaskResult("routine_list", True, "\n".join(lines), {"routines": [r.to_dict() for r in routines]})

    def _do_routine_delete(self, params: dict[str, Any]) -> TaskResult:
        name = (params.get("name") or "").strip()
        if self.storage.delete_routine(name):
            return TaskResult("routine_delete", True, f"Deleted custom routine '{name}'.")
        return TaskResult("routine_delete", False, f"Could not delete routine '{name}' (it may be built-in or not exist).")

    @staticmethod
    def _compose_reply(results: list[TaskResult]) -> str:
        if len(results) == 1:
            return results[0].summary
        lines = [f"Completed {sum(1 for r in results if r.success)}/{len(results)} tasks:"]
        for idx, res in enumerate(results, start=1):
            prefix = "✓" if res.success else "!"
            lines.append(f"\n[{prefix} Task {idx}] {res.summary}")
        return "\n".join(lines)

    @staticmethod
    def _build_suggestions(results: list[TaskResult]) -> list[str]:
        intents = {r.intent for r in results}
        if "file_search" in intents:
            return ["Open file 1", "Reveal file 1 in explorer"]
        if "weather" in intents:
            return ["Top news headlines", "Run morning briefing"]
        if "reminder_add" in intents or "alarm_add" in intents:
            return ["List my reminders", "Run focus mode"]
        return ["Morning briefing", "Focus mode", "List my reminders"]

    @staticmethod
    def _help_text() -> str:
        return (
            "Here's what I can do for you:\n"
            "• Weather: \"What's the weather in Tokyo?\" or \"Forecast\"\n"
            "• Wikipedia: \"Wikipedia Quantum Computing\" or \"Who is Marie Curie?\"\n"
            "• News: \"Tech news headlines\" or \"Latest world news\"\n"
            "• Reminders & Alarms: \"Remind me in 15 minutes to stretch\" or \"Set alarm for 7:00 AM\"\n"
            "• System Volume: \"Set volume to 45%\", \"Turn volume up 15\", \"Mute\"\n"
            "• File Lookup: \"Find resume pdf\" or \"Search for *.py in Documents\"\n"
            "• Multi-Task & Routines: Chain tasks with 'and' / commas, or say \"Morning briefing\" / \"Focus mode\"."
        )
