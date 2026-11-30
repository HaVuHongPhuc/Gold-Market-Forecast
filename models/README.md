# Mô hình đã huấn luyện

Ngày 29/11/2026, đã huấn luyện bốn ứng viên và so với tỷ lệ tăng trong tập huấn luyện. Toàn bộ dùng 4 giai đoạn kiểm tra tiến dần theo thời gian, tổng cộng **41.932 mốc chung** từ 06/07 đến 28/11/2026 UTC. Mỗi lần chia, mọi mẫu huấn luyện đều có giờ đích sớm hơn mốc đầu của tập kiểm tra. Trong nhóm **Có tin** có 6.633 mốc với ít nhất một sự kiện hợp lệ trong 24 giờ. [Báo cáo JSON và phiên bản](market-news-v1-bf07d2b844f5.json)

| Mô hình | Brier · Tất cả | Balanced accuracy · Tất cả | Brier · Có tin | Balanced accuracy · Có tin |
| --- | ---: | ---: | ---: | ---: |
| Tỷ lệ tăng của tập huấn luyện | 0.24974 | 0.50000 | 0.24990 | 0.50000 |
| Logistic Regression 5 phút | 0.24941 | 0.50813 | 0.24960 | 0.50969 |
| LightGBM giá 5 phút | **0.24852** | 0.51011 | **0.24854** | 0.51111 |
| LightGBM giá 5, 15, 60 phút | 0.24877 | **0.51287** | 0.24884 | **0.52219** |
| LightGBM đa khung và hai nhóm tin | 0.24887 | 0.51212 | 0.25020 | 0.50620 |

Brier score càng thấp càng tốt. Balanced accuracy dùng ngưỡng xác suất 0,5. Báo cáo JSON có số mẫu, số mẫu giá tăng, kết quả theo nguồn sự kiện và từng giai đoạn kiểm tra. Các file `.pkl` chứa mô hình của lần huấn luyện cuối, chỉ tải những file do nhóm tạo.

LightGBM khung 5 phút có Brier score thấp nhất trên toàn bộ tập kiểm tra và nhóm có sự kiện. Bộ kết hợp hiện có Brier score cao hơn cả bản đa khung chỉ dùng giá và bản 5 phút. [Ứng viên kết hợp để chạy kênh test](lightgbm-combined-market-news-v1-bf07d2b844f5.pkl)

Lịch sử tin bao phủ các danh mục đã ghi, với độ trễ nhận và xử lý giả lập. Phiên bản này chỉ dùng cho nghiên cứu và thử nghiệm nội bộ. [Phạm vi dữ liệu và điều khoản sử dụng](../data/README.md)
