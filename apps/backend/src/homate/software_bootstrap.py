from contextlib import asynccontextmanager
import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from homate.config import get_settings
from homate.application.homes import HubBusyError
from homate.application.authentication import PinRateLimited
from homate.infrastructure.postgres import household
from homate.infrastructure.postgres.connection import connect
from homate.modules.home.application.gateway import DeviceTransportError
from homate.presentation import auth, dashboard, users, scenes, schedules, settings, ambient, energy
from homate.presentation import agent_workflow, agent_tools, speech, homes, inventory, operations, llm


class HubActivityMiddleware:
    """Count HTTP work without wrapping ASGI receive (TTS tracks disconnects)."""
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        runtime = scope['app'].state.hub_runtime
        if not runtime.ready:
            return await JSONResponse(status_code=503, content={'detail': 'Hub chưa sẵn sàng.'})(scope, receive, send)
        if runtime.switching:
            return await JSONResponse(status_code=409, content={'detail': 'Hub đang chuyển cấu hình. Hãy thử lại.'})(scope, receive, send)
        runtime.requests += 1
        try: await self.app(scope, receive, send)
        finally: runtime.requests -= 1


def create_app(database_url=None, *, start_workers=True):
    configuration = get_settings()
    database_url = database_url or configuration.database_url

    @asynccontextmanager
    async def lifespan(app):
        household.init_and_seed(database_url, seed_demo=configuration.demo_seed_on_start)
        from homate.home_runtime import HubRuntime
        runtime = HubRuntime(app, database_url, configuration, start_workers)
        app.state.hub_runtime = runtime
        app.state.home_repository = runtime.repository
        try:
            await runtime.start()
            yield
        finally:
            await runtime.stop()
            if hasattr(runtime, 'owner'): runtime.owner.close()

    app = FastAPI(title="HomeMate Software API", version="0.2.0", lifespan=lifespan)
    from homate.infrastructure.postgres.pin_attempts import PinAttempts
    app.state.pin_attempts = PinAttempts(database_url, configuration.pin_attempt_limit, configuration.pin_attempt_window_seconds)
    app.add_middleware(CORSMiddleware, allow_origins=configuration.cors_origins.split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    for module in (auth, dashboard, users, scenes, schedules, settings, ambient, energy): app.include_router(module.router)
    app.include_router(dashboard.ws_router)
    app.include_router(agent_tools.router)
    app.include_router(speech.router)
    app.include_router(llm.router)
    app.include_router(homes.router)
    app.include_router(inventory.router)
    app.include_router(operations.router)
    app.include_router(agent_workflow.router)

    app.add_middleware(HubActivityMiddleware)

    @app.exception_handler(PinRateLimited)
    async def pin_limited(request: Request, error):
        return JSONResponse(status_code=429, content={'detail': str(error)},
                            headers={'Retry-After': str(error.retry_after)})

    @app.exception_handler(HubBusyError)
    async def busy_hub(request: Request, error):
        return JSONResponse(status_code=409, content={'detail': str(error)})

    @app.exception_handler(psycopg.IntegrityError)
    async def invalid_relation(request: Request, error):
        return JSONResponse(status_code=409, content={"detail": "Dữ liệu đang được sử dụng hoặc vi phạm ràng buộc liên kết."})

    @app.exception_handler(ValueError)
    async def invalid_value(request: Request, error):
        return JSONResponse(status_code=400, content={"detail": str(error)})

    @app.exception_handler(DeviceTransportError)
    async def transport_error(request: Request, error):
        message = {
            'device_offline': 'Thiết bị đang mất kết nối. Bạn kiểm tra nguồn điện và mạng nhé.',
            'mqtt_unavailable': 'Kết nối đến thiết bị chưa sẵn sàng. Bạn thử lại sau nhé.',
            'mqtt_disconnected': 'Kết nối đến thiết bị bị gián đoạn. Bạn kiểm tra trạng thái trước khi thử lại nhé.',
            'mqtt_timeout': 'Thiết bị chưa phản hồi. Bạn kiểm tra kết nối và trạng thái trước khi thử lại nhé.',
        }.get(str(error), 'Thiết bị chưa thực hiện được lệnh. Bạn thử lại nhé.')
        return JSONResponse(status_code=503, content={'detail': message})

    @app.get("/health")
    def health():
        with connect(database_url) as connection: connection.execute("SELECT 1")
        return {"status": "ok", "database": "postgresql", "ai_enabled": False, "device_mode": "simulation"}
    return app
