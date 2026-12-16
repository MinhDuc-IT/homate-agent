"""Authenticated, turn-based voice session over a single duplex connection.

Audio frames are mono PCM16/16kHz. Endpointing belongs to the microphone client;
conversation understanding belongs to the agent; execution belongs to backend.
"""
import asyncio
import io
import json
import logging
import time
import wave
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from homate_ai.agent.models import AgentUnavailable, BackendError
from homate_ai.speech.chunks import speech_chunks
from homate_ai.speech.preparation import SpeechPreparation
from homate_ai.agent.timing import text_preview, streaming
from homate_ai.speech.wake import WAKE_PHRASE, WAKE_HEADER

router = APIRouter()
logger = logging.getLogger(__name__)
MAX_AUDIO = 16000 * 2 * 60
INITIAL_LISTEN_SECONDS = 20
FOLLOWUP_SECONDS = 7
ANSWER_SECONDS = 20
PROGRESS_DELAY = 3.0


def pending_plan(conversation):
    plan = (conversation or {}).get('plan')
    if not plan or plan['status'] != 'pending': return None
    if datetime.fromisoformat(plan['expires_at'].replace('Z', '+00:00')) <= datetime.now(timezone.utc): return None
    return plan


def confirmation_text(plan):
    review = plan.get('arguments', {}).get('review')
    if review:
        lines = [str(line).strip() for line in review]
        headings = {f'{step.get("ordinal", index) + 1}. {step["summary"]}': step['summary']
                    for index, step in enumerate(plan.get('steps', []))}
        # Omit a heading only when the next line repeats its exact effect.
        # Do not globally deduplicate: repeated steps and automatic shutdowns matter.
        lines = [line for index, line in enumerate(lines)
                 if not (line in headings and index + 1 < len(lines) and lines[index + 1] == headings[line])]
        details = '; '.join(lines)
    else:
        details = '; '.join(step['summary'] for step in plan.get('steps', []))
    text = f'Mình sẽ thực hiện: {details or plan["summary"]}. Bạn đồng ý không?'
    # Never solicit consent for a plan whose effects were silently truncated.
    return text if len(text) <= 4000 else None


def response_context(result):
    """Delivery follows structured outcomes, never guessed from Vietnamese words."""
    statuses = {p.get('status') for p in result.get('pending_actions', [])}
    if statuses & {'failed', 'partial', 'interrupted', 'expired'}:
        return 'error'
    if 'pending' in statuses:
        return 'confirmation'
    if statuses and statuses <= {'executed'}:
        return 'success'
    return 'clarification' if result.get('_voice', {}).get('purpose') == 'clarification' else 'neutral'


