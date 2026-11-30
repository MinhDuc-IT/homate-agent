"""Request-local timings. Never record arguments, prompts, tokens or results."""
from contextlib import contextmanager
from contextvars import ContextVar
import time

events = ContextVar('agent_timing_events', default=None)
streaming = ContextVar('agent_streaming', default=False)
text_preview = ContextVar('agent_text_preview', default=None)


@contextmanager
def measure(category, name):
    started = time.perf_counter()
    status = 'ok'
    try:
        yield
    except BaseException:
        status = 'error'
        raise
    finally:
        current = events.get()
        if current is not None:
            current.append({'category': category, 'name': name, 'ms': round((time.perf_counter() - started) * 1000, 2), 'status': status})
