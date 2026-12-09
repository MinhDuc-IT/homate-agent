"""One command to measure, score, archive and publish benchmark results.

Default invocation previews the plan; --run enables provider calls. Runs are
sequential so voice latency is not measured alongside our other workloads.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo
import httpx

from benchmarks.metrics import execution_metrics
from benchmarks.run import validate_suite
from benchmarks.score import read
from benchmarks.voice import latency_scores

ROOT = Path(__file__).resolve().parents[1]
START = '<!-- benchmark:auto:start -->'
END = '<!-- benchmark:auto:end -->'
COMPONENTS = ('agent', 'rag', 'voice', 'mqtt')


def timestamp(): return datetime.now(timezone.utc).isoformat()


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
    try:
        temporary.write_text(text, encoding='utf-8', newline='\n')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def save(path, value): atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + '\n')
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def display_time(value):
    return datetime.fromisoformat(value).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat(timespec='seconds')


def generated_section(document, section):
    if START in document or END in document:
        if document.count(START) != 1 or document.count(END) != 1 or document.index(END) < document.index(START):
            raise ValueError('Invalid automatic benchmark section markers')
        first, rest = document.split(START)
        _, last = rest.split(END)
        return first + START + '\n' + section.strip() + '\n' + END + last
    title, separator, rest = document.partition('\n')
    if not separator: raise ValueError('Benchmark document must have a title')
    return title + '\n\n' + START + '\n' + section.strip() + '\n' + END + '\n' + rest


def metric_rows(report):
    """Missing groups stay explicitly unmeasured; never borrow an older run."""
    rows = []
    def add(group, name, metric=None, number=False):
        metric = metric or {}
        value = metric.get('value')
        shown = 'Chưa đo' if value is None else f'{value:.4f}' if number else f'{value*100:.2f}%'
        population = f'{metric["numerator"]}/{metric["denominator"]}' if 'numerator' in metric else '—'
        rows.append((group, name, shown, population, metric.get('status', 'not_measured')))
    agent = report.get('agent', {}).get('metrics', {})
    if report.get('agent_summary'):
        summary = report['agent_summary']
        add('Agent', 'case_pass_rate', {'value': summary['case_pass_rate'], 'status': 'measured',
            'numerator': report['agent_passed_cases'], 'denominator': summary['case_runs']})
    for key in ('plan_accuracy', 'action_plan_accuracy', 'argument_accuracy', 'dialogue_success_rate',
                'unintended_proposal_rate', 'unnecessary_confirmation_rate', 'runtime_error_rate'):
        add('Agent', key, agent.get(key))
    for group in ('tool_selection', 'clarification'):
        for key in ('precision', 'recall', 'f1'): add('Agent', group+'.'+key, agent.get(group, {}).get(key))
    rag = report.get('rag', {}).get('metrics', {})
    for k in (1, 3, 5):
        for key in ('precision_at_k', 'recall_at_k', 'mrr_at_k'):
            add('RAG', key.replace('_at_k', '@'+str(k)), rag.get('at_'+str(k), {}).get(key), key == 'mrr_at_k')
    for key in ('faithfulness', 'answer_correctness', 'answer_assessment_coverage', 'faithfulness_assessment_coverage'):
        add('RAG', key, rag.get(key))
    voice = report.get('voice', {})
    add('STT synthetic', 'word_error_rate', voice.get('speech', {}).get('metrics', {}).get('word_error_rate'))
    for key in ('false_accept_rate', 'false_reject_rate'):
        add('KWS synthetic', key, voice.get('kws', {}).get('metrics', {}).get(key))
    add('MQTT simulator', 'execution_success_rate', report.get('execution', {}).get('metrics', {}).get('execution_success_rate'))
    return rows


def render(report, directory):
    run = Path(report['run_directory'])
    try: link = Path(os.path.relpath(run/'report.json', directory)).as_posix()
    except ValueError: link = (run/'report.json').as_posix()
    lines = ['# Benchmark mới nhất', '', f'- Run: `{report["run_id"]}`; mode: `{report["mode"]}`; status: `{report["status"]}`.',
        f'- Bắt đầu: {display_time(report["started_at"])}; kết thúc: {display_time(report["finished_at"])} (giờ Việt Nam).',
        f'- [JSON đầy đủ và nguồn đo](<{link}>). `completed` nghĩa là pipeline chạy đủ các bước đã chọn, không phải mọi ca đều đạt.', '',
        '| Thành phần | Trạng thái | Ghi chú |', '|---|---|---|']
    for name, entry in report['components'].items():
        lines.append(f'| {name} | {entry["status"]} | {entry.get("reason", "—")} |')
    lines += ['', '| Phần | Chỉ số | Giá trị | Tử số/mẫu số | Loại kết quả |', '|---|---|---:|---:|---|']
    lines += ['| '+' | '.join(row)+' |' for row in metric_rows(report)]
    lines += ['', '## Latency', '']
    text = report.get('agent', {}).get('metrics', {}).get('text_latency_ms')
    if text: lines.append(f'- Text agent p50/p95: {text["p50"]} / {text["p95"]} ms (fixture).')
    latency = report.get('voice', {}).get('latency', {})
    for key in ('first_meaningful_audio_ready', 'first_result_or_error_audio_ready', 'first_any_audio_ready', 'completion_ready'):
        if key in latency:
            item = latency[key]
            lines.append(f'- Voice {key}: p50/p95 {item["p50_ms"]} / {item["p95_ms"]} ms; n={item["samples"]}.')
    if not latency: lines.append('- Voice latency: chưa đo trong run này.')
    lines += ['', '## Phạm vi và giới hạn', '',
        '- Mỗi nhóm dùng phép đo riêng. Không cộng thành điểm tổng; benchmark planning không thực thi thiết bị.',
        '- judge_estimate là LLM chấm, chưa được người chấm độc lập xác minh. Xem tử số/mẫu số và coverage.',
        '- RAG answer generation được đo riêng với tool-agent. Precision@k phụ thuộc số chunk chuẩn của corpus.',
        '- WER/KWS dùng audio tổng hợp; latency voice đến audio nhận qua mạng, không phải lúc phát tới tai. Giữ cả ca chậm/lỗi.',
        '- MQTT chỉ kiểm tra simulator và phải phục hồi adapter/trạng thái; không chứng minh phần cứng thật hoạt động.',
        '- Chưa đo TSR toàn luồng, hành động ngoài ý định đã thực thi, WER người thật, barge-in hoặc chi phí billing/task.',
        '- Không mang điểm từ run cũ sang nhóm chưa chạy. Replay là chấm lại dữ liệu cũ, không phải phép đo mới.', '']
    if report['warnings']: lines += ['## Lưu ý của run', ''] + ['- '+w for w in report['warnings']] + ['']
    return '\n'.join(lines)


def publish(report, root=ROOT):
    docs, results = root/'docs', root/'benchmarks/results'
    full = render(report, docs)
    section = '## Kết quả mới nhất — tự động\n\n' + '\n'.join(full.splitlines()[2:])
    document = docs/'benchmark.md'
    updated = generated_section(document.read_text(encoding='utf-8'), section)
    atomic_text(docs/'benchmark-latest.md', full)
    atomic_text(document, updated)
    save(results/'latest.json', report)
    if report['status'] == 'completed': save(results/'latest-complete.json', report)


class Pipeline:
    def __init__(self, args):
        self.args = args
        local = datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))
        self.run_id = local.strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8]
        self.directory = (args.output_root/self.run_id).resolve()
        self.directory.mkdir(parents=True, exist_ok=False)
        self.manifest = {'version': 'benchmark-pipeline-v1', 'run_id': self.run_id,
            'date': local.date().isoformat(), 'started_at': timestamp(), 'finished_at': None,
            'run_directory': str(self.directory), 'mode': 'replay' if args.from_run else 'live',
            'status': 'running', 'selected_components': args.components, 'stages': {}, 'warnings': [],
            'calculator_source_sha256': {name: sha(Path(__file__).with_name(name))
                for name in ('pipeline.py', 'metrics.py', 'effects.py', 'score.py', 'rag.py', 'voice.py')},
            'settings': {'repeats': args.repeats, 'concurrency': args.concurrency,
                'voice_repeats': args.voice_repeats, 'agent_only': args.only,
                'kws': 'skipped' if args.skip_kws else 'provided_corpus' if args.kws_root else 'auto'}}
        self.flush()

    def flush(self): save(self.directory/'manifest.json', self.manifest)

    def stage(self, name, command, dependencies=()):
        if any(self.manifest['stages'].get(dep, {}).get('status') != 'completed' for dep in dependencies):
            self.manifest['stages'][name] = {'status': 'skipped', 'reason': 'Dependency did not complete'}
            self.flush(); return False
        print('Benchmark: '+name, flush=True)
        entry = self.manifest['stages'][name] = {'status': 'running', 'started_at': timestamp()}
        self.flush()
        try:
            env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8'}
            result = subprocess.run([str(x) for x in command], cwd=ROOT, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=self.args.stage_timeout)
            entry.update(status='completed' if result.returncode == 0 else 'failed', exit_code=result.returncode)
        except (OSError, subprocess.TimeoutExpired) as error:
            entry.update(status='failed', error_type=type(error).__name__)
        except KeyboardInterrupt:
            entry.update(status='interrupted', error_type='KeyboardInterrupt')
            raise
        finally:
            entry['finished_at'] = timestamp(); self.flush()
        if entry['status'] == 'failed': print('Benchmark failed: '+name+' (see manifest.json)', flush=True)
        return entry['status'] == 'completed'

    def python(self, name, module, arguments, dependencies=()):
        return self.stage(name, [sys.executable, '-X', 'utf8', '-m', module, *arguments], dependencies)

    def snapshot(self):
        source = self.args.from_run
        inputs = {'cases.json': self.args.cases, 'gold.json': self.args.gold,
                  'rag-cases.json': ROOT/'benchmarks/rag-cases.json', 'voice-cases.json': ROOT/'benchmarks/voice-cases.json'}
        for name, default in inputs.items():
            origin = source/name if source else default
            shutil.copyfile(origin, self.directory/name)
        self.manifest['input_sha256'] = {name: sha(self.directory/name) for name in inputs}
        if source:
            original = read(source/'manifest.json')
            shutil.copyfile(source/'manifest.json', self.directory/'source-manifest.json')
            self.manifest['replayed_from'] = {'run_id': original['run_id'], 'manifest_sha256': sha(source/'manifest.json'),
                'original_mode': original.get('mode', 'unknown')}
            self.manifest['warnings'].append('Replay: thời gian run là lúc tính lại; observations và phiên bản judge giữ từ phép đo cũ, không phải đo mới.')
            if (source/'report.json').exists():
                expected = read(source/'report.json').get('artifacts_sha256', {})
                for name, digest in expected.items():
                    # Only direct run artifacts, never paths supplied by an archive.
                    if Path(name).name != name or sha(source/name) != digest:
                        raise ValueError('Archived observation hash mismatch')
            # Only observations are reusable. All metrics are recalculated.
            for name in ('agent-observations', 'judge-observations', 'rag-observations', 'voice-observations', 'latency-observations', 'mqtt-observations'):
                path = source/(name+'.json')
                if path.exists(): shutil.copyfile(path, self.directory/path.name)
        self.flush()

    def run(self):
        p, args = self.directory, self.args
        self.snapshot()
        ready = self.preflight()
        if 'agent' in args.components:
            if args.from_run:
                self.recompute_agent()
            else:
                command = ['--cases', p/'cases.json', '--split', 'all', '--run', '--repeats', str(args.repeats),
                    '--concurrency', str(args.concurrency), '--output', p/'planning']
                if args.only: command += ['--only', *args.only]
                self.python('agent_run', 'benchmarks.run', command)
                generated = p/'planning/report.json'
                if generated.exists(): shutil.copyfile(generated, p/'agent-observations.json')
                self.python('agent_score', 'benchmarks.score', ['--report', p/'agent-observations.json',
                    '--cases', p/'cases.json', '--gold', p/'gold.json', '--judgements', p/'judge-observations.json',
                    '--output', p/'agent.json', '--judge'], ('agent_run',))
        if 'rag' in args.components and ready['rag']:
            if args.from_run:
                self.recompute_rag()
            else:
                self.python('rag', 'benchmarks.rag', ['--run', '--answers', '--cases', p/'rag-cases.json', '--output', p/'rag-observations.json'])
        if 'voice' in args.components and ready['voice']:
            self.run_voice()
        if 'mqtt' in args.components and ready['mqtt']:
            if args.from_run:
                self.mark_replay('mqtt', p/'mqtt-observations.json')
            else:
                self.run_mqtt()
        return self.finish()

    def preflight(self):
        ready = {name: True for name in COMPONENTS}
        if self.args.from_run: return ready
        docker_services = None
        if {'rag', 'mqtt'} & set(self.args.components):
            try:
                result = subprocess.run(['docker', 'compose', 'ps', '--status', 'running', '--services'],
                    cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
                if result.returncode == 0: docker_services = set(result.stdout.decode('utf-8').split())
            except (OSError, subprocess.TimeoutExpired): pass
        for name in self.args.components:
            reason = None
            required = {'rag': {'rag-service', 'db'}, 'mqtt': {'backend', 'db', 'mqtt', 'device-simulator'}}.get(name)
            if required and (docker_services is None or not required <= docker_services):
                reason = 'Docker/service chưa sẵn sàng; mở Docker Desktop và chạy docker compose up -d.'
            if name == 'voice':
                try:
                    response = httpx.get(self.args.base.rstrip('/')+'/api/ai/voice/session', timeout=5)
                    if response.status_code >= 500: reason = 'Web/AI chưa sẵn sàng; kiểm tra các service Docker.'
                except httpx.HTTPError:
                    reason = 'Không kết nối được web/AI; mở Docker Desktop và chạy docker compose up -d.'
            if reason:
                ready[name] = False
                self.manifest['stages'][name] = {'status': 'skipped', 'reason': reason}
                self.manifest['warnings'].append(name+': '+reason)
                print('Benchmark unavailable: '+name+' — '+reason, flush=True)
        self.flush()
        return ready

    def recompute_agent(self):
        from benchmarks.regrade import regrade
        from benchmarks.score import build_report, fingerprint
        p = self.directory
        try:
            original, labels = read(p/'agent-observations.json'), read(p/'judge-observations.json')
            if labels['source_fingerprint'] != fingerprint(original): raise ValueError('Judge binding mismatch')
            revised = regrade(original, read(p/'cases.json'), suite_sha256=sha(p/'cases.json'))
            save(p/'agent-regraded.json', revised)
            data = build_report(revised, read(p/'cases.json'), read(p/'gold.json'), labels['observations'])
            data['regrading'] = revised['regrading']
            data['original_report_sha256'] = sha(p/'agent-observations.json')
            data['judge'] = {key: labels[key] for key in ('version', 'provider', 'model', 'source_fingerprint', 'human_reviewed')}
            data['judge_source_sha256'] = sha(p/'judge-observations.json')
            save(p/'agent.json', data)
            self.mark_replay('agent_score', p/'agent.json')
        except (OSError, ValueError, KeyError, TypeError):
            self.manifest['stages']['agent_score'] = {'status': 'failed', 'reason': 'Invalid saved agent/judge observations'}
            self.flush()

    def run_mqtt(self):
        # Run in this process so Ctrl+C cancels the coroutine and its finally
        # restores adapters/state. Never SIGKILL a child during MQTT cleanup.
        from tools.test_mqtt_catalog import main as measure_mqtt
        entry = self.manifest['stages']['mqtt'] = {'status': 'running', 'started_at': timestamp()}
        self.flush()
        print('Benchmark: mqtt (restores adapters and simulator state)', flush=True)
        try:
            asyncio.run(measure_mqtt(self.directory/'mqtt-observations.json'))
            entry['status'] = 'completed'
        except BaseException as error:
            entry.update(status='failed', error_type=type(error).__name__)
            if isinstance(error, KeyboardInterrupt): raise
        finally:
            entry['finished_at'] = timestamp(); self.flush()

    def mark_replay(self, name, path):
        self.manifest['stages'][name] = {'status': 'completed' if path.exists() else 'failed', 'mode': 'replay'}
        self.flush()

    def recompute_rag(self):
        from benchmarks.metrics import retrieval_metrics
        from benchmarks.rag import summarize_answers
        path = self.directory/'rag-observations.json'
        try:
            report = read(path)
            report['metrics'] = {'at_'+str(k): retrieval_metrics(report['results'], k) for k in (1, 3, 5)}
            summarize_answers(report)
            save(path, report)
            self.mark_replay('rag', path)
        except (OSError, ValueError, KeyError, TypeError):
            self.manifest['stages']['rag'] = {'status': 'failed', 'reason': 'Invalid saved RAG observations'}
            self.flush()

    def run_voice(self):
        p, args = self.directory, self.args
        if args.from_run:
            self.mark_replay('voice_latency', p/'latency-observations.json')
            from benchmarks.voice import speech_scores, kws_scores
            try:
                report = read(p/'voice-observations.json')
                report['speech']['metrics'] = speech_scores(report['speech']['samples'])
                report['kws']['metrics'] = kws_scores(report['kws']['samples'])
                report['latency'] = latency_scores(read(p/'latency-observations.json'))
                report['latency_source_sha256'] = sha(p/'latency-observations.json')
                save(p/'voice.json', report)
                self.mark_replay('voice', p/'voice.json')
            except (OSError, ValueError, KeyError, TypeError):
                self.manifest['stages']['voice'] = {'status': 'failed', 'reason': 'Invalid saved voice observations'}
                self.flush()
            return
        self.stage('voice_latency', [sys.executable, '-X', 'utf8', ROOT/'tools/measure_voice_latency.py',
            '--base', args.base, '--segments', '--repeats', str(args.voice_repeats), '--output', p/'latency-observations.json'])
        kws_root = args.kws_root
        if not args.skip_kws and kws_root is None and os.name == 'nt':
            kws_root = p/'kws-audio'
            if not self.stage('kws_audio', ['powershell', '-NoProfile', '-File', ROOT/'benchmarks/make_kws_audio.ps1', '-OutputDirectory', kws_root]):
                kws_root = None
        command = ['--run', '--base', args.base, '--cases', p/'voice-cases.json', '--output', p/'voice-observations.json']
        if kws_root and not args.skip_kws: command += ['--kws', '--kws-root', kws_root]
        else: self.manifest['warnings'].append('KWS chưa đo: bỏ qua hoặc không có corpus audio; không dùng lại điểm cũ.')
        if self.manifest['stages']['voice_latency']['status'] == 'completed': command += ['--latency', p/'latency-observations.json']
        if self.python('voice', 'benchmarks.voice', command): shutil.copyfile(p/'voice-observations.json', p/'voice.json')

    def finish(self):
        p = self.directory
        report = {**self.manifest, 'finished_at': timestamp(), 'components': {}, 'warnings': list(self.manifest['warnings'])}
        files = {'agent': ('agent_score', 'agent.json'), 'rag': ('rag', 'rag-observations.json'),
                 'voice': ('voice', 'voice.json'), 'mqtt': ('mqtt', 'mqtt-observations.json')}
        for name in COMPONENTS:
            stage, filename = files[name]
            state = self.manifest['stages'].get(stage, {})
            entry = report['components'][name] = {'status': 'not_measured', 'reason': 'Không chọn trong run này'}
            if name not in self.args.components: continue
            path = p/filename
            entry.update(status=state.get('status', 'failed'), reason=state.get('reason', 'Xem stages trong manifest.json'))
            if state.get('status') != 'completed' or not path.exists():
                if entry['status'] == 'completed': entry['status'] = 'failed'
                continue
            try:
                data = read(path)
                key = 'execution' if name == 'mqtt' else name
                report[key] = data
                entry.update(status='completed', reason='Replay dữ liệu đã lưu' if self.args.from_run else 'Đo trong run này',
                    artifact=filename, sha256=sha(path))
                if name == 'agent':
                    original = read(p/('agent-regraded.json' if self.args.from_run else 'agent-observations.json'))
                    report['agent_summary'] = original['summary']
                    report['agent_passed_cases'] = sum(c['passed'] for c in original['results'])
                    if data['metrics']['clarification']['unreviewed']:
                        entry['status'] = 'partial'; entry['reason'] = 'Thiếu nhãn judge cho một số lượt'
                if name == 'rag':
                    from benchmarks.metrics import retrieval_metrics
                    data['metrics']['by_filter'] = {label: retrieval_metrics(
                        [r for r in data['results'] if bool(r.get('filtered')) == flag], 5)
                        for label, flag in [('filtered', True), ('unfiltered', False)]}
                    for metric in ('answer_assessment_coverage', 'faithfulness_assessment_coverage'):
                        if data['metrics'].get(metric, {}).get('value') != 1:
                            entry['status'] = 'partial'; entry['reason'] = 'Thiếu assessment RAG'
                if name == 'voice':
                    if data['speech']['metrics']['errors'] or data['kws']['metrics']['errors']:
                        entry['status'] = 'partial'; entry['reason'] = 'Một số mẫu audio không đo được'
                    if (p/'latency-observations.json').exists():
                        raw = read(p/'latency-observations.json')
                        data['latency'] = latency_scores(raw)
                        data['latency_source_sha256'] = sha(p/'latency-observations.json')
                        if len(raw['samples']) != 3*self.args.voice_repeats and not self.args.from_run:
                            entry['status'] = 'partial'; entry['reason'] = 'Thiếu lượt đo latency'
                if name == 'mqtt':
                    data['metrics'] = execution_metrics(data)
                    if not data['restored']: entry.update(status='failed', reason='Chưa phục hồi adapter/trạng thái; xem artifact')
            except (OSError, ValueError, KeyError, TypeError):
                report.pop('execution' if name == 'mqtt' else name, None)
                entry.update(status='failed', reason='Artifact không hợp lệ hoặc thiếu trường dữ liệu')
        good = all(report['components'][name]['status'] == 'completed' for name in self.args.components)
        good = good and not any(s['status'] == 'failed' for s in self.manifest['stages'].values())
        report['status'] = 'completed' if good else 'partial'
        report['artifacts_sha256'] = {f.name: sha(f) for f in sorted(p.glob('*.json')) if f.name not in {'manifest.json', 'report.json'}}
        self.manifest.update(status=report['status'], finished_at=report['finished_at'])
        self.flush()
        save(p/'report.json', report)
        atomic_text(p/'report.md', render(report, p))
        if not self.args.no_publish: publish(report)
        print('Benchmark '+report['status']+': '+str(p/'report.md'), flush=True)
        return 0 if good else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', help='Enable provider calls and local service measurements')
    parser.add_argument('--from-run', type=Path, help='Recompute an archived pipeline run offline, preserving its observations')
    parser.add_argument('--components', nargs='+', choices=COMPONENTS)
    parser.add_argument('--mqtt', action='store_true', help='Also run MQTT controls; temporarily changes adapters/states and restores them')
    parser.add_argument('--cases', type=Path, default=ROOT/'benchmarks/cases-v3.json')
    parser.add_argument('--gold', type=Path, default=ROOT/'benchmarks/metric-gold-v3.json')
    parser.add_argument('--only', nargs='+', help='Agent case IDs, useful for a small smoke run')
    parser.add_argument('--repeats', type=int, default=1)
    parser.add_argument('--concurrency', type=int, default=2)
    parser.add_argument('--voice-repeats', type=int, choices=range(1, 11), default=3)
    parser.add_argument('--base', default='http://127.0.0.1:5173')
    parser.add_argument('--kws-root', type=Path)
    parser.add_argument('--skip-kws', action='store_true')
    parser.add_argument('--stage-timeout', type=int, default=1800)
    parser.add_argument('--output-root', type=Path, default=ROOT/'benchmarks/results/runs')
    parser.add_argument('--no-publish', action='store_true', help='Archive only; leave latest reports/docs unchanged')
    args = parser.parse_args()
    if args.from_run and args.run: parser.error('Choose --run or --from-run')
    if args.repeats < 1 or not 1 <= args.concurrency <= 4 or args.stage_timeout < 1: parser.error('Invalid repeat/concurrency/timeout')
    if args.from_run:
        args.from_run = args.from_run.resolve()
        if not (args.from_run/'manifest.json').is_file(): parser.error('--from-run requires an archived pipeline manifest.json')
        args.cases, args.gold = args.from_run/'cases.json', args.from_run/'gold.json'
        args.components = args.components or read(args.from_run/'manifest.json')['selected_components']
        if args.only: parser.error('--only is for live runs, not frozen replay')
    args.components = args.components or ['agent', 'rag', 'voice']
    if set(args.components)-set(COMPONENTS): parser.error('Invalid archived component selection')
    if args.mqtt and 'mqtt' not in args.components: args.components.append('mqtt')
    args.components = list(dict.fromkeys(args.components))
    suite = read(args.cases); gold = read(args.gold)
    if gold['suite_sha256'] != sha(args.cases): parser.error('Gold does not match the selected corpus')
    validate_suite(suite)
    if args.only and set(args.only)-{c['id'] for c in suite['cases']}: parser.error('Unknown --only case ID')
    if not args.run and not args.from_run:
        print(json.dumps({'preview_only': True, 'components': args.components,
            'agent_cases': args.only or len(suite['cases']), 'judge': 'enabled with --run',
            'publish': not args.no_publish, 'mqtt_changes_devices': 'mqtt' in args.components}, ensure_ascii=True))
        return 0
    pipeline = Pipeline(args)
    try:
        return pipeline.run()
    except (Exception, KeyboardInterrupt) as error:
        # Preserve partial evidence and update latest with a visible failure.
        # Never print raw subprocess/provider/connection errors.
        pipeline.manifest['stages']['pipeline'] = {'status': 'failed', 'error_type': type(error).__name__}
        try: pipeline.finish()
        except Exception: pipeline.flush()
        print('Benchmark interrupted/failed; inspect '+str(pipeline.directory/'manifest.json'), flush=True)
        return 1


if __name__ == '__main__': raise SystemExit(main())
