"""Wikipedia summary lookup service."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote
import requests


class WikipediaService:
    """Fetches concise encyclopedic summaries from Wikipedia."""

    SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
    SEARCH_URL = "https://en.wikipedia.org/w/api.php"
    HEADERS = {"User-Agent": "DesktopVirtualAssistant/1.0 (https://localhost; desktop-assistant)"}

    def __init__(self, session: requests.Session | None = None, timeout: float = 8.0) -> None:
        self.session = session or requests.Session()
        self.timeout = timeout

    def _fetch_summary_for_title(self, title: str) -> dict[str, Any] | None:
        encoded = quote(title.replace(" ", "_"), safe="")
        resp = self.session.get(
            self.SUMMARY_URL.format(title=encoded),
            headers=self.HEADERS,
            timeout=self.timeout,
        )
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json()
        if data.get("type") == "disambiguation":
            return None
        extract = (data.get("extract") or "").strip()
        if not extract:
            return None
        page_url = (
            data.get("content_urls", {}).get("desktop", {}).get("page")
            or f"https://en.wikipedia.org/wiki/{encoded}"
        )
        return {
            "title": data.get("title", title),
            "description": (data.get("description") or "").strip(),
            "summary": extract,
            "url": page_url,
        }

    def _search_titles(self, query: str, limit: int = 3) -> list[str]:
        resp = self.session.get(
            self.SEARCH_URL,
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": limit,
                "format": "json",
            },
            headers=self.HEADERS,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        hits = resp.json().get("query", {}).get("search", [])
        return [h["title"] for h in hits if h.get("title")]

    def get_summary(self, topic: str, sentences: int = 3) -> dict[str, Any]:
        """Look up a Wikipedia summary for a topic, falling back to search if needed."""
        clean_topic = topic.strip()
        if not clean_topic:
            raise ValueError("Please provide a topic to look up on Wikipedia.")

        result = self._fetch_summary_for_title(clean_topic)
        if result is None:
            candidates = self._search_titles(clean_topic)
            for candidate in candidates:
                result = self._fetch_summary_for_title(candidate)
                if result is not None:
                    break

        if result is None:
            raise ValueError(f"No Wikipedia article found for '{clean_topic}'.")

        # Trim very long extracts cleanly to the requested sentence count.
        parts = [s.strip() for s in result["summary"].split(". ") if s.strip()]
        if len(parts) > sentences:
            trimmed = ". ".join(parts[:sentences])
            if not trimmed.endswith("."):
                trimmed += "."
            result["summary"] = trimmed

        return result
