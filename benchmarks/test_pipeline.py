"""Orchestration, publication and offline replay contracts; no provider calls."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import httpx

import pytest
from benchmarks import pipeline

PROJECT = pipeline.ROOT


def options(root, **overrides):
    values = dict(from_run=None, components=['agent', 'rag', 'voice'],
        cases=PROJECT/'benchmarks/cases-v3.json', gold=PROJECT/'benchmarks/metric-gold-v3.json',
        repeats=1, concurrency=2, voice_repeats=3, only=None, base='http://localhost:5173',
        kws_root=None, skip_kws=True, stage_timeout=60, output_root=root/'benchmarks/results/runs', no_publish=False)
    values.update(overrides)
    return Namespace(**values)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    (tmp_path/'docs').mkdir()
    (tmp_path/'docs/benchmark.md').write_text('# Benchmark\n\nManual historical evidence.\n', encoding='utf-8')
    (tmp_path/'benchmarks').mkdir()
    for name in ('rag-cases.json', 'voice-cases.json'):
        shutil.copyfile(PROJECT/'benchmarks'/name, tmp_path/'benchmarks'/name)
    monkeypatch.setattr(pipeline, 'ROOT', tmp_path)
    # publish's default was defined at import time; tests must never touch repo docs.
    original = pipeline.publish
    monkeypatch.setattr(pipeline, 'publish', lambda report: original(report, tmp_path))
    return tmp_path


def archived_source(root):
    source = root/'recorded'
    source.mkdir()
    paths = {'cases.json': PROJECT/'benchmarks/cases-v3.json',
        'gold.json': PROJECT/'benchmarks/metric-gold-v3.json',
        'rag-cases.json': PROJECT/'benchmarks/rag-cases.json',
        'voice-cases.json': PROJECT/'benchmarks/voice-cases.json',
        'agent-observations.json': PROJECT/'benchmarks/results/fixes-2026-12-08/planning-after.json',
        'judge-observations.json': PROJECT/'benchmarks/results/fixes-2026-12-08/clarification-after.json',
        'rag-observations.json': PROJECT/'benchmarks/results/fixes-2026-12-08/rag-after.json',
        'voice-observations.json': PROJECT/'benchmarks/results/voice-metrics-2026-12-08.json',
        'latency-observations.json': PROJECT/'benchmarks/results/fixes-2026-12-08/voice-after-observations.json',
        'mqtt-observations.json': PROJECT/'benchmarks/results/mqtt-execution-2026-12-08.json'}
    for name, origin in paths.items(): shutil.copyfile(origin, source/name)
    pipeline.save(source/'manifest.json', {'run_id': 'imported-historical-evidence', 'selected_components': list(pipeline.COMPONENTS)})
    return source


def test_generated_section_preserves_historical_text_and_updates_only_once():
    manual = '# Benchmark\n\nHuman-authored details, 91% historical baseline.\n'
    once = pipeline.generated_section(manual, 'First result')
    twice = pipeline.generated_section(once, 'Second result')
    assert 'First result' not in twice and 'Second result' in twice
    assert 'Human-authored details, 91% historical baseline.' in twice
    assert twice.count(pipeline.START) == twice.count(pipeline.END) == 1
    with pytest.raises(ValueError): pipeline.generated_section(manual+pipeline.START, 'Never overwrite')


def test_full_replay_recalculates_and_publishes_without_network_or_child_process(workspace, monkeypatch):
    source = archived_source(workspace)
    def forbidden(*args, **kwargs): raise AssertionError('Replay must not start a process or provider')
    monkeypatch.setattr(subprocess, 'run', forbidden)
    runner = pipeline.Pipeline(options(workspace, from_run=source, components=list(pipeline.COMPONENTS)))
    assert runner.run() == 0
    report = pipeline.read(runner.directory/'report.json')
    assert report['status'] == 'completed' and report['mode'] == 'replay'
    assert report['agent_passed_cases'] == 119
    assert report['agent']['metrics']['plan_accuracy']['value'] == pytest.approx(217/228)
    assert report['rag']['metrics']['at_5']['recall_at_k']['value'] == 1
    assert report['voice']['latency']['first_result_or_error_audio_ready']['samples'] == 9
    assert report['voice']['latency_source_sha256'] == pipeline.sha(runner.directory/'latency-observations.json')
    assert report['rag']['metrics']['by_filter']['filtered']['queries'] == 7
    assert report['execution']['metrics']['execution_success_rate']['numerator'] == 59
    assert report['execution']['metrics']['cleanup_restored']
    assert pipeline.read(workspace/'benchmarks/results/latest.json')['run_id'] == runner.run_id
    assert pipeline.read(workspace/'benchmarks/results/latest-complete.json')['run_id'] == runner.run_id
    document = (workspace/'docs/benchmark.md').read_text(encoding='utf-8')
    assert 'Manual historical evidence.' in document and runner.run_id in document
    assert '+07:00' in document and 'giờ Việt Nam' in document
    assert (workspace/'docs/benchmark-latest.md').exists()
    # Repeat into a new directory, preserving every observation of the first run.
    original_hash = pipeline.sha(runner.directory/'agent-observations.json')
    second = pipeline.Pipeline(options(workspace, from_run=runner.directory, components=list(pipeline.COMPONENTS)))
    assert second.run() == 0 and second.directory != runner.directory
    assert pipeline.sha(runner.directory/'agent-observations.json') == original_hash
    assert (workspace/'docs/benchmark.md').read_text(encoding='utf-8').count(pipeline.START) == 1


def test_failed_child_publishes_partial_without_old_scores_or_secrets(workspace, monkeypatch, capsys):
    previous = {'run_id': 'last-good-run'}
    pipeline.save(workspace/'benchmarks/results/latest-complete.json', previous)
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: subprocess.CompletedProcess(a, 7, 'PRIVATE_KEY', 'PRIVATE_DSN'))
    runner = pipeline.Pipeline(options(workspace, components=['agent']))
    assert runner.run() == 1
    report = pipeline.read(workspace/'benchmarks/results/latest.json')
    assert report['status'] == 'partial' and 'agent' not in report
    assert report['components']['rag']['status'] == 'not_measured'
    assert runner.manifest['stages']['agent_score']['status'] == 'skipped'
    assert pipeline.read(workspace/'benchmarks/results/latest-complete.json') == previous
    assert all(row[2] == 'Chưa đo' for row in pipeline.metric_rows(report))
    assert 'PRIVATE_' not in capsys.readouterr().out
    assert 'PRIVATE_' not in (runner.directory/'manifest.json').read_text()


def test_judge_coverage_errors_cannot_publish_a_completed_run(workspace):
    runner = pipeline.Pipeline(options(workspace, components=['agent']))
    data = pipeline.read(PROJECT/'benchmarks/results/fixes-2026-12-08/agent-after.json')
    data['metrics']['clarification']['unreviewed'] = 2
    pipeline.save(runner.directory/'agent.json', data)
    shutil.copyfile(PROJECT/'benchmarks/results/fixes-2026-12-08/planning-after.json', runner.directory/'agent-observations.json')
    runner.manifest['stages']['agent_score'] = {'status': 'completed'}
    assert runner.finish() == 1
    assert pipeline.read(runner.directory/'report.json')['components']['agent']['status'] == 'partial'
    assert not (workspace/'benchmarks/results/latest-complete.json').exists()


def test_mqtt_cleanup_failure_is_visible_even_when_every_ack_succeeded(workspace):
    runner = pipeline.Pipeline(options(workspace, components=['mqtt']))
    data = pipeline.read(PROJECT/'benchmarks/results/mqtt-execution-2026-12-08.json')
    data['restored'] = False
    pipeline.save(runner.directory/'mqtt-observations.json', data)
    runner.manifest['stages']['mqtt'] = {'status': 'completed'}
    assert runner.finish() == 1
    report = pipeline.read(runner.directory/'report.json')
    assert report['components']['mqtt']['status'] == 'failed'
    assert not report['execution']['metrics']['cleanup_restored']


def test_modified_archived_observations_fail_integrity_check(workspace):
    source = archived_source(workspace)
    pipeline.save(source/'report.json', {'artifacts_sha256': {'agent-observations.json': 'invalid-hash'}})
    runner = pipeline.Pipeline(options(workspace, from_run=source))
    with pytest.raises(ValueError, match='hash mismatch'): runner.snapshot()


def test_preview_never_allocates_runs_or_publishes(workspace, monkeypatch, capsys):
    monkeypatch.setattr('sys.argv', ['pipeline', '--cases', str(PROJECT/'benchmarks/cases-v3.json'),
        '--gold', str(PROJECT/'benchmarks/metric-gold-v3.json'), '--output-root', str(workspace/'runs')])
    assert pipeline.main() == 0
    assert json.loads(capsys.readouterr().out)['preview_only']
    assert not (workspace/'runs').exists()
    assert not (workspace/'docs/benchmark-latest.md').exists()


def test_unavailable_voice_is_explained_without_starting_measurements(workspace, monkeypatch):
    def unavailable(*args, **kwargs): raise httpx.ConnectError('PRIVATE_CONNECTION_DETAILS')
    def forbidden(*args, **kwargs): raise AssertionError('Unavailable voice must not start a child')
    monkeypatch.setattr(httpx, 'get', unavailable)
    monkeypatch.setattr(subprocess, 'run', forbidden)
    runner = pipeline.Pipeline(options(workspace, components=['voice']))
    assert runner.run() == 1
    report = pipeline.read(runner.directory/'report.json')
    assert report['components']['voice']['status'] == 'skipped'
    assert 'Docker Desktop' in report['components']['voice']['reason']
    assert 'PRIVATE_CONNECTION' not in (runner.directory/'report.json').read_text(encoding='utf-8')


def test_interrupted_child_is_not_left_running_in_manifest(workspace, monkeypatch):
    def interrupted(*args, **kwargs): raise KeyboardInterrupt()
    monkeypatch.setattr(subprocess, 'run', interrupted)
    runner = pipeline.Pipeline(options(workspace, components=['agent']))
    with pytest.raises(KeyboardInterrupt): runner.run()
    stage = pipeline.read(runner.directory/'manifest.json')['stages']['agent_run']
    assert stage['status'] == 'interrupted' and stage['finished_at']
    assert runner.finish() == 1
    assert pipeline.read(workspace/'benchmarks/results/latest.json')['status'] == 'partial'
