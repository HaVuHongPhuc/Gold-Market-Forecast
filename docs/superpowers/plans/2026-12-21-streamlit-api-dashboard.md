# Lớp dữ liệu nối API với Streamlit: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `dashboard_data.py` đọc năm endpoint của API cục bộ và trả dữ liệu sẵn dùng cho giao diện Streamlit, kèm hướng dẫn chạy và checklist kiểm tra.

**Architecture:** `live` và `collect-news` ghi SQLite. `serve-api` đọc SQLite và trả JSON. `dashboard_data.py` gọi API, chuẩn hóa dữ liệu và ném lỗi có thông báo tiếng Việt. Giao diện `app.py` do người khác làm sẽ gọi module này.

**Tech Stack:** Python 3.14, HTTPX, pandas, pytest. Không thêm thư viện.

**Spec:** Mục "Yêu cầu gốc" dưới đây, cùng [spec.md](../../../specs/001-gold-price-forecast/spec.md).

## Yêu cầu gốc

1. Đọc `/api/forecasts/latest`, `/api/forecasts/history`, `/api/news`, `/api/sources/health`, `/api/market/checks`.
2. Xử lý API chưa chạy, dữ liệu rỗng và trường dữ liệu thiếu. Không tính lại dự báo hoặc phân loại tin trong Streamlit.
3. README hướng dẫn khởi động API và Streamlit cùng database.
4. Checklist: dự báo hiện đúng, tin có link và timestamp, bài cũ có nhãn, log Binance hiện trạng thái, dashboard báo lỗi khi API tắt.

Phạm vi đã chốt: người khác làm giao diện Streamlit. Plan này chỉ làm lớp dữ liệu, README và checklist.

## Global Constraints

- Không sửa và không commit `app.py`, `.streamlit/`, `notebooks/gold_forecast/`. Giữ nguyên thay đổi chưa commit của `README.md` và `pyproject.toml`.
- Không sửa mã API. Không thêm dependency. `dashboard_data.py` không import Streamlit hay `gold_forecast`.
- Địa chỉ API lấy từ `GOLD_API_URL`, mặc định `http://127.0.0.1:8765`.
- Mọi giờ trả về theo `Asia/Ho_Chi_Minh`, không kèm múi giờ, giống quy ước hàm `local()` trong `app.py`.
- Nhãn `Bài cũ` áp dụng khi `published_at` cách hiện tại hơn 24 giờ, bằng cửa sổ tin dài nhất trong `features.WINDOWS`.

## Review Focus

- Dự báo mới nhất đã qua mốc đích vì `live` đã dừng: giao diện phải biết được, không hiện như dự báo hiện tại.
- API bận hoặc bị một kết nối trình duyệt giữ (server đơn luồng): timeout được báo như API không kết nối được.
- Cổng 8765 thuộc chương trình khác và trả HTML: báo sai định dạng, không văng lỗi lạ.
- Cả cột rỗng, ví dụ mọi `url` là null: pandas đổi kiểu cột, hàm vẫn chạy.
- URL từ RSS không phải `http(s)`: không trả về liên kết.

---

### Task 1: Đồng bộ mã nguồn có API

**Files:**
- Restore: `src/gold_forecast/**`
- Merge: `origin/main`

**Interfaces:**
- Produces: `gold_forecast.api.app.create_app(storage)`, lệnh `gold_forecast.main serve-api --db PATH --port PORT`, `Storage.record_market_check(...)`.

- [ ] **Step 1: Khôi phục `src/` trên nhánh `feat/streamlit-api`**

`git restore -- src`. Bản ở `notebooks/gold_forecast/` giống hệt bản trong Git và được giữ nguyên.

- [ ] **Step 2: Lấy API từ remote**

Cất tạm thay đổi chưa commit của `README.md` và `pyproject.toml` bằng `git stash push`, rồi `git merge --ff-only origin/main`. Trả lại bằng `git stash pop` ở cuối Task 3, để commit của plan này không lẫn thay đổi của người khác.

- [ ] **Step 3: Chạy test**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: `66 passed`

---

### Task 2: Module `dashboard_data.py`

**Files:**
- Create: `dashboard_data.py`
- Modify: `pyproject.toml` (`pythonpath = ["src", "."]`)
- Test: `tests/test_dashboard_data.py`

