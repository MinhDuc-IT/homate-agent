# Hồ sơ sản phẩm tham chiếu

Bộ kiến thức ngày 03/12/2026 dùng sản phẩm có thật và nguồn chính thức. Đây là lựa chọn tham chiếu cho mô phỏng, không phải xác nhận đã mua/lắp phần cứng, tư vấn mua hàng hay bảo đảm tương thích với hình học ngôi nhà 3D.

| Nhóm thiết bị | Model tham chiếu |
|---|---|
| Điều hòa | Daikin FTKF25ZVMV/RKF25ZVMV, Việt Nam |
| Đèn | Tapo L530E V1, bản 220–240 V |
| Quạt | Xiaomi Mi Smart Standing Fan 2, BPLDS02DM |
| Máy sưởi | Xiaomi Mi Smart Space Heater S, bản 230 V |
| Rèm ray | Aqara Curtain Driver E1 Track Version |
| Rèm cuốn phòng ngủ | Aqara Roller Shade Driver E1 |
| Camera | Tapo C220 V2, camera trong nhà |
| Khóa | Aqara Smart Lock U200, EU |
| Ổ cắm | Tapo P110 V1, EU |
| Loa | Sonos Era 100 |
| TV | Samsung UA43DU8000KXXV, Việt Nam |
| Bình nước nóng | Ariston AN2 TOP WIFI 30, Việt Nam |

Mỗi hồ sơ có thông số, tính năng, kết nối, cách dùng ở mức đã xác minh, khác biệt với HomeMate, nguồn và giới hạn tài liệu. Không có mã lỗi giả, serial giả, bảo hành theo hóa đơn giả hoặc lịch bảo trì tự đặt. Với nhu cầu xử lý lỗi/bảo dưỡng chi tiết, cần bổ sung đúng manual và phiên bản của sản phẩm; đây chưa phải bộ manual đầy đủ.

Thông số sản phẩm không sửa controls backend: quạt có thể có 100 mức trong ứng dụng hãng nhưng HomeMate chỉ nhận những mức đã cấu hình. Đèn nhiều màu không làm các đèn chỉ bật/tắt trong HomeMate tự có điều khiển màu. Model camera trong nhà không tự phù hợp với vị trí ban công; máy sưởi tham chiếu không tự phù hợp lắp ở phòng tắm. Các liên kết nhóm là tham chiếu kiến thức, không phải lựa chọn phần cứng cho từng vị trí.

## File và liên kết

- `catalog.json`: nội dung biên soạn, brand/model, khu vực, URL nguồn, ngày kiểm tra, quy tắc chọn thiết bị.
- `reference-*.md`: tài liệu được render để đọc và nạp vào RAG; cập nhật nội dung tại catalog rồi chạy lại, tránh sửa riêng file sinh.
- `manifest.json`: liên kết product_id → device_ids của snapshot mới nhất, có nguồn và assignment_type=simulation_reference; không chứa UUID tài liệu của một DB cụ thể.

Tài liệu trong `../devices/` vẫn là hướng dẫn chức năng mô phỏng. Khi tài liệu cũ nói chưa xác minh hãng/model, điều đó nói về phần cứng thực đang lắp; các hồ sơ ở đây chỉ bổ sung model tham chiếu, không xác nhận danh tính phần cứng.

## Sinh và nạp lại

Khởi động Docker Compose. Chạy ở thư mục gốc project; script hỏi PIN hoặc nhận `HOMATE_ACCESS_TOKEN`, không ghi token vào file:

```bash
.venv/Scripts/python.exe tools/seed_product_knowledge.py
.venv/Scripts/python.exe tools/seed_product_knowledge.py --ingest
```

Lệnh đầu chỉ sinh file/manifest từ snapshot hiện tại. Lệnh có `--ingest` nạp tài liệu và vector qua RAG API, liên kết thiết bị; nội dung không đổi được dùng lại. Chỉ thay tài liệu do script này quản lý theo filename/prefix; không xóa hướng dẫn mô phỏng hoặc tài liệu người dùng khác.

Không cần build container chỉ vì sửa tài liệu; cần chạy lại ingestion. Nếu đổi hướng dẫn agent thì build lại AI-service.

## Kiểm thử

```bash
.venv/Scripts/python.exe -m pytest tools/tests/test_product_knowledge.py -q
```

Các câu hỏi mẫu:

- “Theo model tham chiếu, quạt phòng ngủ có công suất bao nhiêu?”
- “Camera phòng ngủ hỗ trợ thẻ nhớ tối đa bao nhiêu GB?”
- “Bình nước nóng dùng model nào, dung tích bao nhiêu lít?”
- “Rèm cuốn phòng ngủ dùng Wi-Fi hay Zigbee?”
- “TV phòng khách có mấy cổng HDMI?”
- “Loa có Bluetooth không? HomeMate đã kết nối Bluetooth với loa thật chưa?”

Kiểm tra retrieval local đã lấy đúng tài liệu/thông số cho quạt, camera và bình nước nóng; chưa đánh giá toàn bộ câu trả lời LLM hoặc thiết bị vật lý. Agent cần nói rõ model tham chiếu và trích nguồn khi dùng thông số này.
