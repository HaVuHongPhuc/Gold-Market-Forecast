from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from gold_forecast.delivery.discord import DiscordSender
from gold_forecast.delivery.publisher import publish_ready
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
