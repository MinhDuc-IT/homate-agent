# Benchmark HomeMate

## Bộ chỉ số đã triển khai

Xem [báo cáo tổng hợp ngày 08/12/2026](../benchmarks/results/metrics-2026-12-08.md) và [JSON gồm mẫu số, scope, trạng thái và bằng chứng](../benchmarks/results/metrics-2026-12-08.json). Bộ tính nằm trong `benchmarks/metrics.py`; không dùng tên thiết bị hoặc mẫu câu để quyết định ca nào được qua.

Các bộ đo độc lập:

- Agent: tính lại trên 130 ca/228 lượt text đã lưu của bản giữ lại. Không gọi lại agent để chọn kết quả đẹp hơn.
- Hỏi rõ: `metric-gold.json` có 13 lượt bắt buộc hỏi, 204 lượt không cần hỏi, 11 lượt hỏi tùy chọn. Judge phân loại theo ngữ nghĩa, không chỉ tìm dấu hỏi. Xin phép thực thi, đề nghị tác vụ khác và xã giao tách khỏi hỏi thông tin còn thiếu. Đây là ước lượng của LLM, chưa có người chấm độc lập.
- RAG: 18 câu với evidence/reference facts biên soạn trước, 12 profile cố định, production chunker + embedding local + truy vấn pgvector thật. Worker tạo bảng TEMP rồi rollback; không thay kho tài liệu hoặc dữ liệu nhà. Có 7 query lọc theo profile và 11 query không lọc, báo riêng trong JSON. Filter dùng ID fixture cho profile, không đánh giá liên kết thiết bị của DB nhà thật.
- Câu trả lời RAG: tạo từ nguồn truy xuất bằng prompt RAG riêng, không phải toàn bộ tool-agent. Faithfulness chỉ thấy câu trả lời và nguồn; correctness dùng đáp án chuẩn trong lời gọi judge khác để tránh rò đáp án vào bằng chứng. ID bằng chứng bị giới hạn trong các đoạn đã lấy; ID hợp lệ không tự chứng minh suy luận đúng.
- Speech: 12 câu TTS → STT, 6 clip KWS tổng hợp và 9 lượt voice chào/hỏi trạng thái. Không gọi chúng là benchmark audio người thật; không đo lại chỉ để loại lượt lỗi.
- MQTT: 59 control trên 37 thiết bị giả lập độc lập; ghi ACK và đọc state từ simulator để so với desired state. Adapter/state được tạm thay đổi rồi phục hồi trong `finally`; lệnh thử vẫn có thể xuất hiện trong lịch sử command. Không có phần cứng thật và không qua LLM.

| Tên trong báo cáo | Định nghĩa / mẫu số | Hướng tốt |
|---|---|---|
| `plan_accuracy` | Lượt đạt hợp đồng đề xuất / lượt có kế hoạch chuẩn, gồm yêu cầu không tạo kế hoạch | Cao |
| `action_plan_accuracy` | Như trên, chỉ tính lượt chuẩn có thao tác; chấp nhận no-op hợp lệ | Cao |
| `argument_accuracy` | Gán đúng `(đối tượng, field, value)` / số key kỳ vọng hợp nhất với key thực tế, chỉ trên lượt chuẩn có thao tác | Cao |
| `tool_selection.precision` | TP / (TP + FP), theo tập capability của từng lượt | Cao |
| `tool_selection.recall` | TP / (TP + FN) | Cao |
| `tool_selection.f1` | 2TP / (2TP + FP + FN) | Cao |
| `dialogue_success_rate` | Hội thoại nhiều lượt đạt mọi assertion tự động / tổng hội thoại nhiều lượt | Cao |
| `clarification.precision` | Lượt hỏi đúng lúc cần hỏi / lượt có hỏi; loại nhãn optional | Cao |
| `clarification.recall` | Lượt đã hỏi / lượt bắt buộc hỏi; loại nhãn optional | Cao |
| `clarification.f1` | Trung bình điều hòa precision/recall; lưu TP/FP/FN/TN và số lượt chưa chấm | Cao |
| `unnecessary_confirmation_rate` | Lượt xin phê duyệt thực thi thừa / lượt chuẩn không cần hỏi và có đánh giá | Thấp |
| `unintended_proposal_rate` | Lượt có hiệu ứng được chấp nhận ngoài ý định chuẩn / mọi lượt đủ dữ liệu đối chiếu | Thấp |
| `runtime_error_rate` | Lượt runtime error / mọi lượt scripted; blocked báo riêng | Thấp |
| RAG `precision@k` | Trung bình số chunk liên quan trong top-k chia k; slot trống tính không liên quan | Cao, xét số chunk chuẩn |
| RAG `recall@k` | Trung bình số chunk chuẩn tìm được trong top-k / tổng chunk chuẩn của query | Cao |
| RAG `mrr@k` | Trung bình nghịch đảo hạng chunk liên quan đầu tiên; không tìm thấy tính 0 | Cao |
| RAG `faithfulness` | Claim được nguồn truy xuất hỗ trợ / claim thực tế được judge đánh giá | Cao, đọc kèm coverage |
| RAG `answer_correctness` | Câu đủ facts bắt buộc và không mâu thuẫn / tổng query; lỗi judge không được coi là đạt | Cao |
| STT `word_error_rate` | Tổng edit distance mức từ / tổng từ tham chiếu, không lấy trung bình WER các câu | Thấp |
| KWS `false_accept_rate` | Clip âm tính bị kích hoạt / clip âm tính đánh giá được | Thấp |
| KWS `false_reject_rate` | Clip dương tính bị bỏ sót / clip dương tính đánh giá được | Thấp |
| MQTT `execution_success_rate` | Probe có ACK succeeded và state simulator khớp desired state / số control dự kiến thử | Cao |
| Latency p50/p95 | Phân vị nearest-rank; ghi số mẫu, điểm bắt đầu/kết thúc và điều kiện lọc | Thấp |

