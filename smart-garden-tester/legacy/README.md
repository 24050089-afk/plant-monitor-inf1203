# Bàn thử phần cứng cũ

Dùng riêng cho [SmartGardenTester.ino](SmartGardenTester/SmartGardenTester.ino) trên ESP32-S3. Chạy `python -m http.server 8765 --bind 127.0.0.1` trong thư mục này và mở [bàn thử](http://127.0.0.1:8765) bằng Edge hoặc Chrome.

## Trước khi cấp nguồn

Đối chiếu [sơ đồ đấu nối](../../Docx/So_do_chan_dau_noi_Smart_Garden.docx). MH1 dùng GPIO7 cho đất, MH2 dùng GPIO18. Cảm biến dùng 3V3. Kiểm tra nguồn 5 V ≥ 2 A riêng cho VS của L298N, nối chung GND, tháo jumper ENA và ENB khi dùng PWM. Kiểm tra ống nước, bơm và quạt trước khi thử.

## Nếu không nhận dữ liệu

Với CH343, chọn **USB CDC On Boot Disabled** trong Arduino IDE. Đóng Serial Monitor và Plant Monitor trước khi bấm **Kết nối ESP32**. Chọn đúng cổng CH343. Nếu thiếu HELLO sau khi nạp, nhấn RESET/EN rồi kết nối lại.

Nhấn BOOT để tắt motor. Quan sát trực tiếp quạt, bơm và OLED trước khi đánh dấu kết quả. Kết quả chỉ tồn tại trong phiên tab.
