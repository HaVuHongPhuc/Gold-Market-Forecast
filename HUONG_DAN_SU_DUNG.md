# Hướng dẫn sử dụng Gold-Market-Forecast

Tài liệu dành cho thành viên vừa clone repo. Nội dung gồm cách cài đặt, chọn nhà cung cấp AI, nhập API key và Discord webhook, các lệnh thường dùng, chỗ sửa khi muốn đổi hành vi hệ thống và cách xử lý lỗi hay gặp. Chi tiết kỹ thuật và kết quả từng giai đoạn nằm trong [README.md](README.md), [đặc tả](specs/001-gold-price-forecast/spec.md), [kế hoạch](specs/001-gold-price-forecast/plan.md) và [danh sách công việc](specs/001-gold-price-forecast/tasks.md).

## 1. Hệ thống làm gì

Đây là chương trình Python chạy nền bằng dòng lệnh, không có giao diện web.

- **Mỗi 5 phút**, chương trình lấy giá PAXG/USDT từ Binance Spot, ghép với tin kinh tế và chính trị, rồi dùng mô hình LightGBM tính xác suất giá tăng sau 15 phút. Kết quả được gửi lên Discord.
- **Mỗi giờ**, chương trình gửi một bản tin ngắn gồm các tin liên quan đến vàng, mỗi ý kèm giờ đăng và link bài gốc.
- **Gemini, Groq hoặc OpenAI** (mô hình ngôn ngữ) có thể được chọn để phân loại và tóm tắt tin. Con số xác suất do LightGBM tính.
- Tin dự báo Discord có xác suất, phiên bản mô hình, căn cứ, tín hiệu và gợi ý tham khảo chung để theo dõi/chờ xác nhận. Bản tin giờ ghi giờ đăng, nhận và phân loại xong theo múi giờ nêu trong tin.
- Mọi dự báo, kết quả, tin và trạng thái gửi được lưu trong SQLite.

| Agent | File | Vai trò |
| --- | --- | --- |
| Đọc tin | `src/gold_forecast/agents/news_agent.py` | Phân loại tin, chọn bài và viết bản tin mỗi giờ |
| Dự báo | `src/gold_forecast/agents/forecast_agent.py` | Ghép giá với tin và gọi LightGBM |
| Rà soát | `src/gold_forecast/agents/review_agent.py` | Báo cáo sai số hằng ngày (giai đoạn 5, chưa làm) |

## 2. Cần chuẩn bị

- Windows 10 hoặc 11, PowerShell và Git.
- **API key của một nhà cung cấp LLM được hỗ trợ** (Gemini, Groq hoặc OpenAI) để phân loại tin.
- **Discord webhook** của kênh bạn muốn nhận tin.
- Không cần cài Python trước. Công cụ `uv` sẽ tự tải Python 3.14.

## 3. Cài đặt lần đầu

Mở PowerShell ở thư mục muốn đặt project.

```powershell
git clone <địa chỉ repo của nhóm>
cd Gold-Market-Forecast
uv --version
```

