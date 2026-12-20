import jwt
from fastapi import Depends, HTTPException, Request, WebSocket
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from homate.infrastructure.tokens import decode_token

bearer = HTTPBearer(auto_error=False)


def get_household_service(request: Request): return request.app.state.household_service
def get_device_store(request: Request): return request.app.state.device_store
def get_ws_manager(request: Request): return request.app.state.ws_manager


def validate_home_session(user, payload, service):
    active = getattr(service, 'active_home_id', user['home_id'])
    version = getattr(service, 'activation_version', 0)
    if (user['home_id'] != active or payload.get('home_id') != active
            or payload.get('hub_version', 0) != version):
        raise HTTPException(401, 'Nhà đang hoạt động đã thay đổi. Vui lòng đăng nhập lại.')


def authenticated_user(token: str, service):
    try:
        payload = decode_token(token, expected="access")
    except jwt.PyJWTError:
        raise HTTPException(401, "Phiên đăng nhập không hợp lệ hoặc đã hết hạn.") from None
    user = service.get_user(str(payload.get("sub") or ""))
    if not user or not user["is_active"]:
        raise HTTPException(401, "Tài khoản không còn hoạt động.")
    validate_home_session(user, payload, service)
    return user


async def get_current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer), service=Depends(get_household_service)):
    if creds is None:
        raise HTTPException(401, "Vui lòng đăng nhập.", headers={"WWW-Authenticate": "Bearer"})
    user = authenticated_user(creds.credentials, service)
    from homate.infrastructure.audit import execution_identity
    execution_identity.set({'actor_id': user['id'], 'source': 'agent' if '/agent/' in request.url.path else 'interface'})
    return user


def require_admin(user=Depends(get_current_user)):
    if user["role"] != "admin": raise HTTPException(403, "Chỉ quản trị viên được thay đổi cấu hình.")
    return user
