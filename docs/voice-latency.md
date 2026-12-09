# Đo độ trễ voice

## Kiểm tra lại sau sửa context ngày 08/12/2026

Đã build/chạy lại AI và đo 3 lần cho chào hỏi, đọc điều hòa và hỏi tiếp phòng khác: 9/9 lượt có telemetry hoàn tất agent. First result audio p50/p95 **9.527/23.006 ms**, first any audio (gồm câu đệm) **3.177/4.025 ms**. Ca đầu có STT 16.055 ms; giữ nguyên trong báo cáo. Các workload benchmark khác chạy cùng thời gian nên chưa dùng lần đo này để kết luận tối ưu tốc độ. Không lặp lại fallback 51,7 giây trong 9 mẫu không chứng minh lỗi đã biến mất.

`ToolConversationAgent` giới hạn phần suy luận 25 giây từ `start_turn`, ngoài giới hạn 10 vòng. Mỗi lời gọi LLM dùng thời gian còn lại; timeout dọn lease và ghi timing an toàn vào log. Không hủy commit/thực thi backend khi đã dispatch; STT, đọc tool và commit không thuộc giới hạn này, vì vậy đây không phải deadline toàn luồng. Xem [observations](../benchmarks/results/fixes-2026-12-08/voice-after-observations.json), [metric latency](../benchmarks/results/fixes-2026-12-08/voice-after.json) và [kết quả agent/RAG](benchmark.md).

## Sửa mốc audio KWS ngày 02/12/2026

Sherpa 1.13.4 reset timestamp decoder sau im lặng; Python không trả offset và C API `start_time` cũng bằng 0 trong ca đã tái hiện. Bản cũ dùng timestamp này trực tiếp nên sau 10 giây chờ trả mốc khoảng giây 1, nằm ngoài ring 2 giây của browser.

Khi phát hiện keyword, speech-service giải mã kiểm chứng riêng trên tối đa 2 giây audio gần nhất, rồi cộng vị trí đầu cửa sổ để trả `end_sample` trên đồng hồ toàn phiên. Chỉ gửi sự kiện đánh thức nếu kiểm chứng được mốc. Không tăng ring browser, không chạy STT/LLM, không lưu audio xuống đĩa. Giải mã bổ sung chỉ diễn ra khi có trigger, có thêm chi phí xử lý lúc đánh thức.

Kiểm tra bằng giọng tổng hợp David/Zira sau 1 và 10 giây im lặng: cả bốn ca nhận được Friday với mốc đúng trong ring. Test qua nginx/AI sau 10 giây đạt; audio nói liền sau Friday vẫn được STT nhận đúng “BẬT ĐÈN PHÒNG KHÁCH”, không thực thi thiết bị. Các clip sau 30/60 giây im lặng không được model nhận diện trong lượt thử này (bản cũ cũng bỏ sót ở 30 giây); đây là giới hạn nhận diện còn tồn tại, không coi là test đạt. Chưa xác nhận bằng micro thật. Bảy test hồi quy alignment và transport AI đều đạt.

Chạy hồi quy bằng WAV:

```bash
.venv/Scripts/python.exe tools/test_kws.py --wav path/to/friday.wav --lead-seconds 10
```

## Mốc 7 ngày 01/12/2026

