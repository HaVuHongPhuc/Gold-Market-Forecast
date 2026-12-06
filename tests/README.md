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
