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