Đã thay gate VAD → STT → tìm câu gọi bằng **KWS streaming riêng cho Friday**. Browser truyền PCM 100ms liên tục khi chờ; speech-service dùng model GigaSpeech int8, CPU một thread, ngưỡng .35. Không chạy STT/LLM để tìm tên, không cần chờ hết câu. Sau khi đánh thức, buffer 2 giây chuyển phần sau keyword sang luồng STT tiếng Việt; hết hội thoại quay về chờ và reset KWS. Chi tiết và giới hạn tại [voice.md](voice.md#gọi-trợ-lý-bằng-giọng-nói-mốc-7).

Kiểm tra bản KWS: 170 test AI đạt, 19 test provider tùy chọn bỏ qua; 10 test browser KWS/voice/endpoint đạt. Số test AI giảm vì bộ test gate STT cũ đã được thay bằng test transport KWS, không phải đánh dấu bỏ qua các test lỗi. Một lượt browser đầu timeout khi build đồng thời; chạy lại cả bộ đạt 10/10. Build TypeScript/Vite thành công.

Smoke test qua Docker/nginx với giọng tiếng Anh tổng hợp Windows: Friday được phát hiện ở cả Microsoft David và Zira sau khi đã gửi 1,5 giây audio (bao gồm 0,5 giây im lặng đầu), trước khi hết clip; wall time của script lần lượt khoảng 1,67s và 1,88s. Bốn mẫu Monday/ready với hai giọng không kích hoạt. Script gửi PCM theo nhịp 100ms và đợi ack, nên đây không phải đo micro-to-ear hoặc ngưỡng độ trễ sản phẩm. Không gọi STT/LLM hoặc ghi thiết bị trong các smoke test này.

Đã kiểm tra ghép Friday với audio tiếng Việt nói liền: phần audio sau alignment KWS được STT nhận đúng “BẬT ĐÈN PHÒNG KHÁCH”, không chạy agent hoặc ghi thiết bị. Các file audio tổng hợp và probe ở `.work` không đưa vào Git. Test browser cũng kiểm tra trạng thái standby ban đầu có `turn_id: null`, tránh bị bộ lọc lượt đã ngắt bỏ qua.

Đường Edge → AudioWorklet → nginx → AI → KWS thật đã được kiểm tra với micro giả lập phát WAV Friday: chuyển standby sang listening, sau 1,8 giây không phát sinh `utterance.start`, transcript hoặc reply ngoài ý muốn. Đây là kiểm chứng pipeline browser, chưa thay thế micro/loa vật lý.

Một phép thử xử lý model trực tiếp, sau khi nạp model, mất khoảng 0,40 giây wall time cho clip 2,90 giây. Đây không phải %CPU/RAM, benchmark tải dài hạn hoặc nhiều micro. Chưa đo giọng người thật, tiếng vọng/TV hay tỷ lệ false activation trong môi trường sống. Các bảng latency phía dưới vẫn là phép đo trước mốc 7, không cộng thêm độ trễ wake vào số liệu cũ.

## Kiểm tra chất lượng sau sửa ngày 30/11/2026

Đã bổ sung ngữ nghĩa thuộc tính và thông tin kết nối/thời điểm lưu trạng thái vào snapshot; voice hoàn tất bằng tool có purpose và chỉ đọc xác nhận thực thi từ kế hoạch backend. Chi tiết hợp đồng và giới hạn timestamp tại [voice.md](voice.md#ngữ-nghĩa-trạng-thái-và-xác-nhận-thực-thi).

Chạy lại 8 lượt bằng Edge/Docker/STT/LLM/TTS thật, 2 lượt mỗi loại, với `gpt-4o-mini`: chào, hỏi nhiệt độ đặt điều hòa phòng khách, hỏi tiếp phòng ngủ, yêu cầu mở khóa cửa. Kiểm tra thủ công các phản hồi: 2/2 lượt phòng khách nêu đúng 23°C dù nguồn đang tắt; 2/2 lượt hỏi tiếp nêu đúng 22°C. Kiểm tra API: 2/2 yêu cầu mở khóa tạo kế hoạch `pending` trước khi phát câu hỏi đồng ý. Bài thử không gửi đồng ý và không mở khóa cửa. Mỗi lượt dùng một lần gọi LLM.

Artifact: `.work/voice-semantics-2026-11-30.json`. Đây là kiểm tra hồi quy với số mẫu nhỏ, không chứng minh mọi cách nói đều đúng. Độ trễ kết quả quan sát 3,207–10,626 giây; thời gian gọi LLM 1,954–9,263 giây. Có câu chờ và một lượt chờ hàng đợi audio 346ms. Không dùng bộ đo này để khẳng định tốc độ cải thiện so với hôm trước; thay đổi hiện tại ưu tiên ngữ nghĩa dữ liệu và kế hoạch xác nhận. Chưa kiểm tra tiếng vọng với micro/loa thật.

Kiểm thử gồm snapshot trên PostgreSQL tạm (19 test workflow đạt), phân loại cài đặt/trạng thái/số đo/thuộc tính chưa biết, dữ liệu offline và timestamp chưa rõ; voice từ chối review không có kế hoạch, sửa output không đúng hợp đồng, đọc lại kế hoạch đúng ID/version và không tự phê duyệt. Các số đo ngày 28–29/11 bên dưới là lịch sử trước sửa.

Trạng thái mốc 6 ngày 29/11/2026: đã có snapshot thiết bị mới mỗi lượt, giảm một vòng LLM cho truy vấn thiết bị và đề xuất voice đã hợp lệ, chuẩn bị TTS song song với SSE/commit, VAD 700ms và đo first-play trong browser. Các số baseline bên dưới giữ nguyên để phân biệt phiên bản và cách đo; kết quả mới nằm ở mục cuối tài liệu. Không coi chênh lệch giữa các đợt là A/B kiểm soát provider.

Baseline ngày 28/11/2026, Docker đang chạy trên máy phát triển, qua nginx tại localhost:5173. Ba loại câu, mỗi loại 3 lượt, chạy tuần tự; tổng cộng 9 lượt qua LLM đang cấu hình. Không yêu cầu thay đổi trạng thái thiết bị. Hội thoại test được đóng sau khi đo.

## Kết quả

Giá trị trung vị, đơn vị giây. Mỗi cột tính trung vị riêng nên tổng các cột thành phần có thể khác trung vị tổng.

| Câu thử | STT | Agent | TTS | Nhận đủ WAV sau khi gửi câu | Cộng ước tính VAD |
|---|---:|---:|---:|---:|---:|
| Xin chào HomeMate | 0,065 | 1,238 | 0,177 | 1,494 | 2,394 |
| Điều hòa phòng khách đang đặt bao nhiêu độ? | 0,091 | 3,865 | 0,391 | 4,388 | 5,288 |
| Còn phòng ngủ thì sao? (tiếp câu trên) | 0,072 | 1,483 | 0,390 | 2,006 | 2,906 |

Khoảng thời gian nhận đủ WAV: câu chào 1,260–2,375 giây; đọc thiết bị 3,489–4,444 giây; câu tiếp nối 1,923–2,340 giây. Cả 9 lượt hoàn tất agent và nhận WAV. Đây không phải kết luận rằng mọi câu lệnh đều ổn định; lỗi agent lặp bước trước đó vẫn chưa được xử lý.

Tính trên tổng thời gian của 9 lượt, agent chiếm **84,4%**. Timing agent bao gồm vòng LLM, tool, kiểm tra và commit backend; chưa phân rã thời gian từng lần gọi LLM/tool. Chưa đủ bằng chứng để quy toàn bộ thời gian này cho provider hoặc số vòng suy luận. STT/TTS hiện chưa phải phần chậm nhất trong các mẫu này.

## Cách đo và giới hạn

- Đầu vào là WAV do Piper tạo, chuyển thành PCM16/16kHz rồi gửi qua WebSocket thật. Không dùng micro thật; các frame gửi liên tiếp, không mô phỏng thời gian nói.
- Đồng hồ client bắt đầu ngay trước `utterance.end`, dừng khi nhận đủ binary WAV phản hồi. Thu thêm timing STT, agent, TTS từ server và thời điểm nhận text.
- Cột VAD cộng **ước tính 900ms** theo cấu hình endpointing hiện tại; không phải phép đo acoustic từ lúc người thật ngừng nói. Chưa tính giải mã WAV, lịch phát của trình duyệt hoặc độ trễ loa. Vì vậy không gọi đây là thời gian thực đo đến âm thanh đầu tiên.
- Độ dài âm thanh trả lời khoảng 2–5,3 giây, tách khỏi thời gian chờ nhận WAV.
- Hệ thống đã chạy trước phép đo; không đo cold start/model loading. Việc tạo audio đầu vào cũng làm nóng đường TTS. Không đo tải đồng thời, RAG, ghi thiết bị hay xác nhận kế hoạch.
- STT nhận tên HomeMate thành “HABI” ở câu chào. Các câu hỏi thiết bị và tiếp nối trong bộ mẫu được nhận đúng nội dung. Timing không thay thế đánh giá chất lượng nhận dạng.
- Chỉ 3 mẫu mỗi loại; không suy ra p95/p99 hoặc SLA từ bộ đo này.

## Chạy lại

```powershell
.venv/Scripts/python.exe tools/measure_voice_latency.py --repeats 3
```

Cần Docker đang chạy và LLM đã cấu hình. Lệnh gọi provider thật, có thể phát sinh phí. Kết quả chi tiết gồm câu thử, transcript, phản hồi và timing được ghi tại `.work/voice-latency.json`; không lưu token hoặc audio. Script dùng tài khoản demo `minh-duc`, PIN `1234`; cần Python 3.11 như môi trường hiện tại.

## Đợt 2: phân rã agent

Đã thêm timing theo request bằng ContextVar, chạy lại cùng 9 lượt trên Docker. Các span chỉ chứa loại, tên node/tool, thời gian và trạng thái; không chứa prompt, tham số, kết quả tool hoặc token. Timing gửi qua event WebSocket `metric` sau agent, không lưu vào phản hồi/cache backend và không hiện trên Aura. Các span node bao hàm LLM/tool bên trong: không cộng tất cả span với nhau vì sẽ tính trùng.

| Loại câu | Lần gọi LLM mỗi lượt | Tổng LLM trung vị | Tool trung vị | Load hội thoại trung vị | Commit trung vị | Nhận đủ WAV trung vị |
|---|---:|---:|---:|---:|---:|---:|
| Chào hỏi | 1 | 1,154s | 0 | 0,080s | 0,099s | 1,817s |
| Đọc điều hòa phòng khách | 2 | 2,016s | 0,074s | 0,072s | 0,107s | 2,969s |
| Hỏi tiếp phòng ngủ | 1 | 1,735s | 0 | 0,067s | 0,102s | 2,340s |

Tổng các lần gọi LLM chiếm **91,1% thời gian agent** trong đợt này. Mỗi lần `complete` mất 0,758–4,718 giây; adapter hiện thực hiện một HTTP POST cho mỗi lần gọi. Timing bao gồm truyền mạng, provider xử lý và parse response, không phân biệt riêng các phần này. Câu đọc thiết bị có chuỗi: LLM chọn `get_home_snapshot` → tool đọc 69–80ms → LLM diễn đạt kết quả → commit. Backend đọc/commit chưa phải nút thắt chính ở bộ mẫu.

**Phát hiện chất lượng:** cả 3 lượt “Còn phòng ngủ thì sao?” không gọi tool đọc mới. Model dùng snapshot trong hội thoại trước để trả lời trạng thái, trái với yêu cầu đọc dữ liệu mới cho câu hỏi hiện tại. Vì vậy nhánh này không đủ điều kiện làm chuẩn hiệu năng cho một truy vấn trạng thái đúng. Không tối ưu bằng cách cố tình bỏ lượt tool; cần giải quyết tính mới dữ liệu trước khi so sánh tốc độ nhánh hỏi tiếp. Chưa sửa hành vi này trong đợt đo.

STT nhận “HomeMate” thành “Hoa Văn Minh” ở các mẫu chào đợt này; có một phản hồi model đính chính tên thay vì chỉ chào. Câu thiết bị/tiếp nối vẫn nhận đúng nội dung. Đây là quan sát chất lượng riêng, không phải lỗi timing.

Kết quả thay đổi so với đợt 1 do provider/độ dài câu trả lời và độ dao động từng lượt; chưa thay model hay tối ưu xử lý. Rebuild image giải quyết dependency lại theo khoảng phiên bản hiện có (uvicorn 0.54 → 0.55), nên hai đợt không phải A/B có dependency khóa cố định. Không kết luận mức cải thiện từ việc trung vị thấp hơn.

Đã kiểm tra lại 33 test tool agent/voice session, gồm không làm thay đổi kết quả replay/cache và không lưu timing vào backend. Chi tiết từng span được giữ trong `.work/voice-latency-detail.json`.

Chạy lại đợt đo có timing:

```powershell
.venv/Scripts/python.exe tools/measure_voice_latency.py --output .work/voice-latency-detail.json
```

## Bước đo tiếp theo trước khi tối ưu

1. Phân rã agent đã hoàn thành; cần bổ sung mẫu thực thi/xác nhận riêng nếu muốn kết luận cho các luồng đó. Bộ hiện tại chỉ đọc.
2. Đo trong browser từ khung tiếng nói cuối đến khi AudioContext bắt đầu phát, gồm VAD và decode.
3. Từ kết quả mới chọn giảm vòng gọi model, rút ngắn endpointing hoặc tạo/phát TTS sớm. Chưa thay đổi luồng hay model trong baseline này.

## Thử streaming theo đoạn

Đã bật SSE cho LLM voice, gom/kiểm tra toàn bộ tool call trước khi chạy. Audio kết quả sau commit được chia câu, tạo/phát tuần tự. Đây không phải đọc token LLM trực tiếp trong lúc model còn quyết định tool, và chưa phải streaming PCM từ model Piper. Không thêm lần gọi LLM để diễn đạt lại kết quả. Câu chờ trung tính phát một lần sau 2,5 giây nếu chưa có kết quả.

Thử 3 lượt trên Docker qua nginx, mỗi loại một lượt, cùng câu thử baseline:

| Câu | Nhận audio câu chờ | Nhận đoạn kết quả đầu | Nhận đoạn kết quả cuối |
|---|---:|---:|---:|
| Chào hỏi | 2,615s | 2,756s | 2,938s |
| Hỏi điều hòa phòng khách | 2,615s | 4,494s | 4,686s |
| Hỏi tiếp phòng ngủ | Không cần | 2,036s | 2,209s |

Đoạn đầu đến sớm hơn đoạn cuối 173–192ms trong chính lượt đó. Không so các số này với baseline như A/B để khẳng định tăng tốc LLM. Câu chờ giúp có phản hồi khi chờ lâu, không làm kết quả cuối đến nhanh hơn. Browser để câu chờ đã phát nói hết trước khi phát kết quả, nên thời gian nhận WAV không tương đương thời gian bắt đầu nghe kết quả. Chưa đo bằng micro/loa thật.

Các lỗi chất lượng agent trước đây chưa được sửa trong thay đổi streaming. Trong lượt đọc điều hòa này, model vẫn có lúc nói thiết bị tắt thì không có nhiệt độ đặt; trong lượt hỏi tiếp vẫn không đọc tool mới. Không xem việc nhận WAV thành công là câu trả lời đúng dữ liệu.

```powershell
.venv/Scripts/python.exe tools/measure_voice_latency.py --segments --repeats 1 --output .work/voice-streaming.json
```

## Mốc 6: tối ưu và đo trong browser ngày 29/11/2026

Đã hoàn tất phần tối ưu phần mềm của mốc 6:

- VAD kết thúc sau 700ms im lặng thay vì 900ms; test giữ được khoảng ngừng 600ms giữa câu. Đây vẫn là VAD năng lượng, chưa hiểu câu đã hoàn chỉnh hay chưa.
- Đọc snapshot mới từ backend ngay đầu mỗi lượt voice, đưa kết quả tool thật vào hội thoại trước khi model quyết định. Snapshot cũ được đánh dấu lịch sử. Các câu đọc trạng thái phổ biến không cần một vòng LLM chỉ để chọn tool này; dữ liệu lịch, điện năng và RAG vẫn được gọi khi cần.
- Kế hoạch đơn đã được backend kiểm tra thành công được commit trực tiếp, tránh vòng LLM kết thúc dư thừa. Quyền hạn, xung đột và yêu cầu xác nhận vẫn do backend quyết định.
- Chuẩn bị TTS đoạn đầu song song với SSE của LLM. Chỉ dùng audio chuẩn bị sẵn khi nội dung trùng chính xác với đoạn phản hồi cuối đã qua kiểm tra/commit; bản nháp khác nội dung bị bỏ. Không phát token chưa kiểm tra cho người dùng.
- Phản hồi kết quả xác nhận cũng dùng SSE. Phần đọc lại kế hoạch bỏ tiêu đề lặp đúng nội dung, giữ thứ tự và các tác động khác.
- Câu chờ ngắn “Chờ chút nhé.” phát tối đa một lần sau 3 giây; nếu model đã bắt đầu đưa nội dung thì chờ thêm 1 giây để ưu tiên kết quả. Audio chờ chưa phát bị bỏ khi kết quả tới; câu đã phát được nói hết.
- Browser ghi event `homate:voice-metric` và performance mark `homate-voice:first-play`, tách thời gian endpoint, decode và chờ hàng đợi.

### Kết quả mới

Đo 12 lượt bằng Edge headless qua Docker/nginx, provider OpenAI, model `gpt-4o-mini`, mỗi loại 3 mẫu. Microphone giả lập bằng WAV từ Piper; AudioWorklet, VAD, WebSocket, STT, LLM, TTS và phát audio của browser chạy thật. Câu hỏi tiếp nối dùng cùng cuộc hội thoại với câu đọc điều hòa. Trường hợp mở khóa chỉ yêu cầu tạo đề xuất, không gửi đồng ý thực thi.

| Loại câu | Từ khung tiếng nói cuối đến bắt đầu phát kết quả: trung vị | Khoảng quan sát | Lần gọi LLM mỗi lượt |
|---|---:|---:|---:|
| Chào hỏi | 2,328s | 2,279–2,618s | 1 |
| Đọc điều hòa phòng khách | 3,069s | 2,649–3,244s | 1 |
| Hỏi tiếp phòng ngủ | 2,629s | 2,528–3,585s | 1 |
| Đề xuất mở khóa cửa | 3,307s | 2,318–3,966s | 1 |

Cả 12 lượt đều đọc snapshot mới; 9/9 lượt chào/đọc/hỏi tiếp dùng được TTS chuẩn bị trước. Không lượt nào phải chờ audio kết quả trong hàng đợi phát ở bộ mẫu cuối. Với đề xuất mở khóa, 2/3 lượt tạo kế hoạch `pending`; lượt còn lại model hỏi lại trước khi tạo kế hoạch. Không có thao tác mở khóa được thực thi trong phép đo.

**Chất lượng chưa đạt hoàn toàn:** 2/3 câu đọc điều hòa phòng khách vẫn bị model diễn giải sai rằng thiết bị tắt thì không có nhiệt độ đặt, dù snapshot có giá trị 23°C. Ba câu hỏi tiếp phòng ngủ đọc đúng 22°C. Vì vậy 12 lượt hoàn thành đường audio không đồng nghĩa 12 lượt hiểu đúng; lỗi diễn giải trạng thái và hỏi xác nhận dư của model cần được theo dõi riêng, không che bằng chỉ số latency.

Mốc đo bắt đầu ở khung có tiếng nói cuối được chuyển tới VAD trên main thread và kết thúc khi gọi `AudioBufferSource.start`, gồm khoảng im lặng 700ms, mạng và decode. Độ phân giải khung là 20ms; browser ước lượng thêm khoảng 50ms độ trễ đầu ra, chưa cộng vào bảng. Chưa đo micro/loa vật lý, tiếng vọng, tải đồng thời hoặc cold start. Ba mẫu mỗi loại chưa đủ suy ra p95/SLA. Baseline phía trên đo ở lớp mạng, khác mốc đo và thời điểm provider; không dùng hai bảng để công bố tỷ lệ tăng tốc A/B.

Kết quả chi tiết ở `.work/voice-browser-m6-final.json` (ignored, không chứa token/audio). Chạy lại có thể phát sinh phí provider:

```powershell
$env:VOICE_TEST_PLAN='1'
$env:VOICE_TEST_OUTPUT='.work/voice-browser-m6-final.json'
node tools/measure_voice_browser.mjs
```

Script kiểm tra đề xuất nhạy cảm phải ở `pending`, ghi nhận sai lệch và trả exit code 1 nếu model không tạo đề xuất. Không tự gửi đồng ý; dọn các hội thoại test khi kết thúc. Để chỉ đo chào/đọc/hỏi tiếp, bỏ biến `VOICE_TEST_PLAN`.

### Kiểm tra và môi trường chạy

- AI-service: 161 test đạt, 19 test đánh giá provider tùy chọn bỏ qua. Có test không phát TTS trước commit, không dùng audio nháp khác kết quả cuối và hủy tác vụ chuẩn bị khi ngắt lượt.
- Browser: 8 test voice/endpoint đạt; 2 test voice được chạy lại sau khi bổ sung kiểm tra event first-play và đều đạt. Build TypeScript/Vite thành công.
- Đã cập nhật và khởi động lại Docker. Do Docker Hub/PyPI có thời điểm timeout, image AI cuối dùng lớp dependency đã build thành công và đóng gói lại source hiện tại; không đổi dependency hay Dockerfile chuẩn của dự án.
- Cổng PostgreSQL local cũ `55433` nằm trong dải Windows dành riêng. `.env` local đã đổi sang `15432`, giữ nguyên volume dữ liệu. Kết nối pgAdmin từ máy host dùng `127.0.0.1:15432`; kết nối nội bộ Docker vẫn dùng `db:5432`.

Script phân biệt `progress` và `reply`, thời gian đến đoạn đầu/cuối, `tts_first` và tổng TTS. Hàng đợi browser chỉ gửi `playback.done` cho đoạn cuối; ngắt lời bỏ các đoạn cũ và dừng tạo phần TTS còn lại, không hủy thao tác thiết bị đã thực thi.
