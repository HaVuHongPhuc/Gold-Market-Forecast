# Dữ liệu dự án

<!-- T042: phần danh mục nguồn RSS live được phép được bổ sung trong task này. -->
## Danh mục nguồn tin live được phép

Danh mục dưới đây là bộ feed khởi đầu của đồ án. `news_sources.py` lưu nhà phát hành, nhóm, phạm vi, tên miền bài gốc, cách ghi nguồn và trang điều khoản. `url` trong code là URL feed; link của mỗi bài được đọc từ chính feed và lưu riêng. Tần suất chung lấy từ `GOLD_NEWS_POLL_SECONDS`, mặc định **300 giây (5 phút)** cho mỗi nguồn.

| ID trong code | Nhóm | Feed RSS | Domain bài gốc | Nhà phát hành và phạm vi | Attribution hiển thị | Chu kỳ danh mục | Điều khoản/tài liệu chính thức |
|---|---|---|---|---|---|---|---|
| `fed_monetary` | Kinh tế | [press_monetary.xml](https://www.federalreserve.gov/feeds/press_monetary.xml) | `www.federalreserve.gov` | Federal Reserve Board; thông cáo chính sách tiền tệ | `Federal Reserve Board` | 300 giây | [Disclaimer và copyright](https://www.federalreserve.gov/disclaimer.htm). Nội dung Board thường thuộc public domain và yêu cầu dẫn nguồn; hình ảnh, logo hoặc nội dung bên thứ ba có thể có quyền riêng. |
| `bls_cpi` | Kinh tế | [cpi.rss](https://www.bls.gov/feed/cpi.rss) | `www.bls.gov` | U.S. Bureau of Labor Statistics; thông cáo CPI | `U.S. Bureau of Labor Statistics` | 300 giây | [Copyright information](https://www.bls.gov/opub/copyright-information.htm). BLS cho phép dùng nội dung public domain và đề nghị dẫn nguồn; ảnh/minh họa có bản quyền được loại trừ. |
| `bls_employment` | Kinh tế | [empsit.rss](https://www.bls.gov/feed/empsit.rss) | `www.bls.gov` | U.S. Bureau of Labor Statistics; Employment Situation | `U.S. Bureau of Labor Statistics` | 300 giây | [Copyright information](https://www.bls.gov/opub/copyright-information.htm). Cùng quy tắc attribution BLS ở trên. |
| `eu_council` | Chính trị | [pressreleases.ashx](https://www.consilium.europa.eu/en/rss/pressreleases.ashx) | `www.consilium.europa.eu` | Council of the European Union; feed thông cáo chung, agent lọc tin chính trị/đối ngoại liên quan | `Council of the European Union / European Union` | 300 giây | [Copyright notice](https://www.consilium.europa.eu/about-site/copyright/). Ghi nguồn, không bóp méo ý nghĩa và nêu rõ thay đổi; nội dung bên thứ ba có thể cần quyền riêng. |

**Giới hạn truy cập và cách dùng.** Chu kỳ 300 giây trong danh mục là giá trị mặc định chung hiện tại. Khi chạy live, `GOLD_NEWS_POLL_SECONDS` cấu hình chu kỳ thực tế cho tất cả feed. Các trang RSS chính thức được rà soát không nêu một quota polling bằng số cụ thể. Ứng dụng gửi một GET tới mỗi feed trong mỗi chu kỳ và lưu trạng thái đọc; chính sách retry, giới hạn body và khả năng backfill được mô tả bên dưới. RSS thường cung cấp tiêu đề, vài dòng đầu hoặc trích đoạn và link để mở toàn bài, nên hệ thống chỉ được tóm tắt nội dung thực tế có trong feed, trừ khi sau này nhóm xác minh quyền lấy toàn văn. Chỉ dùng ảnh/logo hoặc nội dung bên thứ ba sau khi kiểm tra quyền tương ứng.

<!-- T043: ghi nhận quy tắc parser feed và URL được bổ sung. -->
Parser theo chuyển hướng của URL feed, dùng URL cuối cùng để xử lý link tương đối, chuẩn hóa scheme/domain, bỏ fragment và chỉ chấp nhận HTTP(S) link thuộc domain đã khai báo cho nguồn. Thời gian đăng và nhận được chuẩn hóa UTC; tiêu đề/mô tả được giải mã entity và bỏ HTML. Excerpt trống vẫn được lưu trống nếu feed không cung cấp mô tả. Parser không tải trang bài, nên dữ liệu lưu là excerpt từ feed chứ không phải toàn văn; link bài có thể tự chuyển hướng khi người dùng mở.

<!-- T044: ghi nhận giới hạn retry, body và khả năng khôi phục RSS. -->
Vòng đọc tin thử tối đa 3 lần cho timeout/lỗi kết nối và HTTP 408, 425, 429, 500, 502, 503 hoặc 504; backoff mặc định là 1 rồi 2 giây. Với `Retry-After`, hệ thống chỉ thử lại nếu có thể chờ đúng thời gian đó trong tối đa 10 giây; nếu máy chủ yêu cầu lâu hơn, nguồn được ghi lỗi và lần đọc sau theo lịch sẽ thử lại. Mỗi lần thử dùng timeout `GOLD_HTTP_TIMEOUT_SECONDS` (mặc định 15 giây). Body được đọc theo luồng và chặn ở 2 MB, kể cả khi `Content-Length` thiếu hoặc khai sai. Nếu một feed lỗi, vòng đọc tiếp tục sang nguồn khác; vòng lấy giá chạy độc lập.

Các RSS được khai báo `current_feed_window_only`: mỗi lần đọc nhận lại mọi bài còn nằm trong cửa sổ hiện tại của feed, SQLite bỏ bản ghi trùng. Đây không phải API lưu trữ và không bảo đảm khôi phục bài đã rời khỏi feed trong thời gian hệ thống ngắt. Log live in `backfill=current_feed_window_only` để người vận hành thấy giới hạn này.

<!-- T045: mô tả dấu vết thu thập và nguồn gốc thời gian trong SQLite. -->
Mỗi dòng `news_source_checks` lưu `checked_at` UTC, trạng thái, HTTP `status_code` nếu có, `item_count` là số mục parser đọc hợp lệ, `inserted_count` là số bản ghi mới thật sự lưu, `skipped_count`, lỗi đã làm sạch và `timing`. `latest_news_checks()` trả thêm `last_success_at` của lần đọc thành công gần nhất. Mỗi `news_items` giữ URL đã chuẩn hóa, `version`, `published_at`, `received_at`, `processed_at` và provenance `timing`. Dữ liệu live dùng `observed`; replay/archive giữ `simulated` hoặc `fixture`. Bản ghi DB cũ không xác định được giữ `legacy_unknown`, không được xem là giờ quan sát thật.

Danh mục được đối chiếu với hướng dẫn RSS của [Federal Reserve](https://www.federalreserve.gov/feeds/feeds.htm), [BLS](https://www.bls.gov/feed/) và [Council RSS](https://www.consilium.europa.eu/about-site/rss/) ngày 16/12/2026. Danh sách này xác định nguồn ban đầu, không bảo đảm các feed có đủ mọi tin kinh tế hoặc chính trị.

## Bộ dữ liệu mẫu

Ba CSV trong `sample/` là dữ liệu **mô phỏng**, dùng để phát lại và đối chiếu. Tất cả thời điểm dùng ISO 8601 UTC với hậu tố `Z`. Mã cặp trong dữ liệu là `PAXGUSDT`.

| File | Nội dung |
| --- | --- |
| [candles.csv](sample/candles.csv) | 304 bản ghi giá 5 phút. Có 288 kỳ khởi động, 12 kỳ demo, 3 kỳ bổ sung giá đích và 1 kỳ riêng để thử thiếu giá đích. Các trường gồm `symbol`, `opened_at`, `closed_at`, `observed_at`, `open`, `high`, `low`, `close`, `volume` và `source`. |
| [predictions.csv](sample/predictions.csv) | 12 dự báo demo và 1 ca chờ. `base_at` là giờ đóng kỳ gốc, `target_at` là giờ đóng kỳ đích và `generated_at` là lúc phát dự báo mô phỏng. `prob_up` và các mã phiên bản là giá trị mẫu để kiểm thử. |
| [news_events.csv](sample/news_events.csv) | 4 sự kiện mô phỏng, gồm 2 sự kiện kinh tế và 2 sự kiện chính trị. Mỗi sự kiện có ID, nhóm, link, giờ công bố (`published_at`), giờ nhận (`received_at`) và giờ xử lý xong (`processed_at`). Các link `example.invalid` là địa chỉ mẫu. |

Cửa sổ tạo dự báo là **10:00 đến 11:00 UTC, không gồm mốc 11:00, ngày 28/11/2026**. Tạo 12 dự báo cho các kỳ đóng từ 10:00 đến 10:55. Dùng các kỳ 11:00, 11:05 và 11:10 để đối chiếu ba dự báo cuối. Kỳ 12:00 chỉ dùng cho ca thiếu giá đích, với giá 12:15 được bỏ có chủ ý.

## Đối chiếu bằng tay

Tra giá đóng cửa đúng `target_at`. Gán `1` khi giá đích cao hơn giá gốc, `0` khi giá đích bằng hoặc thấp hơn. Giá đích thiếu thì giữ trạng thái chờ và để nhãn trống.

| ID dự báo | Giờ gốc UTC | Giờ đích UTC | Giá gốc (USDT) | Giá đích (USDT) | Kết quả | Nhãn |
| --- | --- | --- | ---: | ---: | --- | --- |
| DEMO-001 | 10:00 | 10:15 | 2700 | 2705 | Tăng | 1 |
| DEMO-002 | 10:05 | 10:20 | 2703 | 2699 | Giảm | 0 |
| DEMO-003 | 10:10 | 10:25 | 2701 | 2701 | Bằng giá | 0 |
| DEMO-004 | 10:15 | 10:30 | 2705 | 2710 | Tăng | 1 |
| DEMO-005 | 10:20 | 10:35 | 2699 | 2704 | Tăng | 1 |
| DEMO-006 | 10:25 | 10:40 | 2701 | 2697 | Giảm | 0 |
| DEMO-007 | 10:30 | 10:45 | 2710 | 2712 | Tăng | 1 |
| DEMO-008 | 10:35 | 10:50 | 2704 | 2708 | Tăng | 1 |
| DEMO-009 | 10:40 | 10:55 | 2697 | 2704 | Tăng | 1 |
| DEMO-010 | 10:45 | 11:00 | 2712 | 2706 | Giảm | 0 |
| DEMO-011 | 10:50 | 11:05 | 2708 | 2701 | Giảm | 0 |
| DEMO-012 | 10:55 | 11:10 | 2704 | 2709 | Tăng | 1 |
| DEMO-013 | 12:00 | 12:15 | 2711 | — | Chờ giá đích | — |

Kết quả trong giờ demo gồm **7 tăng, 4 giảm và 1 bằng giá**. Ngoài giờ demo có **1 dự báo chờ**.

Ở thời điểm phát dự báo đầu tiên **10:01 UTC**, `ECO-001` và `POL-001` đã được xử lý xong. `POL-002` đăng lúc 09:58 nhưng xử lý xong lúc 10:05:45, nên chỉ có thể dùng từ bản dự báo phát lúc 10:06. Khi dựng kịch bản phát lại cho một giờ demo, mô phỏng lần đọc thành công cho cả hai nhóm nguồn. Kiểm tra gián đoạn bằng ca riêng để phân biệt với giờ có nguồn hoạt động nhưng ít tin.

## Giá lịch sử Binance Vision

[paxgusdt_5m_1y.csv](processed/paxgusdt_5m_1y.csv) chứa **105.120 kỳ 5 phút** của `PAXGUSDT` trên Binance Spot. Cửa sổ tính theo giờ mở từ **29/11/2025 00:00 UTC** đến trước **29/11/2026 00:00 UTC**, đủ 365 ngày. Ghép 12 ZIP tháng (11/2025–10/2026) và 28 ZIP ngày (01–28/11/2026), cắt mốc nằm ngoài cửa sổ. Kiểm tra được 0 kỳ thiếu, 0 bản ghi trùng và 0 ZIP thiếu. Nguồn mỗi dòng là `binance_vision_spot`. [Binance Public Data](https://github.com/binance/binance-public-data#spot)

Giờ mở và giờ đóng từ microgiây được biểu diễn ISO 8601 UTC, có hậu tố `Z`. Giờ đóng là đầu mốc 5 phút kế tiếp. `observed_at` để trống vì ZIP lịch sử không ghi giờ máy của nhóm nhận giá. Báo cáo huấn luyện mô phỏng lấy giá sau mốc gốc 60 giây. REST live dùng mili giây và ghi giờ quan sát thực. [Binance Spot REST](https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints#klinecandlestick-data)

Binance Vision cấp dữ liệu theo CC BY-NC-SA 4.0. Bản CSV và mô hình tạo từ bộ dữ liệu này phục vụ nghiên cứu đồ án. Điều khoản yêu cầu ghi nguồn và giữ cùng giấy phép khi phân phối lại sản phẩm phái sinh, và giấy phép doanh nghiệp bằng văn bản cho mục đích thương mại. [Binance Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)

Để tải lại đúng cửa sổ từ thư mục gốc trong PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
& .\.venv\Scripts\python.exe -m gold_forecast.main download-prices --end 2026-11-29
```

## Lịch sử kinh tế và chính trị

[news_events.csv](processed/news_events.csv) có 66 sự kiện. [news_coverage.json](processed/news_coverage.json) khai báo cửa sổ theo các danh mục bên dưới, cùng ngày bắt đầu và ngày kết thúc với bộ giá. Mẫu đánh giá đầu tiên cách đầu cửa sổ tối thiểu 24 giờ để đủ khoảng quan sát tin.

| Danh mục | Sự kiện | Mốc công bố |
| --- | ---: | --- |
| Tuyên bố chính sách FOMC của Fed | 8 | 14:00 giờ New York, kiểm tra giờ trong từng thông cáo. |
| Công bố CPI của BLS | 12 | 08:30 giờ New York, ghép ngày trong kho với lịch công bố chính thức. |
| Công bố Employment Situation của BLS | 12 | 08:30 giờ New York, ghép ngày trong kho với lịch công bố chính thức. |
| Thông cáo Hội đồng EU trong dòng thời gian trừng phạt Nga | 34 | Giờ hiển thị trên thông cáo gốc, quy đổi theo múi giờ Brussels. |

Có thể mở từng `source_url` để kiểm tra ngày và giờ. Mỗi dòng có ID ổn định từ URL và phiên bản `archive-metadata-v1` cho metadata đã thu thập. Dòng thời gian Hội đồng EU giới hạn ở danh mục trừng phạt Nga. Giờ trên trang EU được quy đổi theo giờ Brussels. Mốc của bài ngày 25/11/2026 xuất hiện ở cả kho và RSS khớp tại 10:09 UTC. [Lịch FOMC](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) · [Kho CPI](https://www.bls.gov/bls/news-release/cpi.htm) · [Kho Employment Situation](https://www.bls.gov/bls/news-release/empsit.htm) · [Lịch BLS 2025](https://www.bls.gov/schedule/2025/) · [Lịch BLS 2026](https://www.bls.gov/schedule/2026/) · [Dòng thời gian Hội đồng EU](https://www.consilium.europa.eu/en/policies/sanctions-against-russia/timeline-sanctions-against-russia/?taxonomyId=271842c3-2535-4f5a-a049-bcdab2758865&taxonomyId=6b7901c5-1094-4713-add8-3364400eee98&taxonomyId=cdbe8528-3c88-44c0-b6f8-ce3b78dde82d)

Kho lịch sử xác minh được các mốc công bố và danh mục trên. Toàn bộ `received_at = published_at + 1 phút` và `processed_at = published_at + 2 phút` là **mô phỏng**, đánh dấu `timing=simulated`. Chưa có nhật ký nhận và phân loại thật, tình trạng RSS theo từng kỳ hay lịch sử sửa nội dung bài. Huấn luyện dùng số lượng và độ mới sự kiện. Báo cáo có trạng thái `research-only` để nhóm kiểm tra mô hình trước khi cân nhắc công bố.
# Ghi chú T046–T054 về dữ liệu tin

- Danh sách nguồn được phép nằm trong `src/gold_forecast/data/news_sources.py`; parser chỉ giữ excerpt do RSS trả về, không tải hoặc tuyên bố đã đọc toàn văn.
- URL bài được chuẩn hóa: bỏ fragment và tham số tracking `utm_*`, `fbclid`, `gclid`, `mc_cid`, `mc_eid`; link tương đối được ghép với URL cuối sau redirect. Bài gốc vẫn lưu cùng source ID, ID bài và hash version.
- `received_at` chỉ là giờ do runtime thực sự ghi khi poll. `processed_at` chỉ là giờ phân loại thực sự kết thúc. CSV/archive mang `timing=simulated` vẫn phải tách khỏi phép đo live.
- `data/demo/` chưa có bộ tin xác thực prospective. Không chép các bài trong archive mô phỏng sang đây và không thay URL fixture bằng URL thật.
- Notebook `notebooks/phase5_live_news_validation.ipynb` mặc định không gọi mạng. Sau khi nhóm chủ động bật cờ, nó đọc RSS thật một lượt và in HTTP status, UTC nhận, độ trễ và link bài; chưa có lần chạy live được ghi nhận.
