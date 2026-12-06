# Công việc triển khai dự báo giá PAXG/USDT ngắn hạn

**Đầu vào** [spec.md](spec.md) và [plan.md](plan.md)  
**Cách đọc** T001, T002… là mã công việc. [P] đánh dấu việc có thể làm song song sau khi đủ điều kiện. [US1], [US2], [US3] lần lượt là dự báo kết hợp, bản tin theo giờ và rà soát sai số. Các đường dẫn trong công việc tính từ thư mục gốc dự án.

## Giai đoạn 1 · Chuẩn bị

- [x] T001 Chốt PAXG/USDT Spot từ Binance cho cả huấn luyện và live. Ghi quyết định ở `AGENTS.md`, `specs/001-gold-price-forecast/spec.md` và `specs/001-gold-price-forecast/plan.md`.
- [x] T002 [P] Khởi tạo môi trường Python 3.14 x64 dựa trên `pyproject.toml`, cấu hình thư viện và pytest. Chạy thử cài đặt, huấn luyện và dự báo tối thiểu với Logistic Regression và LightGBM rồi khóa phiên bản trong `requirements.lock`.
- [x] T003 [P] Tạo `data/sample/candles.csv` và `data/sample/predictions.csv` với mốc UTC, cùng `data/sample/news_events.csv` cho tin kinh tế và chính trị. Chuẩn bị một giờ có 12 kỳ hợp lệ, dữ liệu khởi động chỉ báo, giá ở các mốc đích sau giờ thử và ví dụ tăng, giảm, bằng giá, thiếu giá đích. Ghi kết quả đối chiếu tay vào `data/README.md`.

## Giai đoạn 2 · Nền tảng dùng chung

- [x] T004 [P] Đọc đường dẫn SQLite, mã thị trường, lịch chạy, múi giờ và cấu hình tích hợp từ biến môi trường trong `src/gold_forecast/config.py`. Chế độ phát lại chạy được với cấu hình cục bộ và đầu ra giả lập. Chỉ yêu cầu khóa của dịch vụ khi bật tích hợp tương ứng.
- [x] T005 [P] Khởi tạo bảng SQLite và thao tác lưu dự báo, kết quả, tin, báo cáo, phiên bản và mục chờ gửi trong `src/gold_forecast/storage.py`. Áp dụng khóa duy nhất theo hợp đồng trong kế hoạch và transaction cho các thay đổi cần ghi cùng nhau.
- [x] T006 [P] Trong `src/gold_forecast/data/candles.py`, đọc CSV `PAXGUSDT`, kiểm tra OHLCV và chuẩn hóa giờ mở, giờ đóng và giờ nhận (nếu có) về UTC. Sắp xếp, bỏ bản ghi trùng và báo mốc thiếu.
- [x] T007 [P] Tạo phần gọi mô hình ngôn ngữ dùng chung trong `src/gold_forecast/agents/llm_client.py`. Nhận lược đồ JSON theo từng tác vụ, hỗ trợ phản hồi giả lập và xử lý timeout, phản hồi thiếu hoặc bị từ chối.
- [x] T008 Tạo ca kiểm tra trong `tests/test_evaluate.py` cho giá tăng, giảm, bằng giá, thiếu đúng mốc đích và xử lý lại cùng một dự báo.
- [x] T009 Đối chiếu giá đúng mốc `base_at + 15 phút` trong `src/gold_forecast/forecasting/evaluate.py`. Ghi nhãn và giờ chấm, giữ trạng thái chờ khi thiếu giá đích. Chạy các ca T008 và so với kết quả tính tay. Đáp ứng SC-004. **Đã xác nhận trong [notebook](../../notebooks/phase2_replay.ipynb): 12 dự báo đã chấm, 1 đang chờ, khớp cả 13 dòng đối chiếu và pytest có 16 kiểm thử đạt.**

