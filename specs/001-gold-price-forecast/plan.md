# Kế hoạch triển khai dự báo giá PAXG/USDT ngắn hạn

**Tính năng** 001-gold-price-forecast  
**Ngày** 29/11/2026  
**Đầu vào** [Đặc tả tính năng](spec.md)

## Tóm tắt

Xây dựng một chương trình Python chạy định kỳ. Chương trình nhận dữ liệu giá và giao dịch PAXG/USDT từ Binance Spot theo khung 5 phút, kết hợp với sự kiện kinh tế, chính trị có sẵn để dự báo xác suất giá tăng ở đúng mốc 15 phút và lưu kết quả vào SQLite. Kênh Discord chung nhận dự báo và bản tin. Kênh riêng của nhóm nhận báo cáo sai số. Làm luồng phát lại trước để kiểm tra kết quả từ đầu đến cuối bằng cùng logic dự báo và đối chiếu sẽ dùng khi chạy live.

Thiết kế tham khảo cách lấy dữ liệu Binance, tách vai trò tác vụ và gửi Discord trong repo của nhóm. Phạm vi của đồ án này kết thúc ở dự báo xác suất và đối chiếu với giá thực tế. [Crypto AI Project](https://github.com/HaVuHongPhuc/Crypto_AI_Project#readme)

## Bối cảnh kỹ thuật

| Hạng mục | Lựa chọn cho bản đầu |
| --- | --- |
| Ngôn ngữ và môi trường | Python 3.14 x64, môi trường ảo trên Windows. Dùng máy luôn hoạt động khi cần chạy thử live kéo dài. |
| Thư viện | pandas cho dữ liệu, scikit-learn cho Logistic Regression và đánh giá, LightGBM cho mô hình ứng viên, HTTPX cho yêu cầu HTTP, pytest cho kiểm thử, tzdata cho múi giờ IANA trên Windows. Dùng asyncio, sqlite3 và zoneinfo của Python. |
| Lưu trữ | SQLite trên ổ cục bộ, đường dẫn qua `GOLD_DB_PATH`. Dữ liệu mẫu dùng CSV. Mỗi phiên bản mô hình được lưu cùng thông tin và kết quả đánh giá. |
| Nguồn giá | Binance Spot `PAXGUSDT`, khung `5m`. Lịch sử một năm từ kho Binance Vision để huấn luyện. REST công khai `/api/v3/klines` cho live. CSV mẫu dùng cho kiểm thử và phát lại. |
| Nguồn tin và ba agent | RSS Fed/BLS cho kinh tế và bản tin đối ngoại của Hội đồng EU cho chính trị, địa chính trị. Agent tin tức và agent rà soát gọi provider được chọn qua biến môi trường: Groq, Gemini hoặc OpenAI, với API key riêng của provider và model qua `LLM_MODEL`. Gemini dùng endpoint tương thích OpenAI của Gemini API. Mỗi tiến trình dùng một provider cấu hình ở backend; dashboard không yêu cầu khách hàng cung cấp key. Agent dự báo điều phối việc ghép đầu vào và gọi LightGBM để tính xác suất. |
| Giao diện | Bản demo hướng Bảng D: web responsive chỉ đọc, Python WSGI API tiêu chuẩn, SQLite. Discord webhook tiếp tục làm kênh cảnh báo; web không phát lệnh giao dịch. |
| Quy mô và nhịp | Một cặp PAXG/USDT Spot, một tiến trình chạy live, tối đa một dự báo mỗi kỳ 5 phút đủ điều kiện. Tin được kiểm tra mỗi giờ, báo cáo sai số theo ngày. |

Python 3.14.4, pandas và scikit-learn trên máy hiện tại đã chạy được một phép thử Logistic Regression. LightGBM có gói dựng sẵn cho Windows x64. Ở bước triển khai, kiểm tra cài đặt và dự báo cả hai mô hình trong môi trường ảo rồi khóa phiên bản phụ thuộc. [LightGBM trên PyPI](https://pypi.org/project/lightgbm/4.7.0/#files) · [Múi giờ trên Windows](https://docs.python.org/3.14/library/zoneinfo.html#data-sources)

## Kiểm tra nguyên tắc dự án

Dùng [AGENTS.md](../../AGENTS.md) để bàn giao tiến độ và [spec.md](spec.md) để đối chiếu phạm vi. Thiết kế giữ đúng một kênh chung cho người theo dõi, báo cáo nội bộ riêng và ba vai trò agent. Agent tin tức phân loại sự kiện. Agent dự báo ghép sự kiện với giao dịch và gọi mô hình. Python chấm kết quả và tính sai số để agent rà soát phân tích. Việc huấn luyện lại do nhóm khởi chạy khi đủ dữ liệu, và việc đổi phiên bản cần quyết định được ghi lại.

## Cấu trúc dự án

| Đường dẫn | Nhiệm vụ khi triển khai |
| --- | --- |
| `src/gold_forecast/main.py`, `config.py` | Điểm vào dòng lệnh, cấu hình nguồn và kênh, đồng hồ phát lại, lịch chạy tác vụ. |
| `src/gold_forecast/data/` | Đọc CSV hoặc API nến, chuẩn hóa thời gian, tạo đầu vào đa khung, đọc RSS và nhận diện bài trùng. |
| `src/gold_forecast/forecasting/` | Tạo dự báo, ghép giá tại giờ đích, tính chỉ số, huấn luyện và so sánh mô hình. |
| `src/gold_forecast/agents/` | Phân tích tin trong `news_agent.py`, điều phối dự báo trong `forecast_agent.py` và rà soát sai số trong `review_agent.py`. |
| `src/gold_forecast/delivery/` | Định dạng nội dung và gửi qua Discord. Telegram là phương án có thể xem lại sau bản đầu. |
| `src/gold_forecast/storage.py` | Khởi tạo các bảng SQLite, ghi dữ liệu và quản lý trạng thái gửi. |
| `data/`, `models/`, `tests/` | Dữ liệu mẫu, phiên bản mô hình và kiểm thử. |
| `specs/001-gold-price-forecast/` | Đặc tả và kế hoạch kỹ thuật. |

## Giai đoạn 0 · Quyết định tích hợp cần xác minh

- **Giá lịch sử.** Tải ZIP theo tháng từ Binance Vision Spot cho `PAXGUSDT` khung `5m`, bổ sung ZIP theo ngày ở phần tháng chưa có file tổng hợp. Chuẩn hóa và cắt đúng một năm theo UTC, ghi rõ mốc đầu, mốc cuối và các khoảng thiếu. Lưu CSV tại `data/processed/paxgusdt_5m_1y.csv`. [Binance Public Data](https://github.com/binance/binance-public-data#spot)
- **Giá live.** Dùng `GET /api/v3/klines` với `symbol=PAXGUSDT&interval=5m` trên máy sẽ chạy thử. Đo lúc bản ghi đã đóng xuất hiện và kiểm tra hạn mức trước khi chốt lịch lấy dữ liệu. [Binance Spot REST](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market#klinecandlestick-data) · [Dữ liệu thị trường công khai](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md)
- **Phạm vi sử dụng dữ liệu.** Dùng dữ liệu lịch sử cho đồ án và demo học thuật theo điều khoản Binance Vision. Nếu mở dịch vụ thu phí dùng dữ liệu hoặc kết quả dẫn xuất từ kho này, điều khoản yêu cầu giấy phép thương mại riêng. [Điều khoản Binance Vision](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)
- **Tin.** Lấy RSS Fed về chính sách tiền tệ, RSS BLS về CPI và việc làm, cùng RSS thông cáo đối ngoại của Hội đồng EU. Kiểm tra giờ đăng, phiên bản nội dung, độ phủ lịch sử và tình trạng cập nhật của từng nguồn. Đây là bộ nguồn khởi đầu. [Fed RSS](https://www.federalreserve.gov/feeds/feeds.htm) · [BLS RSS](https://www.bls.gov/feed/) · [RSS Hội đồng EU](https://www.consilium.europa.eu/about-site/rss/)
- **Agent.** Có thể chọn Groq, Gemini hoặc OpenAI bằng `LLM_PROVIDER`; mỗi provider dùng key riêng và JSON theo lược đồ. Gemini dùng endpoint tương thích OpenAI chính thức `https://generativelanguage.googleapis.com/v1beta/openai/` với model mặc định cấu hình trong `config.py`; tài khoản có thể cần chọn model khác qua `LLM_MODEL`. [Gemini OpenAI compatibility và structured output](https://ai.google.dev/gemini-api/docs/openai). Xác minh quyền/model theo key khi bật tích hợp thật. Giả lập phản hồi cho agent tin tức và rà soát. Kiểm tra agent dự báo bằng mô hình cố định và dữ liệu mẫu. Kiểm tra cách xử lý từ chối, timeout hoặc phản hồi thiếu.
- **Kênh.** Dùng webhook Discord vì MVP chỉ cần đăng bản tin định kỳ. Kiểm tra trong kênh thử với `wait=true` để nhận ID tin nhắn đã tạo, rồi xác nhận cấu hình kênh chung và kênh nội bộ riêng. [Discord Execute Webhook](https://docs.discord.com/developers/resources/webhook#execute-webhook)

## Giai đoạn 1 · Thiết kế chi tiết

### Lịch chạy và luồng dữ liệu

| Tác vụ | Lịch dự kiến | Xử lý |
| --- | --- | --- |
| Nến, dự báo và đối chiếu | Sau mỗi mốc 5 phút | Thử lấy nến ở phút thứ nhất, thử lại ở phút thứ ba nếu thiếu. Hai mốc điều chỉnh theo phép đo thử và hạn mức. Cập nhật giá đã nhận, chấm các dự báo đủ giá đích, rồi tạo dự báo cho mỗi kỳ mới khi có dữ liệu giao dịch và bối cảnh tin hợp lệ. |
| Gửi tin | Khi có mục chờ gửi | Kiểm tra giờ hết hạn của dự báo ngay trước khi gửi. Gửi dự báo và bản tin vào kênh chung, báo cáo sai số vào kênh nội bộ. |
| Thu thập và phân loại tin | Mỗi 5 phút, lịch độc lập và cấu hình được | Lấy tin kinh tế, chính trị, gộp trùng và chạy phân loại cho bài mới. Lưu trạng thái đọc theo từng nhóm nguồn và thời điểm các sự kiện đã xử lý xong. |
| Bản tin | Đầu mỗi giờ | Dùng các sự kiện đã xử lý trước giờ chốt. Agent tóm tắt tin liên quan nếu có. |
| Rà soát | 00:20 giờ Việt Nam, cấu hình được | Báo cáo ngày trước theo giờ nến gốc. Tính số đã chấm và chưa có kết quả tại thời điểm lập báo cáo, rồi chuyển số liệu cho agent. |
| Huấn luyện lại | Nhóm khởi chạy khi đủ dữ liệu | Tạo mô hình ứng viên và báo cáo so sánh. Tác vụ chạy riêng khỏi vòng gửi dự báo để xử lý tin và dự báo đúng lịch. |

Lưu thời gian theo UTC, hiển thị mặc định theo `Asia/Ho_Chi_Minh` và ghi rõ múi giờ trong tin. Phân biệt đơn vị thời gian của hai nguồn Binance. Kho Spot từ 01/01/2025 dùng microgiây, còn REST mặc định dùng mili giây. Đổi `open_time` sang UTC rồi tính `closed_at = opened_at + 5 phút` để ghép đúng mốc. Live chỉ nhận kỳ đã đóng và ghi `observed_at` lúc hệ thống lần đầu thấy bản ghi hợp lệ. Khi phát lại lịch sử, dùng đồng hồ mô phỏng để xác định thời điểm có dữ liệu và ghi rõ đó là mốc mô phỏng. [Định dạng kho Binance](https://github.com/binance/binance-public-data#spot) · [Đơn vị thời gian REST](https://developers.binance.com/en/docs/products/spot/rest-api#general-api-information)

### Mô hình dữ liệu và hợp đồng

Lưu SQLite ở thư mục runtime cục bộ ngoài vùng đồng bộ OneDrive, ví dụ dưới `%LOCALAPPDATA%` khi chạy thử trên máy này. Dùng transaction ngắn và khóa duy nhất cho mỗi bản ghi nghiệp vụ. Dữ liệu kiểm thử dùng cơ sở dữ liệu tạm riêng. [Python sqlite3](https://docs.python.org/3/library/sqlite3.html) · [SQLite · Tệp và nhật ký giao dịch](https://www.sqlite.org/fileformat2.html)

| Bản ghi | Trường và quy tắc chính |
| --- | --- |
| `candles` | Khóa `(symbol, closed_at)`. Lưu OHLCV, nguồn, giờ mở và `observed_at` khi có. CSV lịch sử dùng giờ mở, giờ đóng theo ISO 8601 UTC cùng OHLCV. |
| `forecasts` | Khóa duy nhất `(symbol, base_at, target_at)`. Lưu giá gốc, xác suất từ 0 đến 1, `generated_at`, phiên bản mô hình, phiên bản đầu vào, mốc chốt tin, ID sự kiện đã dùng và trạng thái theo nhóm nguồn. `target_at` là đúng 15 phút sau `base_at`. Bản gốc được giữ nguyên khi xử lý lại. |
| `outcomes` | Một kết quả cho mỗi dự báo. Lưu giá đích, nhãn và thời điểm chấm. Dự báo chưa có dòng kết quả vẫn ở trạng thái chờ. |
| `news_items` | Nhận diện theo link chuẩn hóa hoặc ID và phiên bản nguồn. Lưu nhóm kinh tế hoặc chính trị, nội dung, giờ đăng, giờ nhận, giờ phân loại xong và dấu vết sửa. |
| `news_source_checks` | Lưu kết quả đọc theo từng nguồn và thời điểm kiểm tra. Dùng để phân biệt không có bài mới với không xác minh được nguồn. |
| `digests`, `reviews` | Lưu bản tin theo giờ và báo cáo theo ngày. Giữ nội dung, thời điểm chốt dữ liệu và các nguồn hoặc số liệu đã dùng. |
| `model_versions` | Lưu đường dẫn tệp mô hình, cấu hình đầu vào, khoảng dữ liệu, các chỉ số so sánh và quyết định của nhóm. Có một phiên bản đang dùng để gửi. |
| `outbox` | Một mục theo `(loại nội dung, ID nội dung, kênh)`. Lưu nội dung đã định dạng, trạng thái, hạn gửi dự báo, lần thử gần nhất và ID tin Discord nếu đã xác nhận. |

Ghi bản dự báo và mục chờ gửi trong cùng transaction. Một tác vụ gửi nhận mục, ghi trạng thái đang gửi rồi gọi Discord với `wait=true`. Lưu ID trả về khi thành công. Với HTTP 429, làm theo `Retry-After` nếu mục còn hạn. Timeout, HTTP 5xx hoặc tiến trình dừng khi đang gửi có thể để lại trạng thái chưa rõ. Giữ mục đó để nhóm đối soát trước khi gửi lại, vì webhook và SQLite không cùng một transaction. Tắt mọi mention mặc định trên bản tin. [Discord Execute Webhook](https://docs.discord.com/developers/resources/webhook#execute-webhook) · [Discord Rate Limits](https://docs.discord.com/developers/topics/rate-limits#exceeding-a-rate-limit)

### Dự báo, đánh giá và huấn luyện lại

1. Từ dữ liệu giá và giao dịch khung 5 phút, tính mức thay đổi giá, biên độ và độ biến động cuộn. Giữ khối lượng giao dịch để có thể thử làm biến đầu vào. Tạo thêm nến 15 phút và 1 giờ từ các nhóm đủ nến con. Dùng chung một quy trình tạo đầu vào cho huấn luyện, phát lại và live. Tại mốc gốc chỉ dùng nến đã đóng tới mốc đó và đã có lúc phát dự báo. Khoảng thiếu được giữ rõ trong dữ liệu.
2. Gắn nhãn bằng giá đóng cửa đúng thời điểm `t + 15 phút`. Nhãn là 1 nếu giá đích cao hơn giá gốc, 0 nếu bằng hoặc thấp hơn. Khi không tìm thấy đúng mốc, giữ trạng thái chờ. Đánh giá dự báo dựa trên xác suất gốc đã lưu.
3. Dùng tỷ lệ tăng trong tập huấn luyện làm mốc đơn giản. Chạy Logistic Regression trước để kiểm tra luồng. Sau đó so LightGBM dùng khung 5 phút và LightGBM dùng thêm 15 phút, 1 giờ. So các mô hình trên cùng mốc thời gian và cùng tập mẫu có đủ dữ liệu. Chia theo thời gian kiểu walk-forward và loại mẫu huấn luyện có giờ đích chạm hoặc vượt mốc bắt đầu giai đoạn đánh giá. Dùng Brier score làm chỉ số chính, balanced accuracy ở ngưỡng 0,5 làm chỉ số phụ. [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) · [Brier score](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.brier_score_loss.html)
4. Huấn luyện lại trên toàn bộ mẫu hợp lệ trong giai đoạn đã chọn, gồm cả dự báo đúng và sai. So phiên bản ứng viên với bản đang chạy trên cùng giai đoạn về sau, ngoài dữ liệu huấn luyện của cả hai. Chốt trước giai đoạn đánh giá và số mẫu tối thiểu dựa trên độ phủ của dữ liệu. Ghi Brier score, chỉ số phụ, số mẫu và giai đoạn dữ liệu. Nhóm dùng Brier score và độ ổn định theo thời gian để ghi quyết định giữ hoặc đổi. Chỉ chuyển phiên bản sau khi duyệt và giữ lại bản trước để có thể khôi phục.

### Kết hợp dữ liệu giao dịch, kinh tế và chính trị

1. Agent phân loại bài mới thành kinh tế hoặc chính trị và trả ID bài, loại sự kiện, mức liên quan đến vàng và tóm tắt có căn cứ. Python dùng các trường đã kiểm tra để tính số sự kiện liên quan trong 1 giờ và 24 giờ, cùng thời gian kể từ sự kiện gần nhất theo từng nhóm. Lưu các kết quả đã phân loại để dùng cho cả dự báo và bản tin.
2. Với mỗi kỳ dự báo, lấy dữ liệu giao dịch và ảnh chụp bối cảnh tại thời điểm phát hành. Chỉ dùng bài đã đăng, được nhận và phân loại xong trước mốc chốt. Một nhóm nguồn đã kiểm tra thành công mà không có tin mới được ghi là không có sự kiện. Nếu chưa có kết quả kiểm tra thành công đủ mới ở một nhóm, giữ dự báo ở trạng thái chờ. Mặc định thử ngưỡng 15 phút, cấu hình được. Sau giờ đích, bỏ kỳ chờ.
3. Huấn luyện và đối chiếu LightGBM dùng giao dịch cùng hai nhóm tin với mô hình chỉ dùng giao dịch, trên cùng mốc kiểm tra và cùng tập có độ phủ tin xác minh được. Kiểm tra riêng các kỳ có sự kiện để thấy số mẫu và sai số ở đó. Dữ liệu lịch sử chuẩn hóa vào `data/processed/news_events.csv` và cần phiên bản nội dung, giờ công bố kiểm chứng được. Nếu thiếu giờ thu thập thật, dùng độ trễ mô phỏng đã công bố và ghi rõ trong báo cáo. Khoảng không xác minh được độ phủ giữ trạng thái thiếu dữ liệu.
4. Công bố cho khách hàng khi đã có mô hình kết hợp được đánh giá và nhóm duyệt. Trước mốc đó, có thể phát lại với dữ liệu mẫu, chạy thử nội bộ và tích lũy lịch sử tin. Báo cáo cả kết quả khi việc thêm tin chưa cải thiện dự báo.

### Hợp đồng của ba agent

| Agent | Đầu vào | Đầu ra và điều kiện gửi |
| --- | --- | --- |
| Phân tích tin | Bài từ các nguồn có ID, giờ đăng, giờ nhận và trạng thái cập nhật. | Phân loại và tổng hợp sự kiện kinh tế, chính trị kèm nguồn. Lưu để phục vụ dự báo và tạo bản tin hằng giờ. |
| Dự báo | Bản ghi giao dịch và sự kiện đã đủ điều kiện tại giờ phát hành. | Ghép dữ liệu, gọi LightGBM để tính xác suất, lưu dấu vết và chuyển nội dung sang bộ gửi Discord. Python lấy URL và giờ từ nguồn đã lưu. |
| Rà soát sai số | Thống kê Python đã tính theo giai đoạn, phiên giao dịch hoặc nhóm xác suất, có số mẫu và số chưa chấm. | Trả nhận xét gắn với từng nhóm số liệu và đề xuất kiểm tra. Các số hiển thị lấy từ Python. Khi mô hình ngôn ngữ gặp lỗi, gửi bảng số liệu nội bộ với trạng thái nhận xét đang thiếu. |

Đọc bài và phản hồi của LLM như dữ liệu. Python giữ quyền chọn nguồn, lưu phiên bản và gửi tin. Khóa API và URL webhook lấy từ biến môi trường, log chỉ ghi trạng thái và ID nghiệp vụ. Lỗi nguồn tin hoặc LLM được xử lý trong tác vụ riêng để vòng dự báo tiếp tục.

### Bố cục giao diện

**Người dùng mục tiêu:** người theo dõi PAXG/USDT và ban giám khảo cần xem dự báo, căn cứ tin và lịch sử mà không thao tác giao dịch. **Nền tảng:** dashboard web responsive đọc từ API cục bộ; bản đầu chạy cùng máy với SQLite. Chỉ mở mạng sau khi nhóm tự cấu hình reverse proxy, TLS và xác thực. API hiện tại chỉ đọc, không cho ghi hay điều khiển runner. Discord giữ vai trò cảnh báo nếu nhóm duyệt kênh.

Ba màn hình tối thiểu: **Tổng quan dự báo** hiển thị xác suất và mốc gốc/đích; **Bối cảnh và nguồn** hiển thị bài báo đã lưu (kể cả pending/irrelevant), nhà phát hành, giờ đăng/nhận/xử lý và tình trạng nguồn; **Lịch sử** hiển thị xác suất, giá đích, trạng thái chấm và log kiểm tra giá theo từng kỳ (nến dự kiến, nến đóng mới nhất, giờ nhận, tuổi nến, REST latency, kết quả). Mẫu hiện dùng layout responsive một trang, có nút chuyển màn hình và đọc dữ liệu đã lưu. Bài báo cũ chỉ là nội dung hiển thị dự phòng, được gắn nhãn và không đi vào đặc trưng dự báo.

| Nơi hiển thị | Nội dung |
| --- | --- |
| Kênh chung `#du-bao-vang` | Tin **Dự báo** có mã PAXG/USDT, giá gốc, giờ gốc/đích, xác suất, diễn giải xu hướng, gợi ý quan sát/chờ xác nhận, phiên bản mô hình và căn cứ. Tin **Bản tin** có giờ chốt, nhóm, nhà phát hành, giờ đăng/nhận/xử lý và link từng bài. Tất cả thời gian hiển thị theo `Asia/Ho_Chi_Minh`, ghi tên múi giờ. Hai loại tin dùng cùng một kênh; nội dung không phải lời khuyên đầu tư cá nhân. |
| Kênh riêng `#ra-soat-mo-hinh` | Báo cáo ngày gồm số đã chấm, số đang chờ, sai số theo nhóm, phiên bản đang dùng và đề xuất kiểm tra. |
| Dòng lệnh của nhóm | Các lệnh dự kiến `replay`, `live`, `train` và `approve-model`. Chế độ phát lại mặc định ghi tin vào đầu ra thử. Khi chủ động bật gửi vào kênh test, tin được gắn nhãn phát lại. |

Khuyến nghị trong tin dự báo là gợi ý quan sát chung, sinh theo xác suất: `>50%` nghiêng tăng, `<50%` nghiêng không tăng, `=50%` trung tính. Cả ba trường hợp đều hướng người đọc chờ thêm xác nhận/dữ liệu; không tạo lệnh mua/bán. Căn cứ hiển thị gồm xác suất, model version và các sự kiện liên quan đã có trước giờ dự báo với provenance. Các mốc giờ tin dùng `published_at`, `received_at`, `processed_at`, chuyển sang múi giờ đã ghi trong tin; giờ chốt digest cũng hiển thị rõ.

Ví dụ tin dự báo **PAXG/USDT · Dữ liệu đến 10:00 · Xác suất tăng đến 10:15 là 61% (UTC+7)**.

## Thứ tự triển khai và kiểm chứng

| Bước | Đầu ra | Điều kiện hoàn thành |
| --- | --- | --- |
| 1 · Dữ liệu và đối chiếu | CSV mẫu, SQLite và tác vụ đối chiếu. | Các dự báo tăng, giảm, bằng giá và thiếu nến đích khớp với kết quả kiểm tra tay. Đưa lại cùng dữ liệu không sinh thêm bản ghi. Đáp ứng SC-004. |
| 2 · Mô hình và phát lại | Mô hình giao dịch làm mốc, LightGBM kết hợp, đồng hồ mô phỏng và nơi nhận tin giả lập. | Phát một giờ có 12 nến đủ điều kiện, kèm nến khởi động chỉ báo và nến đích sau cuối giờ. Thu được 12 tin trước giờ đích theo đồng hồ mô phỏng. Thử nến trùng, gap, giá đến muộn, cùng khoảng kiểm tra và thiếu nến khung lớn. Kiểm tra thêm bài đến muộn, kỳ không có tin mới và nguồn gián đoạn. Đáp ứng SC-001 và SC-006. |
| 3 · Discord và chạy thử live | Kênh thử, webhook, đo giờ nhận nến và giờ gửi. | Kiểm tra ID tin đã gửi, tình huống 429, timeout hoặc dừng giữa lúc gửi. Mời người đọc thử theo tiêu chí SC-002. Gửi thử trong kênh nội bộ. Chỉ mở gửi khách hàng khi đã xác minh nguồn, kênh và đánh giá mô hình kết hợp. |
| 4 · Bản tin, rà soát và huấn luyện lại | Bản tin theo giờ, báo cáo ngày, bảng so sánh mô hình. | Thử giờ có và không có tin phù hợp, bài trùng, đầu ra agent lỗi, giai đoạn đánh giá tách biệt và quyết định duyệt hoặc giữ bản cũ. Đáp ứng SC-003 và SC-005. |

Môi trường xác minh sau khi có mã chạy là một môi trường ảo Python 3.14 x64 có các phiên bản phụ thuộc đã khóa. Chạy `python -m pytest` cho kiểm thử tự động. Kiểm thử mặc định dùng dữ liệu mẫu, đồng hồ mô phỏng, SQLite tạm và bộ gửi giả lập. Chạy thử Discord, RSS và nguồn giá trực tiếp trong một lượt riêng có cấu hình của nhóm.
