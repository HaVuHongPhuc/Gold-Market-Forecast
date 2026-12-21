# Đồ án dự báo giá PAXG/USDT

Hệ thống dự báo xác suất giá đóng cửa PAXG/USDT trên Binance Spot tăng sau 15 phút. Giai đoạn 3 ghép dữ liệu giao dịch khung 5 phút với tin kinh tế và chính trị, phát lại được một giờ dự báo, đối chiếu trong SQLite và có bộ gửi Discord. Giai đoạn 4 thêm bản tin tin tức mỗi giờ cho kênh chung. Báo cáo sai số hằng ngày thuộc giai đoạn sau.

Thành viên mới clone repo nên đọc [Hướng dẫn sử dụng](HUONG_DAN_SU_DUNG.md) trước để biết cách cài đặt, chọn nhà cung cấp AI, nhập API key và cấu hình Discord webhook.

## Thiết lập môi trường Python

Dùng Python 3.14 x64 và uv. Từ thư mục gốc, tạo môi trường ảo và cài các phiên bản đã khóa cho Windows.

```powershell
uv venv --python 3.14
uv pip sync --python .venv/Scripts/python.exe requirements.lock
.\.venv\Scripts\python.exe -m pytest --version
```

`pyproject.toml` khai báo thư viện và cấu hình pytest. `requirements.lock` khóa các thư viện của dự án, pytest và ipykernel dùng để chạy notebook. Đã kiểm tra `fit()` và `predict_proba()` với Logistic Regression và LightGBM bằng dữ liệu mô phỏng.

## Tự chạy giai đoạn 3

1. Mở [phase3_replay.ipynb](notebooks/phase3_replay.ipynb) trong VS Code.
2. Chọn kernel có đường dẫn `.venv\Scripts\python.exe` rồi bấm **Run All**.
3. Xem **12 tin giả lập, 12 kết quả đã chấm và 0 tin mới khi phát lại**. Phần cuối hiển thị số kỳ giá, số sự kiện và bảng Brier score trên dữ liệu lịch sử.

Notebook dùng SQLite trong bộ nhớ và chạy các ca HTTP giả lập. Để tạo lại bộ mô hình, chạy PowerShell từ thư mục gốc.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
& .\.venv\Scripts\python.exe -m gold_forecast.main train --events data/processed/news_events.csv --coverage data/processed/news_coverage.json
```

Lệnh dùng mặc định CSV giá một năm ở `data/processed/paxgusdt_5m_1y.csv`. Nguồn, thời gian và giới hạn dữ liệu nằm trong [data/README.md](data/README.md). Phiên bản mô hình và kết quả nằm trong [models/README.md](models/README.md).

### Chạy thử Discord

Để gửi một tin mẫu, mở [phase3_replay.ipynb](notebooks/phase3_replay.ipynb) và chạy các ô phát lại. Ở mục **Gửi một tin mẫu lên Discord**, đổi `SEND_DISCORD_TEST = False` thành `True` rồi chạy riêng ô đó. Dán Webhook URL của kênh test vào ô nhập được che và nhấn **Enter**. Nếu thành công, notebook hiển thị ID tin nhắn và kênh nhận một bản dự báo có nhãn dữ liệu mô phỏng.

### Chạy luồng live trên kênh test

Chuẩn bị webhook của **kênh test được nhóm cho phép** và API key cho nhà cung cấp bạn chọn. Ví dụ Gemini:

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
$env:GOLD_ENABLE_RSS = "1"
$env:GOLD_ENABLE_LLM = "1"
$env:GOLD_ENABLE_DISCORD = "1"
$env:LLM_PROVIDER = "gemini"
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password
$env:GOLD_DISCORD_TEST_WEBHOOK_URL = [System.Net.NetworkCredential]::new("", (Read-Host "Webhook kênh test" -AsSecureString)).Password
$candidate = "models/lightgbm-combined-market-news-v1-bf07d2b844f5.pkl"
& .\.venv\Scripts\python.exe -m gold_forecast.main live --channel test --model $candidate
```

