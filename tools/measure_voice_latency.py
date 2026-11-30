"""Measure the deployed voice pipeline with local synthesized input and live LLM.

Read-only scenarios; closes test conversations. No keys or audio are saved.
Timing starts at utterance.end, excluding microphone duration and client VAD.
"""
import argparse
import asyncio
import audioop
import io
import json
from pathlib import Path
from statistics import median
import time
import wave
from uuid import uuid4

import httpx
import websockets


async def measure(base, repeats, destination, segments=False, vad_ms=700):
    cases = [('greeting', 'Xin chào HomeMate.'),
             ('device_read', 'Điều hòa phòng khách đang đặt bao nhiêu độ?'),
             ('context_followup', 'Còn phòng ngủ thì sao?')]
    rows, conversations = [], set()
    async with httpx.AsyncClient(base_url=base, timeout=160) as client:
        response = await client.post('/api/dashboard/auth/login', json={'user_id': 'minh-duc', 'pin': '1234'})
        response.raise_for_status()
        token = response.json()['access_token']
        client.headers['Authorization'] = 'Bearer ' + token
        clips = {}
        for name, text in cases:
            response = await client.post('/api/ai/speech/synthesize', json={'text': text})
            response.raise_for_status()
            with wave.open(io.BytesIO(response.content)) as audio:
                assert audio.getsampwidth() == 2 and audio.getnchannels() == 1
                pcm = audio.readframes(audio.getnframes())
                if audio.getframerate() != 16000:
                    pcm = audioop.ratecv(pcm, 2, 1, audio.getframerate(), 16000, None)[0]
                clips[name] = pcm
        try:
            for repeat in range(1, repeats + 1):
                for group in [cases[:1], cases[1:]]:
                    url = base.replace('http://', 'ws://').replace('https://', 'wss://') + '/api/ai/voice/session'
                    async with websockets.connect(url, max_size=8_000_000) as socket:
                        await socket.send(json.dumps({'type': 'start', 'token': token, 'audio_mode': 'segments' if segments else 'wav'}))
                        while True:
                            message = json.loads(await asyncio.wait_for(socket.recv(), 30))
                            if message['type'] == 'state' and message['phase'] == 'listening': break
                        for name, text in group:
                            turn = str(uuid4())
                            await socket.send(json.dumps({'type': 'utterance.start', 'turn_id': turn}))
                            for offset in range(0, len(clips[name]), 1280):
                                await socket.send(clips[name][offset:offset + 1280])
                            started = time.perf_counter()
                            await socket.send(json.dumps({'type': 'utterance.end', 'turn_id': turn}))
                            row = {'case': name, 'repeat': repeat, 'turn_id': turn, 'input': text}
                            audio_received, finished_metrics = False, False
                            header = {}
                            while not (audio_received and finished_metrics):
                                raw = await asyncio.wait_for(socket.recv(), 170)
                                elapsed = round((time.perf_counter() - started) * 1000)
                                if isinstance(raw, bytes):
                                    assert raw[:4] == b'RIFF'
                                    row.setdefault('first_any_audio_ms', elapsed)
                                    if header.get('kind') == 'progress':
                                        row['progress_audio_ms'] = elapsed
                                        continue
                                    row.setdefault('audio_ready_ms', elapsed)
                                    row['last_audio_ready_ms'] = elapsed
                                    with wave.open(io.BytesIO(raw)) as audio:
                                        row['reply_audio_ms'] = row.get('reply_audio_ms', 0) + round(audio.getnframes() / audio.getframerate() * 1000)
                                    audio_received = header.get('last', True)
                                    continue
                                event = json.loads(raw)
                                if event['type'] == 'audio': header = event
                                if event['type'] == 'error': raise RuntimeError(event['message'])
                                if event['type'] == 'transcript': row['transcript'] = event['text']
                                if event['type'] == 'reply':
                                    row.update(reply=event['text'], reply_ready_ms=elapsed)
                                    if event.get('conversation_id'): conversations.add(event['conversation_id'])
                                if event['type'] == 'metric':
                                    if event.get('stage') == 'tts_first': row['tts_prepared'] = event.get('prepared', False)
                                    if event.get('stage') == 'agent_detail': row['agent_events'] = event['events']
                                    elif 'stage' in event: row[event['stage'] + '_ms'] = event['milliseconds']
                                    if 'timings' in event:
                                        row.update({k + '_ms': v for k, v in event['timings'].items()})
                                        finished_metrics = True
                            row['agent_completed'] = 'agent_ms' in row
                            row['with_vad_estimate_ms'] = row['audio_ready_ms'] + vad_ms
                            row['other_ms'] = row['last_audio_ready_ms'] - sum(row.get(k, 0) for k in ['stt_ms', 'agent_ms', 'tts_ms'])
                            rows.append(row)
                            print(json.dumps(row, ensure_ascii=False), flush=True)
                            await socket.send(json.dumps({'type': 'playback.done', 'turn_id': turn, 'sequence': header.get('sequence')}))
                            while True:
                                event = json.loads(await asyncio.wait_for(socket.recv(), 30))
                                if event['type'] == 'state' and event['phase'] == 'listening': break
                        await socket.send(json.dumps({'type': 'close'}))
                        while json.loads(await socket.recv())['type'] != 'closed': pass
        finally:
            for identifier in conversations:
                response = await client.delete('/api/dashboard/agent/conversations/' + identifier)
                response.raise_for_status()
            summary = {}
            for name, _ in cases:
                samples = [r for r in rows if r['case'] == name and r['agent_completed']]
                summary[name] = {'samples': len(samples), 'failed': sum(r['case'] == name and not r['agent_completed'] for r in rows),
                    'median_ms': {key: median(r[key] for r in samples) for key in
                        ['stt_ms', 'agent_ms', 'tts_ms', 'reply_ready_ms', 'audio_ready_ms', 'with_vad_estimate_ms', 'other_ms']} if samples else {}}
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps({'base': base, 'summary': summary, 'samples': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
            print('SUMMARY ' + json.dumps(summary), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://127.0.0.1:5173')
    parser.add_argument('--repeats', type=int, choices=range(1, 11), default=3)
    parser.add_argument('--output', type=Path, default=Path('.work/voice-latency.json'))
    parser.add_argument('--segments', action='store_true', help='Measure sentence audio and one courtesy message on slow turns')
    parser.add_argument('--vad-ms', type=int, default=700, help='Estimated client endpoint delay; browser tool measures it instead')
    args = parser.parse_args()
    asyncio.run(measure(args.base.rstrip('/'), args.repeats, args.output, args.segments, args.vad_ms))
