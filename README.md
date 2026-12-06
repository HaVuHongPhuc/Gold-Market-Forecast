# Đồ án dự báo giá PAXG/USDT

Hệ thống dự báo xác suất giá đóng cửa PAXG/USDT trên Binance Spot tăng sau 15 phút. Giai đoạn 3 ghép dữ liệu giao dịch khung 5 phút với tin kinh tế và chính trị, phát lại được một giờ dự báo, đối chiếu trong SQLite và có bộ gửi Discord. Giai đoạn 4 thêm bản tin tin tức mỗi giờ cho kênh chung. Báo cáo sai số hằng ngày thuộc giai đoạn sau.

Thành viên mới clone repo nên đọc [Hướng dẫn sử dụng](HUONG_DAN_SU_DUNG.md) trước để biết cách cài đặt, nơi đặt Groq API key, Discord webhook và các lệnh thường dùng.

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

Chuẩn bị webhook của **kênh test được nhóm cho phép** và một Groq API key. Model mặc định là `openai/gpt-oss-20b`. Từ thư mục gốc, mở PowerShell riêng cho buổi thử.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
$env:GOLD_ENABLE_RSS = "1"
$env:GOLD_ENABLE_LLM = "1"
$env:GOLD_ENABLE_DISCORD = "1"
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Groq API key" -AsSecureString)).Password
$env:GOLD_DISCORD_TEST_WEBHOOK_URL = [System.Net.NetworkCredential]::new("", (Read-Host "Webhook kênh test" -AsSecureString)).Password
$candidate = "models/lightgbm-combined-market-news-v1-bf07d2b844f5.pkl"
& .\.venv\Scripts\python.exe -m gold_forecast.main live --channel test --model $candidate
```

Nhấn **Ctrl+C** để dừng. Lịch giá thử ở phút thứ 1 và 3 sau mốc 5 phút, lịch tin chạy độc lập. Nếu log báo `waiting_news`, chờ hai nhóm nguồn hoạt động hoặc kiểm tra các dòng `news`. Nếu mục gửi là `uncertain`, nhóm đối soát kênh test và SQLite trước khi xử lý tiếp. Sau buổi thử, đóng PowerShell để xóa các biến môi trường của phiên. Kịch bản kiểm tra và cách ghi SC-002 nằm trong [tests/README.md](tests/README.md).

Kênh chung dùng `--channel common` và `GOLD_DISCORD_WEBHOOK_URL`. Kênh nội bộ dùng `GOLD_DISCORD_REVIEW_WEBHOOK_URL` và dành cho báo cáo ở giai đoạn sau. Kênh chung chỉ dùng mô hình kết hợp đã được nhóm duyệt dựa trên dữ liệu có độ phủ live kiểm chứng được và quyền sử dụng phù hợp. Báo cáo hiện tại có trạng thái `research-only`.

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

Để thử phân loại thật, đặt `GOLD_ENABLE_LLM=1`, nhập Groq API key bằng lệnh dưới đây, rồi thêm `--classify --limit 3` vào lệnh `collect-news`. Mặc định dùng Groq với model `openai/gpt-oss-20b`. Có thể chọn model khác hỗ trợ Structured Outputs qua `LLM_MODEL`, ví dụ `openai/gpt-oss-120b`.

```powershell
$env:GOLD_ENABLE_LLM = "1"
$env:GROQ_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Groq API key" -AsSecureString)).Password
```

Kiểm thử ở bước 1 có phản hồi giả lập cho phần phân loại. [Fed RSS](https://www.federalreserve.gov/feeds/feeds.htm) · [BLS RSS](https://www.bls.gov/feed/) · [RSS Hội đồng EU](https://www.consilium.europa.eu/en/about-site/rss/) · [Groq Structured Outputs](https://console.groq.com/docs/structured-outputs)

### Cấu hình

| Biến môi trường | Mặc định hoặc cách dùng |
| --- | --- |
| `GOLD_DB_PATH` | `%LOCALAPPDATA%\gold_market_forecast\replay.sqlite3` hoặc SQLite riêng theo kênh `live-local.sqlite3`, `live-test.sqlite3`, `live-common.sqlite3`. `--db` ghi đè. Khi tự đặt đường dẫn, dùng một tệp riêng cho mỗi kênh. |
| `GOLD_SYMBOL`, `GOLD_TIMEZONE` | `PAXGUSDT`, `Asia/Ho_Chi_Minh`. Kết quả đối chiếu lưu theo UTC. |
| `GOLD_PRICE_POLL_DELAY_SECONDS`, `GOLD_PRICE_RETRY_DELAY_SECONDS` | `60` và `180` giây. |
| `GOLD_NEWS_POLL_SECONDS`, `GOLD_REVIEW_TIME`, `GOLD_HTTP_TIMEOUT_SECONDS` | `300` giây, `00:20` giờ địa phương và `15` giây. |
| `GOLD_NEWS_FRESHNESS_SECONDS` | `900` giây. Tuổi tối đa của lần kiểm tra nguồn tin thành công. |
| `LLM_PROVIDER`, `LLM_MODEL` | `groq` và `openai/gpt-oss-20b`. Đặt `LLM_PROVIDER=openai` để dùng lại OpenAI với `OPENAI_API_KEY`, model mặc định `gpt-6.1-terra`. |
| `GOLD_ENABLE_RSS`, `GOLD_ENABLE_LLM`, `GOLD_ENABLE_DISCORD` | Mặc định `0`. Bật LLM yêu cầu `GROQ_API_KEY`, hoặc `OPENAI_API_KEY` khi chọn OpenAI. Gói miễn phí của Groq giới hạn số yêu cầu, nên khi gặp HTTP 429 lượt phân loại dừng lại và vòng sau làm tiếp. Lệnh `live` chỉ yêu cầu webhook của kênh Discord được chọn. Phát lại dùng đầu ra cục bộ. |

Lệnh `replay` đối chiếu dự báo có sẵn trong CSV. Thêm `--simulate` để tạo dự báo mới bằng đồng hồ mô phỏng, ghi tin trong bộ gửi giả lập và đối chiếu giá đích.

## Cấu trúc thư mục

```text
gold_market_forecast/
├── README.md
├── src/gold_forecast/
│   ├── main.py                 # Điều phối các tác vụ định kỳ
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
├── models/README.md            # Mô hình đã lưu và thông tin phiên bản
└── tests/README.md             # Các tình huống cần kiểm thử
```

## Các luồng chính

1. **Dự báo mỗi 5 phút.** Khi nguồn trả về nến mới đã đóng, hệ thống tạo đầu vào từ các khung 5 phút, 15 phút và 1 giờ. Agent dự báo ghép giao dịch với bối cảnh kinh tế, chính trị đã có, gọi mô hình tính xác suất giá tăng sau 15 phút rồi lưu và đăng dự báo.
2. **Tổng hợp tin mỗi giờ.** Tác vụ thu thập chuẩn bị danh sách bài mới. Agent dùng kho sự kiện đã xử lý cho dự báo để viết bản tóm tắt kèm nguồn.
3. **Đối chiếu và rà soát.** Khi có nến ở mốc dự báo, hệ thống ghi nhận kết quả thực tế. Agent rà soát dùng số liệu này để viết báo cáo hằng ngày. Khi đủ dữ liệu, nhóm có thể huấn luyện mô hình ứng viên và kiểm tra trước khi đổi phiên bản đang chạy.

## Thứ tự triển khai

1. Bắt đầu bằng dữ liệu nến và dự báo mẫu, rồi ghép chúng trong [evaluate.py](src/gold_forecast/forecasting/evaluate.py).
2. Nối mô hình dự báo với một kênh gửi thử và chạy lại dữ liệu lịch sử. Sau đó kết nối nguồn giá live.
3. Bổ sung bản tin hằng giờ và agent rà soát. Dùng kết quả đã lưu để thử huấn luyện lại và so sánh các phiên bản.
