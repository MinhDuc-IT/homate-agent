# Triển khai HomeMate trên một máy chủ

Một EC2 chạy Docker Compose đóng vai trò một hub. Backend, AI, RAG, speech,
PostgreSQL/pgvector, MQTT và thiết bị giả lập giữ nguyên kiến trúc như local.
Không cần chuyển sang AWS IoT, RDS hoặc S3 để chạy cấu hình này. Mỗi thời điểm
hub vẫn phục vụ một nhà đang hoạt động; đây chưa phải dịch vụ nhiều khách hàng
cùng dùng độc lập trên một backend.

Tài liệu này chuẩn bị cấu hình và quy trình triển khai. Repository không tự tạo
EC2, DNS, registry hay tài nguyên AWS; chưa có kết quả đo tải trên EC2.

## Các file cấu hình

| File | Vai trò |
| --- | --- |
| `compose.yaml` | Dịch vụ và volume chung; không công bố cổng host |
| `compose.override.yaml` | Docker tự nạp khi chạy local; cổng chỉ bind `127.0.0.1` |
| `compose.cloud.yaml` | Image có registry/tag, production, restart/log rotation và Caddy HTTPS |
| `.env.production.example` | Mẫu cấu hình riêng cho cloud; sao chép thành `.env.production` |
| `tools/cloud.py` | Kiểm tra cấu hình và chạy quy trình triển khai |

Local vẫn dùng `docker compose up -d --build`. Khi dùng `-f` tường minh cho
cloud, Docker không tự nạp file override local. Công cụ cloud sử dụng project
`homate-cloud`, tách tên container/volume khỏi project local `homate`.

## Chuẩn bị máy chủ và image

Máy chủ cần Docker Engine, Compose v2 và Python 3.11+. Dùng Linux x86_64 để
tương ứng với image/model hiện tại. Đặt dữ liệu Docker trên ổ đĩa bền vững;
không coi filesystem tạm của container là nơi lưu dữ liệu. Speech và embedding
chạy CPU tại máy chủ, LLM gọi provider đã cấu hình. Cần đo CPU/RAM và độ trễ
thực tế trước khi chốt loại EC2; cấu hình này chưa có giới hạn tài nguyên đã đo.

Security group chỉ mở TCP 80/443 (UDP 443 tùy chọn cho HTTP/3). SSH chỉ cho IP
quản trị hoặc dùng SSM. Không mở PostgreSQL, MQTT hay cổng API nội bộ. DNS A
trỏ tên miền tới IP public ổn định của host; không tạo bản ghi AAAA nếu host chưa
phục vụ IPv6. Caddy cần truy cập Internet để cấp chứng chỉ. Trình duyệt cần
HTTPS cho micro và WSS cho Aura khi truy cập từ xa.

Tạo sáu repository trong registry: `homate/backend`, `homate/ai-service`,
`homate/rag-service`, `homate/speech-service`, `homate/web`,
`homate/device-simulator`. Đăng nhập Docker vào registry bằng cơ chế của registry
(ví dụ ECR với IAM role/credential ngắn hạn); không đưa AWS key vào `.env` hay image.

Trên máy build, tạo `.env.production` từ mẫu. Điền domain/email, registry, tag
theo Git SHA và key của LLM. Tạo ba chuỗi độc lập cho `POSTGRES_PASSWORD`,
`RAG_DB_PASSWORD`, `JWT_SECRET` bằng lệnh sau, chạy riêng cho từng giá trị:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Tạo `SPEECH_CREDENTIAL_KEY` một lần bằng môi trường Python có `cryptography`:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Giữ key này ổn định khi cập nhật image để đọc được key Gemini đã lưu. File cấu
hình thật bị Git ignore; trên Linux đặt quyền `chmod 600 .env.production`.
Docker admin vẫn đọc được biến môi trường container: đây là cấu hình cho một
host do bạn quản trị, chưa tích hợp dịch vụ quản lý secret của AWS.

WebGL không nằm trong Git. Trước khi build image web, build Unity ở máy đã có
Editor phù hợp và WebGL Build Support:

```powershell
./tools/build_unity.ps1 -UnityEditor "I:/Program Files/Unity/Hub/Editor/6000.0.38f1/Editor/Unity.exe"
```

Image web sẽ chứa kết quả build 3D cùng các asset audio/bridge; EC2 không cần
Unity Editor. `cloud.py build` từ chối nếu chưa có build WebGL sẵn sàng. Model
STT/TTS/KWS và embedding được tải lúc build image tương ứng; lần đầu cần
Internet và dung lượng ổ đĩa đủ lớn.

```bash
python tools/cloud.py check
python tools/cloud.py build
python tools/cloud.py push
```

Build cho cùng kiến trúc CPU với máy chủ. `rag-migrate` dùng chung image/tag
với `rag-service`, không có image thứ bảy. Không dùng `latest` cho cloud.

## Khởi động cloud và nạp nhà demo

Chuyển checkout đúng Git SHA (ít nhất các file Compose, `infra/`, `tools/`) và
`.env.production` an toàn tới host. Cấu hình registry ở host để pull image.