- [x] T010 Đọc RSS kinh tế Fed/BLS và thông cáo đối ngoại của Hội đồng EU trong `src/gold_forecast/data/news_sources.py`. Lưu giờ công bố, giờ nhận, trạng thái lần đọc và nhóm nguồn trong `src/gold_forecast/storage.py`.
- [x] T011 Trong `src/gold_forecast/agents/news_agent.py`, phân loại sự kiện kinh tế, chính trị và kiểm tra độ liên quan. Lưu ID nguồn, phiên bản, tóm tắt và giờ phân loại xong. Bàn giao các sự kiện hợp lệ cho agent dự báo.

**Mốc bàn giao** Có thể đọc hai CSV mẫu, ghép dự báo với giá thực tế và kiểm tra kết quả trong SQLite. Thành viên mới có thể nhận T003 và T008–T009.

## Giai đoạn 3 · US1 · Nhận dự báo mỗi 5 phút · P1

**Mục tiêu** Khách hàng nhận dự báo 15 phút từ giao dịch, kinh tế và chính trị, có giờ và nguồn của bối cảnh được hiển thị.

**Kiểm tra độc lập** Phát lại một giờ dữ liệu với bộ gửi giả lập và kiểm tra có đúng 12 tin hợp lệ, có thể đối chiếu từng dự báo và không phát sinh tin trùng khi nhận lại dữ liệu. Kiểm tra tin kinh tế, tin chính trị, tin đến sau giờ dự báo và tình trạng không có bài mới hoặc nguồn gián đoạn. Đáp ứng SC-006. Thử khả năng đọc tin trên Discord theo SC-002.