Nhấn **Ctrl+C** để dừng. Lịch giá thử ở phút thứ 1 và 3 sau mốc 5 phút, lịch tin chạy độc lập. Nếu log báo `waiting_news`, chờ hai nhóm nguồn hoạt động hoặc kiểm tra các dòng `news`. Nếu mục gửi là `uncertain`, nhóm đối soát kênh test và SQLite trước khi xử lý tiếp. Sau buổi thử, đóng PowerShell để xóa các biến môi trường của phiên. Kịch bản kiểm tra và cách ghi SC-002 nằm trong [tests/README.md](tests/README.md).

Tin dự báo Discord nêu xác suất, phiên bản mô hình, tín hiệu tăng/không tăng/trung tính và gợi ý chung là theo dõi/chờ xác nhận; gợi ý dựa trên xác suất so với 50%, không phải lệnh mua/bán hay lời khuyên cá nhân. Bài tin có nhóm, nhà phát hành, giờ đăng/nhận/xử lý theo `Asia/Ho_Chi_Minh`, URL gốc và mốc chốt digest. Các giờ này phản ánh ba mốc lưu trong SQLite, không phải suy đoán. Công cụ tự động không biết thời hạn, mục tiêu hay mức chịu rủi ro của từng người đọc; [Investor.gov lưu ý](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-alerts/investor-56) công cụ tự động có thể không đánh giá được hoàn cảnh riêng của mỗi nhà đầu tư.

Kênh chung dùng `--channel common` và `GOLD_DISCORD_WEBHOOK_URL`. Kênh nội bộ dùng `GOLD_DISCORD_REVIEW_WEBHOOK_URL` và dành cho báo cáo ở giai đoạn sau. Kênh chung chỉ dùng mô hình kết hợp đã được nhóm duyệt dựa trên dữ liệu có độ phủ live kiểm chứng được và quyền sử dụng phù hợp. Báo cáo hiện tại có trạng thái `research-only`.

### Chạy wizard tự cấu hình cho khách hàng

Khách hàng tự chạy launcher từ thư mục gốc trong bản clone đã cài dependencies và có model kết hợp trong `models/`:

```powershell
py main.py
```

Lệnh hỏi provider (Gemini, Groq hoặc OpenAI), key, tên model LLM và Discord webhook. Trên Windows, key và webhook được nhập bằng `Read-Host -AsSecureString`: có thể dán nhưng ký tự không hiện. Chương trình chỉ giải mã tạm trong bộ nhớ để gọi API; không hash vì cần secret gốc để xác thực và không lưu vào file, SQLite hay log. Mặc định chạy liên tục, gửi dự báo theo chu kỳ 5 phút và bản tin theo lịch; nhấn `Ctrl+C` để dừng. Trả lời `n` hoặc thêm `--once` để chạy một kỳ. Chỉ dùng webhook của kênh bạn sở hữu/được phép. Provider chưa tích hợp không dùng được key của họ. Nếu `py` chọn Python không có dependencies dự án, chạy `& .\.venv\Scripts\python.exe main.py`.

## Tự chạy giai đoạn 4 · Bản tin mỗi giờ

Mở [phase4_news_digest.ipynb](notebooks/phase4_news_digest.ipynb), chọn kernel `.venv\Scripts\python.exe`, rồi bấm **Run All** để xem RSS giả lập, bản tin theo giờ, bài đến muộn và kết quả chín ca SC-003. Notebook dùng bộ gửi giả lập và không cần API key. Ở ô Discord cuối notebook, đổi `SEND_DISCORD_TEST = False` thành `True` rồi chạy riêng ô đó để gửi tin mẫu. Webhook được nhập trong ô che. Ô mặc định tắt.

Chạy riêng các ca SC-003 bằng `.\.venv\Scripts\python.exe -m pytest -q tests/test_news_digest.py`.

Để xem bản tin từ tin thật, thu thập và phân loại tin bằng `collect-news --classify` (bước 4 của giai đoạn 2), rồi chạy lệnh dưới đây trên cùng SQLite. `--hour` là giờ chốt theo UTC, bỏ trống thì dùng giờ hiện tại. Thêm `--summarize` để agent viết lại từng ý, nếu không bản tin dùng tóm tắt đã phân loại.

```powershell
Push-Location .\src
try {
    & ..\.venv\Scripts\python.exe -m gold_forecast.main digest --db $newsDb --hour 2026-12-03T02:00:00Z
} finally {
    Pop-Location
}
```

