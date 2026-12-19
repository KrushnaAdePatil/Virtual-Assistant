"""Windows desktop notification and alarm sound utilities."""

from __future__ import annotations

import os
import subprocess
import threading


class NotificationService:
    """Delivers Windows balloon/toast notifications and optional alarm chimes."""

    def __init__(self, enable_sound: bool = True, enable_desktop: bool = True) -> None:
        self.enable_sound = enable_sound
        self.enable_desktop = enable_desktop

    def play_chime(self, is_alarm: bool = False) -> None:
        """Play a non-blocking notification chime on Windows."""
        if not self.enable_sound or os.name != "nt":
            return

        def _beep() -> None:
            try:
                import winsound

                if is_alarm:
                    for freq in (880, 1046, 1318):
                        winsound.Beep(freq, 180)
                else:
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()

    def show_desktop_notification(self, title: str, message: str, is_alarm: bool = False) -> None:
        """Display a Windows desktop balloon notification without blocking the caller."""
        self.play_chime(is_alarm=is_alarm)
        if not self.enable_desktop or os.name != "nt":
            return

        safe_title = title.replace("'", "''")
        safe_msg = message.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "Add-Type -AssemblyName System.Drawing; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            f"$n.BalloonTipTitle = '{safe_title}'; "
            f"$n.BalloonTipText = '{safe_msg}'; "
            "$n.Visible = $true; "
            "$n.ShowBalloonTip(5000); "
            "Start-Sleep -Seconds 6; "
            "$n.Dispose()"
        )

        def _notify() -> None:
            try:
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                    creationflags=creation_flags,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except Exception:
                pass

        threading.Thread(target=_notify, daemon=True).start()
