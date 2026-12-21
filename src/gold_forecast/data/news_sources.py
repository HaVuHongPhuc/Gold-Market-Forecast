from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from time import sleep
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

import httpx

from gold_forecast.storage import NewsItem, Storage
from gold_forecast.time_utils import as_utc, now_utc

_MAX_FEED_BYTES = 2_000_000
_MAX_FEED_ATTEMPTS = 3
_RETRY_BACKOFF_SECONDS = (1.0, 2.0)
_MAX_RETRY_AFTER_SECONDS = 10.0
_RETRYABLE_HTTP_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class NewsSource:
    source_id: str
    group: Literal["economy", "politics"]
    url: str
    # T042: source registry metadata used to document allowed publishers,
    # original article hosts, attribution, terms, and polling cadence.
    publisher: str = ""
    article_hosts: tuple[str, ...] = ()
    scope: str = ""
    attribution: str = ""
    terms_url: str = ""
    poll_interval_seconds: int = 300
    # RSS feeds expose only their current rolling window; none promises a full archive.
    backfill_mode: Literal["current_feed_window_only", "unsupported"] = "current_feed_window_only"


DEFAULT_SOURCES = (
    # T042: official publisher feeds approved for the initial project scope.
    NewsSource(
        "fed_monetary", "economy", "https://www.federalreserve.gov/feeds/press_monetary.xml",
        publisher="Federal Reserve Board",
        article_hosts=("www.federalreserve.gov",),
        scope="Federal Reserve monetary policy press releases",
        attribution="Federal Reserve Board",
        terms_url="https://www.federalreserve.gov/disclaimer.htm",
        poll_interval_seconds=300,
    ),
    NewsSource(
        "bls_cpi", "economy", "https://www.bls.gov/feed/cpi.rss",
        publisher="U.S. Bureau of Labor Statistics",
        article_hosts=("www.bls.gov",),
        scope="Consumer Price Index news releases",
        attribution="U.S. Bureau of Labor Statistics",
        terms_url="https://www.bls.gov/opub/copyright-information.htm",
        poll_interval_seconds=300,
    ),
    NewsSource(
        "bls_employment", "economy", "https://www.bls.gov/feed/empsit.rss",
        publisher="U.S. Bureau of Labor Statistics",
        article_hosts=("www.bls.gov",),
        scope="Employment Situation news releases",
        attribution="U.S. Bureau of Labor Statistics",
        terms_url="https://www.bls.gov/opub/copyright-information.htm",
        poll_interval_seconds=300,
    ),
    NewsSource("eu_council", "politics",
               "https://www.consilium.europa.eu/en/rss/pressreleases.ashx",
               publisher="Council of the European Union",
               article_hosts=("www.consilium.europa.eu",),
               scope="Council press releases; the news agent selects relevant political and foreign-affairs items",
               attribution="Council of the European Union / European Union",
               terms_url="https://www.consilium.europa.eu/about-site/copyright/",
               poll_interval_seconds=300),
)


@dataclass(frozen=True)
class PollResult:
    source_id: str
    status: Literal["ok", "error", "cancelled"]
    inserted: int
    skipped: int = 0
    error: str | None = None
    attempts: int = 1
    backfill_mode: Literal["current_feed_window_only", "unsupported"] = "current_feed_window_only"
    status_code: int | None = None


