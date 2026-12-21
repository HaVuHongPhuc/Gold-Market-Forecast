# Kiểm thử dự án

## Giai đoạn 3 đã xác minh

- **SC-001.** Phát lại một giờ cho 12 tin trước giờ đích, chấm đủ 12 kết quả theo đúng giá đích. Phát lại trên cùng SQLite sinh thêm 0 tin. Có ca giá trùng, thiếu, đến sau giờ đích và khung lớn chưa đủ. [Kiểm thử phát lại](test_forecast_replay.py)
- **SC-006.** Dự báo đầu dùng ECO-001 và POL-001. POL-002 xuất hiện từ mốc sau khi bài được xử lý. Nguồn đang chạy và không có tin mới vẫn cho dự báo. Nguồn gián đoạn giữ kỳ chờ và kỳ hết hạn bị bỏ. Các mô hình được so trên cùng 41.932 mốc. [Bảng so sánh](../models/README.md)
- **Discord HTTP giả lập.** Thành công lưu ID, HTTP 429 thử lại đúng delay nếu còn hạn, mục hết hạn bị chặn. Timeout, HTTP 503, phản hồi thiếu ID và dừng giữa lúc gửi giữ trạng thái `uncertain` để đối soát. [Kiểm thử Discord](test_discord_delivery.py)
- **REST Binance.** Yêu cầu chỉ đọc ngày 29/11/2026 trả 399 kỳ đã đóng trong một lần đọc, độ trễ đo được 0,549 giây. Kiểm thử giả lập xác nhận loại kỳ đóng trong lúc chờ phản hồi và lưu giờ nhận UTC.
- **Nguồn tin.** Đã sửa URL Hội đồng EU sang endpoint RSS trong liên kết đăng ký chính thức. Đọc thử được 15 bài Fed, 12 bài BLS CPI, 12 bài BLS việc làm và 20 bài Hội đồng EU. Parser không bỏ dòng nào trong lần đọc. [RSS Hội đồng EU](https://www.consilium.europa.eu/en/about-site/rss/#available-feeds)

Toàn bộ 31 ca pytest đạt. Có thể chạy lại qua [notebook](../notebooks/phase3_replay.ipynb).

## Giai đoạn 3 còn chờ · T026 và SC-002

Người dùng đã gửi một dự báo mô phỏng vào Discord từ notebook. Đầu ra đã lưu của ô gửi xác nhận Discord trả ID tin nhắn. Còn chờ thử luồng live và đo khả năng đọc theo SC-002. Các lần kiểm tra nguồn giá và RSS dùng truy cập công khai. [Đầu ra notebook](../notebooks/phase3_replay.ipynb) · [Hướng dẫn luồng live](../README.md#chạy-luồng-live-trên-kênh-test)

Có thể dùng tin mẫu đã gửi cho buổi đo SC-002. Luồng live dùng các bước dưới đây để kiểm tra lịch gửi, mã tin nhắn và SQLite.

1. Chạy dự báo bằng kênh Discord test của nhóm. Ghi mốc gốc, mốc đích, giờ gửi, phiên bản mô hình, ID Discord và số bản ghi `sent`, `expired`, `uncertain`.
2. Khởi động lại runner với cùng SQLite ở kỳ vừa gửi. So ID trong kênh với hàng trong bảng `outbox` để kiểm tra gửi trùng. Với mục `uncertain`, đối soát lịch sử kênh trước khi xử lý. Các trường hợp lỗi cưỡng bức dùng ca HTTP giả lập ở trên.
3. Cho ít nhất 5 người xem một tin mẫu. Mỗi người ghi thị trường, giờ đích và xác suất tăng trong 30 giây. SC-002 đạt khi ít nhất 4 người điền đúng cả ba. Ghi số người tham gia, số đạt, thời gian đo và vấn đề đọc được phát hiện trong mục này.
4. Nhóm duyệt khả năng sử dụng nguồn, đánh giá mô hình trên dữ liệu có độ phủ live phù hợp và kiểm tra quyền sử dụng dữ liệu trước khi kích hoạt kênh khách hàng.

## Giai đoạn 4 đã xác minh · SC-003

Các ca trong [test_news_digest.py](test_news_digest.py) dùng RSS mẫu, agent giả lập và bộ gửi giả lập.

- **Giờ có tin phù hợp.** Bản tin 10:00 UTC có đúng 2 ý, mỗi ý có giờ đăng theo `Asia/Ho_Chi_Minh` và link bài gốc. Bài không liên quan bị loại. Tạo lại cùng giờ không sinh thêm bản tin hay mục gửi.
- **Giờ trống.** Không sinh bản tin, không gọi agent tóm tắt, kênh giữ bản tin gần nhất.
- **Bài trùng.** Bản sao cùng link (khác dấu `/` cuối) và bản ở nguồn khác cùng tiêu đề chỉ xuất hiện một lần.
- **Bài đến muộn.** Bài đăng trước 10:00 nhưng nhận lúc 10:05 nằm trong bản tin 11:00. SQLite từ chối lưu bài nhận sau mốc chốt.
- **Bản cập nhật.** Bài đổi tiêu đề xuất hiện lại với nhãn `Cập nhật`. Bài chỉ sửa một ký tự không xuất hiện lại.
- **Phản hồi agent.** ID lạ và ID lặp bị bỏ qua. Bài agent bỏ sót và trường hợp agent timeout dùng tóm tắt đã phân loại.
- **Lịch mỗi giờ.** Vòng tin tạo bản tin một lần gần đầu giờ và bỏ qua khi đã quá hạn. Lệnh `digest` in bản tin từ SQLite.

Toàn bộ 40 ca pytest đạt. Còn chờ gửi thử bản tin vào kênh Discord test.

## Các giai đoạn tiếp theo

- Kiểm tra mô hình huấn luyện lại được so với phiên bản đang dùng trên cùng giai đoạn kiểm tra.

## Giai đoạn 7 · Tin thật và nghiệm thu sản phẩm

### Đã triển khai, cần kiểm tra tự động

- Chuẩn hóa link bài để bỏ tracking, host `www` và khác biệt query order; bài cùng link/tiêu đề được gộp, bản sửa nội dung cùng ID được xét theo phiên bản.
- Khi LLM phân loại lỗi, bài giữ trạng thái pending và có cờ `review_required`; bản tin dùng tóm tắt đã lưu nếu bước viết bản tin lỗi. Python vẫn lấy URL/giờ từ kho bài.
- RSS fake fixtures tiếp tục dùng `example.invalid` ở kiểm thử offline. Không dùng mock data trên trang demo.
- Bản tin hiển thị giờ chốt, nhóm, nhà phát hành, giờ đăng, URL nguồn và trạng thái feed. Tin sau cutoff chờ lượt sau; giờ rỗng không tạo bài.
- SQLite lưu thời điểm tạo mục chờ gửi và thời điểm Discord xác nhận (`sent_at`) để có thể tính độ trễ sau khi gửi thật.
- `news_freshness()` phân biệt `active_no_new_items`, `active_with_items`, `stale` và `error`; thống kê chỉ dùng timestamp `observed`, không đưa archive mô phỏng vào độ trễ thật.
- Thêm API GET chỉ đọc, giới hạn phân trang 1–100, dashboard responsive ba màn hình và lệnh `serve-api` chỉ bind localhost.

### Chưa có bằng chứng live hoặc người dùng

Suite offline sau các thay đổi này: **60 passed ngày 20/12/2026**. `git diff --check` không báo lỗi whitespace; notebook phase5 JSON và các code cell compile hợp lệ. Không có RSS thật hoặc Discord được gọi trong suite.

**Chẩn đoán LLM an toàn.** Khi classification lỗi, đầu ra giữ loại lỗi và chỉ bổ sung mã HTTP nếu client có mã; không in response body hay API key. Ngày 21/12/2026 người dùng báo RSS poll `ok` nhưng 10/10 classification lỗi; lượt thử một bài xác nhận `LLMError (HTTP 403)`. Sau đó người dùng làm rõ đã nhập Gemini key vào `GROQ_API_KEY`, nên request được gửi nhầm sang Groq. Cấu hình mới hỗ trợ `LLM_PROVIDER=gemini` cùng `GEMINI_API_KEY`. Người dùng thử Gemini với timeout mặc định 15 giây và nhận `LLMTimeout`; sau khi tăng `GOLD_HTTP_TIMEOUT_SECONDS=60`, một bài phân loại thành công (`classified=1 failed=0`). Giữ timeout 60 giây khi gọi Gemini; chưa chạy lại test suite.

Người dùng chạy tiếp `collect-news --classify --limit 3` trên DB demo; kết quả `classified=3 failed=0`, tổng bốn bài được phân loại Gemini. Ảnh dashboard sau đó cho thấy trạng thái bốn nguồn có bài mới nhưng danh sách tin liên quan vẫn trống. Endpoint `/api/news` lọc `relevant=1`; các bài khác không được liệt kê nếu bị phân loại không liên quan. `collect-news` không gửi Discord.

Người dùng kiểm tra bảng SQLite trong notebook: cả bốn bài EU Council mới phân loại đều có `relevant=0`, `summary=''`; các tiêu đề là quy định kích thước xe tải, lao động, quyền đánh bắt 2027 và tuyên bố G20. Đây xác nhận bộ lọc relevance làm danh sách rỗng; không phải lỗi thu thập RSS hay API dashboard.

**T064–T065 · Kiểm thử định dạng Discord.** Lượt pytest đầu có 3 lỗi `NameError: NewsContext is not defined`, 20 test khác qua. Đã thêm import vào `tests/test_discord_delivery.py`; chạy lại `tests\test_discord_delivery.py tests\test_news_digest.py`: **23 passed trong 2.17 giây**. Đây là kiểm thử format offline, không gửi Discord thật. T066 live test còn chờ webhook test được nhóm cho phép.

- **T049 · RSS live, người dùng chạy 21/12/2026.** Trong cửa sổ khoảng 07:11:19–07:11:22 UTC, `fed_monetary`, `bls_cpi`, `bls_employment`, `eu_council` đều trả HTTP 200 ở lần thử đầu; lần lượt 15, 12, 12, 20 mục feed; 0 mục bị parser bỏ qua; tổng 59 bài mới trong SQLite `:memory:`; không gửi Discord. Log notebook có published/received/link cho các bài mẫu. Mẫu hiển thị gồm bài Fed/BLS từ các tháng trước và Council ngày 18/12; HTTP 200 không chứng minh feed chỉ chứa tin mới. Đây là một lần đọc RSS, không phải cửa sổ prospective liên tục. Do notebook dùng SQLite bộ nhớ, dữ liệu không nằm trong database mà dashboard đang đọc.
- **Dashboard smoke run, người dùng xác nhận 21/12/2026.** Mở được `127.0.0.1:8765`; Tổng quan hiển thị một forecast mẫu 52% đang chờ, Lịch sử có 12 kết quả đã chấm và 1 chờ. Màn Bối cảnh & nguồn rỗng/“Chưa có lần kiểm tra” vì database demo không chứa RSS check (notebook phase5 dùng SQLite bộ nhớ). Đây là dữ liệu replay mẫu, xác nhận giao diện/API đọc DB; không dùng làm bằng chứng T063 cho ảnh dữ liệu thật.
- T050–T051: cần archive demo khớp bài gốc và một cửa sổ prospective liên tục; không tạo giờ nhận/giờ xử lý giả.
- T052: chạy riêng `train --news-timing simulated` và `train --news-timing observed`; nhánh observed sẽ dừng nếu chưa có dữ liệu observed. Chưa có prospective verified để báo kết quả.
- T056: cần webhook của kênh test được nhóm cho phép để chạy thu thập → phân loại → digest → Discord và ghi message ID, latency. Không dùng kênh khách hàng.
- T057: cần ít nhất 5 người thử và ghi kết quả SC-002. Chưa có dữ liệu người tham gia.
- T063: dùng checklist dưới đây sau khi có dữ liệu thật và ảnh giao diện thật; chưa chụp ảnh vì database/API hiện chưa có verified demo news.

### Checklist nghiệm thu T063

- [ ] API và dashboard hiển thị bản ghi mới nhất đã lưu; dự báo là xác suất, có mốc UTC/giờ Việt Nam và nhãn chờ/đã chấm.
- [ ] Mỗi link tin mở đúng bài gốc; nhà phát hành, nhóm, giờ đăng, giờ nhận và cutoff khớp SQLite.
- [ ] Không có mock URL hoặc dữ liệu fixture trong demo/ảnh.
- [ ] Feed không có tin mới được phân biệt với stale/lỗi; số liệu độ trễ ghi rõ chỉ dùng timestamp observed.
- [ ] Bài đăng lại không tạo tin/bản tin lặp; bài cập nhật chỉ phát lại khi thay đổi đáng kể.
- [ ] Kiểm tra lỗi RSS, LLM, HTTP 429/timeout và Discord; trường hợp send uncertain được đối soát bằng message ID/lịch sử kênh.
- [ ] Dashboard đọc được trên màn hình hẹp và màn hình desktop, không chứa bí mật.
- [ ] Nhóm duyệt nguồn, quyền trích dẫn, mô hình và kênh trước khi bật kênh chung.
- [ ] Chụp 1–5 ảnh từ dữ liệu thật đã kiểm chứng và lưu tại `data/demo/` hoặc hồ sơ dự thi.

### T066 · Live Discord forecast · 2026-12-21

Người dùng chạy `py main.py` với provider Gemini và webhook khách hàng. Log cho thấy một forecast `created` và `delivery=['sent']`; cả bốn RSS trả HTTP 200 với `inserted=0`. Đây xác nhận một tin dự báo đã được gửi, còn message ID chưa được ghi nhận. Lượt này báo `news cycle is still in progress`, vì vậy chưa xác nhận phân loại xong hoặc bản tin giờ được gửi. Lượt chạy trước từng báo `waiting_news` và `UnicodeEncodeError`; chi tiết lỗi đã được bật để chẩn đoán. Chưa có bài tin mới ở lần chạy này.

## Checklist dashboard Streamlit

Chạy ba cửa sổ theo [README](../README.md#chạy-database-api-và-streamlit) và chờ cửa sổ 1 có `forecasts=['created']`. Nếu log lặp lại `waiting_news`, bật LLM theo README. Kiểm tra tự động bằng `.\.venv\Scripts\python.exe -m pytest -q tests/test_dashboard_data.py`.

### Lớp dữ liệu

Chạy ở cửa sổ 3, chưa cần giao diện. Đã đạt ngày 21/12/2026 với RSS và Binance thật.

- [x] **Dự báo đúng.** Hai lệnh cho cùng xác suất và giá gốc. SQLite lưu giờ UTC, `latest_forecast()` trả giờ UTC+7.

  ```powershell
  .\.venv\Scripts\python.exe -m sqlite3 $env:GOLD_DB_PATH "SELECT base_at, prob_up, base_close FROM forecasts ORDER BY base_at DESC LIMIT 1"
  .\.venv\Scripts\python.exe -c "import dashboard_data as d; print(d.latest_forecast())"
  ```

- [x] **Tin có link, timestamp và nhãn.** Bài đăng quá 24 giờ ghi `Bài cũ`.

  ```powershell
  .\.venv\Scripts\python.exe -c "import dashboard_data as d; print(d.news()[['age_label','published_at','received_at','url']].head(10).to_string())"
  ```

- [x] **Log Binance có trạng thái.**

  ```powershell
  .\.venv\Scripts\python.exe -c "import dashboard_data as d; print(d.market_checks()[['base_at','status','candle_age_seconds','request_latency_seconds','error']].to_string())"
  ```

- [x] **API tắt.** Nhấn Ctrl+C ở cửa sổ 2 rồi chạy lại một lệnh trên: kết quả là `ApiOffline` kèm địa chỉ API.

### Giao diện, sau khi ghép

- [ ] **Dự báo hiện đúng.** Xác suất, giá gốc và mốc gốc trên trang khớp `latest_forecast()`.
- [ ] **Dự báo quá hạn.** Dừng `live`, chờ qua mốc đích rồi tải lại: trang không trình bày số cũ như dự báo hiện tại.
- [ ] **Tin có link và timestamp.** Mở ba bài: link tới đúng bài gốc, có giờ đăng và giờ nhận.
- [ ] **Bài cũ có nhãn.** Nhãn trên trang khớp `age_label`.
- [ ] **Log Binance hiện trạng thái.** Có dòng cho kỳ vừa chạy, kèm trạng thái và tuổi nến.
- [ ] **API tắt.** Trang báo lỗi, không văng traceback và không hiện số cũ. Bật lại API rồi tải lại thì dữ liệu trở lại.
- [ ] **Database rỗng.** Chạy API với `--db "$env:TEMP\gold-empty.sqlite3"`: từng phần nói chưa có dữ liệu.
- [ ] **Không tính lại.** `app.py` không gọi `predict_proba`, `load_model` hay bộ phân loại tin.
