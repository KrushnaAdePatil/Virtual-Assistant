"""Entry point for the AI-Powered Desktop Virtual Assistant."""

from __future__ import annotations

import argparse
import sys

from assistant.engine import AssistantEngine
from assistant.scheduler import ReminderScheduler


def run_cli(single_command: str | None = None) -> int:
    """Run the assistant in interactive CLI or single-command mode."""
    engine = AssistantEngine()
    if single_command:
        resp = engine.handle(single_command)
        print(resp.message)
        return 0

    scheduler = ReminderScheduler(
        storage=engine.storage,
        notifier=engine.notifier,
        on_due=lambda item: print(f"\n[ALERT] {item.kind.upper()}: {item.title}\n> ", end="", flush=True),
    )
    scheduler.start()
    print("Aria Virtual Assistant (CLI Mode). Type 'help' for commands or 'exit' to quit.")
    try:
        while True:
            try:
                user_text = input("> ").strip()
            except EOFError:
                break
            if user_text.lower() in ("exit", "quit", "bye"):
                print("Goodbye!")
                break
            if not user_text:
                continue
            resp = engine.handle(user_text)
            print(f"\n{resp.message}\n")
    finally:
        scheduler.stop()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI-Powered Desktop Virtual Assistant")
    parser.add_argument("--cli", action="store_true", help="Launch in terminal interactive mode")
    parser.add_argument("--command", "-c", type=str, help="Run a single natural language command and exit")
    args = parser.parse_args(argv)

    if args.command:
        return run_cli(single_command=args.command)
    if args.cli:
        return run_cli()

    from assistant.gui import launch_gui

    launch_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