**Interfaces:**
- Consumes: `create_app(storage)` từ Task 1, chỉ trong test để lấy payload thật.
- Produces:
  - `latest_forecast() -> dict | None`, có thêm khóa `expired: bool`
  - `forecast_history(limit: int = 100) -> pd.DataFrame`
  - `news(limit: int = 100) -> pd.DataFrame`, có thêm cột `age_label`
  - `sources_health() -> pd.DataFrame`
  - `market_checks(limit: int = 100) -> pd.DataFrame`
  - `ApiError(Exception)` và lớp con `ApiOffline(ApiError)`

- [ ] **Step 1: Viết test**

```python
"""dashboard_data đọc payload thật của API qua httpx.get giả lập."""
import json
from datetime import timedelta
from decimal import Decimal

import httpx
import pandas as pd
import pytest

import dashboard_data as data
from gold_forecast.api.app import create_app
from gold_forecast.storage import Forecast, NewsItem, Storage
from gold_forecast.time_utils import now_utc

TABLES = {"/api/forecasts/history": data.forecast_history, "/api/news": data.news,
          "/api/sources/health": data.sources_health, "/api/market/checks": data.market_checks}


def serve(monkeypatch, reply):
    """reply(path, query) returns an httpx.Response or raises."""
    def fake_get(url, **_):
        target = httpx.URL(url)
        response = reply(target.path, target.query.decode())
        response.request = httpx.Request("GET", url)
        return response
    monkeypatch.setattr(httpx, "get", fake_get)


def serve_storage(monkeypatch, storage):
    app = create_app(storage)

    def reply(path, query):
        status = []
        body = b"".join(app({"REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": query},
                            lambda text, _: status.append(int(text[:3]))))
        return httpx.Response(status[0], content=body)
    serve(monkeypatch, reply)


def test_returns_stored_values_with_links_labels_and_binance_status(monkeypatch):
    now = now_utc()
    base = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)
    with Storage(":memory:") as db:
        db.save_forecast(Forecast("F1", "PAXGUSDT", base, base + timedelta(minutes=15), now,
                                  Decimal("3616.82"), 0.4913, "model-v1", "features-v1"))
        db.record_news_poll("fed_monetary", "economy", now, [
            NewsItem("fed_monetary", name, "v1", "economy", f"https://example.invalid/{name}", name, "",
                     now - age, now) for name, age in (("moi", timedelta(hours=1)), ("cu", timedelta(hours=25)))])
        db.record_market_check("PAXGUSDT", base, now, status="ok", request_latency_seconds=0.5)
        db.record_market_check("PAXGUSDT", base, now, status="error", error="ReadTimeout")
        serve_storage(monkeypatch, db)
        latest, history, news = data.latest_forecast(), data.forecast_history(), data.news()
        sources, checks = data.sources_health(), data.market_checks()

    assert (latest["prob_up"], latest["base_close"], latest["label"]) == (0.4913, 3616.82, None)
    assert latest["base_at"] == pd.Timestamp(base).tz_convert("Asia/Ho_Chi_Minh").tz_localize(None)
    assert latest["expired"] is False
    assert history["prob_up"].tolist() == [0.4913]
    assert news.set_index("title")["age_label"].to_dict() == {"moi": "Mới", "cu": "Bài cũ"}
    assert news["url"].str.startswith("https://").all()
    assert news[["published_at", "received_at"]].notna().all(axis=None)
    assert {"active_with_items", "not_checked"} == set(sources["status"])
    assert checks["status"].tolist() == ["error", "ok"]


def test_empty_database_returns_empty_tables_with_columns(monkeypatch):
    with Storage(":memory:") as db:
        serve_storage(monkeypatch, db)
        assert data.latest_forecast() is None
        assert data.forecast_history().empty and "prob_up" in data.forecast_history()
        assert data.news().empty and "age_label" in data.news()
        assert data.market_checks().empty and "status" in data.market_checks()
        assert set(data.sources_health()["status"]) == {"not_checked"}


def test_missing_fields_become_blank(monkeypatch):
    serve(monkeypatch, lambda path, _: httpx.Response(200, json={"items": [{}], "sources": [{}]}))
    latest = data.latest_forecast()
    assert latest["prob_up"] is None and latest["target_at"] is None and latest["expired"] is True
    for read in TABLES.values():
        assert len(read()) == 1
    assert data.news()["age_label"].tolist() == ["Không rõ giờ đăng"]


@pytest.mark.parametrize("failure", [httpx.ConnectError("refused"), httpx.ReadTimeout("busy")])
def test_unreachable_api_raises_offline_with_start_command(monkeypatch, failure):
    def reply(*_):
        raise failure
    serve(monkeypatch, reply)
    for read in (data.latest_forecast, *TABLES.values()):
        with pytest.raises(data.ApiOffline, match="serve-api"):
            read()


@pytest.mark.parametrize("response, message", [
    (dict(status_code=503, json={"error": "OperationalError"}), "503"),
    (dict(status_code=200, text="<html>"), "định dạng"),
    (dict(status_code=200, json=[]), "định dạng"),
    (dict(status_code=200, json={"items": ["x"]}), "định dạng"),
])
def test_bad_response_raises_api_error_but_not_offline(monkeypatch, response, message):
    serve(monkeypatch, lambda *_: httpx.Response(**response))
    with pytest.raises(data.ApiError, match=message) as caught:
        data.news()
    assert not isinstance(caught.value, data.ApiOffline)


def test_forecast_past_its_target_is_expired(monkeypatch):
    row = {"prob_up": 0.6, "target_at": "2026-01-01T00:00:00.000000Z", "label": 1}
    serve(monkeypatch, lambda *_: httpx.Response(200, json={"items": [row]}))
    latest = data.latest_forecast()
    assert latest["expired"] is True and latest["label"] == 1


def test_unsafe_article_url_is_removed(monkeypatch):
    rows = [{"url": "javascript:alert(1)"}, {"url": "https://example.invalid/a"}]
    serve(monkeypatch, lambda *_: httpx.Response(200, json={"items": rows}))
    assert data.news()["url"].isna().tolist() == [True, False]
```

