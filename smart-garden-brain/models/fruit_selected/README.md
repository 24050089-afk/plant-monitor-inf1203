# V5 · Đếm ớt xanh và ớt chín

Đây là một bộ trọng số YOLO26n Detection. Dùng predict.py để áp dụng cấu hình đã chọn và gộp khung. Có thể sao chép cả thư mục. Không dùng thay trực tiếp mô hình phân vùng của Smart Garden.

## Chạy từ E:\TestSauBenh\smart-garden-brain

Dùng môi trường .venv-train có sẵn (Python 3.12, Ultralytics 8.4.230, PyTorch 2.11.0, OpenCV, NumPy). Giải nén nếu nhận qua ZIP. Chọn tên ảnh đầu ra chưa tồn tại. Mỗi lệnh in JSON chứa số quả xanh, số quả chín và tọa độ pixel.

~~~powershell
.\.venv-train\Scripts\python.exe models\fruit_selected\predict.py datasets\fruit_v5\challenge\images\2789.jpg --wide --output ket_qua.jpg
~~~

Thay đường dẫn ảnh bằng ảnh cần kiểm tra. Bỏ --wide khi chụp gần. Thêm --device cpu nếu không có GPU. Dùng --wide khi chụp từ xa và quả nhỏ. Cả hai chế độ dùng cùng best.pt. Ảnh có chiều rộng dưới 1200 pixel hoặc thấp hơn ô quét chỉ chạy toàn ảnh. Chạy trực tiếp tệp PT không có bước quét bổ sung.

## Kết quả và giới hạn

- V5 dẫn đầu 288 cấu hình với F1 trung bình hai lớp 87,75% trên 45 ảnh xác thực, 800 px, ngưỡng 0,30 và IoU 0,5. settings.json lưu chỉ số của bước chọn trên ảnh toàn cảnh, không phải điểm kiểm tra.
- Khi chạy predict.py, ảnh thường dùng ô 704 px, ngưỡng 0,45 cho quả xanh bổ sung. Ảnh xa dùng ô 480 px, ngưỡng 0,25. Ô được đưa vào mô hình ở kích thước 608. Quét nhiều ô tăng thời gian xử lý. Chưa thử trực tiếp bằng camera thật trong lần này.
- Trên 34 ảnh kiểm tra cũ, chế độ thường đạt F1 79,96%, đếm đúng tổng số quả trên 20 ảnh. Trên 11 ảnh góc rộng, --wide đạt F1 74,01%, đếm đúng tổng trên 1 ảnh. Trên 5 ảnh camera cũ, F1 32,50%. Có thể đếm sót quả xanh hoặc tách một quả đỏ bị che thành hai quả.
- Đã xem điểm các tập này khi phát triển quét ô, vì thế các con số là kết quả kiểm tra nội bộ. Chưa xác nhận độ chính xác trên cây và buổi chụp độc lập mới. Mô hình không xác định giống, độ an toàn thực phẩm hay bệnh cây.
- Báo cáo và ảnh đối chiếu nằm trong datasets/fruit_v5. Dữ liệu gồm ảnh của chủ cây, lô cc và ảnh ot-pagnr v1 đã cắt, chuyển nhãn từ baos-workspace-wum2v, https://universe.roboflow.com/baos-workspace-wum2v/ot-pagnr/dataset/1 theo CC BY 4.0 https://creativecommons.org/licenses/by/4.0/ . Xem điều khoản nguồn trước khi phân phối.
