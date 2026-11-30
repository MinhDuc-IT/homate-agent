"""Prepare one speculative first sentence; never send it before final approval."""
import asyncio
import re
from homate_ai.speech.chunks import speech_chunks


class SpeechPreparation:
    def __init__(self, synthesize):
        self.synthesize = synthesize
        self.text = None
        self.task = None
        self.tasks = set()
        self.hits = 0
        self.started = False

    def reset(self):
        if self.task and not self.task.done(): self.task.cancel()
        self.text = self.task = None
        self.started = False

    def feed(self, text, final=False):
        if text.strip(): self.started = True
        if self.task or not text.strip(): return
        # Wait for a full sentence or a stable, bounded first chunk.
        if not final and not re.search(r'[.!?]\s', text) and len(text) < 220: return
        first = speech_chunks(text)[0]
        self.text = first
        self.task = asyncio.create_task(self.synthesize(first))
        self.tasks.add(self.task)
        self.task.add_done_callback(self._settle)

    def _settle(self, task):
        # Retrieve speculative exceptions even when a later tool/commit changes the answer.
        if not task.cancelled(): task.exception()

    async def take(self, text):
        if text != self.text or self.task is None: return None
        try:
            result = await self.task
            self.hits += 1
            return result
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling(): raise
            return None
        except Exception:
            return None  # Fall back to ordinary TTS; never fail a command for a preview.

    async def close(self):
        for task in self.tasks:
            if not task.done(): task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks.clear()
