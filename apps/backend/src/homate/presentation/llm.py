"""Keep provider credentials in the backend; proxy JSON and SSE for the agent."""
import json
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from homate.application.llm import CompletionInput, PreferencesWrite
from homate.config import get_settings
from homate.infrastructure.postgres.llm import LLMPreferences
from homate.presentation.dependencies import get_current_user, require_admin

class PrivateLLMRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def safe_handler(request):
            try: return await handler(request)
            except RequestValidationError:
                raise HTTPException(422, 'Thông tin cấu hình LLM hoặc yêu cầu chưa hợp lệ.') from None
        return safe_handler


router = APIRouter(prefix='/api/dashboard/llm', tags=['llm'], route_class=PrivateLLMRoute)
URLS = {'openai': 'https://api.openai.com/v1/chat/completions',
        'openrouter': 'https://openrouter.ai/api/v1/chat/completions'}
active = set()


def repository(request):
    return LLMPreferences(request.app.state.database_url, get_settings().speech_credential_key)


@router.get('/preferences')
def preferences(request: Request, user=Depends(get_current_user)):
    repo = repository(request)
    return repo.public(repo.load(user['home_id']), get_settings())


@router.put('/preferences')
def save(body: PreferencesWrite, request: Request, user=Depends(require_admin)):
    repo = repository(request)
    repo.save(user['home_id'], body)
    return repo.public(repo.load(user['home_id']), get_settings())


def provider_error(status):
    if status in (401, 403): detail = 'API key hoặc quyền truy cập model không hợp lệ. Nhờ admin kiểm tra cấu hình LLM.'
    elif status == 429: detail = 'Dịch vụ LLM đang giới hạn yêu cầu hoặc hết hạn mức.'
    else: detail = 'Không gọi được model đã chọn. Nhờ admin kiểm tra model và dịch vụ LLM.'
    return HTTPException(503, detail, headers={'X-Provider-Status': str(status)})


async def forward(body, request, user):
    repo = repository(request)
    try: provider, model, key = repo.resolve(repo.load(user['home_id']), get_settings())
    except ValueError as error: raise HTTPException(503, str(error)) from None
    if not key: raise HTTPException(503, 'Chưa cấu hình API key LLM mặc định. Nhờ admin cập nhật trong cài đặt.')
    payload = body.model_dump(exclude_none=True)
    payload['model'] = model
    payload['store'] = False
    if not payload['tools']:
        payload.pop('tools')
        payload.pop('parallel_tool_calls')
        payload.pop('tool_choice', None)
    if len(json.dumps(payload).encode()) > 1_500_000:
        raise HTTPException(413, 'Ngữ cảnh LLM quá lớn.')
    slot = (user['home_id'], user['id'])
    if slot in active: raise HTTPException(429, 'Đang xử lý một yêu cầu AI của bạn. Hãy chờ một chút.')
    active.add(slot)
    client = httpx.AsyncClient(timeout=60)
    response = None
    async def close():
        try:
            if response is not None: await response.aclose()
        finally:
            await client.aclose()
            active.discard(slot)
    try:
        response = await client.send(client.build_request('POST', URLS[provider],
            headers={'Authorization': 'Bearer ' + key}, json=payload), stream=True)
        if response.status_code != 200: raise provider_error(response.status_code)
        if not body.stream:
            content = await response.aread()
            if len(content) > 2_000_000: raise HTTPException(502, 'Phản hồi LLM quá lớn.')
            result = json.loads(content)
            if not isinstance(result, dict) or not isinstance(result.get('choices'), list) or not result['choices']:
                raise HTTPException(502, 'Dịch vụ LLM trả dữ liệu không hợp lệ.')
            await close()
            return {'choices': result['choices']}
        async def chunks():
            try:
                # Relay only completion events; never forward a provider error body.
                async for line in response.aiter_lines():
                    if not line.startswith('data:'): continue
                    data = line[5:].strip()
                    if data == '[DONE]':
                        yield 'data: [DONE]\n\n'
                        return
                    event = json.loads(data)
                    if not isinstance(event, dict) or event.get('error') or not isinstance(event.get('choices'), list):
                        yield 'data: {"error":{"code":"provider_stream_error"}}\n\n'
                        return
                    yield 'data: ' + json.dumps({'choices': event['choices']}) + '\n\n'
            except (httpx.HTTPError, ValueError):
                yield 'data: {"error":{"code":"provider_stream_error"}}\n\n'
            finally: await close()
        return StreamingResponse(chunks(), media_type='text/event-stream', headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})
    except BaseException as error:
        await close()
        if isinstance(error, httpx.HTTPError): raise HTTPException(503, 'Dịch vụ LLM chưa phản hồi. Bạn thử lại sau nhé.') from None
        if isinstance(error, (ValueError, KeyError)): raise HTTPException(502, 'Dịch vụ LLM trả dữ liệu không hợp lệ.') from None
        raise


@router.post('/chat/completions')
async def completion(body: CompletionInput, request: Request, user=Depends(get_current_user)):
    return await forward(body, request, user)


@router.post('/test')
async def test_connection(request: Request, user=Depends(require_admin)):
    await forward(CompletionInput(messages=[{'role':'user','content':'Reply OK.'}], max_completion_tokens=32), request, user)
    return {'ok': True, 'message': 'Kết nối model thành công.'}
