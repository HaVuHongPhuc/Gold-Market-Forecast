"""T027 · Bản tin mỗi giờ (SC-003).

RSS mẫu có bài liên quan, bài không liên quan, bài trùng, bài đến muộn và bản cập nhật.
Agent giả lập trả lời phân loại và tóm tắt, kể cả phản hồi chứa ID lạ hoặc lỗi.
"""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from gold_forecast.agents.llm_client import LLMTimeout
from gold_forecast.agents.news_agent import NewsAgent, _link_key
from gold_forecast.data.news_sources import NewsSource, poll_news
from gold_forecast.delivery.publisher import MemorySender, publish_ready
from gold_forecast.live import digest_cycle
from gold_forecast.main import main
from gold_forecast.replay import ReplayClock
from gold_forecast.storage import NewsItem, Storage
from gold_forecast.time_utils import as_utc, utc_text

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
HOUR = as_utc("2026-11-28T10:00:00Z")
DEST = "digest-test"
FED = NewsSource("fed_mock", "economy", "https://example.invalid/fed")
EU = NewsSource("eu_mock", "politics", "https://example.invalid/eu")
MIRROR = NewsSource("eu_mirror", "politics", "https://mirror.example.invalid/eu")
RATE = "https://example.invalid/news/rate"
SANCTIONS = "https://example.invalid/press/sanctions"
CPI = "https://example.invalid/news/cpi"
SANCTIONS_TEXT = "The Council adopted a new sanctions package against Russia today."


def entry(guid, title, link, published, text):
    return (f"<item><guid>{guid}</guid><title>{title}</title><link>{link}</link>"
            f"<description>{text}</description><pubDate>{published}</pubDate></item>")


def base_feeds():
    return {
        FED.url: [
            entry("rate", "Policy rate decision", RATE, "2026-11-28T09:20:00Z",
                  "The committee kept the policy rate unchanged."),
            entry("softball", "Staff softball results", "https://example.invalid/news/softball",
                  "2026-11-28T09:25:00Z", "Internal staff news."),
        ],
        EU.url: [
            entry("sanctions", "Sanctions package adopted", SANCTIONS, "2026-11-28T09:10:00Z",
                  SANCTIONS_TEXT),
            # Bài trùng: cùng bài, link có dấu / ở cuối và guid khác.
            entry("sanctions-copy", "Sanctions package adopted", SANCTIONS + "/",
                  "2026-11-28T09:11:00Z", SANCTIONS_TEXT),
        ],
        # Bài trùng ở nguồn khác: cùng tiêu đề, khác link.
        MIRROR.url: [
            entry("mirror", "SANCTIONS package  adopted", "https://mirror.example.invalid/sanctions",
                  "2026-11-28T09:12:00Z", "Mirror of the Council press release."),
        ],
    }


class FakeLLM:
    model = "fake"

    def __init__(self, digest=None):
        self.digest = digest
        self.requests = []

    def complete(self, *, name, schema, instructions, content):
        data = json.loads(content)
        self.requests.append(name)
        if name == "gold_news_classification":
            return {"category": data["source_group"], "event_type": "other",
                    "relevant": "softball" not in data["title"].lower(),
                    "summary": f"Tóm tắt {data['title']}"}
        if self.digest is not None:
            return self.digest(data["articles"])
        return {"points": [{"id": article["id"], "summary": f"Ý chính {article['title']}"}
                           for article in data["articles"]]}


def collect(storage, feeds, at, llm):
    def respond(request):
        body = "".join(feeds.get(str(request.url), []))
        return httpx.Response(200, text=f'<rss version="2.0"><channel>{body}</channel></rss>')

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        polls = poll_news(storage, client, (FED, EU, MIRROR), lambda: at)
    assert all(poll.status == "ok" for poll in polls)
    NewsAgent(storage, llm, lambda: at + timedelta(seconds=20)).classify_pending()


def prepare(storage, llm):
    """Lần đọc 09:30 có bài liên quan và bài trùng. Bài CPI đăng 09:55 nhưng 10:05 mới nhận."""
    feeds = base_feeds()
    collect(storage, feeds, HOUR - timedelta(minutes=30), llm)
    feeds[FED.url].append(entry("cpi", "CPI release", CPI, "2026-11-28T09:55:00Z",
                                "Consumer prices rose 0.2 percent."))
    collect(storage, feeds, HOUR + timedelta(minutes=5), llm)


def build(storage, llm, hour):
    agent = NewsAgent(storage, llm, lambda: hour + timedelta(minutes=6))
    return agent.build_digest(hour, TZ, DEST)


