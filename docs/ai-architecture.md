# Kiến trúc AI HomeMate

Chính sách hiện tại: backend tự thực thi kế hoạch thông thường hợp lệ; thao tác nhạy cảm/phạm vi lớn chờ xác nhận cả chuỗi. `propose_plan` chỉ gửi đề xuất, không được tự quyết định bỏ xác nhận. Backend ghi receipt và quyết định phản hồi; xem [chính sách hiện hành](agent-workflow.md). Những mô tả “mọi thao tác ghi chờ xác nhận” bên dưới là cơ chế cũ.

Chat/Aura hiện dùng vòng lặp tool native tại `agent/tool_agent.py`: LLM nhận hội thoại → chọn tool → nhận kết quả tool → chọn bước tiếp theo hoặc trả lời/hỏi rõ. Không bắt model quản lý các nhãn `relation`/`task_action`. Tool đọc chạy trực tiếp; `propose_plan` kiểm tra cả batch và chuyển backend tạo kế hoạch chờ xác nhận. Model không có tool thực thi ghi. Hội thoại/tool messages được lưu theo phiên PostgreSQL hiện có. Xem mục “Luồng chat hiện tại” trong [agent workflow](agent-workflow.md) cho graph, giới hạn và kiểm chứng; các mô tả interpreter dưới đây còn áp dụng cho observer `/analyze`.

AI service dùng LangGraph để diễn giải câu tự nhiên, làm rõ thông tin thiếu và tạo kế hoạch có kiểm tra. Backend giữ dữ liệu nghiệp vụ, quyền truy cập, hội thoại và quyền thực thi. Xem [agent workflow](agent-workflow.md) cho hợp đồng và xử lý lỗi.

```mermaid
flowchart LR
    W[Chat / Header Aura] --> A[AI service: LangGraph]
    A --> L[OpenRouter: interpreter / câu trả lời]
    A --> B[Backend: quyền, dữ liệu, kế hoạch]
    W -->|Xác nhận ID và phiên bản| B
    B --> P[(PostgreSQL: homate)]
    A --> R[RAG: ingestion / embedding / retrieval]
    R --> V[(PostgreSQL: rag / pgvector)]
    R -->|Xác thực| B
    A --> S[Speech: Sherpa-ONNX / Piper]
```

Các service nội bộ trao đổi qua HTTP cho backend/RAG/STT/TTS. KWS Friday dùng WebSocket streaming từ ai-service tới `/kws` của speech-service. KWS tiếng Anh và STT/TTS tiếng Việt chạy model riêng trong cùng `speech-service`, tách process khỏi AI/backend. RAG chạy riêng, dùng schema vector riêng trong cùng PostgreSQL. Frontend gọi API qua nginx/Vite proxy; voice dùng WebSocket hai chiều tới ai-service.

## Cấu trúc AI service

```text
homate_ai/
  agent/
    graph.py, state.py, runtime.py  # LangGraph hội thoại
    capabilities.py, tools.py      # Catalog và schema 18 tools
    interpretation.py              # Intent, Target, Evidence, báo cáo
    interpreter.py, prompts.py     # Structured output và few-shot
    analysis.py                    # Pipeline phân tích, snapshot
    grounding.py, validation.py    # ID, tham số, quyền, provenance
    dialogue.py, policy.py         # Làm rõ, hủy, phản hồi
    planner.py                     # Tập đối tượng, thứ tự, phụ thuộc
    models.py                      # Model reply/tool call/error
  clients/
    llm.py, backend.py, workflow.py, rag.py
  speech/
    service.py, client.py
  api/routes.py
  contracts.py, config.py, bootstrap.py
```

Graph chat: `load_dialogue → interpret → gather_data → plan_scope → ground → validate → decide → remember → commit`. Interpreter trả cả quan hệ hội thoại lẫn ý định lượt hiện tại trong một structured output. Node `remember` giữ yêu cầu đang chờ riêng với câu hỏi chen ngang và cập nhật memory từ kết quả đã kiểm tra. Retry đã hoàn tất kết thúc ngay ở bước load. State LangGraph sống trong request; backend quản lý state hội thoại bền vững, không lưu credential vào checkpointer.

## Tools và thực thi

Catalog gồm tra cứu snapshot/điện năng/kịch bản/lịch/lịch sử chạy, điều khiển thiết bị, quản lý kịch bản và lịch, chạy kịch bản và `search_knowledge`. Schema tools là hợp đồng; capability registry bổ sung quyền, tác động và dữ liệu cần đọc.

Mỗi lượt text/voice chưa được cache đều đọc snapshot theo quyền user. Server đưa kết quả đọc thật vào cặp lời gọi/kết quả `get_home_snapshot` trong transcript trước khi model suy luận. Cặp này được server chủ động tạo để cấp dữ liệu, không phải bằng chứng user đã chọn một thiết bị. Snapshot cũ trong transcript được đánh dấu lịch sử; lời user và câu trả lời trước vẫn được giữ để hiểu câu ngắn/hỏi tiếp. Dữ liệu mới không tự chọn đối tượng thay người dùng.