Nếu lệnh `uv --version` báo `not recognized`, cài `uv` rồi thêm vào PATH của cửa sổ hiện tại.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
$env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
```

Tạo môi trường ảo `.venv`, cài đúng các phiên bản đã khóa và chạy kiểm thử.

```powershell
uv venv --python 3.14
uv pip sync --python .venv\Scripts\python.exe requirements.lock
.\.venv\Scripts\python.exe -m pytest -q
```

Tất cả kiểm thử phải đạt (49 ca tại ngày 03/12/2026). Thư mục `.venv` không được đưa lên git, nên mỗi máy tự tạo một lần. Trong VS Code, chọn interpreter `.venv\Scripts\python.exe` để chạy notebook và kiểm thử.

## 4. Lấy API key AI và Discord webhook

### Chọn nhà cung cấp AI

Chọn một nhà cung cấp rồi tạo API key trong tài khoản của nhà cung cấp đó:

- [Gemini API key](https://aistudio.google.com/apikey) từ Google AI Studio.
- [Groq API key](https://console.groq.com/keys) từ Groq Console.
- [OpenAI API key](https://platform.openai.com/api-keys) từ OpenAI Platform.

Key của các nhà cung cấp không thay thế cho nhau. Ví dụ Gemini key phải đi cùng provider Gemini; nếu gán vào Groq, hệ thống gửi nó đến endpoint Groq và yêu cầu sẽ lỗi. Khách hàng tự chạy chương trình có thể dùng key của Gemini, Groq hoặc OpenAI. Key từ nhà cung cấp khác chưa được tích hợp.

Gói miễn phí giới hạn số yêu cầu mỗi phút. Khi chạm giới hạn, hệ thống báo `LLMRateLimited`, dừng lượt phân loại và làm tiếp ở lần chạy sau.

### Discord webhook

1. Trong Discord, mở **Cài đặt máy chủ** → **Tích Hợp** → **Webhook** → **Webhook mới**. Cách khác là rê chuột vào kênh → ⚙ **Chỉnh sửa kênh** → **Tích Hợp**.
2. Chọn kênh nhận tin, rồi bấm **Sao chép URL Webhook**.
3. Nếu không thấy mục **Tích Hợp**, tài khoản của bạn chưa có quyền **Quản lý Webhook**. Hãy nhờ chủ server tạo webhook và gửi riêng URL, hoặc tự tạo server riêng để thử.

URL phải bắt đầu bằng `https://discord.com/api/webhooks/`. Hệ thống dùng ba kênh.

| Kênh | Biến môi trường | Dùng cho |
| --- | --- | --- |
| Kênh test | `GOLD_DISCORD_TEST_WEBHOOK_URL` | `live --channel test` và các buổi thử |
| Kênh chung `#du-bao-vang` | `GOLD_DISCORD_WEBHOOK_URL` | `live --channel common`, gửi khách hàng sau khi nhóm duyệt mô hình |
| Kênh nội bộ `#ra-soat-mo-hinh` | `GOLD_DISCORD_REVIEW_WEBHOOK_URL` | Báo cáo sai số hằng ngày ở giai đoạn 5 |
| Kênh Discord của khách hàng | `GOLD_DISCORD_CUSTOMER_WEBHOOK_URL` | Lệnh `customer`; webhook do người chạy tự nhập |

### Chạy wizard cho khách hàng

Từ thư mục gốc repo, chạy launcher:

```powershell
py main.py
```

Nếu cần chỉ rõ Python trong môi trường dự án, chạy `& .\.venv\Scripts\python.exe main.py`. Không cần thêm `customer`: launcher tự mở wizard đó khi không có đối số.

Wizard hỏi provider, API key, tên model LLM và webhook. Trên Windows, key và webhook được nhập bằng `Read-Host -AsSecureString`: có thể dán nhưng ký tự không hiện trên màn hình. Chương trình chỉ giải mã tạm trong bộ nhớ để gọi API, không hash vì cần dùng secret gốc để xác thực, và không lưu vào `.env`, shell history, SQLite hay log. Mỗi key chỉ dùng với provider tương ứng. Provider hiện hỗ trợ là Gemini, Groq và OpenAI; API key của dịch vụ chưa tích hợp sẽ không hoạt động.

Wizard mặc định chạy liên tục, gửi dự báo theo chu kỳ 5 phút và bản tin theo lịch; nhấn `Ctrl+C` để dừng. Trả lời `n` ở câu hỏi chạy liên tục nếu chỉ muốn một kỳ. Có thể thêm `--once` vào `py main.py --once` để bỏ prompt và chạy một kỳ. Cần repo đã cài, file model kết hợp mặc định trong `models/`, Internet và webhook Discord hợp lệ. Dùng webhook của kênh riêng/test trước; ai có webhook đều có quyền gửi vào kênh đó.