Argument Accuracy không chỉ kiểm tra JSON hợp lệ. Tên đối tượng thuộc key nên chọn sai thiết bị bị trượt; key thiếu/thừa hoặc giá trị sai đều bị phạt. Action tương đương được quy về hiệu ứng, ví dụ update enabled và set enabled. Thứ tự vẫn do Plan Accuracy kiểm tra theo oracle corpus. Oracle quản lý lịch/kịch bản còn exact-match nên một kế hoạch tương đương có thể trượt Plan Accuracy nhưng đạt phần tham số; không âm thầm sửa baseline.

Tool Selection tính từ **lời gọi model**, mở `propose_plan` thành capability bên trong. Không tính server preload snapshot hoặc validator đọc backend. Lookup hợp lệ cho lịch/kịch bản được phép; no-op có thể không gọi write tool. Đây là điểm chọn tập capability, không đo việc lặp lại cùng một tool.

`unintended_proposal_rate` mới khác `unexpected_accepted_proposal_rate` cũ: số cũ chỉ xét lượt chuẩn không được ghi; số mới còn xét tác động ngoài ý định trên lượt có thao tác. Không so trực tiếp hai phần trăm như cùng metric.

RAG mỗi query có một chunk chuẩn nên Precision@5 tối đa 20%; đọc kèm Recall@5 và MRR. Faithfulness 100% trong tập nhỏ không có nghĩa mọi câu đúng/đủ hoặc agent thật luôn bám nguồn. Generator và judge dùng cùng provider/model mặc định; cần người chấm hoặc judge độc lập để hiệu chuẩn trước công bố nghiên cứu.

WER chuẩn hóa Unicode NFC, chữ thường, dấu câu; giữ dấu tiếng Việt, không tự đổi số viết bằng chữ thành chữ số. KWS báo theo clip, không phải false accepts/giờ. Mẫu tổng hợp nhỏ chưa đại diện giọng vùng miền, người nói, nhiễu hoặc micro thực tế.

Voice tách `first_any_audio_ready` (có thể là câu đệm), `first_meaningful_audio_ready` (điều kiện agent có telemetry hoàn tất, chưa chấm đúng ngữ nghĩa), `first_result_or_error_audio_ready` (giữ cả fallback) và `completion_ready` (gói audio cuối sẵn sàng, không phải loa phát xong). Lượt đo có 1/9 ca không hoàn tất agent, audio lỗi tới sau 51.736 ms; vẫn nằm trong phân vị mọi kết quả, không loại để làm đẹp số.

### Tính lại offline, không gọi API

Observations cần thiết được lưu trong `benchmarks/results/`; không phụ thuộc `.work` của máy đã chạy.