Snapshot mới được đặt **trước** lời user hiện tại để câu lệnh/câu bổ sung là thông điệp cuối lúc bắt đầu suy luận. Prompt nhấn mạnh việc giữ hành động và tham số từ hội thoại, ưu tiên lời sửa mới nhất và phân biệt manual sản phẩm với controls HomeMate. Không bổ sung bảng memory hay biến lưu riêng cho từng loại câu nói.

Ngân sách suy luận mặc định 25 giây tính từ `start_turn`; mỗi lần gọi LLM dùng phần thời gian còn lại, ngoài giới hạn 10 vòng. Timeout không hủy `commit`/thực thi backend sau khi gửi. Lease được dọn khi thất bại; log `agent_turn_failed` lưu request ID, mã lỗi và timing theo node/tool, không lưu câu nói, tham số hoặc token. Đây không phải cam kết latency toàn luồng vì STT, đọc tool và commit có thời gian riêng.

`agent/device_contract.py` sinh `supported_actions` từ controls từng thiết bị: action, tham số bắt buộc, khoảng giá trị/enum và việc có cho phép tham số phụ. Đây là mô tả hợp đồng API, không phải bảng ánh xạ câu tiếng Việt hay tên thiết bị. `agent/tool_prompt.py` chứa hướng dẫn quyết định; validator/backend vẫn là nơi kiểm tra quyền, controls, trạng thái và điều kiện thực thi. Lỗi kế hoạch trả lại cả bước bị từ chối để model sửa cách biểu diễn, giữ nguyên ý định. ID lọc tài liệu phải thuộc snapshot trước khi gọi RAG.

Các thay đổi này không bảo đảm model luôn hiểu đúng ý định. Tự chọn đối tượng, từ chối nhầm hoặc thay giá trị vẫn cần được đo trên benchmark; không coi prompt là hàng rào kiểm chứng ngữ nghĩa tuyệt đối.

Một lời gọi `propose_plan` duy nhất đã qua kiểm tra sẽ kết thúc vòng model ở cả text và voice, chuyển sang commit/backend. Không gọi LLM thêm để viết lời xác nhận trước commit: vòng đó vừa tăng độ trễ vừa có thể sửa/hủy kế hoạch hợp lệ ngoài ý user. Kế hoạch lỗi vẫn trả kết quả cho model để sửa hoặc hỏi rõ; thông báo thực thi/xác nhận cuối thuộc backend.

Interpreter không tự gọi API ghi. Kết quả phải qua grounding/validation. Backend chuẩn bị kế hoạch, người dùng xác nhận đúng phiên bản, backend kiểm tra lại và thực thi lần lượt. Receipt lưu kết quả từng bước. Lỗi giữa chuỗi dừng phần còn lại; retry request/decision không chạy lại các bước đã nhận xử lý.

`/analyze` dùng pipeline chỉ đọc, không tạo kế hoạch. `/chat` có memory hội thoại PostgreSQL, clarification, correction và cancellation. Memory này chưa lưu sở thích dài hạn.

## Speech và RAG

TTS đi qua interface chung có `context`; `HomeSpeechSynthesizer` của AI service gọi backend `/api/dashboard/speech/synthesize`. Backend lấy nhà từ thành viên đã xác thực, chọn Piper/Gemini từ cấu hình chung của nhà, giữ API key mã hóa và chuyển chỉ dẫn giọng điệu theo ngữ cảnh đã xác định. Chỉ admin được sửa cấu hình và nghe thử; mọi thành viên dùng giọng của nhà. KWS/STT vẫn local; Aura phát WAV theo đoạn, Gemini chưa stream PCM trực tiếp. Xem [speech providers](speech-providers.md).

Aura mở một phiên WebSocket, AudioWorklet gửi PCM 16kHz theo frame và VAD tự kết thúc câu. VoiceSession điều phối STT, agent và TTS, sau đó tự nghe tiếp. Agent hiểu câu trả lời ngắn trong cùng hội thoại server; tool riêng cho voice ghi nhận quyết định đồng ý/từ chối kế hoạch đã được đọc đầy đủ. VoiceSession gọi quyết định backend sau khi lượt agent commit, ràng buộc đúng ID và phiên bản; không dùng keyword ở frontend để thực thi. Chat/voice có ID hội thoại riêng theo tài khoản. Các màn hình/hook voice demo cũ đã được gỡ.

RAG trả nội dung và nguồn tài liệu để AI gắn citations. RAG không thay thế dữ liệu trạng thái thiết bị hoặc quyền thực thi của backend. Chưa hỗ trợ bước RAG phụ thuộc sau thao tác ghi trong cùng kế hoạch.

Xem [voice](voice.md), [RAG](rag.md), [cài đặt](getting-started.md), [workflow và evaluation](agent-workflow.md).
