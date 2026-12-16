import asyncio
import logging
import queue
from contextlib import asynccontextmanager, suppress

import psycopg
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from homate.application.household import HouseholdService, HOME_ID
from homate.application.agent_actions import AgentActionService
from homate.infrastructure.postgres.agent_actions import PostgresActionRepository
from homate.application.agent_workflow import AgentWorkflowService
from homate.infrastructure.postgres.agent_workflow import PostgresWorkflowRepository
from homate.presentation import agent_workflow
from homate.presentation import agent_tools
from homate.presentation import speech
from homate.config import get_settings
from homate.infrastructure.postgres import household
from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.postgres.repository import PostgresHouseholdRepository
from homate.infrastructure.postgres.energy import EnergyService as PostgresEnergy
from homate.infrastructure.postgres.schedules import ScheduleService as PostgresSchedules
from homate.infrastructure.realtime import ConnectionManager, pending_hitl, notify_device_updated
from homate.infrastructure.mqtt import MqttTransport
from homate.infrastructure.weather import WeatherCache
from homate.modules.home.application.devices import DeviceStore
from homate.modules.home.application.gateway import DeviceGateway, SimulatorAdapter, DeviceTransportError
from homate.infrastructure.postgres.device_gateway import PostgresCommandRepository
from homate.modules.energy.application.service import EnergyService
from homate.modules.automation.application.service import ScheduleService
from homate.presentation import auth, dashboard, users, scenes, schedules, settings, ambient, energy
from homate.worker import schedule_worker, energy_worker, ambient_worker


def create_app(database_url=None, *, start_workers=True):
    configuration = get_settings()
    database_url = database_url or configuration.database_url

    @asynccontextmanager
    async def lifespan(app):
        household.init_and_seed(database_url)
        service = HouseholdService(PostgresHouseholdRepository(database_url))
        meter = EnergyService(PostgresEnergy(database_url, home_id=HOME_ID, timezone="Asia/Ho_Chi_Minh"))

        def persist(device):
            household.persist_device_state(database_url, device)
            try: meter.record(device)
            except Exception: logging.getLogger(__name__).exception("Energy sample failed after state was saved")

        commands = PostgresCommandRepository(database_url)
        commands.recover()
        initial_devices = household.load_devices(database_url)
        # Listen for known devices so DB adapter changes take effect without a
        # restart. Only devices currently configured as MQTT may update state.
        transport = MqttTransport(configuration.mqtt_host, configuration.mqtt_port,
            initial_devices, configuration.mqtt_command_timeout_seconds) if configuration.mqtt_host else None
        gateway = DeviceGateway(commands, {'simulator': SimulatorAdapter(), **({'mqtt': transport} if transport else {})})
        app.state.mqtt_transport = transport

        def dispatch(device):
            reported = gateway.execute(device)
            try: meter.record(reported)
            except Exception: logging.getLogger(__name__).exception('Energy sample failed after command')
            return reported

        store = DeviceStore(initial_devices, on_change=persist,
            conflict_rules=lambda: household.load_device_conflicts(database_url), on_command=dispatch)
        manager = ConnectionManager()
        scheduler = ScheduleService(PostgresSchedules(database_url, store), service, store)
        app.state.household_service = service
        app.state.device_store = store
        app.state.device_gateway = gateway
        app.state.ws_manager = manager
        app.state.energy_service = meter
        app.state.schedule_service = scheduler
        app.state.weather_cache = WeatherCache(api_key=configuration.weather_api_key, lat=configuration.weather_lat, lon=configuration.weather_lon, ttl_seconds=configuration.weather_ttl_seconds)
        app.state.database_url = database_url
        app.state.speech_previews = set()
        app.state.agent_action_service = AgentActionService(PostgresActionRepository(database_url))
        app.state.agent_workflow_service = AgentWorkflowService(PostgresWorkflowRepository(database_url))
        pending_hitl.bind_ui_manager(manager)
        pending_hitl.set_ttl_seconds(service.get_home_settings(HOME_ID)["hitl_timeout_seconds"])
        meter.record_all(store.list())
        tasks = []
        async def reconcile_reports():
            while True:
                try:
                    report = transport.reports.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.1)
                    continue
                try:
                    updated = await asyncio.to_thread(store.set_state, report['device_id'], report['state'],
                        accept_if=lambda: commands.connection(report['device_id'])[0] == 'mqtt' and transport.is_current(report))
                    if updated:
                        await notify_device_updated(manager, updated)
                except Exception:
                    logging.getLogger(__name__).exception('MQTT report reconciliation failed')
        if transport:
            transport.start()
            tasks.append(asyncio.create_task(reconcile_reports()))
        if start_workers:
            tasks += [asyncio.create_task(schedule_worker(scheduler, manager)), asyncio.create_task(energy_worker(meter, store, configuration.energy_sampler_interval_seconds)), asyncio.create_task(ambient_worker(service, store, manager, configuration))]
        try: yield
        finally:
            for task in tasks: task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError): await task
            if transport:
                await asyncio.to_thread(transport.stop)

    app = FastAPI(title="HomeMate Software API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=configuration.cors_origins.split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    for module in (auth, dashboard, users, scenes, schedules, settings, ambient, energy): app.include_router(module.router)
    app.include_router(dashboard.ws_router)
    app.include_router(agent_tools.router)
    app.include_router(speech.router)
    app.include_router(agent_workflow.router)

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
