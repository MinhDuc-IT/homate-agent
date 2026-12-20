# Nhà và thiết bị trên hub local

Hub lưu nhiều hồ sơ nhà nhưng chỉ phục vụ **một nhà đang hoạt động**. Nhà mới có admin ban đầu, chưa có phòng, thiết bị, kịch bản hoặc scene 3D. Không có wizard bắt buộc.

## Sử dụng

1. Hub trống hiển thị **Tạo nhà đầu tiên** tại trang đăng nhập. Nếu đã có nhà, đăng nhập admin và vào **Cài đặt → Hệ thống**.
2. Tạo nhà bằng tên nhà, tên admin ban đầu và PIN 4 số. Tạo nhà không tự chuyển hub.
3. Chọn **Đổi nhà kết nối**, chọn nhà đích và xác thực PIN admin của nhà đích. Hub yêu cầu hoàn tất/hủy kế hoạch đang chờ; nếu còn tác vụ dài đang chạy, đợi hoàn tất rồi thử lại. Các phiên cũ bị vô hiệu hóa. Đăng xuất thông thường không dừng lịch hay kết nối thiết bị.
4. Ở màn hình đăng nhập, chọn nhà và thành viên, nhập PIN. Chỉ nhà đang hoạt động trên hub đăng nhập được. Muốn dùng một nhà chưa hoạt động, admin của nhà hiện tại cần chuyển hub trước; chọn một option trong trang đăng nhập không tự chuyển hub.
5. Vào **Cài đặt → Nhà & thiết bị**, tạo phòng rồi chọn model, tên, phòng và kết nối để thêm thiết bị.

Admin có thể đổi tên/alias, chuyển phòng hoặc gỡ thiết bị. Không sửa controls, giới hạn và khả năng của model qua API cài đặt. Thiết bị đang được kịch bản hoặc lịch tham chiếu phải được gỡ tham chiếu trước. Gỡ thiết bị là đánh dấu ngừng sử dụng; lịch sử lệnh/điện năng được giữ. Alias được cung cấp cho agent trong snapshot mới.

Danh mục có 15 hồ sơ điều khiển mô phỏng từ 12 model sản phẩm tham chiếu. Hai hồ sơ cùng model có thể khác nhóm controls. Đây không phải xác nhận tích hợp phần cứng của hãng. Nguồn tài liệu nằm ở `docs/knowledge/products/`; chạy `python tools/build_device_models.py` sau khi cập nhật tài liệu hoặc controls chuẩn để sinh lại tài nguyên backend. Cập nhật tài nguyên không ghi đè trạng thái thiết bị đã lắp.

## Kết nối và scene

- **Simulator:** thiết bị ảo trong hub, điều khiển được ngay. Điện năng dùng profile ước tính của mô phỏng, không phải số đo thực tế.
- **MQTT:** backend đăng ký ID thiết bị mới và lắng nghe topic tương ứng. Thiết bị chỉ online sau khi có heartbeat/state hợp lệ. Chọn MQTT không tự tạo thiết bị vật lý hoặc tự bổ sung ID mới vào catalog cố định của `device-simulator`; cần cấu hình thiết bị MQTT/giả lập với ID được cấp. Khi chưa kết nối, lệnh không được báo thành công.
- Scene Casa và các binding hiện tại vẫn thuộc nhà Michelin Bois. Nhà mới không tải scene đó. Thêm thiết bị không tự tạo hình học 3D hoặc gán vào object của nhà khác.
- Quy tắc model được lưu trong `model_conflicts`; khi lắp thiết bị, backend tạo các cặp conflict theo nhà. Danh mục hiện khai báo điều hòa Daikin/máy sưởi Xiaomi cùng phòng theo policy `ask`. Quy tắc riêng từng thiết bị không được tự nâng thành quy tắc cho toàn bộ model.

## RAG khi thêm thiết bị

Transaction thêm thiết bị đồng thời tạo `device_knowledge_jobs`. Worker của nhà đang hoạt động nạp tài liệu qua RAG API, có trạng thái `pending`, `processing`, `ready`, `error`. Điều khiển không phụ thuộc việc nạp thành công. Admin có thể bấm **Nạp lại tài liệu** khi lỗi. Sau restart, job dở được đưa về hàng chờ.

