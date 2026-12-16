from typing import Protocol, Literal
from homate_ai.agent.models import ModelReply


class LanguageModel(Protocol):
    async def complete(self, messages: list[dict], tools: list[dict]) -> ModelReply: ...


class BackendTools(Protocol):
    async def identity(self, token: str) -> dict: ...
    async def call(self, token: str, request_id: str, name: str, arguments: dict) -> dict: ...


class SpeechRecognizer(Protocol):
    async def transcribe(self, audio: bytes, content_type: str) -> str: ...


SpeechContext = Literal['neutral', 'greeting', 'success', 'clarification', 'confirmation', 'error', 'guidance']


class SpeechSynthesizer(Protocol):
    async def synthesize(self, text: str, *, token: str = '', context: SpeechContext = 'neutral') -> bytes: ...


class KnowledgeRetriever(Protocol):
    async def retrieve(self, token: str, query: str, device_id: str | None = None) -> list[dict]: ...
