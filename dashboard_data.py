"""Dữ liệu cho dashboard, chỉ đọc từ API cục bộ (serve-api). Không tính dự báo, không phân loại tin.

Các bảng luôn đủ cột: trường API không trả về thành ô trống. Giờ là giờ Việt Nam, không kèm múi giờ.
"""
import os

import httpx
import pandas as pd

VN = "Asia/Ho_Chi_Minh"
OLD_AFTER = pd.Timedelta(hours=24)  # bằng cửa sổ tin dài nhất của mô hình (features.WINDOWS)

_FORECAST = ["forecast_id", "symbol", "base_at", "target_at", "generated_at", "base_close", "prob_up",
             "model_version", "target_close", "label", "scored_at"]
_NEWS = ["source_id", "source_group", "category", "title", "excerpt", "summary", "url", "published_at",
         "received_at", "processed_at", "relevant", "review_required", "timing"]
_SOURCES = ["source_id", "group", "status", "last_check_at", "last_success_at", "last_success_age_seconds",
            "success_rate_24h"]
_CHECKS = ["symbol", "base_at", "checked_at", "status", "latest_closed_at", "latest_observed_at",
           "base_candle_observed_at", "candle_age_seconds", "request_latency_seconds", "error"]
_NUMBERS = {"base_close", "prob_up", "target_close", "label", "relevant", "review_required",
            "last_success_age_seconds", "success_rate_24h", "candle_age_seconds", "request_latency_seconds"}


class ApiError(Exception):
    """API trả lỗi hoặc dữ liệu sai cấu trúc. str(exc) là thông báo hiển thị được cho người dùng."""


class ApiOffline(ApiError):
    """Không kết nối được API, mọi lời gọi khác cũng sẽ lỗi."""


def latest_forecast() -> dict | None:
    """Dự báo mới nhất, None khi chưa có. expired=True nghĩa là không còn là dự báo cho hiện tại."""
    table = _table("/api/forecasts/latest", _FORECAST)
    if table.empty:
        return None
    row = {name: None if pd.isna(value) else value for name, value in table.iloc[0].items()}
    row["expired"] = row["target_at"] is None or bool(row["target_at"] <= _now())
    return row


def forecast_history(limit: int = 100) -> pd.DataFrame:
    return _table(f"/api/forecasts/history?limit={limit}", _FORECAST)


def news(limit: int = 100) -> pd.DataFrame:
    """Bài báo đã lưu, thêm cột age_label: Mới, Bài cũ (đăng quá 24 giờ) hoặc Không rõ giờ đăng."""
    table = _table(f"/api/news?limit={limit}", _NEWS)
    # URL đến từ RSS nên chỉ giữ http(s).
    table["url"] = table["url"].where(table["url"].astype("string").str.match(r"https?://", na=False))
    table["age_label"] = "Mới"
    table.loc[table["published_at"] < _now() - OLD_AFTER, "age_label"] = "Bài cũ"
    table.loc[table["published_at"].isna(), "age_label"] = "Không rõ giờ đăng"
    return table


def sources_health() -> pd.DataFrame:
    return _table("/api/sources/health", _SOURCES, key="sources")


def market_checks(limit: int = 100) -> pd.DataFrame:
    """Log từng lần lấy nến Binance. Chỉ lệnh live ghi log này."""
    return _table(f"/api/market/checks?limit={limit}", _CHECKS)


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(VN).tz_localize(None)


def _table(path: str, columns: list[str], key: str = "items") -> pd.DataFrame:
    table = pd.DataFrame(_fetch(path, key)).reindex(columns=columns)
    for name in columns:
        if name.endswith("_at"):
            stamps = pd.to_datetime(table[name], utc=True, errors="coerce", format="ISO8601")
            table[name] = stamps.dt.tz_convert(VN).dt.tz_localize(None)
        elif name in _NUMBERS:
            table[name] = pd.to_numeric(table[name], errors="coerce")
    return table


def _fetch(path: str, key: str) -> list[dict]:
    base = os.environ.get("GOLD_API_URL", "http://127.0.0.1:8765").rstrip("/")
    try:
        # trust_env=False: proxy của máy không được chặn localhost.
        response = httpx.get(base + path, timeout=5, trust_env=False)
        response.raise_for_status()
        rows = response.json()[key]
    except httpx.ReadTimeout as exc:
        raise ApiOffline(f"API tại {base} đang bận. Hãy đóng các tab trình duyệt đang mở địa chỉ này "
                         "rồi tải lại trang.") from exc
    except (httpx.TransportError, httpx.InvalidURL) as exc:
        raise ApiOffline(f"Không kết nối được API tại {base} ({type(exc).__name__}). "
                         "Hãy chạy lệnh serve-api theo README rồi tải lại trang.") from exc
    except httpx.HTTPStatusError as exc:
        raise ApiError(f"API trả lỗi {exc.response.status_code} cho {path}.") from exc
    except (ValueError, KeyError, TypeError) as exc:
        raise ApiError(f"API trả dữ liệu sai định dạng cho {path}.") from exc
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ApiError(f"API trả dữ liệu sai định dạng cho {path}.")
    return rows
