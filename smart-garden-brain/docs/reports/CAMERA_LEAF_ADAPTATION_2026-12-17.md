# Bổ sung ảnh camera cho lá bệnh · 17/12/2026

Trên ảnh gốc camera ngày 16/12, mô hình v3 thường khoanh các lá sẫm phía dưới nhưng bỏ sót lá lớn có mảng trắng ở giữa khung. Ở 960 px, ba ảnh kiểm tra chụp sau tập train chỉ cho điểm 0,010–0,362 trên lá giữa khung, thấp hơn ngưỡng cảnh báo 0,5 khi đó. Tăng độ phân giải và chia ảnh thành ô không giải quyết được lá này.

`training/prepare_camera_adaptation.py` tạo `dataset_camera_adaptation_v1` từ 8 ảnh camera trước 16:33 có đường bao gần đúng được kiểm tra bằng mắt quanh lá lớn, 800 ảnh lấy mẫu từ tập v3 và 3 ảnh camera sau 16:35 giữ riêng. Mỗi ảnh camera train được lặp 20 lần trong danh sách train. Ba ảnh giữ riêng cùng cây và góc quay nên chỉ đo khả năng thích nghi tại camera này, không phải khả năng tổng quát sang cây khác. Ảnh camera còn nhiều lá không được gán nhãn; đây là một giới hạn của lượt fine tune.

Train từ weights v3 trong 8 epoch ở 640 px, batch 4, AdamW và learning rate đầu 0,0005. Checkpoint `best.pt` đạt mask mAP50–95 validation **0,565**. Trên tập test v3 ở 512 px, kết quả giảm nhẹ từ **0,5484** xuống **0,5438**. Riêng lớp `diseased` trên test đạt **0,5990**.

| Phép kiểm tra | V3 ban đầu | Bản học thêm |
| --- | ---: | ---: |
| Lá giữa khung trên 3 ảnh camera giữ riêng, ngưỡng 0,5 và mask IoU ≥ 0,3 | 0/3 | **3/3** |
| Điểm của lá giữa khung | 0,010–0,362 | **0,856–0,900** |
| Ảnh camera ngày 11/12 không có nhãn bệnh bị cảnh báo ở ngưỡng 0,5 | 0/28 | **0/28** |
| Test v3 ở 960 px, ngưỡng 0,65: ảnh bệnh được cảnh báo | 124/124 | **124/124** |
| Test v3 ở 960 px, ngưỡng 0,65: ảnh v2 không có nhãn bệnh bị cảnh báo | 0/304 | **0/304** |

Ảnh holdout cuối được xem trực quan: mask `diseased` phủ đúng lá lớn, điểm 0,856. `config.json` nay trỏ đến `runs/segment/runs_ot_v3_camera_adaptation/chili_seg/weights/best.pt` (SHA-256 `C2DB602910291E2F89FC8176A91644383D1E503D7B3E08CC6EFEE9FBFE4B0B58`). Mô hình 5 lớp cũ tiếp tục nhận lá khỏe/quả/hoa; ngưỡng cảnh báo bệnh đặt lại 0,65. Bơm dinh dưỡng và chế độ tự động vẫn tắt. `check.cmd` đạt 46/46 test.

Giới hạn chính: ảnh train và holdout đều là các khung gần nhau của cùng một lá, nên kết quả 3/3 không chứng minh mô hình nhận được dạng bệnh tương tự ở cây khác hay sau khi đổi camera. Cần ảnh đã duyệt từ buổi quan sát khác trước khi dùng cảnh báo để quyết định tác động phần cứng.