- [x] T012 [P] [US1] Chuẩn bị kiểm tra luồng phát lại trong `tests/test_forecast_replay.py` cho 12 kỳ hợp lệ, kỳ trùng, khoảng thiếu, dữ liệu nhận sau mốc đích và việc bỏ qua nến khung lớn chưa đủ dữ liệu. Thử thêm sự kiện hai nhóm, bài đến sau mốc chốt và nguồn gián đoạn.
- [x] T013 [P] [US1] Chuẩn bị kiểm tra bộ gửi trong `tests/test_discord_delivery.py` với HTTP giả lập cho gửi thành công, HTTP 429, timeout và tình huống dừng giữa lúc gửi.
- [x] T014 [P] [US1] Tạo mức thay đổi giá, biên độ và biến động cuộn trong `src/gold_forecast/data/features.py`. Ghép khung 15 phút và 1 giờ từ các kỳ 5 phút đầy đủ. Chỉ dùng dữ liệu đã đóng tại mốc gốc và đã có lúc dự báo.
- [x] T015 [US1] Ghép dữ liệu giao dịch với sự kiện có sẵn tại giờ dự báo trong `src/gold_forecast/data/features.py`. Tính số sự kiện và độ mới theo từng nhóm. Phân biệt nguồn hoạt động nhưng không có tin mới với nguồn gián đoạn. Bỏ kỳ chờ khi đã qua mốc đích.
- [x] T016 [P] [US1] Tạo định dạng tin dự báo và bộ nhận tin giả lập trong `src/gold_forecast/delivery/publisher.py`. Hiển thị mã thị trường, giờ gốc, giờ đích, múi giờ, xác suất tăng và bối cảnh ngắn kèm nguồn khi có.
- [x] T017 [US1] Huấn luyện Logistic Regression từ khung 5 phút và tính mốc dự báo bằng tỷ lệ tăng trong tập huấn luyện trong `src/gold_forecast/forecasting/train.py`. Tách theo thời gian và loại mẫu huấn luyện có mốc đích chạm hoặc vượt đầu giai đoạn đánh giá.
- [x] T018 [US1] Trong `src/gold_forecast/agents/forecast_agent.py`, điều phối lấy bối cảnh hợp lệ và gọi `src/gold_forecast/forecasting/predict.py` để tính xác suất. Lưu dự báo gốc, nguồn tin, phiên bản mô hình và mục chờ gửi trong cùng transaction. Chặn tạo thêm dự báo cho cùng mốc hoặc khi đã tới giờ đích.
- [x] T019 [P] [US1] Nối CSV giá, CSV sự kiện, agent dự báo, gửi giả lập và đối chiếu bằng lệnh `replay` trong `src/gold_forecast/main.py`. Dùng đồng hồ mô phỏng và chạy T012 để xác minh SC-001.
- [x] T020 [P] [US1] Tải ZIP từ Binance Vision Spot cho `PAXGUSDT` khung `5m`, ghép theo tháng và ngày. Đổi timestamp microgiây sang UTC, bỏ bản ghi trùng và cắt đúng một năm vào `data/processed/paxgusdt_5m_1y.csv`. Ghi nguồn, khoảng ngày, điều khoản sử dụng, số mốc thiếu và định dạng thời gian ở `data/README.md`.
- [x] T021 [US1] Chuẩn hóa lịch sử sự kiện thành `data/processed/news_events.csv`. Kiểm tra giờ công bố, phiên bản và khoảng có độ phủ tin. Ghi độ trễ mô phỏng riêng với giờ đã quan sát trong `data/README.md`.
- [x] T022 [US1] Trong `src/gold_forecast/forecasting/train.py`, so mốc Logistic Regression, LightGBM chỉ dùng giao dịch và LightGBM kết hợp giao dịch, kinh tế, chính trị. So các phiên bản trên cùng mốc có đủ độ phủ tin. Lưu Brier score, balanced accuracy và số mẫu, gồm nhóm có sự kiện, theo `models/README.md`. Đáp ứng SC-006.
- [x] T023 [P] [US1] Tích hợp REST Binance Spot `/api/v3/klines` cho `PAXGUSDT` khung `5m` trong `src/gold_forecast/data/candles.py`. Chuẩn hóa timestamp REST mặc định từ mili giây, đo độ trễ và kiểm tra chỉ nhận kỳ đã đóng trước khi đưa vào dự báo.
- [x] T024 [P] [US1] Triển khai gửi qua Discord với `wait=true` trong `src/gold_forecast/delivery/discord.py` và xử lý trạng thái gửi trong `src/gold_forecast/delivery/publisher.py`. Lưu ID tin đã xác nhận. Với 429, thử lại theo `Retry-After` nếu còn hạn. Khi kết quả gửi chưa rõ, giữ trạng thái chờ đối soát.
- [x] T025 [US1] Nối lệnh `live` và lịch lấy dữ liệu sau mỗi mốc 5 phút trong `src/gold_forecast/main.py`. Nối lịch cập nhật tin độc lập và kết quả thu thập cho agent dự báo. Đối chiếu sau khi nhận giá đích và kiểm tra hạn ngay trước khi gửi. Tách cấu hình kênh thử, kênh chung và kênh nội bộ.
- [ ] T026 [US1] Chạy thử bằng kênh được nhóm cho phép, kiểm tra gửi trùng, tin hết hạn và các tình huống T013. Thử khả năng đọc tin theo SC-002 và ghi kết quả tại `tests/README.md`. Cho phép gửi khách hàng sau khi nhóm kiểm tra nguồn, mô hình kết hợp và quyền sử dụng dữ liệu.

**Kết quả giai đoạn 3.** Đầu ra notebook do người dùng chạy xác nhận 12 tin mới, 12 dự báo đã chấm, 0 tin mới khi phát lại và 31 ca pytest đạt. Có 105.120 kỳ giá lịch sử và 66 sự kiện thuộc các danh mục Fed, BLS và trừng phạt Nga của Hội đồng EU. SC-006 đã được kiểm tra bằng ca phát lại và so sánh trên 41.932 mốc, với độ trễ lịch sử mô phỏng. T026 đã xác nhận webhook bằng một tin mẫu có ID Discord. Còn chờ thử luồng live và đo SC-002. [Notebook](../../notebooks/phase3_replay.ipynb) · [Kết quả kiểm thử](../../tests/README.md)

**Mốc bàn giao MVP** Phát lại và đối chiếu được trước khi có tài khoản live. Khi đủ quyền truy cập nguồn giá và Discord, dùng cùng quy trình để thử gửi trực tiếp vào kênh test. Mô hình giao dịch làm đối chứng trong nội bộ.

