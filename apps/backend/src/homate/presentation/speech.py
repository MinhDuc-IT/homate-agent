"""Home-wide TTS configuration; only admins may change it or preview audio."""
import asyncio
import base64
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from homate.application.speech import PreferencesWrite, PreviewRequest, SynthesisRequest, delivery
from homate.infrastructure.postgres.speech import SpeechPreferences, public_preferences
from homate.infrastructure.gemini_speech import gemini_audio, SpeechProviderError, validate_wav
from homate.presentation.dependencies import get_current_user, require_admin
from homate.config import get_settings

class PrivateSpeechRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def safe_handler(request):
            try:
                return await handler(request)
            except RequestValidationError:
                # Standard validation responses can echo credential input.
                raise HTTPException(422, 'Cấu hình hoặc nội dung nghe thử không hợp lệ.') from None
        return safe_handler


router = APIRouter(prefix='/api/dashboard/speech', tags=['speech'], route_class=PrivateSpeechRoute)


def repository(request: Request):
    return SpeechPreferences(request.app.state.database_url, get_settings().speech_credential_key)


@router.get('/preferences')
def preferences(request: Request, user=Depends(get_current_user)):
    return public_preferences(repository(request).load(user['home_id']))


@router.put('/preferences')
def save(body: PreferencesWrite, request: Request, user=Depends(require_admin)):
    repo = repository(request)
    try:
        repo.save(user['home_id'], body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return public_preferences(repo.load(user['home_id']))


@router.post('/preview')
async def preview(body: PreviewRequest, request: Request, user=Depends(require_admin)):
    return await synthesize_for_home(body, request, user, preview=True)


@router.post('/synthesize')
async def synthesize(body: SynthesisRequest, request: Request, user=Depends(get_current_user)):
    return await synthesize_for_home(body, request, user)


async def until_disconnect(request):
    # Body has already been parsed by FastAPI. Wait for ASGI disconnect directly;
    # polling is_disconnected uses a cancel scope that can swallow task cancellation.
    while True:
        message = await request.receive()
        if message['type'] == 'http.disconnect':
            return


async def synthesize_for_home(body, request, user, *, preview=False):
    if not body.text.strip():
        raise HTTPException(422, 'Nội dung không được để trống.')
    # Preview is single-flight. Runtime permits reply + courtesy audio together.
    active = request.app.state.speech_previews
    key = ('preview' if preview else 'runtime', user['home_id'])
    count = sum(item[:2] == key for item in active)
    if count >= (1 if preview else 2):
        raise HTTPException(429, 'Đang tạo giọng đọc cho nhà này.')
    slot = (*key, object())
    active.add(slot)
    generation = disconnected = None
    try:
        repo = repository(request)
        row = await asyncio.to_thread(repo.load, user['home_id'])
        async def generate():
            async with httpx.AsyncClient(timeout=45, follow_redirects=False) as client:
                if row['provider'] == 'gemini':
                    return await gemini_audio(client, repo.key(row), body.text, row['voice'],
                        delivery(row['style'], body.context, row['contextual']))
                response = await client.post(get_settings().local_tts_url.rstrip('/') + '/speak',
                    json={'text': body.text, 'voice': 'vi_VN-default'})
                response.raise_for_status()
                return validate_wav(base64.b64decode(response.json()['audio_base64'], validate=True))
        generation = asyncio.create_task(generate())
        disconnected = asyncio.create_task(until_disconnect(request))
        await asyncio.wait({generation, disconnected}, return_when=asyncio.FIRST_COMPLETED)
        if disconnected.done():
            raise HTTPException(499, 'Đã dừng tạo giọng đọc.')
        audio = await generation
        return Response(audio, media_type='audio/wav', headers={'Cache-Control': 'no-store',
            'X-Speech-Provider': row['provider'], 'X-Speech-Context': body.context})
    except ValueError:
        raise HTTPException(400, 'Cấu hình giọng đọc không hợp lệ. Kiểm tra khóa mã hóa hoặc nhập lại API key.') from None
    except SpeechProviderError as exc:
        raise HTTPException(502, str(exc)) from None
    except (httpx.HTTPError, KeyError, TypeError):
        raise HTTPException(502, 'Không kết nối được dịch vụ giọng đọc.') from None
    finally:
        for task in (generation, disconnected):
            if task and not task.done(): task.cancel()
        await asyncio.gather(*(task for task in (generation, disconnected) if task), return_exceptions=True)
        active.discard(slot)
