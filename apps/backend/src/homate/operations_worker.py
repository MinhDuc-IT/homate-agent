"""Observe presence transitions and signal persisted notifications to clients."""
import asyncio
import logging
from homate.infrastructure.postgres.operations import OperationsRepository
from homate.infrastructure.postgres.connection import connect

async def operations_worker(runtime):
    from homate.infrastructure.audit import execution_identity
    execution_identity.set({'actor_id': None, 'source': 'system'})
    repository = OperationsRepository(runtime.url)
    latest = None
    await asyncio.sleep(35)  # Allow MQTT devices to publish their first heartbeat.
    while True:
        if runtime.switching or runtime.draining:
            await asyncio.sleep(.1)
            continue
        runtime.jobs += 1
        try:
            with connect(runtime.url) as conn:
                devices = conn.execute('''SELECT d.id,d.name FROM devices d JOIN device_connections c ON c.device_id=d.id
                    WHERE d.home_id=%s AND d.removed_at IS NULL AND c.adapter='mqtt' ''', (runtime.home_id,)).fetchall()
            transport = runtime.app.state.mqtt_transport
            for device in devices:
                state = transport.connectivity(device['id'])['status'] if transport else 'offline'
                if state == 'unknown': state = 'offline'
                await asyncio.to_thread(repository.presence, runtime.home_id, device['id'], device['name'], state)
            with connect(runtime.url) as conn:
                current = conn.execute('SELECT id FROM activity_events WHERE home_id=%s ORDER BY created_at DESC,id DESC LIMIT 1', (runtime.home_id,)).fetchone()
            marker = str(current['id']) if current else None
            if marker != latest:
                latest = marker
                await runtime.app.state.ws_manager.broadcast_json({'type': 'operations.changed'})
        except Exception:
            logging.getLogger(__name__).exception('Operational monitoring failed')
        finally:
            runtime.jobs -= 1
        await asyncio.sleep(5)
