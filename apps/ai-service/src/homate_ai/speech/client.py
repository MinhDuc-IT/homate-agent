"""HTTP adapters for independent STT and TTS services."""
import base64
import binascii
import httpx
from homate_ai.agent.models import AgentUnavailable, BackendError
from homate_ai.contracts import SpeechContext


class HttpSpeechRecognizer:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client, self.url = client, url

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        if not self.url:
            raise AgentUnavailable('Chưa cấu hình STT_URL.')
        try:
            response = await self.client.post(self.url.rstrip('/') + '/transcribe',
                files={'audio': ('recording.wav', audio, content_type)})
            response.raise_for_status()
            text = response.json()['text']
            if not isinstance(text, str) or len(text) > 4000:
                raise ValueError('Invalid transcript')
            return text.strip()
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise AgentUnavailable('Không nhận dạng được giọng nói. Kiểm tra STT service.') from None


class HttpSpeechSynthesizer:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client, self.url = client, url

    async def synthesize(self, text: str, *, token: str = '', context: SpeechContext = 'neutral') -> bytes:
        if not self.url:
            raise AgentUnavailable('Chưa cấu hình TTS_URL.')
        try:
            response = await self.client.post(self.url.rstrip('/') + '/speak',
                json={'text': text, 'voice': 'vi_VN-default'})
            response.raise_for_status()
            audio = base64.b64decode(response.json()['audio_base64'], validate=True)
            if len(audio) < 44 or audio[:4] != b'RIFF' or audio[8:12] != b'WAVE':
                raise ValueError('Invalid WAV')
            return audio
        except (httpx.HTTPError, ValueError, KeyError, TypeError, binascii.Error):
            raise AgentUnavailable('Không tạo được giọng đọc. Kiểm tra TTS service.') from None


class HomeSpeechSynthesizer:
    """Backend resolves the home adapter and owns credentials; never cache keys."""
    def __init__(self, client: httpx.AsyncClient, backend_url: str):
        self.client, self.url = client, backend_url.rstrip('/')

    async def can_prepare(self, token):
        # Never speculatively send uncommitted text to a paid cloud provider.
        try:
            response = await self.client.get(self.url + '/api/dashboard/speech/preferences',
                headers={'Authorization': f'Bearer {token}'}, timeout=10)
            return response.is_success and response.json().get('provider') == 'local'
        except (httpx.HTTPError, ValueError):
            return False

    async def synthesize(self, text: str, *, token: str = '', context: SpeechContext = 'neutral') -> bytes:
        try:
            response = await self.client.post(self.url + '/api/dashboard/speech/synthesize',
                headers={'Authorization': f'Bearer {token}'}, json={'text': text, 'context': context}, timeout=50)
            if response.status_code in (401, 403):
                raise BackendError(response.status_code, 'Phiên đăng nhập không hợp lệ hoặc không có quyền tạo giọng đọc.')
            if not response.is_success:
                # Backend produces sanitized errors; never forward provider response bodies.
                raise AgentUnavailable('Không tạo được giọng đọc theo cấu hình của nhà. Nhờ admin kiểm tra Gemini key/quota hoặc chọn Local trong Cài đặt.')
            audio = response.content
            if len(audio) < 44 or audio[:4] != b'RIFF' or audio[8:12] != b'WAVE':
                raise ValueError()
            return audio
        except (httpx.HTTPError, ValueError):
            raise AgentUnavailable('Dịch vụ giọng đọc chưa sẵn sàng. Kiểm tra cấu hình giọng nói nhé.') from None
