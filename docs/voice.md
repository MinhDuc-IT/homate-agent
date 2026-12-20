# Hội thoại giọng nói

TTS của Aura dùng cấu hình **Local/Piper hoặc Gemini** chung của nhà tại Cài đặt → Trợ lý & giọng nói. Admin quản lý cấu hình và nghe thử; mọi thành viên dùng cùng giọng trong Aura. API key cloud chỉ được giải mã ở backend. Xem [provider, ngữ cảnh giọng đọc và phạm vi streaming](speech-providers.md). Các mô tả Piper dưới đây áp dụng khi chọn Local. Gemini phát theo đoạn WAV, không chuẩn bị câu nháp trước commit; lỗi TTS không chạy lại tác vụ thiết bị.

## Gọi trợ lý bằng giọng nói (mốc 7)

Trên Aura ở header, chọn **Bật Friday** và cấp quyền micro một lần. Khi hiện **CHỜ “FRIDAY”**, gọi **“Friday”**, chờ tiếng báo rồi nói lệnh tiếng Việt. Có thể nói liền “Friday, điều hòa phòng khách đang đặt bao nhiêu độ?”. Trong hội thoại đã mở, các câu tiếp nối không cần gọi lại tên. Hết hội thoại hoặc user kết thúc bằng lời nói, hệ thống trở về chờ trên cùng kết nối. Nhấn Aura để tắt và giải phóng micro. Tải lại trang cần bật lại; không tự mở micro.

Đã thay gate STT cũ bằng **KWS streaming chuyên dụng tiếng Anh**. Khi chờ, AudioWorklet vẫn tạo frame 20ms nhưng không chạy VAD/endpoint để tìm tên. Browser gom mỗi 100ms PCM16 mono 16kHz, gửi packet nhị phân `KWS1 + epoch uint32 little-endian + PCM` tới WebSocket AI-service. AI chuyển PCM qua WebSocket nội bộ `/kws` của speech-service (`KWS_URL`). Không chạy STT, TTS hoặc LLM để tìm Friday. KWS dùng cùng thư viện Sherpa nhưng **model riêng**: `sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01`, int8, CPU một thread. Model và SentencePiece được cài khi build; keyword FRIDAY được encode bằng BPE của chính model. Xem [model và hướng dẫn chính thức](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html).

Mỗi kết nối có decoder stream riêng, dùng chung model, tối đa 8 stream. Ngưỡng KWS hiện `.35`, keyword score `1.0`, trailing blanks `1`; đây là tham số decoder, không phải confidence STT. Khi phát hiện, server gửi `awakened` kèm mốc sample từ alignment, rồi mở lượt nghe. Browser giữ ring audio tối đa 2 giây và chuyển phần sau keyword sang VAD câu lệnh; không nhận dạng cả keyword bằng STT để tìm tên. Mốc cắt ước lượng từ timestamp token cuối +80ms, nên cần kiểm tra giọng thật khi nói liền. Frame chờ còn đang truyền có epoch/nhãn riêng và bị bỏ sau khi thức, tránh nhầm thành audio lệnh. Sau hội thoại, reset decoder và tăng epoch. Audio quá trễ vượt buffer/backpressure làm dừng phiên, không thực thi phần lệnh bị cắt.

Trong chế độ chờ, micro bật và audio được truyền **liên tục**, kể cả im lặng, tới server local (khoảng 32KB/s/micro, chưa tính overhead). Không lưu audio nền hoặc đưa vào hội thoại. Tab/trình duyệt phải mở và có quyền micro; chưa hỗ trợ khi đóng browser/khóa máy, nhận diện người nói hoặc chống kích hoạt bởi TV. Phát hiện tên không thay thế xác thực: backend vẫn kiểm tra quyền và policy. Khi trở về chờ, quyền xác nhận đã nghe bị xóa; kế hoạch nhạy cảm phải được đọc lại. Client làm mới xác thực mỗi phút; server chỉ nhận token cùng user/home. Lỗi mạng, KWS/model hoặc xác thực dừng chế độ rõ ràng, không tự nối lại/gửi lại lệnh và không âm thầm quay về nhận wake bằng STT.