def poll_news(
    storage: Storage, client: httpx.Client,
    sources: Iterable[NewsSource] = DEFAULT_SOURCES,
    clock: Callable[[], datetime] = now_utc,
    retry_wait: Callable[[float], bool] | None = None,
) -> list[PollResult]:
    """Fetch each feed with bounded retries and continue after individual failures.

    ``retry_wait`` may return True to cancel a pending retry, which lets live stop
    without waiting through a backoff. The default waits synchronously.
    """
    results = []
    wait = retry_wait or _default_retry_wait
    for source in sources:
        attempts = 1
        status_code = None
        try:
            content, final_url, attempts, status_code = _fetch_feed(
                client, source, wait=wait, clock=clock,
            )
            received_at = as_utc(clock())
            items, skipped = parse_feed(content, source, received_at, final_url)
        except _RetryCancelled as exc:
            results.append(PollResult(
                source.source_id, "cancelled", 0, error="retry cancelled during shutdown",
                attempts=exc.attempts, backfill_mode=source.backfill_mode,
            ))
            break
        except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                status_code = exc.response.status_code
            else:
                status_code = getattr(exc, "status_code", status_code)
            error = (
                f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError)
                else type(exc).__name__
            )
            storage.record_news_poll(
                source.source_id, source.group, clock(), error=error,
                status_code=status_code, timing="observed",
            )
            results.append(PollResult(
                source.source_id, "error", 0, error=error,
                attempts=getattr(exc, "attempts", attempts),
                backfill_mode=source.backfill_mode,
                status_code=status_code,
            ))
            continue

        inserted = storage.record_news_poll(
            source.source_id, source.group, received_at, items, skipped_count=skipped,
            status_code=status_code, timing="observed",
        )
        results.append(PollResult(
            source.source_id, "ok", inserted, skipped, attempts=attempts,
            backfill_mode=source.backfill_mode,
            status_code=status_code,
        ))
    return results


class _RetryCancelled(Exception):
    """Raised when shutdown interrupts a wait between feed attempts."""

    def __init__(self, attempts: int) -> None:
        super().__init__("retry cancelled during shutdown")
        self.attempts = attempts


class _FeedTooLarge(ValueError):
    """Raised before a feed body can exceed the configured memory limit."""


def _default_retry_wait(seconds: float) -> bool:
    sleep(seconds)
    return False


def _fetch_feed(
    client: httpx.Client, source: NewsSource, *,
    wait: Callable[[float], bool], clock: Callable[[], datetime],
) -> tuple[bytes, str, int, int]:
    headers = {"User-Agent": "GoldMarketForecast/0.1 (RSS client)"}
    for attempt in range(1, _MAX_FEED_ATTEMPTS + 1):
        try:
            with client.stream(
                "GET", source.url, headers=headers, follow_redirects=True,
            ) as response:
                response.raise_for_status()
                try:
                    _validate_feed_content_type(response.headers.get("content-type", ""))
                    content = _read_bounded_body(response)
                except ValueError as exc:
                    exc.status_code = response.status_code
                    exc.attempts = attempt
                    raise
                return content, str(response.url), attempt, response.status_code
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status not in _RETRYABLE_HTTP_STATUS or attempt >= _MAX_FEED_ATTEMPTS:
                exc.attempts = attempt
                raise
            delay = _retry_delay(exc.response, attempt, clock())
            if delay is None:
                exc.attempts = attempt
                raise
        except httpx.TransportError as exc:
            if attempt >= _MAX_FEED_ATTEMPTS:
                exc.attempts = attempt
                raise
            delay = _RETRY_BACKOFF_SECONDS[min(attempt - 1, len(_RETRY_BACKOFF_SECONDS) - 1)]

        if wait(delay):
            raise _RetryCancelled(attempt)
    raise AssertionError("feed retry loop exited unexpectedly")


def _read_bounded_body(response: httpx.Response) -> bytes:
    raw_length = response.headers.get("content-length")
    if raw_length is not None:
        try:
            if int(raw_length) > _MAX_FEED_BYTES:
                raise _FeedTooLarge("feed content-length exceeds 2 MB")
        except ValueError as exc:
            if isinstance(exc, _FeedTooLarge):
                raise
            # Ignore malformed length; the streamed byte count remains authoritative.

    chunks = []
    total = 0
    for chunk in response.iter_bytes(chunk_size=64 * 1024):
        total += len(chunk)
        if total > _MAX_FEED_BYTES:
            raise _FeedTooLarge("feed body exceeds 2 MB")
        chunks.append(chunk)
    return b"".join(chunks)


