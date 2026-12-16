"""Thread-safe JSON persistence for reminders, alarms, and routines."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from .config import DEFAULT_DATA_DIR
from .models import ReminderItem, Routine


BUILTIN_ROUTINES: list[Routine] = [
    Routine(
        name="morning briefing",
        description="Get current weather, top news headlines, and your active reminders.",
        commands=[
            "what is the weather",
            "top news headlines",
            "list my reminders",
        ],
        builtin=True,
    ),
    Routine(
        name="focus mode",
        description="Lower volume to 15% and set a 25-minute Pomodoro focus alarm.",
        commands=[
            "set volume to 15%",
            "set an alarm in 25 minutes for Focus session complete",
        ],
        builtin=True,
    ),
    Routine(
        name="evening wrap-up",
        description="Check world news headlines and review pending reminders.",
        commands=[
            "world news headlines",
            "list my reminders",
        ],
        builtin=True,
    ),
]


class AssistantStorage:
    """Persists reminders, alarms, and automation routines to JSON."""

    def __init__(self, state_path: Path | None = None) -> None:
        self.state_path = state_path or (DEFAULT_DATA_DIR / "state.json")
        self._lock = threading.RLock()
        self._reminders: list[ReminderItem] = []
        self._routines: dict[str, Routine] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            for r in BUILTIN_ROUTINES:
                self._routines[r.name.lower()] = Routine(
                    name=r.name,
                    commands=list(r.commands),
                    description=r.description,
                    builtin=True,
                )

            if not self.state_path.exists():
                self._save()
                return

            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return

            self._reminders = [
                ReminderItem.from_dict(item) for item in raw.get("reminders", [])
            ]
            for item in raw.get("routines", []):
                routine = Routine.from_dict(item)
                self._routines[routine.name.lower()] = routine

    def _save(self) -> None:
        with self._lock:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "reminders": [r.to_dict() for r in self._reminders],
                "routines": [
                    r.to_dict() for r in self._routines.values() if not r.builtin
                ],
            }
            self.state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # -- Reminders & Alarms --

    def add_reminder(self, item: ReminderItem) -> ReminderItem:
        with self._lock:
            self._reminders.append(item)
            self._save()
            return item

    def list_reminders(self, include_completed: bool = False) -> list[ReminderItem]:
        with self._lock:
            items = list(self._reminders)
            if not include_completed:
                items = [r for r in items if not r.completed]
            items.sort(key=lambda r: r.due_at)
            return items

    def get_due_reminders(self, now_iso: str) -> list[ReminderItem]:
        with self._lock:
            due = [
                r
                for r in self._reminders
                if not r.completed and not r.triggered and r.due_at <= now_iso
            ]
            return due

    def mark_triggered(self, item_id: str) -> ReminderItem | None:
        with self._lock:
            for r in self._reminders:
                if r.id == item_id:
                    r.triggered = True
                    self._save()
                    return r
            return None

    def complete_reminder(self, query: str) -> ReminderItem | None:
        """Complete/dismiss a reminder by id, 1-based index, or title substring."""
        with self._lock:
            active = self.list_reminders(include_completed=False)
            target = self._match_item(active, query)
            if target is None:
                return None
            target.completed = True
            self._save()
            return target

    def delete_reminder(self, query: str) -> ReminderItem | None:
        with self._lock:
            active = self.list_reminders(include_completed=False)
            target = self._match_item(active, query) or self._match_item(self._reminders, query)
            if target is None:
                return None
            self._reminders = [r for r in self._reminders if r.id != target.id]
            self._save()
            return target

    def clear_completed(self) -> int:
        with self._lock:
            before = len(self._reminders)
            self._reminders = [r for r in self._reminders if not r.completed]
            removed = before - len(self._reminders)
            if removed:
                self._save()
            return removed

    @staticmethod
    def _match_item(items: list[ReminderItem], query: str) -> ReminderItem | None:
        q = query.strip().lower()
        if not q:
            return None
        if q.isdigit():
            idx = int(q) - 1
            if 0 <= idx < len(items):
                return items[idx]
        for r in items:
            if r.id.lower() == q:
                return r
        for r in items:
            if q in r.title.lower():
                return r
        return None

    # -- Routines --

    def list_routines(self) -> list[Routine]:
        with self._lock:
            return sorted(self._routines.values(), key=lambda r: (not r.builtin, r.name.lower()))

    def get_routine(self, name: str) -> Routine | None:
        with self._lock:
            key = name.strip().lower()
            if key in self._routines:
                return self._routines[key]
            for r_key, routine in self._routines.items():
                if key in r_key or r_key in key:
                    return routine
            return None

    def save_routine(self, routine: Routine) -> Routine:
        with self._lock:
            self._routines[routine.name.lower()] = routine
            self._save()
            return routine

    def delete_routine(self, name: str) -> bool:
        with self._lock:
            key = name.strip().lower()
            routine = self._routines.get(key)
            if routine and not routine.builtin:
                del self._routines[key]
                self._save()
                return True
            return False
