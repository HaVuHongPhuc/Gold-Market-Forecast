# Đặc tả tính năng dự báo giá PAXG/USDT ngắn hạn

**Ngày tạo** 29/11/2026  
**Trạng thái** Bản nháp

Giúp người theo dõi cặp PAXG/USDT trên thị trường giao ngay Binance nắm xu hướng giá trong 15 phút tới qua dự báo kết hợp dữ liệu giao dịch, thông tin kinh tế và diễn biến chính trị. Dự báo và tin mới đáng chú ý được gửi trong một kênh nhắn tin. Nhóm đồ án cần xem mỗi dự báo khớp với kết quả thực tế ra sao, nhận ra lỗi lặp lại và có căn cứ để quyết định khi nào nên cập nhật cách dự báo.

## Tình huống người dùng và cách kiểm tra

### P1 · Người theo dõi nhận dự báo mỗi 5 phút

Người theo dõi mở kênh chung để xem xác suất giá đóng cửa PAXG/USDT sẽ cao hơn sau 15 phút. Dự báo xét cả dữ liệu giao dịch và bối cảnh kinh tế, chính trị đã có tại thời điểm phát hành. Có thể trình diễn bằng một phiên phát lại có dữ liệu giá và tin.

1. **Khi** có giá đóng cửa mới của một kỳ 5 phút, **người theo dõi thấy** một dự báo với giờ giá gốc, giờ đích và xác suất tăng. Ví dụ, dự báo từ giá đóng cửa lúc 10:00 cho biết xác suất giá đóng cửa lúc 10:15 sẽ cao hơn.
2. **Khi** dữ liệu của một kỳ xuất hiện lần nữa, **người theo dõi vẫn thấy** tối đa một dự báo cho kỳ đó.
3. **Khi** giá mới đến trễ, **người theo dõi chỉ nhận** dự báo nếu mốc đích vẫn còn ở tương lai.
4. **Khi** nguồn tin đã được kiểm tra, **người theo dõi thấy** bối cảnh liên quan kèm nguồn nếu có. Một kỳ nguồn hoạt động bình thường và không có sự kiện mới vẫn đủ điều kiện để dự báo.

### P2 · Người theo dõi đọc bản tin mỗi giờ

Người theo dõi xem nhanh tin kinh tế và chính trị có liên quan đến thị trường vàng, rồi mở bài gốc khi cần. Có thể kiểm tra chức năng này bằng một tập bài mẫu có bài liên quan, bài không liên quan và bản sao của cùng một bài.

1. **Khi** trong giờ có tin mới liên quan, **người theo dõi nhận** một bản tin ngắn. Mỗi ý tóm tắt có liên kết bài gốc và giờ đăng.
2. **Khi** một bài xuất hiện nhiều lần, **bản tin chỉ nhắc** đến bài đó một lần.
3. **Khi** cả giờ không có tin mới liên quan, **kênh giữ** bản tin gần nhất với giờ tổng hợp ban đầu.

### P3 · Nhóm đồ án rà soát sai số và quyết định có cập nhật hay không

Nhóm xem báo cáo nội bộ hằng ngày để nhận ra những trường hợp dự báo thường sai. Có thể kiểm tra luồng này bằng một tập dự báo đã lưu, đi kèm giá thực tế và dữ liệu mẫu để so sánh hai phiên bản dự báo.

1. **Khi** có giá ở mốc dự báo, **nhóm xem được** dự báo ban đầu và kết quả tăng hoặc không tăng của mốc đó. Khi chưa có giá đúng mốc, bản ghi hiển thị trạng thái chờ.
2. **Khi** kết thúc ngày rà soát, **nhóm nhận** báo cáo số dự báo đã chấm, số chưa có kết quả và những nhóm dự báo có sai số đáng chú ý, kèm số mẫu của từng nhóm.
3. **Khi** đã đủ dữ liệu mới để thử huấn luyện lại, **nhóm nhận** kết quả so sánh phiên bản thử với phiên bản hiện tại trên cùng một giai đoạn kiểm tra về sau. Nhóm duyệt trước khi phiên bản mới được dùng để gửi dự báo.