## Giai đoạn 4 · US2 · Đọc bản tin mỗi giờ · P2

**Mục tiêu** Người theo dõi nhận bản tin ngắn có nguồn và giờ đăng khi có tin mới liên quan.

**Kiểm tra độc lập** Dùng RSS mẫu và phản hồi agent giả lập. Một giờ có tin phù hợp tạo một bản tin. Một giờ trống tạo 0 tin. Bài trùng chỉ xuất hiện một lần và từng ý mở đúng bài gốc. Kịch bản này đáp ứng SC-003.

- [x] T027 [US2] Chuẩn bị RSS mẫu có bài liên quan, bài trùng, bài đến muộn và phản hồi agent chứa ID lạ. Ghi ca kiểm tra ở `tests/test_news_digest.py`.
- [x] T028 [P] [US2] Chọn từ kho sự kiện đã xử lý theo giờ chốt bản tin trong `src/gold_forecast/agents/news_agent.py`. Loại bản sao và phát hiện nội dung cập nhật đáng kể.
- [x] T029 [P] [US2] Tạo mẫu tóm tắt hằng giờ và gắn URL, giờ đăng từ bản ghi nguồn trong `src/gold_forecast/delivery/publisher.py`. Chỉ nhận ID bài có trong danh sách đã chọn.
- [x] T030 [US2] Lưu bản tin theo giờ và mục chờ gửi trong `src/gold_forecast/storage.py`. Chỉ lấy bài đã có trước mốc chốt và giữ bản tin gần nhất nếu giờ đó không có tin mới phù hợp.
- [x] T031 [US2] Nối lịch mỗi giờ trong `src/gold_forecast/main.py` và định dạng bản tin cho kênh chung trong `src/gold_forecast/delivery/publisher.py`. Chạy T027 với bộ gửi giả lập để xác minh SC-003.

**Kết quả giai đoạn 4.** 9 ca trong `tests/test_news_digest.py` đạt với RSS và agent giả lập, toàn bộ 40 ca pytest đạt. Giờ có tin phù hợp sinh 1 bản tin, giờ trống sinh 0 bản tin và giữ bản tin gần nhất. Bài trùng theo link hoặc tiêu đề xuất hiện một lần, bài đến muộn chuyển sang giờ sau, ID lạ từ agent bị bỏ qua. Mỗi ý lấy link và giờ đăng từ bản ghi nguồn. Chưa thử gửi bản tin trực tiếp lên kênh Discord. [Kết quả kiểm thử](../../tests/README.md)

## Giai đoạn 5 · US3 · Rà soát sai số và cập nhật mô hình · P3

**Mục tiêu** Nhóm biết dự báo hay sai ở đâu và có kết quả kiểm tra trước khi đổi phiên bản.

**Kiểm tra độc lập** Nạp dữ liệu dự báo và kết quả đã lưu để tạo báo cáo ngày. Dùng dữ liệu lịch sử riêng để so phiên bản ứng viên với bản hiện tại, rồi xác minh có thể truy ra quyết định giữ hoặc đổi. Kịch bản này đáp ứng SC-005 cùng với các ca đối chiếu SC-004.

