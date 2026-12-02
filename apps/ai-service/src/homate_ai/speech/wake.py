"""Transport to the local streaming keyword spotter; never use STT as fallback."""
import asyncio
import json
from websockets.asyncio.client import connect
from homate_ai.agent.models import AgentUnavailable

WAKE_PHRASE = 'Friday'
WAKE_HEADER = b'KWS1'


class KwsClient:
    def __init__(self, url):
        self.url, self.socket = url, None

    async def open(self):
        try:
            self.socket = await connect(self.url, open_timeout=5, close_timeout=2, max_size=4096, max_queue=2)
            ready = json.loads(await asyncio.wait_for(self.socket.recv(), 5))
            if ready.get('keyword') != WAKE_PHRASE or not ready.get('ready'):
                raise ValueError('Invalid KWS handshake')
        except Exception:
            await self.close()
            raise AgentUnavailable('Bộ nhận tên Friday chưa sẵn sàng. Bạn thử lại sau nhé.') from None

    async def exchange(self, value):
        try:
            await self.socket.send(value)
            return json.loads(await asyncio.wait_for(self.socket.recv(), 3))
        except Exception:
            raise AgentUnavailable('Kết nối nhận tên Friday bị gián đoạn. Bạn bật lại chế độ gọi nhé.') from None

    async def reset(self):
        result = await self.exchange('reset')
        if result.get('reset') is not True: raise AgentUnavailable('Không reset được bộ nhận Friday.')

    async def push(self, raw):
        result = await self.exchange(raw)
        if not isinstance(result, dict) or not isinstance(result.get('detected'), bool):
            raise AgentUnavailable('Bộ nhận Friday trả kết quả không hợp lệ.')
        return result

    async def close(self):
        if self.socket:
            await self.socket.close()
            self.socket = None
