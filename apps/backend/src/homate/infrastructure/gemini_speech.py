"""Gemini API TTS adapter; credentials never enter model text or error messages."""
import base64
import io
import wave
import httpx


class SpeechProviderError(Exception):
    pass


def validate_wav(audio):
    try:
        with wave.open(io.BytesIO(audio)) as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or not 8000 <= wav.getframerate() <= 48000:
                raise ValueError()
            if not 0 < wav.getnframes() <= wav.getframerate() * 120:
                raise ValueError()
            if len(wav.readframes(wav.getnframes())) != wav.getnframes() * 2:
                raise ValueError()
    except (wave.Error, EOFError, ValueError):
        raise SpeechProviderError('Dịch vụ trả audio không hợp lệ.') from None
    return audio


async def gemini_audio(client, key, text, voice, style):
    body = {'model': 'gemini-3.8-flash-lite-tts',
            'input': [{'type': 'user_input', 'content': [{'type': 'text', 'text': text,
                'annotations': [{'type': 'speech_metadata', 'style': style}]}]}],
            'response_format': {'type': 'audio'},
            'generation_config': {'speech_config': [{'voice': voice}]}}
    try:
        response = await client.post('https://generativelanguage.googleapis.com/v1beta/interactions',
            headers={'x-goog-api-key': key}, json=body)
        messages = {400: 'Gemini từ chối cấu hình hoặc nội dung. Hãy kiểm tra quyền sử dụng model TTS.',
                    401: 'API key Gemini không hợp lệ.', 403: 'Key chưa có quyền sử dụng Gemini TTS.',
                    404: 'Model Gemini TTS chưa khả dụng với tài khoản này.',
                    429: 'Gemini đã hết hạn mức hoặc đang giới hạn yêu cầu.'}
        if not response.is_success:
            raise SpeechProviderError(messages.get(response.status_code, 'Gemini TTS chưa sẵn sàng. Thử lại sau nhé.'))
        payload = response.json()
        parts = [part for step in payload.get('steps', []) if step.get('type') == 'model_output'
                 for part in step.get('content', []) if part.get('type') == 'audio']
        if not parts:
            raise ValueError()
        return validate_wav(base64.b64decode(parts[-1]['data'], validate=True))
    except httpx.TimeoutException:
        raise SpeechProviderError('Gemini TTS phản hồi quá lâu. Bạn có thể thử lại hoặc chọn local.') from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise SpeechProviderError('Không nhận được audio hợp lệ từ Gemini TTS.') from None
