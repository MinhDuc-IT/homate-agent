# Cài đặt, hệ thống và hoạt động

## Tài khoản và cài đặt

Cài đặt gồm **Tài khoản & thành viên**, **Nhà & thiết bị**, **Trợ lý & giọng nói**, **Hệ thống**, **Lịch sử hoạt động**. Admin có thêm mục **Dữ liệu mô phỏng**. Không có công tắc push/email giả, sao lưu/khôi phục, phiên bản giả, kiểm tra cập nhật hay xác thực hai lớp giả.

Mỗi người sửa được tên, email, số điện thoại của mình. Đổi PIN yêu cầu PIN hiện tại, PIN mới khác PIN cũ và nhập lại khớp. PIN gồm đúng 4 chữ số; UI có hiện/ẩn. Backend kiểm tra PIN hiện tại và cập nhật trong cùng transaction. Admin vẫn quản lý thành viên và đặt lại PIN qua chức năng riêng. Đổi PIN chưa thu hồi mọi access token đang tồn tại; không có trang quản lý phiên đăng nhập.

## Hub trống và nhà đang phục vụ

Mặc định `DEMO_SEED_ON_START=false`. Hub/database mới không tự thêm nhà demo: trang đăng nhập hiển thị tạo nhà đầu tiên, tạo admin và kích hoạt nhà. Endpoint này chỉ hoạt động khi chưa có nhà, được khóa transaction để tránh tạo hai nhà đầu tiên. Bước khởi tạo cần được thực hiện bởi người sở hữu hub trên mạng tin cậy; chưa có mã ghép nối vật lý.

Đăng nhập hằng ngày hiển thị nhà đang hoạt động, chọn thành viên và PIN. Đăng xuất chỉ kết thúc phiên giao diện, không dừng worker, lịch hoặc MQTT. Admin tạo thêm hồ sơ nhà trong **Hệ thống**. Đổi nhà kết nối là thao tác riêng: chọn nhà đích, admin nhà đích, PIN rồi xác nhận. Cả quyền admin nhà hiện tại và thông tin admin nhà đích đều được backend kiểm tra. Chuyển xong, các phiên cũ mất hiệu lực. Không tự chuyển nhà chỉ vì chọn một mục ở màn hình đăng nhập.

Để nạp nhà demo trên database trống:

```bash
docker compose exec backend python -m homate.seed_demo
docker compose restart backend
```

Lệnh không được dùng để chèn nhà demo vào hub đã có nhà cá nhân. Không xóa volume hiện có để thử hub trống; dùng database riêng. Cờ seed khởi động chỉ dành cho môi trường thử nghiệm, mặc định tắt.

## Trạng thái hệ thống

Backend kiểm tra health AI, STT/TTS local và RAG với timeout 2 giây, đồng thời đọc kết nối MQTT broker. Không gọi LLM hoặc sinh âm thanh cloud để kiểm tra nên không tạo phí provider. Health phản hồi không chứng minh model đã load, API key hợp lệ hay còn quota. Màn hình ghi rõ giới hạn này; AI chưa cấu hình key và Gemini TTS đã lưu key được hiển thị riêng, không trả credential cho frontend.

## Hoạt động và thông báo

- `activity_events` lưu kết quả gửi lệnh thiết bị và chạy lịch từ khi triển khai migration `0012`. Không backfill hoặc suy đoán người thực hiện của các lệnh cũ.
- Lệnh được ghi cùng transaction với receipt thành công/thất bại, bao gồm actor, nguồn giao diện/agent/lịch/hệ thống, thiết bị, trạng thái yêu cầu, trạng thái được xác nhận và mã lỗi.
- Đề xuất/chờ xác nhận không tạo hoạt động thành công. Mỗi bước thực thi trong chuỗi có receipt riêng; đây chưa phải audit log đầy đủ cho mọi CRUD tài khoản, tài liệu hay cấu hình.
- Thông báo được tạo khi lệnh thất bại, lịch chạy lỗi hoặc thiết bị MQTT mất kết nối. Không tạo thông báo cho mọi lệnh thành công.
- Worker bắt đầu quan sát MQTT sau 35 giây để chờ heartbeat đầu tiên; kiểm tra mỗi 5 giây. Trạng thái trước được lưu trong `device_presence`, không lặp thông báo khi thiết bị vẫn offline. Sau khi online rồi offline lại, đó là một sự kiện mới.
- `notification_reads` lưu đã đọc theo từng người. Các API đọc và đánh dấu giới hạn theo nhà đang hoạt động. Giao diện cập nhật qua WebSocket, tải lại khi kết nối lại và kiểm tra bổ sung mỗi 30 giây.
- Lịch sử tải 50 bản ghi mỗi lần và có xem cũ hơn. Chưa làm tìm kiếm nâng cao, chính sách lưu trữ hoặc thông báo email/push.

Dấu cộng trên header mở thêm nhanh: thêm thiết bị, tạo kịch bản, tạo lịch. Chỉ admin nhìn thấy các mục này. Chuông mở danh sách sự kiện thật và số chưa đọc thật.

## Kiểm tra

Các test backend nằm trong `test_operations.py`, `test_empty_hub.py`, `test_homes.py`. `test_home_lifecycle.py` tạo PostgreSQL tạm, chạy backend/Vite riêng và tự dọn tài nguyên:

```bash
.venv/Scripts/python.exe tools/test_home_lifecycle.py
.venv/Scripts/python.exe tools/test_home_lifecycle.py --empty
```

Hai chế độ kiểm tra nhà demo/chuyển nhà và hub trống/hồ sơ/đổi PIN. Không gọi cloud LLM/TTS hoặc thay đổi nhà đang dùng. Các test có dữ liệu mẫu bật seed một cách tường minh, không thay đổi mặc định sản phẩm.

### Kết quả xác minh 18/12/2026

- Regression backend: 176 test qua. Sau các chỉnh sửa cuối, nhóm kiểm tra chuyên biệt mới nhất qua 10/10 test; hai nhóm có phần trùng nhau, không cộng thành tổng số test riêng biệt.
- Playwright: chế độ có nhà mẫu và chế độ hub trống đều qua kịch bản tương ứng. Mỗi lần chạy chủ động bỏ qua kịch bản của chế độ còn lại.
- Các panel Cài đặt mới và header liên quan qua kiểm tra lint có chọn lọc; frontend build thành công.
- Image backend/web đã build lại; database vận hành lên migration `0012`. Không chuyển nhà hay nạp dữ liệu demo vào database vận hành trong quá trình test.
- Không chạy lại benchmark LLM hoặc kiểm tra âm thanh cloud cho đợt thay đổi này. Health chỉ kiểm tra kết nối dịch vụ, không chấm chất lượng AI/giọng nói.
