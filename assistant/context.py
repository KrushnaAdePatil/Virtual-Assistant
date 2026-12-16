"""Conversational memory and context tracking across turns."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConversationContext:
    """Stores recent entities and history to support natural follow-ups."""

    last_city: str = ""
    last_wiki_topic: str = ""
    last_news_topic: str = ""
    last_files: list[dict[str, Any]] = field(default_factory=list)
    last_intent: str = ""
    history: list[dict[str, str]] = field(default_factory=list)

    def add_turn(self, role: str, text: str) -> None:
        self.history.append({"role": role, "text": text})
        if len(self.history) > 20:
            self.history = self.history[-20:]