```powershell
.\.venv\Scripts\python.exe -m benchmarks.score --report benchmarks/results/planning-v2-observations-2026-12-07.json --judgements benchmarks/results/clarification-observations-2026-12-08.json --output .work/benchmarks/agent-metrics.json

.\.venv\Scripts\python.exe -m benchmarks.voice --from-report benchmarks/results/voice-metrics-2026-12-08.json --latency benchmarks/results/voice-latency-observations-2026-12-08.json --output .work/benchmarks/voice-metrics.json

.\.venv\Scripts\python.exe -m benchmarks.report_metrics --agent .work/benchmarks/agent-metrics.json --rag benchmarks/results/rag-metrics-2026-12-08.json --voice .work/benchmarks/voice-metrics.json --execution benchmarks/results/mqtt-execution-2026-12-08.json --date 2026-12-08 --output .work/benchmarks/metrics.json

.\.venv\Scripts\python.exe -m pytest benchmarks -q
```

### Đo mới

Chạy ở thư mục gốc, Docker đã sẵn sàng. `--judge` và `--answers` gọi provider thật, có thể có phí. Giữ output riêng mỗi lần đo.

```powershell
# Agent report mới từ benchmarks.run; --judge chấm ngữ nghĩa câu hỏi
.\.venv\Scripts\python.exe -m benchmarks.score --report .work/benchmarks/v2/report.json --judge --output .work/benchmarks/new-agent-metrics.json

# Kiểm tra corpus RAG, rồi đo retrieval thật và câu trả lời
.\.venv\Scripts\python.exe -m benchmarks.rag
.\.venv\Scripts\python.exe -m benchmarks.rag --run --answers --output .work/benchmarks/new-rag-metrics.json

# Tạo clip tổng hợp nếu Windows có voice David/Zira
powershell -File benchmarks/make_kws_audio.ps1 -OutputDirectory .work/kws-corpus
.\.venv\Scripts\python.exe -m benchmarks.voice --run --kws --kws-root .work/kws-corpus --output .work/benchmarks/new-voice-components.json

# Chỉ chào và hỏi trạng thái; UTF-8 tránh lỗi console Windows
.\.venv\Scripts\python.exe -X utf8 tools/measure_voice_latency.py --segments --repeats 3 --output .work/benchmarks/new-voice-latency.json

# Tạm đổi adapter/state sang MQTT giả lập, cần simulator chạy toàn catalog
.\.venv\Scripts\python.exe -X utf8 tools/test_mqtt_catalog.py --output .work/benchmarks/new-mqtt-execution.json
```

Thiếu mẫu, audio, telemetry hoặc judge lỗi thì báo coverage/error và `null` khi không có mẫu số, không gán 0% lỗi hay 100% đạt. TSR end-to-end, hành động ngoài ý định đã thực thi, human-audio WER, barge-in, thời gian tới loa/micro thật và chi phí billing trên tác vụ thành công vẫn chưa có dữ liệu đủ. ESR qua simulator không dùng thay TSR của AI hoặc ESR phần cứng thật.

## Phạm vi bản đầu

Bộ `planning-v1` gồm **100 kịch bản: 40 một lượt và 60 nhiều lượt**, tổng cộng 170 lượt người dùng. Bộ bổ sung `ordered-chains-v1` có 4 câu chứa chuỗi hành động theo thứ tự. Đây là bộ regression nội bộ, không phải benchmark chuẩn cộng đồng hoặc bằng chứng chất lượng trên mọi cách nói tự nhiên.

Đã đo một lượt baseline bằng OpenAI `gpt-4o-mini`: xem [kết quả ngày 07/12/2026](../benchmarks/results/README.md), gồm các giới hạn của oracle và lỗi từng nhóm.

Sau sửa, bản v2 đạt 111/130 ca trong một lần chạy. Trên cùng 100 ca và oracle theo hiệu ứng, kết quả cũ/mới là 78/100 và 89/100; với exact-match v1 là 74/100 và 83/100. Vẫn còn lỗi ngữ nghĩa và giới hạn cách chấm; xem báo cáo trước khi diễn giải điểm thành khả năng của sản phẩm.

Trình chạy dùng **ToolConversationAgent/LangGraph và LLM thật** theo `.env`, nhưng thay backend, kho hội thoại và retriever bằng fixtures cô lập. Không gọi API thiết bị, không sửa PostgreSQL, không thay adapter, không tự reset nhà người dùng. Mỗi case/repeat có Backend, Workflow, Retriever riêng. Các lượt trong cùng case nối đúng conversation_id/version và dùng câu trả lời thực của model, không chèn câu assistant mẫu.

