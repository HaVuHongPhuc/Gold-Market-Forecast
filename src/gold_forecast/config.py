import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


# Nhà cung cấp mô hình ngôn ngữ: biến chứa khóa và model mặc định.
LLM_PROVIDERS = {
    "groq": ("GROQ_API_KEY", "openai/gpt-oss-20b"),
    "openai": ("OPENAI_API_KEY", "gpt-6.1-terra"),
    "gemini": ("GEMINI_API_KEY", "gemini-helium"),
}


@dataclass(frozen=True)
class Settings:
    mode: Literal["replay", "live"]
    db_path: Path
    symbol: str
    timezone: ZoneInfo
    price_poll_delay_seconds: int
    price_retry_delay_seconds: int
    news_poll_seconds: int
    review_time: time
    http_timeout_seconds: int
    rss_enabled: bool
    llm_enabled: bool
    discord_enabled: bool
    llm_provider: Literal["groq", "openai", "gemini"]
    llm_model: str
    llm_api_key: str | None = field(repr=False)
    discord_webhook_url: str | None = field(repr=False)
    discord_review_webhook_url: str | None = field(repr=False)
    discord_test_webhook_url: str | None = field(default=None, repr=False)
    discord_customer_webhook_url: str | None = field(default=None, repr=False)
    news_freshness_seconds: int = 900

    @classmethod
    def from_env(
        cls,
        mode: Literal["replay", "live"] = "replay",
        environ: Mapping[str, str] | None = None,
        *, delivery_channel: Literal["local", "test", "common", "customer"] | None = None,
    ) -> "Settings":
        if mode not in {"replay", "live"}:
            raise ValueError("mode must be replay or live")
        env = os.environ if environ is None else environ

        local = env.get("LOCALAPPDATA")
        home = Path(local) if local else Path.home() / ".local" / "share"
        db_path = Path(
            env.get("GOLD_DB_PATH") or home / "gold_market_forecast" / f"{mode}.sqlite3"
        ).expanduser()
        symbol = env.get("GOLD_SYMBOL", "PAXGUSDT").strip().upper()
        if not symbol or not symbol.isascii() or not symbol.isalnum():
            raise ValueError("GOLD_SYMBOL must be a Binance symbol, for example PAXGUSDT")
        try:
            timezone = ZoneInfo(env.get("GOLD_TIMEZONE", "Asia/Ho_Chi_Minh"))
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("GOLD_TIMEZONE must be an IANA time zone") from exc
        try:
            review_time = time.fromisoformat(env.get("GOLD_REVIEW_TIME", "00:20"))
        except ValueError as exc:
            raise ValueError("GOLD_REVIEW_TIME must be a local HH:MM time") from exc
        if review_time.tzinfo is not None:
            raise ValueError("GOLD_REVIEW_TIME must be a local HH:MM time")

        delay = _seconds(env, "GOLD_PRICE_POLL_DELAY_SECONDS", 60)
        retry = _seconds(env, "GOLD_PRICE_RETRY_DELAY_SECONDS", 180)
        if not delay < retry < 300:
            raise ValueError("price poll and retry delays must be ordered within five minutes")

        provider = env.get("LLM_PROVIDER", "").strip().lower() or "groq"
        if provider not in LLM_PROVIDERS:
            raise ValueError("LLM_PROVIDER must be groq, openai, or gemini")
        key_name, default_model = LLM_PROVIDERS[provider]

        rss_enabled = mode == "live" and _enabled(env, "GOLD_ENABLE_RSS")
        llm_enabled = mode == "live" and _enabled(env, "GOLD_ENABLE_LLM")
        discord_enabled = mode == "live" and _enabled(env, "GOLD_ENABLE_DISCORD")
        return cls(
            mode=mode,
            db_path=db_path,
            symbol=symbol,
            timezone=timezone,
            price_poll_delay_seconds=delay,
            price_retry_delay_seconds=retry,
            news_poll_seconds=_seconds(env, "GOLD_NEWS_POLL_SECONDS", 300),
            review_time=review_time,
            http_timeout_seconds=_seconds(env, "GOLD_HTTP_TIMEOUT_SECONDS", 15),
            rss_enabled=rss_enabled,
            llm_enabled=llm_enabled,
            discord_enabled=discord_enabled,
            llm_provider=provider,
            llm_model=env.get("LLM_MODEL", "").strip() or default_model,
            llm_api_key=_secret(env, key_name, llm_enabled),
            discord_webhook_url=_secret(env, "GOLD_DISCORD_WEBHOOK_URL",
                                        discord_enabled and delivery_channel in (None, "common")),
            discord_review_webhook_url=(
                _secret(env, "GOLD_DISCORD_REVIEW_WEBHOOK_URL", True)
                if discord_enabled and delivery_channel is None
                else (env.get("GOLD_DISCORD_REVIEW_WEBHOOK_URL", "").strip() or None)
                if discord_enabled else None
            ),
            discord_test_webhook_url=_secret(env, "GOLD_DISCORD_TEST_WEBHOOK_URL",
                                             discord_enabled and delivery_channel == "test"),
            discord_customer_webhook_url=_secret(
                env, "GOLD_DISCORD_CUSTOMER_WEBHOOK_URL",
                discord_enabled and delivery_channel == "customer",
            ),
            news_freshness_seconds=_seconds(env, "GOLD_NEWS_FRESHNESS_SECONDS", 900),
        )


    @property
    def llm_key_name(self) -> str:
        return LLM_PROVIDERS[self.llm_provider][0]


def _seconds(env: Mapping[str, str], name: str, default: int) -> int:
    try:
        value = int(env.get(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _enabled(env: Mapping[str, str], name: str) -> bool:
    value = env.get(name, "0").strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean (for example 0 or 1)")


def _secret(env: Mapping[str, str], name: str, required: bool) -> str | None:
    if not required:
        return None
    value = env.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required when its integration is enabled")
    return value