- [ ] **Step 2: Chạy để thấy test lỗi**

Run: `.\.venv\Scripts\python.exe -m pytest -q tests/test_dashboard_data.py`
Expected: lỗi `ModuleNotFoundError: No module named 'dashboard_data'`

- [ ] **Step 3: Viết `dashboard_data.py`**

- Gọi `httpx.get(..., timeout=5, trust_env=False)`. `trust_env=False` để proxy của máy không chặn localhost.
- `httpx.TransportError` và `httpx.InvalidURL` thành `ApiOffline`, thông báo có địa chỉ API và lệnh `serve-api`. Mã HTTP lỗi hoặc JSON sai cấu trúc thành `ApiError`, thông báo có path.
- `reindex(columns=...)` giữ đủ cột khi API thiếu trường. Cột `*_at` đọc với `errors="coerce"`, cột số dùng `pd.to_numeric(errors="coerce")` vì API trả giá dạng chuỗi.
- `age_label` nhận `Mới`, `Bài cũ` hoặc `Không rõ giờ đăng`. `expired` là `True` khi `target_at` thiếu hoặc đã qua.
- Lọc `url` bằng `astype("string")` trước `.str`, vì cột toàn null không có `.str`.

- [ ] **Step 4: Chạy toàn bộ test**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: `77 passed`

- [ ] **Step 5: Commit**

```powershell
git add dashboard_data.py tests/test_dashboard_data.py pyproject.toml
git commit -m "add API data layer for the dashboard"
```

---

### Task 3: Hướng dẫn chạy và checklist

**Files:**
- Modify: `README.md` (mục mới ngay trước "Demo dashboard chỉ đọc")
- Modify: `tests/README.md` (mục mới ở cuối)

**Interfaces:**
- Consumes: các hàm và lỗi của Task 2.

- [ ] **Step 1: README, mục "Chạy database, API và Streamlit"**

Gồm: khối biến môi trường chung (`PYTHONPATH`, `PYTHONUTF8=1`, `GOLD_DB_PATH`) cho ba cửa sổ PowerShell; lệnh `collect-news` và `live --channel local`; lệnh `serve-api`; lệnh Streamlit; bảng xử lý sự cố; đoạn cho người làm giao diện với ví dụ gọi module và ý nghĩa các giá trị trạng thái. Nói rõ `app.py` chỉ hiện dữ liệu API sau khi được ghép module.

- [ ] **Step 2: Checklist ở cuối `tests/README.md`**

Tách hai phần: **lớp dữ liệu** kiểm tra được ngay bằng dòng lệnh, và **giao diện** kiểm tra sau khi ghép. Phần giao diện phủ đủ năm mục của yêu cầu 4.

- [ ] **Step 3: Chạy đúng các lệnh trong README và phần checklist lớp dữ liệu**

Expected: số liệu của `latest_forecast()` khớp SQLite. Khi tắt API, lệnh kết thúc bằng `ApiOffline`. Đánh dấu mục đã đạt kèm ngày, để trống phần giao diện.

- [ ] **Step 4: Commit rồi trả lại thay đổi đã cất**

```powershell
git add README.md tests/README.md
git commit -m "document API startup and dashboard checks"
git stash pop
```
