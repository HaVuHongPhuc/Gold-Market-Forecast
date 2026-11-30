import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
from typing import Literal
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import httpx

from gold_forecast.storage import NewsItem, Storage
from gold_forecast.time_utils import as_utc, now_utc

_MAX_FEED_BYTES = 2_000_000


@dataclass(frozen=True)
class NewsSource:
    source_id: str
    group: Literal["economy", "politics"]
    url: str


DEFAULT_SOURCES = (
    NewsSource("fed_monetary", "economy", "https://www.federalreserve.gov/feeds/press_monetary.xml"),
    NewsSource("bls_cpi", "economy", "https://www.bls.gov/feed/cpi.rss"),
    NewsSource("bls_employment", "economy", "https://www.bls.gov/feed/empsit.rss"),
    NewsSource("eu_council", "politics",
               "https://www.consilium.europa.eu/en/rss/pressreleases.ashx"),
)


@dataclass(frozen=True)
class PollResult:
    source_id: str
    status: Literal["ok", "error"]
    inserted: int
    skipped: int = 0
    error: str | None = None


def poll_news(
    storage: Storage, client: httpx.Client,
    sources: Iterable[NewsSource] = DEFAULT_SOURCES,
    clock: Callable[[], datetime] = now_utc,
) -> list[PollResult]:
    """Fetch each configured feed once and record its health independently."""
    results = []
    for source in sources:
        try:
            response = client.get(
                source.url, headers={"User-Agent": "GoldMarketForecast/0.1 (RSS client)"}
            )
            response.raise_for_status()
            received_at = as_utc(clock())
            items, skipped = parse_feed(response.content, source, received_at, str(response.url))
        except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
            error = (
                f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError)
                else type(exc).__name__
            )
            storage.record_news_poll(source.source_id, source.group, clock(), error=error)
            results.append(PollResult(source.source_id, "error", 0, error=error))
            continue

        inserted = storage.record_news_poll(
            source.source_id, source.group, received_at, items, skipped_count=skipped
        )
        results.append(PollResult(source.source_id, "ok", inserted, skipped))
    return results


def parse_feed(
    content: bytes, source: NewsSource, received_at: datetime, base_url: str | None = None,
) -> tuple[list[NewsItem], int]:
    if len(content) > _MAX_FEED_BYTES or b"<!DOCTYPE" in content:
        raise ValueError("feed size or document type is unsupported")
    root = ET.fromstring(content)
    feed_type = _name(root.tag)
    if feed_type == "rss":
        channel = _child(root, "channel")
        if channel is None:
            raise ValueError("RSS channel missing")
        entries = [e for e in channel if _name(e.tag) == "item"]
    elif feed_type == "feed":
        entries = [e for e in root if _name(e.tag) == "entry"]
    elif feed_type == "RDF":
        entries = [e for e in root if _name(e.tag) == "item"]
    else:
        raise ValueError("expected an RSS or Atom feed")

    received_at = as_utc(received_at)
    items = []
    skipped = 0
    for entry in entries:
        title = _plain(_text(entry, "title"))[:500]
        raw_link = _link(entry)
        stamp = _text(entry, "pubDate", "published", "date", "updated")
        if not title or not raw_link or not stamp:
            skipped += 1
            continue
        try:
            url_parts = urlsplit(urljoin(base_url or source.url, raw_link))
            published_at = _published_at(stamp)
        except (TypeError, ValueError, OverflowError):
            skipped += 1
            continue
        if url_parts.scheme not in {"https", "http"} or not url_parts.hostname:
            skipped += 1
            continue
        url = urlunsplit(url_parts._replace(netloc=url_parts.netloc.lower(), fragment=""))
        excerpt = _plain(_text(entry, "description", "summary", "content"))[:4000]
        version = sha256(
            f"{title}\n{excerpt}\n{published_at.isoformat()}".encode()
        ).hexdigest()
        identifier = _text(entry, "guid", "id") or url
        items.append(NewsItem(
            source.source_id, identifier, version, source.group, url, title, excerpt,
            published_at, received_at,
        ))
    if entries and not items:
        raise ValueError("feed contains no entries with valid metadata")
    return items, skipped


def _published_at(text: str) -> datetime:
    try:
        return as_utc(text)
    except ValueError:
        return as_utc(parsedate_to_datetime(text))


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(element: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in element if _name(child.tag) == name), None)


def _text(element: ET.Element, *names: str) -> str:
    for name in names:
        child = _child(element, name)
        if child is not None:
            value = "".join(child.itertext()).strip()
            if value:
                return value
    return ""


def _link(element: ET.Element) -> str:
    for child in element:
        if _name(child.tag) == "link" and child.get("rel", "alternate") == "alternate":
            return (child.get("href") or child.text or "").strip()
    return ""


def _plain(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", unescape(text)).split())

