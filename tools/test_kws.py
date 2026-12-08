"""Streaming KWS smoke test through nginx. No STT/LLM/device writes.

Provide an English recording of Friday; optional negative WAVs must not trigger.
"""
import argparse
import asyncio
import audioop
import json
import time
import wave
from pathlib import Path
import httpx
import websockets


def pcm(path, lead_seconds=.5):
    with wave.open(str(path)) as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError('Use mono PCM16 WAV')
        raw = wav.readframes(wav.getnframes())
        if wav.getframerate() != 16000:
            raw = audioop.ratecv(raw, 2, 1, wav.getframerate(), 16000, None)[0]
    return b'\0\0' * round(16000 * lead_seconds) + raw + b'\0\0' * 16000


async def main(args):
    async with httpx.AsyncClient(base_url=args.base, timeout=30) as client:
        response = await client.post('/api/dashboard/auth/login', json={'user_id': 'minh-duc', 'pin': '1234'})
        response.raise_for_status(); token = response.json()['access_token']
        url = args.base.replace('http://', 'ws://').replace('https://', 'wss://') + '/api/ai/voice/session'
        for path, expected in [(p, False) for p in args.negative] + [(args.wav, True)]:
            async with websockets.connect(url) as socket:
                async def event():
                    result = json.loads(await asyncio.wait_for(socket.recv(), 10))
                    assert result['type'] not in {'reply', 'transcript', 'audio', 'error'}, result.get('type')
                    return result
                await socket.send(json.dumps({'type': 'start', 'token': token, 'wake_word': True}))
                assert (await event())['wake_phrase'] == 'Friday'
                epoch = (await event())['wake_epoch']
                raw = pcm(path, args.lead_seconds); hit = None; started = time.perf_counter()
                for offset in range(0, len(raw), 3200):
                    await socket.send(b'KWS1' + epoch.to_bytes(4, 'little') + raw[offset:offset + 3200])
                    result = await event()
                    if result['type'] == 'awakened':
                        end = result['end_sample']
                        sent = (offset + len(raw[offset:offset + 3200])) // 2
                        assert args.lead_seconds * 16000 <= end <= sent, 'KWS timestamp lost its absolute offset'
                        assert sent - end < 32000, 'Command tail fell outside the browser ring'
                        assert (await event())['phase'] == 'listening'
                        hit = (offset + len(raw[offset:offset + 3200])) / 32000
                        break
                    assert result['type'] == 'wake_ack'
                    await asyncio.sleep(.1)
                assert (hit is not None) == expected, f'Wrong KWS result for {path.name}'
                if expected: assert hit < len(raw) / 32000, 'Must detect before end of clip'
                print(json.dumps({'file': path.name, 'detected': expected,
                    'audio_seconds_until_hit': hit, 'wall_seconds': round(time.perf_counter() - started, 3)}))
                await socket.send(json.dumps({'type': 'close'}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wav', type=Path, required=True)
    parser.add_argument('--negative', type=Path, action='append', default=[])
    parser.add_argument('--base', default='http://127.0.0.1:5173')
    parser.add_argument('--lead-seconds', type=float, default=.5,
                        help='Silence before keyword; use 10 or 60 to test decoder resets')
    asyncio.run(main(parser.parse_args()))