### Trường hợp cần xử lý

- Khi thị trường nghỉ hoặc thiếu giá mới, dự báo gần nhất vẫn giữ thời điểm phát hành ban đầu. Hệ thống tiếp tục đăng khi lại có kỳ đủ dữ liệu và mốc đích còn ở tương lai.
- Giá ở mốc đích bằng giá gốc được tính là **không tăng**. Dự báo thiếu giá đúng mốc được ghi riêng khi tổng hợp sai số.
- Khi không xác minh được dữ liệu của một nhóm nguồn tin, dự báo kỳ đó ở trạng thái chờ. Nếu nguồn phục hồi trước mốc đích, hệ thống có thể đăng dự báo. Kỳ đã hết hạn được bỏ qua.
- Bản tin của một giờ chỉ xét các bài đã được hệ thống nhận trước lúc tổng hợp. Một bài đăng trễ có thể xuất hiện trong bản tin tiếp theo.
- Báo cáo rà soát ghi rõ số lượng mẫu nếu một nhóm có ít kết quả để đánh giá.

## Yêu cầu

### Yêu cầu chức năng

- **FR-001** · Với mỗi kỳ 5 phút đủ dữ liệu giao dịch và tình trạng nguồn kinh tế, chính trị đã được xác minh, khi còn trước mốc đích, hệ thống phải đăng một dự báo vào kênh chung đã chọn. Khi xử lý lại cùng kỳ, hệ thống giữ nguyên bài đã đăng.
- **FR-002** · Mỗi dự báo phải nêu tên thị trường, giờ của giá gốc, giờ đích sau 15 phút và xác suất giá tăng.
- **FR-003** · Hệ thống phải giữ lại dự báo như đã gửi cùng phiên bản đã tạo ra nó, để nhóm đối chiếu được sau này.
- **FR-004** · Trợ lý phân tích tin phải cập nhật tin kinh tế và chính trị để phục vụ dự báo trước khi đến mốc đích. Mỗi giờ, trợ lý đăng một bản tin nếu có nội dung liên quan. Mỗi ý phải ghi giờ đăng và dẫn được về bài gốc. Bài đã tóm tắt chỉ xuất hiện lại khi có thông tin mới đáng kể.
- **FR-005** · Hệ thống phải dùng giá ở đúng mốc đích để xác định kết quả. Bản ghi chưa có giá ở mốc đích ở trạng thái chờ và được loại khỏi phép tính sai số.
- **FR-006** · Trợ lý rà soát phải lập báo cáo nội bộ hằng ngày từ tất cả dự báo đã đối chiếu trong giai đoạn báo cáo. Báo cáo phải nêu số mẫu và chỉ ra sai số đáng chú ý nếu có, chẳng hạn theo phiên giao dịch hoặc nhóm xác suất.
- **FR-007** · Khi nhóm xác nhận đã đủ dữ liệu mới, lần huấn luyện lại phải dùng các mẫu hợp lệ của giai đoạn đã chọn, gồm cả những lần dự báo đúng và sai. Hai phiên bản phải được chấm trên cùng một giai đoạn về sau mà cả hai chưa dùng để huấn luyện. Nhóm phải duyệt trước khi đổi phiên bản dùng để gửi và ghi lại quyết định giữ hay đổi.

- **FR-008** · Trợ lý dự báo phải đưa dữ liệu giao dịch, thông tin kinh tế và chính trị đã có trước thời điểm phát hành vào quy trình tính xác suất. Giữ dấu vết nguồn đã dùng và phân biệt giữa đã kiểm tra nguồn nhưng không có tin mới với nguồn đang gián đoạn. Khi có bối cảnh liên quan để hiển thị, tin dự báo kèm giờ và link nguồn.

### Thông tin chính