def sent(storage):
    sender = MemorySender()
    publish_ready(storage, sender, DEST, clock=lambda: HOUR + timedelta(hours=4))
    return sender.messages


def test_hour_with_relevant_news_creates_one_digest_with_source_links(tmp_path):
    llm = FakeLLM()
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, llm)
        result = build(storage, llm, HOUR)
        assert (result.status, result.articles, result.agent_used) == ("created", 2, True)
        assert build(storage, llm, HOUR).status == "duplicate"
        [message] = sent(storage)
        assert sent(storage) == []
    lines = message.splitlines()
    assert lines[0] == "**Bản tin vàng · 28/11/2026 17:00** (Asia/Ho_Chi_Minh)"
    assert lines[1] == "Mốc chốt: 28/11/2026 17:00 (Asia/Ho_Chi_Minh)"
    assert lines[2] == "Giờ đăng/nhận/xử lý đều hiển thị theo múi giờ ghi ở tiêu đề."
    assert lines[3].startswith("Nguồn: ") and "chưa có lần kiểm tra" in lines[3]
    assert (f"• Chính trị · đăng 28/11/2026 16:10 · nhận 28/11/2026 16:30 · "
            f"xử lý 28/11/2026 16:30 · eu_mock · Ý chính Sanctions package adopted · "
            f"<{SANCTIONS}>") in lines
    assert (f"• Kinh tế · đăng 28/11/2026 16:20 · nhận 28/11/2026 16:30 · "
            f"xử lý 28/11/2026 16:30 · fed_mock · Ý chính Policy rate decision · "
            f"<{RATE}>") in lines


def test_late_article_moves_to_next_hour_and_quiet_hour_sends_nothing(tmp_path):
    llm = FakeLLM()
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, llm)
        assert build(storage, llm, HOUR).status == "created"
        later = build(storage, llm, HOUR + timedelta(hours=1))
        assert (later.status, later.articles) == ("created", 1)
        assert build(storage, llm, HOUR + timedelta(hours=2)).status == "empty"
        messages = sent(storage)
        latest = storage.latest_digest(HOUR + timedelta(hours=2))
    assert len(messages) == 2
    assert (f"đăng 28/11/2026 16:55 · nhận 28/11/2026 17:05 · "
            f"xử lý 28/11/2026 17:05 · fed_mock · Ý chính CPI release · <{CPI}>") in messages[1]
    assert RATE not in messages[1] and SANCTIONS not in messages[1]
    assert latest["hour_at"] == utc_text(HOUR + timedelta(hours=1))
    assert llm.requests.count("gold_news_digest") == 2


def test_hour_without_relevant_news_creates_no_digest():
    llm = FakeLLM()
    with Storage(":memory:") as storage:
        feeds = {FED.url: base_feeds()[FED.url][1:]}
        collect(storage, feeds, HOUR - timedelta(minutes=30), llm)
        assert build(storage, llm, HOUR).status == "empty"
        assert storage.latest_digest() is None
        assert sent(storage) == []
    assert "gold_news_digest" not in llm.requests


def test_agent_reply_with_unknown_or_repeated_ids_keeps_only_selected_articles(tmp_path):
    def reply(articles):
        assert [article["id"] for article in articles] == ["A1", "A2"]
        return {"points": [
            {"id": "A99", "summary": "Ý bịa từ ID lạ"},
            {"id": "A1", "summary": "Hội đồng EU thông qua gói trừng phạt mới"},
            {"id": "A1", "summary": "Ý lặp lại"},
        ]}

    llm = FakeLLM(reply)
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, llm)
        assert build(storage, llm, HOUR).articles == 2
        [message] = sent(storage)
    assert "Ý bịa" not in message and "Ý lặp lại" not in message
    assert message.count(SANCTIONS) == 1 and message.count(RATE) == 1
    assert f"Hội đồng EU thông qua gói trừng phạt mới · <{SANCTIONS}>" in message
    # Agent bỏ sót A2 nên ý đó dùng tóm tắt đã phân loại của chính bài.
    assert f"Tóm tắt Policy rate decision · <{RATE}>" in message