```bash
python3 tools/cloud.py check
python3 tools/cloud.py pull
python3 tools/cloud.py start
python3 tools/cloud.py seed-demo
python3 tools/cloud.py open
python3 tools/cloud.py status
```

`start` dừng proxy nếu đang chạy rồi khởi động nội bộ, thực hiện migration và
chờ healthcheck. Lúc này chưa mở web public. `seed-demo` chỉ chạy trên hub chưa
có nhà: tạo Michelin Bois với thiết bị và liên kết 3D, yêu cầu nhập PIN admin
khác `1234`, vô hiệu hóa ba tài khoản thành viên demo. PIN không truyền trong
tham số dòng lệnh, không ghi vào file hay log. Sau này có thể bật lại thành viên
và đặt PIN riêng qua quản lý thành viên.

`open` kiểm tra có nhà hoạt động, có admin và không còn tài khoản đang hoạt động
dùng PIN demo trước khi bật Caddy. Vào `https://<PUBLIC_DOMAIN>`, đăng nhập
`minh-duc` bằng PIN đã nhập. Xác nhận tải mô hình 3D, điều khiển đèn/rèm, cập nhật
WebSocket và một phiên Aura trên trình duyệt. Chứng chỉ cần thời gian cấp;
kiểm tra log edge nếu DNS/challenge chưa sẵn sàng.

Không chạy seed trên DB local hiện có hoặc hub đã có nhà: công cụ từ chối để
tránh thay đổi dữ liệu của người dùng. Nếu không muốn demo, giữ proxy đóng,
truy cập web qua đường hầm quản trị để tạo nhà và tài khoản, rồi chạy `open`.
Không có bootstrap token mới; API tạo nhà đầu tiên vẫn từ chối khi DB đã có nhà.

Tài liệu RAG tùy chỉnh chưa tự chuyển từ volume local. Với DB mới, nạp lại bằng
các công cụ hiện có sau khi đăng nhập, ví dụ trong môi trường Python đã cài
dependency của các công cụ:

```bash
python tools/seed_product_knowledge.py --url https://<PUBLIC_DOMAIN> --ingest
```

Xem [RAG](rag.md) cho tài liệu thiết bị và kiểm tra nguồn trích dẫn. Seed demo
không tự đổi adapter thiết bị sang MQTT: cấu hình kết nối vẫn nằm trong DB.

## Vận hành và cập nhật

- `postgres_data`: dữ liệu nghiệp vụ, hội thoại, cấu hình và vector RAG.
- `knowledge_files`: tài liệu gốc đã nạp.
- `mqtt_data`, `mqtt_device_data`: dữ liệu broker và thiết bị giả lập.
- `caddy_data`, `caddy_config`: chứng chỉ và trạng thái HTTPS.

Volume còn nguyên khi recreate container. **Không chạy `down -v`** nếu muốn giữ
dữ liệu. Chưa có tính năng backup/restore tự động; cần backup PostgreSQL, tài
liệu và key cấu hình trước khi migration hoặc chuyển host. Không đổi mật khẩu
PostgreSQL chỉ bằng sửa env trên volume đã có dữ liệu; cần đổi đồng bộ trong DB.

Ứng dụng production dùng refresh cookie `Secure`, CORS giới hạn domain HTTPS.
Một tài khoản có tối đa 5 lần sai/đang kiểm tra PIN trong cửa sổ 15 phút, dùng
chung cho đăng nhập, đổi PIN và chuyển nhà; PostgreSQL giữ giới hạn qua restart.
Đúng PIN không xóa các lần sai trước đó. Khi hết ngân sách, API trả 429 với
`Retry-After`; có thể phải chờ cả khi đã nhớ đúng PIN. Nginx giới hạn thêm tần
suất đăng nhập theo client IP; Caddy ghi đè IP chuyển tiếp và web không có cổng
public trong cấu hình cloud.

Log container cloud quay vòng 10 MB × 3 file mỗi dịch vụ. Log truy cập bỏ query
string ở Nginx, che query trong Uvicorn và che token ở Caddy. Nginx không ghi
chi tiết error có thể chứa URI đầy đủ; dùng status/timing trong access log và
log dịch vụ để chẩn đoán. Không gửi file `.env` hay output `docker compose config`
đầy đủ vào issue/chat vì chứa secret.

Khi cập nhật: backup, đặt Git SHA/tag mới, `pull`, `start`, kiểm tra log rồi
`open`; không seed lại. Quy trình có downtime và một backend duy nhất để giữ
quyền sở hữu hub/workers. Đổi tag cũ không tự rollback schema PostgreSQL; phải
kiểm tra migration tương thích hoặc khôi phục backup khi cần.

Đọc log bằng lệnh Compose cùng project và các file cloud:

```bash
docker compose --project-name homate-cloud --env-file .env.production -f compose.yaml -f compose.cloud.yaml --profile public logs --tail 100 backend ai-service edge
```

Tham khảo quy tắc [merge Compose](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/)
và [Caddy access logs](https://caddyserver.com/docs/caddyfile/directives/log).
