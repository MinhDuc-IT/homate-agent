# Bản demo HomeMate trên AWS

Bản triển khai được kiểm tra ngày 24/12/2026, dùng Docker Compose trên một EC2
trong region Sydney (`ap-southeast-2`).

## Truy cập

- URL: https://3-107-133-73.sslip.io/
- Nhà mẫu: **Michelin Bois**, gồm 4 phòng và 37 thiết bị.
- Tài khoản admin: `minh-duc`; PIN được cung cấp riêng, không lưu trong Git.
- Release image: `ebe242674b64`, được build từ revision
  `ebe242674b6435f9e80a333ea39570453137a155`.

Tên miền demo ánh xạ trực tiếp về Elastic IP. Giữ nguyên EIP khi stop/start;
nếu thay IP phải đổi domain/cấu hình và cấp lại chứng chỉ tương ứng.

STT, TTS mặc định, KWS và embedding chạy trên EC2. LLM dùng OpenAI theo cấu hình
production. Cấu hình Gemini TTS ở local chưa được chuyển sang database cloud;
admin có thể cấu hình riêng trong trang cài đặt của nhà trên cloud.

## Kết quả kiểm tra

- Cả 8 container phục vụ ứng dụng báo healthy; `rag-migrate` kết thúc với mã 0.
- HTTPS có chứng chỉ hợp lệ; HTTP chuyển hướng 308 sang HTTPS.
- Timer gia hạn đã bật; phép thử gia hạn bằng ACME staging (`--dry-run`) thành
  công, không thay chứng chỉ production.
- Đăng nhập bằng Chromium, mở trang thiết bị, cài đặt và tải mô hình Unity được;
  không ghi nhận lỗi JavaScript trong lượt kiểm tra này.
- TTS local trả WAV thành công; WebSocket voice có xác thực và bật KWS trả `ready`.
  Chưa kiểm tra độ chính xác Friday/STT bằng micro thật qua Internet.
- RAG có 50 tài liệu: 37 hướng dẫn thiết bị, 12 model tham chiếu và 1 hướng dẫn
  HomeMate. Truy vấn có giới hạn theo thiết bị trả được nguồn liên quan.
- Các probe Backend, MQTT, AI, STT/TTS và RAG đều reachable.
- Tại thời điểm đo sau khởi động, RAM hệ thống dùng khoảng 2,1 GiB, available
  khoảng 5,5 GiB. Đây là ảnh chụp lúc tải thấp, chưa phải phép thử chịu tải.

**Lỗi agent còn tồn tại:** câu hỏi “Nhà có bao nhiêu thiết bị?” gọi
`get_home_snapshot` thành công nhưng LLM trả lời 49, trong khi snapshot có 37
thiết bị. Không dùng lượt trả lời này làm bằng chứng agent trả kết quả chính xác.
Chưa sửa logic agent trong đợt triển khai AWS này.

## Tắt khi không demo, bật khi cần

Instance hiện tại: `i-09ebd3452b07ef510`. Chạy từ máy đã đăng nhập AWS với profile
`homate`:

```powershell
aws ec2 stop-instances --profile homate --region ap-southeast-2 --instance-ids i-09ebd3452b07ef510
aws ec2 wait instance-stopped --profile homate --region ap-southeast-2 --instance-ids i-09ebd3452b07ef510
```

Khi cần demo:

```powershell
aws ec2 start-instances --profile homate --region ap-southeast-2 --instance-ids i-09ebd3452b07ef510
aws ec2 wait instance-status-ok --profile homate --region ap-southeast-2 --instance-ids i-09ebd3452b07ef510
```

Đợi thêm cho các container khởi động rồi mở URL trên. Docker cấu hình restart
cho các dịch vụ thường trực; dữ liệu nằm trên EBS. Chưa kiểm thử một chu kỳ
stop/start thực tế sau bản deploy này. Nếu ứng dụng chưa lên, vào SSM kiểm tra
trước khi thao tác tiếp. Không chạy seed lại, không dùng `down -v`.

Stop chỉ dừng phí compute khi EC2 đã stopped; EBS, Elastic IP và ECR vẫn có thể
tốn credit. Không terminate instance hoặc destroy hạ tầng chỉ để nghỉ demo.

## Kiểm tra trên máy chủ

```powershell
aws ssm start-session --profile homate --region ap-southeast-2 --target i-09ebd3452b07ef510
```

Trong terminal SSM:

```bash
sudo -i
cd /opt/homate
python3 tools/cloud.py status
systemctl list-timers homate-certbot.timer
```

Timer gia hạn chứng chỉ chạy hai lần mỗi ngày khi host hoạt động. Nếu để host
tắt lâu, bật sớm trước buổi demo để kiểm tra HTTPS và gia hạn khi cần.

File `.env.production`, dữ liệu PostgreSQL, tài liệu và chứng chỉ trên host đều
không thuộc Git. Xem [hướng dẫn triển khai](cloud-deployment.md) cho cập nhật
image và [hướng dẫn Terraform](../infra/aws/README.md) cho vận hành hạ tầng.