def _retry_delay(response: httpx.Response, attempt: int, now: datetime) -> float | None:
    retry_after = response.headers.get("retry-after", "").strip()
    if retry_after:
        try:
            delay = float(retry_after)
        except ValueError:
            try:
                delay = (as_utc(parsedate_to_datetime(retry_after)) - as_utc(now)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                delay = -1
        if delay >= 0:
            # Do not retry earlier than the server requests. If it asks for a long
            # wait, defer to the next normal poll cycle instead of blocking live.
            return delay if delay <= _MAX_RETRY_AFTER_SECONDS else None
    return _RETRY_BACKOFF_SECONDS[min(attempt - 1, len(_RETRY_BACKOFF_SECONDS) - 1)]


def parse_feed(
    content: bytes, source: NewsSource, received_at: datetime, base_url: str | None = None,
) -> tuple[list[NewsItem], int]:
    if len(content) > _MAX_FEED_BYTES or b"<!DOCTYPE" in content.upper():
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
    elif feed_type.casefold() == "rdf":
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
            url = _normalize_article_url(raw_link, base_url or source.url, source.article_hosts)
            published_at = _published_at(stamp)
        except (TypeError, ValueError, OverflowError):
            skipped += 1
            continue
        # An empty description is valid for some feeds; retain it as empty and
        # never substitute article text or an invented summary.
        excerpt = _plain(_text(entry, "description", "summary", "content", "encoded"))[:4000]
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
    links = [child for child in element if _name(child.tag) == "link"]
    for child in links:
        if child.get("rel", "alternate").casefold() == "alternate":
            value = child.get("href") or child.text or ""
            if value.strip():
                return value.strip()
    for child in links:
        value = child.get("href") or child.text or ""
        if value.strip():
            return value.strip()
    return ""


def _plain(text: str) -> str:
    parser = _ExcerptText()
    parser.feed(unescape(text))
    parser.close()
    return " ".join(" ".join(parser.parts).split())


class _ExcerptText(HTMLParser):
    """Extract readable text from feed HTML without retaining markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() in {"script", "style"}:
            self._ignored.append(tag.casefold())
        elif tag.casefold() in {"p", "div", "br", "li", "h1", "h2", "h3"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.casefold()
        if normalized in {"script", "style"} and normalized in self._ignored:
            self._ignored.remove(normalized)
        elif normalized in {"p", "div", "li", "h1", "h2", "h3"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._ignored:
            self.parts.append(data)


def _validate_feed_content_type(content_type: str) -> None:
    media_type = content_type.partition(";")[0].strip().casefold()
    if media_type and media_type not in {
        "application/atom+xml", "application/rdf+xml", "application/rss+xml",
        "application/xml", "text/xml", "text/plain",
    }:
        raise ValueError("response content type is not an RSS/Atom XML feed")


def _normalize_article_url(raw_url: str, base_url: str, allowed_hosts: tuple[str, ...]) -> str:
    candidate = unescape(raw_url).strip()
    if not candidate:
        raise ValueError("article URL is empty")
    parts = urlsplit(urljoin(base_url, candidate))
    scheme = parts.scheme.casefold()
    host = (parts.hostname or "").rstrip(".").casefold()
    if scheme not in {"http", "https"} or not host or parts.username or parts.password:
        raise ValueError("article URL is not a safe HTTP(S) URL")
    if allowed_hosts and host not in {allowed.rstrip(".").casefold() for allowed in allowed_hosts}:
        raise ValueError("article URL host is outside the source allowlist")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("article URL contains an invalid port") from exc
    if port == (80 if scheme == "http" else 443):
        port = None
    netloc = host if port is None else f"{host}:{port}"
    path = parts.path or "/"
    tracking = {"fbclid", "gclid", "mc_cid", "mc_eid"}
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if not key.casefold().startswith("utm_") and key.casefold() not in tracking]
    query.sort()
    return urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))

