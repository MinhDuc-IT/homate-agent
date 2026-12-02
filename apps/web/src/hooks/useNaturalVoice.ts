import { useEffect, useRef, useState } from 'react'
import { apiFetch, getAccessToken, readJson } from '@/api/http'
import { conversationKey } from '@/api/agent'
import { useSession } from '@/context/SessionContext'
import { pcm16, VoiceEndpoint } from '@/utils/voiceEndpoint'
import { WakeAudio } from '@/utils/wakeAudio'

export type VoicePhase = 'idle' | 'connecting' | 'standby' | 'listening' | 'recording' | 'transcribing' | 'thinking' | 'synthesizing' | 'speaking'
type AudioPart = { turn: string; last: boolean; kind: string; sequence?: number; data?: ArrayBuffer; receivedAt?: number }

export function useNaturalVoice() {
  const { session } = useSession()
  const [phase, setPhase] = useState<VoicePhase>('idle')
  const [transcript, setTranscript] = useState('')
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const phaseRef = useRef<VoicePhase>('idle')
  const connection = useRef<WebSocket | null>(null)
  const microphone = useRef<MediaStream | null>(null)
  const context = useRef<AudioContext | null>(null)
  const processor = useRef<AudioWorkletNode | null>(null)
  const output = useRef<AudioBufferSourceNode | null>(null)
  const endpoint = useRef<VoiceEndpoint | null>(null)
  const inputTurn = useRef('')
  const outputTurn = useRef<string | null>(null)
  const audioHeader = useRef<AudioPart | null>(null)
  const audioQueue = useRef<AudioPart[]>([])
  const pumping = useRef(false)
  const droppedTurn = useRef<string | null>(null)
  const finalReply = useRef(false)
  const outputKind = useRef('reply')
  const lastSpeechAt = useRef(0)
  const turnTimings = useRef(new Map<string, { speechEnd: number; endpoint: number; played: Set<string> }>())
  const listenAfter = useRef(0)
  const generation = useRef(0)
  const audioGeneration = useRef(0)
  const connectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const authTimer = useRef<ReturnType<typeof setInterval> | null>(null)

  function changePhase(value: VoicePhase) { phaseRef.current = value; setPhase(value) }
  function send(event: Record<string, unknown>) {
    if (connection.current?.readyState === WebSocket.OPEN) connection.current.send(JSON.stringify(event))
  }
  function stopOutput() {
    audioGeneration.current++
    const player = output.current
    output.current = null; outputTurn.current = null
    audioQueue.current = []; pumping.current = false
    if (player) { player.onended = null; try { player.stop() } catch { /* already ended */ } }
  }
  function release() {
    if (connectTimer.current) clearTimeout(connectTimer.current)
    connectTimer.current = null
    if (authTimer.current) clearInterval(authTimer.current)
    authTimer.current = null
    generation.current++
    stopOutput()
    processor.current?.disconnect(); processor.current = null
    microphone.current?.getTracks().forEach(track => track.stop()); microphone.current = null
    const engine = context.current; context.current = null
    if (engine && engine.state !== 'closed') void engine.close()
    const socket = connection.current; connection.current = null
    if (socket) { socket.onclose = null; socket.onmessage = null; socket.onerror = null; socket.close() }
    endpoint.current = null
    turnTimings.current.clear()
    phaseRef.current = 'idle'
  }
  useEffect(() => () => release(), [session?.memberId]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const offline = () => {
      if (phaseRef.current === 'idle') return
      setError('Mất kết nối mạng. Lệnh đang xử lý không được tự gửi lại. Bạn kiểm tra trạng thái trước khi thử lại.')
      release(); changePhase('idle')
    }
    window.addEventListener('offline', offline)
    return () => window.removeEventListener('offline', offline)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  function tone(failure = false) {
    const engine = context.current
    if (!engine || engine.state !== 'running') return
    const oscillator = engine.createOscillator(), gain = engine.createGain()
    oscillator.frequency.value = failure ? 280 : 660
    gain.gain.setValueAtTime(.035, engine.currentTime)
    gain.gain.exponentialRampToValueAtTime(.001, engine.currentTime + .1)
    oscillator.connect(gain); gain.connect(engine.destination)
    oscillator.start(); oscillator.stop(engine.currentTime + .12)
  }

  async function start(wakeWord = false) {
    if (phaseRef.current !== 'idle' || !session) return
    changePhase('connecting'); setError(''); setNotice('')
    const current = ++generation.current
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Micro cần HTTPS hoặc localhost.')
      const engine = new AudioContext()
      context.current = engine
      await engine.resume()
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false })
      if (generation.current !== current) { stream.getTracks().forEach(track => track.stop()); return }
      microphone.current = stream
      stream.getAudioTracks().forEach(track => track.onended = () => {
        if (generation.current !== current) return
        setError('Micro đã ngắt kết nối. Bạn kiểm tra micro rồi mở lại Aura nhé.')
        close()
      })
      await engine.audioWorklet.addModule('/audio/voice-capture.js')
      if (generation.current !== current) return
      await readJson(await apiFetch('/api/dashboard/agent/identity')) // Refresh auth before opening the socket.
      if (generation.current !== current) return
      const url = new URL('/api/ai/voice/session', window.location.href)
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
      const socket = new WebSocket(url)
      socket.binaryType = 'arraybuffer'
      connection.current = socket
      const wakeAudio = new WakeAudio()
      let wakeTail: Float32Array[] | null = null
      const detector = new VoiceEndpoint((kind, frame) => {
        if (socket.readyState !== WebSocket.OPEN) return
        if (kind === 'start') {
          const interrupted = phaseRef.current === 'speaking' ? outputTurn.current : null
          if (interrupted) { droppedTurn.current = interrupted; stopOutput(); audioHeader.current = null; setNotice('Đã dừng đọc để nghe bạn.') }
          finalReply.current = false
          inputTurn.current = crypto.randomUUID()
          changePhase('recording'); setTranscript(''); setReply(''); setError('')
          send({ type: 'utterance.start', turn_id: inputTurn.current, interrupted_turn_id: interrupted })
        } else if (kind === 'audio' && frame) {
          if (socket.bufferedAmount > 256000) { setError('Kết nối chậm. Phiên đã dừng để tránh gửi lệnh trễ.'); close(); return }
          socket.send(pcm16(frame))
        } else {
          if (kind === 'end') {
            turnTimings.current.set(inputTurn.current, { speechEnd: lastSpeechAt.current, endpoint: performance.now(), played: new Set() })
            if (turnTimings.current.size > 4) turnTimings.current.delete(turnTimings.current.keys().next().value!)
          }
          send({ type: kind === 'end' ? 'utterance.end' : 'utterance.discard', turn_id: inputTurn.current, reason: kind === 'limit' ? 'too_long' : undefined })
          changePhase(kind === 'discard' ? 'listening' : 'transcribing')
        }
      }, () => { lastSpeechAt.current = performance.now() })
      endpoint.current = detector
      const node = new AudioWorkletNode(engine, 'homate-voice-capture')
      processor.current = node
      node.port.onmessage = event => {
        const phase = phaseRef.current
        if (wakeTail !== null) { wakeTail.push(event.data); return }
        if (phase === 'standby' && performance.now() >= listenAfter.current) {
          if (socket.readyState !== WebSocket.OPEN) return
          if (socket.bufferedAmount > 32000) { setError('Kết nối nhận Friday quá chậm. Bạn bật lại chế độ gọi nhé.'); close(); return }
          const packet = wakeAudio.push(event.data)
          if (packet) socket.send(packet)
          return
        }
        if ((phase === 'listening' || phase === 'recording' || phase === 'speaking' && outputTurn.current && outputKind.current !== 'progress') && performance.now() >= listenAfter.current) detector.push(event.data)
      }
      const muted = engine.createGain(); muted.gain.value = 0
      engine.createMediaStreamSource(stream).connect(node); node.connect(muted); muted.connect(engine.destination)
      socket.onopen = () => socket.send(JSON.stringify({ type: 'start', audio_mode: 'segments', wake_word: wakeWord, token: getAccessToken(),
        conversation_id: localStorage.getItem(conversationKey(session.memberId, 'voice')) || null }))
      if (wakeWord) {
        let renewing = false
        let socketToken = getAccessToken()
        authTimer.current = setInterval(() => {
          if (renewing || generation.current !== current || socket.readyState !== WebSocket.OPEN) return
          renewing = true
          void apiFetch('/api/dashboard/agent/identity').then(response => readJson(response)).catch(() => {
            if (generation.current === current) { setError('Chưa làm mới được phiên đăng nhập. Bạn mở lại chế độ gọi nhé.'); close() }
          }).finally(() => {
            if (generation.current === current && getAccessToken() !== socketToken) {
              socketToken = getAccessToken(); send({ type: 'renew_auth', token: socketToken })
            }
            renewing = false
          })
        }, 60000)
      }
      connectTimer.current = setTimeout(() => {
        if (generation.current !== current || phaseRef.current !== 'connecting') return
        setError('Kết nối trợ lý mất quá lâu. Bạn mở lại Aura để thử lại nhé.')
        close()
      }, 15000)
      async function pump() {
        if (pumping.current || output.current || !audioQueue.current.length) return
        const part = audioQueue.current.shift()!
        const playback = audioGeneration.current
        pumping.current = true
        try {
          const decodeStart = performance.now()
          const buffer = await engine.decodeAudioData(part.data!)
          if (generation.current !== current || audioGeneration.current !== playback) return
          const player = engine.createBufferSource(); player.buffer = buffer; player.connect(engine.destination)
          output.current = player; outputTurn.current = part.turn
          outputKind.current = part.kind
          if (part.kind !== 'progress') { detector.setPlayback(true); listenAfter.current = performance.now() + 350 }
          player.onended = () => {
            if (audioGeneration.current !== playback) return
            output.current = null; pumping.current = false
            if (part.last && part.kind !== 'progress') {
              outputTurn.current = null
              send({ type: 'playback.done', turn_id: part.turn, sequence: part.sequence })
            }
            void pump()
          }
          player.start()
          const timing = turnTimings.current.get(part.turn)
          if (timing && !timing.played.has(part.kind)) {
            timing.played.add(part.kind)
            const now = performance.now()
            const detail = {
              turn_id: part.turn, kind: part.kind,
              speech_end_to_play_ms: Math.round(now - timing.speechEnd),
              endpoint_ms: Math.round(timing.endpoint - timing.speechEnd),
              endpoint_to_play_ms: Math.round(now - timing.endpoint),
              queue_ms: Math.round(decodeStart - (part.receivedAt || decodeStart)),
              decode_ms: Math.round(now - decodeStart),
              output_latency_estimate_ms: Math.round(((engine.baseLatency || 0) + (engine.outputLatency || 0)) * 1000),
            }
            performance.mark('homate-voice:first-play', { detail })
            window.dispatchEvent(new CustomEvent('homate:voice-metric', { detail }))
          }
        } catch {
          if (generation.current !== current || audioGeneration.current !== playback) return
          stopOutput()
          if (part.kind !== 'progress') {
            droppedTurn.current = part.turn
            tone(true); send({ type: 'playback.failed', turn_id: part.turn }); setError('Chưa phát được giọng đọc. Bạn thử lại nhé.')
          }
        }
      }
      socket.onmessage = event => {
        if (generation.current !== current) return
        if (event.data instanceof ArrayBuffer) {
          const part = audioHeader.current; audioHeader.current = null
          if (!part || part.turn === droppedTurn.current || part.kind === 'progress' && finalReply.current) return
          if (audioQueue.current.length >= 32) { setError('Giọng đọc quá dài. Phiên đã dừng.'); close(); return }
          audioQueue.current.push({ ...part, data: event.data, receivedAt: performance.now() }); void pump()
          return
        }
        let message: Record<string, unknown>
        try { message = JSON.parse(event.data) } catch { return }
        if (message.type === 'state') {
          const next = message.phase as VoicePhase
          if (droppedTurn.current && message.turn_id === droppedTurn.current && next !== 'standby' && next !== 'recording' && next !== 'listening') return
          if (next === 'recording') detector.setPlayback(false)
          if (next === 'standby') {
            if (!Number.isInteger(message.wake_epoch)) { setError('Phiên nhận Friday không hợp lệ.'); close(); return }
            wakeAudio.reset(Number(message.wake_epoch)); wakeTail = null; detector.setPlayback(false); detector.reset()
            listenAfter.current = 0
            setNotice('Micro đang bật để chờ tên “Friday”.')
          }
          if (next === 'listening') { detector.reset(); listenAfter.current = performance.now() + 250 }
          if (next === 'listening') detector.setPlayback(false)
          changePhase(next)
          if (next === 'listening' && wakeTail !== null) {
            const tail = wakeTail; wakeTail = null; listenAfter.current = 0
            for (const frame of tail) detector.push(frame)
          }
        } else if (message.type === 'wake_ack') {
          if (phaseRef.current === 'standby' && message.wake_epoch === wakeAudio.epoch && wakeAudio.samples - Number(message.samples) > 16000) {
            setError('Nhận tên Friday bị trễ. Bạn bật lại chế độ gọi nhé.'); close()
          }
        } else if (message.type === 'awakened') {
          if (message.wake_epoch !== wakeAudio.epoch) return
          try { wakeTail = wakeAudio.tail(Number(message.end_sample)) }
          catch (cause) { setError(cause instanceof Error ? cause.message : 'Chưa chuyển được audio.'); close(); return }
          setError(''); setNotice('Mình đang nghe bạn.'); tone()
        } else if (message.type === 'ready') {
          if (connectTimer.current) clearTimeout(connectTimer.current)
          connectTimer.current = null
          tone(); listenAfter.current = performance.now() + 250
        } else if (message.type === 'transcript') setTranscript(String(message.text))
        else if (message.type === 'reply') {
          if (message.turn_id === droppedTurn.current) return
          finalReply.current = true
          setNotice('')
          // Finish an already audible courtesy sentence naturally; discard one not yet playing.
          if (output.current && outputKind.current === 'progress') audioQueue.current = []
          else stopOutput()
          setReply(String(message.text))
          if (message.conversation_id) localStorage.setItem(conversationKey(session.memberId, 'voice'), String(message.conversation_id))
        } else if (message.type === 'progress') setNotice(String(message.text))
        else if (message.type === 'audio') audioHeader.current = {
          turn: String(message.turn_id), last: message.last !== false, kind: String(message.kind || 'reply'),
          sequence: typeof message.sequence === 'number' ? message.sequence : undefined,
        }
        else if (message.type === 'error') {
          if (message.stage === 'tts') { stopOutput(); droppedTurn.current = String(message.turn_id) }
          setError(String(message.message)); tone(true)
        }
        else if (message.type === 'closed') {
          setNotice(message.reason === 'idle' ? 'Phiên đã tạm nghỉ. Nhấn Aura khi bạn muốn nói tiếp.' : 'Đã kết thúc phiên giọng nói.')
          tone(); release(); changePhase('idle')
        }
      }
      socket.onerror = () => { if (generation.current === current) { tone(true); setError('Chưa kết nối được trợ lý. Bạn thử lại nhé.'); release(); changePhase('idle') } }
      socket.onclose = event => {
        if (generation.current !== current) return
        if (event.code !== 1000) {
          tone(true)
          if (event.code === 4403 || event.code === 4400) localStorage.removeItem(conversationKey(session.memberId, 'voice'))
          setError(event.code === 4401 ? 'Phiên đăng nhập đã hết hạn. Bạn đăng nhập lại nhé.' : 'Kết nối voice bị gián đoạn. Không tự gửi lại lệnh; bạn kiểm tra trạng thái trước khi thử lại.')
        }
        release(); changePhase('idle')
      }
    } catch (cause) {
      if (generation.current !== current) return
      setError(cause instanceof Error ? cause.message : 'Chưa mở được micro. Bạn kiểm tra quyền truy cập nhé.')
      release(); changePhase('idle')
    }
  }

  function close() { send({ type: 'close' }); release(); changePhase('idle'); setNotice('Đã kết thúc phiên giọng nói.') }
  function stopSpeaking() {
    const turn = outputTurn.current || audioHeader.current?.turn
    droppedTurn.current = turn || null
    stopOutput(); audioHeader.current = null
    if (turn) send({ type: 'playback.stop', turn_id: turn })
    setNotice('Đã dừng đọc. Bạn có thể nói tiếp.')
  }
  return { phase, transcript, reply, error, notice, start, close, stopSpeaking }
}
