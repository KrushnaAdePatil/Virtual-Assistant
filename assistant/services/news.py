"""Real-time news headlines service via public RSS feeds (no API key required)."""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote_plus
import xml.etree.ElementTree as ET
import requests


TOPIC_FEEDS: dict[str, str] = {
    "world": "https://news.google.com/rss/headlines/section/topic/WORLD?hl=en-US&gl=US&ceid=US:en",
    "tech": "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
    "technology": "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en",
    "science": "https://news.google.com/rss/headlines/section/topic/SCIENCE?hl=en-US&gl=US&ceid=US:en",
    "business": "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
    "sports": "https://news.google.com/rss/headlines/section/topic/SPORTS?hl=en-US&gl=US&ceid=US:en",
    "health": "https://news.google.com/rss/headlines/section/topic/HEALTH?hl=en-US&gl=US&ceid=US:en",
    "entertainment": "https://news.google.com/rss/headlines/section/topic/ENTERTAINMENT?hl=en-US&gl=US&ceid=US:en",
}

TOP_FEED = "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"
FALLBACK_FEED = "https://feeds.bbci.co.uk/news/rss.xml"
SEARCH_FEED = "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"


class NewsService:
    """Fetches and parses live news headlines from RSS feeds."""

    HEADERS = {"User-Agent": "DesktopVirtualAssistant/1.0"}

    def __init__(self, session: requests.Session | None = None, timeout: float = 8.0) -> None:
        self.session = session or requests.Session()
        self.timeout = timeout

    def _feed_url_for_topic(self, topic: str | None) -> str:
        if not topic:
            return TOP_FEED
        clean = topic.strip().lower()
        if clean in ("top", "latest", "headlines", "general", "today"):
            return TOP_FEED
        if clean in TOPIC_FEEDS:
            return TOPIC_FEEDS[clean]
        return SEARCH_FEED.format(query=quote_plus(topic.strip()))

    @staticmethod
    def _clean_text(raw: str | None) -> str:
        if not raw:
            return ""
        text = html.unescape(raw)
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\s+", " ", text).strip()

    def _parse_rss(self, xml_bytes: bytes, limit: int) -> list[dict[str, str]]:
        root = ET.fromstring(xml_bytes)
        items: list[dict[str, str]] = []
        for item in root.findall(".//item"):
            title = self._clean_text(item.findtext("title"))
            if not title:
                continue
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source = self._clean_text(source_el.text) if source_el is not None else ""
            # Google News often appends " - Source" to the title
            if not source and " - " in title:
                parts = title.rsplit(" - ", 1)
                if len(parts[1]) <= 40:
                    title, source = parts[0].strip(), parts[1].strip()
            items.append(
                {
                    "title": title,
                    "source": source or "News",
                    "link": link,
                    "published": pub_date,
                }
            )
            if len(items) >= limit:
                break
        return items

    def get_headlines(self, topic: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        """Fetch top headlines, optionally filtered by topic or search query."""
        url = self._feed_url_for_topic(topic)
        urls_to_try = [url]
        if url != FALLBACK_FEED:
            urls_to_try.append(FALLBACK_FEED)

        last_error: Exception | None = None
        for candidate in urls_to_try:
            try:
                resp = self.session.get(candidate, headers=self.HEADERS, timeout=self.timeout)
                resp.raise_for_status()
                headlines = self._parse_rss(resp.content, limit=limit)
                if headlines:
                    return headlines
            except Exception as exc:
                last_error = exc

        raise RuntimeError(f"Unable to fetch news headlines right now: {last_error}")
