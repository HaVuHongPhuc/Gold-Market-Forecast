"""Discord webhook sender with explicit handling of ambiguous delivery."""
from math import isfinite
from urllib.parse import urlsplit

import httpx

from gold_forecast.delivery.publisher import Receipt


class DiscordSender:
    def __init__(self, client: httpx.Client, webhook_url: str):
        parts = urlsplit(webhook_url)
        if (parts.scheme != "https" or parts.hostname != "discord.com"
                or not parts.path.startswith("/api/webhooks/") or parts.username
                or parts.password or parts.port not in (443, None)):
            raise ValueError("expected a Discord https://discord.com/api/webhooks/ URL")
        self._client = client
        self._url = webhook_url

    def send(self, message: str) -> Receipt:
        try:
            response = self._client.post(self._url, params={"wait": "true"}, follow_redirects=False,
                                         json={"content": message, "allowed_mentions": {"parse": []}})
        except httpx.RequestError:
            return Receipt("uncertain")
        if response.status_code == 429:
            delay = response.headers.get("Retry-After")
            try:
                seconds = float(delay if delay is not None else response.json()["retry_after"])
            except (KeyError, ValueError, TypeError):
                return Receipt("failed")
            if not isfinite(seconds) or seconds < 0 or seconds > 86400:
                return Receipt("failed")
            return Receipt("pending", retry_after=max(seconds, 0.01))
        if response.status_code >= 500:
            return Receipt("uncertain")
        if not response.is_success:
            return Receipt("failed")
        try:
            message_id = response.json()["id"]
        except (KeyError, ValueError, TypeError):
            return Receipt("uncertain")
        if not isinstance(message_id, str) or not message_id.isdecimal():
            return Receipt("uncertain")
        return Receipt("sent", message_id)
