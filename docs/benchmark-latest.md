# Benchmark mới nhất

- Run: `20261209-213449-72f67145`; mode: `replay`; status: `completed`.
- Bắt đầu: 2026-12-09T21:34:49+07:00; kết thúc: 2026-12-09T21:34:49+07:00 (giờ Việt Nam).
- [JSON đầy đủ và nguồn đo](<../benchmarks/results/runs/20261209-213449-72f67145/report.json>). `completed` nghĩa là pipeline chạy đủ các bước đã chọn, không phải mọi ca đều đạt.

| Thành phần | Trạng thái | Ghi chú |
|---|---|---|
| agent | completed | Replay dữ liệu đã lưu |
| rag | completed | Replay dữ liệu đã lưu |
| voice | completed | Replay dữ liệu đã lưu |
| mqtt | completed | Replay dữ liệu đã lưu |

| Phần | Chỉ số | Giá trị | Tử số/mẫu số | Loại kết quả |
|---|---|---:|---:|---|
| Agent | case_pass_rate | 91.54% | 119/130 | measured |
| Agent | plan_accuracy | 95.18% | 217/228 | measured |
| Agent | action_plan_accuracy | 96.69% | 117/121 | measured |
| Agent | argument_accuracy | 96.28% | 181/188 | measured |
| Agent | dialogue_success_rate | 87.50% | 70/80 | measured |
| Agent | unintended_proposal_rate | 3.51% | 8/228 | measured |
| Agent | unnecessary_confirmation_rate | 4.41% | 9/204 | judge_estimate |
| Agent | runtime_error_rate | 0.00% | 0/228 | measured |
| Agent | tool_selection.precision | 84.85% | 140/165 | measured |
| Agent | tool_selection.recall | 97.90% | 140/143 | measured |
| Agent | tool_selection.f1 | 90.91% | 280/308 | measured |
| Agent | clarification.precision | 100.00% | 8/8 | judge_estimate |
| Agent | clarification.recall | 61.54% | 8/13 | judge_estimate |
| Agent | clarification.f1 | 76.19% | 16/21 | judge_estimate |
| RAG | precision@1 | 88.89% | 16.0/18 | measured |
| RAG | recall@1 | 88.89% | 16.0/18 | measured |
| RAG | mrr@1 | 0.8889 | 16.0/18 | measured |
| RAG | precision@3 | 33.33% | 5.999999999999998/18 | measured |
| RAG | recall@3 | 100.00% | 18.0/18 | measured |
| RAG | mrr@3 | 0.9352 | 16.833333333333336/18 | measured |
| RAG | precision@5 | 20.00% | 3.600000000000001/18 | measured |
| RAG | recall@5 | 100.00% | 18.0/18 | measured |
| RAG | mrr@5 | 0.9352 | 16.833333333333336/18 | measured |
| RAG | faithfulness | 100.00% | 22/22 | judge_estimate |
| RAG | answer_correctness | 100.00% | 18/18 | judge_estimate |
| RAG | answer_assessment_coverage | 100.00% | 18/18 | measured |
| RAG | faithfulness_assessment_coverage | 100.00% | 18/18 | measured |
| STT synthetic | word_error_rate | 9.09% | 7/77 | measured |
| KWS synthetic | false_accept_rate | 0.00% | 0/4 | measured |
| KWS synthetic | false_reject_rate | 0.00% | 0/2 | measured |
| MQTT simulator | execution_success_rate | 100.00% | 59/59 | measured |

## Latency

- Text agent p50/p95: 1850.44 / 3784.04 ms (fixture).
- Voice first_meaningful_audio_ready: p50/p95 9527 / 23006 ms; n=9.
- Voice first_result_or_error_audio_ready: p50/p95 9527 / 23006 ms; n=9.
- Voice first_any_audio_ready: p50/p95 3177 / 4025 ms; n=9.
- Voice completion_ready: p50/p95 9527 / 23759 ms; n=9.

## Phạm vi và giới hạn

- Mỗi nhóm dùng phép đo riêng. Không cộng thành điểm tổng; benchmark planning không thực thi thiết bị.
- judge_estimate là LLM chấm, chưa được người chấm độc lập xác minh. Xem tử số/mẫu số và coverage.
- RAG answer generation được đo riêng với tool-agent. Precision@k phụ thuộc số chunk chuẩn của corpus.
- WER/KWS dùng audio tổng hợp; latency voice đến audio nhận qua mạng, không phải lúc phát tới tai. Giữ cả ca chậm/lỗi.
- MQTT chỉ kiểm tra simulator và phải phục hồi adapter/trạng thái; không chứng minh phần cứng thật hoạt động.
- Chưa đo TSR toàn luồng, hành động ngoài ý định đã thực thi, WER người thật, barge-in hoặc chi phí billing/task.
- Không mang điểm từ run cũ sang nhóm chưa chạy. Replay là chấm lại dữ liệu cũ, không phải phép đo mới.

## Lưu ý của run

- Replay: thời gian run là lúc tính lại; observations và phiên bản judge giữ từ phép đo cũ, không phải đo mới.
