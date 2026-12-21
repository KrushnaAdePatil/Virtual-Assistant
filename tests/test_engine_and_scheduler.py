"""Integration tests for AssistantEngine, multi-task routines, and ReminderScheduler."""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

from assistant.config import AssistantConfig
from assistant.engine import AssistantEngine
from assistant.models import ReminderItem
from assistant.scheduler import ReminderScheduler
from assistant.services.files import FileSearchService
from assistant.services.notifications import NotificationService
from assistant.storage import AssistantStorage


def _make_engine(tmp_path):
    storage = AssistantStorage(state_path=tmp_path / "state.json")
    cfg = AssistantConfig(
        search_roots=[str(tmp_path)],
        enable_sound=False,
        enable_desktop_notifications=False,
    )

    weather = MagicMock()
    weather.get_weather.return_value = {
        "location": "London, United Kingdom",
        "city": "London",
        "temperature": 14.0,
        "feels_like": 13.0,
        "humidity": 70,
        "wind_kmh": 15.0,
        "condition": "Overcast",
        "high": 16.0,
        "low": 9.0,
        "unit_symbol": "°C",
    }

    wiki = MagicMock()
    wiki.get_summary.return_value = {
        "title": "Python (programming language)",
        "description": "General-purpose programming language",
        "summary": "Python is a high-level programming language.",
        "url": "https://en.wikipedia.org/wiki/Python_(programming_language)",
    }

    news = MagicMock()
    news.get_headlines.return_value = [
        {"title": "New Python Release", "source": "DevNews", "link": "https://example.com", "published": ""}
    ]

    volume = MagicMock()
    volume.get_status.return_value = {"volume": 50, "muted": False}
    volume.set_volume.side_effect = lambda lvl: {"volume": lvl, "muted": False}
    volume.adjust_volume.side_effect = lambda d: {"volume": 50 + d, "muted": False}
    volume.set_mute.side_effect = lambda m: {"volume": 50, "muted": m}

    notifier = NotificationService(enable_sound=False, enable_desktop=False)
    files = FileSearchService([str(tmp_path)])

    engine = AssistantEngine(
        config=cfg,
        storage=storage,
        weather=weather,
        wiki=wiki,
        news=news,
        volume=volume,
        files=files,
        notifier=notifier,
    )
    return engine, storage, notifier


def test_multitask_command_and_persistence(tmp_path):
    engine, storage, _ = _make_engine(tmp_path)

    resp = engine.handle(
        "Check weather in London, set volume to 35%, and remind me in 10 minutes to join standup"
    )
    assert len(resp.results) == 3
    assert all(r.success for r in resp.results)
    assert "London" in resp.message
    assert "35%" in resp.message
    assert "Join standup" in resp.message

    # Verify reminder persisted to disk
    reloaded = AssistantStorage(state_path=tmp_path / "state.json")
    items = reloaded.list_reminders()
    assert len(items) == 1
    assert items[0].title == "Join standup"


def test_custom_routine_creation_and_execution(tmp_path):
    engine, _, _ = _make_engine(tmp_path)

    create_resp = engine.handle(
        "create routine 'deep work' to set volume to 15% and remind me in 25 minutes to take a break"
    )
    assert create_resp.results[0].success

    run_resp = engine.handle("run deep work")
    assert run_resp.results[0].success
    assert "15%" in run_resp.message
    assert "Take a break" in run_resp.message


def test_scheduler_fires_due_reminders_once(tmp_path):
    _, storage, notifier = _make_engine(tmp_path)
    past_due = (datetime.now() - timedelta(seconds=5)).isoformat(timespec="seconds")
    future_due = (datetime.now() + timedelta(minutes=10)).isoformat(timespec="seconds")

    r_due = storage.add_reminder(ReminderItem(title="Stretch now", due_at=past_due, kind="alarm"))
    storage.add_reminder(ReminderItem(title="Later task", due_at=future_due, kind="reminder"))

    fired_titles = []
    scheduler = ReminderScheduler(
        storage=storage,
        notifier=notifier,
        on_due=lambda item: fired_titles.append(item.title),
    )

    first = scheduler.check_once()
    assert [it.id for it in first] == [r_due.id]
    assert fired_titles == ["Stretch now"]

    # Calling check_once again should NOT re-fire already triggered item
    second = scheduler.check_once()
    assert second == []
