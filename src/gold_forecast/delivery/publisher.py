"""Format forecasts and hourly digests, and deliver rows from the durable outbox."""
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from gold_forecast.data.features import GROUPS, NewsContext
from gold_forecast.storage import Forecast, Storage
from gold_forecast.time_utils import as_utc, now_utc

DeliveryStatus = Literal["sent", "uncertain", "failed", "pending", "expired"]


@dataclass(frozen=True)
class Receipt:
    status: DeliveryStatus
    message_id: str | None = None
    retry_after: float | None = None


class Sender(Protocol):
    def send(self, message: str) -> Receipt: ...


@dataclass
class MemorySender:
    messages: list[str] = field(default_factory=list)

    def send(self, message: str) -> Receipt:
        self.messages.append(message)
        return Receipt("sent", f"local-{len(self.messages)}")


def format_forecast(forecast: Forecast, context: NewsContext, timezone: ZoneInfo, *,
                    prefix: str = "") -> str:
    def time_text(stamp):
        return as_utc(stamp).astimezone(timezone).strftime("%d/%m/%Y %H:%M")

    symbol = "PAXG/USDT" if forecast.symbol == "PAXGUSDT" else forecast.symbol
    lines = [
        f"**{prefix}{symbol} Spot · Dự báo 15 phút**",
        f"Giá gốc lúc **{time_text(forecast.base_at)}**",
        f"Mốc đích **{time_text(forecast.target_at)}** ({timezone.key})",
        f"Xác suất giá tăng **{forecast.prob_up:.1%}**",
    ]
    headings = {"economy": "Kinh tế", "politics": "Chính trị"}
    for group in GROUPS:
        event = next((row for row in reversed(context.events) if row["category"] == group), None)
        if event is None:
            lines.append(f"{headings[group]} · Không có sự kiện mới.")
            continue
        summary = " ".join(event["summary"].split())[:170]
        source = f"<{event['url']}>" if len(event["url"]) < 500 else event["source_id"]
        lines.append(f"{headings[group]} · {time_text(event['published_at'])} · {summary} · {source}")
    return "\n".join(lines)


DIGEST_MAX_CHARS = 1900  # Discord nhận tối đa 2.000 ký tự cho mỗi tin.
_DIGEST_SUMMARY_CHARS = 220
_DIGEST_HEADINGS = {"economy": "Kinh tế", "politics": "Chính trị"}


@dataclass(frozen=True)
class Digest:
    body: str
    articles: tuple[tuple[str, str, str], ...]


def format_digest(hour_at: datetime, articles: Mapping[str, Mapping], points: Sequence[Mapping] | None,
                  timezone: ZoneInfo, *, updated: Collection[tuple[str, str]] = frozenset(),
                  prefix: str = "") -> Digest | None:
    """Format the hourly digest from the selected articles.

    `articles` maps the IDs shown to the agent to stored news rows. Agent points with an
    unknown or repeated ID are ignored. URL and publication time always come from the stored
    row, and an article without a usable agent point keeps its classified summary.
    """
    written = {}
    for point in points or ():
        ident, text = point.get("id"), point.get("summary")
        if (isinstance(ident, str) and ident in articles and ident not in written
                and isinstance(text, str) and text.strip()):
            written[ident] = text
    hour = as_utc(hour_at).astimezone(timezone)
    lines = [f"**{prefix}Bản tin vàng · {hour:%d/%m/%Y %H:%M}** ({timezone.key})"]
    included = []
    for ident, article in articles.items():
        summary = _shorten(written.get(ident) or article["summary"] or article["title"])
        mark = "Cập nhật · " if (article["source_id"], article["item_id"]) in updated else ""
        published = as_utc(article["published_at"]).astimezone(timezone)
        line = (f"• {_DIGEST_HEADINGS.get(article['category'], 'Tin')} · "
                f"{published:%d/%m/%Y %H:%M} · {mark}{summary} · <{article['url']}>")
        if sum(len(text) + 1 for text in lines) + len(line) > DIGEST_MAX_CHARS:
            break
        lines.append(line)
        included.append((article["source_id"], article["item_id"], article["version"]))
    if not included:
        return None
    return Digest("\n".join(lines), tuple(included))


def _shorten(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= _DIGEST_SUMMARY_CHARS:
        return text
    return text[:_DIGEST_SUMMARY_CHARS - 1].rstrip() + "…"


def publish_ready(storage: Storage, sender: Sender, destination: str, *, clock=now_utc
                  ) -> list[DeliveryStatus]:
    statuses = []
    while row := storage.claim_delivery(clock(), destination=destination):
        deadline = as_utc(row["expires_at"]) if row["expires_at"] else None
        if deadline is not None and clock() >= deadline:
            receipt = Receipt("expired")
        else:
            receipt = sender.send(row["payload"])
        retry_at = None
        if receipt.status == "pending":
            retry_at = clock() + timedelta(seconds=receipt.retry_after)
            if deadline is not None and retry_at >= deadline:
                receipt = Receipt("expired")
                retry_at = None
        storage.finish_delivery(row["id"], receipt.status, message_id=receipt.message_id,
                                retry_at=retry_at)
        statuses.append(receipt.status)
    return statuses