Khi chạy `live`, vòng tin tự tạo bản tin của giờ hiện tại sau lần đọc tin đầu tiên trong giờ và gửi vào cùng kênh với dự báo. Bản tin chỉ dùng bài đã nhận và phân loại trước đầu giờ. Giờ không có tin phù hợp thì không gửi gì.

## Tự chạy giai đoạn 2

### Chạy bằng notebook

1. Trong VS Code, dùng **File → Open Folder** để mở thư mục `gold_market_forecast`, rồi mở [phase2_replay.ipynb](notebooks/phase2_replay.ipynb). Nếu chưa có trình chọn kernel, kiểm tra extension Jupyter đã được bật.
2. Ở góc trên bên phải, chọn **Select Kernel → Python Environments**. Nếu đã có kernel đang chọn, bấm **Select Another Kernel…** trước. Chọn mục có đường dẫn `.venv\Scripts\python.exe`. Mục đó có thể hiển thị theo tên phiên bản Python.
3. Nếu danh sách chưa thấy môi trường, nhấn **Ctrl+Shift+P**, chạy **Python Environments: Refresh All Environment Managers**, rồi mở lại trình chọn kernel. [Hướng dẫn tìm môi trường của VS Code](https://code.visualstudio.com/docs/python/environments#troubleshoot-environment-discovery)
4. Bấm **Run All** để xem bảng kết quả lưu trong SQLite và kết quả pytest ngay trong notebook. Dữ liệu mẫu cho 12 dự báo đã chấm và 1 dự báo đang chờ. [Hướng dẫn notebook của VS Code](https://code.visualstudio.com/docs/datascience/jupyter-notebooks)

### Chạy bằng PowerShell

Mở PowerShell tại thư mục gốc của dự án. Nếu chưa có `.venv`, làm phần thiết lập môi trường ở trên.

### 1. Chạy kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Các bài kiểm thử dùng SQLite tạm, hai CSV mẫu và HTTP giả lập. Lệnh này chạy được khi chưa có API key. Để kiểm tra riêng SC-004, chạy `.\.venv\Scripts\python.exe -m pytest -q tests/test_evaluate.py`.

### 2. Phát lại dữ liệu mẫu và đối chiếu

```powershell
$demoDb = Join-Path $env:TEMP "gold-forecast-phase2-sample.sqlite3"
Push-Location .\src
try {
    & ..\.venv\Scripts\python.exe -m gold_forecast.main replay --db "$demoDb" --as-of 2026-11-28T12:16:00Z
} finally {
    Pop-Location
}
```

Lệnh đọc [candles.csv](data/sample/candles.csv) và [predictions.csv](data/sample/predictions.csv), chấm giá tại đúng mốc 15 phút và in báo cáo giả lập ra màn hình. Kết quả kỳ vọng lần đầu là `scored=12 pending=1 newly_scored=12`. Chạy lại cùng khối lệnh để dùng cùng tệp và kiểm tra `newly_scored=0`. Dòng báo thiếu 9 mốc đến từ khoảng trống có chủ ý trong mẫu.

### 3. Kiểm tra hàng đã lưu trong SQLite

Chạy từ thư mục gốc sau bước trên. Khối này đặt lại đường dẫn nên có thể dùng trong cửa sổ PowerShell mới. Nếu đang ở dấu nhắc `sqlite>`, gõ `.quit` rồi nhấn Enter để quay lại PowerShell.

```powershell
$demoDb = Join-Path $env:TEMP "gold-forecast-phase2-sample.sqlite3"
if (Test-Path -LiteralPath $demoDb -PathType Leaf) {
    & .\.venv\Scripts\python.exe -m sqlite3 "$demoDb" "SELECT f.forecast_id, f.base_close, o.target_close, o.label FROM forecasts f LEFT JOIN outcomes o USING (forecast_id) ORDER BY f.base_at"
} else {
    Write-Error "Chưa có tệp demo. Hãy chạy bước phát lại trước."
}
```

`DEMO-003` có giá đích bằng giá gốc và nhãn `0`. `DEMO-013` có giá đích và nhãn `None`. Đối chiếu 13 dòng với [bảng tính tay](data/README.md#đối-chiếu-bằng-tay). [SQLite CLI của Python](https://docs.python.org/3.14/library/sqlite3.html#command-line-interface)

### 4. Chạy thử thu thập tin nếu cần

Bước này gọi các RSS công khai một lần và lưu kết quả vào một SQLite riêng. Mở một phiên PowerShell riêng tại thư mục gốc.

```powershell
$env:GOLD_ENABLE_RSS = "1"
$newsDb = Join-Path $env:TEMP "gold-forecast-news.sqlite3"
Push-Location .\src
try {
    & ..\.venv\Scripts\python.exe -m gold_forecast.main collect-news --db $newsDb
} finally {
    Pop-Location
}
```

Để thử phân loại thật bằng Gemini, đặt `GOLD_ENABLE_LLM=1` và chọn đúng nhà cung cấp cùng API key, rồi thêm `--classify --limit 3` vào lệnh `collect-news`:

```powershell
$env:GOLD_ENABLE_LLM = "1"
$env:LLM_PROVIDER = "gemini"
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password
```

Gemini dùng model mặc định `gemini-helium`; đổi bằng `LLM_MODEL` nếu model đó không được bật cho API key/tài khoản của bạn. Chọn `LLM_PROVIDER=groq` với `GROQ_API_KEY` hoặc `LLM_PROVIDER=openai` với `OPENAI_API_KEY` để dùng nhà cung cấp tương ứng. Mỗi lần chạy backend chọn một provider. Khách hàng xem dashboard không cần đưa API key của họ cho hệ thống.

Kiểm thử ở bước 1 có phản hồi giả lập cho phần phân loại. [Fed RSS](https://www.federalreserve.gov/feeds/feeds.htm) · [BLS RSS](https://www.bls.gov/feed/) · [RSS Hội đồng EU](https://www.consilium.europa.eu/en/about-site/rss/) · [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs)

### Cấu hình

| Biến môi trường | Mặc định hoặc cách dùng |
| --- | --- |
| `GOLD_DB_PATH` | `%LOCALAPPDATA%\gold_market_forecast\replay.sqlite3` hoặc SQLite riêng theo kênh `live-local.sqlite3`, `live-test.sqlite3`, `live-common.sqlite3`. `--db` ghi đè. Khi tự đặt đường dẫn, dùng một tệp riêng cho mỗi kênh. |
| `GOLD_SYMBOL`, `GOLD_TIMEZONE` | `PAXGUSDT`, `Asia/Ho_Chi_Minh`. Kết quả đối chiếu lưu theo UTC. |
| `GOLD_PRICE_POLL_DELAY_SECONDS`, `GOLD_PRICE_RETRY_DELAY_SECONDS` | `60` và `180` giây. |
| `GOLD_NEWS_POLL_SECONDS`, `GOLD_REVIEW_TIME`, `GOLD_HTTP_TIMEOUT_SECONDS` | `300` giây, `00:20` giờ địa phương và `15` giây. |
| `GOLD_NEWS_FRESHNESS_SECONDS` | `900` giây. Tuổi tối đa của lần kiểm tra nguồn tin thành công. |
| `LLM_PROVIDER`, `LLM_MODEL` | Provider mặc định `groq` với model `openai/gpt-oss-20b`. Gemini dùng `GEMINI_API_KEY` và model mặc định `gemini-helium`; OpenAI dùng `OPENAI_API_KEY` và model mặc định `gpt-6.1-terra`. Có thể ghi đè model bằng `LLM_MODEL`. |
| `GOLD_ENABLE_RSS`, `GOLD_ENABLE_LLM`, `GOLD_ENABLE_DISCORD` | Mặc định `0`. Khi bật LLM, chỉ cần key khớp provider đã chọn: `GROQ_API_KEY`, `GEMINI_API_KEY` hoặc `OPENAI_API_KEY`. Khi gặp HTTP 429 lượt phân loại dừng lại và vòng sau làm tiếp. Lệnh `live` chỉ yêu cầu webhook của kênh Discord được chọn. Phát lại dùng đầu ra cục bộ. |

Lệnh `replay` đối chiếu dự báo có sẵn trong CSV. Thêm `--simulate` để tạo dự báo mới bằng đồng hồ mô phỏng, ghi tin trong bộ gửi giả lập và đối chiếu giá đích.

## Cấu trúc thư mục

```text
gold_market_forecast/
├── README.md
├── src/gold_forecast/
│   ├── main.py                 # Điều phối các tác vụ định kỳ
│   ├── api/app.py              # API GET chỉ đọc cho dashboard demo
│   ├── replay.py               # Phát lại từ CSV với đồng hồ mô phỏng
│   ├── live.py                 # Lịch giá, lịch tin và gửi dự báo
│   ├── config.py               # Cấu hình nguồn, lịch chạy và kênh gửi
│   ├── storage.py              # Lưu dự báo, kết quả, tin và trạng thái gửi
│   ├── time_utils.py           # Chuẩn hóa thời gian UTC
│   ├── data/
│   │   ├── candles.py          # Lấy và chuẩn hóa nến giá vàng
│   │   ├── binance_archive.py   # Tải và ghép lịch sử Binance Vision
│   │   ├── features.py         # Tạo đầu vào từ các khung nến đã đóng
│   │   ├── news_history.py      # Kiểm tra và đọc phiên bản sự kiện từ CSV
│   │   └── news_sources.py     # Thu thập tin và lọc bài trùng
│   ├── forecasting/
│   │   ├── predict.py          # Tính xác suất tăng sau 15 phút
│   │   ├── evaluate.py         # Đối chiếu dự báo và tính sai số
│   │   └── train.py            # Huấn luyện và so sánh phiên bản mô hình
│   ├── agents/
│   │   ├── llm_client.py       # Gọi mô hình và trả JSON theo lược đồ
│   │   ├── news_agent.py       # Agent phân tích và lưu sự kiện
│   │   ├── forecast_agent.py   # Agent kết hợp đầu vào và gọi mô hình
│   │   └── review_agent.py     # Agent rà soát sai số hằng ngày
│   └── delivery/
│       ├── publisher.py        # Định dạng tin và chọn kênh gửi
│       ├── discord.py          # Tích hợp Discord webhook
│       └── telegram.py         # Tích hợp Telegram Bot API
├── data/README.md              # Dữ liệu mẫu, dữ liệu thô và đã xử lý
├── dashboard_data.py            # Đọc API cho giao diện Streamlit
├── web/index.html              # Dashboard responsive hướng Bảng D
├── models/README.md            # Mô hình đã lưu và thông tin phiên bản
└── tests/README.md             # Các tình huống cần kiểm thử
```

## Các luồng chính

1. **Dự báo mỗi 5 phút.** Khi nguồn trả về nến mới đã đóng, hệ thống tạo đầu vào từ các khung 5 phút, 15 phút và 1 giờ. Agent dự báo ghép giao dịch với bối cảnh kinh tế, chính trị đã có, gọi mô hình tính xác suất giá tăng sau 15 phút rồi lưu và đăng dự báo.
2. **Tổng hợp tin mỗi giờ.** Tác vụ thu thập chuẩn bị danh sách bài mới. Agent dùng kho sự kiện đã xử lý cho dự báo để viết bản tóm tắt kèm nguồn.
3. **Đối chiếu và rà soát.** Khi có nến ở mốc dự báo, hệ thống ghi nhận kết quả thực tế. Agent rà soát dùng số liệu này để viết báo cáo hằng ngày. Khi đủ dữ liệu, nhóm có thể huấn luyện mô hình ứng viên và kiểm tra trước khi đổi phiên bản đang chạy.

## Chạy database, API và Streamlit

`live` và `collect-news` ghi SQLite, `serve-api` đọc SQLite và trả JSON, giao diện đọc API qua [dashboard_data.py](dashboard_data.py). Mở ba cửa sổ PowerShell tại thư mục gốc và chạy khối này trong **cả ba cửa sổ** để chúng dùng chung một database.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
$env:PYTHONUTF8 = "1"
$env:GOLD_DB_PATH = Join-Path $env:LOCALAPPDATA "gold_market_forecast\live-local.sqlite3"
```

**Cửa sổ 1 · Database.** Hai lệnh gọi RSS và Binance công khai, không gửi Discord. Tệp SQLite được tạo tự động. Chờ dòng `forecasts=['created']`.

Nên bật LLM trong cửa sổ này trước khi chạy, theo [cách đặt provider và API key](#4-chạy-thử-thu-thập-tin-nếu-cần). Không có LLM thì tin, nguồn và log Binance vẫn được ghi, nhưng khi nguồn vừa đăng bài trong 24 giờ, `live` chờ phân loại bài đó và không tạo dự báo.

```powershell
$env:GOLD_ENABLE_RSS = "1"
.\.venv\Scripts\python.exe -m gold_forecast.main collect-news
.\.venv\Scripts\python.exe -m gold_forecast.main live --channel local --model models/lightgbm-combined-market-news-v1-bf07d2b844f5.pkl
```

**Cửa sổ 2 · API.**

```powershell
.\.venv\Scripts\python.exe -m gold_forecast.main serve-api --db $env:GOLD_DB_PATH
```

**Cửa sổ 3 · Streamlit.** Trình duyệt mở `http://localhost:8501`. Trang chỉ hiện dữ liệu API sau khi `app.py` gọi `dashboard_data`.

```powershell
.\.venv\Scripts\python.exe -m pip install "streamlit>=1.40,<2"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Dừng từng cửa sổ bằng **Ctrl+C**. Nếu API chạy ở cổng khác, đặt `$env:GOLD_API_URL = "http://127.0.0.1:<cổng>"` ở cửa sổ 3 trước khi mở Streamlit.

| Hiện tượng | Cách xử lý |
| --- | --- |
| Không kết nối được API | Kiểm tra cửa sổ 2. Nếu API vẫn chạy, đóng các tab trình duyệt đang mở cổng 8765 rồi tải lại, vì API chỉ phục vụ một kết nối mỗi lúc. |
| Mọi phần đều trống | `GOLD_DB_PATH` của cửa sổ 1 và 2 khác nhau. Đường dẫn sai tạo ra database rỗng mà không báo lỗi. |
| Cửa sổ 1 lặp lại `forecasts=['waiting_news']`, không có dự báo mới | Có bài đăng trong 24 giờ chưa được phân loại. Bật LLM rồi chạy lại `live`. Nếu không có API key, dự báo chỉ chạy lại khi bài đó quá 24 giờ. Nếu LLM đã bật, xem dòng `news` và `classification_error` trong log. |
| Log Binance trống | Chỉ lệnh `live` ghi log này. |
| Tin chưa được phân loại | Phân loại cần LLM, xem [Chạy thử thu thập tin](#4-chạy-thử-thu-thập-tin-nếu-cần). |

### Ghép dữ liệu vào giao diện

Giao diện gọi các hàm dưới đây và không tự chạy mô hình hay phân loại tin.

```python
import streamlit as st
import dashboard_data as data

try:
    forecast = data.latest_forecast()
    news = data.news()
except data.ApiOffline as exc:   # API tắt: báo một lần rồi dừng trang
    st.error(str(exc))
    st.stop()
except data.ApiError as exc:     # riêng một endpoint lỗi
    st.error(str(exc))
    st.stop()
```

Muốn một endpoint lỗi không ẩn các phần khác thì bắt `ApiError` riêng cho từng lời gọi.

| Hàm | Trả về | Giá trị cần hiển thị |
| --- | --- | --- |
| `latest_forecast()` | `dict`, hoặc `None` khi chưa có dự báo | `prob_up` từ 0 đến 1. `label` là 1 (tăng), 0 (không tăng), `None` (đang chờ). `expired=True` nghĩa là đã qua mốc đích, không hiện như dự báo hiện tại. |
| `forecast_history(limit=100)` | Bảng, mới nhất trước | Như trên, ô trống khi thiếu. |
| `news(limit=100)` | Bảng, mới nhất trước | `age_label` là `Mới`, `Bài cũ` (đăng quá 24 giờ) hoặc `Không rõ giờ đăng`. `relevant` là 1, 0 hoặc trống (chưa phân loại). `url` trống thì không tạo liên kết. |
| `sources_health()` | Bảng theo nguồn | `active_with_items` (feed có bài, chưa chắc là bài mới), `active_no_new_items` (feed trống), `stale` (quá hạn kiểm tra), `error`, `not_checked`. |
| `market_checks(limit=100)` | Bảng, mới nhất trước | `ok` (đủ nến kỳ này), `missing_expected_candle` (thiếu nến kỳ này), `error` (lỗi lấy giá). |

Bảng rỗng (`.empty`) nghĩa là chưa có dữ liệu. Ô trống trong bảng là `NaN` hoặc `NaT`, và `if` coi `NaN` là đúng, nên kiểm tra bằng `pd.notna(row.url)` thay cho `if row.url`. `limit` từ 1 đến 100. Mọi giờ đã đổi sang giờ Việt Nam. Sau khi ghép, kiểm tra theo [checklist dashboard](tests/README.md#checklist-dashboard-streamlit).

## Demo dashboard chỉ đọc

Dashboard tối giản chạy cùng API WSGI, mặc định chỉ bind `127.0.0.1`. Chọn đúng DB đã có dữ liệu; API không thu thập dữ liệu, không gửi Discord và không ghi dự báo.

```powershell
$env:GOLD_DB_PATH = Join-Path $env:LOCALAPPDATA "gold_market_forecast\live-local.sqlite3"
Push-Location .\src
try {
    & ..\.venv\Scripts\python.exe -m gold_forecast.main serve-api --host 127.0.0.1 --port 8765
} finally {
    Pop-Location
}
```

Mở `http://127.0.0.1:8765/`. API cung cấp `/api/health`, `/api/forecasts/latest`, `/api/forecasts/history?limit=50`, `/api/news?limit=30`, `/api/market/checks?limit=50` và `/api/sources/health`. Màn Lịch sử có bảng dấu vết từng lần kiểm tra nến Binance. Màn Bối cảnh liệt kê bài đã lưu kể cả bài chưa phân loại hoặc bị đánh dấu không liên quan; tin Discord dùng bài gần nhất làm ngữ cảnh dự phòng khi không có bài đủ điều kiện mới, ghi rõ đó là bài cũ và không phải căn cứ của dự báo hiện tại. Dừng bằng Ctrl+C. Không bind API trực tiếp ra Internet; trước khi triển khai cần thiết kế xác thực, TLS, giới hạn truy cập và sao lưu phù hợp.

## Bảo mật và vận hành

- Webhook Discord và khóa LLM chỉ cấu hình qua biến môi trường, không đưa vào notebook, mã nguồn hay ảnh chụp. Nếu khóa từng bị commit/chia sẻ, thu hồi ở nhà cung cấp rồi tạo khóa mới; xóa khỏi Git không làm khóa cũ mất hiệu lực.
- Dùng một tiến trình `live` cho mỗi SQLite. Khi dừng, nhấn Ctrl+C để worker ngừng có kiểm soát; khi khởi động lại, tác vụ live đánh dấu mục đang gửi là chưa rõ để đối soát, không gửi lại mù quáng.
- SQLite là dữ liệu cục bộ. Dừng tiến trình trước khi sao lưu; sao chép DB cùng các tệp `-wal`/`-shm` nếu còn tồn tại, hoặc dùng SQLite backup API. Khôi phục bằng cách đặt bản sao vào vị trí DB cấu hình rồi chạy lại API/live. Kiểm tra bản sao bằng `PRAGMA integrity_check` trong công cụ SQLite.
- Health API chỉ xác nhận API/DB đọc được. Theo dõi `/api/sources/health` để phân biệt nguồn khỏe nhưng không có bài mới với stale/lỗi; chưa có giám sát ngoài máy hay cam kết SLA.
- Feed RSS có cửa sổ lưu bài hữu hạn; nếu nguồn không hỗ trợ backfill, hệ thống không thể khôi phục bài đã rời khỏi feed. Ghi rõ bài được nhận lúc nào và không gọi đó là tin luôn mới nhất.

## Thứ tự triển khai

1. Bắt đầu bằng dữ liệu nến và dự báo mẫu, rồi ghép chúng trong [evaluate.py](src/gold_forecast/forecasting/evaluate.py).
2. Nối mô hình dự báo với một kênh gửi thử và chạy lại dữ liệu lịch sử. Sau đó kết nối nguồn giá live.
3. Bổ sung bản tin hằng giờ và agent rà soát. Dùng kết quả đã lưu để thử huấn luyện lại và so sánh các phiên bản.
