"""Assemble component measurements into one JSON/Markdown report; no API calls."""
import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
from zoneinfo import ZoneInfo

from benchmarks.metrics import execution_metrics, retrieval_metrics
from benchmarks.score import read, write


def render(report):
    rows=[]
    def add(group,name,metric,unit='percent'):
        value=metric.get('value')
        shown='Chưa đo' if value is None else f'{value*100:.2f}%' if unit=='percent' else f'{value:.4f}'
        rows.append(f'| {group} | {name} | {shown} | {metric.get("denominator", "—")} | {metric.get("status", "measured")} |')
    agent=report['agent']['metrics']
    for key in ('plan_accuracy','action_plan_accuracy','argument_accuracy','dialogue_success_rate','unintended_proposal_rate','unnecessary_confirmation_rate','runtime_error_rate'):
        add('Agent',key,agent[key])
    for category in ('tool_selection','clarification'):
        for key in ('precision','recall','f1'): add('Agent',category+'.'+key,agent[category][key])
    rag=report['rag']['metrics']
    for k in (1,3,5):
        for name in ('precision_at_k','recall_at_k','mrr_at_k'):
            add('RAG',name.replace('_at_k',f'@{k}'),rag[f'at_{k}'][name],'number' if name=='mrr_at_k' else 'percent')
    for key in ('faithfulness','answer_correctness','answer_assessment_coverage','faithfulness_assessment_coverage'):
        add('RAG',key,rag[key])
    voice=report['voice']
    add('STT synthetic','word_error_rate',voice['speech']['metrics']['word_error_rate'])
    for key in ('false_accept_rate','false_reject_rate'): add('KWS synthetic',key,voice['kws']['metrics'][key])
    if report.get('execution'): add('MQTT simulator','execution_success_rate',report['execution']['metrics']['execution_success_rate'])
    lines=['# Chỉ số HomeMate — '+report['date'],'',
        f'Các phạm vi được đo riêng; không cộng thành một điểm chất lượng chung. Agent dùng lại {report["agent"]["source_metadata"].get("selected_cases", "—")} ca/{agent["turns"]} lượt đã lưu; RAG, STT/KWS và latency voice là các phép đo thành phần riêng.', '',
        '| Phần | Chỉ số | Giá trị | Mẫu số | Loại kết quả |','|---|---|---:|---:|---|',*rows,'',
        'Các tỷ lệ truy xuất là trung bình theo query; mẫu số là số query, còn numerator trong JSON là tổng tỷ lệ từng query. `judge_estimate` là ước lượng bằng LLM, chưa có người chấm độc lập.', '',
        '## Latency','',
        f'- Text-agent p50/p95: {agent["text_latency_ms"]["p50"]} / {agent["text_latency_ms"]["p95"]} ms (fixture).']
    if 'latency' in voice:
        for key in ('first_meaningful_audio_ready','first_result_or_error_audio_ready','first_any_audio_ready','completion_ready'):
            item=voice['latency'][key]
            lines.append(f'- Voice {key}, p50/p95: {item["p50_ms"]} / {item["p95_ms"]} ms, n={item["samples"]}.')
        incomplete=voice['latency']['agent_incomplete_rate']
        lines.append(f'- Voice thiếu telemetry hoàn tất agent: {incomplete["numerator"]}/{incomplete["denominator"]}. Không coi đây là tỷ lệ đúng ngữ nghĩa; latency mọi kết quả vẫn bao gồm các lượt fallback lỗi.')
    lines.extend(['','Voice tính từ `utterance.end` đến audio nhận qua mạng; không phải thời điểm âm thanh phát đến tai người dùng. Audio đệm được tách khỏi phản hồi có nội dung.', '',
        '## Giới hạn','',
        f'- RAG dùng {len(report["rag"]["corpus"])} profile cố định, production chunker/embedding/pgvector trên bảng TEMP rollback; không phải toàn kho tài liệu nhà đang triển khai. Tách query có/không filter trong JSON.',
        '- Mỗi query có một chunk chuẩn trong bộ này: Precision@5 tối đa 20%, không so trực tiếp với benchmark có nhiều chunk liên quan.',
        '- Phần sinh câu trả lời RAG được đo riêng từ ngữ cảnh truy xuất, chưa đánh giá việc agent chọn gọi RAG trong hội thoại thực tế.',
        '- Faithfulness cao không chứng minh trả lời đầy đủ; xem đồng thời correctness, coverage, claim/source đã lưu và các câu từ chối.',
        '- WER và KWS chỉ dùng audio tổng hợp, mẫu nhỏ. KWS báo theo clip, không phải false accepts mỗi giờ.',
        '- ESR chỉ qua MQTT simulator với API controls, không qua LLM và không phải phần cứng thật.',
        '- Chưa có TSR end-to-end, hành động ngoài ý định đã thực thi, human-audio WER, barge-in, latency đến loa/micro thật hoặc chi phí billing trên tác vụ thành công. Các trường này để null kèm lý do.',
        '- Đây là regression nội bộ sau phát triển; chưa có nhiều repeat hoặc holdout độc lập để suy rộng cho sản phẩm.',''])
    return '\n'.join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('agent','rag','voice'): parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--execution',type=Path)
    parser.add_argument('--date',default=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat())
    parser.add_argument('--output',type=Path,default=Path('.work/benchmarks/metrics.json'))
    args=parser.parse_args()
    report={'version':'homate-metrics-v1','date':args.date,'assembled_at':datetime.now(timezone.utc).isoformat()}
    for name in ('agent','rag','voice'):
        path=getattr(args,name); report[name]=read(path)
        report[name+'_source_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    report['rag']['metrics']['by_filter']={label:retrieval_metrics([r for r in report['rag']['results'] if bool(r.get('filtered'))==flag],5)
        for label,flag in [('filtered',True),('unfiltered',False)]}
    if args.execution:
        data=read(args.execution)
        report['execution']={**data,'metrics':execution_metrics(data)}
        report['execution_source_sha256']=hashlib.sha256(args.execution.read_bytes()).hexdigest()
    write(args.output,report)
    args.output.with_suffix('.md').write_text(render(report),encoding='utf-8')


if __name__=='__main__': main()
