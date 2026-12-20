"""Members inspect devices; admins manage installations, never model controls."""
import asyncio
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from homate.presentation.dependencies import get_current_user, require_admin

router = APIRouter(prefix='/api/dashboard/inventory', tags=['inventory'])


class RoomWrite(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=80)


class InstallationWrite(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    model_id: str = Field(min_length=1, max_length=120)
    room_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    adapter: Literal['simulator', 'mqtt'] = 'simulator'


class InstallationPatch(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    room_id: str | None = Field(default=None, min_length=1, max_length=80)
    aliases: list[str] | None = Field(default=None, max_length=20)


async def change(request, operation):
    runtime = request.app.state.hub_runtime
    try:
        async with runtime.changing():
            if runtime.repository.has_pending_work(runtime.home_id):
                raise HTTPException(409, 'Hãy hoàn tất hoặc hủy yêu cầu đang chờ trước khi sửa danh sách thiết bị.')
            result = await asyncio.to_thread(operation)
            await runtime.refresh()
            return result
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None


@router.get('/models')
def models(request: Request, user=Depends(get_current_user)):
    return request.app.state.inventory.models()


@router.get('/devices')
def installed(request: Request, user=Depends(get_current_user)):
    return request.app.state.inventory.installed(user['home_id'])


@router.post('/rooms', status_code=201)
async def create_room(body: RoomWrite, request: Request, user=Depends(require_admin)):
    return await change(request, lambda: request.app.state.inventory.create_room(user['home_id'], body.label))


@router.post('/devices', status_code=201)
async def create_device(body: InstallationWrite, request: Request, user=Depends(require_admin)):
    return await change(request, lambda: request.app.state.inventory.create_device(user['home_id'], user['id'], **body.model_dump()))


@router.patch('/devices/{identifier}')
async def update_device(identifier: str, body: InstallationPatch, request: Request, user=Depends(require_admin)):
    data = body.model_dump(exclude_unset=True)
    if not data or any(value is None for value in data.values()): raise HTTPException(422, 'Nội dung cập nhật không hợp lệ')
    if 'aliases' in data:
        data['aliases'] = [a.strip() for a in data['aliases']]
        if any(not a or len(a) > 80 for a in data['aliases']): raise HTTPException(422, 'Tên gọi khác phải dài 1–80 ký tự')
    await change(request, lambda: request.app.state.inventory.update(user['home_id'], identifier, data))
    return {'updated': True}


@router.delete('/devices/{identifier}')
async def remove_device(identifier: str, request: Request, user=Depends(require_admin)):
    await change(request, lambda: request.app.state.inventory.remove(user['home_id'], identifier))
    return {'removed': True}


@router.get('/devices/{identifier}/knowledge')
def knowledge(identifier: str, request: Request, user=Depends(get_current_user)):
    try: return request.app.state.inventory.knowledge(user['home_id'], identifier)
    except LookupError as exc: raise HTTPException(404, str(exc)) from None


@router.post('/devices/{identifier}/knowledge/retry')
def retry(identifier: str, request: Request, user=Depends(require_admin)):
    try: request.app.state.inventory.retry(user['home_id'], user['id'], identifier)
    except LookupError as exc: raise HTTPException(404, str(exc)) from None
    return {'status': 'pending'}
