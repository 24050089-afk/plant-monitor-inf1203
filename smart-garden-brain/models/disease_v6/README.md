# Phân vùng lá bất thường V6

Dùng thử ngoại tuyến trong smart-garden-brain. Trọng số chỉ dùng cho lớp 0 diseased với mô hình hỗ trợ riêng như trong Vision. Không dùng V6 để nhận dạng quả, suy đoán tác nhân bệnh hay tự kích hoạt thiết bị. Cấu hình đang chạy chưa thay đổi.

Chạy từ thư mục smart-garden-brain bằng PowerShell

```
.venv-train\Scripts\python.exe training/preview_disease_v6.py
.venv-train\Scripts\python.exe training/preview_disease_v6.py "datasets/disease_v6/test/images/0_cc_2802.jpg"
```

Ảnh mặc định ở datasets/disease_v6/preview.jpg, ảnh tự chọn ở custom.jpg. Trái là V3 từ 0,65. Phải là V6 từ 0,55 màu đỏ và các vùng cần xem thêm từ 0,20 đến dưới 0,55 màu vàng. Hai số lần lượt đếm vùng đỏ và vàng. Điểm mô hình không phải xác suất cây mắc bệnh.

## Dữ liệu

Đã đối chiếu danh mục 15.770 mặt nạ COCO với kiểm tra tự động trước đây. Chỉ xem trực tiếp vùng cắt của 40 khung hình, giữ 82 vùng trong 18 ảnh học, 32 vùng trong 7 ảnh xác thực và 25 vùng trong 4 ảnh thử ở cuối chuỗi. Danh sách giữ trong training/train_disease_v6.py theo thứ tự trái sang phải. Tách thời gian, bỏ ảnh CC có tương quan ảnh xám thu nhỏ trên 0,90 với nhóm khác. Cùng cây có thể lặp lại cùng lá. Không có ảnh trùng SHA256 giữa tập học V6 và các phần đánh giá V3. Kiểm tra hình học lớp 0 đạt trên ba phần V6. Nhãn có thể thiếu hoặc nhầm do bóng và phản sáng.

196 ảnh học riêng biệt, tăng tần suất ảnh camera và CC thành 266 lượt mỗi vòng. Khởi tạo từ V3, 16 vòng ở 512 px, chọn trọng số trên 91 ảnh. Chỉ huấn luyện lớp 0. Dùng ảnh mờ, nén, nhiễu nhẹ trong lúc học. Mặt nạ bao quanh lá, không đo riêng diện tích vết đốm.

## Đánh giá

report.json lưu kết quả ghép từng vùng một lần theo thứ tự điểm giảm dần với IoU từ 0,50 trên lưới 384 × 384. Dùng tiền xử lý disease_input. Nhóm blur mô phỏng giảm kích thước, làm mờ và nén JPEG. Ảnh low không tạo phát hiện. Các nhóm proxy thiếu nhãn bệnh, chưa xác nhận khỏe. Không diễn giải số khung hình dương tính thành số lần báo động theo thời gian.

baseline là V3 640 px ở 0,65. selected là mức rà soát V6 0,20 được chọn bằng F2 trên xác thực (40% CC, 40% V3, 10% mỗi nhóm làm mờ, tối đa 5% ảnh proxy dương tính). So sánh 512, 640 và 800 px. strict giữ 0,65. balanced là phân tích bổ sung ở 0,55 sau khi đã xem kết quả hai mức kia. Không coi đây là thử nghiệm độc lập mới. test_review.csv so baseline và selected. old_tuned là V3 chọn lại ngưỡng.

| Nhóm kiểm tra | V3 0,65 | V6 0,55 | V6 0,20 |
|---|---|---|---|
| Khớp trên 1.285 vùng cũ | 933 | 1.001 | 1.148 |
| Vùng dư trên ảnh cũ | 121 | 162 | 477 |
| Khớp trên 25 vùng CC chụp xa | 0 | 9 | 11 |
| Vùng dư trên CC | 0 | 2 | 10 |
| Khớp trên 3 lá giữa ảnh camera | 3 | 3 | 3 |
| Khớp trên 1.285 vùng cũ làm mờ | 714 | 833 | 1.036 |

Ở 0,55 không có phát hiện trong 294 ảnh proxy V3 đủ nét và 28 ảnh camera không gắn nhãn bệnh. 10 ảnh proxy V3 bị chặn vì thiếu nét. Chưa thử trên cây khác, camera trực tiếp hoặc cảnh báo liên tiếp. Ưu tiên bổ sung góc chụp xa và xác nhận thủ công các lá bị bỏ sót trước khi triển khai.