class VoiceSession:
    def __init__(self, socket, speech, agent, workflow, backend, kws_factory=None):
        self.socket, self.speech, self.agent = socket, speech, agent
        self.workflow, self.backend = workflow, backend
        self.token = ''
        self.conversation = None
        self.version = None
        self.heard_plan = None
        self.offered_plan = None
        self.turn_id = None
        self.audio = None
        self.seen_turns = set()
        self.task = None
        self.connected = True
        self.phase = 'starting'
        self.deadline = None
        self.expect_reply = False
        self.close_after_audio = False
        self.reminded = False
        self.segmented = False
        self.stop_audio = asyncio.Event()
        self.progress_task = None
        self.send_lock = asyncio.Lock()
        self.final_sequence = None
        self.preparation = None
        self.wake_enabled = False
        self.kws_factory, self.kws = kws_factory, None
        self.wake_epoch = 0
        self.wake_samples = 0

    async def standby(self):
        await self.kws.reset()
        self.wake_epoch += 1
        self.wake_samples = 0
        self.deadline = None
        self.audio = None
        self.heard_plan = self.offered_plan = None
        self.close_after_audio = False
        self.expect_reply = False
        self.reminded = False
        self.phase = 'standby'
        await self.emit('state', phase='standby', wake_epoch=self.wake_epoch)

    async def emit(self, event_type, **data):
        if self.connected:
            await self.socket.send_json({'type': event_type, 'turn_id': self.turn_id, **data})

    async def state(self, phase):
        self.phase = phase
        await self.emit('state', phase=phase)

    async def listen(self, expect_reply=False):
        self.expect_reply = expect_reply
        self.deadline = time.monotonic() + (ANSWER_SECONDS if expect_reply else FOLLOWUP_SECONDS)
        await self.state('listening')

    async def fetch_conversation(self):
        if not self.conversation: return None
        current = await self.workflow.conversation(self.token, self.conversation)
        self.version = current['version']
        return current

    async def send_audio(self, audio, **metadata):
        async with self.send_lock:
            await self.emit('audio', format='wav', **metadata)
            if self.connected: await self.socket.send_bytes(audio)

    async def stop_progress(self):
        if self.progress_task and self.progress_task is not asyncio.current_task():
            self.progress_task.cancel()
            try: await self.progress_task
            except asyncio.CancelledError: pass
            self.progress_task = None

    async def progress(self):
        try:
            await asyncio.sleep(PROGRESS_DELAY)
            # Avoid inserting a courtesy sentence in front of an answer already arriving.
            if self.preparation and self.preparation.started:
                await asyncio.sleep(1)
            text = 'Chờ chút nhé.'
            audio = await self.speech.synthesize(self.token, text)
            if not self.connected: return
            await self.emit('progress', text=text)
            # Keep header and WAV adjacent even if the final result becomes ready.
            await asyncio.shield(self.send_audio(audio, kind='progress', sequence=0, last=True))
        except (BackendError, AgentUnavailable):
            pass  # A failed courtesy message must never fail or replay a command.

    async def synthesize_chunk(self, text, context='neutral'):
        async def synthesize():
            if self.preparation:
                audio = await self.preparation.take(text)
                if audio is not None: return audio
            return await self.speech.synthesize(self.token, text, context=context)
        synthesis = asyncio.create_task(synthesize())
        interrupted = asyncio.create_task(self.stop_audio.wait())
        try:
            done, _ = await asyncio.wait({synthesis, interrupted}, return_when=asyncio.FIRST_COMPLETED)
            if interrupted in done: return None
            return await synthesis
        finally:
            for task in (synthesis, interrupted):
                if not task.done(): task.cancel()
            await asyncio.gather(synthesis, interrupted, return_exceptions=True)

    async def say(self, text, expect_reply=False, close=False, offered=None, *, context='neutral'):
        await self.stop_progress()
        self.stop_audio.clear()
        self.expect_reply, self.close_after_audio = expect_reply, close
        self.offered_plan = offered
        self.final_sequence = None
        await self.emit('reply', text=text, conversation_id=self.conversation, conversation_version=self.version,
                        speech_context=context)
        if not self.connected: return
        await self.state('synthesizing')
        started = time.perf_counter()
        try:
            chunks = speech_chunks(text) if self.segmented else [text]
            for index, chunk in enumerate(chunks):
                audio = await self.synthesize_chunk(chunk, context)
                if audio is None or not self.connected: return
                if index == 0:
                    await self.state('speaking')
                    self.deadline = time.monotonic() + 180
                    await self.emit('metric', stage='tts_first', milliseconds=round((time.perf_counter() - started) * 1000),
                                    prepared=bool(self.preparation and self.preparation.hits))
                if self.segmented:
                    if index == len(chunks) - 1: self.final_sequence = index
                    await self.send_audio(audio, sequence=index, last=index == len(chunks) - 1, kind='reply')
                else:
                    await self.send_audio(audio)
        except (BackendError, AgentUnavailable) as error:
            self.offered_plan = None
            await self.emit('error', message=f'{error} Nội dung phản hồi vẫn được giữ lại.', stage='tts')
            await self.listen(True)
            return
        if not self.connected: return
        await self.emit('metric', stage='tts', milliseconds=round((time.perf_counter() - started) * 1000))

    async def process(self, raw, recognized_text=None):
        metrics = {}
        try:
            with io.BytesIO() as output:
                with wave.open(output, 'wb') as wav:
                    wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
                    wav.writeframes(raw)
                audio = output.getvalue()
            await self.state('transcribing')
            started = time.perf_counter()
            text = recognized_text if recognized_text is not None else await self.speech.transcribe(self.token, audio, 'audio/wav')
            metrics['stt'] = round((time.perf_counter() - started) * 1000)
            if not text.strip():
                await self.say('Mình chưa nghe rõ. Bạn nói lại nhé.', True, context='clarification')
                return
            await self.emit('transcript', text=text)
            await self.state('thinking')
            current = await self.fetch_conversation()
            plan = pending_plan(current)
            context = {'pending_plan': None}
            if plan:
                context['pending_plan'] = {'id': plan['id'], 'version': plan['plan_version'],
                    'summary': plan['summary'], 'effects': [step['summary'] for step in plan.get('steps', [])],
                    'heard': self.heard_plan == (plan['id'], plan['plan_version'])}
            started = time.perf_counter()
            result = await self.agent.chat(self.token, self.turn_id, text, [], self.conversation, self.version,
                                           voice_context=context)
            metrics['agent'] = round((time.perf_counter() - started) * 1000)
            if result.get('_timing') is not None:
                await self.emit('metric', stage='agent_detail', events=result['_timing'])
            self.conversation, self.version = result.get('conversation_id'), result.get('conversation_version')
            voice = result.get('_voice', {})
            decision = voice.get('decision')
            if decision:
                # Only decide a version that this session actually read aloud.
                if not plan or self.heard_plan != (decision['id'], decision['version']) or decision['id'] != plan['id']:
                    raise BackendError(409, 'Kế hoạch xác nhận đã thay đổi. Bạn nghe lại yêu cầu nhé.')
                started = time.perf_counter()
                receipt = await self.workflow.decide(self.token, decision['id'], decision['version'], decision['approved'])
                metrics['decision_backend'] = round((time.perf_counter() - started) * 1000)
                self.heard_plan = None
                await self.fetch_conversation()
                # Receipt is authoritative even if the optional natural summary fails.
                started = time.perf_counter()
                summary_stream = streaming.set(True)
                try: reply = (await self.agent.summarize(self.token, receipt['id']))['reply']
                except (AgentUnavailable, BackendError):
                    reply = {'executed': 'Đã thực hiện yêu cầu.', 'rejected': 'Đã bỏ qua yêu cầu.', 'expired': 'Yêu cầu xác nhận đã hết hạn.'}.get(receipt['status'], 'Yêu cầu chưa hoàn tất. Bạn kiểm tra trạng thái trước khi thử lại nhé.')
                finally:
                    streaming.reset(summary_stream)
                    metrics['receipt_summary'] = round((time.perf_counter() - started) * 1000)
                await self.say(reply, close=voice.get('close_session', False),
                    context='success' if receipt['status'] == 'executed' else 'neutral' if receipt['status'] == 'rejected' else 'error')
                return
            plans = result.get('pending_actions', [])
            pending = next((p for p in plans if p['status'] == 'pending'), None)
            review = voice.get('review_plan')
            if review and (not pending or review != {'id': pending['id'], 'version': pending['plan_version']}):
                raise BackendError(409, 'Kế hoạch đã thay đổi. Bạn thử lại yêu cầu nhé.')
            if pending and (review or self.heard_plan != (pending['id'], pending['plan_version'])):
                reply = confirmation_text(pending)
                offered = (pending['id'], pending['plan_version']) if reply is not None else None
                await self.say(reply or 'Kế hoạch này quá dài để xác nhận bằng giọng nói. Bạn chia thành yêu cầu nhỏ hơn nhé.', True,
                    offered=offered, context='confirmation' if offered else 'clarification')
            else:
                await self.say(result['reply'], voice.get('expect_reply', False), voice.get('close_session', False),
                    context=response_context(result))
        except asyncio.CancelledError:
            raise
        except (AgentUnavailable, BackendError) as error:
            # Refresh durable state after uncertainty; never automatically replay a write.
            if isinstance(error, BackendError) and error.status == 401:
                await self.emit('error', message='Phiên đăng nhập đã hết hạn. Bạn đăng nhập lại nhé.', stage='auth')
                self.connected = False
                await self.socket.close(code=4401)
                return
            try: await self.fetch_conversation()
            except (BackendError, AgentUnavailable): pass
            await self.say(str(error), True, context='error')
        except asyncio.TimeoutError:
            await self.say('Mình chưa xác định được kết quả yêu cầu. Bạn kiểm tra trạng thái trước khi thử lại nhé.', True, context='error')
        except Exception:
            logger.exception('voice_turn_failed turn_id=%s', self.turn_id)
            await self.say('Mình chưa xử lý xong yêu cầu. Bạn kiểm tra trạng thái trước khi thử lại nhé.', True, context='error')
        finally:
            if metrics:
                logger.info('voice_turn_metrics turn_id=%s timings=%s', self.turn_id, metrics)
                await self.emit('metric', timings=metrics)

    async def run_turn(self, raw, recognized_text=None):
        self.stop_audio.clear()
        can_prepare = getattr(self.speech, 'can_prepare', None)
        prepare = self.segmented and (await can_prepare(self.token) if can_prepare else True)
        self.preparation = SpeechPreparation(lambda text: self.speech.synthesize(self.token, text)) if prepare else None
        preview_token = text_preview.set(self.preparation)
        if self.segmented: self.progress_task = asyncio.create_task(self.progress())
        try: await asyncio.wait_for(self.process(raw, recognized_text), timeout=150)
        except asyncio.TimeoutError:
            await self.say('Mình chưa xác định được kết quả. Bạn kiểm tra trạng thái trước khi thử lại nhé.', True, context='error')
        finally:
            await self.stop_progress()
            if self.preparation: await self.preparation.close()
            self.preparation = None
            text_preview.reset(preview_token)

    async def run(self):
        await self.socket.accept()
        try:
            start = await asyncio.wait_for(self.socket.receive_json(), timeout=10)
            if not isinstance(start, dict) or start.get('type') != 'start' or len(json.dumps(start)) > 16000:
                await self.socket.close(code=4400); return
            self.token = start.get('token', '')
            self.segmented = start.get('audio_mode') == 'segments'
            self.wake_enabled = start.get('wake_word') is True
            if not isinstance(self.token, str) or not self.token:
                await self.socket.close(code=4401); return
            principal = await self.backend.identity(self.token)
            if self.wake_enabled:
                if self.kws_factory is None: raise AgentUnavailable('Chưa cấu hình bộ nhận Friday.')
                self.kws = self.kws_factory()
                await self.kws.open()
            if start.get('conversation_id'):
                self.conversation = str(UUID(start['conversation_id']))
                await self.fetch_conversation()
            await self.emit('ready', conversation_id=self.conversation, conversation_version=self.version,
                            wake_phrase=WAKE_PHRASE if self.wake_enabled else None)
            self.deadline = time.monotonic() + INITIAL_LISTEN_SECONDS
            if self.wake_enabled: await self.standby()
            else: await self.state('listening')
            while self.connected:
                timeout = min(1, max(.01, self.deadline - time.monotonic())) if self.deadline else 1
                try: message = await asyncio.wait_for(self.socket.receive(), timeout=timeout)
                except asyncio.TimeoutError:
                    if self.deadline is None or time.monotonic() < self.deadline: continue
                    if self.phase == 'listening' and self.expect_reply and not self.reminded:
                        self.reminded = True
                        self.deadline = None
                        self.task = asyncio.create_task(self.say('Bạn còn muốn nói tiếp không? Mình vẫn đang nghe.', True))
                        continue
                    if self.wake_enabled:
                        await self.standby(); continue
                    await self.emit('closed', reason='idle')
                    await self.socket.close(); break
                if message['type'] == 'websocket.disconnect': break
                if message.get('bytes') is not None:
                    chunk = message['bytes']
                    if self.wake_enabled and chunk.startswith(WAKE_HEADER):
                        if len(chunk) < 10 or len(chunk) > 3208 or len(chunk) % 2:
                            await self.socket.close(code=4400); break
                        epoch = int.from_bytes(chunk[4:8], 'little')
                        if self.phase != 'standby' or epoch != self.wake_epoch: continue
                        self.wake_samples += (len(chunk) - 8) // 2
                        detection = await self.kws.push(chunk[8:])
                        if detection['detected']:
                            end = detection.get('end_sample')
                            if type(end) is not int or not 0 <= end <= self.wake_samples:
                                raise AgentUnavailable('Mốc audio của bộ nhận Friday không hợp lệ.')
                            await self.backend.identity(self.token)
                            await self.emit('awakened', wake_epoch=epoch, end_sample=end)
                            await self.listen(True)
                        else:
                            await self.emit('wake_ack', wake_epoch=epoch, samples=self.wake_samples)
                        continue
                    if self.audio is None or len(chunk) > 64000 or len(chunk) % 2 or len(self.audio) + len(chunk) > MAX_AUDIO:
                        await self.socket.close(code=4400); break
                    self.audio.extend(chunk)
                    continue
                event = json.loads(message.get('text', '{}'))
                if not isinstance(event, dict) or len(message.get('text', '')) > 16000:
                    await self.socket.close(code=4400); break
                kind = event.get('type')
                if kind == 'renew_auth':
                    candidate = event.get('token')
                    if not isinstance(candidate, str) or not candidate or len(candidate) > 8000:
                        await self.socket.close(code=4401); break
                    renewed = await self.backend.identity(candidate)
                    if (renewed.get('id'), renewed.get('home_id')) != (principal.get('id'), principal.get('home_id')):
                        await self.socket.close(code=4403); break
                    self.token = candidate
                    continue
                if kind == 'close':
                    await self.emit('closed', reason='user'); await self.socket.close(); break
                if kind == 'utterance.start':
                    identifier = str(UUID(event['turn_id']))
                    interrupt = self.phase == 'speaking' and event.get('interrupted_turn_id') == self.turn_id
                    if self.phase not in {'listening', 'speaking'} or self.phase == 'speaking' and not interrupt or identifier in self.seen_turns:
                        await self.emit('error', message='Mình đang xử lý lượt trước. Bạn chờ một chút nhé.', stage='busy'); continue
                    if self.task and not self.task.done():
                        if not interrupt:
                            await self.emit('error', message='Mình đang xử lý lượt trước. Bạn chờ một chút nhé.', stage='busy'); continue
                        # Audio has been sent; settle the completed turn without cancelling a dispatched write.
                        self.stop_audio.set()
                        await self.task
                    if interrupt:
                        self.offered_plan = None
                        self.close_after_audio = False
                    self.reminded = False
                    self.seen_turns.add(identifier)
                    if len(self.seen_turns) > 100 and self.wake_enabled:
                        self.seen_turns = {identifier}
                    elif len(self.seen_turns) > 100:
                        await self.socket.close(code=4400); break
                    self.turn_id, self.audio, self.deadline = identifier, bytearray(), time.monotonic() + 65
                    await self.state('recording')
                elif kind == 'utterance.end':
                    if self.audio is None or event.get('turn_id') != self.turn_id:
                        await self.socket.close(code=4400); break
                    raw, self.audio, self.deadline = bytes(self.audio), None, None
                    self.phase = 'transcribing'
                    self.task = asyncio.create_task(self.run_turn(raw))
                elif kind == 'utterance.discard' and self.audio is not None and event.get('turn_id') == self.turn_id:
                    self.audio = None
                    if event.get('reason') == 'too_long':
                        await self.say('Câu này hơi dài. Bạn nói ngắn hơn nhé.', True, context='clarification')
                    else:
                        await self.listen(True)
                elif kind in {'playback.done', 'playback.stop', 'playback.failed'} and self.phase == 'speaking' and event.get('turn_id') == self.turn_id:
                    if kind == 'playback.done' and self.segmented and (self.final_sequence is None or event.get('sequence') != self.final_sequence):
                        continue
                    if kind != 'playback.done':
                        self.stop_audio.set()
                        if self.task and not self.task.done(): await self.task
                    if kind == 'playback.done' and self.offered_plan: self.heard_plan = self.offered_plan
                    self.offered_plan = None
                    if self.close_after_audio and kind == 'playback.done':
                        if self.wake_enabled:
                            await self.standby(); continue
                        await self.emit('closed', reason='completed'); await self.socket.close(); break
                    await self.listen(self.expect_reply)
        except (WebSocketDisconnect, RuntimeError):
            pass
        except asyncio.TimeoutError:
            await self.socket.close(code=4408)
        except BackendError as error:
            await self.emit('error', message=str(error), stage='auth')
            await self.socket.close(code=4401 if error.status == 401 else 4403)
        except (ValueError, KeyError, TypeError):
            await self.socket.close(code=4400)
        except AgentUnavailable as error:
            await self.emit('error', message=str(error), stage='service'); await self.socket.close(code=1013)
        finally:
            self.connected = False
            self.stop_audio.set()
            await self.stop_progress()
            if self.kws: await self.kws.close()
            # Disconnect only closes transport. A dispatched command must finish
            # and settle its backend lease/receipt; it is never undone or replayed.
            if self.task and not self.task.done():
                try: await self.task
                except Exception: logger.warning('voice_disconnect_cleanup_failed')


@router.websocket('/api/ai/voice/session')
async def voice_session(socket: WebSocket):
    app = socket.app.state
    await VoiceSession(socket, app.speech, app.agent, app.workflow, app.agent_backend, getattr(app, 'kws_factory', None)).run()
