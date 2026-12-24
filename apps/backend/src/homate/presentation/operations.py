import asyncio
from datetime import datetime
from uuid import UUID
import httpx
from fastapi import APIRouter, Depends, Query, Request
from homate.presentation.dependencies import get_current_user
from homate.infrastructure.postgres.operations import OperationsRepository
from homate.infrastructure.postgres.speech import SpeechPreferences, public_preferences

router = APIRouter(prefix='/api/dashboard', tags=['operations'])

@router.get('/activity')
def activity(request: Request, limit: int = Query(50,ge=1,le=100), before: datetime | None = None, user=Depends(get_current_user)):
    return OperationsRepository(request.app.state.database_url).list(user['home_id'],user['id'],limit=limit,before=before)

@router.get('/notifications')
def notifications(request: Request, user=Depends(get_current_user)):
    repo = OperationsRepository(request.app.state.database_url)
    return {'items':repo.list(user['home_id'],user['id'],notifications=True), 'unread':repo.unread(user['home_id'],user['id'])}

@router.post('/notifications/read')
async def read_all(request: Request, user=Depends(get_current_user)):
    OperationsRepository(request.app.state.database_url).read(user['home_id'],user['id'])
    await request.app.state.ws_manager.broadcast_json({'type':'operations.changed'})
    return {'read':True}

@router.post('/notifications/{identifier}/read')
async def read_one(identifier: UUID, request: Request, user=Depends(get_current_user)):
    OperationsRepository(request.app.state.database_url).read(user['home_id'],user['id'],str(identifier))
    await request.app.state.ws_manager.broadcast_json({'type':'operations.changed'})
    return {'read':True}

@router.get('/system')
async def system_status(request: Request, user=Depends(get_current_user)):
    runtime = request.app.state.hub_runtime
    config = runtime.configuration
    async def probe(name,url):
        try:
            async with httpx.AsyncClient(timeout=2) as client:
                response = await client.get(url.rstrip('/')+'/health')
                response.raise_for_status()
                data = response.json()
                if not isinstance(data,dict) or data.get('status') != 'ok': raise ValueError('Unhealthy')
            return {'name':name,'status':'reachable','details':
                'LLM được cấu hình theo nhà trong mục Trợ lý & giọng nói.' if name=='AI' and data.get('llm_configuration')=='home' else
                'Chưa cấu hình LLM' if name=='AI' and not data.get('llm_configured') else 'Health endpoint phản hồi; chưa kiểm tra suy luận/model.'}
        except (httpx.HTTPError,ValueError):
            return {'name':name,'status':'unreachable','details':'Không nhận được phản hồi health hợp lệ.'}
    services = await asyncio.gather(probe('AI',config.ai_internal_url),probe('STT / TTS local',config.local_tts_url),probe('RAG',config.rag_internal_url))
    transport = request.app.state.mqtt_transport
    services[:0] = [
        {'name':'Backend','status':'reachable','details':'Hub đang phục vụ yêu cầu.'},
        {'name':'MQTT','status':'reachable' if transport and transport.ready.is_set() else 'unreachable', 'details':'Trạng thái kết nối broker; từng thiết bị có trạng thái riêng.'}]
    speech = public_preferences(SpeechPreferences(runtime.url,config.speech_credential_key).load(user['home_id']))
    return {'services':services,'speech':speech,'note':'Không gọi API cloud tính phí. Có key không bảo đảm key còn hợp lệ hoặc còn quota.'}
