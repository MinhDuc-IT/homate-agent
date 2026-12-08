"""Shared KWS model, isolated streaming state per connection. No STT involved."""
import asyncio
import threading
from functools import lru_cache
from pathlib import Path
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()
lock = threading.Lock()
slots = asyncio.Semaphore(8)


@lru_cache(maxsize=1)
def spotter():
    import sherpa_onnx
    root = Path(__file__).parent / 'models' / 'sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01'
    return sherpa_onnx.KeywordSpotter(tokens=str(root / 'tokens.txt'),
        encoder=str(root / 'encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx'),
        decoder=str(root / 'decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx'),
        joiner=str(root / 'joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx'),
        keywords_file=str(root / 'friday.txt'), num_threads=1, provider='cpu',
        keywords_threshold=.35, keywords_score=1.0, num_trailing_blanks=1)


class KeywordStream:
    def __init__(self):
        self.model = spotter()
        self.stream = self.model.create_stream()
        self.samples = 0
        self.recent = bytearray()

    def locate_keyword(self):
        """Align a trigger on a fresh, bounded stream with a known origin.

        Sherpa 1.13.4 resets decoder time on silence without exposing that
        offset in Python (even C API start_time stays zero in this case).
        Replay only the last two seconds when triggered, never the full session.
        Friday and decoder lookahead fit inside this window; an unverified
        trigger must not send a stale timestamp to the browser.
        """
        import numpy as np
        stream = self.model.create_stream()
        origin = self.samples - len(self.recent) // 2
        audio = np.frombuffer(self.recent, dtype='<i2').astype(np.float32) / 32768
        stream.accept_waveform(16000, audio)
        while self.model.is_ready(stream):
            self.model.decode_stream(stream)
            result = self.model.keyword_spotter.get_result(stream)
            if result.keyword.strip() and result.timestamps:
                end = origin + round((result.timestamps[-1] + .08) * 16000)
                if origin <= end <= self.samples:
                    return end
        return None

    def push(self, raw):
        import numpy as np
        samples = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768
        self.samples += len(samples)
        self.recent.extend(raw)
        if len(self.recent) > 64000:
            del self.recent[:-64000]
        with lock:
            self.stream.accept_waveform(16000, samples)
            while self.model.is_ready(self.stream):
                self.model.decode_stream(self.stream)
                # Read the result once: the native API consumes the detection.
                # Calling keyword() then timestamps() separately loses alignment.
                result = self.model.keyword_spotter.get_result(self.stream)
                if result.keyword.strip():
                    end = self.locate_keyword()
                    if end is not None:
                        return {'detected': True, 'keyword': 'Friday', 'end_sample': end}
        return {'detected': False}


@router.websocket('/kws')
async def keyword_socket(socket: WebSocket):
    await socket.accept()
    acquired = False
    try:
        await asyncio.wait_for(slots.acquire(), .1); acquired = True
        stream = await asyncio.to_thread(KeywordStream)
        await socket.send_json({'ready': True, 'keyword': 'Friday'})
        while True:
            event = await socket.receive()
            if event['type'] == 'websocket.disconnect': break
            raw = event.get('bytes')
            if raw is not None:
                if not raw or len(raw) > 3200 or len(raw) % 2:
                    await socket.close(code=4400); break
                await socket.send_json(await asyncio.to_thread(stream.push, raw))
            elif event.get('text') == 'reset':
                stream = await asyncio.to_thread(KeywordStream)
                await socket.send_json({'reset': True})
            else:
                await socket.close(code=4400); break
    except WebSocketDisconnect:
        pass
    except (asyncio.TimeoutError, OSError, RuntimeError):
        await socket.close(code=1013)
    finally:
        if acquired: slots.release()
