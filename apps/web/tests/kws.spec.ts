import { test, expect } from '@playwright/test'
import { WakeAudio } from '../src/utils/wakeAudio'

test('wake packets retain epoch, partial-frame command tail and bounded history', () => {
  const audio = new WakeAudio(); audio.reset(7)
  for (let n = 0; n < 4; n++) expect(audio.push(new Float32Array(320).fill(n / 10))).toBeNull()
  const packet = audio.push(new Float32Array(320).fill(.4))!
  const view = new DataView(packet)
  expect(view.getUint32(0)).toBe(0x4b575331)
  expect(view.getUint32(4, true)).toBe(7)
  expect(packet.byteLength).toBe(3208)
  expect(audio.tail(1440)[0]).toHaveLength(160)
  expect(audio.tail(1440)[0][0]).toBeCloseTo(.4)
  for (let n = 0; n < 110; n++) audio.push(new Float32Array(320))
  expect(() => audio.tail(0)).toThrow()
  audio.reset(8); expect(audio.samples).toBe(0)
})

test('KWS receives continuous silence without VAD, wakes by event and releases microphone', async ({ page }) => {
  let packets = 0, samples = 0, allowDetection = false, awakened = false, utterances = 0
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      const engine = new AudioContext(); await engine.resume()
      const destination = engine.createMediaStreamDestination()
      const tone = engine.createOscillator(), gain = engine.createGain()
      gain.gain.value = 0; tone.connect(gain); gain.connect(destination); tone.start()
      Object.assign(window, { wakeStream: destination.stream })
      return destination.stream
    }
  })
  await page.routeWebSocket('**/api/ai/voice/session', socket => {
    const emit = (type: string, fields = {}) => socket.send(JSON.stringify({ type, turn_id: null, ...fields }))
    socket.onMessage(message => {
      if (typeof message !== 'string') {
        if (awakened) return
        expect(message.subarray(0, 4).toString()).toBe('KWS1')
        expect(message.readUInt32LE(4)).toBe(1)
        samples += (message.length - 8) / 2; packets++
        if (allowDetection) {
          awakened = true
          emit('awakened', { wake_epoch: 1, end_sample: samples - 160 })
          emit('state', { phase: 'listening' })
        } else emit('wake_ack', { wake_epoch: 1, samples })
        return
      }
      const event = JSON.parse(message)
      if (event.type === 'start') {
        expect(event.wake_word).toBe(true); expect(event.token).toBeTruthy()
        emit('ready', { wake_phrase: 'Friday' }); emit('state', { phase: 'standby', wake_epoch: 1 })
      } else if (event.type === 'utterance.start') utterances++
    })
  })
  await page.goto('/login')
  await page.getByRole('button', { name: /Minh Đức/ }).click()
  await page.getByPlaceholder('••••').fill('1234')
  await page.getByRole('button', { name: /Đăng nhập vào không gian sống/ }).click()
  await page.waitForURL('**/dashboard')
  await page.getByRole('button', { name: 'Bật chờ tên Friday' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'CHỜ “FRIDAY”' })).toBeVisible()
  await expect.poll(() => packets).toBeGreaterThanOrEqual(5)
  expect(utterances).toBe(0)
  await expect(page.getByRole('log')).not.toContainText('Bạn:')
  allowDetection = true
  await expect(page.getByRole('status').filter({ hasText: /^ĐANG NGHE$/ })).toBeVisible()
  await page.getByRole('button', { name: 'Kết thúc phiên giọng nói' }).click()
  expect(await page.evaluate(() => (window as unknown as { wakeStream: MediaStream }).wakeStream.getTracks()[0].readyState)).toBe('ended')
  expect(errors).toEqual([])
})
