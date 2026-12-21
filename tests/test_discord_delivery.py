from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx
import pytest

from gold_forecast.data.features import NewsContext
from gold_forecast.delivery.discord import DiscordSender
from gold_forecast.delivery.publisher import _forecast_guidance, format_forecast, publish_ready
from gold_forecast.replay import ReplayClock
from gold_forecast.storage import Delivery, Forecast, Storage
from gold_forecast.time_utils import as_utc

WEBHOOK = "https://discord.com/api/webhooks/100/fake"
DEST = "live-test"
NOW = as_utc("2026-11-28T10:00:00Z")
DEADLINE = NOW + timedelta(minutes=15)


def queue(storage):
    forecast = Forecast("f1", "PAXGUSDT", NOW, DEADLINE, NOW, Decimal("2700"), 0.6, "m1", "f1")
    assert storage.save_forecast(forecast, Delivery(DEST, "message"))


@pytest.mark.parametrize(
    ("probability", "signal", "guidance"),
    [
        (0.6, "Nghiêng tăng", "Theo dõi kịch bản tăng"),
        (0.4, "Nghiêng không tăng", "Theo dõi rủi ro giá không tăng"),
        (0.5, "Trung tính", "Chưa có hướng rõ"),
    ],
)
def test_forecast_message_explains_guidance_basis_and_news_times(probability, signal, guidance):
    forecast = Forecast("f1", "PAXGUSDT", NOW, DEADLINE, NOW, Decimal("2700"),
                        probability, "lightgbm-test-v1", "market-news-v1")
    context = NewsContext(
        values={"economy_count_60m": 1, "politics_count_60m": 0},
        statuses={"economy": "recent_events", "politics": "no_new_events"},
        events=({
            "source_id": "fed_monetary", "category": "economy",
            "published_at": NOW - timedelta(minutes=8),
            "received_at": NOW - timedelta(minutes=3),
            "processed_at": NOW - timedelta(minutes=2),
            "summary": "Fed policy statement", "url": "https://example.test/fed",
        },),
    )
    message = format_forecast(forecast, context, ZoneInfo("Asia/Ho_Chi_Minh"))
    assert signal in message and guidance in message
    assert "lightgbm-test-v1" in message
    assert "đăng 28/11/2026 16:52" in message
    assert "nhận 28/11/2026 16:57" in message
    assert "xử lý 28/11/2026 16:58" in message
    assert "<https://example.test/fed>" in message
    assert "không phải lời khuyên đầu tư cá nhân" in message


def test_forecast_guidance_does_not_issue_buy_or_sell_call():
    assert _forecast_guidance(0.51)[0] == "Nghiêng tăng"
    assert _forecast_guidance(0.49)[0] == "Nghiêng không tăng"
    assert all(word not in " ".join(_forecast_guidance(0.8)).lower()
               for word in ("mua", "bán"))


def test_discord_success_confirms_remote_id():
    def response(request):
        assert request.url.params["wait"] == "true"
        assert b'"allowed_mentions":{"parse":[]}' in request.content
        return httpx.Response(200, json={"id": "87412"})

    with Storage(":memory:") as storage, httpx.Client(transport=httpx.MockTransport(response)) as client:
        queue(storage)
        assert publish_ready(storage, DiscordSender(client, WEBHOOK), DEST, clock=lambda: NOW) == ["sent"]
        assert storage.delivery_results(DEST)[0]["message_id"] == "87412"
        assert publish_ready(storage, DiscordSender(client, WEBHOOK), DEST, clock=lambda: NOW) == []


@pytest.mark.parametrize("remaining_seconds,status", [(3, "pending"), (1, "expired")])
def test_retry_after_honors_rate_limit_and_deadline(remaining_seconds, status):
    requests = []

    def response(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"retry-after": "2"})
        return httpx.Response(200, json={"id": "87412"})

    with Storage(":memory:") as storage, httpx.Client(transport=httpx.MockTransport(response)) as client:
        queue(storage)
        clock = ReplayClock(DEADLINE - timedelta(seconds=remaining_seconds))
        sender = DiscordSender(client, WEBHOOK)
        assert publish_ready(storage, sender, DEST, clock=clock) == [status]
        assert publish_ready(storage, sender, DEST, clock=clock) == []
        clock.now += timedelta(seconds=2)
        expected = ["sent"] if status == "pending" else []
        assert publish_ready(storage, sender, DEST, clock=clock) == expected
        assert len(requests) == (2 if expected else 1)


@pytest.mark.parametrize("failure", ["timeout", "stop", "server", "no_id"])
def test_ambiguous_send_is_not_retried(failure, tmp_path):
    db = tmp_path / "delivery.sqlite3"
    calls = []

    def response(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("Discord response lost", request=request)
        if failure == "stop":
            raise KeyboardInterrupt
        if failure == "server":
            return httpx.Response(503)
        return httpx.Response(204)

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        sender = DiscordSender(client, WEBHOOK)
        with Storage(db) as storage:
            queue(storage)
            if failure == "stop":
                with pytest.raises(KeyboardInterrupt):
                    publish_ready(storage, sender, DEST, clock=lambda: NOW)
                assert storage.delivery_results(DEST)[0]["status"] == "sending"
            else:
                assert publish_ready(storage, sender, DEST, clock=lambda: NOW) == ["uncertain"]
        with Storage(db) as storage:
            assert storage.recover_interrupted_deliveries(destination=DEST) == int(failure == "stop")
            assert storage.delivery_results(DEST)[0]["status"] == "uncertain"
            assert publish_ready(storage, sender, DEST, clock=lambda: NOW) == []
    assert len(calls) == 1


def test_expiry_checked_again_after_claim():
    def response(request):
        pytest.fail("an expired notice must never be requested")

    ticks = iter((DEADLINE - timedelta(seconds=1), DEADLINE, DEADLINE))
    with Storage(":memory:") as storage, httpx.Client(transport=httpx.MockTransport(response)) as client:
        queue(storage)
        assert publish_ready(storage, DiscordSender(client, WEBHOOK), DEST,
                             clock=lambda: next(ticks)) == ["expired"]
