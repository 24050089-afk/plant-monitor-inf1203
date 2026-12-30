# Plant Monitor INF1203

Mã nguồn hệ thống quan sát và hỗ trợ chăm sóc cây ớt của Nhóm 1. Dự án gồm backend Python, giao diện web, firmware ESP32-S3, ứng dụng Android và công cụ xử lý dữ liệu ảnh.

| Thư mục | Nội dung |
| --- | --- |
| `smart-garden-brain/` | Backend, web HMI, điều khiển, logic mờ, xử lý ảnh, firmware ESP32 và bài kiểm tra |
| `PlantMonitorAndroid/` | Ứng dụng Android đọc dữ liệu và nhận thông báo |
| `LeafAnnotationStudio/` | Công cụ gán nhãn ảnh lá |
| `smart-garden-tester/` | Giao diện xem và đối chiếu kết quả thử nghiệm |

Xem hướng dẫn cài đặt và sử dụng trong [README backend](smart-garden-brain/README.md) và [README Android](PlantMonitorAndroid/README.md). Cấu hình backend bắt đầu từ [`config.example.json`](smart-garden-brain/config.example.json); các giá trị và đường dẫn cảm biến phải được chỉnh theo thiết bị thật. Chạy kiểm tra mã bằng `smart-garden-brain/check.cmd` trên Windows.

Kho mã nguồn công khai không chứa ảnh cá nhân, bộ dữ liệu huấn luyện, trọng số AI, bản build, báo cáo nộp hoặc thông tin ghép nối thiết bị. Cần cung cấp trọng số mô hình và dữ liệu hợp lệ riêng để chạy đầy đủ chức năng nhận diện. Không tải `.esp32-key`, `.lan-token`, `config.json` hoặc `local.properties` lên GitHub.
