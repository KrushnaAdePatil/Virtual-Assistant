"""Tests for weather, Wikipedia, news, and file lookup services."""

from unittest.mock import MagicMock

from assistant.services.files import FileSearchService
from assistant.services.news import NewsService
from assistant.services.weather import WeatherService
from assistant.services.wiki import WikipediaService


def _mock_response(json_data=None, content=b"", status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = content
    resp.json.return_value = json_data or {}
    resp.raise_for_status.return_value = None
    return resp


def test_weather_service_parses_open_meteo():
    session = MagicMock()
    session.get.side_effect = [
        _mock_response(
            {
                "results": [
                    {
                        "name": "Tokyo",
                        "admin1": "Tokyo",
                        "country": "Japan",
                        "latitude": 35.6895,
                        "longitude": 139.6917,
                    }
                ]
            }
        ),
        _mock_response(
            {
                "current": {
                    "temperature_2m": 18.4,
                    "apparent_temperature": 17.8,
                    "relative_humidity_2m": 55,
                    "wind_speed_10m": 11.2,
                    "weather_code": 2,
                },
                "daily": {"temperature_2m_max": [21.0], "temperature_2m_min": [12.0]},
            }
        ),
    ]
    svc = WeatherService(session=session)
    data = svc.get_weather("Tokyo")
    assert data["city"] == "Tokyo"
    assert data["temperature"] == 18.4
    assert data["condition"] == "Partly cloudy"
    assert data["high"] == 21.0
    assert data["unit_symbol"] == "°C"


def test_wiki_service_search_fallback_and_trim():
    session = MagicMock()
    session.get.side_effect = [
        _mock_response(status_code=404),
        _mock_response({"query": {"search": [{"title": "Ada Lovelace"}]}}),
        _mock_response(
            {
                "title": "Ada Lovelace",
                "description": "English mathematician",
                "extract": "Sentence one. Sentence two. Sentence three. Sentence four.",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Ada_Lovelace"}},
            }
        ),
    ]
    svc = WikipediaService(session=session)
    res = svc.get_summary("Ada Lovelace", sentences=2)
    assert res["title"] == "Ada Lovelace"
    assert res["summary"] == "Sentence one. Sentence two."
    assert res["url"].endswith("Ada_Lovelace")


def test_news_service_parses_rss():
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>AI Breakthrough Announced - TechDaily</title>
        <link>https://example.com/1</link>
        <pubDate>Tue, 15 Dec 2026 10:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Global Summit Begins</title>
        <source>WorldWire</source>
        <link>https://example.com/2</link>
      </item>
    </channel></rss>"""

    session = MagicMock()
    session.get.return_value = _mock_response(content=rss_xml)
    svc = NewsService(session=session)
    items = svc.get_headlines("tech", limit=5)
    assert len(items) == 2
    assert items[0]["title"] == "AI Breakthrough Announced"
    assert items[0]["source"] == "TechDaily"
    assert items[1]["source"] == "WorldWire"


def test_file_search_service(tmp_path):
    (tmp_path / "resume_2026.pdf").write_text("pdf content", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("notes", encoding="utf-8")
    sub = tmp_path / "projects"
    sub.mkdir()
    (sub / "budget_plan.xlsx").write_text("xlsx", encoding="utf-8")
    ignored = tmp_path / "node_modules"
    ignored.mkdir()
    (ignored / "resume_fake.pdf").write_text("skip", encoding="utf-8")

    svc = FileSearchService(search_roots=[str(tmp_path)])
    pdfs = svc.search("resume", extension="pdf")
    assert len(pdfs) == 1
    assert pdfs[0]["name"] == "resume_2026.pdf"

    globbed = svc.search("*.xlsx")
    assert len(globbed) == 1
    assert globbed[0]["name"] == "budget_plan.xlsx"
