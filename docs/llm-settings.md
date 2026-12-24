# Cấu hình LLM theo nhà

Vào **Cài đặt → Trợ lý & giọng nói → Model AI của nhà**. Admin có thể chọn:

- **Mặc định của hub**: dùng provider, model và key trong env của backend.
- **Cấu hình riêng của nhà**: chọn OpenAI/OpenRouter, nhập tên model hỗ trợ
  Chat Completions tool calling và API key riêng, rồi lưu.

Những thành viên khác chỉ xem cấu hình; cả chat và Aura dùng chung lựa chọn này.
Nút **Kiểm tra kết nối** gọi model đã lưu bằng một câu ngắn, có thể phát sinh phí.
Lưu không tự gọi provider, vì vậy lưu thành công chưa chứng minh key/model hợp lệ.
Phép kiểm tra kết nối xác nhận text completion, không bảo đảm mọi khả năng tool
calling/streaming của model; cần thử thêm trong hội thoại thực tế.

Thay đổi áp dụng từ **yêu cầu LLM tiếp theo**, không cần restart container. Nếu
đổi cấu hình trong lúc agent đang xử lý nhiều vòng, vòng LLM tiếp theo dùng cấu
hình mới; nên đợi hội thoại xử lý xong trước khi đổi model/provider.

## Key và fallback

Key riêng được mã hóa trong bảng `homate.llm_preferences`, gắn `home_id` lấy từ
phiên đăng nhập đã xác thực. Chỉ backend giải mã. API cấu hình chỉ trả trạng thái
đã lưu key, không trả ciphertext hoặc plaintext. Trình duyệt không lưu key vào
localStorage; AI-service chỉ dùng token của thành viên để gọi backend.

Để trống ô key khi lưu sẽ giữ key của cùng provider. Đổi provider không tái sử
dụng key của provider cũ. Có thể xóa key riêng mà vẫn giữ chế độ cấu hình riêng;
khi đó agent báo chưa có key. **Không tự fallback sang env khi key riêng thiếu,
hết hạn mức hoặc lỗi.** Muốn dùng env phải chủ động chọn Mặc định của hub và lưu.

Khóa mã hóa máy chủ hiện dùng chung `SPEECH_CREDENTIAL_KEY` với TTS. Đây là key
hạ tầng, vẫn đặt trong env, không phải key provider. Phải giữ ổn định và backup
cùng dữ liệu; thay key này tùy tiện làm các key provider cũ không giải mã được.

## Luồng gọi

```text
Chat / Aura → AI-service (token thành viên)
            → Backend: xác thực nhà, lấy cấu hình, giải mã key
            → OpenAI hoặc OpenRouter
            → JSON / SSE → AI-service → phản hồi chat / giọng nói
```

Backend hỗ trợ JSON và chuyển tiếp SSE; đóng kết nối upstream khi stream bị
hủy. Provider URL được định nghĩa cố định; model từ cấu hình nhà ghi đè model
trong request. Không chuyển raw error body của provider tới client và không
tự retry bằng key khác. Mỗi thành viên chỉ có một lời gọi LLM đồng thời trên
backend một process hiện tại.

## Chạy sau khi cập nhật

```bash
docker compose up -d --build backend ai-service web
```

Backend tự chạy migration `0014`. Không cần seed lại nhà. Compose truyền các
biến sau cho backend, còn AI-service không nhận API key provider qua Compose:

```dotenv
LLM_PROVIDER=openai
OPENAI_API_KEY=
OPENAI_MODEL_NAME=gpt-4o-mini
OPENROUTER_API_KEY=
OPENROUTER_MODEL_NAME=openai/gpt-4o-mini
```

Có thể để key env trống rồi cấu hình key riêng qua UI sau khi đăng nhập admin.
Nếu chạy backend trực tiếp ngoài Docker, backend cũng đọc `.env` tại root repo.

Tài liệu giao thức: [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).
