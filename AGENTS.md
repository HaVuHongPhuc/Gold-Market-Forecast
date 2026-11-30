# AGENTS.md

Hướng dẫn làm việc và bàn giao cho các phiên tiếp theo trong thư mục gold_market_forecast.

## Khi bắt đầu một phiên

1. Đọc file này, rồi đọc [đặc tả](specs/001-gold-price-forecast/spec.md) để nắm yêu cầu và [README](README.md) để xem cấu trúc dự án. Đọc [kế hoạch kỹ thuật](specs/001-gold-price-forecast/plan.md) và [danh sách công việc](specs/001-gold-price-forecast/tasks.md) trước khi triển khai. Đọc thêm file liên quan đến việc người dùng đang yêu cầu.
2. Đối chiếu mục **Tiến độ hiện tại** với các file trong workspace. Nếu hai nguồn khác nhau, xác minh trạng thái thực tế và cập nhật lại ghi chú khi thực hiện thay đổi.
3. Làm theo yêu cầu mới nhất của người dùng. Khi được yêu cầu tiếp tục mà không chỉ định phần việc, dùng mục **Việc tiếp theo** làm điểm bắt đầu. Ghi rõ đâu là yêu cầu đã chốt, đâu là phương án còn cần thử hoặc quyết định.

## Cập nhật sau mỗi thay đổi

- Mỗi lần thêm, sửa, đổi tên hoặc xóa file hay cấu hình của dự án, cập nhật AGENTS.md trong cùng lượt làm việc, trước khi bàn giao. Ghi một mục cho cả nhóm thay đổi liên quan, với ngày, đường dẫn hoặc thành phần bị ảnh hưởng, lý do và kết quả kiểm tra.
- Cập nhật **Tiến độ hiện tại** và **Việc tiếp theo** khi trạng thái thay đổi. Khi công việc dở dang, ghi rõ phần đã xong, phần chưa kiểm tra, lý do đang vướng và bước nhỏ nhất có thể tiếp tục. Ghi lại các quyết định đã chốt để phiên sau có thể dựa vào chúng.
- Theo yêu cầu người dùng, khi bàn giao mã chỉ rà soát tĩnh và ghi cách chạy để người dùng tự thao tác. Ưu tiên notebook cho bước người dùng cần chạy thử. Chỉ chạy ứng dụng, kiểm thử hoặc tích hợp khi người dùng yêu cầu rõ.
- Tác vụ chỉ đọc có thể giữ nguyên file. Lần cập nhật AGENTS.md để ghi nhận một thay đổi không cần mục nhật ký riêng cho chính lần cập nhật đó.
- Giữ phần bàn giao ngắn và đúng với các file thực tế. Lưu yêu cầu sản phẩm chi tiết ở đặc tả, hướng dẫn sử dụng ở README và quyết định kỹ thuật chi tiết ở tài liệu tương ứng khi các tài liệu đó được tạo.

## Mục tiêu và yêu cầu đã chốt

- **Người theo dõi giá vàng** nhận dự báo xác suất giá đóng cửa PAXG/USDT cao hơn sau 15 phút trong một kênh nhắn tin chung. Có một dự báo mỗi kỳ 5 phút đủ dữ liệu, sau khi giá đóng cửa có sẵn và trước giờ đích. Xử lý lại cùng kỳ chỉ giữ một bài đăng.
- **Agent tin tức** phân loại tin kinh tế, chính trị, lưu nguồn và thời điểm có thể dùng. Cùng kho tin phục vụ bản tin mỗi giờ.
- **Agent dự báo** ghép giao dịch và sự kiện có sẵn trước mốc phát hành, gọi mô hình để tính xác suất và chuyển nội dung cho bộ gửi. Phân biệt kỳ đã kiểm tra và không có tin mới với kỳ nguồn gián đoạn.
- **Nhóm đồ án** đối chiếu dự báo với giá đóng cửa đúng mốc đích. Bằng giá được tính là không tăng. Dự báo thiếu giá đích giữ trạng thái chờ và được loại khỏi phép tính sai số.
- **Agent rà soát** viết báo cáo nội bộ hằng ngày từ kết quả đã đối chiếu, nêu nhóm sai số đáng chú ý và số mẫu. Khi nhóm xác nhận đủ dữ liệu mới, thử huấn luyện lại trên các mẫu hợp lệ gồm cả lần dự báo đúng lẫn sai. So sánh hai phiên bản trên cùng giai đoạn kiểm tra về sau rồi để nhóm duyệt việc đổi phiên bản.
- Bản đầu tập trung vào PAXG/USDT Spot trên Binance, kỳ hạn 15 phút và một kênh chung. Giao dịch thật, giao dịch mô phỏng, tín hiệu mua bán và giá vàng nội địa nằm ngoài phạm vi.

## Tiến độ hiện tại