RAG lấy nội dung model từ backend đã xác thực, không nhận manual dùng chung do caller tự cung cấp. Trong cùng nhà, tài liệu cùng phiên bản/embedding model được tái sử dụng và thêm liên kết thiết bị. Giữa các nhà, documents/links vẫn riêng; chỉ vector của tài liệu catalog công khai được cache dùng chung theo embedding model và nội dung chunk. Upload riêng không đi qua cache này. Prefix filename `catalog-` dành cho hệ thống.

Khi cập nhật tài liệu model trong tài nguyên backend, các job đã hoàn tất với phiên bản cũ được đưa về hàng chờ ở lần khởi động tiếp theo. Nếu đổi embedding model, cần nạp lại tài liệu cho các thiết bị hiện có; cache phân biệt embedding model, không dùng lại vector không tương thích. API key Gemini TTS vẫn cấu hình theo nhà, độc lập với các job RAG.

## Phạm vi thực thi

`hub_state` lưu nhà đang hoạt động và phiên bản kích hoạt. Access/refresh token gắn với phiên bản đó; token cũ không hợp lệ ngay cả khi chuyển về cùng nhà. Backend dùng một runtime owner, khóa PostgreSQL để từ chối backend thứ hai trên cùng database. Chạy một worker Uvicorn cho hub này.

Chuyển nhà hoặc đổi inventory chờ các HTTP request/worker hiện hành hoàn tất trong tối đa 5 giây rồi mới đổi runtime; quá thời gian trả 409 thay vì hủy hành động đang chạy. Kế hoạch đang xử lý/chờ duyệt cần hoàn tất hoặc hủy. Scheduler, MQTT reconciliation, energy và ambient worker được thay theo nhà. Automation nhà không hoạt động không chạy trên hub; khi kích hoạt lại, scheduler tiếp tục chính sách lịch đến hạn hiện có (có thể xử lý lịch đã quá hạn), chưa có chính sách bỏ qua lịch lỡ riêng.

WebSocket cũ đóng khi đổi nhà; giao diện tải lại màn hình đăng nhập để đóng Aura và bỏ dữ liệu phiên cũ. Khi chỉ đổi inventory, frontend cập nhật phòng và kết nối lại để lấy snapshot mới. Backend ràng buộc snapshot WebSocket vào store/phiên bản đã xác thực để tránh race trong lúc chuyển cấu hình.

## Kiểm tra

```bash
# Test trình duyệt với PostgreSQL tạm; không dùng nhà thật hay gọi LLM/TTS cloud.
.venv/Scripts/python.exe tools/test_home_lifecycle.py

# Kiểm tra cấu trúc bộ benchmark nhà trống (không gọi provider).
.venv/Scripts/python.exe -m benchmarks.run --cases benchmarks/empty-home-cases.json

# Chạy LLM thật trên fixture cô lập; có thể phát sinh phí.
.venv/Scripts/python.exe -m benchmarks.run --cases benchmarks/empty-home-cases.json --split all --run --output .work/benchmarks/empty-home
```

Backend có các test PostgreSQL trong `apps/backend/tests/test_homes.py`; RAG kiểm tra dùng lại vector và cô lập liên kết trong `apps/rag-service/tests/test_model_documents.py`. Bộ benchmark riêng chỉ chấm lập luận/đề xuất bằng văn bản, chưa chấm STT/KWS/TTS, phần cứng hay chất lượng hội thoại qua nhiều lần chạy. Không thay thế điểm benchmark tổng của project bằng điểm bộ nhà trống.

### Kết quả kiểm tra ngày 17/12/2026

- Backend: 170 test qua trên PostgreSQL tạm, gồm chuyển nhà, token cũ, restart, phân quyền, conflict và MQTT offline.
- RAG: 8 test qua; có kiểm tra worker thêm thiết bị → RAG API → lưu liên kết, tái sử dụng embedding và cách ly tài liệu giữa nhà.
- AI: 31 test liên quan nhà trống/tool agent qua. Benchmark nhà trống chạy LLM thật đạt 6/6 case, 9/9 lượt trong một lần chạy; không đại diện cho toàn bộ benchmark hoặc voice.
- Playwright: 1 kịch bản qua trên database tạm: tạo nhà → chuyển nhà → thêm phòng/thiết bị → bật thiết bị → quay lại nhà ban đầu. Việc chuyển trang có thể do sự kiện WebSocket trước khi POST trả xong.
- Frontend và bốn image backend/AI/RAG/web build thành công; health backend, AI, RAG, speech và trang web trả HTTP 200. Database hiện có lên migration `0011`, nhà Michelin Bois giữ 37 thiết bị.
