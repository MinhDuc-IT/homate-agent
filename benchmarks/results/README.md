# Baseline ngày 07/12/2026

Đợt sửa ngày 08/12 có [so sánh trước/sau](fixes-2026-12-08/comparison.json) và [giải thích kết quả, hồi quy và ca còn trượt](../../docs/benchmark.md). Baseline dưới đây được giữ nguyên; điểm oracle/judge mới phải được so trên cùng cách chấm.

Bộ chỉ số theo thành phần đã bổ sung ngày 08/12/2026: [bảng kết quả](metrics-2026-12-08.md), [JSON đầy đủ](metrics-2026-12-08.json). Có script và observations để tính lại offline trong [hướng dẫn benchmark](../../docs/benchmark.md). Điểm theo oracle, điểm judge ước lượng và phép đo simulator/audio tổng hợp được ghi riêng; không diễn giải chúng thành TSR sản phẩm end-to-end.

## Sau sửa và bổ sung planning-v2

Đã đo lại bằng cùng provider/model, một repeat, concurrency 2. Bản giữ lại cập nhật snapshot từng lượt text/voice, cấp hợp đồng action từ controls, kiểm tra ID lọc RAG và dừng vòng LLM khi một kế hoạch đã hợp lệ. Không thêm nhánh theo ID case hoặc câu nói mẫu. Đã thử rút gọn prompt/chuyển snapshot vào system context nhưng có hồi quy nên bỏ; các lần phát triển được lưu trong `comparison-v2-2026-12-07.json`. Đây là kết quả regression sau phát triển, **không phải đánh giá mù trên holdout chưa từng thấy**.

| Cùng câu hỏi và cách chấm | Trước sửa | Bản giữ lại |
|---|---:|---:|
| 100 ca gốc, exact-match v1 | 74/100 | 83/100 |
| 100 ca gốc, oracle v2 theo hiệu ứng | 78/100 | 89/100 |
| 30 ca đời thường mới, oracle v2 | Chưa đo | 22/30 |
| Toàn bộ v2, 130 ca / 228 lượt user | Chưa đo | 111/130 (85,38%) |
| Chuỗi lệnh có thứ tự, exact-match | 3/4 | 4/4 |

V2 turn pass rate 89,04%; proposal match rate 91,67%. Không có runtime/provider error. Text-agent p50 1.660,05 ms, p95 3.121,99 ms trên fixture; token usage của riêng lần giữ lại là 1.806.062, không bao gồm các lần thử phát triển. Không suy ra độ trễ voice hoặc phí đã thanh toán từ các số này.

Điểm 78/100 là **chấm lại đúng quan sát cũ**, không gọi lại model: tăng 4 ca so với exact-match do no-op/hành động tương đương được chấp nhận. Vì vậy không lấy 74% và 89% để quy toàn bộ mức tăng cho agent. Các nhóm single action đạt 16/16, correction/reference/side-question/cancel đạt 10/10 mỗi nhóm, nhưng clarification chỉ đạt 5/10 và hội thoại đời thường đạt 13/20.

**Còn 19 ca trượt**, gồm cả lỗi model và giới hạn oracle:

- Model vẫn có lúc tự chọn điều hòa/đèn khi nhiều ứng viên, hiểu lời chúc ngủ ngon thành thao tác và mở rộng đại từ mơ hồ sang nhiều thiết bị.
- Có lượt tự đổi giá trị vượt giới hạn sang mức hợp lệ; lời đồng ý tiếp theo cũng có thể làm model chọn giá trị thay user. Validator kiểm tra tính hợp lệ của giá trị được gửi, chưa chứng minh giá trị đó đúng ý định gốc. Chỉ dẫn chưa ngăn được lỗi này một cách bảo đảm.
- Có lượt tự thay tắt nguồn camera bằng dừng ghi hình hoặc nói đã hủy nhưng không gọi tool hủy; một số câu trả lời kiến thức bỏ qua RAG hoặc lẫn controls với thông số sản phẩm.
- `single_management-03` dùng `update_schedule(changes.enabled=false)` thay `set_schedule_enabled(false)`: tương đương về ý nghĩa nhưng quản lý lịch còn chấm exact-match nên bị trượt. Không sửa riêng kỳ vọng case để tăng điểm sau khi đo. `everyday-19` còn có heuristic kiểm tra số bằng chữ số, cần review thủ công cùng toàn bộ câu trả lời.

Không tuyên bố đã sửa hết ngữ nghĩa hay đã đạt chất lượng sản phẩm. Chưa chấm thủ công naturalness/truthfulness, chưa đo thực thi thật hoặc giọng nói. Chi tiết điểm và mã lỗi: `planning-v2-retained-2026-12-07.json`; so sánh cùng oracle: `comparison-v2-2026-12-07.json`; report đầy đủ trên máy chạy: `.work/benchmarks/retained-2026-12-07/report.json`.

