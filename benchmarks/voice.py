"""Speech component benchmark. Synthetic audio is never called human WER."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import re
import time
import unicodedata
from datetime import datetime, timezone

import httpx
import websockets
from benchmarks.metrics import edit_distance, rate
from benchmarks.run import percentile
from benchmarks.score import write, read


def words(text):
    return re.findall(r'\w+',unicodedata.normalize('NFC',text).casefold(),flags=re.UNICODE)


def speech_scores(rows):
    edits=reference_words=0
    for row in rows:
        if 'transcript' not in row: continue
        reference=words(row['reference']); hypothesis=words(row['transcript'])
        edits+=edit_distance(reference,hypothesis); reference_words+=len(reference)
    return {'word_error_rate':rate(edits,reference_words,scope='synthetic TTS -> deployed STT; NFC/lowercase/punctuation normalization, no number rewriting'),
        'successful_samples':sum('transcript' in r for r in rows),'total_samples':len(rows),
        'errors':sum('error_type' in r for r in rows)}


async def speech(client, cases):
    rows=[]
    for case in cases:
        row={**case,'origin':'local TTS synthetic speech'}
        try:
            audio=await client.post('/api/ai/speech/synthesize',json={'text':case['reference']})
            audio.raise_for_status()
            row['audio_sha256']=hashlib.sha256(audio.content).hexdigest()
            started=time.perf_counter()
            result=await client.post('/api/ai/speech/transcribe',headers={'Content-Type':'audio/wav'},content=audio.content)
            result.raise_for_status()
            row.update(transcript=result.json()['text'],stt_http_ms=round((time.perf_counter()-started)*1000,2))
        except Exception as error: row['error_type']=type(error).__name__
        rows.append(row)
    return rows


async def kws(base, token, cases):
    from tools.test_kws import pcm
    rows=[]
    for case in cases:
        path=Path(case['path']); row={**case,'origin':'synthetic local English voice clip'}
        if not path.exists():
            rows.append({**row,'error_type':'MissingAudio'}); continue
        row['audio_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
        raw=pcm(path,.5)
        try:
            async with websockets.connect(base.replace('http://','ws://').replace('https://','wss://')+'/api/ai/voice/session') as socket:
                await socket.send(json.dumps({'type':'start','token':token,'wake_word':True}))
                ready=json.loads(await asyncio.wait_for(socket.recv(),15))
                state=json.loads(await asyncio.wait_for(socket.recv(),15))
                if ready['type']!='ready' or state['type']!='state': raise ValueError('Unexpected wake handshake')
                epoch=state['wake_epoch']; detected=False
                for offset in range(0,len(raw),3200):
                    await socket.send(b'KWS1'+epoch.to_bytes(4,'little')+raw[offset:offset+3200])
                    result=json.loads(await asyncio.wait_for(socket.recv(),15))
                    if result['type']=='awakened':
                        detected=True; row['end_sample']=result['end_sample']; break
                    if result['type']!='wake_ack': raise ValueError('Unexpected KWS response')
                    await asyncio.sleep(.1)
                row['detected']=detected
                await socket.send(json.dumps({'type':'close'}))
        except Exception as error: row['error_type']=type(error).__name__
        rows.append(row)
    return rows


def kws_scores(rows):
    valid=[r for r in rows if 'detected' in r]
    positive=[r for r in valid if r['positive']]; negative=[r for r in valid if not r['positive']]
    return {'false_accept_rate':rate(sum(r['detected'] for r in negative),len(negative),scope='negative synthetic clips, per-clip; not false accepts/hour'),
        'false_reject_rate':rate(sum(not r['detected'] for r in positive),len(positive),scope='positive synthetic clips'),
        'valid_samples':len(valid),'total_samples':len(rows),'errors':len(rows)-len(valid)}


def latency_scores(report):
    rows=report['samples']
    def distribution(key, completed_only=False):
        values=[r[key] for r in rows if key in r and (not completed_only or r.get('agent_completed') is True)]
        return {'p50_ms':percentile(values,.5),'p95_ms':percentile(values,.95),'samples':len(values)}
    return {'first_meaningful_audio_ready':{**distribution('audio_ready_ms',True),
                'scope':'conditional on agent completion telemetry; semantic answer correctness not scored'},
        'first_result_or_error_audio_ready':distribution('audio_ready_ms'),
        'first_any_audio_ready':distribution('first_any_audio_ms'),
        'completion_ready':distribution('last_audio_ready_ms'),
        'agent_incomplete_rate':rate(sum(r.get('agent_completed') is False for r in rows),len(rows),
            scope='read-only unique voice turns missing agent completion telemetry; includes fallback; not semantic task success'),
        'scope':'utterance.end -> received server audio; excludes capture/VAD, browser playback and audible completion',
        'perceived_speech_end_to_play':{'value':None,'status':'not_measured','reason':'Requires browser microphone/playback timestamps'},
        'barge_in_success_rate':{'value':None,'status':'not_measured','reason':'Requires timed interruption trials and observed playback cancellation'}}


async def execute(args, suite):
    if args.kws_root:
        suite['kws']=[{**case,'path':str(args.kws_root/Path(case['path']).name)} for case in suite['kws']]
    async with httpx.AsyncClient(base_url=args.base,timeout=120) as client:
        auth=await client.post('/api/dashboard/auth/login',json={'user_id':args.user,'pin':args.pin})
        auth.raise_for_status(); token=auth.json()['access_token']
        client.headers['Authorization']='Bearer '+token
        rows=await speech(client,suite['speech'])
        wake=await kws(args.base,token,suite['kws']) if args.kws else []
    report={'version':'voice-component-metrics-v1','measured_at':datetime.now(timezone.utc).isoformat(),
        'speech':{'metrics':speech_scores(rows),'samples':rows},
        'kws':{'metrics':kws_scores(wake),'samples':wake},
        'human_audio_wer':{'value':None,'status':'not_measured','reason':'No consented, transcribed human speech corpus supplied'}}
    if args.latency:
        report['latency']=latency_scores(read(args.latency))
        report['latency_source_sha256']=hashlib.sha256(args.latency.read_bytes()).hexdigest()
    write(args.output,report)
    print(json.dumps({k:v['metrics'] for k,v in report.items() if isinstance(v,dict) and 'metrics' in v}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true')
    parser.add_argument('--kws',action='store_true')
    parser.add_argument('--kws-root',type=Path,help='Directory of reproducibly generated or recorded labeled WAV files')
    parser.add_argument('--base',default='http://127.0.0.1:5173')
    parser.add_argument('--user',default='minh-duc')
    parser.add_argument('--pin',default='1234')
    parser.add_argument('--cases',type=Path,default=Path('benchmarks/voice-cases.json'))
    parser.add_argument('--latency',type=Path)
    parser.add_argument('--from-report',type=Path,help='Recompute saved speech/KWS observations, no network calls')
    parser.add_argument('--output',type=Path,default=Path('.work/benchmarks/voice-metrics.json'))
    args=parser.parse_args(); suite=read(args.cases)
    if args.from_report:
        report=read(args.from_report)
        report['speech']['metrics']=speech_scores(report['speech']['samples'])
        report['kws']['metrics']=kws_scores(report['kws']['samples'])
        if args.latency:
            report['latency']=latency_scores(read(args.latency))
            report['latency_source_sha256']=hashlib.sha256(args.latency.read_bytes()).hexdigest()
        write(args.output,report)
        return
    print(json.dumps({'speech_cases':len(suite['speech']),'kws_cases':len(suite['kws'])}),flush=True)
    if args.run: asyncio.run(execute(args,suite))


if __name__=='__main__': main()
