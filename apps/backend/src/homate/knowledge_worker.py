"""Durable installation jobs call RAG with a short-lived authenticated capability."""
import asyncio
import httpx
from homate.infrastructure.tokens import create_access_token


async def knowledge_worker(runtime):
    home_id = runtime.home_id
    app = runtime.app
    while True:
        if runtime.switching or runtime.draining:
            await asyncio.sleep(0.1)
            continue
        runtime.jobs += 1
        job = None
        try:
            job = await asyncio.to_thread(app.state.inventory.claim, home_id)
            if job:
                user = app.state.household_service.get_user(job['requested_by'])
                if not user or not user['is_active'] or user['role'] != 'admin' or user['home_id'] != home_id:
                    raise ValueError('Ingestion owner is no longer an active admin')
                token = create_access_token(user_id=user['id'], role=user['role'], home_id=home_id,
                    name=user['name'], hub_version=runtime.version)
                async with httpx.AsyncClient(timeout=90) as client:
                    response = await client.post(runtime.configuration.rag_internal_url.rstrip('/') + '/api/rag/model-documents',
                        headers={'Authorization': 'Bearer ' + token}, json={'device_id': job['device_id']})
                    response.raise_for_status()
                    result = response.json()
                await asyncio.to_thread(app.state.inventory.finish, job['device_id'], result['id'], result['document_version'])
        except asyncio.CancelledError:
            raise
        except Exception:
            if job: await asyncio.to_thread(app.state.inventory.finish, job['device_id'])
        finally:
            runtime.jobs -= 1
        await asyncio.sleep(3)
