import asyncio

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, Request

from homate.modules.home.application.devices import DeviceNotFoundError, InvalidDeviceActionError
from homate.modules.home.domain.device import Device, DeviceActionRequest, DeviceActionResponse
from homate.infrastructure.realtime import notify_device_updated
from homate.infrastructure.postgres.connection import connect
from homate.presentation.dependencies import get_current_user, get_device_store, get_ws_manager, get_household_service, authenticated_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
ws_router = APIRouter(tags=["realtime"])


@router.get("/home")
def home(home_id: str | None = None, service=Depends(get_household_service)):
    if not home_id and not service.active_home_id:
        return {'id': '', 'name': '', 'members': [], 'rooms': [], 'simulation_scene': None, 'timezone': 'Asia/Ho_Chi_Minh'}
    try: return service.load_home(home_id)
    except LookupError: raise HTTPException(404, 'Không tìm thấy nhà') from None


@router.get("/status")
def status():
    return {"status": "ready", "ai_enabled": False}


@router.get('/simulation')
def simulation(service=Depends(get_household_service), user=Depends(get_current_user)):
    scene = service.load_home()['simulation_scene']
    return {'scene_id': scene, 'device_sync': bool(scene), 'sync_kinds': ['light', 'curtain', 'camera', 'tv', 'speaker', 'fan'],
            'devices': service.load_simulation_catalog(user['home_id'])}


@router.get('/devices/{identifier}/commands')
def commands(identifier: str, request: Request, user=Depends(get_current_user)):
    return request.app.state.device_gateway.repository.list(user['home_id'], identifier)


@router.get("/devices", response_model=list[Device])
def devices(store=Depends(get_device_store), user=Depends(get_current_user)):
    return store.list()


@router.get('/device-connectivity')
def device_connectivity(request: Request, user=Depends(get_current_user)):
    with connect(request.app.state.database_url) as conn:
        rows = conn.execute('''SELECT c.device_id, c.adapter FROM device_connections c
            JOIN devices d ON d.id=c.device_id WHERE d.home_id=%s AND d.removed_at IS NULL''', (user['home_id'],)).fetchall()
    transport = request.app.state.mqtt_transport
    return {row['device_id']: {'adapter': row['adapter'], **(
        transport.connectivity(row['device_id']) if row['adapter'] == 'mqtt' and transport else
        {'status': 'online' if row['adapter'] == 'simulator' else 'offline', 'last_seen_at': None}
    )} for row in rows}


@router.get("/devices/{identifier}", response_model=Device)
def device(identifier: str, store=Depends(get_device_store), user=Depends(get_current_user)):
    try: return store.get(identifier)
    except DeviceNotFoundError as error: raise HTTPException(404, str(error)) from error


@router.post("/devices/{identifier}/actions", response_model=DeviceActionResponse)
async def action(identifier: str, body: DeviceActionRequest, store=Depends(get_device_store), manager=Depends(get_ws_manager), service=Depends(get_household_service), user=Depends(get_current_user)):
    try: result = await asyncio.to_thread(store.apply_action, identifier, body.key, body.value)
    except DeviceNotFoundError as error: raise HTTPException(404, str(error)) from error
    except InvalidDeviceActionError as error: raise HTTPException(400, str(error)) from error
    await notify_device_updated(manager, result.device)
    for peer in result.related_devices:
        await notify_device_updated(manager, peer)
    service.append_command_log(user['home_id'], utterance=f"{result.device.name}: {body.key} → {result.new_value}", intent="manual_control", result="success", user_id=user['id'], actions=[{"device_id": identifier, "action": body.key, "parameters": {"value": result.new_value}}])
    return result


@ws_router.websocket("/ws/devices")
async def device_socket(socket: WebSocket):
    token = socket.query_params.get("token", "")
    try: authenticated_user(token, socket.app.state.household_service)
    except HTTPException:
        await socket.close(code=4401)
        return
    runtime = socket.app.state.hub_runtime
    if runtime.switching or not runtime.ready:
        await socket.close(code=4401)
        return
    version = runtime.version
    store = socket.app.state.device_store
    manager = socket.app.state.ws_manager
    await manager.connect(socket)
    try:
        snapshot = await asyncio.to_thread(store.list)
        if runtime.switching or runtime.version != version or socket.app.state.device_store is not store:
            await socket.close(code=4401)
            return
        await manager.send_json(socket, {"type": "snapshot", "devices": [d.model_dump(mode="json") for d in snapshot]})
        while True:
            try:
                message = await asyncio.wait_for(socket.receive_json(), timeout=30)
            except asyncio.TimeoutError:
                message = {"type": "ping"}
            if message.get("type") == "ping": await manager.send_json(socket, {"type": "ping"})
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(socket)


@router.post("/chat")
@router.post("/clarify")
def ai_pending(user=Depends(get_current_user)):
    raise HTTPException(503, "Trợ lý AI sẽ được tích hợp ở giai đoạn tiếp theo.")