## 5. Đặt API key, webhook và cấu hình ở đâu

Project **không có file cấu hình**. Mọi giá trị được đọc từ **biến môi trường** trong [config.py](src/gold_forecast/config.py). Không bao giờ ghi key hoặc webhook vào code, notebook hay file trong repo, vì ai có chúng cũng dùng được tài khoản AI hoặc gửi tin vào kênh của nhóm.

### Cách 1 · Nhập cho từng phiên PowerShell (khuyên dùng)

Chạy ở thư mục gốc project. Ký tự sẽ bị ẩn khi dán key. Đóng cửa sổ là các giá trị mất, lần sau cần nhập lại.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
$env:GOLD_ENABLE_RSS = "1"
$env:GOLD_ENABLE_LLM = "1"
$env:GOLD_ENABLE_DISCORD = "1"
$env:LLM_PROVIDER = "gemini"
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password
$env:GOLD_DISCORD_TEST_WEBHOOK_URL = [System.Net.NetworkCredential]::new("", (Read-Host "Webhook kênh test" -AsSecureString)).Password
```

### Cách 2 · Lưu cho tài khoản Windows của bạn

Chỉ dùng trên máy cá nhân. Giá trị được lưu dạng chữ thường trong biến môi trường của tài khoản Windows và có hiệu lực ở các cửa sổ PowerShell mở **sau** lệnh này.

```powershell
[Environment]::SetEnvironmentVariable("GEMINI_API_KEY", [System.Net.NetworkCredential]::new("", (Read-Host "Gemini API key" -AsSecureString)).Password, "User")
```

Để xóa, chạy `[Environment]::SetEnvironmentVariable("GEMINI_API_KEY", $null, "User")`. Làm tương tự với `GOLD_DISCORD_TEST_WEBHOOK_URL`.

### Bảng biến môi trường

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `GOLD_ENABLE_RSS` | `0` | Bật đọc RSS Fed, BLS và Hội đồng EU |
| `GOLD_ENABLE_LLM` | `0` | Bật phân loại và tóm tắt tin bằng mô hình ngôn ngữ. Cần key của nhà cung cấp |
| `GOLD_ENABLE_DISCORD` | `0` | Bật gửi Discord. Cần webhook của kênh được chọn |
| `LLM_PROVIDER` | `groq` | `groq`, `gemini` hoặc `openai`. Khi dùng Gemini, đặt thành `gemini` |
| `LLM_MODEL` | Theo provider | Mã model thuộc provider đã chọn; mặc định Gemini là `gemini-helium`, Groq là `openai/gpt-oss-20b`, OpenAI là `gpt-6.1-terra` |
| `GROQ_API_KEY` | trống | Khóa Groq. Bắt buộc khi `GOLD_ENABLE_LLM=1` và dùng Groq |
| `OPENAI_API_KEY` | trống | Chỉ dùng khi `LLM_PROVIDER=openai` |
| `GEMINI_API_KEY` | trống | Chỉ dùng khi `LLM_PROVIDER=gemini` |
| `GOLD_DISCORD_TEST_WEBHOOK_URL` | trống | Webhook kênh test |
| `GOLD_DISCORD_WEBHOOK_URL` | trống | Webhook kênh chung |
| `GOLD_DISCORD_REVIEW_WEBHOOK_URL` | trống | Webhook kênh nội bộ |
| `GOLD_DB_PATH` | `%LOCALAPPDATA%\gold_market_forecast\...` | Đường dẫn SQLite. Tham số `--db` của từng lệnh ghi đè giá trị này |
| `GOLD_SYMBOL` | `PAXGUSDT` | Mã thị trường Binance |
| `GOLD_TIMEZONE` | `Asia/Ho_Chi_Minh` | Múi giờ hiển thị trong tin. Dữ liệu luôn lưu theo UTC |
| `GOLD_PRICE_POLL_DELAY_SECONDS`, `GOLD_PRICE_RETRY_DELAY_SECONDS` | `60`, `180` | Số giây sau mỗi mốc 5 phút để lấy giá và thử lại. Phải tăng dần và nhỏ hơn 300 |
| `GOLD_NEWS_POLL_SECONDS` | `300` | Chu kỳ đọc tin và kiểm tra bản tin mỗi giờ |
| `GOLD_NEWS_FRESHNESS_SECONDS` | `900` | Tuổi tối đa của lần đọc nguồn tin thành công để dự báo được tạo |
| `GOLD_REVIEW_TIME` | `00:20` | Giờ lập báo cáo ngày theo giờ địa phương (giai đoạn 5) |
| `GOLD_HTTP_TIMEOUT_SECONDS` | `15` | Thời gian chờ tối đa cho mỗi yêu cầu HTTP |

## 6. Các lệnh thường dùng

Chạy từ thư mục gốc, sau khi đặt `$env:PYTHONPATH` như ở mục 5. Mọi lệnh có dạng `& .\.venv\Scripts\python.exe -m gold_forecast.main <lệnh>`. Thêm `--help` sau tên lệnh để xem đủ tham số.

| Lệnh | Việc làm | Cần gì |
| --- | --- | --- |
| `replay` | Đối chiếu dự báo mẫu với giá thực tế | Không cần key |
| `replay --simulate` | Phát lại một giờ dự báo với đồng hồ mô phỏng | Không cần key |
| `collect-news` | Đọc RSS một lần và lưu vào SQLite | `GOLD_ENABLE_RSS=1` |
| `collect-news --classify` | Đọc RSS rồi phân loại tin bằng provider đã chọn | Thêm `GOLD_ENABLE_LLM=1`, `LLM_PROVIDER` và API key tương ứng |
| `digest` | Tạo và in bản tin của một giờ từ SQLite | Tin đã được phân loại |
| `live --channel local` | Chạy dự báo theo lịch, in tin ra màn hình | `--model` |
| `live --channel test` | Chạy theo lịch và gửi vào kênh test | RSS, LLM, Discord và webhook test |
| `live --channel common` | Gửi cho khách hàng | Mô hình đã được duyệt bằng `approve-model` |
| `customer` | Nhập secret ẩn rồi gửi tới webhook khách hàng | Provider key, webhook và file model kết hợp |
| `train` | Huấn luyện và so sánh mô hình | Dữ liệu trong `data/processed/` |
| `approve-model` | Duyệt mô hình kết hợp cho kênh chung | Báo cáo huấn luyện có độ phủ live đã xác minh |
| `download-prices` | Tải lại một năm giá từ Binance Vision | Ghi đè `data/processed/paxgusdt_5m_1y.csv` |

### Kiểm thử và phát lại mẫu

```powershell
.\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\python.exe -m gold_forecast.main replay --simulate --db :memory:
```

Lệnh phát lại in 12 dự báo mẫu và dòng `new_messages=12 scored=12 pending=0`.

### Thu thập tin và xem bản tin

```powershell
$db = Join-Path $env:TEMP "gold-news.sqlite3"
& .\.venv\Scripts\python.exe -m gold_forecast.main collect-news --classify --limit 30 --db $db
& .\.venv\Scripts\python.exe -m gold_forecast.main digest --db $db --summarize
```

- Chạy lại `collect-news --classify` cách nhau khoảng một phút cho đến khi `classified=0` để phân loại hết bài.
- `digest` lấy giờ hiện tại làm mốc chốt và chỉ dùng tin đăng trong 24 giờ trước đó. Bản tin rỗng (`digest=empty`) nghĩa là chưa có tin liên quan mới, không phải lỗi.
- Bỏ `--summarize` để dùng tóm tắt đã phân loại thay vì gọi provider LLM thêm một lần.

### Chạy live trên kênh test

```powershell
$db = Join-Path $env:LOCALAPPDATA "gold_market_forecast\live-test.sqlite3"
& .\.venv\Scripts\python.exe -m gold_forecast.main collect-news --classify --limit 30 --db $db
& .\.venv\Scripts\python.exe -m gold_forecast.main live --channel test --model models/lightgbm-combined-market-news-v1-bf07d2b844f5.pkl
```

- Lệnh thứ hai phân loại sẵn tin vào đúng SQLite của kênh test, vì vòng live chỉ phân loại 10 bài mỗi chu kỳ.
- Dự báo được gửi mỗi 5 phút, nhãn `Test ·`. Nhấn **Ctrl+C** để dừng.
- Bản tin của một giờ chỉ dùng bài đã nhận và phân loại **trước đầu giờ**, và chỉ được tạo trong khoảng 15 phút đầu giờ. Hãy bật runner trước đầu giờ ít nhất vài phút, ví dụ 10:45, và giữ đến khoảng 11:15.
- Log có `digest=created articles=N` rồi `delivery=['sent']` là bản tin đã lên kênh.

### Huấn luyện và duyệt mô hình

```powershell
& .\.venv\Scripts\python.exe -m gold_forecast.main train --events data/processed/news_events.csv --coverage data/processed/news_coverage.json
```

Kết quả nằm trong `models/` và được giải thích ở [models/README.md](models/README.md). Báo cáo hiện tại ở trạng thái `research-only`, nên `approve-model` sẽ từ chối và kênh chung chưa chạy được. Đây là chủ ý, để nhóm chỉ gửi khách hàng sau khi đánh giá mô hình trên dữ liệu live.

## 7. Dữ liệu được lưu ở đâu

SQLite nằm ngoài thư mục OneDrive để tránh xung đột đồng bộ.

| Lệnh | File mặc định |
| --- | --- |
| `live --channel local/test/common` | `%LOCALAPPDATA%\gold_market_forecast\live-local.sqlite3`, `live-test.sqlite3`, `live-common.sqlite3` |
| `replay --simulate` | `%LOCALAPPDATA%\gold_market_forecast\phase3-replay.sqlite3` |
| `collect-news`, `digest` | `%LOCALAPPDATA%\gold_market_forecast\live.sqlite3` nếu không có `--db` |

Xem nhanh nội dung bằng SQLite có sẵn của Python.

```powershell
& .\.venv\Scripts\python.exe -m sqlite3 $db "SELECT kind, content_id, status, message_id FROM outbox ORDER BY id DESC LIMIT 10"
& .\.venv\Scripts\python.exe -m sqlite3 $db "SELECT source_id, relevant, substr(published_at,1,16), substr(title,1,60) FROM news_items WHERE processed_at IS NOT NULL ORDER BY published_at DESC"
```

## 8. Muốn đổi hành vi thì sửa ở đâu

| Muốn đổi | File | Chỗ cần sửa |
| --- | --- | --- |
| Model AI hoặc nhà cung cấp | Biến môi trường | `LLM_MODEL`, `LLM_PROVIDER`. Giá trị mặc định ở `LLM_PROVIDERS` trong `config.py` |
| Tin nào được coi là liên quan đến vàng | `agents/news_agent.py` | `_INSTRUCTIONS`. Đổi luôn `_PROMPT_VERSION`, ví dụ `gold-news-v2` |
| Cách AI viết từng ý của bản tin | `agents/news_agent.py` | `_DIGEST_INSTRUCTIONS` |
| Khoảng thời gian lấy tin, số ý tối đa, ngưỡng cập nhật đáng kể | `agents/news_agent.py` | `DIGEST_LOOKBACK` (1 ngày), `DIGEST_LIMIT` (8), `SIGNIFICANT_CHANGE` (0,9) |
| Trình bày bản tin | `delivery/publisher.py` | `format_digest`, `_DIGEST_SUMMARY_CHARS` (220 ký tự) |
| Trình bày tin dự báo | `delivery/publisher.py` | `format_forecast` |
| Nguồn RSS | `data/news_sources.py` | `DEFAULT_SOURCES` |
| Thời gian cho phép tạo bản tin sau đầu giờ | `live.py` | `DIGEST_GRACE` (15 phút) |
| Lịch lấy giá, đọc tin, múi giờ | Biến môi trường | Xem bảng ở mục 5 |
| Mô hình dự báo | Lệnh `train` | File `.pkl` mới trong `models/`, truyền bằng `--model` |

Kiểm thử trong `tests/` kiểm tra đúng từng dòng của tin dự báo và bản tin. Sau khi đổi cách trình bày, sửa các dòng mong đợi trong kiểm thử tương ứng rồi chạy lại `pytest`.

## 9. Lỗi thường gặp

| Thông báo | Nguyên nhân và cách xử lý |
| --- | --- |
| `'.\.venv\Scripts\python.exe' is not recognized` | Chưa tạo môi trường ảo. Làm lại mục 3 |
| `'uv' is not recognized` | Chưa cài `uv` hoặc cửa sổ chưa có PATH mới. Xem mục 3 |
| `ModuleNotFoundError: No module named 'gold_forecast'` | Chưa đặt `$env:PYTHONPATH = (Resolve-Path .\src).Path` |
| `GROQ_API_KEY is required when its integration is enabled` | Đã bật `GOLD_ENABLE_LLM=1` nhưng chưa nhập key |
| `set GOLD_ENABLE_RSS=1 to collect news` | Chưa bật đọc RSS |
| `LLMRateLimited` | Chạm giới hạn gói miễn phí của Groq. Đợi khoảng một phút rồi chạy lại |
| Mọi bài đều báo `LLMError` hoặc `LLMInvalidResponse` | Sai `LLM_MODEL`, model không hỗ trợ Structured Outputs hoặc key không hợp lệ |
| `DigestResult(status='empty')` hoặc `digest=empty` | Không có tin liên quan đăng trong 24 giờ trước mốc chốt. Phân loại thêm tin hoặc chờ tin mới |
| `status='duplicate'` | Giờ đó đã có bản tin. Hệ thống chặn gửi trùng |
| `expected a Discord https://discord.com/api/webhooks/ URL` | Webhook sai dạng. Sao chép lại URL từ Discord |
| `enable Discord and configure the selected channel webhook` | Thiếu `GOLD_ENABLE_DISCORD=1` hoặc webhook của kênh được chọn |
| `Discord forecasts require RSS and news classification` | Kênh test và kênh chung cần `GOLD_ENABLE_RSS=1` và `GOLD_ENABLE_LLM=1` |
| `select a locally trained combined model with --model` | Thiếu tham số `--model` khi chạy `live` |
| `the common channel requires a model approved by the team` | Kênh chung cần mô hình đã duyệt. Xem mục 6 |
| `another live runner is using this database` | Đang có một tiến trình `live` khác dùng cùng SQLite. Dừng tiến trình đó trước |
| Log báo `waiting_news` | Một nhóm nguồn tin chưa đọc thành công hoặc còn bài chưa phân loại. Chờ vòng đọc tin kế tiếp |
| Mục gửi ở trạng thái `uncertain` | Không chắc Discord đã nhận tin. Đối chiếu kênh với bảng `outbox` trước khi gửi lại |

## 10. Bảo mật và git

- Không commit API key, webhook, file `.sqlite3`, thư mục `.venv` hay `__pycache__`. Chạy `git status` và đọc kỹ danh sách trước mỗi lần commit.
- Không dán key hay webhook vào chat nhóm công khai. Gửi riêng cho người cần dùng.
- Nếu lỡ để lộ, xóa key trong [console.groq.com](https://console.groq.com) hoặc xóa webhook trong Discord rồi tạo cái mới.
- Sau buổi thử, đóng cửa sổ PowerShell để xóa các biến môi trường của phiên.
