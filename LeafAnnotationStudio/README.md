# Leaf Annotation Studio

Mở `start.bat`. Lần cài đầu cần mạng. Chép ảnh vào `project/images/` rồi bấm **Nạp lại ảnh**, hoặc dùng camera ở tab **Chụp ảnh**. Trong **Gán nhãn**, chọn lớp và nhấp ít nhất ba điểm. Nhấp lại gần điểm đầu để khép và lưu mask.

## Sửa đường bao

Chuột phải khi vẽ để bỏ điểm cuối. Với mask đã lưu, kéo điểm để di chuyển, nhấp đúp cạnh để thêm điểm hoặc chuột phải vào điểm để xóa. Lăn chuột để phóng to và giữ nút giữa để kéo ảnh.

Chỉ vẽ vùng nhìn thấy. Một lá `healthy` chưa đại diện cho cả cây. Nhãn `diseased` không xác định nguyên nhân.

## Xuất dữ liệu

**Xuất YOLO** cập nhật `source/images/` và `source/labels/`. Giữ `.leaf_export_manifest.json` để ứng dụng biết bản xuất nào có thể xóa khi bỏ mask. Sao lưu `project/annotations.json` cùng ảnh gốc trước khi di chuyển dự án.

Đối chiếu ID với `source/data.yaml`. Cần chuyển đổi nhãn cũ 0–7 trước khi trộn. Chia tập theo cây để tránh đưa ảnh của cùng một cây vào cả train và kiểm tra.
