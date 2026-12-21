"""Tests for natural language time parsing, command splitting, and intent extraction."""

from datetime import datetime

from assistant.nlp import LocalCommandParser, parse_natural_time, split_commands


def test_parse_natural_time_relative():
    ref = datetime(2026, 12, 15, 10, 0, 0)
    due, rem = parse_natural_time("remind me in 15 minutes to drink water", now=ref)
    assert due == datetime(2026, 12, 15, 10, 15, 0)
    assert "drink water" in rem

    due2, _ = parse_natural_time("set alarm in 1 hour and 30 minutes", now=ref)
    assert due2 == datetime(2026, 12, 15, 11, 30, 0)

    due3, _ = parse_natural_time("remind me in half an hour to stretch", now=ref)
    assert due3 == datetime(2026, 12, 15, 10, 30, 0)


def test_parse_natural_time_clock_and_rollover():
    ref = datetime(2026, 12, 15, 17, 30, 0)
    due_evening, _ = parse_natural_time("set alarm for 8:15 pm", now=ref)
    assert due_evening == datetime(2026, 12, 15, 20, 15, 0)

    # 7:00 AM has already passed at 17:30 -> rolls over to tomorrow
    due_morning, _ = parse_natural_time("wake me up at 7:00 am", now=ref)
    assert due_morning == datetime(2026, 12, 16, 7, 0, 0)

