# Plant Monitor · cây ớt

Chạy `start-monitor.cmd` và mở [Quan sát](http://127.0.0.1:8766/). Chỉ mở một tiến trình để tránh tranh camera và cổng COM. Nếu chưa có `config.json`, sao chép từ `config.example.json`. Khi chỉ xem camera, đặt `esp32_transport` thành `usb` và `serial_port` thành `null`.

## ESP32 qua Wi-Fi

1. Dùng mạng 2,4 GHz cho ESP32. Máy tính và điện thoại phải cùng mạng nội bộ và các thiết bị phải liên lạc được với nhau. Tắt nguồn motor trong lúc ghép nối.
2. Với firmware PlantMonitor có Wi-Fi, nối cổng USB trực tiếp của ESP32-S3, đóng Serial Monitor và mở `setup-wifi.cmd`. Nhập mạng, mật khẩu và IPv4 của máy tính. Chọn **Lưu Wi-Fi vào ESP32**. Mật khẩu được lưu trên bo. Khóa riêng của máy tính nằm trong `.esp32-key`, không chia sẻ tệp này.
3. Chạy lại `start-monitor.cmd`. ESP32 chủ động kết nối TCP tới IP máy tính ở cổng 8768. OLED báo WIFI khi đã xác thực. Kiểm tra số đo và nhãn Wi-Fi trên web. Dùng nguồn riêng phù hợp cho ESP32 nếu bỏ cáp dữ liệu. Không cần cắm lại USB mỗi lần bật.
4. Khi đổi mạng, mật khẩu hoặc IP máy tính, chạy lại bước ghép nối. Có thể đặt trước địa chỉ IP máy tính trên bộ định tuyến. Để quay về kết nối dây, chọn **Về UART**, nối CH343 và kiểm tra `serial_port`.

Chỉ dùng mạng tin cậy. Gói lệnh và dữ liệu dùng HMAC-SHA256 với phiên và thứ tự riêng, không mã hóa nội dung. Nếu OLED báo WAIT PC, kiểm tra IP, khả năng liên lạc giữa các thiết bị và tường lửa cho TCP 8768. Không chuyển tiếp cổng ra Internet. Không có tín hiệu từ máy tính trong khoảng 2,5 giây thì bo tắt motor. Khi phát hiện ngắt kết nối, máy tính trở về chế độ thủ công.

Với UART, Backend gửi PING khoảng mỗi 0,5 giây. Firmware mới tắt motor, dừng gửi số đo và về thủ công khi không nhận PING trong 2,5 giây. Khi số đo gián đoạn, Backend kết nối lại ở chế độ thủ công. Cần dùng Backend và firmware mới cùng nhau để chạy motor qua UART. UART không xác thực nguồn gửi PING.

## Trước khi bật tự động

- Đo ADC khô và ướt trên chính chậu cần tưới. Kiểm tra ống nước và thử từng motor ở chế độ thủ công. Phản hồi ESP32 chỉ xác nhận lệnh, cần quan sát bơm và quạt chạy thật.
- Kiểm tra nguồn VS của L298N, GND chung và jumper ENA/ENB. Tránh nối 5 V vào 3V3. Dùng **Tắt tất cả** hoặc nhấn BOOT trên bo mạch để ngắt motor.
- Trong `config.json`, chọn `soil_gpio` bằng 7 cho mô hình 1 hoặc 18 cho mô hình 2. Khởi động lại web sau khi đổi. OLED ghi M1 hoặc M2. Web và Android hiển thị chân do firmware xác nhận, không tự dò vị trí dây.
- L298N số 2 dùng OUT1–OUT2 cho bơm dinh dưỡng. Khi đã ngắt nguồn motor, tháo jumper ENA, nối ENA với GPIO12, IN1 với GPIO10, IN2 với GPIO11. Tháo các dây ESP32 khỏi ENB, IN3, IN4 và tháo jumper ENB để kênh B không chạy. GPIO8/9 dành cho I²C của OLED, AHT20 và BH1750. Giữ nguyên L298N số 1.
- Nạp firmware PlantMonitor cho ESP32-S3 khi đã cô lập nguồn motor. Nếu chưa có firmware hỗ trợ, nút dinh dưỡng bị khóa. Kiểm tra chiều bơm và lưu lượng với nước trước khi dùng dung dịch. Nút dinh dưỡng chỉ chạy thủ công 2 giây, cách nhau ít nhất 10 giây, không chạy đồng thời với motor khác. Giữ `nutrient_pump_enabled=false` để cấm tự châm. App chỉ hiển thị trạng thái do ESP báo, không đo lưu lượng.
- `start-monitor.cmd` cũng mở API chỉ xem cho [Android](../PlantMonitorAndroid/README.md) trên cổng 8767 khi có mạng nội bộ. Chỉ dùng mạng tin cậy. Nếu máy tính chưa có mạng, web vẫn chạy. Mở lại sau khi kết nối Wi-Fi để dùng điện thoại.

## Đọc kết quả

Số trái chỉ tính trong khung hình hiện tại. Không suy ra sản lượng cả vụ. Nhãn bệnh là dấu hiệu cần kiểm tra cây thật, không xác định loại bệnh. Không thấy cảnh báo cũng chưa đủ kết luận cây khỏe. Xem [giới hạn trên cây mới](docs/reports/CAMERA_LEAF_ADAPTATION_2026-12-17.md).

Đọc ngưỡng thực trong `config.json`. Khi `healthy_enabled` tắt, lá khỏe không hiện trên camera. Ảnh thiếu chi tiết sẽ tạm ngừng nhận diện và xóa chuỗi bằng chứng cũ. Ảnh hơi mờ được tăng nét riêng cho mô hình lá bệnh. Đây là ước lượng theo độ tương phản, có thể nhầm vùng ít họa tiết với ảnh mờ.

## Mô phỏng tình huống

Chọn **Mô phỏng tình huống** để giữ camera trực tiếp. Khi chọn một tình huống, cảm biến ảo tăng dần trong 30 giây từ số đo ESP gần nhất tới mức kịch bản và được đưa qua `Brain` cùng bộ điều khiển tự động; bơm/quạt thật có thể chạy theo ngưỡng và các giới hạn xung/cooldown sẵn có. Thiết bị chỉ tự chạy khi ESP sẵn sàng và xác nhận motor đã dừng. **Thoát mô phỏng** gửi lệnh dừng, chuyển về thủ công và khôi phục hiệu chuẩn; nếu trình duyệt mất heartbeat quá 10 giây, bộ điều khiển cũng tự dừng và về thủ công. Số đo mô phỏng không được ghi vào lịch sử cảm biến.

Tự thu thập ảnh đã tắt. Khi cần phân tích, chọn **Tải ảnh gốc** ở mục Quan sát. Giữ vài ảnh rõ và mờ cùng góc, ghi khoảng cách, ánh sáng và vị trí lá bị bỏ sót. Tệp PNG tải về không có lớp màu và không đi vào hàng đợi học. [Công cụ duyệt cũ](../smart-garden-tester/README.md) vẫn giữ dữ liệu trước đây.

## Kiểm tra thay đổi

Các bộ ảnh nằm trong [datasets/](datasets/), mô hình khởi tạo trong [models/](models/) và kết quả train trong [runs/segment/](runs/segment/). Nhật ký được chia thành [giám sát](logs/monitor/) và [huấn luyện](logs/training/).

Chạy `.\check.cmd` trong thư mục này. Khi máy chủ đang mở, chạy `node tests/dashboard_browser.mjs` với Edge hoặc Chrome. Dùng Python trong `.venv-train` để chạy các lệnh `-m training.<tên_module> --help`. Báo cáo cũ phản ánh cấu hình tại ngày đo.
