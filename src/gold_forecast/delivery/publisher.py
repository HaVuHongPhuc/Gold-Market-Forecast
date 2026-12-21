"""Format forecasts and hourly digests, and deliver rows from the durable outbox."""
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from gold_forecast.data.features import GROUPS, NewsContext
from gold_forecast.data.news_sources import DEFAULT_SOURCES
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
    guidance = _forecast_guidance(forecast.prob_up)
    lines = [
        f"**{prefix}{symbol} Spot · Dự báo 15 phút**",
        f"Giá gốc lúc **{time_text(forecast.base_at)}**",
        f"Mốc đích **{time_text(forecast.target_at)}** ({timezone.key})",
        f"Xác suất giá tăng **{forecast.prob_up:.1%}**",
        f"Tín hiệu mô hình · {guidance[0]}",
        f"Khuyến nghị tham khảo · {guidance[1]}",
        (f"Căn cứ · model `{forecast.model_version}`; PAXG/USDT market features và "
         "các sự kiện kinh tế/chính trị đủ điều kiện trước mốc dự báo được liệt kê dưới đây."),
    ]
    headings = {"economy": "Kinh tế", "politics": "Chính trị"}
    for group in GROUPS:
        event = next((row for row in reversed(context.events) if row["category"] == group), None)
        if event is None:
            event = next((row for row in context.latest_saved_events
                          if row["source_group"] == group), None)
            if event is not None:
                summary = " ".join((event["summary"] or event["excerpt"] or event["title"]).split())[:170]
                source = f"<{event['url']}>" if len(event["url"]) < 500 else event["source_id"]
                publisher = _PUBLISHER_BY_SOURCE.get(event["source_id"], event["source_id"])
                if event["relevant"] == 1:
                    relevance = "bài liên quan gần nhất đã lưu"
                elif event["relevant"] == 0:
                    relevance = "bài gần nhất đã lưu, được đánh dấu không liên quan"
                else:
                    relevance = "bài gần nhất đã lưu, đang chờ phân loại"
                lines.append(
                    f"{headings[group]} · {relevance} (không dùng làm căn cứ dự báo hiện tại) · "
                    f"{publisher} · đăng {time_text(event['published_at'])} · "
                    f"nhận {time_text(event['received_at'])} · "
                    f"phân loại {time_text(event['processed_at']) if event['processed_at'] else 'chưa xong'} · "
                    f"{summary} · {source}"
                )
                continue
            status = context.statuses.get(group, "unavailable")
            description = {
                "no_new_events": "Nguồn hoạt động, không có tin liên quan trong cửa sổ hiện tại",
                "recent_events": "Có tin nhưng không có sự kiện đủ điều kiện để hiển thị",
                "unavailable": "Nguồn chưa xác minh hoặc đang gián đoạn",
            }.get(status, "Trạng thái nguồn chưa rõ")
            lines.append(f"{headings[group]} · {description}.")
            continue
        summary = " ".join(event["summary"].split())[:170]
        source = f"<{event['url']}>" if len(event["url"]) < 500 else event["source_id"]
        publisher = _PUBLISHER_BY_SOURCE.get(event["source_id"], event["source_id"])
        lines.append(
            f"{headings[group]} · {publisher} · đăng {time_text(event['published_at'])} · "
            f"nhận {time_text(event['received_at'])} · xử lý {time_text(event['processed_at'])} · "
            f"{summary} · {source}"
        )
    lines.append("Lưu ý · Thông tin tham khảo, không phải lời khuyên đầu tư cá nhân hay lệnh mua/bán.")
    return "\n".join(lines)


def _forecast_guidance(prob_up: float) -> tuple[str, str]:
    """Translate probability relative to 50% into cautious, non-personalized wording."""
    if prob_up > 0.5:
        return ("Nghiêng tăng", "Theo dõi kịch bản tăng và chờ xác nhận ở các kỳ tiếp theo.")
    if prob_up < 0.5:
        return ("Nghiêng không tăng", "Theo dõi rủi ro giá không tăng và chờ xác nhận thêm.")
    return ("Trung tính", "Chưa có hướng rõ; ưu tiên quan sát và chờ thêm dữ liệu.")


DIGEST_MAX_CHARS = 1900  # Discord nhận tối đa 2.000 ký tự cho mỗi tin.
_DIGEST_SUMMARY_CHARS = 220
_DIGEST_HEADINGS = {"economy": "Kinh tế", "politics": "Chính trị"}
_PUBLISHER_BY_SOURCE = {source.source_id: source.publisher or source.source_id
                        for source in DEFAULT_SOURCES}


@dataclass(frozen=True)
class Digest:
    body: str
    articles: tuple[tuple[str, str, str], ...]


def format_digest(hour_at: datetime, articles: Mapping[str, Mapping], points: Sequence[Mapping] | None,
                  timezone: ZoneInfo, *, updated: Collection[tuple[str, str]] = frozenset(),
                  prefix: str = "", source_status: Mapping[str, str] | None = None) -> Digest | None:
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
    lines = [f"**{prefix}Bản tin vàng · {hour:%d/%m/%Y %H:%M}** ({timezone.key})",
             f"Mốc chốt: {hour:%d/%m/%Y %H:%M} ({timezone.key})",
             "Giờ đăng/nhận/xử lý đều hiển thị theo múi giờ ghi ở tiêu đề."]
    if source_status:
        lines.append("Nguồn: " + "; ".join(
            f"{_PUBLISHER_BY_SOURCE.get(source_id, source_id)} — {status}"
            for source_id, status in sorted(source_status.items())
        ))
    included = []
    for ident, article in articles.items():
        summary = _shorten(written.get(ident) or article["summary"] or article["title"])
        mark = "Cập nhật · " if (article["source_id"], article["item_id"]) in updated else ""
        published = as_utc(article["published_at"]).astimezone(timezone)
        received = as_utc(article["received_at"]).astimezone(timezone)
        processed = as_utc(article["processed_at"]).astimezone(timezone)
        publisher = _PUBLISHER_BY_SOURCE.get(article["source_id"], article["source_id"])
        line = (f"• {_DIGEST_HEADINGS.get(article['category'], 'Tin')} · "
                f"đăng {published:%d/%m/%Y %H:%M} · "
                f"nhận {received:%d/%m/%Y %H:%M} · "
                f"xử lý {processed:%d/%m/%Y %H:%M} · {publisher} · "
                f"{mark}{summary} · <{article['url']}>")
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
                                retry_at=retry_at,
                                sent_at=clock() if receipt.status == "sent" else None)
        statuses.append(receipt.status)
    return statuses