Kiểm tra không gọi LLM và không điều khiển thiết bị:

```powershell
.venv/Scripts/python.exe tools/test_kws.py --wav path/to/friday.wav --negative path/to/negative.wav
```

Mẫu WAV mono PCM16 có thể là bản thu Friday bằng giọng của bạn; script chỉ gọi KWS, không gửi lệnh thiết bị. Test unit/WebSocket ở `test_kws.py`, browser ở `kws.spec.ts`; kiểm tra micro/loa thật vẫn cần thiết trước khi kết luận tỷ lệ kích hoạt nhầm, tiếng vọng và cách phát âm.

## Mở phiên trực tiếp

Nhấn Aura một lần, cho phép micro rồi nói tự nhiên. Hệ thống tự nhận biết khoảng dừng cuối câu để gửi, đọc kết quả và tự nghe câu tiếp theo. Không cần nhấn gửi hay dùng trang voice riêng. Nhấn Aura lần nữa để kết thúc phiên; **Dừng đọc** chỉ dừng audio, không hủy hay hoàn tác thao tác đã thực hiện.

Ví dụ: “Điều hòa đang bao nhiêu độ?” → “Phòng nào bạn nhỉ?” → “Phòng ngủ” → câu trả lời. Agent dùng cùng hội thoại phía server, không diễn giải mỗi đoạn nói thành một yêu cầu độc lập. Chat văn bản và voice giữ ID hội thoại riêng theo tài khoản.

## Kiến trúc

```text
Browser AudioWorklet → PCM16 mono 16kHz, frame 20ms → endpointing
  ↕ WebSocket /api/ai/voice/session
VoiceSession (ai-service)
  → SpeechService → speech-service/Sherpa-ONNX: STT từng câu
  → LangGraph tool agent: hỏi rõ, đọc tool, đề xuất hoặc xác nhận kế hoạch
  → backend: quyền, tham số, policy, conflict, thực thi và receipt
  → SpeechService → backend chọn adapter theo nhà → Piper/Gemini: WAV phản hồi
  → browser phát giọng nói → tiếp tục nghe hoặc đóng phiên
```

Audio được truyền theo frame trong khi nói; STT hiện giải mã câu hoàn chỉnh sau endpoint, chưa có transcript từng phần. Aura nhận WAV theo từng câu/đoạn ngắn và phát tuần tự trong khi server tạo đoạn tiếp theo. Đây là streaming theo đoạn, chưa phải PCM streaming bên trong Piper. Câu đầu được chuẩn bị bằng TTS khi SSE đã có đủ câu, song song với phần LLM còn lại và commit backend. Chỉ phát audio chuẩn bị sẵn nếu khớp chính xác đoạn đầu của phản hồi cuối đã kiểm tra; nội dung bị sửa, tool lỗi hoặc commit thất bại sẽ không được phát từ bản nháp. Các service nội bộ vẫn giao tiếp qua HTTP. nginx và Vite chuyển WebSocket voice sang ai-service, WebSocket thiết bị sang backend.

