"""Execution identity propagated through asyncio.to_thread, never raw requests."""
from contextvars import ContextVar
execution_identity = ContextVar('execution_identity', default={'actor_id': None, 'source': 'system'})
