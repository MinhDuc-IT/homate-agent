"""Home management is administrative; hub activation invalidates old sessions."""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from homate.presentation.dependencies import require_admin
from homate.presentation.private_input import PrivateInputRoute
from homate.modules.identity.domain.security import verify_pin

router = APIRouter(prefix='/api/dashboard/homes', tags=['homes'], route_class=PrivateInputRoute)


class HomeWrite(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    admin_name: str = Field(min_length=1, max_length=80)
    pin: str = Field(min_length=4, max_length=4, pattern=r'^\d{4}$', repr=False)
    timezone: str = 'Asia/Ho_Chi_Minh'

    @field_validator('timezone')
    @classmethod
    def valid_timezone(cls, value):
        try: ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError): raise ValueError('Múi giờ không hợp lệ') from None
        return value


@router.get('')
def list_homes(request: Request):
    return request.app.state.home_repository.list()


@router.post('', status_code=201)
def create_home(body: HomeWrite, request: Request, user=Depends(require_admin)):
    return request.app.state.home_repository.create(body.name, body.admin_name, body.pin, body.timezone)

@router.post('/first', status_code=201)
async def first_home(body: HomeWrite, request: Request):
    runtime = request.app.state.hub_runtime
    async with runtime.changing():
        result = runtime.repository.first(body.name, body.admin_name, body.pin, body.timezone)
        state = runtime.repository.active()
        runtime.home_id, runtime.version = state['active_home_id'], state['version']
        await runtime.configure()
        return result

class ActivationWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    user_id: str = Field(min_length=1, max_length=64)
    pin: str = Field(pattern=r'^[0-9]{4}$', repr=False)


@router.post('/{home_id}/activate')
async def activate(home_id: str, body: ActivationWrite, request: Request, user=Depends(require_admin)):
    runtime = request.app.state.hub_runtime
    with request.app.state.pin_attempts.check(body.user_id):
        target = request.app.state.household_service.get_user(body.user_id)
        if not target or not target['is_active'] or target['role'] != 'admin' or target['home_id'] != home_id or not verify_pin(target['pin_hash'], body.pin):
            raise HTTPException(403, 'Thông tin admin nhà đích không hợp lệ.')
    if home_id == runtime.home_id: return {'active_home_id': home_id, 'version': runtime.version}
    try:
        async with runtime.changing():
            if request.app.state.home_repository.has_pending_work(runtime.home_id):
                raise HTTPException(409, 'Còn yêu cầu đang xử lý hoặc chờ xác nhận. Hãy hoàn tất hoặc hủy trước khi chuyển nhà.')
            return await runtime.activate(home_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