- **Dự báo** · Thị trường, giờ của giá gốc, giờ đích, xác suất tăng, phiên bản dự báo, các sự kiện đã dùng và tình trạng nguồn tin.
- **Kết quả thực tế** · Giá ở hai mốc, kết quả tăng hoặc không tăng và trạng thái đã đối chiếu hay đang chờ.
- **Sự kiện kinh tế hoặc chính trị** · Nhóm sự kiện, nguồn, giờ đăng, giờ hệ thống có thể dùng và bản nội dung tương ứng.
- **Bản tin** · Giờ tổng hợp, các ý chính và thông tin để mở từng bài gốc.
- **Báo cáo rà soát** · Giai đoạn xem xét, số mẫu, sai số theo nhóm và đề xuất kiểm tra hoặc cập nhật.

## Tiêu chí thành công

- **SC-001** · Trong một giờ thử có 12 kỳ có giá được cung cấp đúng lúc và nguồn tin đã được kiểm tra, người theo dõi nhận đủ 12 dự báo trước mốc đích. Khi thử cung cấp lại một kỳ, tổng số bài đăng vẫn là 12.
- **SC-002** · Trong buổi thử với ít nhất 5 người, ít nhất 4 người xác định đúng thị trường, giờ đích và xác suất giá tăng trong vòng 30 giây đọc một tin mẫu.
- **SC-003** · Với bộ tin mẫu, mỗi ý trong bản tin mở được đúng bài nguồn và có giờ đăng. Giờ có tin phù hợp sinh một bản tin, giờ không có tin phù hợp sinh 0 bản tin.
- **SC-004** · Tất cả dự báo thử có đủ giá ở hai mốc khớp kết quả tính tay, kể cả mẫu bằng giá. Tất cả mẫu thiếu giá đích xuất hiện trong số liệu đang chờ.
- **SC-005** · Với một đợt huấn luyện lại thử nghiệm, nhóm xem được kết quả của hai phiên bản trên cùng giai đoạn kiểm tra và có thể truy ra quyết định giữ bản hiện tại hoặc duyệt bản mới.

- **SC-006** · Trong ca phát lại có giá, một sự kiện kinh tế, một sự kiện chính trị và một bài đến muộn, từng dự báo ghi đúng các sự kiện có sẵn trước giờ phát hành. Ca nguồn gián đoạn cho thấy kỳ chờ và không xuất hiện dự báo khi đã quá mốc đích. Nhóm xem được bảng so sánh dự báo kết hợp với dự báo chỉ dùng giao dịch trên cùng tập mốc có dữ liệu hợp lệ.

## Giả định

- Bản đầu phục vụ người theo dõi PAXG/USDT trên Binance Spot trong một kênh chung và nhóm đồ án qua báo cáo nội bộ. Múi giờ hiển thị được ghi rõ cho người đọc.
- Bản đầu có ba trợ lý. Trợ lý phân tích tin chuẩn bị thông tin kinh tế và chính trị. Trợ lý dự báo dùng thông tin đó cùng dữ liệu giao dịch để tạo dự báo cho khách hàng. Trợ lý rà soát xem kết quả thực tế và phân tích sai số. Bản tin hằng giờ dùng chung luồng tin đã kiểm tra.
- Nhịp 5 phút áp dụng khi có giá thị trường mới đủ điều kiện. Nhóm có thể dùng một phiên lịch sử để kiểm tra các tình huống trước khi thử với dữ liệu cập nhật.
- Mốc 5 người và 30 giây là tiêu chí đề xuất cho buổi thử khả năng đọc bản tin dự báo.

## Ngoài phạm vi bản đầu

- Dự báo giá vàng giao ngay theo USD, giá vàng nội địa hoặc dự báo ở các kỳ hạn khác.
- Tín hiệu mua bán, quản lý vị thế, giao dịch mô phỏng và đặt lệnh thật.
- Chọn nền tảng nhắn tin cụ thể, mô hình dự báo và cách kết nối dữ liệu. Các quyết định này thuộc phần lập kế hoạch kỹ thuật.