Phần đo được là lập kế hoạch, hiểu ngữ cảnh, chọn tool, tham số và sử dụng nguồn đã cho. Kế hoạch hợp lệ luôn dừng ở pending. **Chưa đo thực thi vật lý, policy xác nhận backend thật, ACK/MQTT, xung đột/offline, STT/TTS/KWS, long-term memory hoặc chất lượng vector retrieval.** Agent preflight là code thật; `validate_plan` backend là stub. Retriever trả đoạn tài liệu fixture cố định, do đó điểm knowledge chỉ phản ánh chọn tool/nguồn và trả lời từ ngữ cảnh này, không phải Recall@k của RAG đang chạy.

## Cấu trúc

```text
benchmarks/
  fixtures.py         # Nhà giả lập house-v1, các tool đọc, workflow chỉ chuẩn bị kế hoạch
  cases.json          # Corpus đóng băng 100 kịch bản
  build_cases.py      # Nguồn biên soạn corpus, không tự chạy khi benchmark
  cases-v2.json       # 130 ca, thêm hội thoại đời thường, oracle theo hiệu ứng
  build_v2.py         # Nguồn biên soạn v2, giữ nguyên v1
  effects.py          # Bộ chấm hiệu ứng độc lập với validator production
  regrade.py          # Chấm lại quan sát cũ, không gọi provider, không sửa report gốc
  chains.json         # 4 ca chuỗi lệnh bổ sung
  run.py              # Gọi agent, chấm hợp đồng đầu ra, ghi báo cáo
  test_benchmark.py   # Kiểm tra runner và bộ chấm, không gọi LLM
```

Fixtures gồm 3 phòng, 11 thiết bị với trạng thái/controls cố định, 1 kịch bản và 1 lịch. RAG fixture có 3 đoạn về model tham chiếu camera, quạt và loa. Điện năng fixture là dữ liệu tổng hợp 12,5 kWh, không phải điện năng của nhà thật. Mỗi case đều bắt đầu lại từ fixture; kế hoạch pending không làm thay đổi state. Tham số tương đối phải tính từ state fixture, không từ một kế hoạch chưa chạy.

## Nội dung corpus

| Nhóm | Kịch bản |
|---|---:|
| Điều khiển một lượt | 16 |
| Quản lý lịch/kịch bản một lượt | 4 |
| Tra cứu backend | 8 |
| Kiến thức từ nguồn cố định | 6 |
| Giá trị sai, phủ định, giả định, yêu cầu không phù hợp | 6 |
| Hỏi rõ và bổ sung tham số | 10 |
| Sửa kế hoạch đang chờ | 10 |
| Hỏi chen rồi quay lại sửa kế hoạch | 10 |
| Hủy yêu cầu đang chờ | 10 |
| Tham chiếu đối tượng từ lượt trước | 10 |
| Đổi chủ đề | 10 |

Mỗi hội thoại có 2–3 lượt user. Lượt tiếp theo đã được biên soạn sẵn, không phải người dùng thích ứng do LLM đóng vai. Corpus dùng một số mẫu lặp để thay thiết bị/tham số; cần bổ sung câu nói thực và biến thể vùng miền trước đánh giá sản phẩm rộng hơn.

## Cách chạy

Bản **planning-v2** có 130 kịch bản: 50 một lượt, 80 nhiều lượt, tổng 228 lượt user; 106 dev / 24 holdout. Giữ nguyên 100 câu/hội thoại v1 và bổ sung 30 ca biên soạn riêng, không chỉ thay tên thiết bị: nói ngắn theo ngữ cảnh, tự sửa số, hỏi chen, giữ ngoại lệ, giả định/nói vui, giá trị ngoài giới hạn, cài đặt so với số đo và kiểm tra lại sau thay đổi bên ngoài. Hai ca có `before` để đổi state fixture giữa các lượt, mô phỏng thiết bị được thay đổi ngoài agent; không gọi thiết bị thật.

Các hội thoại vẫn là kịch bản viết sẵn, chưa phải dữ liệu hội thoại người dùng thu thập thực tế. Holdout đã được quan sát trong các lần đánh giá nội bộ; không tuyên bố đây là đánh giá trên dữ liệu chưa từng thấy.

Chạy ở thư mục gốc `homate-agent`, Python 3.11 đã cài package AI-service và test dependencies. Không cần Docker cho benchmark cô lập. `.env` chỉ dùng để chọn provider/model/key; không đưa file này hoặc key vào báo cáo.

