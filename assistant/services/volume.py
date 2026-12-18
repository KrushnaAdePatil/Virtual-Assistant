"""Windows system audio volume control using Core Audio (pycaw)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator


@contextmanager
def _com_context() -> Iterator[None]:
    """Ensure COM is initialized on the calling thread."""
    import comtypes

    comtypes.CoInitialize()
    try:
        yield
    finally:
        comtypes.CoUninitialize()


class VolumeService:
    """Reads and adjusts master speaker volume and mute state on Windows."""

    def _get_endpoint(self):
        from pycaw.pycaw import AudioUtilities

        device = AudioUtilities.GetSpeakers()
        if device is None:
            raise RuntimeError("No default audio playback device found.")
        return device.EndpointVolume

    def get_status(self) -> dict[str, int | bool]:
        """Return current volume percentage (0-100) and mute state."""
        with _com_context():
            ep = self._get_endpoint()
            level = round(float(ep.GetMasterVolumeLevelScalar()) * 100)
            muted = bool(ep.GetMute())
            return {"volume": level, "muted": muted}

    def set_volume(self, percent: int) -> dict[str, int | bool]:
        """Set master volume to an exact percentage (0-100)."""
        clamped = max(0, min(100, int(percent)))
        with _com_context():
            ep = self._get_endpoint()
            ep.SetMasterVolumeLevelScalar(clamped / 100.0, None)
            if clamped > 0 and ep.GetMute():
                ep.SetMute(0, None)
            return {
                "volume": round(float(ep.GetMasterVolumeLevelScalar()) * 100),
                "muted": bool(ep.GetMute()),
            }

    def adjust_volume(self, delta: int) -> dict[str, int | bool]:
        """Increase or decrease master volume by delta percentage points."""
        current = self.get_status()
        target = max(0, min(100, int(current["volume"]) + int(delta)))
        return self.set_volume(target)

    def set_mute(self, muted: bool) -> dict[str, int | bool]:
        """Mute or unmute master audio."""
        with _com_context():
            ep = self._get_endpoint()
            ep.SetMute(1 if muted else 0, None)
            return {
                "volume": round(float(ep.GetMasterVolumeLevelScalar()) * 100),
                "muted": bool(ep.GetMute()),
            }
