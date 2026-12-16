from homate_ai.contracts import BackendTools, SpeechRecognizer, SpeechSynthesizer, SpeechContext


class SpeechService:
    def __init__(self, backend: BackendTools, recognizer: SpeechRecognizer, synthesizer: SpeechSynthesizer):
        self.backend, self.recognizer, self.synthesizer = backend, recognizer, synthesizer

    async def transcribe(self, token: str, audio: bytes, content_type: str) -> str:
        await self.backend.identity(token)
        return await self.recognizer.transcribe(audio, content_type)

    async def can_prepare(self, token: str) -> bool:
        prepare = getattr(self.synthesizer, 'can_prepare', None)
        return await prepare(token) if prepare else True

    async def synthesize(self, token: str, text: str, *, context: SpeechContext = 'neutral') -> bytes:
        await self.backend.identity(token)
        return await self.synthesizer.synthesize(text, token=token, context=context)