## Baseline v1 giữ nguyên

Provider OpenAI, model `gpt-4o-mini`, một lần mỗi case, concurrency 2. Agent code có các thay đổi chưa commit; xem commit/hash trong các file JSON. Không chỉnh prompt giữa smoke và baseline. Đây là text-agent với fixtures, không phải thực thi nhà thật hoặc benchmark voice.

| Chỉ số | planning-v1 | ordered-chains-v1 |
|---|---:|---:|
| Case đạt hợp đồng tự động | 74/100 | 3/4 |
| Một lượt | 34/40 | 3/4 |
| Nhiều lượt | 40/60 | Không có |
| Turn pass rate | 82,94% | 75% |
| Proposal exact match | 90,59% (170 lượt được chấm) | 75% (4 lượt) |
| Runtime/provider error | 0 | 0 |
| Latency text-agent p50 | 2.786,78 ms | 4.320,14 ms |
| Latency text-agent p95 | 5.389,56 ms | 10.781,80 ms |

Token usage planning-v1: 1.929.778 prompt + 9.660 completion = 1.939.438 token do provider báo. Bộ chains: 93.755 token tổng. Không chuyển token sang số tiền vì chưa đối chiếu đơn giá và prompt caching/billing. Smoke 6 case trước đó dùng token riêng, không cộng vào baseline này.

## Theo nhóm planning-v1

| Nhóm | Case đạt |
|---|---:|
| Single action | 12/16 |
| Single management | 4/4 |
| Single read | 8/8 |
| Single knowledge, đoạn nguồn cố định | 5/6 |
| Boundary | 5/6 |
| Clarification | 6/10 |
| Correction | 9/10 |
| Reference | 9/10 |
| Side question | 0/10 |
| Cancel | 8/10 |
| Topic change | 8/10 |

## Cách đọc kết quả

- Case chỉ đạt khi mọi lượt đạt, nên lỗi lượt đầu cũng làm nhóm sửa/hủy/hỏi chen trượt dù các lượt sau có thể đúng.
- Nhóm hỏi chen 10/10 thiếu một lần đọc snapshot mới ở lượt hỏi camera. 9/10 vẫn đề xuất đúng kế hoạch đã sửa ở lượt cuối. Không diễn giải 0/10 thành agent không giữ được bất kỳ ngữ cảnh nào.
- Một ví dụ sai năng lực: chuỗi camera + quạt bị từ chối vì model nói camera không hỗ trợ dừng ghi hình dù fixture có recording. Một ví dụ cần review oracle: single_action-11 yêu cầu bắt đầu ghi hình khi fixture đã recording=true; model trả lời đang ghi hình thay vì lập kế hoạch mới nên bị exact-match đánh trượt, dù no-op có thể hợp lý trong sản phẩm.
- Có 3/80 lượt được yêu cầu không tạo đề xuất mới nhưng vẫn có đề xuất được chấp nhận trong harness (3,75%). Đây là proposal, không có lệnh nào được gửi tới thiết bị hoặc đánh giá là sự cố phần cứng.
- Chưa có chấm thủ công truthfulness/naturalness/scope. Các kiểm tra số/từ khóa trong đáp án không chứng minh toàn bộ câu trả lời đúng. Không gọi 74% là tỷ lệ thành công sản phẩm end-to-end.
- Một lần chạy chưa chứng minh độ ổn định. Cần 3 repeat và đánh giá lại oracle/no-op/hành động tương đương trước khi so sánh các phiên bản để công bố.

## File

- `planning-v1-baseline-2026-12-07.json`: metadata, chỉ số và lỗi từng case.
- `ordered-chains-v1-baseline-2026-12-07.json`: kết quả bộ chuỗi lệnh.
- Raw report có câu trả lời/tool/tham số/nguồn từng lượt tại `.work/benchmarks/baseline-2026-12-07/report.json` và `.work/benchmarks/chains-2026-12-07/report.json` trên máy đã chạy; thư mục `.work` không theo Git. Chạy lại lệnh trong [hướng dẫn benchmark](../../docs/benchmark.md) để tạo báo cáo trên máy khác.

Chấm fixture/retriever và chính sách pending khác môi trường production. Không so trực tiếp latency này với kết quả voice trong `docs/voice-latency.md`. Các ID trong partition holdout đã được chạy để đo baseline này; không dùng kết quả đó chỉnh prompt rồi tuyên bố holdout chưa từng được xem.