- [ ] T032 [P] [US3] Chuẩn bị kiểm tra báo cáo ngày trong `tests/test_model_review.py` với mẫu đã chấm, đang chờ và trường hợp agent lỗi nhưng vẫn có bảng số liệu.
- [ ] T033 [P] [US3] Chuẩn bị kiểm tra trong `tests/test_model_promotion.py` cho giai đoạn đánh giá tách biệt, lưu kết quả hai phiên bản và chỉ thay bản đang chạy sau thao tác duyệt.
- [ ] T034 [P] [US3] Tính số đã chấm, số đang chờ, Brier score và sai số theo nhóm xác suất hoặc phiên giao dịch trong `src/gold_forecast/forecasting/evaluate.py`. Hiển thị số mẫu cho từng nhóm.
- [ ] T035 [P] [US3] Tạo nhận xét từ số liệu đã tính trong `src/gold_forecast/agents/review_agent.py`. Kiểm tra nhận xét gắn với nhóm được cung cấp và giữ bảng số liệu gốc khi agent lỗi.
- [ ] T036 [US3] Nối báo cáo ngày trước lúc 00:20 giờ Việt Nam trong `src/gold_forecast/main.py`. Lưu báo cáo theo ngày ở `src/gold_forecast/storage.py` và gửi vào kênh nội bộ qua `src/gold_forecast/delivery/publisher.py`. Chạy kiểm tra T032 để xác nhận kết quả cả khi agent lỗi.
- [ ] T037 [US3] Tạo luồng huấn luyện lại ở `src/gold_forecast/forecasting/train.py` và nối lệnh `train` trong `src/gold_forecast/main.py`. Chốt số mẫu tối thiểu và kỳ đánh giá trước khi huấn luyện. Khi nhóm xác nhận đủ dữ liệu, dùng toàn bộ mẫu hợp lệ đã chọn, gồm cả lần đúng và sai. Lưu điểm hai phiên bản trên cùng giai đoạn về sau mà cả hai chưa dùng để huấn luyện.
- [ ] T038 [US3] Nối lệnh `approve-model` trong `src/gold_forecast/main.py` và ghi quyết định giữ hoặc đổi trong `src/gold_forecast/storage.py`. Giữ lại phiên bản trước, chạy kiểm tra T033 và đối chiếu SC-005.

## Giai đoạn 6 · Kiểm chứng và bàn giao

- [ ] T039 Chạy `python -m pytest` trong môi trường dự án, phát lại đủ vòng dự báo, bản tin và báo cáo, rồi ghi kết quả từng tiêu chí SC-001 đến SC-006 ở `tests/README.md`. Ghi riêng các phép thử trực tiếp còn chờ cấu hình.
- [ ] T040 Cập nhật `README.md` với cách chạy `replay`, `live`, `train` và `approve-model`. Ghi kết quả kiểm tra thực tế, các cấu hình còn thiếu và bước tiếp theo ở `AGENTS.md`.

## Phụ thuộc và phân công

- **Thứ tự giao bản** · Chuẩn bị → nền tảng → US1 → US2 → US3 → kiểm chứng. T001–T003 đã xong. Tiếp tục từ nền tảng dùng chung.
- **US1 song song** · Sau khi thống nhất dữ liệu chuẩn hóa, một người làm đầu vào mô hình T014, một người làm định dạng và bộ gửi giả lập T016. T019 có thể chạy với dữ liệu mẫu trong khi làm T020. T023 và T024 có thể làm riêng trước khi nối lịch live.
- **US2 song song** · T028 chọn sự kiện đủ điều kiện và T029 xử lý phần tóm tắt có thể làm riêng theo hợp đồng trong kế hoạch. Ghép hai phần ở T030–T031.
- **US3 song song** · T034 tính số liệu và T035 viết nhận xét có thể làm riêng với số liệu mẫu. Ghép vào báo cáo ngày ở T036.
- **Phần dùng chung** · Kiểm thử US2 và US3 dùng dữ liệu mẫu và bộ gửi giả lập. Khi phân công nhiều người, thống nhất lượt tích hợp các việc cùng sửa `main.py`, `storage.py` hoặc `publisher.py`.

## Chiến lược triển khai

Làm mốc đối chiếu từ CSV mẫu trước. Sau đó hoàn thành vòng **phát lại → dự báo → gửi giả lập → đối chiếu** để có demo đầu tiên. Chạy thử với hai nhóm tin, nguồn giá và Discord khi có cấu hình của nhóm. Bổ sung bản tin theo giờ và báo cáo nội bộ theo từng phần để kiểm tra riêng. Đánh dấu từng công việc khi đạt điều kiện kiểm tra và cập nhật điểm bàn giao trong `AGENTS.md`.
