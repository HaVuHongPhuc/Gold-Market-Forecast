"""Format forecasts and deliver rows from the durable outbox."""
from dataclasses import dataclass, field
from datetime import timedelta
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