- Đã tạo [đặc tả](specs/001-gold-price-forecast/spec.md), [kế hoạch](specs/001-gold-price-forecast/plan.md) và [checklist](specs/001-gold-price-forecast/tasks.md). Môi trường `.venv` dùng Python 3.14.4 x64 và khóa 46 gói. T001–T011 đã hoàn thành. Người dùng đã xác nhận SC-004 qua [notebook giai đoạn 2](notebooks/phase2_replay.ipynb) với 12 dự báo đã chấm và 1 đang chờ.
- Hoàn thành T012–T025. Người dùng đã chạy [notebook giai đoạn 3](notebooks/phase3_replay.ipynb) bằng kernel `.venv`. Đầu ra đã lưu xác nhận 12 tin giả lập, 12 dự báo được chấm, 0 tin mới khi phát lại và 31 ca pytest đạt. Notebook cũng hiển thị dữ liệu lịch sử và bảng mô hình. T023 đã đọc thử Binance Spot REST đúng mốc đã đóng. Fed, BLS và RSS Hội đồng EU đều đọc được. Người dùng đã gửi một tin mẫu có ID Discord xác nhận. T026 còn chờ thử luồng live và đo SC-002.
- Đã lưu [105.120 kỳ giá Binance](data/processed/paxgusdt_5m_1y.csv) từ 29/11/2025 đến hết 28/11/2026 UTC và [66 sự kiện thật](data/processed/news_events.csv). Lịch sử tin có phạm vi danh mục Fed, BLS và trừng phạt Nga của Hội đồng EU, với giờ nhận và phân loại mô phỏng. [Bảng đánh giá](models/README.md) dùng 41.932 mốc kiểm tra chung. LightGBM 5 phút đạt Brier 0,24852, mô hình kết hợp đạt 0,24887. Phiên bản kết hợp dùng nghiên cứu và chạy thử nội bộ.

## Lựa chọn trong kế hoạch kỹ thuật

- **Nền tảng.** Python 3.14 x64, SQLite cục bộ và CSV cho chế độ phát lại. Lưu mốc theo UTC, hiển thị mặc định theo giờ Việt Nam.
- **Dự báo.** Logistic Regression làm mốc, LightGBM là ứng viên. So đầu vào 5 phút với đầu vào đa khung trên cùng các giai đoạn theo thời gian, ưu tiên Brier score.
- **Dữ liệu giá.** Dùng một năm lịch sử PAXG/USDT Spot khung 5 phút từ Binance Vision. Live dùng Binance Spot REST cho mã PAXGUSDT. [Nguồn, khoảng ngày và điều khoản](data/README.md)
- **Tin và tích hợp.** Bản đầu gửi cho khách hàng dùng giao dịch, kinh tế và chính trị. Nguồn tin khởi đầu là Fed, BLS và RSS chính thức Hội đồng EU. Bản chỉ dùng giao dịch làm đối chứng. Có cấu hình kênh Discord test, chung và nội bộ. Chỉ mở kênh khách hàng khi nhóm duyệt mô hình kết hợp, độ phủ news live và quyền sử dụng dữ liệu.

## Việc tiếp theo

1. Khi tiếp tục phát triển, giai đoạn 4 bắt đầu ở T027 cho bản tin mỗi giờ. Giai đoạn 5 dành cho agent rà soát và huấn luyện lại.
2. Dùng tin mẫu đã gửi để đo SC-002. Hoàn thành thử luồng live trên kênh test và các bước T026 theo [hướng dẫn](tests/README.md) trước khi nhóm xem xét kênh khách hàng.

## Nhật ký bàn giao

- **2026-11-29** · Thêm AGENTS.md để lưu mục tiêu, tiến độ, điểm tiếp tục và quy tắc cập nhật. Đã đối chiếu với README, đặc tả và danh sách file trong workspace.

- **2026-11-29** · Thêm specs/001-gold-price-forecast/plan.md và cập nhật điểm bàn giao. Đã rà soát kế hoạch với đặc tả, kiểm tra đường dẫn và ghi nhận các tích hợp cần chạy thử sau khi có tài khoản nhóm.

- **2026-11-29** · Thêm specs/001-gold-price-forecast/tasks.md với 36 công việc theo thứ tự triển khai và ba nhóm yêu cầu. Kiểm tra mã, nhóm công việc, tiêu chí chấp nhận và điểm tiếp tục. Tại thời điểm lập checklist, T001 còn chờ xác nhận.

- **2026-11-29** · Chốt PAXG/USDT Spot từ Binance và đánh dấu T001 hoàn thành. Đồng bộ đặc tả, kế hoạch, checklist, README và các ghi chú về nguồn giá. Làm rõ giá và giao dịch dùng cho dự báo bản đầu, tin kinh tế và chính trị dùng cho bản tin. CSV lịch sử và dữ liệu mẫu chưa được tải hay tạo.

