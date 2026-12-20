# TTS local và Gemini trong Aura

Mở **Cài đặt → Trợ lý & giọng nói**. Admin cấu hình giọng nói chung cho nhà; mọi thành viên trong cùng nhà dùng cấu hình đó qua Aura và API tổng hợp giọng nói. Thành viên thường chỉ xem cấu hình, không được sửa hoặc nghe thử. Nhà chưa cấu hình mặc định dùng Local. Không cần đổi STT/KWS hoặc LLM của agent. Giọng và phong cách mới áp dụng ở lần tổng hợp tiếp theo, không thay audio đã tạo.

1. Chọn Local để nghe Piper hoặc Gemini để nghe cloud.
2. Với Gemini, nhập API key từ Google AI Studio có quyền sử dụng `gemini-3.8-flash-lite-tts`, chọn giọng, phong cách và lưu.
3. Chọn ngữ cảnh mẫu (chào hỏi, hoàn tất, hỏi rõ, xác nhận, lỗi, hướng dẫn). Có thể sửa nội dung, tối đa 600 ký tự.
4. Bấm **Tạo giọng đọc / kiểm tra kết nối**, đợi audio rồi nhấn phát. Mỗi lần tạo qua Gemini gửi nội dung tới Google và có thể phát sinh phí. Lưu cấu hình không gọi Google.

Tắt “Điều chỉnh giọng điệu theo ngữ cảnh” để so sánh cùng câu/cùng giọng. Ngữ cảnh là loại tình huống được chọn rõ ràng, không suy đoán cảm xúc bằng từ khóa. Nội dung mẫu không thực thi thiết bị. Piper không hỗ trợ các chỉ dẫn phong cách này.

## Credential

Backend cần `SPEECH_CREDENTIAL_KEY` là khóa Fernet sinh bằng `cryptography.fernet.Fernet.generate_key()`. Giữ trong `.env`/secret của deployment, không commit và không thay khi restart. Mất khóa thì phải nhập lại API key; sao lưu khóa riêng với DB. Không dùng JWT secret để mã hóa. Docker truyền biến này vào backend.

Migration `0008` tạo bảng ban đầu theo tài khoản; `0009` chuyển `homate.speech_preferences` sang khóa chính `home_id`. Nếu đã lưu cấu hình cũ, chỉ cấu hình của admin đang hoạt động được chuyển sang nhà; nếu có nhiều admin, lấy bản cập nhật gần nhất (cùng thời điểm thì chọn theo user ID). Cấu hình/key cá nhân của thành viên không được chuyển và bị loại khỏi bảng mới; nhà chỉ có cấu hình thành viên sẽ dùng Local cho đến khi admin cấu hình. API chỉ trả `key_configured`. Key chỉ được giải mã ở backend khi tạo audio, không gửi tới AI agent/frontend. Admin chọn Local và đánh dấu xóa key để gỡ credential.

## Phạm vi

Gemini adapter dùng REST Interactions API, tách transcript và `speech_metadata.style`; unary trả WAV mono 24 kHz. Aura giữ cách chia phản hồi thành câu/đoạn và phát từng WAV hiện có. Đây chưa phải streaming PCM trực tiếp từ Gemini. Không tự fallback sang local; lỗi provider hiện trong Aura, nội dung chữ vẫn giữ và không chạy lại lệnh thiết bị.

## Luồng Aura

`VoiceSession → SpeechService → HomeSpeechSynthesizer → backend /speech/synthesize → adapter theo nhà → WAV → Aura`.

Interface TTS nhận nội dung, token tài khoản và `context`. AI service không lấy API key. Backend xác thực thành viên, lấy `home_id` từ người dùng phía server rồi đọc cấu hình của nhà; API không nhận home ID, user ID hoặc key từ câu nói. GET cấu hình và POST tổng hợp cho phép thành viên đã đăng nhập; PUT cấu hình và POST nghe thử chỉ cho phép admin. Preview tối đa một lượt đồng thời theo nhà; runtime tối đa hai lượt để phục vụ phản hồi và câu đệm.

Ngữ cảnh dựa trên dữ liệu có cấu trúc: `purpose=clarification` của tool voice cho hỏi rõ, kế hoạch pending cho xác nhận, receipt executed cho thành công, lỗi/receipt thất bại cho giọng bình tĩnh. Phản hồi còn lại dùng neutral và phong cách người dùng; không bắt từ khóa câu tiếng Việt để đoán cảm xúc, không gọi thêm LLM chỉ để chọn giọng. Mẫu chào hỏi/hướng dẫn trong nghe thử vẫn có ngữ cảnh riêng; Aura chưa tự phân loại riêng hai loại đó.

Khi nói chen, Aura dừng phát và hủy tổng hợp đoạn còn chờ. Backend theo dõi HTTP disconnect để đóng request cloud; không thể bảo đảm nhà cung cấp hoàn lại chi phí phần đã sinh. Không hủy hành động thiết bị đã dispatch. Khi chọn Gemini, không tổng hợp nháp trong lúc agent chưa chốt nội dung. Khi chọn Local, vẫn có thể chuẩn bị câu đầu như trước. Không cache audio cloud giữa nhà hoặc ngữ cảnh.

## Thử trên hội thoại

Lưu Gemini trong cài đặt, bật Aura và thử hỏi trạng thái thiết bị, yêu cầu mơ hồ cần chọn phòng, thao tác thông thường, thao tác cần xác nhận, rồi nói chen khi đang đọc. Đổi về Local để so sánh. Các lượt voice sử dụng key Gemini đã lưu có thể phát sinh phí. Có thể nghe câu đệm “Chờ chút nhé” cũng bằng provider đang chọn.

Model/giọng có thể chưa được cấp cho tài khoản hoặc bị giới hạn quota. Cần nghe thử bằng key thật mới kết luận chất lượng, phát âm và độ trễ. Tài liệu API: https://ai.google.dev/gemini-api/docs/speech-generation
