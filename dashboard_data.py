"""Dữ liệu cho dashboard, chỉ đọc từ API cục bộ (serve-api). Không tính dự báo, không phân loại tin.

Các bảng luôn đủ cột, xếp mới nhất trước, và rỗng (.empty) khi chưa có dữ liệu. Trường API không trả về
thành NaN hoặc NaT. `if` coi NaN là đúng, nên kiểm tra bằng pd.notna(...). Giờ là giờ Việt Nam, không kèm
múi giờ. limit từ 1 đến 100.

Mọi hàm ném ApiOffline khi API tắt hoặc bận (nên dừng trang) và ApiError khi riêng một endpoint lỗi.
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


def health() -> dict:
    """API có đang chạy không: status là "ok", checked_at là giờ API trả lời. API tắt thì ném ApiOffline.

    Chỉ nói về API. Tình trạng nguồn tin nằm ở sources_health(), giá Binance ở market_checks().
    """
    return _row(_frame([_get("/api/health")], ["status", "checked_at"]))


def latest_forecast() -> dict | None:
    """Dự báo mới nhất, None khi chưa có. Trường thiếu là None.

    prob_up từ 0 đến 1. label là 1 (tăng), 0 (không tăng) hoặc None (đang chờ giá đích).
    expired=True nghĩa là đã qua mốc đích, không hiện như dự báo hiện tại.
    """
    table = _table("/api/forecasts/latest", _FORECAST)
    if table.empty:
        return None
    row = _row(table)
    row["expired"] = row["target_at"] is None or bool(row["target_at"] <= _now())
    return row


def forecast_history(limit: int = 100) -> pd.DataFrame:
    """Các dự báo đã lưu, cùng ý nghĩa cột với latest_forecast()."""
    return _table(f"/api/forecasts/history?limit={limit}", _FORECAST)


def news(limit: int = 100) -> pd.DataFrame:
    """Bài báo đã lưu, thêm cột age_label: Mới, Bài cũ (đăng quá 24 giờ) hoặc Không rõ giờ đăng.

    relevant là 1 (liên quan), 0 (không liên quan) hoặc trống (chưa phân loại).
    url trống nghĩa là không có liên kết an toàn để mở.
    """
    table = _table(f"/api/news?limit={limit}", _NEWS)
    # URL đến từ RSS nên chỉ giữ http(s).
    table["url"] = table["url"].where(table["url"].astype("string").str.match(r"https?://", na=False))
    table["age_label"] = "Mới"
    table.loc[table["published_at"] < _now() - OLD_AFTER, "age_label"] = "Bài cũ"
    table.loc[table["published_at"].isna(), "age_label"] = "Không rõ giờ đăng"
    return table


def sources_health() -> pd.DataFrame:
    """Tình trạng từng nguồn tin, một dòng mỗi nguồn.

    status: active_with_items (feed có bài, chưa chắc là bài mới), active_no_new_items (feed trống),
    stale (quá hạn kiểm tra), error (lần kiểm tra gần nhất lỗi), not_checked (chưa kiểm tra).
    """
    return _table("/api/sources/health", _SOURCES, key="sources")


def market_checks(limit: int = 100) -> pd.DataFrame:
    """Log từng lần lấy nến Binance. Chỉ lệnh live ghi log này.

    status: ok (đủ nến kỳ này), missing_expected_candle (thiếu nến kỳ này), error (lỗi lấy giá).
    """
    return _table(f"/api/market/checks?limit={limit}", _CHECKS)


def _now() -> pd.Timestamp:
    return pd.Timestamp.now(VN).tz_localize(None)


def _table(path: str, columns: list[str], key: str = "items") -> pd.DataFrame:
    rows = _get(path).get(key)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ApiError(f"API trả dữ liệu sai định dạng cho {path}.")
    return _frame(rows, columns)


def _row(table: pd.DataFrame) -> dict:
    return {name: None if pd.isna(value) else value for name, value in table.iloc[0].items()}


def _frame(rows: list[dict], columns: list[str]) -> pd.DataFrame:
    table = pd.DataFrame(rows).reindex(columns=columns)
    for name in columns:
        if name.endswith("_at"):
            stamps = pd.to_datetime(table[name], utc=True, errors="coerce", format="ISO8601")
            table[name] = stamps.dt.tz_convert(VN).dt.tz_localize(None)
        elif name in _NUMBERS:
            table[name] = pd.to_numeric(table[name], errors="coerce")
    return table


def _get(path: str) -> dict:
    base = os.environ.get("GOLD_API_URL", "http://127.0.0.1:8765").rstrip("/")
    try:
        # trust_env=False: proxy của máy không được chặn localhost.
        response = httpx.get(base + path, timeout=5, trust_env=False)
        response.raise_for_status()
        body = response.json()
    except httpx.ReadTimeout as exc:
        raise ApiOffline(f"API tại {base} đang bận. Hãy đóng các tab trình duyệt đang mở địa chỉ này "
                         "rồi tải lại trang.") from exc
    except (httpx.TransportError, httpx.InvalidURL) as exc:
        raise ApiOffline(f"Không kết nối được API tại {base} ({type(exc).__name__}). "
                         "Hãy chạy lệnh serve-api theo README rồi tải lại trang.") from exc
    except httpx.HTTPStatusError as exc:
        raise ApiError(f"API trả lỗi {exc.response.status_code} cho {path}.") from exc
    except ValueError as exc:
        raise ApiError(f"API trả dữ liệu sai định dạng cho {path}.") from exc
    if not isinstance(body, dict):
        raise ApiError(f"API trả dữ liệu sai định dạng cho {path}.")
    return body
