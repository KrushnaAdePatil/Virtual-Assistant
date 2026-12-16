"""Real-time weather service powered by Open-Meteo (no API key required)."""

from __future__ import annotations

from typing import Any
import requests


WMO_WEATHER_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherService:
    """Fetches real-time weather and daily forecast using Open-Meteo APIs."""

    GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
    IP_LOCATION_URL = "https://ipapi.co/json/"

    def __init__(self, session: requests.Session | None = None, timeout: float = 8.0) -> None:
        self.session = session or requests.Session()
        self.timeout = timeout

    def detect_city(self) -> str | None:
        """Best-effort approximate city lookup via public IP geolocation."""
        try:
            resp = self.session.get(
                self.IP_LOCATION_URL,
                headers={"User-Agent": "DesktopVirtualAssistant/1.0"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            city = data.get("city")
            return str(city).strip() if city else None
        except Exception:
            return None

    def geocode(self, location: str) -> dict[str, Any]:
        """Resolve a city or place name to latitude, longitude, and display name."""
        resp = self.session.get(
            self.GEOCODE_URL,
            params={"name": location, "count": 1, "language": "en", "format": "json"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("results") or []
        if not results:
            raise ValueError(f"Could not find location '{location}'.")
        hit = results[0]
        parts = [hit.get("name"), hit.get("admin1"), hit.get("country")]
        display_name = ", ".join(p for p in parts if p)
        return {
            "name": hit.get("name", location),
            "display_name": display_name or location,
            "latitude": hit["latitude"],
            "longitude": hit["longitude"],
            "timezone": hit.get("timezone", "auto"),
        }

    def get_weather(self, location: str | None = None, unit: str = "celsius") -> dict[str, Any]:
        """Fetch current weather conditions and today's high/low for a location."""
        target = (location or "").strip()
        if not target:
            target = self.detect_city() or "London"

        geo = self.geocode(target)
        temp_unit = "fahrenheit" if unit.lower().startswith("f") else "celsius"
        symbol = "°F" if temp_unit == "fahrenheit" else "°C"

        resp = self.session.get(
            self.FORECAST_URL,
            params={
                "latitude": geo["latitude"],
                "longitude": geo["longitude"],
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min",
                "temperature_unit": temp_unit,
                "wind_speed_unit": "kmh",
                "timezone": "auto",
                "forecast_days": 1,
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        current = data.get("current", {})
        daily = data.get("daily", {})

        code = int(current.get("weather_code", 0))
        condition = WMO_WEATHER_CODES.get(code, "Clear")

        high = (daily.get("temperature_2m_max") or [None])[0]
        low = (daily.get("temperature_2m_min") or [None])[0]

        return {
            "location": geo["display_name"],
            "city": geo["name"],
            "temperature": current.get("temperature_2m"),
            "feels_like": current.get("apparent_temperature"),
            "humidity": current.get("relative_humidity_2m"),
            "wind_kmh": current.get("wind_speed_10m"),
            "condition": condition,
            "high": high,
            "low": low,
            "unit_symbol": symbol,
        }
