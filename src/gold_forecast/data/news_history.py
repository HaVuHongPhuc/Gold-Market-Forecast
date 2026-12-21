"""Read normalized event versions for historical runs."""
import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from gold_forecast.storage import NewsItem, Storage
from gold_forecast.time_utils import as_utc


@dataclass(frozen=True)
class RecordedEvent:
    item: NewsItem
    event_type: str
    relevant: bool
    summary: str
    processed_at: datetime
    timing: str


def read_events(path: Path) -> tuple[RecordedEvent, ...]:
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"event_id", "category", "source", "source_url", "published_at", "received_at",
                    "processed_at", "relevant", "title", "summary", "event_type"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"{path}: invalid events CSV header")
        for row in reader:
            try:
                group = row["category"]
                url = row["source_url"]
                published, received, processed = (
                    as_utc(row[key]) for key in ("published_at", "received_at", "processed_at")
                )
                item_id = row["event_id"].strip()
                version = row.get("version", "fixture-v1").strip()
                relevant = row["relevant"].strip().lower()
                timing = row.get("timing", "fixture")
                if (group not in {"economy", "politics"} or not published <= received <= processed
                        or not item_id or not version or relevant not in {"true", "false"}
                        or timing not in {"fixture", "simulated", "observed"}
                        or urlsplit(url).scheme not in {"http", "https"} or not urlsplit(url).hostname):
                    raise ValueError("invalid event group, URL, version, timing or relevance")
                item = NewsItem(row.get("source_id") or row["source"], item_id, version, group,
                                url, row["title"], row["summary"], published, received, timing)
                entry = RecordedEvent(item, row["event_type"], relevant == "true", row["summary"],
                                      processed, timing)
                old = result.setdefault((item.source_id, item_id, version), entry)
                if entry != old:
                    raise ValueError("conflicting event version")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
    return tuple(sorted(result.values(), key=lambda event: event.processed_at))


def import_events(storage: Storage, events: tuple[RecordedEvent, ...]) -> None:
    for event in events:
        item = event.item
        storage.save_archived_event(item, category=item.source_group, event_type=event.event_type,
                                    relevant=event.relevant, summary=event.summary,
                                    processed_at=event.processed_at, classifier_version=event.timing)
