import asyncio
import pytest
from homate_ai.speech.preparation import SpeechPreparation


def test_prepared_audio_is_reused_only_for_the_exact_final_first_chunk():
    async def run():
        calls = []
        async def synthesize(text):
            calls.append(text)
            return text.encode()
        preview = SpeechPreparation(synthesize)
        preview.feed('Đang kiểm tra')
        assert not preview.tasks
        preview.feed('Cửa đã mở. Bạn cần gì thêm?')
        await asyncio.sleep(0)
        assert await preview.take('Bạn cần xác nhận mở cửa.') is None
        assert preview.hits == 0
        assert await preview.take('Cửa đã mở.') == 'Cửa đã mở.'.encode()
        assert preview.hits == 1 and len(calls) == 1
        await preview.close()
    asyncio.run(run())


@pytest.mark.parametrize('changed', [False, True])
def test_voice_never_releases_speculative_audio_before_commit_or_after_reply_changes(changed):
    from test_voice_session import Agent, Speech, Workflow, Backend
    from homate_ai.speech.session import VoiceSession
    from homate_ai.agent.timing import text_preview
    async def run():
        committed = [False]
        final = 'Bạn cần xác nhận mở khóa.'
        draft = 'Đã mở khóa cửa.' if changed else final
        sent, metrics = [], []
        class Socket:
            async def send_json(self, event): metrics.append(event)
            async def send_bytes(self, data):
                assert committed[0]
                sent.append(data)
        class Synth(Speech):
            async def synthesize(self, token, text, **options):
                self.spoken.append(text)
                return b'RIFF' + text.encode()
        class DeferredAgent(Agent):
            async def chat(self, *args, **kwargs):
                result = await super().chat(*args, **kwargs)
                text_preview.get().feed(draft, final=True)
                await asyncio.sleep(.01)
                assert not sent
                result['reply'] = final
                committed[0] = True
                return result
        workflow, speech = Workflow(), Synth()
        session = VoiceSession(Socket(), speech, DeferredAgent(workflow), workflow, Backend())
        session.token = 'valid'; session.segmented = True
        await session.run_turn(b'\0\0' * 320)
        assert sent == [b'RIFF' + final.encode()]
        assert next(e for e in metrics if e.get('stage') == 'tts_first')['prepared'] is (not changed)
    asyncio.run(run())


def test_aborted_or_replaced_preview_is_cleaned_up_without_audio_release():
    async def run():
        async def synthesize(text):
            await asyncio.sleep(30)
        preview = SpeechPreparation(synthesize)
        preview.feed('Phản hồi cũ.', final=True)
        previous = preview.task
        await asyncio.sleep(0)
        preview.reset()
        preview.feed('Phản hồi mới.', final=True)
        await preview.close()
        assert previous.cancelled() and preview.task.cancelled()
        assert preview.hits == 0
    asyncio.run(run())
