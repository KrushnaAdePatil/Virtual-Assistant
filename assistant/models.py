"""Data models for tasks, reminders, alarms, routines, and responses."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
import uuid


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@dataclass
class ReminderItem:
    """Represents a scheduled reminder or alarm."""

    title: str
    due_at: str  # ISO-8601 local datetime string
    kind: str = "reminder"  # "reminder" or "alarm"
    id: str = field(default_factory=lambda: _new_id("rem"))
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    completed: bool = False
    triggered: bool = False

    def due_datetime(self) -> datetime:
        """Parse due_at into a naive local datetime."""
        return datetime.fromisoformat(self.due_at)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "due_at": self.due_at,
            "kind": self.kind,
            "created_at": self.created_at,
            "completed": self.completed,
            "triggered": self.triggered,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReminderItem":
        return cls(
            id=data.get("id") or _new_id("rem"),
            title=data["title"],
            due_at=data["due_at"],
            kind=data.get("kind", "reminder"),
            created_at=data.get("created_at") or datetime.now().isoformat(timespec="seconds"),
            completed=bool(data.get("completed", False)),
            triggered=bool(data.get("triggered", False)),
        )


@dataclass
class Routine:
    """A saved multi-task automation routine."""

    name: str
    commands: list[str]
    description: str = ""
    builtin: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "commands": self.commands,
            "description": self.description,
            "builtin": self.builtin,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Routine":
        return cls(
            name=data["name"],
            commands=list(data.get("commands", [])),
            description=data.get("description", ""),
            builtin=bool(data.get("builtin", False)),
        )


@dataclass
class ParsedIntent:
    """Structured intent extracted from a natural language command."""

    intent: str
    raw_text: str
    params: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0


@dataclass
class TaskResult:
    """Result of executing a single parsed intent."""

    intent: str
    success: bool
    summary: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class AssistantResponse:
    """Final conversational response returned to the UI or CLI."""

    message: str
    results: list[TaskResult] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    used_llm: bool = False
