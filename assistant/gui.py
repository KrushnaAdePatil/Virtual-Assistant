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


class VirtualAssistantApp(ctk.CTk):
    """Main desktop window for the Virtual Assistant."""

    def __init__(self, engine: AssistantEngine | None = None) -> None:
        super().__init__()
        self.engine = engine or AssistantEngine()
        ctk.set_appearance_mode(self.engine.config.appearance_mode)
        ctk.set_default_color_theme("blue")

        self.title("Aria — AI Desktop Virtual Assistant")
        self.geometry("1100x720")
        self.minsize(900, 600)

        self._busy = False
        self._slider_updating = False

        self.scheduler = ReminderScheduler(
            storage=self.engine.storage,
            notifier=self.engine.notifier,
            on_due=self._on_reminder_due_threadsafe,
        )

        self._build_layout()
        self._refresh_sidebar()
        self._sync_volume_widget()
        self._post_welcome()
        self._tick_clock()
        self.scheduler.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---- Left Sidebar ----
        self.sidebar = ctk.CTkFrame(self, width=300, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)

        header = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(16, 8))
        ctk.CTkLabel(
            header, text="Aria Assistant", font=ctk.CTkFont(size=22, weight="bold")
        ).pack(anchor="w")
        self.clock_label = ctk.CTkLabel(
            header, text="", font=ctk.CTkFont(size=12), text_color=("gray40", "gray70")
        )
        self.clock_label.pack(anchor="w", pady=(2, 0))

        # System Volume Card
        vol_card = ctk.CTkFrame(self.sidebar, corner_radius=10)
        vol_card.pack(fill="x", padx=14, pady=(6, 10))
        vol_top = ctk.CTkFrame(vol_card, fg_color="transparent")
        vol_top.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(vol_top, text="System Volume", font=ctk.CTkFont(weight="bold")).pack(side="left")
        self.vol_pct_label = ctk.CTkLabel(vol_top, text="--%")
        self.vol_pct_label.pack(side="right")

        self.vol_slider = ctk.CTkSlider(vol_card, from_=0, to=100, number_of_steps=100, command=self._on_volume_slider)
        self.vol_slider.pack(fill="x", padx=12, pady=(4, 6))

        self.mute_btn = ctk.CTkButton(
            vol_card, text="Mute Audio", height=28, fg_color=("gray75", "gray28"), command=self._toggle_mute
        )
        self.mute_btn.pack(fill="x", padx=12, pady=(0, 10))

        # Quick Routines Card
        routines_card = ctk.CTkFrame(self.sidebar, corner_radius=10)
        routines_card.pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkLabel(
            routines_card, text="Automation Routines", font=ctk.CTkFont(weight="bold")
        ).pack(anchor="w", padx=12, pady=(10, 6))
        self.routines_list_frame = ctk.CTkFrame(routines_card, fg_color="transparent")
        self.routines_list_frame.pack(fill="x", padx=10, pady=(0, 10))

        # Active Reminders & Alarms Card
        rem_card = ctk.CTkFrame(self.sidebar, corner_radius=10)
        rem_card.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        ctk.CTkLabel(
            rem_card, text="Reminders & Alarms", font=ctk.CTkFont(weight="bold")
        ).pack(anchor="w", padx=12, pady=(10, 4))
        self.reminders_scroll = ctk.CTkScrollableFrame(rem_card, fg_color="transparent")
        self.reminders_scroll.pack(fill="both", expand=True, padx=6, pady=(0, 8))

        # Sidebar Footer
        footer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        footer.pack(fill="x", padx=14, pady=(0, 14))
        ctk.CTkButton(footer, text="Settings", height=32, command=self._open_settings).pack(fill="x")

        # ---- Main Conversation Area ----
        main_pane = ctk.CTkFrame(self, fg_color="transparent")
        main_pane.grid(row=0, column=1, sticky="nsew", padx=16, pady=16)
        main_pane.grid_rowconfigure(1, weight=1)
        main_pane.grid_columnconfigure(0, weight=1)

        # Top quick-action bar
        top_bar = ctk.CTkFrame(main_pane, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        quick_prompts = [
            ("Weather", "What is the weather?"),
            ("Top News", "Top news headlines"),
            ("Tech News", "Tech news headlines"),
            ("Reminders", "List my reminders"),
            ("Help", "Help"),
        ]
        for label, cmd in quick_prompts:
            ctk.CTkButton(
                top_bar,
                text=label,
                height=30,
                width=90,
                corner_radius=16,
                fg_color=("gray82", "gray24"),
                text_color=("gray10", "gray95"),
                hover_color=("gray72", "gray32"),
                command=lambda c=cmd: self.send_command(c),
            ).pack(side="left", padx=(0, 6))

        self.status_label = ctk.CTkLabel(
            top_bar, text="Ready", font=ctk.CTkFont(size=12), text_color=("gray45", "gray65")
        )
        self.status_label.pack(side="right", padx=(8, 0))

        # Chat timeline
        self.chat_scroll = ctk.CTkScrollableFrame(main_pane, corner_radius=12)
        self.chat_scroll.grid(row=1, column=0, sticky="nsew")
        self.chat_scroll.grid_columnconfigure(0, weight=1)

        # Follow-up suggestions strip
        self.suggestions_frame = ctk.CTkFrame(main_pane, fg_color="transparent", height=34)
        self.suggestions_frame.grid(row=2, column=0, sticky="ew", pady=(8, 4))

        # Input row
        input_row = ctk.CTkFrame(main_pane, fg_color="transparent")
        input_row.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        input_row.grid_columnconfigure(0, weight=1)

        self.cmd_entry = ctk.CTkEntry(
            input_row,
            height=44,
            font=ctk.CTkFont(size=14),
            placeholder_text="Ask anything... e.g. 'Weather in Tokyo, set volume to 40%, and remind me in 10 mins to stretch'",
        )
        self.cmd_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.cmd_entry.bind("<Return>", lambda _e: self._on_submit())

        self.send_btn = ctk.CTkButton(
            input_row, text="Send", width=96, height=44, font=ctk.CTkFont(weight="bold"), command=self._on_submit
        )
        self.send_btn.grid(row=0, column=1)

    def _post_welcome(self) -> None:
        llm_note = (
            "LLM Planner active"
            if self.engine.llm.is_available
            else "Local AI/NLP engine active (optional Gemini/OpenAI key supported in Settings)"
        )
        self._append_message(
            "Aria",
            f"Hello! I'm Aria, your desktop productivity assistant ({llm_note}).\n\n"
            "Try asking me for real-time weather, Wikipedia summaries, news headlines, reminders, "
            "alarms, system volume changes, file lookups, or chain multiple commands together!",
            kind="assistant",
        )
        self._render_suggestions(["Morning briefing", "What's the weather?", "Top tech news", "Help"])

    def _append_message(self, sender: str, body: str, kind: str = "assistant") -> None:
        row_idx = len(self.chat_scroll.winfo_children())
        if kind == "user":
            fg = ("#2563eb", "#1d4ed8")
            txt_color = "white"
            anchor = "e"
            padx = (120, 10)
        elif kind == "alert":
            fg = ("#f59e0b", "#b45309")
            txt_color = ("gray10", "white")
            anchor = "w"
            padx = (10, 80)
        else:
            fg = ("#e5e7eb", "#1f2937")
            txt_color = ("gray10", "gray95")
            anchor = "w"
            padx = (10, 80)

        bubble = ctk.CTkFrame(self.chat_scroll, fg_color=fg, corner_radius=12)
        bubble.grid(row=row_idx, column=0, sticky=anchor, padx=padx, pady=6)

        ts = datetime.now().strftime("%I:%M %p")
        header_color = "gray90" if kind == "user" else ("gray35", "gray70")
        ctk.CTkLabel(
            bubble,
            text=f"{sender} • {ts}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=header_color,
        ).pack(anchor="w", padx=12, pady=(8, 2))

        msg_lbl = ctk.CTkLabel(
            bubble,
            text=body,
            justify="left",
            wraplength=580,
            font=ctk.CTkFont(size=13),
            text_color=txt_color,
        )
        msg_lbl.pack(anchor="w", padx=12, pady=(0, 10))

        self.after(40, lambda: self.chat_scroll._parent_canvas.yview_moveto(1.0))

    def _render_suggestions(self, suggestions: list[str]) -> None:
        for child in self.suggestions_frame.winfo_children():
            child.destroy()
        for item in suggestions[:4]:
            ctk.CTkButton(
                self.suggestions_frame,
                text=item,
                height=26,
                corner_radius=13,
                fg_color="transparent",
                border_width=1,
                text_color=("gray20", "gray85"),
                command=lambda c=item: self.send_command(c),
            ).pack(side="left", padx=(0, 6))

    def _on_submit(self) -> None:
        text = self.cmd_entry.get().strip()
        if not text or self._busy:
            return
        self.cmd_entry.delete(0, tk.END)
        self.send_command(text)

    def send_command(self, text: str) -> None:
        if self._busy:
            return
        self._busy = True
        self.send_btn.configure(state="disabled")
        self.status_label.configure(text="Working...")
        self._append_message("You", text, kind="user")

        def _worker() -> None:
            response = self.engine.handle(text)
            self.after(0, lambda: self._on_command_done(response))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_command_done(self, response: AssistantResponse) -> None:
        self._busy = False
        self.send_btn.configure(state="normal")
        self.status_label.configure(text="Ready")
        tag = "Aria (AI)" if response.used_llm else "Aria"
        self._append_message(tag, response.message, kind="assistant")
        self._render_suggestions(response.suggestions)
        self._refresh_sidebar()
        self._sync_volume_widget()

    def _refresh_sidebar(self) -> None:
        # Routines
        for w in self.routines_list_frame.winfo_children():
            w.destroy()
        for routine in self.engine.storage.list_routines():
            ctk.CTkButton(
                self.routines_list_frame,
                text=f"▶  {routine.name.title()}",
                anchor="w",
                height=28,
                fg_color=("gray82", "gray26"),
                text_color=("gray10", "gray95"),
                hover_color=("gray72", "gray34"),
                command=lambda name=routine.name: self.send_command(f"run {name}"),
            ).pack(fill="x", pady=2)

        # Reminders & Alarms
        for w in self.reminders_scroll.winfo_children():
            w.destroy()
        items = self.engine.storage.list_reminders(include_completed=False)
        if not items:
            ctk.CTkLabel(
                self.reminders_scroll,
                text="No active reminders or alarms.",
                text_color=("gray45", "gray65"),
                font=ctk.CTkFont(size=12),
            ).pack(anchor="w", padx=6, pady=6)
            return

        for item in items:
            row = ctk.CTkFrame(self.reminders_scroll, corner_radius=8)
            row.pack(fill="x", padx=2, pady=3)
            due_str = item.due_datetime().strftime("%b %d, %I:%M %p")
            badge = "⏰" if item.kind == "alarm" else "📌"
            info = ctk.CTkLabel(
                row,
                text=f"{badge} {item.title}\n    {due_str}",
                justify="left",
                wraplength=185,
                font=ctk.CTkFont(size=12),
            )
            info.pack(side="left", padx=8, pady=6)
            ctk.CTkButton(
                row,
                text="✓",
                width=28,
                height=28,
                command=lambda item_id=item.id: self._complete_item(item_id),
            ).pack(side="right", padx=6)

    def _complete_item(self, item_id: str) -> None:
        self.engine.storage.complete_reminder(item_id)
        self._refresh_sidebar()

    def _sync_volume_widget(self) -> None:
        def _fetch() -> None:
            try:
                st = self.engine.volume.get_status()
                self.after(0, lambda: self._apply_volume_ui(int(st["volume"]), bool(st["muted"])))
            except Exception:
                pass

        threading.Thread(target=_fetch, daemon=True).start()

    def _apply_volume_ui(self, level: int, muted: bool) -> None:
        self._slider_updating = True
        self.vol_slider.set(level)
        self._slider_updating = False
        self.vol_pct_label.configure(text=f"{level}% (Muted)" if muted else f"{level}%")
        self.mute_btn.configure(text="Unmute Audio" if muted else "Mute Audio")

    def _on_volume_slider(self, value: float) -> None:
        if self._slider_updating:
            return
        level = int(round(value))
        self.vol_pct_label.configure(text=f"{level}%")

        def _apply() -> None:
            try:
                st = self.engine.volume.set_volume(level)
                self.after(0, lambda: self._apply_volume_ui(int(st["volume"]), bool(st["muted"])))
            except Exception:
                pass

        threading.Thread(target=_apply, daemon=True).start()

    def _toggle_mute(self) -> None:
        def _apply() -> None:
            try:
                cur = self.engine.volume.get_status()
                st = self.engine.volume.set_mute(not bool(cur["muted"]))
                self.after(0, lambda: self._apply_volume_ui(int(st["volume"]), bool(st["muted"])))
            except Exception:
                pass

        threading.Thread(target=_apply, daemon=True).start()

    def _on_reminder_due_threadsafe(self, item: ReminderItem) -> None:
        self.after(0, lambda: self._show_due_alert(item))

    def _show_due_alert(self, item: ReminderItem) -> None:
        label = "Alarm" if item.kind == "alarm" else "Reminder"
        self._append_message(f"{label} Due!", f"⏰ {item.title}", kind="alert")
        self._refresh_sidebar()

    def _open_settings(self) -> None:
        SettingsDialog(self, self.engine.config, on_save=self._on_settings_saved)

    def _on_settings_saved(self, cfg: AssistantConfig) -> None:
        self.engine.reload_config(cfg)
        ctk.set_appearance_mode(cfg.appearance_mode)
        self.status_label.configure(text="Settings saved")

    def _tick_clock(self) -> None:
        self.clock_label.configure(text=datetime.now().strftime("%a, %b %d • %I:%M:%S %p"))
        self.after(1000, self._tick_clock)

    def _on_close(self) -> None:
        self.scheduler.stop()
        self.destroy()


def launch_gui() -> None:
    """Launch the CustomTkinter desktop assistant application."""
    app = VirtualAssistantApp()
    app.mainloop()
