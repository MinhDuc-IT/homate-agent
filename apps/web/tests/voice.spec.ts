import { test, expect } from '@playwright/test'

for (const interrupt of [false, true]) test(`voice followup with interruption=${interrupt}`, async ({ page }) => {
  let turns = 0, audioBytes = 0, played = 0, interrupted = 0
  const errors: string[] = []
  const metrics: { kind: string; endpoint_ms: number; speech_end_to_play_ms: number; decode_ms: number }[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.exposeFunction('captureVoiceMetric', (metric: typeof metrics[number]) => metrics.push(metric))
  await page.addInitScript(() => {
    window.addEventListener('homate:voice-metric', event => {
      void (window as unknown as { captureVoiceMetric: (detail: unknown) => void }).captureVoiceMetric((event as CustomEvent).detail)
    })
    // Feed a controllable microphone through the real AudioWorklet and VAD.
    navigator.mediaDevices.getUserMedia = async () => {
      const engine = new AudioContext(); await engine.resume()
      const microphone = engine.createMediaStreamDestination()
      const oscillator = engine.createOscillator(), gain = engine.createGain()
      gain.gain.value = 0; oscillator.frequency.value = 440
      oscillator.connect(gain); gain.connect(microphone); oscillator.start()
      Object.assign(window, { voiceTestSpeak: () => {
        gain.gain.setValueAtTime(.15, engine.currentTime)
        gain.gain.setValueAtTime(0, engine.currentTime + .5)
      }, voiceTestDisconnect: () => microphone.stream.getAudioTracks()[0].dispatchEvent(new Event('ended')) })
      return microphone.stream
    }
  })
  const wav = Buffer.alloc(interrupt ? 96044 : 3244)
  wav.write('RIFF'); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVEfmt ', 8)
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22)
  wav.writeUInt32LE(16000, 24); wav.writeUInt32LE(32000, 28); wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34)
  wav.write('data', 36); wav.writeUInt32LE(wav.length - 44, 40)
  const courtesy = Buffer.from(wav.subarray(0, 3244))
  courtesy.writeUInt32LE(courtesy.length - 8, 4); courtesy.writeUInt32LE(courtesy.length - 44, 40)
  await page.routeWebSocket('**/api/ai/voice/session', socket => {
    let turn = ''
    const emit = (type: string, fields = {}) => socket.send(JSON.stringify({ type, turn_id: turn, ...fields }))
    socket.onMessage(message => {
      if (typeof message !== 'string') { audioBytes += message.length; return }
      const event = JSON.parse(message)
      if (event.type === 'start') {
        expect(event.token).toBeTruthy()
        expect(event.audio_mode).toBe('segments')
        emit('ready'); emit('state', { phase: 'listening' })
      } else if (event.type === 'utterance.start') {
        if (event.interrupted_turn_id) { expect(event.interrupted_turn_id).toBe(turn); interrupted++ }
        turn = event.turn_id; emit('state', { phase: 'recording' })
      } else if (event.type === 'utterance.end') {
        turns++
        emit('state', { phase: 'transcribing' })
        emit('transcript', { text: turns === 1 ? 'Bật điều hòa' : 'Phòng ngủ' })
        emit('state', { phase: 'thinking' })
        emit('progress', { text: 'Để mình kiểm tra nhé.' })
        emit('audio', { kind: 'progress', last: true }); socket.send(interrupt ? courtesy : Buffer.from('invalid-audio'))
        setTimeout(() => {
          emit('reply', { text: turns === 1 ? 'Phòng nào bạn nhỉ?' : 'Đã bật điều hòa phòng ngủ.', conversation_id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb' })
          emit('state', { phase: 'speaking' })
          emit('audio', { format: 'wav', sequence: 0, last: false }); socket.send(wav)
          emit('audio', { format: 'wav', sequence: 1, last: true }); socket.send(wav)
        }, 150)
      } else if (event.type === 'playback.done') {
        expect(event.sequence).toBe(1)
        played++; emit('state', { phase: 'listening' })
      }
    })
  })
  await page.goto('/login')
  await page.getByRole('button', { name: /Minh Đức/ }).click()
  await page.getByPlaceholder('••••').fill('1234')
  await page.getByRole('button', { name: /Đăng nhập vào không gian sống/ }).click()
  await expect(page).toHaveURL(/dashboard/)
  await page.getByRole('button', { name: 'Bắt đầu nói với HomeMate' }).click()
  await expect(page.getByRole('status', { name: '' }).filter({ hasText: /^ĐANG NGHE$/ })).toBeVisible()
  await page.waitForTimeout(300)
  await page.evaluate(() => (window as unknown as { voiceTestSpeak: () => void }).voiceTestSpeak())
  await expect(page.getByRole('log', { name: 'Nội dung giọng nói' })).toContainText('Phòng nào bạn nhỉ?')
  if (!interrupt) await expect.poll(() => played).toBe(1)
  else await expect(page.getByRole('button', { name: 'Dừng đọc' })).toBeVisible()
  await page.waitForTimeout(interrupt ? 600 : 300)
  await page.evaluate(() => (window as unknown as { voiceTestSpeak: () => void }).voiceTestSpeak())
  await expect(page.getByRole('log', { name: 'Nội dung giọng nói' })).toContainText('Đã bật điều hòa phòng ngủ.')
  await expect.poll(() => played, { timeout: 12000 }).toBe(interrupt ? 1 : 2)
  expect(interrupted).toBe(interrupt ? 1 : 0)
  expect(turns).toBe(2); expect(audioBytes).toBeGreaterThan(16000)
  expect(errors).toEqual([])
  expect(metrics.filter(m => m.kind === 'reply')).toHaveLength(2)
  for (const metric of metrics) {
    expect(metric.endpoint_ms).toBeGreaterThanOrEqual(500)
    expect(metric.endpoint_ms).toBeLessThan(1500)
    expect(metric.speech_end_to_play_ms).toBeGreaterThanOrEqual(metric.endpoint_ms)
    expect(metric.decode_ms).toBeGreaterThanOrEqual(0)
  }
  if (interrupt) {
    await page.evaluate(() => (window as unknown as { voiceTestDisconnect: () => void }).voiceTestDisconnect())
    await expect(page.getByRole('alert')).toContainText('Micro đã ngắt kết nối')
  } else {
    await page.evaluate(() => window.dispatchEvent(new Event('offline')))
    await expect(page.getByRole('alert')).toContainText('Mất kết nối mạng')
  }
  await expect(page.getByRole('button', { name: 'Bắt đầu nói với HomeMate' })).toBeVisible()
})