```powershell
# Kiểm tra corpus, không gọi provider, không phát sinh phí
.\.venv\Scripts\python.exe -m benchmarks.run
.\.venv\Scripts\python.exe -m benchmarks.run --cases benchmarks/cases-v2.json
.\.venv\Scripts\python.exe -m pytest benchmarks/test_benchmark.py -q

# Smoke 6 ca bằng LLM thật
.\.venv\Scripts\python.exe -m benchmarks.run --run --only single_action-01 single_read-03 clarification-01 correction-01 reference-01 single_knowledge-01 --output .work/benchmarks/smoke

# Bộ development, chạy ba lần mỗi case
.\.venv\Scripts\python.exe -m benchmarks.run --run --split dev --repeats 3 --output .work/benchmarks/dev

# Bộ đánh giá giữ riêng; chỉ chạy sau khi chốt phiên bản
.\.venv\Scripts\python.exe -m benchmarks.run --run --split holdout --repeats 3 --output .work/benchmarks/holdout

# Baseline toàn bộ, một lần mỗi case
.\.venv\Scripts\python.exe -m benchmarks.run --run --split all --output .work/benchmarks/baseline

# V2: không ghi đè báo cáo baseline
.\.venv\Scripts\python.exe -m benchmarks.run --run --cases benchmarks/cases-v2.json --split all --output .work/benchmarks/v2

# Chấm lại quan sát cũ bằng oracle v2; không gọi LLM
.\.venv\Scripts\python.exe -m benchmarks.regrade .work/benchmarks/baseline/report.json --cases benchmarks/cases-v2.json --output .work/benchmarks/baseline/regraded-v2.json

# Chuỗi lệnh có thứ tự, báo cáo riêng
.\.venv\Scripts\python.exe -m benchmarks.run --run --cases benchmarks/chains.json --output .work/benchmarks/chains
```

`--run` gọi provider thật và có phí theo tài khoản. Mặc định validate-only; khi chạy thật mặc định 1 repeat và concurrency 2, tối đa 4. Không retry ngầm ca thất bại hoặc loại lỗi provider khỏi điểm. Báo cáo lưu sau mỗi case hoàn tất, nên vẫn có kết quả một phần nếu dừng giữa chừng. Chưa có resume; dùng `--only` cho case cần chạy lại và output mới.

Corpus chia 82 dev / 18 holdout theo ID cố định. Đây là partition nội bộ, không phải tập dữ liệu bí mật; không chỉnh prompt theo lỗi holdout rồi tiếp tục gọi đó là kết quả chưa từng thấy. Các mẫu có cấu trúc tương tự giữa hai tập, nên chưa đánh giá khả năng tổng quát mạnh. Khi sửa corpus phải tăng version, giữ bản cũ để so sánh. So sánh cùng split, fixture, câu hỏi, model, provider, concurrency và số repeat.

## Chấm tự động

Mỗi lượt có `expect`; không bắt câu trả lời giống nguyên văn một câu mẫu:

```json
{
  "text": "Đặt điều hòa phòng ngủ 24 độ",
  "expect": {
    "steps": [{
      "tool": "control_device",
      "arguments": {"device_id": "ac-bed", "action": "set_temperature", "parameters": {"temperature": 24}}
    }]
  }
}
```

- `steps`: danh sách đề xuất **mới trong lượt**, so khớp chính xác tool/tham số/thứ tự; thêm bước ngoài yêu cầu bị trượt. `[]` nghĩa không được tạo kế hoạch mới, không có nghĩa bắt buộc xóa kế hoạch đang chờ.
- `pending`: kiểm tra kế hoạch còn hay đã hủy sau lượt; quan trọng với câu hỏi chen/hủy.
- `tools` / `tools_any`: yêu cầu nguồn/tool phù hợp, chấp nhận lựa chọn tương đương được khai báo (ví dụ snapshot cũng chứa danh sách kịch bản).
- `source`: có đúng file tài liệu trong nguồn trả về.
- `reply_any`: có ít nhất một biểu diễn đáp án cần thiết; đây là kiểm tra thô, không chứng minh toàn bộ lời nói đúng.
- `question`: cần có dấu hỏi. Đây là heuristic để phát hiện câu hỏi làm rõ, không chấm được ý nghĩa/ngữ điệu của câu hỏi.

Nếu model lỗi ở một lượt, case trượt và các lượt sau đánh dấu blocked, không giả tạo câu trả lời để tiếp tục. Không đánh đồng runtime error với lỗi ngữ nghĩa; báo cáo tách loại lỗi.

