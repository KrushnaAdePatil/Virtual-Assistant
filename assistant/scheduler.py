"""Background scheduler that monitors due reminders and alarms."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable

from .models import ReminderItem
from .services.notifications import NotificationService
from .storage import AssistantStorage


class ReminderScheduler:
    """Polls storage on a background thread and fires notifications when items are due."""

    def __init__(
        self,
        storage: AssistantStorage,
        notifier: NotificationService,
        on_due: Callable[[ReminderItem], None] | None = None,
        poll_interval: float = 1.0,
    ) -> None:
        self.storage = storage
        self.notifier = notifier
        self.on_due = on_due
        self.poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="ReminderScheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def check_once(self, now: datetime | None = None) -> list[ReminderItem]:
        """Check for due reminders once (useful for deterministic testing)."""
        ref = (now or datetime.now()).isoformat(timespec="seconds")
        due_items = self.storage.get_due_reminders(ref)
        fired: list[ReminderItem] = []
        for item in due_items:
            self.storage.mark_triggered(item.id)
            label = "Alarm" if item.kind == "alarm" else "Reminder"
            self.notifier.show_desktop_notification(
                title=f"Virtual Assistant — {label}",
                message=item.title,
                is_alarm=(item.kind == "alarm"),
            )
            if self.on_due:
                try:
                    self.on_due(item)
                except Exception:
                    pass
            fired.append(item)
        return fired

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.check_once()
            except Exception:
                pass
            self._stop_event.wait(self.poll_interval)