def test_only_significant_updates_reappear(tmp_path):
    llm = FakeLLM()
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, llm)
        assert build(storage, llm, HOUR).status == "created"
        feeds = base_feeds()
        feeds[FED.url][0] = entry("rate", "Policy rate decision (revised statement)", RATE,
                                  "2026-11-28T09:20:00Z", "The committee kept the policy rate unchanged.")
        feeds[EU.url][0] = entry("sanctions", "Sanctions package adopted", SANCTIONS,
                                 "2026-11-28T09:10:00Z", SANCTIONS_TEXT[:-1] + "!")
        collect(storage, feeds, HOUR + timedelta(minutes=30), llm)
        result = build(storage, llm, HOUR + timedelta(hours=1))
        messages = sent(storage)
    assert result.articles == 2
    lines = [line for line in messages[1].splitlines() if line.startswith("•")]
    assert lines == [
        f"• Kinh tế · đăng 28/11/2026 16:20 · nhận 28/11/2026 17:30 · xử lý 28/11/2026 17:30 · fed_mock · Cập nhật · Ý chính Policy rate decision (revised statement) · <{RATE}>",
        f"• Kinh tế · đăng 28/11/2026 16:55 · nhận 28/11/2026 17:05 · xử lý 28/11/2026 17:05 · fed_mock · Ý chính CPI release · <{CPI}>",
    ]


def test_canonical_link_key_collapses_tracking_and_timezone_host_variants():
    assert _link_key("http://www.example.com/a/?utm_source=rss&b=2&a=1#top") == _link_key(
        "https://example.com/a?a=1&b=2&fbclid=tracking"
    )


def test_agent_failure_falls_back_to_stored_summaries(tmp_path):
    def timeout(articles):
        raise LLMTimeout("timeout")

    llm = FakeLLM(timeout)
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, llm)
        result = build(storage, llm, HOUR)
        [message] = sent(storage)
    assert (result.status, result.agent_used) == ("created", False)
    assert f"Tóm tắt Policy rate decision · <{RATE}>" in message


def test_classification_failure_is_left_pending_with_review_marker():
    class BrokenClassifier(FakeLLM):
        def complete(self, *, name, schema, instructions, content):
            raise LLMTimeout("timeout")

    at = HOUR - timedelta(minutes=2)
    item = NewsItem("fed_mock", "pending-1", "v1", "economy", RATE,
                    "Policy announcement", "Short excerpt", at - timedelta(minutes=1), at)
    with Storage(":memory:") as storage:
        storage.record_news_poll("fed_mock", "economy", at, [item])
        result = NewsAgent(storage, BrokenClassifier(), lambda: at + timedelta(seconds=5)).classify_pending()
        [pending] = storage.pending_news(at + timedelta(minutes=1), 5)
    assert result.classified == 0 and result.failures
    assert pending["review_required"] == 1
    assert pending["review_reason"] == "LLMTimeout"
    assert pending["processed_at"] is None


def test_storage_rejects_articles_received_after_the_cutoff(tmp_path):
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, FakeLLM())
        [cpi] = [row for row in storage.eligible_news(HOUR + timedelta(hours=1))
                 if row["item_id"] == "cpi"]
        with pytest.raises(ValueError):
            storage.save_digest(HOUR, HOUR, "body", [(cpi["source_id"], cpi["item_id"], cpi["version"])])
        assert storage.latest_digest() is None


def test_hourly_cycle_builds_once_near_the_top_of_the_hour(tmp_path):
    llm = FakeLLM()
    with Storage(tmp_path / "digest.sqlite3") as storage:
        prepare(storage, llm)
        clock = ReplayClock(HOUR + timedelta(minutes=3))
        agent = NewsAgent(storage, llm, clock)
        assert digest_cycle(agent, TZ, DEST, clock=clock).status == "created"
        clock.now += timedelta(minutes=5)
        assert digest_cycle(agent, TZ, DEST, clock=clock).status == "duplicate"
        clock.now = HOUR + timedelta(hours=1, minutes=40)
        assert digest_cycle(agent, TZ, DEST, clock=clock) is None
        assert len(sent(storage)) == 1


def test_cli_prints_one_digest(tmp_path, capsys, monkeypatch):
    for name in ("GOLD_ENABLE_RSS", "GOLD_ENABLE_LLM", "GOLD_ENABLE_DISCORD", "GOLD_TIMEZONE"):
        monkeypatch.delenv(name, raising=False)
    db = tmp_path / "news.sqlite3"
    with Storage(db) as storage:
        prepare(storage, FakeLLM())
    assert main(["digest", "--db", str(db), "--hour", "2026-11-28T10:00:00Z"]) == 0
    out = capsys.readouterr().out
    assert f"<{RATE}>" in out and f"<{SANCTIONS}>" in out
    assert "digest=created articles=2 agent=False" in out
