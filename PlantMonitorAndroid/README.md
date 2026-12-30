# Plant Monitor Android

Trên PC chạy [start-monitor.cmd](../smart-garden-brain/start-monitor.cmd) và giữ cửa sổ mở. Chỉ dùng Wi-Fi tin cậy vì HTTP không mã hóa. Điện thoại chỉ xem, điều khiển trên PC ở cổng 8766.

Cài lần đầu bằng `.\build-debug.ps1` rồi `.\test-device.ps1`. Cắm đúng một điện thoại đã cho phép USB debugging, chạy `.\pair-usb.ps1` cho bản debug. Rút cáp sau khi thấy dashboard. App nhớ kết nối trong vùng riêng. Khi IP hoặc mã thay đổi, chạy lại lệnh ghép nối. Nếu PC có nhiều mạng, thêm `-Address` với IP hiện trên PC. Nếu mất kết nối, kiểm tra IP và Windows Firewall cho cổng 8767 trên mạng riêng.

Chạm ảnh để xem toàn màn hình, nhấn giữ để phóng to, chạm để đóng. Chọn Đổi kết nối để quên máy tính. Nếu không có USB, dùng mục thủ công và mã trong `.lan-token`. Không đưa tệp này vào Git.

App xin quyền thông báo khi kết nối lần đầu. Thông báo gồm dấu hiệu lá bất thường, trái chín, đất khô/nóng/ẩm, lỗi cảm biến/camera và mất kết nối máy chủ. Mỗi cảnh báo chỉ báo một lần đến khi hết rồi xuất hiện lại; cảnh báo từ mô phỏng không gửi thông báo. Khi app đang mở, trạng thái được kiểm tra liên tục. Khi app ở nền, Android kiểm tra định kỳ khoảng 15 phút nếu có mạng; hệ điều hành có thể trì hoãn. Có thể bật/tắt từng nhóm trong Cài đặt thông báo của Android.

## Chuẩn bị máy mới

Tải [Android Command Line Tools](https://developer.android.com/studio/#command-tools). Dùng JDK 17 trở lên và chạy `.\setup-android-tools.ps1 -CommandLineToolsZip "C:\tai-ve\commandlinetools-win-15859902_latest.zip"`. Xem điều khoản SDK trước khi chấp nhận.
