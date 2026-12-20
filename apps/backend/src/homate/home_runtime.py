import asyncio
import logging
import queue
from contextlib import suppress, asynccontextmanager
from homate.application.homes import HubBusyError
from homate.application.household import HouseholdService
from homate.application.agent_actions import AgentActionService
from homate.application.agent_workflow import AgentWorkflowService
from homate.infrastructure.postgres.agent_actions import PostgresActionRepository
from homate.infrastructure.postgres.agent_workflow import PostgresWorkflowRepository
from homate.infrastructure.postgres import household
from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.postgres.repository import PostgresHouseholdRepository
from homate.infrastructure.postgres.energy import EnergyService as PostgresEnergy
from homate.infrastructure.postgres.schedules import ScheduleService as PostgresSchedules
from homate.infrastructure.postgres.device_gateway import PostgresCommandRepository
from homate.infrastructure.postgres.homes import HomeRepository
from homate.infrastructure.postgres.inventory import InventoryRepository
from homate.infrastructure.realtime import ConnectionManager, pending_hitl, notify_device_updated
from homate.infrastructure.mqtt import MqttTransport
from homate.infrastructure.weather import WeatherCache
from homate.modules.home.application.devices import DeviceStore
from homate.modules.home.application.gateway import DeviceGateway, SimulatorAdapter
from homate.modules.energy.application.service import EnergyService
from homate.modules.automation.application.service import ScheduleService
from homate.worker import schedule_worker, energy_worker, ambient_worker


class HubRuntime:
    def __init__(self, app, url, configuration, start_workers):
        self.app, self.url, self.configuration = app, url, configuration
        self.start_workers = start_workers
        self.repository = HomeRepository(url)
        self.tasks = []
        self.requests = self.jobs = 0
        self.switching = False
        self.draining = False
        self.ready = False

    async def start(self):
        # This hub has exactly one runtime owner, including across processes.
        self.owner = connect(self.url)
        self.owner.autocommit = True
        acquired = self.owner.execute('SELECT pg_try_advisory_lock(726073) AS acquired').fetchone()['acquired']
        if not acquired:
            self.owner.close()
            raise RuntimeError('Another backend process already owns this hub runtime')
        self.app.state.inventory = InventoryRepository(self.url)
        self.app.state.inventory.initialize()
        state = self.repository.initialize()
        self.home_id, self.version = state["active_home_id"], state["version"]
        await self.configure()

    async def configure(self):
        self.ready = False
        app, database_url, configuration, start_workers = self.app, self.url, self.configuration, self.start_workers
        service = HouseholdService(PostgresHouseholdRepository(database_url))
        service.active_home_id, service.activation_version = self.home_id, self.version
        if self.home_id is None:
            app.state.household_service = service
            app.state.device_store = DeviceStore([])
            app.state.ws_manager = ConnectionManager()
            app.state.mqtt_transport = None
            app.state.database_url = database_url
            self.ready = True
            return
        meter = EnergyService(PostgresEnergy(database_url, home_id=self.home_id, timezone=service.load_home()["timezone"]))

        def persist(device):
            household.persist_device_state(database_url, device)
            try: meter.record(device)
            except Exception: logging.getLogger(__name__).exception("Energy sample failed after state was saved")

        commands = PostgresCommandRepository(database_url)
        commands.recover()
        initial_devices = household.load_devices(database_url, self.home_id)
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
        scheduler = ScheduleService(PostgresSchedules(database_url, store, home_id=self.home_id), service, store)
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
        pending_hitl.set_ttl_seconds(service.get_home_settings(self.home_id)["hitl_timeout_seconds"])
        meter.record_all(store.list())
        tasks = self.tasks
        async def reconcile_reports():
            while True:
                try:
                    report = transport.reports.get_nowait()
                except queue.Empty:
                    await asyncio.sleep(0.1)
                    continue
                if self.switching or self.draining: continue
                self.jobs += 1
                try:
                    updated = await asyncio.to_thread(store.set_state, report['device_id'], report['state'],
                        accept_if=lambda: commands.connection(report['device_id'])[0] == 'mqtt' and transport.is_current(report))
                    if updated:
                        await notify_device_updated(manager, updated)
                except Exception:
                    logging.getLogger(__name__).exception('MQTT report reconciliation failed')
                finally:
                    self.jobs -= 1
        if transport:
            transport.start()
            tasks.append(asyncio.create_task(reconcile_reports()))
        if start_workers:
            from homate.knowledge_worker import knowledge_worker
            from homate.operations_worker import operations_worker
            tasks.append(asyncio.create_task(knowledge_worker(self)))
            tasks.append(asyncio.create_task(operations_worker(self)))
            tasks += [asyncio.create_task(schedule_worker(scheduler, manager, runtime=self)), asyncio.create_task(energy_worker(meter, store, configuration.energy_sampler_interval_seconds, runtime=self)), asyncio.create_task(ambient_worker(service, store, manager, configuration, home_id=self.home_id, runtime=self))]

        self.ready = True

    @asynccontextmanager
    async def changing(self):
        if self.switching or self.draining:
            raise HubBusyError('Hub đang đổi cấu hình. Hãy chờ hoàn tất.')
        self.draining = True
        try:
            deadline = asyncio.get_running_loop().time() + 5
            # Let already active work finish. Read polling need not force the
            # user to retry a valid action; new worker iterations pause here.
            while self.requests > 1 or self.jobs:
                if asyncio.get_running_loop().time() >= deadline:
                    raise HubBusyError('Hub đang xử lý yêu cầu. Hãy chờ hoàn tất rồi thử lại.')
                await asyncio.sleep(0.02)
            self.switching = True
            yield
        finally:
            self.switching = self.draining = False

    async def stop(self):
        for task in self.tasks: task.cancel()
        for task in self.tasks:
            with suppress(asyncio.CancelledError): await task
        self.tasks = []
        transport = getattr(self.app.state, "mqtt_transport", None)
        if transport: await asyncio.to_thread(transport.stop)

    async def activate(self, home_id):
        # Validate the target before stopping the current runtime.
        household.load_home(self.url, home_id)
        await self.stop()
        old_manager = self.app.state.ws_manager
        from homate.modules.home.application.pending import pending_ambient
        pending_ambient.clear()
        pending_hitl.clear()
        previous = self.home_id
        try:
            state = self.repository.activate(home_id, self.version)
            self.home_id, self.version = state['active_home_id'], state['version']
            await self.configure()
        except Exception:
            await self.stop()
            state = self.repository.active()
            if state['active_home_id'] != previous:
                state = self.repository.activate(previous, state['version'])
            self.home_id, self.version = state['active_home_id'], state['version']
            await self.configure()
            await old_manager.close_all()
            raise
        await old_manager.close_all()
        return state

    async def refresh(self):
        old_manager = self.app.state.ws_manager
        await self.stop()
        from homate.modules.home.application.pending import pending_ambient
        pending_ambient.clear()
        pending_hitl.clear()
        await self.configure()
        await old_manager.close_all('inventory.changed')