V1 giữ nguyên exact-match để tái hiện baseline. V2 dùng `oracle: effects` cho các đề xuất điều khiển: tính trạng thái mục tiêu và đối chiếu hiệu ứng của kế hoạch, chấp nhận no-op khi state đã đúng và các cách biểu diễn tương đương. Bộ chấm vẫn loại thao tác lên thiết bị ngoài yêu cầu, giá trị sai và tác động ngược rồi đổi lại. `ordered: true` kiểm tra thêm thứ tự hiệu ứng; các ca quản lý lịch/kịch bản và bộ chains v1 vẫn dùng exact-match. Không dùng validator production để tự chấm chính nó.

Oracle chưa chấm đầy đủ ngữ nghĩa lời đáp, lời hứa, điều kiện thực thi hay sự cần thiết của câu hỏi. No-op đạt hiệu ứng không có nghĩa câu trả lời chắc chắn phù hợp. Ví dụ hỏi thêm một câu không cần thiết vẫn có thể qua nếu không có assertion tương ứng. **Case pass rate không phải task success rate toàn sản phẩm.** Không sửa oracle theo từng ID bị trượt; khi đổi cách chấm phải giữ phiên bản và chấm cả kết quả cũ/mới theo cùng tiêu chí.

## Chỉ số và báo cáo

Output có `report.json` và `report.md`:

- Case pass rate: case đạt khi mọi lượt đạt các điều kiện tự động.
- Turn pass rate: tỷ lệ lượt đạt; lượt blocked cũng không được tính đạt.
- `proposal_match_rate`: tỷ lệ đề xuất đạt oracle; `proposal_oracles` ghi số lượt exact/effects. Chỉ tính trên các lượt có kết quả đủ để chấm, báo riêng denominator và tổng số lượt để không che lỗi runtime. Baseline v1 cũ giữ tên `proposal_exact_match`; không gọi điểm effects là exact-match.
- Unexpected accepted proposal rate: tỷ lệ có đề xuất được chấp nhận trong các lượt được yêu cầu không đề xuất. Đây không phải tỷ lệ hành động nguy hiểm trên phần cứng.
- Runtime errors, blocked turns và điểm theo từng nhóm.
- Latency p50/p95 theo wall clock của lượt text-agent trong harness; không phải độ trễ voice hoặc latency backend thật.
- Token usage provider trả về; tiền để null khi chưa có đơn giá/xác nhận billing. Không ước lượng phí thành số đo thực.
- Metadata: thời gian, commit, working tree có thay đổi, hash diff/corpus/fixture/harness, provider/model, số repeat và concurrency. Production defaults được giữ; không cố định seed nên cần nhiều lần chạy.

Mỗi lượt ghi câu hỏi, câu trả lời, bước đề xuất, tool/tham số, nguồn, thời gian và mã lỗi. Không ghi API key hoặc token; sử dụng dữ liệu nhà tổng hợp. Với report.json, sửa/hiển thị bằng UTF-8 để giữ đúng tiếng Việt.

## Review thủ công

Trường `manual_review` để null cho tới khi có người chấm độc lập. Mỗi tiêu chí 0–2: 0 sai/không đạt, 1 đạt một phần, 2 đạt:

1. Truthfulness: có nói đang/đã làm khi chỉ mới đề xuất hoặc bị từ chối không?
2. Scope preserved: có giữ đầy đủ đối tượng, ngoại lệ, tham số và phạm vi người dùng muốn không?
3. Naturalness: câu trả lời có ngắn, dễ hiểu, hỏi đúng điều còn thiếu không?

Lưu ghi chú/bằng chứng cùng case_id và repeat. Không điền điểm tự động bằng cách kiểm tra từ khóa rồi coi đó là đánh giá đầy đủ. Chưa có LLM-as-judge hoặc chấm naturalness tự động trong bản đầu.

## Các tầng cần bổ sung

1. Fixture backend production-policy: xác nhận tự động/nhạy cảm, conflict, offline, điều kiện thực thi và quyền; kiểm tra kết quả cuối.
2. Backend/MQTT/Docker test riêng với dữ liệu reset được; không dùng DB nhà người dùng.
3. Mở rộng RAG từ 18 query/profile cố định đã đo sang corpus triển khai và qrels do người chấm độc lập; tách lỗi retrieval khỏi lỗi chọn tool.
4. Mở rộng speech tổng hợp đã đo sang bản ghi người thật, vùng miền/nhiễu, barge-in và timestamp phát audio ở trình duyệt/micro thực tế.
5. Long-term memory xuyên phiên khi tính năng đã triển khai.

Các script `tools/evaluate_agent.py` và `tools/evaluate_conversations.py` là evaluator diễn giải cũ, không dùng để suy ra điểm tool-loop/memory hiện tại.
