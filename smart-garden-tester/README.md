# Duyệt ảnh học

Chạy [start-monitor.cmd](../smart-garden-brain/start-monitor.cmd) và mở [Duyệt ảnh](http://127.0.0.1:8766/learning). Sửa lớp, xóa mask sai, vẽ phần còn thiếu rồi bấm **Duyệt ảnh và mask**. Chọn **Loại ảnh** nếu không thể gán nhãn đáng tin cậy.

## Chọn dữ liệu

- Dùng **Lưu khung camera hiện tại** khi cần bổ sung một cảnh mà chế độ tự chọn bỏ sót. Nếu thiếu ảnh gốc, khôi phục đúng tệp `data/images/<mã>.jpg` rồi chọn lại ảnh, hoặc loại bản ghi.
- Bắt đầu với ít nhất 5 ảnh đã duyệt ở mỗi trong hai phiên. Khởi động lại ứng dụng để mở phiên mới. Phiên mới nhất có ảnh đã duyệt được giữ riêng để kiểm tra. Đổi ánh sáng, góc và cây. Hai phiên cùng cây chưa cho biết mô hình dùng tốt trên cây khác.

## Đánh giá ứng viên

Nút thử với bộ gốc chỉ kiểm tra quy trình vì tập test đã được dùng để chọn mô hình. Sau lượt train tối đa 5 phút, xem `data/rounds/<vòng>/comparison.json` và kiểm tra trực tiếp vùng nhận diện. Dùng `train-candidate.cmd` để chạy lâu hơn. Hệ thống không tự thay mô hình bằng `training/candidate/weights/best.pt` trong thư mục vòng.

[Tester phần cứng cũ](legacy/README.md) dùng firmware riêng.