Voice dùng `stream=true` ở Chat Completions, ghép các delta theo chỉ số tool call, chỉ trả tool khi stream kết thúc hợp lệ. Stream bị cắt/lỗi không được thực thi hay tự gửi lại. Nội dung LLM được gom và commit trước khi đọc ra; không đọc token chưa kiểm chứng hoặc tham số tool đang sinh. Phần đọc sớm hiện đến từ TTS theo đoạn và câu chờ, chưa phải đọc token LLM trực tiếp khi model còn quyết định tool. Chat văn bản giữ API trả kết quả hoàn chỉnh. Định dạng SSE đối chiếu [OpenAI Docs](https://developers.openai.com/api/reference/resources/chat/subresources/completions/streaming-events).

Mỗi lượt voice mới chủ động đọc một `get_home_snapshot` theo quyền người dùng, đưa vào context hiện tại trước lần gọi LLM đầu tiên. Snapshot lịch sử trong tool transcript được thay bằng dấu lịch sử để tránh tái dùng trạng thái cũ và giảm lặp dữ liệu. Vì vậy câu đọc thiết bị thường chỉ cần một lần gọi LLM; lịch, điện năng, tài liệu và dữ liệu khác vẫn gọi tool khi cần. Không cache trạng thái thiết bị giữa các lượt. Thao tác ghi vẫn được kiểm tra trạng thái mới và conflict khi validate/preflight; một đề xuất voice đơn đã hợp lệ được commit trực tiếp, không gọi model thêm chỉ để kết thúc lượt. Nhánh quyết định kế hoạch vẫn nhận receipt backend trước khi tạo lời báo kết quả; summary receipt cũng dùng SSE và chuẩn bị TTS.

Nếu xử lý quá 3 giây, trợ lý có thể nói một lần “Chờ chút nhé.” (khoảng 0,67 giây trên Piper hiện tại). Nếu LLM đã bắt đầu sinh câu trả lời, chờ thêm tối đa 1 giây để tránh chen câu chờ trước kết quả sắp có. Kết quả đến sẽ hủy câu chờ chưa phát. Câu chờ không phải kết quả, không lưu lịch sử và không dùng để xác nhận. Nếu câu chờ đã thực sự phát, browser để nói hết câu ngắn rồi phát kết quả, tránh bị cắt ngang khó nghe. Lỗi tạo giọng câu chờ không làm hỏng hoặc phát lại yêu cầu. Trong lúc STT/agent xử lý, micro vẫn chặn câu mới, kể cả lúc phát câu chờ; có thể nhấn Aura để đóng phiên.

`speech-service` nạp model Sherpa-ONNX/Piper khi khởi động. Model đã tải nằm trong image, không cần cloud STT/TTS; agent vẫn dùng LLM provider đã cấu hình. `/health` chỉ trả thành công sau startup nạp model.

## Vòng đời phiên

- Kích hoạt: kiểm tra đăng nhập, xin micro và mở WebSocket. Token nằm trong thông điệp khởi tạo, không đưa vào URL.
- Nghe: VAD năng lượng thích ứng phát hiện tiếng nói, giữ đệm 240ms để tránh mất âm đầu; khoảng im lặng 700ms kết thúc câu (giảm từ 900ms). Kiểm thử giữ được khoảng ngập ngừng 600ms. Âm thanh rất ngắn được bỏ qua. Đây là endpointing cơ bản, chưa phải VAD phân biệt tiếng nói với TV/nhạc hay nhận biết câu đã đủ nghĩa.
- Nhận dạng/xử lý: không thu thêm một lệnh khác trong lúc STT/agent đang xử lý. Khi đang phát giọng nói, cho phép nói chen để dừng đọc và thu lượt mới. Không tự gửi lại audio nếu mất kết nối.
- Phản hồi: phát bằng AudioContext đã được mở khi kích hoạt. Khi hỏi thêm hoặc cần xác nhận, chờ 20 giây, nhắc một lần và chờ thêm 20 giây; sau câu trả lời thông thường chờ nghe tiếp 7 giây. Ban đầu chờ 20 giây.
- Kết thúc: người dùng nhấn Aura, agent kết thúc theo lời người dùng hoặc hết thời gian chờ. Hội thoại phía backend vẫn tồn tại theo TTL hiện có.

Micro cần HTTPS hoặc localhost và hỗ trợ AudioWorklet. Client giới hạn mỗi câu khoảng 45 giây; server giới hạn PCM 60 giây, frame không quá 64 KB, không nhận lặp turn ID trong cùng kết nối. Khi backlog mạng quá lớn, client dừng phiên để tránh gửi lệnh trễ.

## Xác nhận bằng lời nói

Agent có hai tool chỉ dành cho voice:

- `finish_voice_turn`: câu trả lời để đọc, có đang chờ người dùng trả lời không và có kết thúc phiên không.
- `decide_pending_plan`: ghi nhận đồng ý/từ chối dựa trên toàn bộ ngữ cảnh. Tool không cho model chọn ID hoặc phiên bản khác.

VoiceSession đọc đầy đủ các bước/hiệu ứng từ kế hoạch backend rồi hỏi xác nhận. Chỉ sau khi client báo phát xong đoạn cuối, phiên mới đánh dấu kế hoạch đã được đọc. Nếu dừng đọc hoặc lỗi phát audio, kế hoạch chưa đủ điều kiện xác nhận bằng voice. Kế hoạch quá dài không bị cắt rồi hỏi đồng ý; người dùng được yêu cầu chia nhỏ.

Quyết định được chuyển sang backend **sau khi lượt hội thoại đã commit và trả lease**, tránh xung đột với khóa hội thoại đang xử lý. Backend tiếp tục kiểm tra chủ sở hữu, phiên bản, thời hạn, quyền, trạng thái hiện tại và policy. Thay đổi kế hoạch khiến xác nhận cũ không còn hợp lệ. Không dùng danh sách từ khóa “có/đồng ý” ở client để thực thi.

## Ngắt phiên, lỗi và đo thời gian

Đóng kết nối không đồng nghĩa hủy tác vụ đã dispatch: server để tác vụ hoàn tất và lưu kết quả, không phát lại hoặc tự hoàn tác. Người dùng có thể nói hủy yêu cầu hoặc kết thúc phiên; agent phân biệt theo ngữ cảnh.

Khi TTS đang phát, micro vẫn hoạt động với echo cancellation/noise suppression của trình duyệt. VAD yêu cầu tiếng nói liên tục ít nhất 240ms và ngưỡng âm lượng cao hơn khi phát loa. Khi phát hiện, client dừng TTS ngay và gửi `utterance.start` kèm `interrupted_turn_id`, giữ phần đầu câu trong pre-roll. Server chỉ nhận ngắt lời cho đúng lượt đang phát, không hủy tác vụ ghi đã dispatch. Audio xác nhận bị ngắt không được đánh dấu đã nghe đủ; sự kiện playback cũ không được xác nhận kế hoạch mới.

Khử vọng phụ thuộc trình duyệt, micro và loa; ngưỡng năng lượng chưa phân biệt chắc chắn tiếng người, TV hay tiếng vọng còn sót. Cần kiểm thử bằng loa/micro thật; có thể dùng tai nghe nếu loa gây ngắt nhầm. Friday KWS chỉ phát hiện keyword, chưa phân biệt người nói hoặc ngăn TV phát tên gây đánh thức.

Đầu phiên chờ 20 giây; sau câu trả lời thông thường chờ 7 giây. Khi đang hỏi rõ/xác nhận, chờ 20 giây, nhắc một lần rồi chờ thêm 20 giây trước khi tạm nghỉ. Aura hiện lý do kết thúc và giữ nội dung gần nhất. Mất mạng, micro bị ngắt hoặc kết nối mở quá 15 giây sẽ dừng phiên và cho phép mở lại; không tự gửi lại lệnh. Bắt đầu phiên lại dùng ID hội thoại đã lưu, nhưng không thừa kế quyền xác nhận một kế hoạch chưa nghe trong phiên mới.

STT không nghe rõ sẽ hỏi nói lại mà không gọi agent. Lỗi có phản hồi bằng TTS khi còn dùng được; nếu TTS hỏng, client phát âm báo và hiển thị nội dung. Không coi lỗi audio là thao tác thiết bị thất bại. Phiên mất đăng nhập phải đăng nhập lại.

Server ghi timing STT, agent và TTS theo turn ID; không ghi raw audio hoặc nội dung câu nói vào log timing. Các event `metric` phục vụ chẩn đoán, không hiện chi tiết kỹ thuật trong luồng sản phẩm.

Xem [baseline độ trễ và cách đo lại](voice-latency.md). Công cụ `tools/measure_voice_latency.py` đo các câu chỉ đọc qua Docker với LLM thật; phân biệt thời gian nhận WAV với thời gian chờ VAD và phát âm thanh trên trình duyệt.

`tools/measure_voice_browser.mjs` đo bằng Edge với micro tổng hợp đi qua AudioWorklet/VAD thật và service Docker/LLM thật. Hook phát `homate:voice-metric` và Performance Mark `homate-voice:first-play` cho lần phát `progress`/`reply` đầu mỗi lượt: khoảng từ khung nói cuối tới `AudioBufferSource.start()`, thời gian endpoint, queue, decode và ước tính output latency của AudioContext. Đây là phép đo trong browser, chưa phải đo âm thanh vật lý từ micro tới loa; không ghi nội dung hoặc token vào event timing.

## Giao thức WebSocket

| Chiều | Sự kiện | Nội dung |
|---|---|---|
| Client → server | `start` | Token, ID hội thoại cũ nếu có, `audio_mode: segments` để bật audio theo đoạn |
| Client → server | `utterance.start` | Turn ID UUID mới; `interrupted_turn_id` nếu ngắt TTS đang phát |
| Client → server | Binary | PCM16 little endian, mono 16kHz |
| Client → server | `utterance.end` / `utterance.discard` | Kết thúc câu / bỏ âm thanh ngắn |
| Client → server | `playback.done` / `playback.stop` / `playback.failed` | Kết quả phát, gắn turn ID; `done` có `sequence` đoạn cuối |
| Client → server | `close` | Đóng phiên thu/phát |
| Server → client | `ready`, `state`, `transcript`, `reply` | Vòng đời và nội dung; reply có ID hội thoại |
| Server → client | `audio` rồi Binary | WAV từng đoạn, `sequence`, `last`, `kind: reply/progress`; client không opt-in nhận một WAV |
| Server → client | `progress` | Câu chờ tạm thời, không thay `reply` hoặc lịch sử |
| Server → client | `error`, `metric`, `closed` | Lỗi, timing, lý do kết thúc |

REST `/api/ai/speech/transcribe` và `/api/ai/speech/synthesize` vẫn là API speech có xác thực để chẩn đoán; Aura không gọi chuỗi REST STT/chat/TTS nữa. Các màn hình voice demo, HITL/clarify cũ và `/ws/voice` client cũ đã được gỡ.

## Chạy và kiểm thử

```bash
docker compose up -d --no-deps --build ai-service speech-service web
```

Với local development, chạy thêm speech service:

```powershell
.\.venv\Scripts\python.exe -m pip install -r apps/speech-service/requirements.txt
.\.venv\Scripts\python.exe apps/speech-service/download_models.py
.\.venv\Scripts\python.exe apps/speech-service/download_kws_models.py
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir apps/speech-service --host 127.0.0.1 --port 9020
```

AI service dùng `STT_URL` trỏ tới port 9020 và `KWS_URL=ws://127.0.0.1:9020/kws`. TTS của nhà gọi backend qua `BACKEND_URL`; backend dùng `LOCAL_TTS_URL` khi chọn Piper. Docker dùng hostname `speech-service` cho local speech và KWS. `TTS_URL` còn được giữ cho adapter local riêng, không quyết định TTS Aura. Xem [getting started](getting-started.md) cho các service còn lại.

Các test `test_voice_session.py`, `test_tool_agent.py`, `voice.spec.ts`, `voiceEndpoint.spec.ts` kiểm tra phiên nhiều lượt, xác thực, audio frame, ràng buộc xác nhận và endpointing mà không cần gọi LLM thật. Để thử bằng micro, nhấn Aura và lần lượt nói câu đầy đủ, câu thiếu phòng, trả lời bằng tên phòng, rồi thử một yêu cầu cần xác nhận. Quan sát rằng mỗi lần trả lời không cần nhấn lại nút gửi.

## Ngữ nghĩa trạng thái và xác nhận thực thi

Snapshot dùng chung cho chat và voice có `state_fields` cho từng thuộc tính: `setting` (cài đặt lưu), `operating_state` (trạng thái báo cáo), `measurement` (số đo), `unknown` (chưa khai báo). Catalog ngữ nghĩa nằm ở `application/device_observations.py` của backend, theo schema thuộc tính/loại thiết bị, không theo ID hoặc câu nói. Thuộc tính mới chưa được mô tả giữ `unknown`; cần bổ sung ngữ nghĩa khi tích hợp thiết bị mới. `controls.when` vẫn chỉ là điều kiện thao tác ghi.

`observation` bổ sung adapter, trạng thái kết nối và thời điểm lưu state. `snapshot_read_at` là thời điểm đọc snapshot; `state_saved_at` lấy từ `devices.last_seen_at`, không phải timestamp đo riêng từng thuộc tính. Heartbeat MQTT chỉ chứng minh kết nối, không chứng minh số đo mới. Hiện hệ thống chưa lưu timestamp đo riêng, nên `measured_at=null`, `measurement_freshness=unknown`; không tạo giả độ mới. Thiết bị offline/không rõ kết nối phải được diễn đạt là dữ liệu lần cuối/chưa xác minh. Không cần migration cho thay đổi này.

Agent trả đúng thông số được hỏi: cài đặt lưu có thể còn khi nguồn tắt, nhưng không được gọi là số đo hay chứng minh đang hoạt động. Trạng thái tắt cũng không tự phủ định một cài đặt còn trong dữ liệu. Field thiếu không tự biến thành 0.

Voice kết thúc qua `finish_voice_turn`, với `purpose` là `answer`, `clarification` hoặc `review_plan`. Provider được yêu cầu chọn tool; output văn bản tự do không được phát trực tiếp mà được yêu cầu sửa theo hợp đồng. `clarification` dành cho thông tin/ý định/phương án còn thiếu, không phải hỏi duyệt thực thi thay cho `propose_plan`.

`review_plan` chỉ hợp lệ nếu context có kế hoạch backend thật. Nếu chưa có, runtime trả lỗi tool để agent chuẩn bị kế hoạch hoặc hỏi rõ phần còn thiếu; không commit/phát câu xác nhận đó. Khi có kế hoạch, yêu cầu đọc lại gắn với ID và version, VoiceSession kiểm tra lại và dựng câu xác nhận từ kế hoạch backend, bỏ nội dung đọc lại do model tự viết. Quy tắc nghe hết audio trước khi đồng ý vẫn giữ nguyên. Đây là kiểm tra hợp đồng và ràng buộc kế hoạch; việc hiểu ý định và chọn đúng purpose vẫn là nhiệm vụ của model, không có bộ regex nhận diện mọi câu xác nhận tự nhiên.

### Căn chỉnh audio sau wake word

Timestamp decoder của Sherpa có thể bắt đầu lại sau im lặng. Khi có trigger, speech-service kiểm chứng keyword trên cửa sổ audio tối đa 2 giây mới nhất và cộng vị trí đầu cửa sổ để lấy mốc toàn phiên. Không chuyển timestamp decoder dài hạn trực tiếp sang browser. Audio chỉ giữ trong RAM; chỉ giải mã kiểm chứng khi có trigger. Trigger không kiểm chứng được sẽ không đánh thức. Thử hồi quy với `tools/test_kws.py --wav path/to/friday.wav --lead-seconds 10`; xem kết quả và giới hạn trong [voice-latency.md](voice-latency.md).