- **2026-11-29** · Cập nhật yêu cầu dự báo gửi khách hàng để kết hợp dữ liệu PAXG/USDT, kinh tế và chính trị ngay trong bản đầu. Đồng bộ spec, kế hoạch, checklist 40 việc và bộ khung theo ba agent tin tức, dự báo và rà soát. Tham khảo cách tổ chức luồng dữ liệu và Discord trong Crypto_AI_Project. Phạm vi là dự báo và đối chiếu. Chưa triển khai chức năng.

- **2026-11-29** · Hoàn thành T002–T003. Thêm pyproject.toml, requirements.lock và ba CSV mô phỏng trong data/sample. Pytest chạy đạt hai phép thử mô hình, khóa phụ thuộc cài lại được trong môi trường sạch và bộ CSV đã được kiểm tra theo bảng đối chiếu UTC. Cập nhật checklist và điểm bàn giao sang T004.

- **2026-11-29** · Triển khai T004–T011 gồm cấu hình, SQLite, CSV, đối chiếu, RSS và phân loại tin. Thêm kiểm thử offline và lệnh phát lại vào README. Chỉ rà soát tĩnh theo yêu cầu, chưa chạy app, pytest, RSS hay LLM. T009 còn bước xác nhận SC-004 của người dùng.

- **2026-11-29** · Sửa README bước phát lại và truy vấn SQLite. Cả hai khối tự đặt cùng đường dẫn trong TEMP và bước truy vấn kiểm tra tệp trước khi mở. Lệnh trước đó thiếu biến đường dẫn trong phiên PowerShell của người dùng nên SQLite đã mở chuỗi SQL làm tên tệp. T009 vẫn chờ người dùng xác nhận kết quả phát lại.

- **2026-11-29** · Thêm notebooks/phase2_replay.ipynb để chạy thử giai đoạn 2 từ VS Code. Cài ipykernel trong `.venv`, thêm nhóm phụ thuộc notebook và khóa lại, giữ nguyên 24 phiên bản đã có. Đã kiểm tra phụ thuộc và cấu trúc notebook, để người dùng tự chạy các ô.

- **2026-11-29** · Xác nhận `.venv`, `Scripts/python.exe`, ipykernel và các extension VS Code có trên máy. Thêm `.vscode/settings.json` với đường dẫn mặc định tới thư mục `.venv` và bổ sung cách làm mới danh sách kernel trong README. Chưa chạy notebook.

- **2026-11-29** · Xác nhận người dùng đã chạy notebook giai đoạn 2. Đầu ra lưu có 12 dự báo đã chấm, 1 đang chờ, 13 dòng khớp bảng đối chiếu và 16 kiểm thử pytest đạt. Đánh dấu T009 và chuyển điểm tiếp tục sang T012. Không chạy lại notebook.

- **2026-11-29** · Hoàn thành T012–T025. Thêm tạo đặc trưng giá và tin theo mốc, agent dự báo, huấn luyện, phát lại, Spot REST, gửi Discord và lịch live. Tải CSV giá, chuẩn hóa CSV tin và lưu báo cáo mô hình. Sửa URL RSS Hội đồng EU. Cập nhật notebook, README, checklist và hướng dẫn T026. Chạy 31 kiểm thử ngoại tuyến, kiểm tra CSV và artifact, xác minh yêu cầu công khai Binance và bốn RSS. Đã rà cú pháp notebook. Chưa chạy vòng live, chưa gọi LLM thật và chưa gửi Discord.

- **2026-11-29** · Đọc đầu ra notebook giai đoạn 3 do người dùng chạy. Xác nhận 12 tin mới, 12 dự báo đã chấm, 0 tin trùng và 31 ca pytest đạt. Cập nhật checklist và điểm tiếp tục sang T027. T026 còn chờ thử Discord và SC-002.

- **2026-11-29** · Thêm ô gửi một dự báo mô phỏng tới Discord test trong notebooks/phase3_replay.ipynb. Ô mặc định tắt, nhận webhook qua ô nhập được che và hiển thị ID tin nhắn. Cập nhật README.md và tests/README.md. Kiểm tra tĩnh JSON, cú pháp Python và đầu ra phát lại đã lưu. Chưa gửi Discord.

- **2026-11-29** · Xác nhận đầu ra do người dùng chạy trong notebooks/phase3_replay.ipynb có ID tin mẫu từ Discord. Đưa `SEND_DISCORD_TEST` về `False`, giữ đầu ra đã lưu và cập nhật trạng thái T026 trong tests/README.md và tasks.md. Còn chờ thử luồng live và SC-002.

- **2026-11-30** · Thêm .gitignore cho môi trường Python, cache, tệp cấu hình và cơ sở dữ liệu cục bộ, cùng tệp có tên bắt đầu bằng câu SQL do SQLite CLI tạo. Đối chiếu Git xác nhận quy tắc áp dụng cho 24 tệp .pyc và một tệp SQLite đã được commit. Người dùng sẽ gỡ các mục này khỏi Git bằng `git rm --cached` để giữ bản cục bộ. Chưa stage, commit hay push.
