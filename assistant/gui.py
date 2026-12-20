"""Modern desktop GUI for the AI-powered Virtual Assistant using CustomTkinter."""

from __future__ import annotations

import threading
from datetime import datetime
import tkinter as tk
import customtkinter as ctk

from .config import AssistantConfig
from .engine import AssistantEngine
from .models import AssistantResponse, ReminderItem
from .scheduler import ReminderScheduler


class SettingsDialog(ctk.CTkToplevel):
    """Modal dialog for configuring assistant preferences and optional AI keys."""

    def __init__(self, master: ctk.CTk, config: AssistantConfig, on_save) -> None:
        super().__init__(master)
        self.title("Assistant Settings")
        self.geometry("460x470")
        self.resizable(False, False)
        self.transient(master)
        self.grab_set()

        self.config = config
        self.on_save = on_save

        container = ctk.CTkFrame(self, corner_radius=12)
        container.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            container, text="Preferences & AI Settings", font=ctk.CTkFont(size=18, weight="bold")
        ).pack(anchor="w", padx=16, pady=(14, 10))

        # Default city
        ctk.CTkLabel(container, text="Default Weather City (optional):").pack(anchor="w", padx=16)
        self.city_entry = ctk.CTkEntry(container, placeholder_text="e.g. London, Bengaluru, New York")
        self.city_entry.insert(0, config.default_city)
        self.city_entry.pack(fill="x", padx=16, pady=(2, 10))

        # Temperature unit
        row_unit = ctk.CTkFrame(container, fg_color="transparent")
        row_unit.pack(fill="x", padx=16, pady=(0, 10))
        ctk.CTkLabel(row_unit, text="Temperature Unit:").pack(side="left")
        self.unit_var = ctk.StringVar(value=config.temperature_unit)
        ctk.CTkSegmentedButton(
            row_unit, values=["celsius", "fahrenheit"], variable=self.unit_var
        ).pack(side="right")

        # Appearance mode
        row_theme = ctk.CTkFrame(container, fg_color="transparent")
        row_theme.pack(fill="x", padx=16, pady=(0, 10))
        ctk.CTkLabel(row_theme, text="Appearance:").pack(side="left")
        self.theme_var = ctk.StringVar(value=config.appearance_mode)
        ctk.CTkSegmentedButton(
            row_theme, values=["dark", "light", "system"], variable=self.theme_var
        ).pack(side="right")

        # Toggles
        self.sound_var = ctk.BooleanVar(value=config.enable_sound)
        ctk.CTkSwitch(container, text="Play alarm & reminder chimes", variable=self.sound_var).pack(
            anchor="w", padx=16, pady=(4, 6)
        )
        self.notif_var = ctk.BooleanVar(value=config.enable_desktop_notifications)
        ctk.CTkSwitch(
            container, text="Show Windows desktop notifications", variable=self.notif_var
        ).pack(anchor="w", padx=16, pady=(0, 12))

        # Optional LLM API Keys
        ctk.CTkLabel(container, text="Optional Gemini API Key (for complex NL planning):").pack(
            anchor="w", padx=16
        )
        self.gemini_entry = ctk.CTkEntry(container, show="*", placeholder_text="Leave blank for offline NLU")
        self.gemini_entry.insert(0, config.gemini_api_key)
        self.gemini_entry.pack(fill="x", padx=16, pady=(2, 8))

        ctk.CTkLabel(container, text="Optional OpenAI API Key:").pack(anchor="w", padx=16)
        self.openai_entry = ctk.CTkEntry(container, show="*", placeholder_text="Leave blank for offline NLU")
        self.openai_entry.insert(0, config.openai_api_key)
        self.openai_entry.pack(fill="x", padx=16, pady=(2, 14))

        btn_row = ctk.CTkFrame(container, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(4, 12))
        ctk.CTkButton(btn_row, text="Cancel", fg_color="transparent", border_width=1, command=self.destroy).pack(
            side="right", padx=(8, 0)
        )
        ctk.CTkButton(btn_row, text="Save Settings", command=self._save).pack(side="right")

    def _save(self) -> None:
        self.config.default_city = self.city_entry.get().strip()
        self.config.temperature_unit = self.unit_var.get()
        self.config.appearance_mode = self.theme_var.get()
        self.config.enable_sound = bool(self.sound_var.get())
        self.config.enable_desktop_notifications = bool(self.notif_var.get())
        self.config.gemini_api_key = self.gemini_entry.get().strip()
        self.config.openai_api_key = self.openai_entry.get().strip()
        self.config.save()
        self.on_save(self.config)
        self.destroy()
