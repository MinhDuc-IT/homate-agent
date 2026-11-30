"""Local voice smoke test through nginx. --provider also tests a greeting via LLM.

No device command is requested. The created test conversation is closed afterwards.
"""
import argparse
import asyncio
import audioop
import io
import json
import wave
from uuid import uuid4

import httpx
import websockets


async def main(provider=False):
    async with httpx.AsyncClient(base_url='http://127.0.0.1:5173', timeout=120) as client:
        login = await client.post('/api/dashboard/auth/login', json={'user_id': 'minh-duc', 'pin': '1234'})
        login.raise_for_status()
        token = login.json()['access_token']
        client.headers['Authorization'] = 'Bearer ' + token
        synthesized = await client.post('/api/ai/speech/synthesize', json={'text': 'Xin chào HomeMate.'})
        synthesized.raise_for_status()
        with wave.open(io.BytesIO(synthesized.content)) as audio:
            assert audio.getsampwidth() == 2 and audio.getnchannels() == 1
            pcm = audio.readframes(audio.getnframes())
            if audio.getframerate() != 16000:
                pcm = audioop.ratecv(pcm, 2, 1, audio.getframerate(), 16000, None)[0]
        transcript = await client.post('/api/ai/speech/transcribe', headers={'Content-Type': 'audio/wav'}, content=synthesized.content)
        transcript.raise_for_status()
        assert transcript.json()['text'].strip()
        print('PASS: local Piper to Sherpa-ONNX roundtrip')
        conversation_id = None
        try:
            async with websockets.connect('ws://127.0.0.1:5173/api/ai/voice/session', max_size=8_000_000) as socket:
                async def receive(kind):
                    for _ in range(40):
                        raw = await asyncio.wait_for(socket.recv(), 160)
                        if isinstance(raw, bytes): return raw
                        message = json.loads(raw)
                        if message['type'] == 'error': raise AssertionError(message['message'])
                        if message['type'] == kind: return message
                    raise AssertionError('Missing event ' + kind)
                await socket.send(json.dumps({'type': 'start', 'token': token}))
                await receive('ready'); await receive('state')
                identifier = str(uuid4())
                await socket.send(json.dumps({'type': 'utterance.start', 'turn_id': identifier}))
                await socket.send(pcm[:640])
                await socket.send(json.dumps({'type': 'utterance.discard', 'turn_id': identifier}))
                await receive('state'); await receive('state')
                print('PASS: authenticated WebSocket and discarded short audio through nginx')
                if provider:
                    identifier = str(uuid4())
                    await socket.send(json.dumps({'type': 'utterance.start', 'turn_id': identifier}))
                    for offset in range(0, len(pcm), 1280): await socket.send(pcm[offset:offset + 1280])
                    await socket.send(json.dumps({'type': 'utterance.end', 'turn_id': identifier}))
                    await receive('transcript')
                    reply = await receive('reply')
                    conversation_id = reply.get('conversation_id')
                    await receive('audio')
                    audio = await receive('binary')
                    assert isinstance(audio, bytes) and audio[:4] == b'RIFF'
                    await socket.send(json.dumps({'type': 'playback.done', 'turn_id': identifier}))
                    assert (await receive('state'))['phase'] == 'listening'
                    print('PASS: spoken greeting -> STT -> configured agent -> TTS -> listen again')
                await socket.send(json.dumps({'type': 'close'}))
                await receive('closed')
        finally:
            if conversation_id:
                response = await client.delete('/api/dashboard/agent/conversations/' + conversation_id)
                response.raise_for_status()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', action='store_true', help='Also call the configured LLM provider for one greeting')
    asyncio.run(main(parser.parse_args().provider))
