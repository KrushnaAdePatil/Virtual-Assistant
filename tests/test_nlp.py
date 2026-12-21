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


def test_split_commands_preserves_durations_and_quotes():
    parts = split_commands(
        "Check weather in Tokyo, set volume to 40%, and remind me in 1 hour and 30 minutes to stretch"
    )
    assert len(parts) == 3
    assert parts[0] == "Check weather in Tokyo"
    assert parts[1] == "set volume to 40%"
    assert parts[2] == "remind me in 1 hour and 30 minutes to stretch"

    routine_cmd = "create routine 'study' to mute volume and remind me in 25 minutes to break"
    assert split_commands(routine_cmd) == [routine_cmd]

    five_parts = split_commands(
        "Check weather in London, wikipedia Ada Lovelace, tech news headlines, check volume, and find README.md"
    )
    assert five_parts == [
        "Check weather in London",
        "wikipedia Ada Lovelace",
        "tech news headlines",
        "check volume",
        "find README.md",
    ]


def test_local_parser_intents():
    p = LocalCommandParser()

    w = p.parse_single("What's the weather in Bengaluru?")
    assert w.intent == "weather"
    assert w.params["location"] == "Bengaluru"

    wk = p.parse_single("Wikipedia Alan Turing")
    assert wk.intent == "wiki"
    assert wk.params["topic"] == "Alan Turing"

    nw = p.parse_single("Show me latest tech news")
    assert nw.intent == "news"
    assert nw.params["topic"] == "tech"

    vs = p.parse_single("Set volume to 65%")
    assert vs.intent == "volume_set"
    assert vs.params["level"] == 65

    va = p.parse_single("Turn volume down by 15")
    assert va.intent == "volume_adjust"
    assert va.params["delta"] == -15

    vm = p.parse_single("mute audio")
    assert vm.intent == "volume_mute"

    fs = p.parse_single("find resume pdf in Documents")
    assert fs.intent == "file_search"
    assert fs.params["query"] == "resume"
    assert fs.params["extension"] == "pdf"
    assert fs.params["folder"] == "documents"

    fo = p.parse_single("open file 2")
    assert fo.intent == "file_open"
    assert fo.params["index"] == 2
