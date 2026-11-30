import json
from datetime import timedelta

import httpx
import pytest

from gold_forecast.agents.llm_client import (
    LLMIncomplete, LLMRefusal, LLMTimeout, OpenAIResponsesClient, StaticLLMClient,
)
from gold_forecast.agents.news_agent import NewsAgent
from gold_forecast.data.news_sources import NewsSource, poll_news
from gold_forecast.storage import Storage
from gold_forecast.time_utils import as_utc, utc_text

_NOW = as_utc("2026-11-28T10:00:00Z")
_FED = NewsSource("fed_mock", "economy", "https://example.invalid/fed")
_EU = NewsSource("eu_mock", "politics", "https://example.invalid/eu")
_RSS = """<rss version="2.0"><channel>
<item><guid>rate-update</guid><title>Policy rate</title>
<link>/news/rate#source</link><description>&lt;p&gt;A rate update&lt;/p&gt;</description>
<pubDate>Sat, 28 Nov 2026 09:43:00 GMT</pubDate></item></channel></rss>"""
_REPLY = {
    "category": "economy", "event_type": "monetary_policy",
    "relevant": True, "summary": "Thông báo lãi suất mô phỏng.",
}


def test_rss_poll_and_news_agent_keep_versions_and_availability(tmp_path):
    def response(request):
        if request.url.path == "/eu":
            return httpx.Response(503)
        return httpx.Response(200, text=_RSS)

    classified_at = _NOW + timedelta(seconds=20)
    with Storage(tmp_path / "news.sqlite3") as storage:
        with httpx.Client(transport=httpx.MockTransport(response)) as client:
            checks = poll_news(storage, client, (_FED, _EU), lambda: _NOW)
            assert [(check.status, check.inserted) for check in checks] == [("ok", 1), ("error", 0)]
            second = poll_news(storage, client, (_FED,), lambda: _NOW + timedelta(seconds=5))
            assert second[0].inserted == 0

        coverage = {row["source_id"]: row for row in storage.latest_news_checks(_NOW)}
        assert coverage["fed_mock"]["source_group"] == "economy"
        assert coverage["eu_mock"]["status"] == "error"
        assert coverage["eu_mock"]["error"] == "HTTP 503"
        agent = NewsAgent(storage, StaticLLMClient(_REPLY), lambda: classified_at)
        assert agent.classify_pending().classified == 1
        assert agent.classify_pending().classified == 0
        assert storage.eligible_news(classified_at) == []
        [article] = storage.eligible_news(classified_at + timedelta(seconds=1))
        assert article["published_at"] == utc_text("2026-11-28T09:43:00Z")
        assert article["received_at"] == utc_text(_NOW)
        assert article["processed_at"] == utc_text(classified_at)
        assert article["url"] == "https://example.invalid/news/rate"
        assert article["summary"] == _REPLY["summary"]
        assert len(article["version"]) == 64


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"status": "incomplete", "output": []}, LLMIncomplete),
        ({"status": "completed", "output": [
            {"type": "message", "content": [{"type": "refusal", "refusal": "refused"}]},
        ]}, LLMRefusal),
        ({"status": "completed", "output": []}, LLMIncomplete),
    ],
)
def test_openai_reports_unusable_replies(body, error):
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body))) as client:
        adapter = OpenAIResponsesClient(client, "fake-key", "test-model")
        with pytest.raises(error):
            adapter.complete(name="test_schema", schema={"type": "object"},
                             instructions="instructions", content="content")


def test_openai_sends_schema_and_decodes_response():
    def response(request):
        sent = json.loads(request.content)
        assert sent["model"] == "test-model"
        assert sent["text"]["format"] == {
            "name": "test_schema", "type": "json_schema", "strict": True,
            "schema": {"type": "object"},
        }
        return httpx.Response(200, json={
            "status": "completed",
            "output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"relevant": true}'},
            ]}],
        })

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        output = OpenAIResponsesClient(client, "fake-key", "test-model").complete(
            name="test_schema", schema={"type": "object"}, instructions="instructions", content="content",
        )
    assert output == {"relevant": True}


def test_openai_timeout_has_explicit_error():
    def response(request):
        raise httpx.ReadTimeout("test timeout", request=request)

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        adapter = OpenAIResponsesClient(client, "fake-key", "test-model")
        with pytest.raises(LLMTimeout):
            adapter.complete(name="test_schema", schema={"type": "object"},
                             instructions="instructions", content="content")

