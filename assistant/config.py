"""Configuration management for the Virtual Assistant."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BASE_DIR / "data"


def default_search_roots() -> list[str]:
    """Return sensible default directories for desktop file lookups."""
    home = Path.home()
    candidates = [
        home / "Desktop",
        home / "Documents",
        home / "Downloads",
        BASE_DIR,
    ]
    roots = [str(p) for p in candidates if p.exists()]
    return roots or [str(home)]


@dataclass
class AssistantConfig:
    """User-configurable settings persisted to disk."""

    default_city: str = ""
    temperature_unit: str = "celsius"  # "celsius" or "fahrenheit"
    search_roots: list[str] = field(default_factory=default_search_roots)
    news_edition: str = "world"
    llm_provider: str = "auto"  # "auto", "gemini", "openai", "local"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    enable_sound: bool = True
    enable_desktop_notifications: bool = True
    appearance_mode: str = "dark"  # "dark", "light", "system"

    @classmethod
    def load(cls, config_path: Path | None = None) -> "AssistantConfig":
        """Load configuration from JSON file and environment variables."""
        path = config_path or (DEFAULT_DATA_DIR / "config.json")
        data: dict = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = {}

        cfg = cls(
            default_city=data.get("default_city", ""),
            temperature_unit=data.get("temperature_unit", "celsius"),
            search_roots=data.get("search_roots") or default_search_roots(),
            news_edition=data.get("news_edition", "world"),
            llm_provider=data.get("llm_provider", "auto"),
            gemini_api_key=data.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", ""),
            openai_api_key=data.get("openai_api_key") or os.environ.get("OPENAI_API_KEY", ""),
            enable_sound=data.get("enable_sound", True),
            enable_desktop_notifications=data.get("enable_desktop_notifications", True),
            appearance_mode=data.get("appearance_mode", "dark"),
        )
        return cfg

    def save(self, config_path: Path | None = None) -> None:
        """Persist configuration to disk."""
        path = config_path or (DEFAULT_DATA_DIR / "config.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
